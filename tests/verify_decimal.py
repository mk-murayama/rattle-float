"""Check decimal BID words, preferred exponents and status in LiteSVM."""

import argparse
import sys
import tempfile
from decimal import ROUND_DOWN, Context, Decimal, Inexact
from math import isqrt
from pathlib import Path
from random import Random

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dispatch import INTS, MASK, NONE
from vm_driver import Driver, build

from rattle_float import DECIMALS, INVALID, decimal_flags, encode


def from_parts(c, q, negative=False):
    return Decimal((int(negative), tuple(map(int, str(c))), q))


def distance(p, x, y, mode):
    if x.is_snan() or y.is_snan():
        return p.nan, INVALID
    if x.is_infinite() or y.is_infinite():
        return p.infinity, 0
    if x.is_nan() or y.is_nan():
        return p.nan, 0
    preferred = min(x.as_tuple().exponent, y.as_tuple().exponent)
    if not x and not y:
        return p.pack(preferred, 0), 0
    # Squared midpoints need at most 2p+2 significant decimal digits.
    # A downward cut at 2p+8 cannot cross one. Keep a separate sticky
    # flag in case a truncated sum lands exactly on such a boundary.
    work = Context(prec=2 * p.precision + 8, rounding=ROUND_DOWN, Emin=-50000, Emax=50000)
    total = work.add(work.multiply(x, x), work.multiply(y, y))
    _, digits, q = total.as_tuple()
    n = int("".join(map(str, digits))) * 10 ** (q % 2 + 2 * (p.precision + 2))
    root = isqrt(n)
    e = q // 2 - p.precision - 2
    if root * root != n or work.flags[Inexact]:
        # Put a nonzero digit well below the rounding position.
        return p.quantize(from_parts(10 * root + 1, e - 1), mode)
    while e < preferred and root % 10 == 0:
        root //= 10
        e += 1
    return p.quantize(from_parts(root, e), mode)


def oracle(p, op, x, y, z, mode):
    if mode not in range(5):
        return p.nan, INVALID
    ctx = p.context(mode)
    if op == "hypot":
        return distance(p, x, y, mode)
    if op in ("rem", "remainder"):
        # The quotient can exceed the input precision by thousands of digits.
        big = Context(prec=12500, Emin=-16000, Emax=16000, traps=[])
        operation = big.remainder if op == "rem" else big.remainder_near
        return p.bits_for(operation(x, y)), decimal_flags(big)
    if op == "sqrt":
        # Decimal.sqrt always rounds to nearest-even. Obtain many more
        # digits first, then round to p digits in the requested direction.
        work = Context(prec=p.precision * 2 + 16, Emax=20000, Emin=-20000, traps=[])
        exact_or_wide = work.sqrt(x)
        if decimal_flags(work) & INVALID:
            return p.nan, INVALID
        value = ctx.create_decimal(exact_or_wide)
    elif op == "scaleb":
        if not x.is_finite():
            return p.quantize(x, mode)
        sign, digits, q = x.as_tuple()
        value = ctx.create_decimal(Decimal((sign, digits, q + y)))
    elif op == "quantize":
        # The Rattle API accepts a literal storage exponent. Python would
        # clamp requests past Etop, changing the requested quantum.
        if (y < ctx.Etiny() or y > ctx.Etop()) and not x.is_qnan():
            return p.nan, INVALID
        value = ctx.quantize(x, from_parts(1, y))
    elif op == "round_integral":
        value = ctx.to_integral_exact(x)
    elif op == "mul_add":
        value = ctx.fma(x, y, z)
    elif op == "from_parts":
        value = ctx.create_decimal(from_parts(x, y, z))
    else:
        operation = {"add": ctx.add, "sub": ctx.subtract, "mul": ctx.multiply, "div": ctx.divide}[
            op
        ]
        value = operation(x, y)
    return p.bits_for(value), decimal_flags(ctx)


def boundaries(p):
    result = [
        encode(s, p.name)
        for s in (
            "0",
            "0.00",
            "1",
            "1.0",
            "1.00",
            "0.5",
            "1.005",
            "2.5",
            "3",
            "4.00",
            "1234.567",
            "1E+30",
            "1E-30",
            "1E-74",
            "Infinity",
            "NaN",
        )
    ]
    k = p.coefficient_bits
    for c in (1, 10 ** (p.precision - 1) - 1, 10 ** (p.precision - 1), 10**p.precision - 1):
        result.append(p.pack(-p.bias, c))
        result.append(p.pack(p.context().Etop(), c))
        result.append(p.pack(0, c))
    for c in ((1 << k) - 1, 1 << k, (1 << k) + 1):
        if c < 10**p.precision:
            result.append(p.pack(0, c))
    result.extend((0, p.nan | (p.sign >> 6) | 1, p.infinity - 1, p.infinity + 1))
    return sorted({x | sign for x in result for sign in (0, p.sign)})


def random_word(p, rng):
    e = rng.choice([0, -p.bias, p.context().Etop(), rng.randint(-p.bias, p.context().Etop())])
    c = rng.randrange(10 ** rng.randint(1, p.precision))
    return p.pack(e, c) | rng.choice((0, p.sign))


def exercise(vm, p, count, rng):
    def check(op, expected, a, b=0, c=0, m=0):
        if isinstance(expected, int):
            expected = (expected, 0)
        actual = vm.call(p.name, op, a, b, c, m)
        if expected != actual:
            raise AssertionError(
                f"{p.name} {op} mode {m}, raw inputs {a:x} {b:x} {c:x}, "
                f"actual {actual[0]:x} flags {actual[1]}, expected {expected[0]:x} flags {expected[1]}"
            )

    def arithmetic(op, a, b=0, c=0, m=0):
        x = a if op == "from_parts" else p.unpack(a)
        y = b if op in ("quantize", "scaleb", "from_parts") else p.unpack(b)
        z = c if op == "from_parts" else p.unpack(c)
        check(op, oracle(p, op, x, y, z, m), a, b, c, m)

    def value(text):
        return encode(text, p.name)

    words = boundaries(p)
    ctx = p.context()
    for i, a in enumerate(words):
        x = p.unpack(a)
        for j, b in enumerate(words):
            y = p.unpack(b)
            m = (i + j * 3) % 5
            c = words[(i * 11 + j * 7) % len(words)]
            for op in ("add", "sub", "mul", "div", "mul_add", "hypot", "rem", "remainder"):
                arithmetic(op, a, b, c, m)
            cmp = 0 if x.is_nan() or y.is_nan() else (x == y) | (x < y) << 1 | (x <= y) << 2
            check("compare", cmp, a, b)
            if x.is_nan() or y.is_nan():
                low = high = y if x.is_nan() else x
            else:
                low = x if x < y or (x == y and x.is_signed()) else y
                high = x if x > y or (x == y and not x.is_signed()) else y
            check("min", p.bits_for(low), a, b)
            check("max", p.bits_for(high), a, b)

    for a in words + [random_word(p, rng) for _ in range(count)]:
        x = p.unpack(a)
        y = p.unpack(random_word(p, rng))
        classification = (
            x.is_zero(),
            ctx.is_subnormal(x),
            ctx.is_normal(x),
            x.is_infinite(),
            x.is_nan(),
            x.is_finite(),
            bool(a & p.sign),
        )
        check("classify", sum(int(v) << k for k, v in enumerate(classification)), a)
        check("is_signaling_nan", int(x.is_snan()), a)
        if x.is_finite() and not x.is_zero():
            sign, digits, exponent = x.as_tuple()
            mantissa = Decimal((sign, digits, -len(digits)))
            e = len(digits) + exponent
            check("frexp10", (p.bits_for(mantissa), e & ((1 << 64) - 1)), a)
            check("scaleb", p.bits_for(x), p.bits_for(mantissa), e)
        else:
            check("frexp10", (p.bits_for(x), 0), a)
        check("next_up", p.bits_for(ctx.next_plus(x)), a)
        check("next_down", p.bits_for(ctx.next_minus(x)), a)
        check("normalize", p.bits_for(ctx.normalize(x)), a)
        check("recip", oracle(p, "div", Decimal(1), x, None, 0)[0], a)
        if x.is_finite():
            sign, digits, q = x.as_tuple()
            coef = int("".join(map(str, digits)))
            check("coefficient", coef, a)
            check("exponent", q & MASK, a)
            check("canonicalize", p.bits_for(x), a)
            check("from_parts", p.bits_for(x), coef, q, sign)
        else:
            check("coefficient", (0, NONE), a)
            check("exponent", (0, NONE), a)
        for ty in INTS:
            width = int(ty[1:])
            signed = ty.startswith("i")
            limit = 1 << (width - signed)
            expected = (0, NONE)
            if x.is_finite() and (signed or x >= 0) and x.copy_abs() < Decimal("1e39"):
                n = int(x)
                if -(limit if signed else 0) <= n < limit:
                    expected = n & MASK, 0
            check("to_" + ty, expected, a)
        for op, m in (
            ("floor", 2),
            ("ceil", 3),
            ("trunc", 1),
            ("round", 4),
            ("round_ties_even", 0),
        ):
            check(op, oracle(p, "round_integral", x, None, None, m)[0], a)
        for m in range(5):
            arithmetic("sqrt", a, m=m)
            arithmetic("round_integral", a, m=m)
            arithmetic("quantize", a, [-2, 0, -p.bias, ctx.Etop(), 1][m], m=m)
            arithmetic("scaleb", a, [-2, 3, ctx.Emin, ctx.Emax, rng.randint(-8000, 8000)][m], m=m)
        if y.is_finite():
            check("copysign", a & (p.sign - 1) | (p.sign if y.is_signed() else 0), a, p.bits_for(y))

    for m in range(5):
        for ty in INTS:
            width = int(ty[1:])
            signed = ty.startswith("i")
            limit = 1 << (width - signed)
            for v in (0, 1, -limit if signed else limit // 2, limit - 1, rng.randrange(limit)):
                check("from_" + ty, p.quantize(Decimal(v), m), v, m=m)
        for ty in ("i64", "u64", "i128", "u128"):
            width = int(ty[1:])
            signed = ty.startswith("i")
            limit = 1 << (width - signed)
            op = "from_ratio" if ty == "i64" else "from_ratio_" + ty
            for a, b in (
                (1, 10),
                (0, -1 if signed else 1),
                (1, 3),
                (0, 0),
                (1, 0),
                (limit - 1, 3),
                (limit - 1, limit - 2),
                (1, limit - 1),
                (-limit if signed else limit // 2, -1 if signed else 1),
            ):
                check(op, oracle(p, "div", Decimal(a), Decimal(b), None, m), a, b, m=m)
        for e in (-(1 << 31), -p.bias - 1, -p.bias, -2, ctx.Etop(), ctx.Etop() + 1, (1 << 31) - 1):
            for c in (0, 1, 10**p.precision - 1, MASK):
                arithmetic("from_parts", c, e, m % 2, m)
            for a in (value("1"), value("0.00"), value("1.005"), p.maximum):
                arithmetic("quantize", a, e, m=m)
                arithmetic("scaleb", a, e, m=m)
        # Residuals requiring nearly twice the input precision after cancellation.
        u = 10 ** (p.precision - 1)
        a, b = (p.pack(1 - p.precision, v) for v in (u + 1, u - 1))
        arithmetic("mul_add", a, b, value("-1"), m)
        arithmetic("mul_add", p.maximum, value("2"), p.maximum | p.sign, m)
        arithmetic("mul_add", 0, p.infinity, p.nan, m)
        for left, right in (
            ("3.00", "4.0"),
            ("0.3", "0.4"),
            ("1", "1e-20"),
            ("1e-50", "1e60"),
            ("1.000", "1e-91"),
        ):
            arithmetic("hypot", value(left), value(right), m=m)
        for x, y in (
            (1, 1),
            (p.maximum, 1),
            (p.maximum, p.maximum),
            (p.maximum - 1, 1),
            (p.maximum, p.pack(-p.bias, 10**p.precision - 7)),
        ):
            for op in ("hypot", "rem", "remainder"):
                arithmetic(op, x, y, m=m)
        for op in (
            "add",
            "sub",
            "mul",
            "div",
            "sqrt",
            "mul_add",
            "round_integral",
            "scaleb",
            "quantize",
        ):
            arithmetic(op, a, 1, 1, 99)

    for source in DECIMALS.values():
        if source != p:
            for i, a in enumerate(
                boundaries(source) + [random_word(source, rng) for _ in range(count)]
            ):
                check("from_" + source.name, p.quantize(source.unpack(a), i % 5), a, m=i % 5)

    for i in range(count * 5):
        a, b, c = (
            (random_word(p, rng) for _ in range(3))
            if i % 3
            else (rng.getrandbits(p.bits) for _ in range(3))
        )
        m = i % 5
        for op in ("add", "sub", "mul", "div", "sqrt", "mul_add", "hypot", "rem", "remainder"):
            arithmetic(op, a, b, c, m)
        n, d = rng.getrandbits(128), rng.getrandbits(128)
        check("from_ratio_u128", oracle(p, "div", Decimal(n), Decimal(d), None, m), n, d, m=m)
        arithmetic("from_parts", n, rng.randint(ctx.Etiny() - 40, ctx.Etop() + 40), i % 2, m)
    print(f"{p.name:7} {vm.count[p.name]:,} decimal checks passed in LiteSVM", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--program", type=Path)
    parser.add_argument("--samples", type=int, default=48)
    parser.add_argument("--formats", nargs="+", choices=DECIMALS, default=list(DECIMALS))
    parser.add_argument(
        "--native", type=Path, help="also replay each call on a native Rattle driver"
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        vm = Driver(args.program or build(work, DECIMALS), args.native)
        for name in args.formats:
            exercise(vm, DECIMALS[name], args.samples, Random(1985))
    vm.finish()
    print(f"{sum(vm.count.values()):,} decimal checks passed across {len(vm.count)} formats")
    ops = (
        "add",
        "mul",
        "div",
        "sqrt",
        "mul_add",
        "hypot",
        "remainder",
        "quantize",
        "from_ratio_u128",
    )
    print("Peak observed CU in the test dispatcher", *ops)
    for name in vm.count:
        print(f"{name:7}", *(vm.peak[name, op] for op in ops))


if __name__ == "__main__":
    main()
