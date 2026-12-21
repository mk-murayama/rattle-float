#!/bin/sh
# Build in a temporary directory. No wallet, RPC endpoint or deployment.
set -eu
cd "$(dirname "$0")"
root=$PWD
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT

quick=false
deep=false
sbf=false
for arg in "$@"; do
    case "$arg" in
        --quick) quick=true ;;
        --exhaustive) deep=true ;;
        --rust-sbf) sbf=true ;;
        *) echo "Usage: ./verify.sh [--quick | --exhaustive] [--rust-sbf]" >&2; exit 2 ;;
    esac
done
if "$quick" && { "$deep" || "$sbf"; }; then
    echo "--quick runs only the host checks" >&2
    exit 2
fi

python3 tools/generate.py --check
python3 tools/standalone.py "$build/Rattle-Float.html"
cargo test --offline --locked --target-dir "$build/target"
rustc --edition=2021 -O -C overflow-checks=yes test_native.rs -o "$build/test-native"
"$build/test-native"
rustc --edition=2021 -O -C overflow-checks=yes tests/small.rs -o "$build/test-small"
if "$deep"; then
    "$build/test-small" --exhaustive
else
    "$build/test-small"
fi
python3 tests/test_clients.py
if "$quick"; then
    echo "Host checks passed."
    exit 0
fi

rattlec fmt --check float.rt decimal.rt radix.rt demo.rt orbits.rt example.rt precision.rt \
    src/status.rt src/common.rt src/small.rt src/wide.rt src/product.rt src/decimal.rt src/radix.rt
rattlec build example.rt --strict -o "$build/example.so"
rattlec build precision.rt --strict -o "$build/precision.so"
rattlec build demo.rt --strict -o "$build/demo.so" --idl "$build/demo.json"
cmp demo.json "$build/demo.json"
(cd "$build" && python3 "$root/test_vm.py")
cmp trace.js "$build/trace.js"

# Compile one dispatcher containing all 11 formats. The extra logging and
# uniform 128-bit fields are for the tests only.
python3 tests/vm_driver.py "$build/check" --all
driver="$build/check/driver.so"
if "$deep"; then
    python3 tests/verify_formats.py --program "$driver" --samples 1024 --exhaustive
    python3 tests/verify_decimal.py --program "$driver" --samples 4096
    python3 tests/verify_radix.py --program "$driver" --samples 1024 --exhaustive
else
    python3 tests/verify_formats.py --program "$driver"
    python3 tests/verify_decimal.py --program "$driver"
    python3 tests/verify_radix.py --program "$driver"
fi

if "$sbf"; then
    (cd tests/sbf && cargo build-sbf --arch v3 --sbf-out-dir "$build/deploy" -- --locked)
    samples=128
    if "$deep"; then samples=1024; fi
    python3 tests/rust_sbf.py --program "$build/deploy/rattle_float_sbf_check.so" --samples "$samples"
fi

echo "All requested checks passed."
