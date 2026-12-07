#!/bin/sh
# Stages ONLY the files listed in docs/PUBLICATION_ALLOWLIST.txt (explicit, reviewed). Never uses -A, ., or -f.
# Review `git status` afterwards. This script does not commit or push.
set -eu
cd "$(git rev-parse --show-toplevel)"
while IFS= read -r f; do
  [ -n "$f" ] || continue
  git add -- "$f"
done < docs/PUBLICATION_ALLOWLIST.txt
git status --short | head -50
