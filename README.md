# Rattle Float

**Integer-only floating point for [upstream Rattle](https://github.com/anthropics/rattle), [Rattle on Solana](https://github.com/RattleSolana/rattlec) and Rust.** Choose from eight binary and three decimal formats. Convert directly in all 110 directions. The arithmetic uses no heap, floating-point instructions, system calls or external dependencies.

[日本語](README.ja.md) · [Download ZIP](https://github.com/mk-murayama/rattle-float/archive/refs/heads/main.zip) · [Rattle setup](docs/Rattle.md#english) · [API](docs/API.md) · [Verification](docs/verification.md) · [MIT](LICENSE)

## Choose a format

- **`f64`** is a good starting point for geometry. It has the precision of JavaScript `Number` and a typical Python `float`. Try `f32` when storage is tight.
- **`f128`** carries 113 significant bits, about 34 decimal digits. It preserves increments as small as 2⁻¹¹² at 1.
- **`d64` and `d128`** represent `0.1` exactly. Pass a decimal string or an integer coefficient and a power of ten. Converting an existing `f64` preserves its earlier approximation.

| Rattle module | Format | Storage | Precision | Smallest positive value |
| --- | --- | --- | ---: | ---: |
| `f128` | binary128 | `u128` | 113 bits | 2⁻¹⁶⁴⁹⁴ |
| `f80` | x87 extended | low 80 bits of `u128` | 64 bits | 2⁻¹⁶⁴⁴⁵ |
| `f64` | binary64 | `u64` | 53 bits | 2⁻¹⁰⁷⁴ |
| `f32` | binary32 | `u32` | 24 bits | 2⁻¹⁴⁹ |
| `f16` | binary16 | `u16` | 11 bits | 2⁻²⁴ |
| `bf16` | bfloat16 | `u16` | 8 bits | 2⁻¹³³ |
| `e4m3fn` | FP8 E4M3FN | `u8` | 4 bits | 2⁻⁹ |
| `e5m2` | FP8 E5M2 | `u8` | 3 bits | 2⁻¹⁶ |
| `d128` | decimal128 BID | `u128` | 34 digits | 10⁻⁶¹⁷⁶ |
| `d64` | decimal64 BID | `u64` | 16 digits | 10⁻³⁹⁸ |
| `d32` | decimal32 BID | `u32` | 7 digits | 10⁻¹⁰¹ |

Each format represents every integer from −radixᵖ through +radixᵖ, where p is the precision in the table. Precision is finite. For example, `d128` rounds 1/3. Keep token balances in integer base units.

## Start with Rattle

[Download `rattle_float.rt`](https://raw.githubusercontent.com/mk-murayama/rattle-float/main/rattle_float.rt) and place it next to your program. The [two-file example](portable.rt) uses the same sources on native Rattle and Solana. It checks that decimal `0.1 + 0.2` is exactly `0.3` and that converting the sum to binary64 sets `INEXACT`.

```rust
mod rattle_float;
use rattle_float::decimal::d64;
use rattle_float::float::{f64, flags, rounding};
use rattle_float::radix;
```

| Target | From the repository root | Entry point |
| --- | --- | --- |
| [Upstream Rattle](https://github.com/anthropics/rattle) on x86-64 Linux | `bazel run //:portable` | `main` |
| [Rattle for Solana](https://github.com/RattleSolana/rattlec) 0.4.0 | `rattlec build portable.rt --strict -o portable.so` | `entrypoint` |

Native builds expect the [upstream compiler](docs/Rattle.md#setup) in `../rattle/rattle/build/rattle`. For another location, use `bazel run --override_module=rattle="$RATTLE_HOME" //:portable`. Success returns zero. The Solana command builds the program. Run `./verify.sh` to execute it in LiteSVM.

### Native Rattle package

Use the [Bazel dependency](docs/Rattle.md#dependency) `@rattle_float//:rattle_float` to import formats directly. The [native example](examples/native/src/main.rt) runs with `bazel run //examples/native`. The library depends only on `core`.

```rust
use rattle_float::{d64, f64 as binary64, flags, radix, rounding};

fn price() -> u64 {
    let amount = d64::from_parts(false, 3, -1);
    let (bits, status) = radix::d64_to_f64_round(amount, rounding::NEAREST_EVEN);
    assert_eq!(status, flags::INEXACT);
    assert_eq!(bits, binary64::from_ratio(3, 10));
    bits
}
```

The built-in `f64` can read the result with `f64::from_bits(price())`. The library functions take unsigned storage words on both targets. Use `binary64::add(a, b)` for a floating-point sum. The operator `a + b` adds the integer words.

### Individual modules on Solana

Copy [float.rt](float.rt) for binary, [decimal.rt](decimal.rt) for decimal, or both next to your program. This example uses the same functions with Solana logging.

```rust
#![dialect(Rust)]
mod float;
mod decimal;
use float::{f64, f128, rounding};
use decimal::d64;

fn entrypoint() -> u64 {
    let next = f128::add(f128::ONE, f128::EPSILON);
    let (narrow, status) = f64::from_f128_round(next, rounding::NEAREST_EVEN);
    let tenth = d64::from_parts(false, 1, -1);
    let sum = d64::add(tenth, d64::from_ratio(2, 10));
    sol::log_u64(next as u64, (next >> 64) as u64, narrow, status as u64, sum);
    0
}
```

The first two log words hold the low and high halves of 1 + 2⁻¹¹². Narrowing produces exactly 1 in `f64` and sets `INEXACT`. The last word holds the decimal value 0.3.

To convert between binary and decimal on Solana, copy [radix.rt](radix.rt) alongside both modules and add `mod radix;`. For example, `radix::d64_to_f128(tenth)` converts the exact decimal tenth directly to binary128. Each conversion rounds once. Binary-only and decimal-only programs can omit this file.

Build the [binary example](example.rt) with `float.rt` or the [combined example](precision.rt) with all three files. The latter also demonstrates how rounding twice through `f64` can change the final `f32` by one step.

```sh
rattlec build example.rt --strict -o example.so
rattlec build precision.rt --strict -o precision.so
```

## Use the same code in Rust

The [`no_std` crate](lib.rs) re-exports the same generated modules. Add it to a Rust or Solana Rust project with Cargo.

```sh
cargo add rattle-float --git https://github.com/mk-murayama/rattle-float
```

```rust
use rattle_float::{d64, flags, rounding};

let price = d64::from_parts(false, 1005, -3);  // 1.005
let (cents, status) = d64::quantize_round(price, -2, rounding::NEAREST_EVEN);
assert_eq!(d64::coefficient(cents), Some(100));
assert_eq!(d64::exponent(cents), Some(-2));    // 1.00
assert_eq!(status, flags::INEXACT);

let half = d64::from_parts(false, 5, -1);
assert_eq!(rattle_float::radix::d64_to_f64(half), 0x3fe0_0000_0000_0000);
```

## Compare values and replay an orbit

Extract the ZIP and open [index.html](index.html). If the browser blocks local files, run `python3 -m http.server 8000 --bind 127.0.0.1` in the extracted directory and visit `http://127.0.0.1:8000/`. **Precision lab** calculates locally with integers. Try `0.1`, `1 + 2⁻¹¹²` or `2⁵³ + 1`. Select a format to copy a Rattle literal, little-endian bytes or the complete decimal expansion. Use `python3 tools/standalone.py` to make a single offline HTML file.

[![Precision lab comparing the same decimal input in eleven formats](preview.png)](index.html)

**VM orbit** replays 240 steps per format. [demo.rt](demo.rt) rotates a point by 1.5° using precomputed sine and cosine, projects it into the XY plane and checks for contact with a disk. [test_vm.py](test_vm.py) feeds the VM output into the next instruction. The browser reads [recorded results](trace.js) without a wallet or an RPC connection.

[![First contact at frame 192 in binary128](docs/orbit.png)](index.html#orbit)

| Format | Drift after 240 steps | Contact frames | Peak CU per step |
| --- | ---: | ---: | ---: |
| `f16` | 5.94 × 10⁻² | 192–202 | 5,822 |
| `bf16` | 7.84 × 10⁻² | 192–199 | 5,767 |
| `f32` | 2.63 × 10⁻⁶ | 192–201 | 5,622 |
| `f64` | 3.44 × 10⁻¹⁵ | 192–201 | 6,138 |
| `f80` | 2.18 × 10⁻¹⁸ | 192–201 | 19,287 |
| `f128` | 1.12 × 10⁻³² | 192–201 | 17,260 |
| `d32` | 4.94 × 10⁻⁶ | 192–201 | 33,072 |
| `d64` | 5.06 × 10⁻¹⁵ | 192–201 | 35,321 |
| `d128` | 5.07 × 10⁻³³ | 192–201 | 56,122 |
| `e4m3fn` | 0.5 | none | 6,904 |
| `e5m2` | 0.25 | none | 5,522 |

Drift is the distance of the final **unprojected** state from (1, 0). Both FP8 trajectories stall as the increments round away. CU values are the highest observed in this demo, including dispatch, account checks and logging. Measure your own program and inputs before deployment.

## Client tools

Use strings to avoid rounding the input to a native float. Both [Python](rattle_float.py) and [JavaScript](float.js) support all 110 directed conversions between distinct formats, including binary ↔ decimal.

```sh
python3 rattle_float.py all 0.1
python3 rattle_float.py f128 -1e-4932 --round down
python3 rattle_float.py f64 0x3fb999999999999a --exact
python3 rattle_float.py d128 0x3fb999999999999a --from f64
```

```js
const rf = require("./float.js");
const {bits, flags} = rf.encode("0.1", "f128");
const bytes = rf.wire(bits, "f128");
console.log(rf.literal(bits, "f128"), flags);
console.log(rf.decode(rf.fromWire(bytes, "f128"), "f128"));
```

## Verify

```sh
# Host tests with Rust, Python 3.12 and Node 22+
./verify.sh --quick

# Solana rattlec and LiteSVM
cargo install --locked --git https://github.com/RattleSolana/rattlec --rev eee9c6df9c64ac21383cff5d95dbcc9b195991e5 rattlec
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
./verify.sh

# Also run the same requests through upstream Rattle
RATTLE_HOME=../rattle/rattle ./verify.sh --native
```

See [verification and benchmarks](docs/verification.md) for the optional Cargo SBF build, exhaustive checks, browser tests and comparisons against Berkeley SoftFloat, MPFR and GCC. The [Rattle Kit check](docs/verification.md#rattle-kit) also tests IDL compatibility and replays the demo using Rattle Wire. Edit the kernels in [src/](src/) and run `python3 tools/generate.py` to regenerate the distributable modules.

The [API reference](docs/API.md) describes rounding, exceptional values, supported IEEE 754 operations and wire conventions. This independent project has no security audit. [Report an issue](https://github.com/mk-murayama/rattle-float/issues).
