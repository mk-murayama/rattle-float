#![allow(dead_code)]
// This Rust test compiles the very same source that rattlec builds for Solana.
#[path = "float.rt"]
mod float;
use float::{f32 as single, f64 as double};

fn bits32(x: f32) -> u32 {
    if x.is_nan() {
        single::NAN
    } else {
        x.to_bits()
    }
}

fn bits64(x: f64) -> u64 {
    if x.is_nan() {
        double::NAN
    } else {
        x.to_bits()
    }
}

// Check the arithmetic and comparisons at each width against the host FPU.
macro_rules! check_ops {
    ($soft:ident, $bits:ident, $x:ident, $y:ident, $a:ident, $b:ident) => {{
        let expected = [$x + $y, $x - $y, $x * $y, $x / $y, $x.sqrt()].map($bits);
        let actual = [
            $soft::add($a, $b),
            $soft::sub($a, $b),
            $soft::mul($a, $b),
            $soft::div($a, $b),
            $soft::sqrt($a),
        ];
        assert_eq!(actual, expected, "inputs {:x}, {:x}", $a, $b);
        assert_eq!(
            [
                $soft::eq($a, $b),
                $soft::lt($a, $b),
                $soft::le($a, $b),
                $soft::is_finite($a),
                $soft::is_nan($a),
            ],
            [$x == $y, $x < $y, $x <= $y, $x.is_finite(), $x.is_nan()],
            "inputs {:x}, {:x}",
            $a,
            $b
        );
    }};
}

fn check32(a: u32, b: u32) {
    let (x, y) = (f32::from_bits(a), f32::from_bits(b));
    check_ops!(single, bits32, x, y, a, b);
    assert_eq!(single::from_i32(a as i32), bits32(a as i32 as f32));
    assert_eq!(single::from_u32(a), bits32(a as f32));
    let signed = (-2147483648.0..2147483648.0).contains(&x);
    let unsigned = (0.0..4294967296.0).contains(&x);
    assert_eq!(single::to_i32(a), signed.then_some(x as i32));
    assert_eq!(single::to_u32(a), unsigned.then_some(x as u32));
    assert_eq!(double::from_f32(a), bits64(x as f64));
}

fn check64(a: u64, b: u64) {
    let (x, y) = (f64::from_bits(a), f64::from_bits(b));
    check_ops!(double, bits64, x, y, a, b);
    assert_eq!(double::from_i64(a as i64), bits64(a as i64 as f64));
    assert_eq!(double::from_u64(a), bits64(a as f64));
    let limit = (1u64 << 63) as f64;
    let signed = (-limit..limit).contains(&x);
    let unsigned = (0.0..2.0 * limit).contains(&x);
    assert_eq!(double::to_i64(a), signed.then_some(x as i64));
    assert_eq!(double::to_u64(a), unsigned.then_some(x as u64));
    assert_eq!(single::from_f64(a), bits32(x as f32));
}

fn main() {
    assert_eq!(single::PI, std::f32::consts::PI.to_bits());
    assert_eq!(double::PI, std::f64::consts::PI.to_bits());
    assert_eq!(single::sub(single::ONE, single::ONE), single::ZERO);
    assert_eq!(double::sub(double::ONE, double::ONE), double::ZERO);
    // These all round to one in single precision. In double precision,
    // 1 + 2^-52 is exactly the next representable value.
    assert_eq!(
        double::add(double::ONE, 0x3cb0_0000_0000_0000),
        double::ONE + 1
    );
    assert_eq!(single::from_f64(double::ONE + 1), single::ONE);
    let mut word = 0xc0ff_ee00_dead_beefu64;
    let mut next = || {
        word ^= word << 13;
        word ^= word >> 7;
        word ^= word << 17;
        word
    };
    for _ in 0..5_000_000 {
        let (a, b) = (next(), next());
        check32(a as u32, b as u32);
        check64(a, b);
        // Force both exponent fields to zero to exercise gradual underflow.
        check32(a as u32 & 0x807f_ffff, b as u32 & 0x807f_ffff);
        check64(a & 0x800f_ffff_ffff_ffff, b & 0x800f_ffff_ffff_ffff);
    }
    println!("10,000,000 pairs per format matched native f32 and f64 (canonical NaNs)");
}
