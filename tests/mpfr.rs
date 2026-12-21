//! Export four finite-input operations to the optional MPFR comparator.
#![allow(dead_code)]

#[path = "../float.rt"]
mod float;
use float::{bf16, e4m3fn, e5m2, f128, f16, f32, f64, f80};

#[no_mangle]
pub extern "C" fn result_word(
    fmt: u32,
    op: u32,
    a: u128,
    b: u128,
    c: u128,
    mode: u8,
    status: &mut u8,
) -> u128 {
    macro_rules! run {
        ($f:ident, $t:ty) => {{
            let (x, y, z) = (a as $t, b as $t, c as $t);
            let (w, s) = match op {
                0 => $f::mul_add_round(x, y, z, mode),
                1 => $f::hypot_round(x, y, mode),
                2 => $f::sqrt_round($f::abs(x), mode),
                3 => $f::remainder_status(x, y),
                _ => unreachable!(),
            };
            *status = s;
            w as u128
        }};
    }
    match fmt {
        0 => run!(e4m3fn, u8),
        1 => run!(e5m2, u8),
        2 => run!(f16, u16),
        3 => run!(bf16, u16),
        4 => run!(f32, u32),
        5 => run!(f64, u64),
        6 => run!(f80, u128),
        7 => run!(f128, u128),
        _ => unreachable!(),
    }
}
