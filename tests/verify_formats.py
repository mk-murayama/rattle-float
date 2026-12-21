"""Verify every storage format with exact arithmetic on the compiled sBPF."""

import argparse
import sys
import tempfile
from pathlib import Path
from random import Random

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dispatch import INTS, MASK, NONE
from reference import classify, compare, finite, quotient, reference
from vm_driver import Driver, build

from rattle_float import FORMATS, log2_floor, power2


def samples(p):
    """Positive and negative boundaries and the neighbors of one."""
    vals = [
        0,
        1,
        2,
        p.unit - 1,
        p.pack(p.emin, p.unit),
        p.pack(p.emin, p.unit + 1),
        p.pack(-1, p.unit),
        p.pack(-1, 2 * p.unit - 1),
        p.pack(0, p.unit),
        p.pack(0, p.unit + 1),
        p.pack(1, p.unit),
        p.maximum - 1,
        p.maximum,
        p.nan,
    ]
    if not p.finite_only:
        vals += [p.infinity, p.infinity + 1]
    return [m | s for m in vals for s in (0, p.sign)]


def random_bits(p, rng):
    x = rng.getrandbits(p.bits)
    if p.explicit:
        x &= ~(1 << 63)
        if (x >> 64) & 0x7FFF:
            x |= 1 << 63
    return x


def adjacent(p, raw, positive):
    x = p.unpack(raw)
    if x.nan:
        return p.nan
    sign = int(x.negative) * p.sign
    if x.zero:
        return 1 | (0 if positive else p.sign)
    mag = raw & (p.sign - 1)
    if x.negative != positive:
        if x.infinite or (p.finite_only and mag == p.maximum):
            return raw
        step = 1
    else:
        step = -1
    if p.explicit:
        # Index the canonical x87 patterns by removing the explicit bit.
        index = ((mag >> 64) << 63) | (mag & (p.unit - 1))
        index += step
        mag = ((index >> 63) << 64) | (p.unit if index >= p.unit else 0) | (index % p.unit)
    else:
        mag += step
    return sign | mag


def exercise(vm, p, count, rng):
    name = p.name
    edges = samples(p)

    def check(op, expected, a, b=0, c=0, m=0):
        if isinstance(expected, int):
            expected = expected, 0
        actual = vm.call(name, op, a, b, c, m)
        if expected != actual:
            raise AssertionError(
                f"{name}::{op}({a:#x}, {b:#x}, {c:#x}) mode={m} "
                f"got ({actual[0]:#x}, {actual[1]}) expected ({expected[0]:#x}, {expected[1]})"
            )

    def arithmetic(op, a, b=0, c=0, m=0):
        check(op, reference(p, op, a, b, c, m), a, b, c, m)

    one = p.pack(0, p.unit)
    two = p.pack(1, p.unit)
    one_below = p.pack(-1, 2 * p.unit - 1)
    one_above = p.pack(0, p.unit + 1)
    half_ulp = p.quantize(finite(power2(-p.fraction - 1)))[0]
    negone = one | p.sign

    for m in range(5):
        for a, b, c in (
            (one, half_ulp, negone),
            (one_above, half_ulp, one),
            (one_above, one_below, negone),
            (one_below, one_below, negone),
            (p.maximum, two, p.maximum | p.sign),
            (p.maximum, p.unit - 1, p.maximum),
            (p.maximum, 1, one),
            (p.pack(p.emin, p.unit), one_below, 0),
            (1, two, 1),
            (3, two, 2),
            (one, negone, one),
            (0, p.sign, 0),
            (p.sign, p.sign, p.sign),
            (1, p.sign, p.nan),
        ):
            for op in ("add", "sub", "mul", "div", "sqrt", "hypot", "mul_add", "round_integral"):
                arithmetic(op, a, b, c, m)
        if p.infinity:
            arithmetic("mul_add", 0, p.infinity, p.nan, m)
            arithmetic("mul_add", p.infinity, two, p.sign | p.infinity, m)
        for a, shift in (
            (one, -2147483648),
            (negone, 2147483647),
            (one, p.emin - p.fraction - 1),
            (p.maximum, -1),
            (1, p.fraction),
        ):
            arithmetic("scalbn", a, shift, m=m)
        for n, d in (
            (1, 10),
            (-1, 3),
            (1, -3),
            (0, -1),
            (1, 0),
            (0, 0),
            (-(1 << 63), -1),
            (2**53 + 1, 2**53 - 1),
        ):
            check("from_ratio", quotient(p, finite(n), finite(d), m), n, d, m=m)
        for n, d in ((0, 0), (1, 0), (2**64 - 1, 3), (2**64 - 2, 2**64 - 1)):
            check("from_ratio_u64", quotient(p, finite(n), finite(d), m), n, d, m=m)

        for n, d in ((-(2**127), -1), (2**127 - 1, 2**126 + 1), (1, 0)):
            check("from_ratio_i128", quotient(p, finite(n), finite(d), m), n, d, m=m)
        for n, d in ((0, 0), (1, 0), (1, MASK), (MASK - 1, MASK), (MASK, 3), (2**127, 2**127 + 1)):
            check("from_ratio_u128", quotient(p, finite(n), finite(d), m), n, d, m=m)

    for a in edges + [random_bits(p, rng) for _ in range(count)]:
        x = p.unpack(a)
        check("classify", classify(p, x), a)
        check("is_signaling_nan", int(x.kind == "snan"), a)
        if x.kind != "finite" or x.zero:
            check("frexp", (p.nan if x.nan else a, 0), a)
        else:
            e = log2_floor(x.magnitude) + 1
            m = p.quantize(finite(x.value / power2(e)))[0]
            check("frexp", (m, e & ((1 << 64) - 1)), a)
            check("scalbn", a, m, e)
        check("next_up", adjacent(p, a, True), a)
        check("next_down", adjacent(p, a, False), a)
        for method, mode in (
            ("floor", 2),
            ("ceil", 3),
            ("trunc", 1),
            ("round", 4),
            ("round_ties_even", 0),
        ):
            check(method, reference(p, "round_integral", a, mode=mode)[0], a)
        check("recip", reference(p, "div", one, a)[0], a)
        for ty in INTS:
            n = int(ty[1:])
            signed = ty[0] == "i"
            expected = (0, NONE)
            if x.kind == "finite" and (signed or not x.negative or x.zero):
                q = int(x.value)
                limit = 1 << (n - signed)
                if -(limit if signed else 0) <= q < limit:
                    expected = q & MASK, 0
            check("to_" + ty, expected, a)

    for ty in INTS:
        n = int(ty[1:])
        signed = ty[0] == "i"
        limit = 1 << (n - signed)
        for m in range(5):
            for v in (0, 1, limit - 1, -limit if signed else limit // 2, rng.randrange(limit)):
                check("from_" + ty, p.quantize(finite(v), m), v, m=m)
    for src in FORMATS.values():
        if src == p:
            continue
        tests = samples(src) + [random_bits(src, rng) for _ in range(count)]
        if src.fraction > p.fraction:
            # Include both sides of an exact halfway point. Rounding first
            # through an intermediate width changes one of these results.
            for midpoint in (
                1 + power2(-p.fraction - 1),
                power2(p.emin - p.fraction - 1),
                power2(p.emin) - power2(p.emin - p.fraction - 1),
            ):
                v = src.quantize(finite(midpoint))[0]
                if 0 < v < src.maximum:
                    tests.extend((v - 1, v, v + 1))
        for i, a in enumerate(tests):
            for m in range(5) if i < 8 or i >= len(tests) - 9 else (i % 5,):
                check("from_" + src.name, p.quantize(src.unpack(a), m), a, m=m)

    for i, a in enumerate(edges):
        for j, b in enumerate(edges):
            m = (i * 3 + j) % 5
            c = edges[(i * 11 + j * 7) % len(edges)]
            for op in ("add", "mul", "div", "hypot", "mul_add", "rem", "remainder"):
                arithmetic(op, a, b, c, m)
            x, y = p.unpack(a), p.unpack(b)
            cmp = compare(x, y)
            check("compare", cmp, a, b)
            check("copysign", (a & (p.sign - 1)) | (b & p.sign), a, b)
            if x.nan or y.nan:
                lower = upper = p.nan if x.nan and y.nan else (b if x.nan else a)
            elif x.zero and y.zero:
                lower, upper = a | b, a & b
            else:
                lower, upper = (a, b) if cmp & 4 else (b, a)
            check("min", lower, a, b)
            check("max", upper, a, b)

    for i in range(count * 3):
        a, b, c = [random_bits(p, rng) for _ in range(3)]
        if i % 3 == 0:
            a &= p.unit - 1
        for op in (
            "add",
            "sub",
            "mul",
            "div",
            "sqrt",
            "hypot",
            "mul_add",
            "round_integral",
            "rem",
            "remainder",
        ):
            arithmetic(op, a, b, c, i % 5)
        n, d = rng.getrandbits(128), rng.getrandbits(128)
        check("from_ratio_u128", quotient(p, finite(n), finite(d), i % 5), n, d, m=i % 5)
        arithmetic("scalbn", a, rng.randint(-p.emax * 2, p.emax * 2), m=i % 5)

    for op in ("add", "sub", "mul", "div", "sqrt", "hypot", "mul_add", "round_integral", "scalbn"):
        arithmetic(op, one, one, one, 255)
    if p.explicit:
        for raw in (1 << 80, 1 << 64, 0x7FFF << 64, 1 << 63, (1 << 63) + 1):
            arithmetic("add", raw, one)
            arithmetic("sqrt", raw)
    print(f"{name:7} {vm.count[name]:6,} cases passed in LiteSVM", flush=True)


def all_small(vm, p):
    """Check every input of an 8- or 16-bit format in the compiled program."""
    if p.bits > 16:
        return
    name = p.name
    for a in range(1 << p.bits):
        x = p.unpack(a)
        expected = p.nan if x.nan else a
        wider, flags = vm.call("f32", "from_" + name, a)
        assert (wider, flags) == FORMATS["f32"].quantize(x), (name, a)
        assert vm.call(name, "from_f32", wider) == (expected, 0), (name, a)
        assert vm.call(name, "classify", a) == (classify(p, x), 0), (name, a)
        assert vm.call(name, "next_up", a) == (adjacent(p, a, True), 0), (name, a)
        assert vm.call(name, "next_down", a) == (adjacent(p, a, False), 0), (name, a)
        for op in ("sqrt", "round_integral"):
            check = reference(p, op, a, mode=a % 5)
            assert vm.call(name, op, a, mode=a % 5) == check, (name, op, a)
    print(f"Verified every {name} encoding in LiteSVM", flush=True)


def all_fp8_pairs(vm, p):
    """Exhaust all operand pairs for both FP8 formats, nearest-even."""
    if p.bits != 8:
        return
    for a in range(256):
        for b in range(256):
            for op in ("add", "sub", "mul", "div", "hypot", "rem", "remainder"):
                expected = reference(p, op, a, b)
                actual = vm.call(p.name, op, a, b)
                if actual != expected:
                    raise AssertionError((p.name, op, a, b, actual, expected))
    print(f"Verified all {p.name} operand pairs in LiteSVM", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--program", type=Path, help="use an existing test dispatcher")
    parser.add_argument("--samples", type=int, default=48)
    parser.add_argument("--formats", nargs="+", choices=FORMATS, default=list(FORMATS))
    parser.add_argument(
        "--exhaustive",
        action="store_true",
        help="also scan every 8/16-bit encoding and FP8 operand pair",
    )
    parser.add_argument(
        "--native", type=Path, help="also replay each call on a native Rattle driver"
    )
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run without -O to enable assertions")
    with tempfile.TemporaryDirectory() as work:
        vm = Driver(args.program or build(work), args.native)
        for fmt in args.formats:
            exercise(vm, FORMATS[fmt], args.samples, Random(917))
        if args.exhaustive:
            for fmt in args.formats:
                all_small(vm, FORMATS[fmt])
                all_fp8_pairs(vm, FORMATS[fmt])
    vm.finish()
    print(f"{sum(vm.count.values()):,} checks passed across {len(vm.count)} formats")
    ops = ("add", "mul", "div", "sqrt", "hypot", "mul_add", "remainder")
    print("Peak observed CU in the test dispatcher", *ops)
    for name in vm.count:
        print(f"{name:7}", *(vm.peak[name, op] for op in ops))


if __name__ == "__main__":
    main()
