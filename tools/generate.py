"""Emit standalone Rattle modules and demo code from the arithmetic kernels.

Solana's rattlec 0.4 has no generics or macros. The wrappers bind storage word sizes
and encodings at generation time. Arithmetic lives in the readable src files.
"""

import argparse
import sys
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from textwrap import indent

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rattle_float import DECIMALS, Number, encode
from rattle_float import FORMATS as SPECS
from tools.radix import table

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"


def literal(n):
    return "0x" + format(n, "_x")


@dataclass(frozen=True)
class Format:
    name: str
    bits: int
    f: int
    bias: int

    @property
    def ty(self):
        return f"u{128 if self.bits == 80 else self.bits}"

    @property
    def core(self):
        return "small" if self.bits <= 64 else "wide"

    @property
    def sign(self):
        return 1 << (self.bits - 1)

    @property
    def internal_sign(self):
        if self.bits == 80:
            return 1 << 78
        if self.f == 3:
            return 256
        return self.sign

    def normal(self, biased, fraction=0):
        if self.bits == 80:
            return (biased << 64) | (int(biased != 0) << 63) | fraction
        return (biased << self.f) | fraction

    def constant(self, digits):
        value = Fraction(digits)
        e = 0
        while value >= 2:
            value /= 2
            e += 1
        return self.normal(e + self.bias, round((value - 1) * (1 << self.f)))

    def decode(self, x, wide=True):
        if self.bits == 80:
            return f"super::decode80({x})"
        if self.f == 3:
            return f"super::decode_e4({x})" + (" as u128" if wide else "")
        ty = "u128" if wide else "u64"
        return x if ty == self.ty else f"{x} as {ty}"

    def encode(self, x, wide=True):
        if self.bits == 80:
            return f"super::encode80({x})"
        if self.f == 3:
            arg = f"{x} as u64" if wide else x
            return f"super::encode_e4({arg})"
        ty = "u128" if wide else "u64"
        return x if ty == self.ty else f"{x} as {self.ty}"


FORMATS = [
    Format("f16", 16, 10, 15),
    Format("bf16", 16, 7, 127),
    Format("f32", 32, 23, 127),
    Format("f64", 64, 52, 1023),
    Format("f128", 128, 112, 16383),
    Format("f80", 80, 63, 16383),
    Format("e4m3fn", 8, 3, 7),
    Format("e5m2", 8, 2, 15),
]

PI = "3.14159265358979323846264338327950288419716939937510582097494459230781640628"
E = "2.71828182845904523536028747135266249775724709369995957496696762772407663035"


def kernel(wide):
    name, bits = ("wide", 128) if wide else ("small", 64)
    order = [52, 23, 10, 7, 2, 3] if not wide else [112, 63, 52, 23, 10, 7, 2, 3]
    cases = {p.f: f"({literal(p.internal_sign)}, {p.bias})" for p in FORMATS}
    lines = [f"fn layout(f: i64) -> (u{bits}, i64) {{"]
    for f in order[:-1]:
        lines.append(f"    if f == {f} {{ return {cases[f]}; }}")
    lines.extend(["    " + cases[order[-1]], "}"])
    src = (SRC / "kernel.rt.in").read_text()
    src = src.replace("@W@", f"u{bits}").replace("@BITS@", str(bits))
    src = src.replace("@LAYOUT@", "\n".join(lines))
    if wide:
        src += "\n" + (SRC / "product.rt").read_text()
    src += "\n" + (SRC / f"{name}.rt").read_text()
    return f"mod {name} {{\n" + indent(src, "    ") + "}"


def emitter(lines, t):
    def fn(name, params, expr, ret=t):
        head = f"pub fn {name}({params}) -> {ret}"
        if len(head + expr) < 98 and "\n" not in expr:
            lines.append(f"{head} {{ {expr} }}")
        else:
            lines.extend([head + " {", indent(expr, "    "), "}"])

    return fn


def api(p):
    t, f = p.ty, p.f
    inf = p.sign if f == 3 else p.normal(2 * p.bias + 1)
    maximum = 126 if f == 3 else p.normal(2 * p.bias, (1 << f) - 1)
    constants = {
        "ZERO": 0,
        "NEG_ZERO": p.sign,
        "ONE": p.normal(p.bias),
        "PI": p.constant(PI),
        "TAU": p.constant(2 * Fraction(PI)),
        "E": p.constant(E),
        "EPSILON": p.normal(p.bias - f),
        "MIN_SUBNORMAL": 1,
        "MIN_POSITIVE": p.normal(1),
        "MAX": maximum,
        "MIN": p.sign | maximum,
    }
    if f != 3:
        constants.update(INFINITY=inf, NEG_INFINITY=p.sign | inf)
    constants["NAN"] = 127 if f == 3 else inf | (1 << (f - 1))
    lines = [f"pub const {k}: {t} = {literal(v)};" for k, v in constants.items()]
    lines += [
        f"pub const MANTISSA_DIGITS: u32 = {f + 1};",
        f"const SIGN: {t} = {literal(p.sign)};",
        "",
    ]

    fn = emitter(lines, t)
    single = f"x: {t}"
    pair = f"a: {t}, b: {t}"
    if p.bits == 80:
        fn("canonicalize", single, "super::encode80(super::decode80(x))")
        fn("is_canonical", single, "canonicalize(x) == x", "bool")
    x = "canonicalize(x)" if p.bits == 80 else "x"
    a, b = (x.replace("(x)", f"({n})") if p.bits == 80 else n for n in ("a", "b"))
    fn("neg", single, "x ^ SIGN")
    fn("abs", single, "x & !SIGN")
    fn("copysign", pair, "abs(a) | (b & SIGN)")
    fn("is_sign_negative", single, "x & SIGN != 0", "bool")
    fn("is_nan", single, "abs(x) == NAN" if f == 3 else f"abs({x}) > INFINITY", "bool")
    fn(
        "is_signaling_nan",
        "_x: u8" if f == 3 else single,
        "false" if f == 3 else f"is_nan(x) && {x} & {literal(1 << (f - 1))} == 0",
        "bool",
    )
    fn(
        "is_infinite",
        "_x: u8" if f == 3 else single,
        "false" if f == 3 else f"abs({x}) == INFINITY",
        "bool",
    )
    fn("is_finite", single, f"abs({x}) <= MAX", "bool")
    fn("is_zero", single, f"abs({x}) == 0", "bool")
    fn("is_subnormal", single, f"abs({x}) != 0 && abs({x}) < MIN_POSITIVE", "bool")
    fn("is_normal", single, f"is_finite(x) && abs({x}) >= MIN_POSITIVE", "bool")
    fn("eq", pair, f"({a} == {b} && !is_nan(a)) || (is_zero(a) && is_zero(b))", "bool")
    fn(
        "lt",
        pair,
        f"""if is_nan(a) || is_nan(b) || (is_zero(a) && is_zero(b)) {{ return false; }}
if (a ^ b) & SIGN != 0 {{ return a & SIGN != 0; }}
if a & SIGN == 0 {{ {a} < {b} }} else {{ {a} > {b} }}""",
        "bool",
    )
    fn("le", pair, "lt(a, b) || eq(a, b)", "bool")
    fn(
        "min",
        pair,
        f"""if is_nan(a) {{ if is_nan(b) {{ return NAN; }} return {b}; }}
if is_nan(b) || lt(a, b) || (eq(a, b) && is_sign_negative(a)) {{ {a} }} else {{ {b} }}""",
    )
    fn(
        "max",
        pair,
        f"""if is_nan(a) {{ if is_nan(b) {{ return NAN; }} return {b}; }}
if is_nan(b) || lt(b, a) || (eq(a, b) && !is_sign_negative(a)) {{ {a} }} else {{ {b} }}""",
    )
    upward = "if is_nan(x) { return NAN; }\n"
    upward += (
        "if x == MAX { return MAX; }\n"
        if f == 3
        else f"if {x} == INFINITY {{ return INFINITY; }}\n"
    )
    upward += "if is_zero(x) { return MIN_SUBNORMAL; }\n"
    if p.bits == 80:
        upward += """let u = super::decode80(x);
super::encode80(if x & SIGN == 0 { u + 1 } else { u - 1 })"""
    else:
        upward += "if x & SIGN == 0 { x + 1 } else { x - 1 }"
    fn("next_up", single, upward)
    fn("next_down", single, "if is_nan(x) { return NAN; }\nneg(next_up(neg(x)))")
    lines.append("")

    def rounded(name, params, call, wide=True):
        default = call.replace(", mode)", ", 0)") + ".0"
        fn(name, params, p.encode(default, wide))
        fn(
            name + "_round",
            params + ", mode: u8",
            f"let (v, s) = {call};\n({p.encode('v', wide)}, s)",
            f"({t}, u8)",
        )

    for name in ("add", "sub", "mul", "div", "sqrt"):
        if name == "sub":
            fn("sub", pair, "add(a, neg(b))")
            fn(
                "sub_round",
                pair + ", mode: u8",
                "add_round(a, neg(b), mode)",
                f"({t}, u8)",
            )
            continue
        wide = p.core == "wide"
        args = ["x"] if name == "sqrt" else ["a", "b"]
        words = ", ".join(p.decode(v, wide) for v in args)
        rounded(
            name,
            single if name == "sqrt" else pair,
            f"super::{p.core}::{name}({words}, {f}, mode)",
            wide,
        )
    words = ", ".join(p.decode(v) for v in ("a", "b", "c"))
    rounded("mul_add", pair + f", c: {t}", f"super::wide::fused({words}, {f}, mode)")
    rounded(
        "hypot",
        pair,
        f"super::wide::hypot({p.decode('a')}, {p.decode('b')}, {f}, mode)",
    )
    fn(
        "frexp",
        single,
        f"let (v, e) = super::wide::split({p.decode('x')}, {f});\n({p.encode('v')}, e)",
        f"({t}, i32)",
    )
    rounded(
        "from_parts",
        "negative: bool, coefficient: u128, e: i32",
        f"super::wide::pack(if negative {{ {literal(p.internal_sign)}u128 }} else {{ 0 }}, "
        f"coefficient, e as i64 + {f + 3}, {f}, mode)",
    )
    rounded(
        "scalbn",
        single + ", n: i32",
        f"super::wide::scale({p.decode('x')}, n, {f}, mode)",
    )
    fn(
        "round_integral",
        single + ", mode: u8",
        f"let (v, s) = super::wide::integral({p.decode('x')}, {f}, mode);\n({p.encode('v')}, s)",
        f"({t}, u8)",
    )
    for method, mode in (
        ("trunc", 1),
        ("floor", 2),
        ("ceil", 3),
        ("round", 4),
        ("round_ties_even", 0),
    ):
        fn(method, single, f"round_integral(x, {mode}).0")
    fn("recip", single, "div(ONE, x)")
    for name, nearest in (("rem", "false"), ("remainder", "true")):
        fn(name, pair, f"{name}_status(a, b).0")
        call = f"super::wide::residue({p.decode('a')}, {p.decode('b')}, {f}, {nearest})"
        fn(
            name + "_status",
            pair,
            f"let (v, s) = {call};\n({p.encode('v')}, s)",
            f"({t}, u8)",
        )
    lines.append("")
    rounded(
        "from_ratio",
        "n: i64, d: i64",
        f"super::wide::ratio(n.unsigned_abs(), d.unsigned_abs(), (n < 0) != (d < 0), {f}, mode)",
    )
    rounded(
        "from_ratio_u64",
        "n: u64, d: u64",
        f"super::wide::ratio(n, d, false, {f}, mode)",
    )

    rounded(
        "from_ratio_i128",
        "n: i128, d: i128",
        f"super::wide::ratio128(n.unsigned_abs(), d.unsigned_abs(), (n < 0) != (d < 0), {f}, mode)",
    )
    rounded(
        "from_ratio_u128",
        "n: u128, d: u128",
        f"super::wide::ratio128(n, d, false, {f}, mode)",
    )

    for bits in (8, 16, 32, 64, 128):
        for signed in (True, False):
            integer = ("i" if signed else "u") + str(bits)
            wide = bits == 128 or p.core == "wide"
            engine = "wide" if wide else "small"
            storage = "u128" if wide else "u64"
            mag = "n.unsigned_abs()" if signed else "n"
            if bits != (128 if wide else 64):
                mag += " as " + storage
            sign = (
                f"if n < 0 {{ {literal(p.internal_sign)}{storage} }} else {{ 0 }}"
                if signed
                else "0"
            )
            call = f"super::{engine}::pack({sign}, {mag}, {f + 3}, {f}, mode)"
            rounded(f"from_{integer}", f"n: {integer}", call, wide)
            opt = f"super::{engine}::integer({p.decode('x', wide)}, {f}, {bits}, {str(signed).lower()})"
            value = "v" if integer == storage else f"v as {integer}"
            fn(
                f"to_{integer}",
                single,
                f"if let Some(v) = {opt} {{ return Some({value}); }}\nNone",
                f"Option<{integer}>",
            )
    lines.append("")
    for src in FORMATS:
        if src != p:
            wide = p.core == "wide" or src.core == "wide"
            engine = "wide" if wide else "small"
            rounded(
                f"from_{src.name}",
                f"x: {src.ty}",
                f"super::{engine}::convert({src.decode('x', wide)}, {src.f}, {f}, mode)",
                wide,
            )
    return f"pub mod {p.name} {{\n" + indent("\n".join(lines), "    ") + "\n}"


def render():
    header = """// Rattle Float. Copy this file next to your program and write mod float;
// All floating values travel as integer bit patterns. MIT, see LICENSE.
// Generated by tools/generate.py from src/. Edit the kernels and regenerate.
// Default arithmetic rounds once to nearest, ties to even.
// Functions ending in _round accept a rounding mode and return (bits, flags)."""
    blocks = [
        header,
        (SRC / "status.rt").read_text().rstrip(),
        (SRC / "common.rt").read_text().rstrip(),
        kernel(False),
        kernel(True),
    ]
    blocks.extend(api(p) for p in FORMATS)
    return "\n\n".join(blocks) + "\n"


def decimal_api(spec):
    t = f"u{spec.bits}"
    p = spec.precision
    maximum = spec.maximum

    constants = {
        "ZERO": spec.pack(0, 0),
        "NEG_ZERO": spec.sign | spec.pack(0, 0),
        "ONE": spec.pack(0, 1),
        "EPSILON": spec.pack(1 - p, 1),
        "PI": encode(PI, spec.name),
        "E": encode(E, spec.name),
        "TAU": encode(
            "6.28318530717958647692528676655900576839433879875021", spec.name
        ),
        "MIN_SUBNORMAL": 1,
        "MIN_POSITIVE": 10 ** (p - 1),
        "MAX": maximum,
        "MIN": maximum | spec.sign,
        "NAN": spec.nan,
        "INFINITY": spec.infinity,
        "NEG_INFINITY": spec.sign | spec.infinity,
    }
    lines = [f"pub const {k}: {t} = {literal(v)};" for k, v in constants.items()]
    lines += [
        f"pub const DIGITS: u32 = {p};",
        f"pub const MIN_QUANTUM: i32 = {-spec.bias};",
        f"pub const MAX_QUANTUM: i32 = {spec.context().Etop()};",
        f"const SIGN: {t} = {literal(spec.sign)};",
        "",
    ]
    fn = emitter(lines, t)
    single = f"x: {t}"
    pair = f"a: {t}, b: {t}"

    def wide(x):
        return x if t == "u128" else f"{x} as u128"

    def narrow(x):
        return x if t == "u128" else f"{x} as {t}"

    x, a, b, c = map(wide, "xabc")
    fn("neg", single, "x ^ SIGN")
    fn("abs", single, "x & !SIGN")
    fn("copysign", pair, "abs(a) | (b & SIGN)")
    fn("is_sign_negative", single, "x & SIGN != 0", "bool")
    fn("is_nan", single, "abs(x) >= NAN", "bool")
    fn("is_signaling_nan", single, "abs(x) >= NAN + (SIGN >> 6)", "bool")
    fn("is_infinite", single, "abs(x) >= INFINITY && abs(x) < NAN", "bool")
    fn("is_finite", single, "abs(x) < INFINITY", "bool")
    fn("is_zero", single, f"super::unpack({x}, {p}).0 == 0", "bool")
    fn("is_subnormal", single, f"super::subnormal({x}, {p})", "bool")
    fn("is_normal", single, "is_finite(x) && !is_zero(x) && !is_subnormal(x)", "bool")
    fn("canonicalize", single, narrow(f"super::canonical({x}, {p})"))
    fn("normalize", single, narrow(f"super::normalize({x}, {p})"))
    fn("next_up", single, narrow(f"super::adjacent({x}, true, {p})"))
    fn("next_down", single, narrow(f"super::adjacent({x}, false, {p})"))
    fn(
        "coefficient",
        single,
        f"if !is_finite(x) {{ return None; }}\nSome(super::unpack({x}, {p}).0)",
        "Option<u128>",
    )
    fn(
        "exponent",
        single,
        f"if !is_finite(x) {{ return None; }}\nSome(super::unpack({x}, {p}).1 as i32)",
        "Option<i32>",
    )
    for name, cmp in (("eq", "== 0"), ("lt", "< 0"), ("le", "<= 0")):
        fn(name, pair, f"super::compare({a}, {b}, {p}) {cmp}", "bool")
    for name, pred in (
        ("min", "lt(a, b) || (eq(a, b) && is_sign_negative(a))"),
        ("max", "lt(b, a) || (eq(a, b) && !is_sign_negative(a))"),
    ):
        fn(
            name,
            pair,
            f"""if is_nan(a) {{ if is_nan(b) {{ return NAN; }} return canonicalize(b); }}
if is_nan(b) || {pred} {{ return canonicalize(a); }}
canonicalize(b)""",
        )
    lines.append("")

    def rounded(name, params, call):
        fn(name, params, narrow(call.replace(", mode)", ", 0)") + ".0"))
        fn(
            name + "_round",
            params + ", mode: u8",
            f"let (v, s) = {call};\n({narrow('v')}, s)",
            f"({t}, u8)",
        )

    for name in ("add", "mul", "div", "hypot"):
        rounded(name, pair, f"super::{name}({a}, {b}, {p}, mode)")
    fn("sub", pair, "add(a, neg(b))")
    fn("sub_round", pair + ", mode: u8", "add_round(a, neg(b), mode)", f"({t}, u8)")
    rounded("mul_add", pair + f", c: {t}", f"super::fused({a}, {b}, {c}, {p}, mode)")
    rounded("sqrt", single, f"super::sqrt({x}, {p}, mode)")
    fn("recip", single, "div(ONE, x)")
    fn(
        "frexp10",
        single,
        f"let (v, e) = super::split({x}, {p});\n({narrow('v')}, e)",
        f"({t}, i32)",
    )
    for name, nearest in (("rem", "false"), ("remainder", "true")):
        fn(name, pair, f"{name}_status(a, b).0")
        call = f"super::residue({a}, {b}, {p}, {nearest})"
        fn(
            name + "_status",
            pair,
            f"let (v, s) = {call};\n({narrow('v')}, s)",
            f"({t}, u8)",
        )
    rounded("scaleb", single + ", n: i32", f"super::convert({x}, {p}, {p}, n, mode)")
    rounded("quantize", single + ", q: i32", f"super::quantize({x}, q, {p}, mode)")
    fn(
        "round_integral",
        single + ", mode: u8",
        f"let (v, s) = super::integral({x}, {p}, mode);\n({narrow('v')}, s)",
        f"({t}, u8)",
    )
    for name, mode in (
        ("trunc", 1),
        ("floor", 2),
        ("ceil", 3),
        ("round", 4),
        ("round_ties_even", 0),
    ):
        fn(name, single, f"round_integral(x, {mode}).0")
    rounded(
        "from_parts",
        "negative: bool, coefficient: u128, q: i32",
        f"super::parts(negative, coefficient, q, {p}, mode)",
    )
    for ty in ("i64", "u64", "i128", "u128"):
        name = "from_ratio" if ty == "i64" else "from_ratio_" + ty
        signed = ty[0] == "i"
        inputs = "n.unsigned_abs(), d.unsigned_abs()" if signed else "n, d"
        if ty.endswith("64"):
            inputs = inputs.replace(", ", " as u128, ") + " as u128"
        sign = "(n < 0) != (d < 0)" if signed else "false"
        rounded(
            name, f"n: {ty}, d: {ty}", f"super::ratio({inputs}, {sign}, 0, {p}, mode)"
        )
    for bits in (8, 16, 32, 64, 128):
        for signed in (True, False):
            ty = ("i" if signed else "u") + str(bits)
            mag = "n.unsigned_abs()" if signed else "n"
            if bits != 128:
                mag += " as u128"
            sign = "n < 0" if signed else "false"
            rounded(
                f"from_{ty}", f"n: {ty}", f"super::parts({sign}, {mag}, 0, {p}, mode)"
            )
            opt = f"super::integer({x}, {p}, {bits}, {str(signed).lower()})"
            value = "v" if ty == "u128" else f"v as {ty}"
            fn(
                f"to_{ty}",
                single,
                f"if let Some(v) = {opt} {{ return Some({value}); }}\nNone",
                f"Option<{ty}>",
            )
    for other in DECIMALS.values():
        if other != spec:
            raw = "x" if other.bits == 128 else "x as u128"
            rounded(
                f"from_{other.name}",
                f"x: u{other.bits}",
                f"super::convert({raw}, {other.precision}, {p}, 0, mode)",
            )
    return f"pub mod {spec.name} {{\n" + indent("\n".join(lines), "    ") + "\n}"


def render_decimal():
    blocks = [
        (
            "// Rattle Float. Copy this file next to your program and write mod decimal;\n"
            "// BID decimal32, decimal64 and decimal128. MIT, see LICENSE.\n"
            "// Generated by tools/generate.py from src/. Default rounding is nearest-even."
        ),
        (SRC / "status.rt").read_text().rstrip(),
        (SRC / "decimal.rt").read_text().rstrip(),
    ]
    blocks.extend(decimal_api(p) for p in DECIMALS.values())
    return "\n\n".join(blocks) + "\n"


def render_orbits():
    """Quantize the true angle once at each width, without host trig."""

    x = Fraction(PI) / 120
    cosine, sine = Fraction(1), x
    c, s = cosine, sine
    for k in range(2, 40, 2):
        c *= -x * x / ((k - 1) * k)
        s *= -x * x / (k * (k + 1))
        cosine += c
        sine += s
    values = {
        "COS": cosine,
        "SIN": sine,
        "FOCAL": 4,
        "Z": Fraction("0.8"),
        "Y": Fraction("0.6"),
        "CX": Fraction("0.5"),
        "CY": Fraction("-0.65"),
        "RADIUS": Fraction("0.16"),
    }
    parts = [
        "// Demo only. Generated from src/orbit.rt.in by tools/generate.py.\n"
        "use super::float::{" + ", ".join(p.name for p in FORMATS) + "};\n"
        "use super::decimal::{" + ", ".join(DECIMALS) + "};"
    ]
    for p in [*FORMATS, *DECIMALS.values()]:
        ty = f"u{128 if p.bits == 80 else p.bits}"
        text = (SRC / "orbit.rt.in").read_text().rstrip()
        text = text.replace("@F@", p.name).replace("@T@", ty)
        for name, value in values.items():
            if p.name in DECIMALS:
                number = p.context().divide(
                    Decimal(value.numerator), Decimal(value.denominator)
                )
                bits = p.bits_for(number)
            else:
                number = Number(value < 0, "finite", abs(Fraction(value)))
                bits = SPECS[p.name].quantize(number)[0]
            text = text.replace(f"@{name}@", literal(bits) + ty)
        if p.bits <= 64:
            log = "sol::log_u64(u as u64, v as u64, px as u64, py as u64, hit as u64);"
        else:
            log = (
                "sol::log_u64(u as u64, (u >> 64) as u64, v as u64, (v >> 64) as u64, hit as u64);\n"
                "    sol::log_u64(px as u64, (px >> 64) as u64, py as u64, (py >> 64) as u64, 0);"
            )
        parts.append(text.replace("@LOG@", log))
    return "\n\n".join(parts) + "\n"


def render_radix():
    header = [
        "// Rattle Float. Optional binary / decimal conversions. MIT, see LICENSE.",
        "// Use mod float; mod decimal; mod radix; in your program.",
        "// Generated by tools/generate.py from src/. Edit the kernels and regenerate.",
        "use super::float::{"
        + ", ".join(p.name for p in FORMATS)
        + ", flags, rounding};",
        "use super::decimal::{" + ", ".join(DECIMALS) + "};",
    ]
    parts = [
        "\n".join(header),
        (SRC / "product.rt").read_text().rstrip(),
        (SRC / "radix.rt").read_text().rstrip(),
        table(),
    ]
    types = {p.name: p.ty for p in FORMATS} | {
        name: f"u{p.bits}" for name, p in DECIMALS.items()
    }
    for name, ty in types.items():
        lines = [f"fn read_{name}(x: {ty}) -> (u128, i32, bool) {{"]
        if name == "f80":
            lines.append("    let x = f80::canonicalize(x);")
        lines += [
            f"    let negative = {name}::is_sign_negative(x);",
            f"    if {name}::is_nan(x) {{",
            f"        return (if {name}::is_signaling_nan(x) {{ SNAN }} else {{ QNAN }}, 0, false);",
            "    }",
            f"    if {name}::is_infinite(x) {{ return (INF, 0, negative); }}",
        ]
        if name in DECIMALS:
            lines += [
                f"    if let Some(c) = {name}::coefficient(x) {{",
                f"        if let Some(q) = {name}::exponent(x) {{ return to_binary(c, q, negative); }}",
                "    }",
                "    (SNAN, 0, false)",
            ]
        else:
            spec = SPECS[name]
            f = spec.fraction
            cast = "" if ty == "u128" else " as u128"
            lines += [
                f"    let mag = {name}::abs(x){cast};",
                f"    let exp = (mag >> {f + spec.explicit}) as i64;",
                f"    let m = (mag & {literal((1 << f) - 1)}) | (((exp != 0) as u128) << {f});",
                f"    to_decimal(m, exp.max(1) - {spec.bias + f}, negative)",
            ]
        lines += [
            "}",
            "",
            f"fn write_{name}(v: (u128, i32, bool), mode: u8) -> ({ty}, u8) {{",
            "    let (c, e, negative) = v;",
            "    if mode > rounding::NEAREST_AWAY || c == SNAN {",
            f"        return ({name}::NAN, flags::INVALID);",
            "    }",
            f"    if c == QNAN {{ return ({name}::NAN, 0); }}",
        ]
        if name == "e4m3fn":
            lines.append("    if c == INF { return (e4m3fn::NAN, flags::INVALID); }")
        else:
            lines += [
                "    if c == INF {",
                f"        return (if negative {{ {name}::NEG_INFINITY }} else {{ {name}::INFINITY }}, 0);",
                "    }",
            ]
        lines += [f"    {name}::from_parts_round(negative, c, e, mode)", "}"]
        parts.append("\n".join(lines))
    for source, st in types.items():
        lines = []
        for target, tt in types.items():
            if (source in DECIMALS) == (target in DECIMALS):
                continue
            name = f"{source}_to_{target}"
            fn = emitter(lines, tt)
            fn(name, f"x: {st}", f"{name}_round(x, 0).0")
            fn(
                name + "_round",
                f"x: {st}, mode: u8",
                f"write_{target}(read_{source}(x), mode)",
                f"({tt}, u8)",
            )
        parts.append("\n".join(lines))
    return "\n\n".join(parts) + "\n"


def render_bundle(modules):
    """A drop-in module for upstream Rattle and Solana, with the MIT notice."""
    license_text = (ROOT / "LICENSE").read_text().strip()
    parts = [
        "// Rattle Float. Generated by tools/generate.py. Use mod rattle_float;\n"
        "// Import formats from rattle_float::float and rattle_float::decimal.\n"
        + "\n".join(("// " + line).rstrip() for line in license_text.splitlines())
        + "\n#![dialect(Rust)]"
    ]
    for name in ("float", "decimal", "radix"):
        body = modules[name + ".rt"]
        # Omit the instructions for using the file on its own.
        while body.startswith("//"):
            body = body.partition("\n")[2]
        parts.append(f"pub mod {name} {{\n" + indent(body.lstrip("\n"), "    ") + "}")
    return "\n\n".join(parts) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="fail if generated Rattle files are stale"
    )
    args = parser.parse_args()
    outputs = {
        "float.rt": render(),
        "decimal.rt": render_decimal(),
        "radix.rt": render_radix(),
        "orbits.rt": render_orbits(),
    }
    outputs["rattle_float.rt"] = render_bundle(outputs)
    for filename, data in outputs.items():
        path = ROOT / filename
        if args.check:
            if path.read_text() != data:
                raise SystemExit(
                    f"Regenerate {filename} with python3 tools/generate.py"
                )
        else:
            path.write_text(data)
