#!/bin/sh
# Make a per-version work copy of an adapter: work/<lib>-<version>/ (adapter files only; no vendor/, node_modules/,
# .venv/). Pin the library version in the copy afterwards (Gemfile / package.json / requirements.txt), see D12b-build.md.
# Strict on purpose: an empty or odd lib/version once produced stray "<version>-/<lib>/" folders in the repo root.
# Usage: experiments/historical/mkwork.sh <lib> <version> [suffix]     e.g. mkwork.sh resque 3.1.0
set -eu
[ $# -ge 2 ] || { echo "usage: $0 <lib> <version> [suffix]" >&2; exit 2; }
lib=$1; ver=$2; suf=${3:-}
case $lib in ''|*/*|.*) echo "bad lib: '$lib'" >&2; exit 2;; esac
case $ver in [0-9]*.[0-9]*) ;; *) echo "bad version: '$ver'" >&2; exit 2;; esac
case $suf in */*) echo "bad suffix: '$suf'" >&2; exit 2;; esac
root=$(cd "$(dirname "$0")/../.." && pwd)
src=$root/adapters/$lib; dst=$root/experiments/historical/work/$lib-$ver${suf:+-$suf}
[ -d "$src" ] || { echo "no adapter: $src" >&2; exit 2; }
[ -e "$dst" ] && { echo "exists: $dst" >&2; exit 1; }
mkdir -p "$dst"
rsync -a --exclude vendor --exclude node_modules --exclude .venv --exclude __pycache__ "$src/" "$dst/"
echo "$dst"
