"""Check all 48 cross-radix conversions and binary from_parts in LiteSVM."""

import argparse
import sys
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from random import Random

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verify_decimal import boundaries, random_word
from verify_formats import random_bits, samples
from vm_driver import Driver

from rattle_float import (
    ALL_FORMATS,
    DECIMALS,
    FORMATS,
    INVALID,
    Number,
    decimal_flags,
    encode,
    power2,
)


def expected(src, dst, bits, mode):
    value = src.unpack(bits)
    if mode not in range(5):
        return dst.nan, INVALID
    if src.name in DECIMALS:
        if value.is_nan():
            return dst.nan, INVALID if value.is_snan() else 0
        if value.is_infinite():
            return dst.quantize(Number(value.is_signed(), "inf"), mode)
        return dst.quantize(
            Number(value.is_signed(), "finite", abs(Fraction(value))), mode
        )
    if value.nan:
        return dst.nan, INVALID if value.kind == "snan" else 0
    if value.infinite:
        return dst.infinity | (dst.sign if value.negative else 0), 0
    # Divide the exact integers using the destination context for the
    # only rounding. The preferred exponent of an exact integer is zero.
    n, d = value.magnitude.as_integer_ratio()
    x = Decimal(n)
    if value.negative:
        x = x.copy_negate()
    ctx = dst.context(mode)
    result = ctx.divide(x, Decimal(d))
    return dst.bits_for(result), decimal_flags(ctx)


def vectors(src, rng, count):
    dec = src.name in DECIMALS
    values = boundaries(src) if dec else samples(src)
    values += [
        encode(s, src.name)
        for s in ("-0.1", "0.2", "0.3", "0.5", "0.75", "1.125", "2.75")
    ]
    if src.name == "f80":
        values += [1 << 63, 1 << 64, 1 << 80, (1 << 128) - 1]
    if src.name == "d128":
        # Exact binary halfway cases, with all integer bits significant.
        for p in FORMATS.values():
            for u in (1, 3):
                if 2 * p.unit + u < 10**34:
                    values.append(src.pack(0, 2 * p.unit + u))
        # The binary128 halfway significand needs 35 decimal digits.
        # Shift one factor of 5 to the exponent to fit decimal128.
        c = (1 << 113) // 5
        values.extend(src.pack(1, c + u) for u in (1, 3))
    if src.name == "f128":
        # Decimal halfway cases representable as exact binary fractions.
        for p in DECIMALS.values():
            for u in (1, 3):
                values.append(encode(str(10**p.precision + 5 * u), src.name))
    for bits in dict.fromkeys(values):
        for mode in range(5):
            yield bits, mode
    for s in ("1", "0", "NaN", "Inf"):
        yield encode(s, src.name), 255
    generate = random_word if dec else random_bits
    for i in range(count * 5):
        bits = generate(src, rng) if i % 3 else rng.getrandbits(src.bits)
        yield bits, i % 5


def check(vm, src, dst, bits, mode):
    ref = expected(src, dst, bits, mode)
    got = vm.call(dst.name, "from_" + src.name, bits, mode=mode)
    if got != ref:
        raise AssertionError((src.name, dst.name, hex(bits), mode, got, ref))


def parts(vm, dst, rng, count):
    exponents = (
        -(1 << 31),
        -16495,
        dst.emin - dst.fraction - 1,
        dst.emin - dst.fraction,
        dst.emin,
        -100,
        -1,
        0,
        100,
        dst.emax,
        dst.emax + 1,
        (1 << 31) - 1,
    )
    values = (0, 1, 3, (1 << 63) + 5, (1 << 127) + 1, (1 << 128) - 1)
    inputs = [(c, e) for c in values for e in exponents]
    inputs.extend(
        (rng.getrandbits(128), rng.randint(dst.emin - 130, dst.emax))
        for _ in range(count)
    )
    for c, e in inputs:
        for mode in range(5):
            negative = bool(rng.getrandbits(1))
            # Beyond the entire exponent range only the direction matters.
            value = Number(negative, "finite", c * power2(max(-20000, min(e, 20000))))
            ref = dst.quantize(value, mode)
            got = vm.call(dst.name, "from_parts", c, e, int(negative), mode)
            if got != ref:
                raise AssertionError((dst.name, c, e, negative, mode, got, ref))


def sweep(vm, rng):
    src = DECIMALS["d128"]
    dst = FORMATS["f128"]
    for e in range(-src.bias, src.context().Etop() + 1):
        bits = src.pack(e, rng.randrange(1, 10**34)) | (src.sign if e % 2 else 0)
        check(vm, src, dst, bits, e % 5)
    for e in range(dst.emin - dst.fraction, dst.emax + 1):
        if e < dst.emin:
            b = 1 << (e + dst.fraction - dst.emin)
            bits = rng.randrange(b, 2 * b)
        else:
            bits = dst.pack(e, dst.unit + rng.randrange(dst.unit))
        check(vm, dst, src, bits | (dst.sign if e % 2 else 0), e % 5)
    print(
        "Checked every decimal128 quantum and binary128 effective exponent.", flush=True
    )
    for src in FORMATS.values():
        if src.bits <= 16:
            for bits in range(1 << src.bits):
                for dst in DECIMALS.values():
                    check(vm, src, dst, bits, bits % 5)
            print(
                f"Checked every {src.name} input against all decimal targets.",
                flush=True,
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--program", type=Path, required=True)
    parser.add_argument("--samples", type=int, default=64)
    parser.add_argument("--exhaustive", action="store_true")
    parser.add_argument("--native", type=Path, help="also replay each call on a native Rattle driver")
    args = parser.parse_args()
    vm = Driver(args.program, args.native)
    rng = Random(1737)
    for src in ALL_FORMATS.values():
        dec = src.name in DECIMALS
        start = sum(vm.count.values())
        for bits, mode in vectors(src, rng, args.samples):
            for dst in (FORMATS if dec else DECIMALS).values():
                check(vm, src, dst, bits, mode)
        print(
            f"{src.name:7} {sum(vm.count.values()) - start:,} cross-radix checks passed",
            flush=True,
        )
    if args.exhaustive:
        sweep(vm, rng)
    before = sum(vm.count.values())
    for dst in FORMATS.values():
        parts(vm, dst, rng, args.samples)
    vm.finish()
    print(
        f"{before:,} conversions and {sum(vm.count.values()) - before:,} binary parts passed"
    )
    for src in ALL_FORMATS:
        targets = FORMATS if src in DECIMALS else DECIMALS
        peak = max(vm.peak[name, "from_" + src] for name in targets)
        print(f"{src:7} peak {peak:,} CU across conversion targets")


if __name__ == "__main__":
    main()
