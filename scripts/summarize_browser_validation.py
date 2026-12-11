#!/usr/bin/env python3
"""Reads the output of browser_validate_static.sh and exits non-zero on any violation (overflow, external request, leak, console error, missing label, action control, wrong denominator)."""
import json
import sys

lines = open(sys.argv[1]).read().splitlines()
bad, n = [], 0
for ln in lines:
    if "console" in ln.lower() and "no console errors" not in ln.lower() and not ln.startswith(("{", "#", "---")) and "ERROR" in ln.upper():
        bad.append(("console", ln[:160]))
    if not ln.startswith("{"):
        continue
    d = json.loads(ln)
    n += 1
    if "overflowPx" in d and (d["overflowPx"] or d["external"] or d["leak"]):
        bad.append(("page", d))
    for t in d.get("tabs", []):
        if t["overflow"] or t["err"] or t["empty"] or t["loading"]:
            bad.append(("tab", d["vp"], t))
    if "tabs" in d and d["count"] != 11:
        bad.append(("tab count", d))
    if "scene3" in d:
        s = d["scene3"]
        if not (s["recordedReplay"] and s["expired"] and s["noNewExport"]) or s["actionButtons"]:
            bad.append(("scene3", s))
    if "finalist" in d:
        f = d["finalist"]
        if not all(ok for _, ok in f["denominators"]) or not (f["incident"] and f["notEstimable"] and f["allThreeConditions"] and f["notVerifiedCharges"]) or f["liveControls"]:
            bad.append(("finalist", f))
    if "workspaceDisabled" in d and (not d["workspaceDisabled"] or d["apiRequests"]):
        bad.append(("workspace", d))
for key in ("after_right", "after_end", "after_right_at_end", "after_home", "after_left_at_start", "after_escape"):
    if not any(key in ln for ln in lines):
        bad.append(("missing keyboard check", key))
if not any('"after_escape":"#/research/finalist"' in ln for ln in lines):
    bad.append(("escape did not return to the Finalist Evidence tab",))
print("BROWSER VALIDATION", "PASS" if not bad else "FAIL", n, "json records")
for b in bad[:12]:
    print("  VIOLATION:", json.dumps(b)[:240])
sys.exit(1 if bad else 0)
