#!/usr/bin/env python3
"""Blocks a commit that would add real athlete data.

Used by .githooks/pre-commit (enable once per clone:  git config core.hooksPath .githooks).
Blocked, case-insensitively, among the files staged for commit:
  * AQR MTQPlus reports:            *mtq-plus*report*.pdf  (also mtq_plus / mtqplus spellings)
  * anything under a backup/ folder, docs/assessment/, docs/NeuralGym/, private_media/
Run it by hand to test:  python scripts/check_private_files.py path/one path/two
"""
import fnmatch
import re
import subprocess
import sys

NAME_PATTERNS = ["*mtq-plus*report*.pdf", "*mtq_plus*report*.pdf", "*mtqplus*report*.pdf"]
DIR_PATTERNS = [r"(^|/)backup/", r"^docs/assessment/", r"^docs/neuralgym/", r"(^|/)private_media/"]


def blocked(path):
    p = path.replace("\\", "/").lower()
    base = p.rsplit("/", 1)[-1]
    if any(fnmatch.fnmatch(base, pat) for pat in NAME_PATTERNS):
        return "an AQR MTQPlus report (real athlete data)"
    for pat in DIR_PATTERNS:
        if re.search(pat, p):
            return "a private folder (backup/, docs/assessment/, docs/NeuralGym/, private_media/)"
    return None


def staged():
    out = subprocess.run(["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"], capture_output=True, text=True)
    return [line for line in out.stdout.splitlines() if line.strip()]


def main(argv):
    paths = argv or staged()
    bad = [(p, blocked(p)) for p in paths if blocked(p)]
    if not bad:
        return 0
    print("COMMIT BLOCKED: these files must never be committed:", file=sys.stderr)
    for p, why in bad:
        print(f"  {p}  ({why})", file=sys.stderr)
    print("Unstage them with:  git restore --staged <file>   (they are ignored by .gitignore; do not use git add -f)", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
