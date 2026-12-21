//! Test-only Solana Rust program. The harness supplies x, y, z and the
//! expected result as little-endian u128 words, plus the expected flags.
//! No accounts are read or written.

use rattle_float::{bf16, d128, d32, d64, e4m3fn, e5m2, f128, f16, f32, f64, f80, radix};
use solana_account_info::AccountInfo;
use solana_program_entrypoint::{entrypoint_no_alloc, ProgramResult};
use solana_program_error::ProgramError;
use solana_pubkey::Pubkey;

entrypoint_no_alloc!(process);

fn process(_: &Pubkey, _: &[AccountInfo], data: &[u8]) -> ProgramResult {
    if data.len() != 68 {
        return Err(ProgramError::InvalidInstructionData);
    }
    let (format, op, mode, flags) = (data[0], data[1], data[2], data[3]);
    let mut words = [0_u128; 4];
    let (chunks, _) = data[4..].as_chunks::<16>();
    for (v, bytes) in words.iter_mut().zip(chunks) {
        *v = u128::from_le_bytes(*bytes);
    }

    macro_rules! evaluate {
        ($f:ident, $t:ty) => {{
            let x = words[0] as $t;
            let y = words[1] as $t;
            let z = words[2] as $t;
            let (bits, status) = match op {
                0 => $f::add_round(x, y, mode),
                1 => $f::sub_round(x, y, mode),
                2 => $f::mul_round(x, y, mode),
                3 => $f::div_round(x, y, mode),
                4 => $f::sqrt_round(x, mode),
                5 => $f::mul_add_round(x, y, z, mode),
                6 => $f::from_ratio_u128_round(words[0], words[1], mode),
                _ => return Err(ProgramError::InvalidInstructionData),
            };
            (bits as u128, status)
        }};
    }

    macro_rules! convert {
        ($f:ident, $t:ty) => {{
            let (bits, status) = radix::$f(words[0] as $t, mode);
            (bits as u128, status)
        }};
    }

    // Operations 0..=6 use the named format. Operation 7+target casts
    // from the named format to the requested opposite-radix destination.
    let actual = if op < 7 {
        match format {
            0 => evaluate!(e4m3fn, u8),
            1 => evaluate!(e5m2, u8),
            2 => evaluate!(f16, u16),
            3 => evaluate!(bf16, u16),
            4 => evaluate!(f32, u32),
            5 => evaluate!(f64, u64),
            6 => evaluate!(f80, u128),
            7 => evaluate!(f128, u128),
            8 => evaluate!(d32, u32),
            9 => evaluate!(d64, u64),
            10 => evaluate!(d128, u128),
            _ => return Err(ProgramError::InvalidInstructionData),
        }
    } else {
        match (format, op - 7) {
            (0, 8) => convert!(e4m3fn_to_d32_round, u8),
            (0, 9) => convert!(e4m3fn_to_d64_round, u8),
            (0, 10) => convert!(e4m3fn_to_d128_round, u8),
            (1, 8) => convert!(e5m2_to_d32_round, u8),
            (1, 9) => convert!(e5m2_to_d64_round, u8),
            (1, 10) => convert!(e5m2_to_d128_round, u8),
            (2, 8) => convert!(f16_to_d32_round, u16),
            (2, 9) => convert!(f16_to_d64_round, u16),
            (2, 10) => convert!(f16_to_d128_round, u16),
            (3, 8) => convert!(bf16_to_d32_round, u16),
            (3, 9) => convert!(bf16_to_d64_round, u16),
            (3, 10) => convert!(bf16_to_d128_round, u16),
            (4, 8) => convert!(f32_to_d32_round, u32),
            (4, 9) => convert!(f32_to_d64_round, u32),
            (4, 10) => convert!(f32_to_d128_round, u32),
            (5, 8) => convert!(f64_to_d32_round, u64),
            (5, 9) => convert!(f64_to_d64_round, u64),
            (5, 10) => convert!(f64_to_d128_round, u64),
            (6, 8) => convert!(f80_to_d32_round, u128),
            (6, 9) => convert!(f80_to_d64_round, u128),
            (6, 10) => convert!(f80_to_d128_round, u128),
            (7, 8) => convert!(f128_to_d32_round, u128),
            (7, 9) => convert!(f128_to_d64_round, u128),
            (7, 10) => convert!(f128_to_d128_round, u128),
            (8, 0) => convert!(d32_to_e4m3fn_round, u32),
            (8, 1) => convert!(d32_to_e5m2_round, u32),
            (8, 2) => convert!(d32_to_f16_round, u32),
            (8, 3) => convert!(d32_to_bf16_round, u32),
            (8, 4) => convert!(d32_to_f32_round, u32),
            (8, 5) => convert!(d32_to_f64_round, u32),
            (8, 6) => convert!(d32_to_f80_round, u32),
            (8, 7) => convert!(d32_to_f128_round, u32),
            (9, 0) => convert!(d64_to_e4m3fn_round, u64),
            (9, 1) => convert!(d64_to_e5m2_round, u64),
            (9, 2) => convert!(d64_to_f16_round, u64),
            (9, 3) => convert!(d64_to_bf16_round, u64),
            (9, 4) => convert!(d64_to_f32_round, u64),
            (9, 5) => convert!(d64_to_f64_round, u64),
            (9, 6) => convert!(d64_to_f80_round, u64),
            (9, 7) => convert!(d64_to_f128_round, u64),
            (10, 0) => convert!(d128_to_e4m3fn_round, u128),
            (10, 1) => convert!(d128_to_e5m2_round, u128),
            (10, 2) => convert!(d128_to_f16_round, u128),
            (10, 3) => convert!(d128_to_bf16_round, u128),
            (10, 4) => convert!(d128_to_f32_round, u128),
            (10, 5) => convert!(d128_to_f64_round, u128),
            (10, 6) => convert!(d128_to_f80_round, u128),
            (10, 7) => convert!(d128_to_f128_round, u128),
            _ => return Err(ProgramError::InvalidInstructionData),
        }
    };
    if actual == (words[3], flags) {
        Ok(())
    } else {
        Err(ProgramError::Custom(1))
    }
}
