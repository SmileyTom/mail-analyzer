#!/bin/sh
# Writes the lock files in requirements/ anew: every package the image and the tests install,
# with its version and checksums. Needs uv (https://docs.astral.sh/uv/).
#
#   tools/lock.sh              # keep the versions that still fit, add what is missing
#   tools/lock.sh --upgrade    # take the newest versions pyproject.toml allows
#
# app.txt    what the app needs (pyproject.toml)
# heic.txt   on top of it for the image built with HEIC=1
# dev.txt    on top of it for the tests
# build.txt  what builds the app's package and the few packages that come as source
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -r "$tmp"' EXIT

compile() {
    uv pip compile --quiet --universal --python-version 3.12 --generate-hashes --no-header \
        --no-annotate "$@"
}

# only what an extra adds: the lines of the full set that app.txt does not have
extra() {
    compile pyproject.toml --extra "$1" -c requirements/app.txt -o "$tmp/$1.txt"
    python3 - "$tmp/$1.txt" requirements/app.txt "requirements/$1.txt" <<'EOF'
import re, sys
full, base, out = sys.argv[1:]
blocks = lambda path: re.split(r"\n(?=\S)", open(path).read().strip())
have = set(blocks(base))
open(out, "w").write("\n".join(b for b in blocks(full) if b not in have) + "\n")
EOF
}

compile pyproject.toml "$@" -o requirements/app.txt
extra heic
extra dev
printf "hatchling\nsetuptools\n" > "$tmp/build.in"
compile "$tmp/build.in" "$@" -o requirements/build.txt
