#!/bin/bash
# Phase 9.6A isolated release validation. Aborts immediately if the isolation self-test or the preservation verification fails; every later mandatory step
# is recorded with its true exit status; the script exits non-zero if ANY mandatory step failed (no step is masked by a pipe). Cleanup of generated
# artifacts happens only at the very end, only after verifying they are untracked generated output.
# Usage: scripts/validate_release.sh OUT_DIR      (run from the repository root with .venv/bin and node on PATH)
set -u
OUT=${1:?output dir}; mkdir -p "$OUT"; L="$OUT/commands_and_exit_codes.log"; FAILED=()
ISO=(python scripts/validate_isolated.py)
echo "# Phase 9.6A validation: every command except git ran through scripts/validate_isolated.py (credential-free, network denied except loopback, repository write-protected except build/output dirs)" > "$L"
step() { # name, command...
  local name=$1; shift
  echo "\$ [$name] $*" >> "$L"; "$@" >> "$L" 2>&1; local rc=$?; echo "exit=$rc" >> "$L"; echo >> "$L"
  printf '%3s  %s\n' "$rc" "$name"
  [ $rc -eq 0 ] || FAILED+=("$name")
  return $rc
}
# ---- hard gates: abort on failure
step isolation-self-test python scripts/validate_isolated.py --self-test "$OUT/isolation_verification.json" || { echo "ABORT: isolation self-test failed"; exit 2; }
# the self-test's transient write probe: delete only if untracked, not referenced by any manifest and tiny
P=evidence/finalist/phase9_5/validation_outputs/.probe
if [ -e "$P" ]; then
  if git ls-files --error-unmatch "$P" >/dev/null 2>&1; then echo "ABORT: $P is tracked"; exit 2; fi
  # case-insensitive manifest discovery (manifests are named MANIFEST.json, protocol_manifest*.json, finalist_manifest.json, ...); grep rc 0 = referenced, 1 = not referenced, other = error
  MANIFESTS=$(find evidence experiments src dashboard/public \( -iname '*manifest*.json' -o -iname '*amendment*.json' -o -iname '*main_plan*.json' -o -iname '*.sha256' \) -print)
  [ -n "$MANIFESTS" ] || { echo "ABORT: no manifests found to check"; exit 2; }
  echo "$MANIFESTS" | xargs grep -liF -e '.probe' >/dev/null 2>&1; GRC=$?
  if [ $GRC -eq 0 ]; then echo "ABORT: $P is referenced by a manifest"; exit 2; elif [ $GRC -ne 1 ]; then echo "ABORT: manifest search error (rc=$GRC)"; exit 2; fi
  [ "$(wc -c < "$P")" -le 8 ] || { echo "ABORT: $P is not a tiny probe file"; exit 2; }
  rm -f "$P"; echo "removed untracked, manifest-unreferenced probe $P"
fi
step preservation "${ISO[@]}" --allow-write "$OUT" -- python scripts/verify_preservation.py "$OUT/preservation_report.json" || { echo "ABORT: preservation verification failed"; exit 2; }
# ---- mandatory validations
BC="$OUT/builder_check"
step finalist-builder "${ISO[@]}" --allow-write "$OUT" -- python scripts/build_finalist_evidence.py "$BC"
step claim-audit "${ISO[@]}" --allow-write "$OUT" -- python scripts/claim_audit.py "$OUT/claim_audit.json"
step release-audit-patterns "${ISO[@]}" --allow-write "$OUT" -- python scripts/release_audit.py "$OUT/pattern_scan"
step ruff "${ISO[@]}" -- ruff check --no-cache scripts/validate_isolated.py scripts/build_finalist_evidence.py scripts/make_offline_static.py scripts/verify_preservation.py scripts/release_audit.py scripts/claim_audit.py tests/unit/test_release_audit.py tests/unit/test_finalist_evidence.py tests/unit/test_phase9_3_eval.py tests/unit/test_phase9_2_protocol.py tests/unit/test_phase9_2b.py
step pytest "${ISO[@]}" --cwd tests -- python -m pytest unit/test_release_audit.py unit/test_finalist_evidence.py unit/test_phase9_2_protocol.py unit/test_phase9_3_metrics.py unit/test_phase9_3_eval.py unit/test_phase9_2b.py unit/test_ecv_next4.py unit/test_ecv_next4_census.py unit/test_ecv_next4_doc.py unit/test_ecv_next.py unit/test_ecv_next2.py unit/test_ecv_next3.py -p no:cacheprovider -q -rs
step tsc "${ISO[@]}" --cwd dashboard -- npx tsc --noEmit
step vitest "${ISO[@]}" --cwd dashboard -- npx vitest run
step build-normal "${ISO[@]}" --allow-write dashboard/dist-check --cwd dashboard -- npm run build -- --outDir dist-check
step build-static-demo "${ISO[@]}" --cwd dashboard -- sh -c "env VITE_DEMO_MODE=true npx vite build --outDir dist-static --emptyOutDir"
step build-offline "${ISO[@]}" --allow-write dashboard/dist-offline -- python scripts/make_offline_static.py dashboard/dist-static dashboard/dist-offline
# ---- cleanup (end only): remove only verified generated artifacts
safe_rm() { # dir, allowed top-level names (space separated)
  local d=$1; shift; [ -d "$d" ] || return 0
  if git ls-files --error-unmatch "$d" >/dev/null 2>&1 || [ -n "$(git ls-files "$d" 2>/dev/null)" ]; then echo "KEEP $d (contains tracked files)"; return 0; fi
  for e in "$d"/*; do case " $* " in *" $(basename "$e") "*) ;; *) echo "KEEP $d (unexpected entry $(basename "$e"))"; return 0;; esac; done
  rm -rf "$d"; echo "removed generated directory $d"
}
if [ ${#FAILED[@]} -eq 0 ]; then safe_rm "$BC" finalist.json finalist_manifest.json; else echo "retaining $BC because validation failed"; fi
if [ ${#FAILED[@]} -eq 0 ]; then safe_rm dashboard/dist-check index.html assets data; else echo "retaining dashboard/dist-check because validation failed"; fi
# the log must not carry host paths: replace the repository root (and the home directory) with placeholders; the replacement is recorded
sed -i.bak -E "s#$PWD#<repo>#g; s#$HOME#<home>#g; s/[[:space:]]+\$//" "$L" && rm -f "$L.bak" && echo "# host paths replaced by <repo>/<home> placeholders after the run" >> "$L"
echo "# summary" >> "$L"
if [ ${#FAILED[@]} -eq 0 ]; then echo "ALL MANDATORY VALIDATION STEPS PASSED" | tee -a "$L"; exit 0; fi
echo "FAILED STEPS: ${FAILED[*]}" | tee -a "$L"; exit 1
