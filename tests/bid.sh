#!/bin/sh
# Optional differential test. Requires GCC's BID decimal runtime on x86-64 Linux.
set -eu
cd "$(dirname "$0")/.."
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
gcc -Wall -Wextra -O2 -frounding-math -c tests/bid.c -o "$build/bid.o"
test=bid
if [ "${1:-}" = "--radix" ]; then
    shift
    test=radix
    gcc -Wall -Wextra -O2 -frounding-math -c tests/radix.c -o "$build/radix.o"
    # Link the conversions and the common rounding-mode helper together.
    gcc -r "$build/radix.o" "$build/bid.o" -o "$build/both.o"
    mv "$build/both.o" "$build/bid.o"
fi
rustc --edition=2021 -O -C overflow-checks=yes "tests/$test.rs" \
    -C "link-arg=$build/bid.o" -C "link-arg=$(gcc -print-libgcc-file-name)" -o "$build/bid"
if [ "$test" = radix ]; then
    "$build/bid" "$@" > "$build/differences"
    python3 tests/check_casts.py < "$build/differences"
else
    "$build/bid" "$@"
fi
