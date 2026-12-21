# API and representation

[日本語](API.ja.md) · [Format table](../README.md#choose-a-format) · [Tests and measurements](verification.md)

The [native Rattle package](Rattle.md#dependency) and the Rust crate both re-export formats at the crate root. For example, write `use rattle_float::{d64, f64, flags, rounding};`. To keep access to the built-in `f64`, import the library module as `f64 as binary64`.

For the [single-file module](Rattle.md#portable), write `mod rattle_float;`, then `use rattle_float::float::{f64, flags, rounding};` and `use rattle_float::decimal::d64;`. A Solana program using the individual files can keep `mod float;` and `mod decimal;`.

Everything below works on the format’s unsigned storage word, called `T` here. Arithmetic is stateless.

## Common operations

| Call | Result |
| --- | --- |
| `add(a,b)`, `sub(a,b)`, `mul(a,b)`, `div(a,b)` | Basic arithmetic |
| `sqrt(x)`, `recip(x)` | Square root and 1/x |
| `mul_add(a,b,c)` | Fused a × b + c with a single rounding, including cancellation |
| `hypot(x,y)` | √(x² + y²) with a single rounding and full intermediate range |
| `rem(a,b)` | a − n × b with n truncated toward zero |
| `remainder(a,b)` | a − n × b with n rounded to nearest, ties to even |
| `trunc(x)`, `floor(x)`, `ceil(x)` | Integral value in format T |
| `round(x)`, `round_ties_even(x)` | Nearest integral value with ties away from zero or to even |
| `min(a,b)`, `max(a,b)` | Prefer a number over NaN. Prefer −0 for min and +0 for max |
| `neg(x)`, `abs(x)`, `copysign(a,b)` | Edit only the sign bit. The last copies b’s sign onto a |
| `eq(a,b)`, `lt(a,b)`, `le(a,b)` | Numeric comparison, false for unordered inputs. Both zeros are equal |
| `next_up(x)`, `next_down(x)` | Adjacent representable number in the indicated direction |
| `is_zero`, `is_subnormal`, `is_normal`, `is_finite` | Classify one word, returning `bool` |
| `is_infinite`, `is_nan`, `is_signaling_nan`, `is_sign_negative` | Classify special values and read the raw sign |

Use `ZERO`, `NEG_ZERO`, `ONE`, `EPSILON`, `MIN_SUBNORMAL`, `MIN_POSITIVE` (smallest positive normal), `MIN` (most negative finite), `MAX`, `NAN`, `PI`, `TAU` and `E`. All formats except `e4m3fn` also have `INFINITY` and `NEG_INFINITY`. `EPSILON` is the distance from 1 to the next larger value.

## Rounding and flags

By default arithmetic rounds to nearest, ties to even. Append `_round` and pass a final `mode: u8` to receive `(T, u8)`. This applies to `add`, `sub`, `mul`, `div`, `sqrt`, `mul_add`, `hypot`, scaling, integer and ratio inputs, format conversions, `from_parts` and `quantize`. For a directed reciprocal use `div_round(ONE, x, mode)`.

`round_integral(x, mode)`, `rem_status(a,b)` and `remainder_status(a,b)` also return a result and status. The two residue operations use their own fixed quotient rules even when the full quotient would exceed the format’s precision.

| `rounding` constant | Code | Meaning |
| --- | ---: | --- |
| `NEAREST_EVEN` | 0 | Nearest, ties to an even final digit |
| `TO_ZERO` | 1 | Toward zero |
| `DOWN` | 2 | Toward −∞ |
| `UP` | 3 | Toward +∞ |
| `NEAREST_AWAY` | 4 | Nearest, ties away from zero |

| `flags` bit | Value | Meaning |
| --- | ---: | --- |
| `INEXACT` | 1 | Rounded value differs from the exact value |
| `UNDERFLOW` | 2 | Tiny and inexact result |
| `OVERFLOW` | 4 | Rounded exponent exceeds the finite range |
| `DIV_BY_ZERO` | 8 | Finite nonzero value divided by zero |
| `INVALID` | 16 | Invalid operation, signaling NaN or unsupported rounding mode |

Flags are per operation. A caller can accumulate them with bitwise OR. For example, use `if status & flags::INEXACT != 0 { ... }`. Overflow also sets `INEXACT` and produces infinity or the largest finite value in the selected direction. Binary tininess is tested after rounding to full precision with an unbounded exponent. Decimal tininess follows General Decimal Arithmetic and is tested before rounding. An exact subnormal raises no flag. Invalid operations such as 0/0 or √(−1) return a canonical quiet NaN.

## Creating and converting values

- `from_i8` through `from_i128` and `from_u8` through `from_u128` accept the corresponding 8-, 16-, 32-, 64- or 128-bit integer. `to_i8` through `to_u128` truncate toward zero and return `Option<integer>`. Nonfinite inputs and out-of-range truncated results return `None`. Unsigned output rejects negative values except −0.
- `from_ratio(n: i64,d: i64)`, `from_ratio_u64`, `from_ratio_i128` and `from_ratio_u128` round the exact fraction once. For example `f64::from_ratio(1, 10)` creates the nearest binary64 representation of 0.1.
- Use the **destination** module for each same-radix conversion, for example `f128::from_f16(x)`, `bf16::from_f80(x)` or `d32::from_d128(x)`. There are 56 binary and 6 decimal directions.
- For the other 48 directions, write `use rattle_float::radix;`. With individual files, include [radix.rt](../radix.rt) and write `mod float; mod decimal; mod radix;`. Use `radix::d64_to_f128(x)` or `radix::f128_to_d32_round(x, rounding::DOWN)`. The function name starts with the source format. Each operation rounds only at the destination precision. Binary-to-decimal conversions of exact integers prefer exponent zero. For exact fractions, trailing fractional zeros are removed. Inexact results keep the available precision.
- The [combined example](../precision.rt) converts 1.000000059604644775390625000000001 directly from `d128` to `f32`, yielding `0x3f800001`. A preliminary conversion to `f64` produces an exact halfway value, which rounds to `0x3f800000` in `f32` under nearest-even.
- Sign edits preserve all other bits. Arithmetic with NaNs canonicalizes payloads. In `hypot` an infinity takes precedence over a quiet NaN. Signaling NaNs raise `INVALID` in status-returning operations. A zero times infinity product in `mul_add` is invalid even with a quiet NaN addend.
- Compare using the numeric functions. Bitwise equality distinguishes the two zeros and the different decimal encodings of equal numbers.

### Binary

`MANTISSA_DIGITS` gives precision including the leading bit. `from_parts(negative: bool, coefficient: u128, e: i32)` rounds the signed coefficient times 2<sup>e</sup>. For example, `f128::from_parts(false, 1, -112)` equals `f128::EPSILON`. `scalbn(x,n: i32)` multiplies by 2ⁿ. For finite nonzero x, `frexp(x)` returns `(m,e)` with 0.5 ≤ |m| < 1 and x = m × 2ᵉ.

- `f80` uses the x87 layout. Sign is bit 79, exponent bits 78–64, explicit integer bit 63, fraction bits 62–0. The upper 48 bits of the `u128` must be zero. `canonicalize` maps pseudo-denormals to their ordinary encoding. Unsupported encodings, including nonzero padding, enter arithmetic as signaling NaNs. `is_canonical` checks the input.
- `e4m3fn` uses the finite-only, signed-zero FP8 variant with maximum 448. Both sign variants of 0x7f represent NaN. Overflow toward the finite range clamps to ±448. Other overflows produce NaN. Division by zero of a finite nonzero value produces NaN with `DIV_BY_ZERO`. Converting infinity into this format is invalid. `next_up(MAX)` and `next_down(MIN)` stay at the endpoints.
- `e5m2` includes infinities and reaches 57,344. The FP8 layouts differ from the FNUZ variants.

### Decimal

`d32`, `d64` and `d128` encode a decimal coefficient as a binary integer (BID). Use a BID-aware reader. DPD uses a different bit layout.

| Format | `DIGITS` | `MIN_QUANTUM` | `MAX_QUANTUM` | Normal adjusted exponent |
| --- | ---: | ---: | ---: | --- |
| `d32` | 7 | −101 | 90 | −95 to 96 |
| `d64` | 16 | −398 | 369 | −383 to 384 |
| `d128` | 34 | −6176 | 6111 | −6143 to 6144 |

`from_parts(negative: bool, coefficient: u128, q: i32)` rounds (−1)ˢ × coefficient × 10<sup>q</sup>, with s equal to 1 for a negative input. `coefficient(x)` and `exponent(x)` return `Option<u128>` and `Option<i32>`. Both are `None` for nonfinite values.

- `quantize(x,q)` requests an exact storage exponent. `quantize_round(x,-2,mode)` rounds to hundredths. An exponent outside the table, infinity or a coefficient that cannot fit returns NaN with `INVALID`. Quantize never raises underflow.
- `scaleb(x,n: i32)` multiplies by 10ⁿ. For finite nonzero x, `frexp10(x)` returns `(m,e)` with 0.1 ≤ |m| < 1 and x = m × 10ᵉ.
- `normalize(x)` removes trailing coefficient zeros as far as the upper exponent permits. Zero normalizes to exponent 0. `canonicalize(x)` re-encodes the same quantum and treats out-of-range BID coefficients as zero. `d64::ZERO` has exponent 0, while an all-zero word has exponent −398.
- Exact addition and subtraction prefer the lesser input exponent, multiplication prefers their sum and division their difference. Square root prefers the input exponent halved and rounded down. `hypot` and the finite remainders prefer the lesser exponent. Equivalent encodings can have different numbers of trailing zeros.

## Wire and client APIs

Each field is the little-endian integer word of the width shown in the [format table](../README.md#choose-a-format). Both `f80` and `f128` use 16 bytes. Keep JavaScript bit patterns in `BigInt`. Provide decimal strings of at most 20,000 characters, with optional sign, point and exponent. `Infinity`, `Inf`, `NaN` and `sNaN` are accepted.

```python
import rattle_float as rf

a, status = rf.encode_status("0.1", "d128")
b, converted = rf.convert(a, "d128", "f128", rf.NEAREST_EVEN)
assert status == 0 and converted == rf.INEXACT
p = rf.ALL_FORMATS["f128"]
assert p.from_wire(p.wire(b)) == b
print(p.literal(b), rf.decode(b, "f128"), rf.exact(b, "f128"))
```

```js
const rf = require("./float.js");
const a = rf.encode("0.1", "d128");
const b = rf.convert(a.bits, "d128", "f128", rf.rounding.NEAREST_EVEN);
const bytes = rf.wire(b.bits, "f128");
console.log(rf.fromWire(bytes, "f128") === b.bits, b.flags === rf.flags.INEXACT);
```

Python `encode` returns the word alone. JavaScript `encode` and `convert` return `{bits, flags}`. `decode` produces a decimal that round-trips under nearest-even for canonical finite values. `exact` gives all digits and can be much longer. JavaScript `difference(text,bits,format)` displays stored value minus input to six significant digits. It returns `null` for nonfinite or clipped extreme inputs.

### Demo interface

Each [IDL](../demo.json) instruction takes one read-only signing viewer. A single-byte tag precedes the fields. Tags 0–11 are binary32, tags 16–27 binary64. In order they implement add, subtract, multiply, divide, square root, compare, signed input, signed output, orbit, unsigned input, unsigned output and a conversion to the other binary width. Failed integer outputs return error 6000.

Orbit tags are 8 (`f32`), 24 (`f64`), 32 (`f16`), 33 (`bf16`), 34 (`f80`), 35 (`f128`), 36 (`e4m3fn`), 37 (`e5m2`), 38 (`d32`), 39 (`d64`), 40 (`d128`). Send x then y starting from `ONE` and `ZERO`. For storage up to 64 bits, the five log words are next x, next y, projected x, projected y and hit. For wider storage the first log holds next x and y, low word first, then hit. The second log contains the projected pair and zero.

The API implements selected IEEE 754 operations with explicit rounding and status. Its scope excludes arbitrary precision, general transcendental functions, dynamic parsing on chain, trap handlers and a global floating-point environment.
