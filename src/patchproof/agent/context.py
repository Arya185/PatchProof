"""Bounded, deduplicated working context for the repair model.

Replaces the Phase 2 "last 8 raw tool outputs" window. Guarantees: file ranges already shown are
never re-sent, repeated searches collapse into one digest entry, and total size is capped by evicting
the OLDEST non-critical material first. The issue, frozen reproducer, current patch attempt and latest
verification result are held outside this ledger and are never evicted or silently truncated.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field


@dataclass
class ContextLedger:
    max_chars: int = 36_000
    code: OrderedDict[tuple[str, int, int], str] = field(default_factory=OrderedDict)
    searches: OrderedDict[str, str] = field(default_factory=OrderedDict)
    symbols: OrderedDict[str, str] = field(default_factory=OrderedDict)
    evicted: int = 0

    # ------------------------------------------------------------------ queries
    def covers(self, path: str, start: int, end: int) -> tuple[int, int] | None:
        """Return the shown range containing [start, end], if any."""
        for (p, s, e), _ in self.code.items():
            if p == path and s <= start and end <= e:
                return s, e
        return None

    # ------------------------------------------------------------------ updates
    def add_code(self, path: str, start: int, text: str, requested_end: int | None = None) -> None:
        n = len(text.splitlines()) or 1
        end = start + n - 1
        if requested_end is not None and requested_end > end:
            end = requested_end  # the file ended early: the whole requested range is now covered
        if self.covers(path, start, end):
            self._touch(path, start, end)
            return
        for key in [k for k in self.code if k[0] == path and start <= k[1] and k[2] <= end]:
            del self.code[key]  # the new range subsumes older, smaller ones
        self.code[(path, start, end)] = text
        self._trim()

    def _touch(self, path: str, start: int, end: int) -> None:
        for key in self.code:
            if key[0] == path and key[1] <= start and end <= key[2]:
                self.code.move_to_end(key)
                return

    def add_search(self, key: str, result: str) -> None:
        self.searches.pop(key, None)
        lines = result.splitlines()
        shown = "\n".join(lines[:30]) + (
            f"\n... ({len(lines) - 30} more lines)" if len(lines) > 30 else ""
        )
        self.searches[key] = shown or "(no matches)"
        self._trim()

    def add_symbol(self, key: str, rendered: str) -> None:
        self.symbols.pop(key, None)
        self.symbols[key] = rendered
        self._trim()

    def size(self) -> int:
        return (
            sum(len(v) for v in self.code.values())
            + sum(len(v) + len(k) for k, v in self.searches.items())
            + sum(len(v) for v in self.symbols.values())
        )

    def _trim(self) -> None:
        while self.size() > self.max_chars:
            for store in (self.searches, self.symbols, self.code):  # cheapest-to-recompute first
                if len(store) > (1 if store is self.code else 0):
                    store.popitem(last=False)
                    self.evicted += 1
                    break
            else:
                return

    # ------------------------------------------------------------------ rendering
    def render(self) -> str:
        parts: list[str] = []
        if self.symbols:
            parts.append("### Symbol lookups (definitions, class outlines, bases)")
            parts.extend(self.symbols.values())
        if self.searches:
            parts.append("### Search digest")
            parts.extend(f"- search {k}:\n{v}" for k, v in self.searches.items())
        if self.code:
            parts.append(
                "### Source excerpts already shown (line-number prefix `NNNNN| ` is NOT part of the file)"
            )
            for (p, s, e), text in self.code.items():
                numbered = "\n".join(f"{s + i:>5}| {ln}" for i, ln in enumerate(text.splitlines()))
                parts.append(f'<excerpt path="{p}" lines="{s}-{e}">\n{numbered}\n</excerpt>')
        if self.evicted:
            parts.append(
                f"(note: {self.evicted} older context item(s) were evicted to stay within budget; re-read if needed)"
            )
        return "\n".join(parts) if parts else "(nothing inspected yet)"
