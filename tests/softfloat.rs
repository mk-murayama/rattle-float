//! Optional differential test against the unmodified Berkeley SoftFloat
//! static library on little-endian x86_64 Linux. See tests/softfloat.sh.
#![allow(dead_code)]
#[path = "../float.rt"]
mod float;

#[repr(C)]
#[derive(Clone, Copy)]
struct Word<T>(T);

#[repr(C)]
#[derive(Clone, Copy)]
struct Quad {
    lo: u64,
    hi: u64,
}

#[repr(C)]
#[derive(Clone, Copy)]
struct Extended {
    significand: u64,
    exponent: u16,
}

extern "C" {
    static mut softfloat_roundingMode: u8;
    static mut softfloat_detectTininess: u8;
    static mut softfloat_exceptionFlags: u8;
    static mut extF80_roundingPrecision: u8;
}

// A single thread owns SoftFloat's process-global status variables.
macro_rules! check {
    ($actual:expr, $call:expr, $mode:expr, $a:expr, $b:expr, $c:expr) => {{
        let ours = $actual;
        let (bits, flags) = unsafe {
            softfloat_exceptionFlags = 0;
            let raw = unpack($call);
            (
                if target::is_nan(raw) {
                    target::NAN
                } else {
                    raw
                },
                softfloat_exceptionFlags,
            )
        };
        assert_eq!(
            ours,
            (bits, flags),
            "{} {} mode={} inputs={:x},{:x},{:x} actual={:x?} expected={:x?}",
            module_path!(),
            stringify!($call),
            $mode,
            $a,
            $b,
            $c,
            ours,
            (bits, flags)
        );
    }};
}

macro_rules! arithmetic {
    ($name:ident, $prefix:literal, $bits:ty, $abi:ty, $pack:expr, $unpack:expr,
     $fused:literal, $integral:literal) => {
        mod $name {
            use super::*;
            use float::$name as target;
            fn pack(x: $bits) -> $abi {
                ($pack)(x)
            }
            fn unpack(x: $abi) -> $bits {
                ($unpack)(x)
            }
            extern "C" {
                #[link_name = concat!($prefix, "_add")]
                fn add(a: $abi, b: $abi) -> $abi;
                #[link_name = concat!($prefix, "_sub")]
                fn sub(a: $abi, b: $abi) -> $abi;
                #[link_name = concat!($prefix, "_mul")]
                fn mul(a: $abi, b: $abi) -> $abi;
                #[link_name = concat!($prefix, "_div")]
                fn div(a: $abi, b: $abi) -> $abi;
                #[link_name = concat!($prefix, "_sqrt")]
                fn sqrt(a: $abi) -> $abi;
                #[link_name = concat!($prefix, "_mulAdd")]
                fn fused(a: $abi, b: $abi, c: $abi) -> $abi;
                #[link_name = concat!($prefix, "_rem")]
                fn rem(a: $abi, b: $abi) -> $abi;
                #[link_name = concat!($prefix, "_roundToInt")]
                fn integral(a: $abi, mode: u8, exact: bool) -> $abi;
            }
            pub fn pair(a: $bits, b: $bits, m: u8) {
                let (x, y, c) = (pack(a), pack(b), 0);
                check!(target::add_round(a, b, m), add(x, y), m, a, b, c);
                check!(target::sub_round(a, b, m), sub(x, y), m, a, b, c);
                check!(target::mul_round(a, b, m), mul(x, y), m, a, b, c);
                check!(target::div_round(a, b, m), div(x, y), m, a, b, c);
            }
            pub fn test(a: $bits, b: $bits, c: $bits, m: u8) {
                pair(a, b, m);
                let (x, y, z) = (pack(a), pack(b), pack(c));
                check!(target::sqrt_round(a, m), sqrt(x), m, a, b, c);
                if $fused {
                    check!(
                        target::mul_add_round(a, b, c, m),
                        fused(x, y, z),
                        m,
                        a,
                        b,
                        c
                    );
                }
                if $integral {
                    check!(target::remainder_status(a, b), rem(x, y), m, a, b, c);
                    check!(
                        target::round_integral(a, m),
                        integral(x, m, true),
                        m,
                        a,
                        b,
                        c
                    );
                }
            }
        }
    };
}

arithmetic!(
    f16,
    "f16",
    u16,
    Word<u16>,
    Word,
    |v: Word<u16>| v.0,
    true,
    true
);
arithmetic!(
    bf16,
    "bf16",
    u16,
    Word<u16>,
    Word,
    |v: Word<u16>| v.0,
    true,
    false
);
arithmetic!(
    f32,
    "f32",
    u32,
    Word<u32>,
    Word,
    |v: Word<u32>| v.0,
    true,
    true
);
arithmetic!(
    f64,
    "f64",
    u64,
    Word<u64>,
    Word,
    |v: Word<u64>| v.0,
    true,
    true
);
arithmetic!(
    f128,
    "f128",
    u128,
    Quad,
    |x: u128| Quad {
        lo: x as u64,
        hi: (x >> 64) as u64
    },
    |v: Quad| v.lo as u128 | ((v.hi as u128) << 64),
    true,
    true
);
arithmetic!(
    f80,
    "extF80",
    u128,
    Extended,
    |x: u128| Extended {
        significand: x as u64,
        exponent: (x >> 64) as u16
    },
    |v: Extended| v.significand as u128 | ((v.exponent as u128) << 64),
    false,
    true
);

fn extended(x: u128) -> u128 {
    let raw = x & ((1u128 << 80) - 1) & !(1u128 << 63);
    raw | ((((x >> 64) & 0x7fff) != 0) as u128) << 63
}

fn main() {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    unsafe {
        softfloat_detectTininess = 1;
        extF80_roundingPrecision = 80;
    }
    if args.first().map(String::as_str) == Some("--pairs") {
        let fmt = args.get(1).expect("expected f16 or bf16");
        let mode = args[2].parse::<u8>().unwrap();
        let lo = args.get(3).map_or(0, |n| n.parse::<u32>().unwrap());
        let hi = args.get(4).map_or(65536, |n| n.parse::<u32>().unwrap());
        assert!(mode < 5 && lo < hi && hi <= 65536);
        unsafe {
            softfloat_roundingMode = mode;
        }
        let pair = match fmt.as_str() {
            "f16" => f16::pair,
            "bf16" => bf16::pair,
            _ => panic!("expected f16 or bf16"),
        };
        for a in lo..hi {
            for b in 0..=u16::MAX {
                pair(a as u16, b, mode);
            }
            if (a + 1) % 4096 == 0 {
                println!("{fmt} mode {mode} tested through row {a}");
            }
        }
        println!(
            "{fmt} mode {mode} passed {} pairs on each of add, sub, mul and div",
            (hi - lo) as u64 * 65536
        );
        return;
    }
    let count: usize = args.first().map_or(200_000, |s| s.parse().unwrap());
    let mut state = 0xa7c84e199ee51377u64;
    let mut next = || {
        state ^= state << 13;
        state ^= state >> 7;
        state ^= state << 17;
        state as u128
    };
    let mut random = || (next() << 64) | next();
    for mode in 0..5 {
        unsafe {
            softfloat_roundingMode = mode;
        }
        for x in 0..=u16::MAX {
            let (b, c) = (x.wrapping_mul(97), x ^ 0x8000);
            f16::test(x, b, c, mode);
            bf16::test(x, b, c, mode);
        }
        for _ in 0..count {
            let (a, b, c) = (random(), random(), random());
            f16::test(a as u16, b as u16, c as u16, mode);
            bf16::test(a as u16, b as u16, c as u16, mode);
            f32::test(a as u32, b as u32, c as u32, mode);
            f64::test(a as u64, b as u64, c as u64, mode);
            f80::test(extended(a), extended(b), extended(c), mode);
            f128::test(a, b, c, mode);
        }
        println!(
            "SoftFloat differential checks passed for mode {mode}, {count} triples per format"
        );
    }
}
