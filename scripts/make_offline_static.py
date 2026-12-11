#!/usr/bin/env python3
"""Make an offline copy of the static recorded-demo build: remove the external web-font @import (the only external reference) so the page renders with system fonts
and issues no request except same-origin static files. Usage: make_offline_static.py SRC_DIR DST_DIR. Verifies the result has no external URL in HTML/CSS."""

import re
import shutil
import sys
from pathlib import Path

src, dst = Path(sys.argv[1]), Path(sys.argv[2])
if dst.exists():
    shutil.rmtree(dst)
shutil.copytree(src, dst)
for css in (dst / "assets").glob("*.css"):
    t = css.read_text()
    # the font URL itself contains ';' characters, so match up to the closing quote (url("...") or "...")
    t2 = re.sub(r'@import\s*(?:url\(\s*)?(["\'])https?://[^"\']*\1\s*\)?\s*;?', "", t)
    css.write_text(t2)
if "@import" in "".join(c.read_text() for c in (dst / "assets").glob("*.css")):
    raise SystemExit("an @import remains after stripping")
bad = []
for f in list(dst.glob("*.html")) + list((dst / "assets").glob("*.css")):
    t = f.read_text()
    for m in re.finditer(r'(?:href|src)=["\']https?://|url\(\s*["\']?https?://|@import[^;]*https?://', t):
        bad.append(f"{f.name}: {m.group(0)}")
if bad:
    raise SystemExit("external references remain: " + "; ".join(bad))
print("offline static build ready:", dst, "(no external URL in HTML/CSS)")
