//! Compare 24 casts against GCC on little-endian x86-64 Linux.
#![allow(dead_code)]
#[path = "../decimal.rt"]
mod decimal;
#[path = "../float.rt"]
mod float;
#[path = "../radix.rt"]
mod radix;

use decimal::{d128, d32, d64};
use float::{f128, f32, f64, f80};

extern "C" {
    fn bid_round(mode: i32);
    fn f32_casts(x: u128, results: *mut u128);
    fn f64_casts(x: u128, results: *mut u128);
    fn f80_casts(x: u128, results: *mut u128);
    fn f128_casts(x: u128, results: *mut u128);
    fn d32_casts(x: u128, results: *mut u128);
    fn d64_casts(x: u128, results: *mut u128);
    fn d128_casts(x: u128, results: *mut u128);
}

macro_rules! check {
    ($native:ident, $x:expr, $mode:expr, $($dst:ident => $cast:ident),+) => {{
        let x = $x;
        let mut out = [0u128; 4];
        unsafe { $native(x as u128, out.as_mut_ptr()); }
        let mut words = out.into_iter();
        $(
            let w = words.next().unwrap() as _;
            let expected = if $dst::is_nan(w) { $dst::NAN } else { w };
            let (got, flags) = radix::$cast(x, $mode);
            if got != expected {
                println!("{} {} {x:x} {got:x} {flags} {expected:x}", stringify!($cast), $mode);
            }
        )+
    }};
}

fn main() {
    let count: usize = std::env::args()
        .nth(1)
        .map_or(200_000, |n| n.parse().unwrap());
    let mut seed = 0x3141592653589793u64;
    let mut next = || {
        seed ^= seed << 13;
        seed ^= seed >> 7;
        seed ^= seed << 17;
        seed as u128
    };
    for mode in 0..5 {
        unsafe {
            bid_round(mode as i32);
        }
        for _ in 0..count {
            let x = next() << 64 | next();
            // Construct valid explicit integer bits for the x87 reference.
            let mut ext = x & ((1 << 80) - 1) & !(1 << 63);
            if (ext >> 64) & 0x7fff != 0 {
                ext |= 1 << 63;
            }
            check!(f32_casts, x as u32, mode, d32=>f32_to_d32_round, d64=>f32_to_d64_round, d128=>f32_to_d128_round);
            check!(f64_casts, x as u64, mode, d32=>f64_to_d32_round, d64=>f64_to_d64_round, d128=>f64_to_d128_round);
            check!(f80_casts, ext, mode, d32=>f80_to_d32_round, d64=>f80_to_d64_round, d128=>f80_to_d128_round);
            check!(f128_casts, x, mode, d32=>f128_to_d32_round, d64=>f128_to_d64_round, d128=>f128_to_d128_round);
            // The GCC cast helpers expect canonical BID operands. The VM
            // suite separately checks out-of-range coefficients as zeros.
            check!(d32_casts, d32::canonicalize(x as u32), mode, f32=>d32_to_f32_round, f64=>d32_to_f64_round, f80=>d32_to_f80_round, f128=>d32_to_f128_round);
            check!(d64_casts, d64::canonicalize(x as u64), mode, f32=>d64_to_f32_round, f64=>d64_to_f64_round, f80=>d64_to_f80_round, f128=>d64_to_f128_round);
            check!(d128_casts, d128::canonicalize(x), mode, f32=>d128_to_f32_round, f64=>d128_to_f64_round, f80=>d128_to_f80_round, f128=>d128_to_f128_round);
        }
        eprintln!("Tested {count} words in each of 24 directions in mode {mode}");
    }
}
