//! Fast public API checks, also runnable with cargo test alone.
use rattle_float::{bf16, d128, d32, d64, e4m3fn, e5m2, f128, f16, f32, f64, f80, flags, rounding};

macro_rules! common {
    ($f:ident) => {{
        let (zero, one) = ($f::ZERO, $f::ONE);
        assert!($f::eq(zero, $f::NEG_ZERO));
        assert!($f::is_zero($f::NEG_ZERO));
        assert!($f::is_subnormal($f::MIN_SUBNORMAL));
        assert!($f::is_normal($f::MIN_POSITIVE));
        assert!($f::is_normal($f::MAX));
        assert!($f::is_nan($f::NAN));
        assert!(!$f::is_signaling_nan($f::NAN));
        assert!(!$f::eq($f::NAN, $f::NAN));
        assert!($f::lt($f::MIN, $f::MAX));
        assert!($f::eq($f::next_up(one), $f::add(one, $f::EPSILON)));
        assert!($f::eq($f::next_down($f::next_up(one)), one));
        assert!($f::eq($f::sqrt($f::from_u8(4)), $f::from_u8(2)));
        assert!($f::eq(
            $f::hypot($f::from_u8(3), $f::from_u8(4)),
            $f::from_u8(5)
        ));
        assert_eq!($f::to_i8($f::rem($f::from_u8(7), $f::from_u8(2))), Some(1));
        assert_eq!(
            $f::to_i8($f::remainder($f::from_u8(7), $f::from_u8(2))),
            Some(-1)
        );
        assert_eq!($f::to_u128($f::NEG_ZERO), Some(0));
        assert_eq!($f::to_u128($f::neg(one)), None);
        assert_eq!($f::to_i128($f::NAN), None);
        assert_eq!($f::div_round(zero, zero, 0), ($f::NAN, flags::INVALID));
        assert_eq!($f::div_round(one, zero, 0).1, flags::DIV_BY_ZERO);
        assert_eq!($f::from_ratio_round(1, 3, 0).1, flags::INEXACT);
        assert_eq!($f::mul_round(one, one, 255), ($f::NAN, flags::INVALID));
        // A separate multiply rounds the tiny remaining square away.
        let eps = $f::EPSILON;
        let a = $f::add(one, eps);
        let b = $f::sub(one, eps);
        let fused = $f::mul_add(a, b, $f::neg(one));
        assert!($f::eq(fused, $f::neg($f::mul(eps, eps))));
        assert!($f::is_zero($f::sub($f::mul(a, b), one)));
    }};
}

macro_rules! binary {
    ($f:ident) => {{
        common!($f);
        let denominator = 1u128 << $f::MANTISSA_DIGITS;
        let numerator = denominator + 1;
        let halfway = |mode| $f::from_ratio_u128_round(numerator, denominator, mode);
        assert_eq!(halfway(rounding::NEAREST_EVEN), ($f::ONE, flags::INEXACT));
        assert_eq!(
            halfway(rounding::NEAREST_AWAY),
            ($f::next_up($f::ONE), flags::INEXACT)
        );
        assert_eq!($f::scalbn($f::ONE, 1), $f::from_u8(2));
        let (m, e) = $f::frexp($f::MIN_SUBNORMAL);
        assert_eq!($f::scalbn(m, e), $f::MIN_SUBNORMAL);
    }};
}

macro_rules! decimal {
    ($f:ident) => {{
        common!($f);
        let price = $f::from_parts(false, 1005, -3);
        let rounded = |mode| $f::quantize_round(price, -2, mode);
        assert_eq!(
            rounded(rounding::NEAREST_EVEN),
            ($f::from_parts(false, 100, -2), flags::INEXACT)
        );
        assert_eq!(
            rounded(rounding::NEAREST_AWAY),
            ($f::from_parts(false, 101, -2), flags::INEXACT)
        );
        assert_eq!(
            $f::quantize_round($f::MAX, -2, 0),
            ($f::NAN, flags::INVALID)
        );
        assert_eq!($f::coefficient(price), Some(1005));
        assert_eq!($f::exponent(price), Some(-3));
        let (m, e) = $f::frexp10(price);
        assert_eq!($f::scaleb(m, e), price);
        assert_eq!($f::normalize($f::from_parts(false, 100, -2)), $f::ONE);
        let sum = $f::add($f::from_ratio(1, 10), $f::from_ratio(2, 10));
        assert_eq!(sum, $f::from_parts(false, 3, -1));
    }};
}

#[test]
fn binary_formats() {
    binary!(e4m3fn);
    binary!(e5m2);
    binary!(f16);
    binary!(bf16);
    binary!(f32);
    binary!(f64);
    binary!(f80);
    binary!(f128);
}

#[test]
fn decimal_formats() {
    decimal!(d32);
    decimal!(d64);
    decimal!(d128);
}

#[test]
fn special_encodings() {
    assert_eq!(e4m3fn::from_u16(448), e4m3fn::MAX);
    assert_eq!(e4m3fn::from_u16(480), e4m3fn::NAN);
    assert_eq!(
        e4m3fn::from_u16_round(480, rounding::TO_ZERO),
        (e4m3fn::MAX, flags::INEXACT | flags::OVERFLOW)
    );
    assert_eq!(f80::canonicalize(1 << 63), f80::MIN_POSITIVE);
    assert!(f80::is_signaling_nan(1 << 80));
    assert_eq!(
        f80::add_round(1 << 80, f80::ONE, 0),
        (f80::NAN, flags::INVALID)
    );
    assert_eq!(d32::from_parts(false, 120, -2), 0x3180_0078);
    assert!(d64::eq(d64::ZERO, 0));
    assert_ne!(d64::ZERO, 0);
    assert_eq!(f64::from_f128(f128::next_up(f128::ONE)), f64::ONE);
    assert_eq!(
        f64::from_u64_round(u64::MAX, rounding::DOWN).0,
        0x43ef_ffff_ffff_ffff
    );
    assert_eq!(f64::to_u64(f64::from_u64(u64::MAX)), None);
}

#[test]
fn single_rounding_between_radices() {
    use rattle_float::radix;
    let mode = rounding::NEAREST_EVEN;
    let tenth = d64::from_parts(false, 1, -1);
    assert_eq!(
        radix::d64_to_f128_round(tenth, mode),
        (0x3ffb_9999_9999_9999_9999_9999_9999_999a, flags::INEXACT)
    );
    assert_eq!(
        radix::f64_to_d64(f64::from_ratio(3, 2)),
        d64::from_parts(false, 15, -1)
    );
    let midpoint = d128::from_parts(false, 1_000_000_059_604_644_775_390_625, -24);
    let above = d128::add(midpoint, d128::EPSILON);
    assert_eq!(radix::d128_to_f32(midpoint), f32::ONE);
    assert_eq!(radix::d128_to_f32(above), f32::next_up(f32::ONE));
    assert_eq!(f32::from_f64(radix::d128_to_f64(above)), f32::ONE);
    assert_eq!(f128::from_parts(false, 1, -112), f128::EPSILON);
    assert_eq!(f128::from_parts(true, 0, i32::MIN), f128::NEG_ZERO);
    assert_eq!(
        radix::f80_to_d32_round(1 << 80, mode),
        (d32::NAN, flags::INVALID)
    );
    assert_eq!(
        radix::d128_to_e4m3fn_round(d128::INFINITY, mode),
        (e4m3fn::NAN, flags::INVALID)
    );
    assert_eq!(
        radix::d32_to_f16_round(d32::ONE, 5),
        (f16::NAN, flags::INVALID)
    );
}

#[test]
fn exact_integer_casts_and_noncanonical_bid() {
    use rattle_float::radix;
    // 0x799933a6 is an integer ending in a zero. Removing that zero
    // yields an exact decimal128 coefficient even under directed rounding.
    let integer = 99_433_621_765_074_028_779_603_472_060_252_160_u128;
    assert_eq!(f32::to_u128(0x7999_33a6), Some(integer));
    for mode in 0..=4 {
        let (v, s) = radix::f32_to_d128_round(0x7999_33a6, mode);
        assert_eq!(s, 0);
        assert_eq!(d128::to_u128(v), Some(integer));
        assert_eq!(d128::exponent(v), Some(1));
        // This decimal64 word has a coefficient >= 10^16.
        let noncanonical = 0x736f_9e45_d41c_532e;
        assert_eq!(radix::d64_to_f32_round(noncanonical, mode), (f32::ZERO, 0));
    }
}
