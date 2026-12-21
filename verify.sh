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
native=false
for arg in "$@"; do
    case "$arg" in
        --quick) quick=true ;;
        --exhaustive) deep=true ;;
        --rust-sbf) sbf=true ;;
        --native) native=true ;;
        *) echo "Usage: ./verify.sh [--quick | --exhaustive] [--native] [--rust-sbf]" >&2; exit 2 ;;
    esac
done
if "$quick" && { "$deep" || "$sbf" || "$native"; }; then
    echo "--quick runs only the host checks" >&2
    exit 2
fi

if "$native"; then
    rattle=${RATTLE_HOME:-../rattle/rattle}
    if [ ! -x "$rattle/build/rattle" ]; then
        echo "Set RATTLE_HOME to the upstream rattle/ directory containing build/rattle." >&2
        exit 2
    fi
    rattle=$(cd "$rattle" && pwd)
    if ! command -v bazel >/dev/null 2>&1; then
        echo "Install Bazel 9.3.1 or Bazelisk as bazel. See docs/Rattle.md." >&2
        exit 2
    fi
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

rattlec fmt --check rattle_float.rt portable.rt float.rt decimal.rt radix.rt \
    demo.rt orbits.rt example.rt precision.rt \
    src/status.rt src/common.rt src/small.rt src/wide.rt src/product.rt src/decimal.rt src/radix.rt
rattlec build portable.rt --strict -o "$build/portable.so"
rattlec build example.rt --strict -o "$build/example.so"
rattlec build precision.rt --strict -o "$build/precision.so"
rattlec build demo.rt --strict -o "$build/demo.so" --idl "$build/demo.json"
cmp demo.json "$build/demo.json"
(cd "$build" && python3 "$root/test_vm.py")
cmp trace.js "$build/trace.js"

# Compile one dispatcher containing all 11 formats. The extra logging and
# uniform 128-bit fields are for the tests only.
set --
if "$native"; then
    bazel build --override_module=rattle="$rattle" \
        //:rattle_float //:portable //examples/native //tests:driver
    bazel test --override_module=rattle="$rattle" //tests:api_test
    bazel-bin/portable
    bazel-bin/examples/native/native
    python3 tests/vm_driver.py "$build/check" --bundle rattle_float.rt
    set -- --native "$root/bazel-bin/tests/driver"
else
    python3 tests/vm_driver.py "$build/check" --all
fi
driver="$build/check/driver.so"
if "$native"; then
    python3 tests/verify_targets.py --program "$driver" "$@"
fi
if "$deep"; then
    python3 tests/verify_formats.py --program "$driver" "$@" --samples 1024 --exhaustive
    python3 tests/verify_decimal.py --program "$driver" "$@" --samples 4096
    python3 tests/verify_radix.py --program "$driver" "$@" --samples 1024 --exhaustive
else
    python3 tests/verify_formats.py --program "$driver" "$@"
    python3 tests/verify_decimal.py --program "$driver" "$@"
    python3 tests/verify_radix.py --program "$driver" "$@"
fi

if "$sbf"; then
    (cd tests/sbf && cargo build-sbf --arch v3 --sbf-out-dir "$build/deploy" -- --locked)
    samples=128
    if "$deep"; then samples=1024; fi
    python3 tests/rust_sbf.py --program "$build/deploy/rattle_float_sbf_check.so" --samples "$samples"
fi

echo "All requested checks passed."
