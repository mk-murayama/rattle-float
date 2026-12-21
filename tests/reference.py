"""Independent oracle using rational numbers and integer square roots."""

from fractions import Fraction
from math import isqrt

from rattle_float import (
    DIV_BY_ZERO,
    DOWN,
    INEXACT,
    INVALID,
    NEAREST_AWAY,
    NEAREST_EVEN,
    UNDERFLOW,
    UP,
    Number,
    log2_floor,
    power2,
    rounded_integer,
)


def finite(x, negative_zero=False):
    return Number(x < 0 or (x == 0 and negative_zero), "finite", abs(Fraction(x)))


def signed_sum(x, y, mode):
    if x.infinite or y.infinite:
        if x.infinite and y.infinite and x.negative != y.negative:
            return Number(False, "snan")
        return x if x.infinite else y
    same = x.negative == y.negative
    return finite(x.value + y.value, x.negative if same else mode == DOWN)


def multiply(x, y):
    negative = x.negative != y.negative
    if x.infinite or y.infinite:
        return Number(negative, "snan" if x.zero or y.zero else "inf")
    return Number(negative, "finite", x.magnitude * y.magnitude)


def quotient(p, x, y, mode):
    negative = x.negative != y.negative
    if (x.infinite and y.infinite) or (x.zero and y.zero):
        return p.nan, INVALID
    if x.infinite or y.zero:
        inf = p.nan if p.finite_only else p.infinity | (negative * p.sign)
        return inf, 0 if x.infinite else DIV_BY_ZERO
    if x.zero or y.infinite:
        return negative * p.sign, 0
    return p.quantize(Number(negative, "finite", x.magnitude / y.magnitude), mode)


def square_root(p, x, mode):
    if x.zero:
        return p.sign * x.negative, 0
    if x.negative:
        return p.nan, INVALID
    if x.infinite:
        return p.infinity, 0

    def nearest_at(e):
        scaled = x.magnitude / power2(2 * (e - p.fraction))
        q = isqrt(int(scaled))
        if scaled == q * q:
            return q, 0
        # Compare the exact radicand with the square of the midpoint.
        delta = 4 * scaled - (2 * q + 1) ** 2
        if (
            mode == UP
            or (mode == NEAREST_AWAY and delta >= 0)
            or (mode == NEAREST_EVEN and (delta > 0 or (delta == 0 and q % 2)))
        ):
            q += 1
        return q, INEXACT

    e = log2_floor(x.magnitude) // 2
    q, status = nearest_at(e)
    if e < p.emin:
        tiny = e < p.emin - 1 or q < 2 * p.unit
        e = p.emin
        q, status = nearest_at(e)
        if tiny and status:
            status |= UNDERFLOW
    value, flags = p.quantize(finite(q * power2(e - p.fraction)), mode)
    return value, flags | status


def reference(p, op, a, b=0, c=0, mode=0):
    if mode not in range(5):
        return p.nan, INVALID
    x, y, z = map(p.unpack, (a, 0 if op == "scalbn" else b, c))
    if op == "hypot":
        if x.kind == "snan" or y.kind == "snan":
            return p.nan, INVALID
        if x.infinite or y.infinite:
            return p.infinity, 0
        if x.nan or y.nan:
            return p.nan, 0
        return square_root(p, finite(x.value**2 + y.value**2), mode)
    if op == "mul_add":
        inputs = (x, y, z)
    elif op in ("round_integral", "sqrt", "scalbn", "recip"):
        inputs = (x,)
    else:
        inputs = (x, y)
    if op == "mul_add" and ((x.zero and y.infinite) or (x.infinite and y.zero)):
        return p.nan, INVALID
    if any(n.nan for n in inputs):
        return p.nan, INVALID if any(n.kind == "snan" for n in inputs) else 0
    if op == "div":
        return quotient(p, x, y, mode)
    if op == "recip":
        return quotient(p, finite(1), x, 0)[0], 0
    if op == "mul":
        return p.quantize(multiply(x, y), mode)
    if op == "mul_add":
        return p.quantize(signed_sum(multiply(x, y), z, mode), mode)
    if op == "sub":
        y = Number(not y.negative, y.kind, y.magnitude)
    if op in ("add", "sub"):
        return p.quantize(signed_sum(x, y, mode), mode)
    if op == "sqrt":
        return square_root(p, x, mode)
    if op == "round_integral":
        if x.infinite:
            return p.quantize(x)
        n, lost = rounded_integer(x.magnitude, x.negative, mode)
        result = p.quantize(Number(x.negative, "finite", Fraction(n)))
        return result[0], INEXACT if lost else 0
    if op == "scalbn":
        if x.infinite or x.zero:
            return p.quantize(x)
        shift = min(max(b, -40000), 40000)
        return p.quantize(finite(x.value * power2(shift)), mode)
    if op in ("rem", "remainder"):
        if x.infinite or y.zero:
            return p.nan, INVALID
        if x.zero or y.infinite:
            return p.quantize(x)
        ratio = x.value / y.value
        n = int(ratio) if op == "rem" else round(ratio)
        return p.quantize(finite(x.value - n * y.value, x.negative))
    raise ValueError(op)


def compare(x, y):
    if x.nan or y.nan:
        return 0
    left = (-float("inf") if x.negative else float("inf")) if x.infinite else x.value
    right = (-float("inf") if y.negative else float("inf")) if y.infinite else y.value
    return (left == right) + 2 * (left < right) + 4 * (left <= right)


def classify(p, x):
    finite_value = x.kind == "finite"
    sub = finite_value and not x.zero and x.magnitude < power2(p.emin)
    flags = (
        x.zero,
        sub,
        finite_value and not sub and not x.zero,
        x.infinite,
        x.nan,
        finite_value,
        x.negative,
    )
    return sum(int(flag) << i for i, flag in enumerate(flags))
