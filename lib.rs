//! Integer-only floating-point arithmetic on raw interchange words.
//!
//! The Rust entry point re-exports the same sources that Rattle compiles.
//! Values use integer storage. Call the functions in the desired format's
//! module for arithmetic. Use the `_round` variants to inspect status flags.
//!
//! | Storage | Binary | Decimal |
//! | --- | --- | --- |
//! | `u8` | [e4m3fn], [e5m2] | |
//! | `u16` | [mod@f16], [bf16] | |
//! | `u32` | [mod@f32] | [d32] |
//! | `u64` | [mod@f64] | [d64] |
//! | `u128` | [f80] (low 80 bits), [mod@f128] | [d128] |
//!
//! Use [f64::from_ratio] to construct a binary fraction, [d128::from_parts]
//! to supply a decimal coefficient and exponent, or [radix] to switch bases.
//! Default arithmetic uses [rounding::NEAREST_EVEN]. Each operation returns
//! its own [flags] when requested. No global state or allocation is required.
//!
//! [API reference](https://github.com/mk-murayama/rattle-float/blob/main/docs/API.md)
//! · [日本語](https://github.com/mk-murayama/rattle-float/blob/main/docs/API.ja.md)
//!
//! ```
//! use rattle_float::{d64, f64, f128, flags, rounding};
//!
//! let a = f128::add(f128::ONE, f128::EPSILON);
//! assert_eq!(a, f128::next_up(f128::ONE));
//! assert_eq!(f64::from_f128(a), f64::ONE);
//!
//! let (q, status) = f64::from_ratio_round(1, 10, rounding::NEAREST_EVEN);
//! assert_eq!(q, 0x3fb9_9999_9999_999a);
//! assert_eq!(status, flags::INEXACT);
//!
//! let sum = d64::add(d64::from_ratio(1, 10), d64::from_ratio(2, 10));
//! assert_eq!(sum, d64::from_parts(false, 3, -1));
//! ```

#![no_std]
#![forbid(unsafe_code)]

// Rattle shares these integer kernels with Rust. Its tuple size is limited
// and it has no is_multiple_of method. Run rattlec fmt on the .rt files.
/// Binary interchange formats, BF16, x87 extended and FP8.
#[rustfmt::skip]
#[allow(clippy::too_many_arguments, clippy::manual_is_multiple_of)]
#[path = "float.rt"]
pub mod binary;
/// Decimal interchange formats with binary integer significands (BID).
#[rustfmt::skip]
#[allow(clippy::too_many_arguments, clippy::manual_is_multiple_of)]
#[path = "decimal.rt"]
pub mod decimal;

pub use binary as float;

/// Direct conversions between binary and decimal formats.
#[rustfmt::skip]
#[allow(clippy::manual_is_multiple_of, clippy::needless_return)]
#[path = "radix.rt"]
pub mod radix;

pub use binary::{bf16, e4m3fn, e5m2, f128, f16, f32, f64, f80, flags, rounding};
pub use decimal::{d128, d32, d64};
