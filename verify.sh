#!/bin/sh
# Check the sources and reproduce every generated file in a temporary directory.
set -eu
cd "$(dirname "$0")"
root=$PWD
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT

rattlec fmt --check float.rt demo.rt example.rt
rustc --edition=2021 -O -C overflow-checks=yes test_native.rs -o "$build/test-native"
"$build/test-native"
rattlec build example.rt --strict -o "$build/example.so"
rattlec build demo.rt --strict -o "$build/demo.so" --idl "$build/demo.json"
cmp demo.json "$build/demo.json"
(cd "$build" && python3 "$root/test_vm.py")
cmp trace.js "$build/trace.js"
echo "All checks passed."
