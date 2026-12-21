# Rattle Float

**Single and double precision for Solana programs written in [Rattle](https://github.com/RattleSolana/rattlec).** Copy [float.rt](float.rt) into your project. The module implements binary32 and binary64 arithmetic with integer operations only. It has no external dependencies and uses no syscalls.

[日本語](README.ja.md) · [Download ZIP](https://github.com/mk-murayama/rattle-float/archive/refs/heads/main.zip) · [Example](example.rt) · [API](#api) · [Verify](#verify)

## Try double precision

What happens when you add 2⁻⁵² to 1? Double precision gives the next representable number above 1. Rounding it to single precision gives 1 again.

```rust
#![dialect(Rust)]
mod float;
use float::{f32, f64};

fn entrypoint() -> u64 {
    let step = f64::div(f64::ONE, f64::from_u64(1u64 << 52));
    let next = f64::add(f64::ONE, step);
    let rounded = f32::from_f64(next);
    sol::log_u64(next, rounded as u64, 0, 0, 0);
    0
}
```

Build with `rattlec build example.rt --strict -o example.so`. In LiteSVM the first two log words are `0x3ff0000000000001` (1.0000000000000002) and `0x3f800000` (1.0).

| Module | Storage | Significand | Exact consecutive integers | Decimal digits for a round trip |
| --- | --- | ---: | --- | ---: |
| `f32` | `u32` | 24 bits | −2²⁴ through 2²⁴ | 9 |
| `f64` | `u64` | 53 bits | −2⁵³ through 2⁵³ | 17 |

`f64` has the precision of JavaScript Number and the usual Python float. The two modules consume **IEEE 754 bit patterns**. Use `f64::from_i64(3)` for 3.0. Passing the raw integer `3` to `f64::add` instead means 3 × 2⁻¹⁰⁷⁴. Ordinary Rattle operators on the stored words still perform integer arithmetic.

## Replay the same orbit at both precisions

Download the ZIP, extract it and open [index.html](index.html) in a modern browser. Pause and switch precision to compare raw bits and compute units at the same frame. **Jump to first contact** goes to frame 192. Both runs detect contact through frame 201.

[![Rattle Float showing the orbit, binary64 coordinates and compute units](preview.png)](index.html)

[demo.rt](demo.rt) rotates a point by 1.5° per instruction using precomputed sine and cosine. It tilts the unit circle, applies perspective projection and checks whether the projected point lies in a disk. [test_vm.py](test_vm.py) submits the previous state to LiteSVM for every step. The browser replays the [recorded coordinates and results](trace.js) offline. No wallet, network, or deployment is needed for playback.

| Observation over 240 steps | binary32 | binary64 |
| --- | ---: | ---: |
| Distance of the final unprojected state from (1, 0) | 2.63 × 10⁻⁶ | 3.70 × 10⁻¹⁵ |
| Highest CU for a single orbit step | 5,713 | 6,318 |

## API

| Operation | Single precision | Double precision |
| --- | --- | --- |
| Constants | `ZERO`, `ONE`, `PI`, `INFINITY`, `NAN` | Same names |
| Arithmetic | `add(a,b)`, `sub(a,b)`, `mul(a,b)`, `div(a,b)`, `sqrt(x)` | Same names |
| Sign and classification | `neg(x)`, `abs(x)`, `is_finite(x)`, `is_nan(x)` | Same names |
| Numeric comparisons | `eq(a,b)`, `lt(a,b)`, `le(a,b)` | Same names |
| From integers | `from_i32(n)`, `from_u32(n)` | `from_i64(n)`, `from_u64(n)` |
| To integers, returning `Option` | `to_i32(x)`, `to_u32(x)` | `to_i64(x)`, `to_u64(x)` |
| Change precision | `f32::from_f64(x)` | `f64::from_f32(x)` |

- Arithmetic rounds once to nearest, ties to even. Subnormals, signed zero and infinities are supported. Finite nonzero values divided by zero produce signed infinity. Invalid operations such as 0/0 and square root of a negative number produce a quiet NaN.
- Arithmetic and precision changes canonicalize NaNs to `0x7fc00000` or `0x7ff8000000000000`. Sign operations preserve the payload. All three comparisons return false for NaN. Both zeros compare equal.
- Integer output truncates toward zero. Non-finite values and out-of-range results return `None`. Unsigned conversions reject negative inputs except −0. The integer 2⁶⁴−1 rounds up to 2⁶⁴ in binary64, so converting it back to `u64` returns `None`.
- This is an arithmetic subset of IEEE 754. It provides one rounding mode and no floating-point exception flags. Decimal fractions such as 0.1 are approximate. Keep exact token amounts in integer base units. Review your own compute budget and test before deployment. This project has no security audit.

### Passing values from a client

The [demo IDL](demo.json) uses little-endian integer fields. A client can write the float directly into the same bytes. For example, this JavaScript builds the data for `add64(0.1, 0.2)`.

```js
const data = new Uint8Array(17);
data[0] = 16;
const view = new DataView(data.buffer);
view.setFloat64(1, 0.1, true);
view.setFloat64(9, 0.2, true);
```

All demo instructions take a signing viewer. The first log word here is `0x3fd3333333333334` (0.30000000000000004). To decode a 64-bit log word, use `BigInt(hex)` and `DataView.setBigUint64`, then `getFloat64` with the same byte order. Converting the bit pattern to a JavaScript Number first can lose low bits.

Tags 0–11 select single precision. Add 16 for double precision. In order they perform add, subtract, multiply, divide, square root, compare, signed input, signed output, orbit, unsigned input, unsigned output and precision change. Failed integer outputs return error 6000.

## Verify

From a checkout with Git, Rust and Python 3.12 on Linux, install the pinned compiler and LiteSVM bindings.

```sh
cargo install --locked --git https://github.com/RattleSolana/rattlec --rev eee9c6df9c64ac21383cff5d95dbcc9b195991e5 rattlec
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
./verify.sh
```

1. [Native tests](test_native.rs) compile the same `float.rt` as Rust. They compare 10 million deterministic input pairs per format against host `f32` and `f64`, with half the pairs restricted to zeros and subnormals.
2. [VM tests](test_vm.py) run the compiled sBPF v3 programs. They check the example, 58,512 arithmetic, comparison and conversion cases, and all 480 orbit steps. The script also compares regenerated IDL and playback data byte for byte.

| Peak observed CU | Add | Subtract | Multiply | Divide | Square root |
| --- | ---: | ---: | ---: | ---: | ---: |
| binary32 | 910 | 918 | 862 | 870 | 693 |
| binary64 | 949 | 954 | 935 | 1,075 | 1,491 |

Measurements include dispatch, account checks and logging in the demo on the pinned toolchain. These are sample maxima. Inputs, compiler version and calling program affect cost.

[MIT](LICENSE) · [Report an issue](https://github.com/mk-murayama/rattle-float/issues)
