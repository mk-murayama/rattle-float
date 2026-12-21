//! Compare BID interchange results with GCC on little-endian x86-64 Linux.
#![allow(dead_code)]
#[path = "../decimal.rt"]
mod decimal;
use decimal::{d128, d32, d64};

extern "C" {
    fn bid_round(mode: i32);
    fn bid32(x: u32, y: u32, out: *mut u32);
    fn bid64(x: u64, y: u64, out: *mut u64);
    fn bid128(x: u128, y: u128, out: *mut u128);
}

macro_rules! check {
    ($format:ident, $native:ident, $x:expr, $y:expr, $mode:expr) => {{
        let (a, b, m) = ($x, $y, $mode);
        let mut words = [0; 4];
        unsafe {
            $native(a, b, words.as_mut_ptr());
        }
        let actual = [
            $format::add_round(a, b, m).0,
            $format::sub_round(a, b, m).0,
            $format::mul_round(a, b, m).0,
            $format::div_round(a, b, m).0,
        ];
        let expected = words.map(|v| if $format::is_nan(v) { $format::NAN } else { v });
        assert_eq!(
            actual,
            expected,
            "{} mode={} x={a:x} y={b:x} got={actual:x?} gcc={expected:x?}",
            stringify!($format),
            m
        );
    }};
}

fn main() {
    let count: usize = std::env::args()
        .nth(1)
        .map_or(200_000, |n| n.parse().unwrap());
    let mut seed = 0xd3ca_19a5_5440_e17cu64;
    let mut next = || {
        seed ^= seed << 13;
        seed ^= seed >> 7;
        seed ^= seed << 17;
        seed as u128
    };
    let mut word = || next() << 64 | next();
    for mode in 0..5 {
        unsafe {
            bid_round(mode as i32);
        }
        check!(d32, bid32, d32::ONE, d32::from_u64(3), mode);
        check!(d64, bid64, d64::ONE, d64::from_u64(3), mode);
        check!(d128, bid128, d128::ONE, d128::from_u64(3), mode);
        for _ in 0..count {
            let (a, b) = (word(), word());
            check!(d32, bid32, a as u32, b as u32, mode);
            check!(d64, bid64, a as u64, b as u64, mode);
            check!(d128, bid128, a, b, mode);
        }
        println!("GCC BID results matched in mode {mode} for {count} pairs per decimal format");
    }
}
