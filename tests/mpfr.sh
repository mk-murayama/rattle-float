#!/bin/sh
# Optional native test for 64-bit Linux with the MPFR and GMP development files.
set -eu
cd "$(dirname "$0")/.."
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
rustc --edition=2021 --crate-type=staticlib -O -C overflow-checks=yes tests/mpfr.rs \
    -o "$build/mpfr-helper.a"
cc -Wall -Wextra -std=c11 -O2 tests/mpfr.c "$build/mpfr-helper.a" \
    -lmpfr -lgmp -ldl -lpthread -lm -o "$build/compare"
"$build/compare" "$@"
