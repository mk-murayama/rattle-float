#!/bin/sh
# Link an existing build of Berkeley SoftFloat. No third-party code is vendored.
set -eu
cd "$(dirname "$0")/.."
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
lib=${SOFTFLOAT_LIB:?set SOFTFLOAT_LIB to the absolute path of the x86-64 Linux softfloat.a}
rustc --edition=2021 -O -C overflow-checks=yes tests/softfloat.rs -C "link-arg=$lib" -o "$build/differential"
"$build/differential" "$@"
