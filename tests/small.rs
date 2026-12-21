//! Complete checks for the smaller formats. No host floating-point
//! operations or external reference libraries are required.
#![allow(dead_code)]
#[path = "../float.rt"]
mod float;

use float::{bf16, e4m3fn, e5m2, f128 as quad, f16 as half, f32 as single, f64 as double, f80};

macro_rules! round_trip {
    ($v:ident, $original:ident, $convert:ident) => {{
        let expected = if $original::is_nan($v) {
            $original::NAN
        } else {
            $v
        };
        assert_eq!($original::from_f32(single::$convert($v)), expected);
        assert_eq!($original::from_f64(double::$convert($v)), expected);
        assert_eq!($original::from_f80(f80::$convert($v)), expected);
        assert_eq!($original::from_f128(quad::$convert($v)), expected);
        if $original::is_finite($v) {
            let (m, e) = $original::frexp($v);
            assert_eq!($original::scalbn(m, e), $v);
        }
    }};
}

// All finite FP8 numbers are integer multiples of the minimum subnormal.
// Scale both factors by D and the addend by D^2. The exact fused result
// fits in a signed 128-bit integer. Binary search over a sorted table is
// independent of the exponent alignment and rounding code in float.rt.
struct Grid {
    step: i128,
    units: [i128; 128],
    max: u8,
    nan: u8,
    hidden: i128,
}

impl Grid {
    fn new(fraction: u8, bias: u8, max: u8, nan: u8) -> Self {
        let step = 1i128 << (bias - 1 + fraction);
        let hidden = 1i128 << fraction;
        let units = std::array::from_fn(|code| {
            let e = code >> fraction;
            let m = (code as i128) % hidden;
            if e == 0 {
                m
            } else {
                (hidden + m) << (e - 1)
            }
        });
        Self {
            step,
            units,
            max,
            nan,
            hidden,
        }
    }

    fn signed(&self, a: u8) -> i128 {
        let n = self.units[(a & 127) as usize];
        if a < 128 {
            n
        } else {
            -n
        }
    }

    fn fused(&self, a: u8, b: u8, c: u8, mode: u8) -> (u8, u8) {
        let (x, y, z) = (a & 127, b & 127, c & 127);
        if x > self.max || y > self.max || z > self.max {
            if self.max == 126 {
                return (self.nan, 0);
            }
            if x == 125 || y == 125 || z == 125 || (x == 124 && y == 0) || (y == 124 && x == 0) {
                return (self.nan, 16);
            }
            if x > 124 || y > 124 || z > 124 {
                return (self.nan, 0);
            }
            if x == 124 || y == 124 {
                if z == 124 && a ^ b ^ c >= 128 {
                    return (self.nan, 16);
                }
                return (124 | ((a ^ b) & 128), 0);
            }
            return (c, 0);
        }
        let exact = self.signed(a) * self.signed(b) + self.signed(c) * self.step;
        if exact == 0 {
            let sign = if z == 0 && a ^ b ^ c < 128 {
                c
            } else if mode == 2 {
                128
            } else {
                0
            };
            return (sign, 0);
        }
        let negative = exact < 0;
        let value = exact.abs();
        let sign = if negative { 128 } else { 0 };
        let outward = mode == if negative { 2 } else { 3 };
        let nearest = mode == 0 || mode == 4;
        let n = self.units.partition_point(|&v| v * self.step <= value) - 1;
        let overflow = || {
            if !outward && !nearest {
                (sign | self.max, 5)
            } else if self.max == 126 {
                (self.nan, 5)
            } else {
                (sign | 124, 5)
            }
        };
        if n > self.max as usize {
            return overflow();
        }
        let below = value - self.units[n] * self.step;
        if below == 0 {
            return (sign | n as u8, 0);
        }
        let above = self.units[n + 1] * self.step - value;
        let up = outward
            || (nearest && (below > above || (below == above && (mode == 4 || n % 2 == 1))));
        let code = n as u8 + up as u8;
        if code > self.max {
            return overflow();
        }

        // Just below the least normal, an unbounded-exponent format
        // has spacing half as large. Compare at that spacing for tininess.
        let gap = self.hidden * self.step - value;
        let tiny = if nearest {
            4 * gap > self.step
        } else if outward {
            2 * gap >= self.step
        } else {
            gap > 0
        };
        (sign | code, if tiny { 3 } else { 1 })
    }

    fn verify(&self, call: fn(u8, u8, u8, u8) -> (u8, u8), exhaustive: bool) {
        for a in 0..=255u8 {
            for b in 0..=255u8 {
                let start = if exhaustive { 0 } else { a ^ b };
                let end = if exhaustive { 255 } else { start };
                for c in start..=end {
                    for mode in 0..5 {
                        let expected = self.fused(a, b, c, mode);
                        assert_eq!(
                            call(a, b, c, mode),
                            expected,
                            "max={} mode={} inputs={a:x}, {b:x}, {c:x}",
                            self.max,
                            mode
                        );
                    }
                }
            }
        }
    }
}

fn main() {
    let exhaustive = std::env::args().any(|arg| arg == "--exhaustive");
    for x in 0..=u16::MAX {
        round_trip!(x, half, from_f16);
        round_trip!(x, bf16, from_bf16);
    }
    for x in 0..=u8::MAX {
        round_trip!(x, e4m3fn, from_e4m3fn);
        round_trip!(x, e5m2, from_e5m2);
    }
    println!("Every binary16, bfloat16 and FP8 encoding passed the round trips");
    Grid::new(3, 7, 126, 127).verify(e4m3fn::mul_add_round, exhaustive);
    Grid::new(2, 15, 123, 126).verify(e5m2::mul_add_round, exhaustive);
    let cases = if exhaustive { 167_772_160 } else { 655_360 };
    println!("{cases} FP8 fused multiply-add checks passed");
}
