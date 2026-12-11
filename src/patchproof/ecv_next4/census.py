"""Offline, reproducible static census of documentation examples against the `doc_example` grammar (Phase 9.1, Workstream C).

Static only: documentation text is parsed with `ast` / `doctest.DocTestParser` (a text splitter) and WALKED; nothing from the snapshot is imported, compiled or
executed, and no model or retrieval service is used. The funnel measures GRAMMAR COMPATIBILITY of documentation examples. It is NOT a measure of verified
oracle coverage, of baseline agreement, of defect relevance, or of repair success."""

from __future__ import annotations

import ast
import doctest
import hashlib
import json
import re
import time
from collections import Counter
from pathlib import Path
from typing import Any

from patchproof.ecv_next2.rules import RULES, SUPPORTED, UNCERTAIN
from patchproof.ecv_next4 import VERSION_4, docexample
from patchproof.ecv_next4.docexample import DocExample, Reject, analyze
from patchproof.prepare import snapshot_checksum

CENSUS_VERSION = "ecv-next4-census-1"
PROMPT_RE = re.compile(r"^\s*>>>")
DOC_SUFFIXES = (".rst", ".md")
TEST_DIRS = frozenset({"tests", "test", "testing"})
SKIP_DIRS = frozenset({".git", "node_modules", "__pycache__"})
STAGE_ORDER = ("structure", "expression", "call", "arguments", "output")


def is_test_path(rel: str) -> bool:
    parts = rel.split("/")
    name = parts[-1]
    return bool(TEST_DIRS & set(parts[:-1])) or name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"


def _docstrings(tree: ast.AST) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            d = ast.get_docstring(node, clean=False)
            if d:
                out.append((getattr(node, "name", "<module>"), d))
    return out


def _top_level_defs(tree: ast.Module) -> set[str]:
    return {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and not n.name.startswith("_")}


def _examples(text: str) -> list[doctest.Example]:
    try:
        return doctest.DocTestParser().get_examples(text)
    except ValueError:  # malformed doctest text (e.g. inconsistent indentation): counted as an exclusion by the caller
        raise


def _span(ex: doctest.Example) -> str:
    return ">>> " + ex.source.rstrip("\n") + "\n" + ex.want.rstrip("\n")


def _new_prose() -> dict[str, Any]:
    return {u: {"candidates": 0, "supported_by_any_rule": 0, "form_matched_but_guarded_uncertain": 0, "supported_by_rule": Counter()} for u in ("line", "sentence")}


def _prose(doc: str, acc: dict[str, Any]) -> None:
    """Legacy prose forms, tested with the AUTHORITATIVE frozen matchers on two single-span units: stripped non-prompt docstring lines, and sentences of
    whitespace-joined non-doctest paragraphs (more generous to the legacy rules, because wrapped prose is rejoined)."""
    kept: list[str] = []
    block: list[str] = []
    in_example = False
    for ln in doc.splitlines():
        t = ln.strip()
        if t.startswith((">>>", "...")):
            in_example = True
            continue
        if not t:
            in_example = False
            if block:
                kept.append(" ".join(block))
                block = []
            continue
        if in_example:  # expected-output line of a doctest example, not prose
            continue
        block.append(t)
        acc["line"]["candidates"] += 1
        _test_span(t, acc["line"])
    if block:
        kept.append(" ".join(block))
    for para in kept:
        for sent in re.split(r"(?<=[.!?])\s+", para):
            if sent.strip():
                acc["sentence"]["candidates"] += 1
                _test_span(sent.strip(), acc["sentence"])


def _test_span(text: str, u: dict[str, Any]) -> None:
    sup, unc = [], False
    for rid, rule in RULES.items():
        st = rule.match(text, {}).status
        if st == SUPPORTED:
            sup.append(rid)
        elif st == UNCERTAIN:
            unc = True
    if sup:
        u["supported_by_any_rule"] += 1
        for rid in sup:
            u["supported_by_rule"][rid] += 1
    elif unc:
        u["form_matched_but_guarded_uncertain"] += 1


def _new() -> dict[str, Any]:
    return {"examples": 0, "with_expected_output": 0, "structure_ok_one_prompt_one_output_line": 0, "single_expression": 0, "eligible_single_call_plain_name": 0, "grammar_compatible_arguments": 0, "accepted_by_parser": 0,
            "accepted_callable_defined_in_same_module": 0, "reject_codes": Counter(), "reject_stage": Counter()}


def _funnel(ex: doctest.Example, acc: dict[str, Any], local_defs: set[str] | None) -> None:
    acc["examples"] += 1
    if ex.want.strip():
        acc["with_expected_output"] += 1
    r = analyze(_span(ex))
    if isinstance(r, DocExample):
        for k in ("structure_ok_one_prompt_one_output_line", "single_expression", "eligible_single_call_plain_name", "grammar_compatible_arguments", "accepted_by_parser"):
            acc[k] += 1
        if local_defs is not None and r.symbol in local_defs:
            acc["accepted_callable_defined_in_same_module"] += 1
        return
    assert isinstance(r, Reject)
    acc["reject_codes"][r.code] += 1
    acc["reject_stage"][r.stage] += 1
    i = STAGE_ORDER.index(r.stage)  # the stage that failed: all earlier stages passed
    if i >= 1:
        acc["structure_ok_one_prompt_one_output_line"] += 1
    if i >= 2:
        acc["single_expression"] += 1
    if i >= 3:
        acc["eligible_single_call_plain_name"] += 1
    if i >= 4:
        acc["grammar_compatible_arguments"] += 1


def _finish(acc: dict[str, Any]) -> dict[str, Any]:
    out = {k: (dict(sorted(v.items())) if isinstance(v, Counter) else v) for k, v in acc.items()}
    n = acc["examples"] or 1
    out["accepted_rate_of_examples"] = round(acc["accepted_by_parser"] / n, 6)
    return out


def run(snapshot: Path, expected_sha256: str | None = None) -> dict[str, Any]:
    t0 = time.monotonic()
    digest, nfiles = snapshot_checksum(snapshot)
    if expected_sha256 is not None and digest != expected_sha256:
        raise SystemExit(f"snapshot digest mismatch: {digest} != {expected_sha256}")
    py_all, py_test, py_bad = [], [], []
    for p in sorted(snapshot.rglob("*.py")):
        rel = p.relative_to(snapshot).as_posix()
        if SKIP_DIRS & set(rel.split("/")):
            continue
        (py_test if is_test_path(rel) else py_all).append(rel)
    doc_files = [p.relative_to(snapshot).as_posix() for p in sorted(snapshot.rglob("*")) if p.is_file() and p.suffix in DOC_SUFFIXES and not SKIP_DIRS & set(p.relative_to(snapshot).parts)]
    py = _new()
    raw = {"py_modules_scanned": 0, "py_source_lines": 0, "py_docstrings": 0, "py_docstring_nonblank_lines": 0, "py_modules_with_doctests": 0, "raw_prompt_lines_in_files": 0, "raw_prompt_lines_in_docstrings": 0}
    prose = _new_prose()
    unparsable_docs: list[str] = []
    for rel in py_all:
        text = (snapshot / rel).read_text(encoding="utf-8", errors="replace")
        raw["py_modules_scanned"] += 1
        raw["py_source_lines"] += len(text.splitlines())
        raw["raw_prompt_lines_in_files"] += sum(1 for ln in text.splitlines() if PROMPT_RE.match(ln))
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            py_bad.append(rel)
            continue
        defs = _top_level_defs(tree)
        had = False
        for _, doc in _docstrings(tree):
            raw["py_docstrings"] += 1
            lines = [ln for ln in doc.splitlines() if ln.strip()]
            raw["py_docstring_nonblank_lines"] += len(lines)
            raw["raw_prompt_lines_in_docstrings"] += sum(1 for ln in lines if PROMPT_RE.match(ln))
            try:
                exs = _examples(doc)
            except ValueError:
                unparsable_docs.append(rel)
                continue
            had = had or bool(exs)
            for ex in exs:
                _funnel(ex, py, defs)
            _prose(doc, prose)
        raw["py_modules_with_doctests"] += int(had)
    docf = _new()
    draw = {"doc_files_scanned": len(doc_files), "raw_prompt_lines": 0, "unparsable_files": 0}
    for rel in doc_files:
        text = (snapshot / rel).read_text(encoding="utf-8", errors="replace")
        draw["raw_prompt_lines"] += sum(1 for ln in text.splitlines() if PROMPT_RE.match(ln))
        try:
            exs = _examples(text)
        except ValueError:
            draw["unparsable_files"] += 1
            continue
        for ex in exs:
            _funnel(ex, docf, None)
    res = {
        "census_version": CENSUS_VERSION, "verifier_version": VERSION_4, "parser_version": docexample.PARSER_VERSION,
        "grammar": {"max_source_chars": docexample.MAX_SOURCE_CHARS, "max_output_chars": docexample.MAX_OUTPUT_CHARS, "max_args": docexample.MAX_ARGS, "max_list_items": docexample.MAX_LIST_ITEMS,
                    "max_depth": docexample.MAX_DEPTH, "max_str": docexample.MAX_STR, "max_int": docexample.MAX_INT, "denylist_size": len(docexample.DENY)},
        "snapshot": {"path": str(snapshot), "sha256": digest, "file_count": nfiles, "digest_verified_against": expected_sha256},
        "selection_rules": {"python_modules": "all *.py under the snapshot except any path with a tests/test/testing directory component, a test_*.py / *_test.py name, or conftest.py (and .git/node_modules/__pycache__)",
                            "docstrings": "module, class, function and async-function docstrings via ast (never imported)", "documentation_files": "*.rst and *.md files (examples split by doctest.DocTestParser)",
                            "example_unit": "complete doctest example = prompt (with continuation lines) + expected output, as split by doctest.DocTestParser"},
        "counts": {"snapshot_py_files_total": len(py_all) + len(py_test), "py_files_excluded_as_tests": len(py_test), "py_files_unparsable": py_bad, "py_docstrings_with_unsplittable_doctest": sorted(set(unparsable_docs)),
                   "raw": raw, "python_docstring_examples": _finish(py), "doc_file_examples": _finish(docf), "doc_file_raw": draw},
        "legacy_prose_rules": {"units": "single spans tested against the six frozen rule matchers (`ecv_next2.rules.RULES`): `line` = stripped non-doctest docstring lines; `sentence` = sentences of re-joined non-doctest paragraphs", **{u: {k: (dict(sorted(v.items())) if isinstance(v, Counter) else v) for k, v in d.items()} for u, d in prose.items()}},
        "common_denominator": {"unit": "non-blank docstring lines in non-test modules", "denominator": raw["py_docstring_nonblank_lines"], "legacy_prose_matching_lines": prose["line"]["supported_by_any_rule"], "legacy_prose_matching_sentences": prose["sentence"]["supported_by_any_rule"],
                               "new_parser_accepted_examples": py["accepted_by_parser"], "note": "A legacy prose match consumes one line; an accepted example consumes at least two (prompt + output). The two counts are over different candidate units and are shown against one shared line denominator only for scale; they are not an efficiency or coverage ratio."},
        "limitations": [
            "Static grammar compatibility only: no example was executed, no baseline was run, no output was compared; nothing here shows a documented example is correct, current, applicable to a constraint, or relevant to any defect.",
            "Accepted does not mean usable: the approved symbol must still resolve in the evidence's module, the constraint must name the symbol, and the baseline must agree (disagreement is quarantined, never a defect oracle).",
            "`accepted_callable_defined_in_same_module` is a lexical check (top-level public def/class in the same file); it does not prove importability or that the name is the callable the example intends.",
            "Single snapshot (SymPy 24562) whose documentation is doctest-heavy and symbolic; do not extrapolate to other repositories.",
            "Whether the retrieval pipeline would select a given example as evidence for a constraint is not measured.",
            "Earlier preliminary figures (801 modules, 29,133 prompt lines, 823 compilable, 43 prose matches) came from an ad-hoc scan with different unit definitions and file selection; this census supersedes them. Its counts differ (see `counts`), and the 43 prose matches were NOT reproduced: the authoritative frozen matchers accept 0 single lines and 0 sentences here."],
        "no_execution": True, "model_calls": 0,
    }
    body = json.dumps(res, sort_keys=True)
    res["result_digest_sha256"] = hashlib.sha256(body.encode()).hexdigest()
    res["runtime_seconds"] = round(time.monotonic() - t0, 2)  # excluded from the digest
    return res
