"""Exact decimal and wire helpers for Rattle Float (standard library only).

Use strings for decimal inputs. No conversion passes through a Python float.
Run "python3 rattle_float.py f128 0.1" for a Rattle literal and wire bytes.
"""

import decimal
import re
import sys
from argparse import ArgumentParser
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation, localcontext
from fractions import Fraction

NEAREST_EVEN, TO_ZERO, DOWN, UP, NEAREST_AWAY = range(5)
INEXACT, UNDERFLOW, OVERFLOW, DIV_BY_ZERO, INVALID = 1, 2, 4, 8, 16
MODES = ("nearest-even", "zero", "down", "up", "nearest-away")


def power2(e):
    return Fraction(1 << e, 1) if e >= 0 else Fraction(1, 1 << -e)


def log2_floor(value):
    n, d = value.numerator, value.denominator
    e = n.bit_length() - d.bit_length()
    return e - (value < power2(e))


def rounded_integer(value, negative, mode):
    """Round a nonnegative rational in the requested direction."""
    q, r = divmod(value.numerator, value.denominator)
    if not r:
        return q, False
    half = 2 * r - value.denominator
    up = (
        (mode == UP and not negative)
        or (mode == DOWN and negative)
        or (mode == NEAREST_AWAY and half >= 0)
        or (mode == NEAREST_EVEN and (half > 0 or (half == 0 and q % 2 == 1)))
    )
    return q + up, True


@dataclass(frozen=True)
class Number:
    negative: bool
    kind: str = "finite"
    magnitude: Fraction = Fraction(0)

    @property
    def nan(self):
        return self.kind in ("nan", "snan")

    @property
    def infinite(self):
        return self.kind == "inf"

    @property
    def zero(self):
        return self.kind == "finite" and not self.magnitude

    @property
    def value(self):
        if self.kind != "finite":
            raise ValueError(f"{self.kind} has no finite rational value")
        return -self.magnitude if self.negative else self.magnitude


@dataclass(frozen=True)
class Word:
    name: str
    bits: int

    @property
    def storage(self):
        return self.bits

    def literal(self, bits):
        if not 0 <= bits < 1 << self.storage:
            raise ValueError(f"expected an unsigned {self.storage}-bit word")
        return f"0x{bits:0{self.storage // 4}x}u{self.storage}"

    def wire(self, bits):
        """Little-endian field bytes. x87 uses a zero-padded Rattle u128."""
        return bits.to_bytes(self.storage // 8, "little")

    def from_wire(self, data):
        if not isinstance(data, (bytes, bytearray)) or len(data) != self.storage // 8:
            raise ValueError(f"expected {self.storage // 8} little-endian bytes")
        return int.from_bytes(data, "little")


@dataclass(frozen=True)
class Format(Word):
    exponent: int
    fraction: int
    explicit: bool = False
    finite_only: bool = False

    @property
    def storage(self):
        return 128 if self.explicit else self.bits

    @property
    def sign(self):
        return 1 << (self.bits - 1)

    @property
    def bias(self):
        return (1 << (self.exponent - 1)) - 1

    @property
    def emin(self):
        return 1 - self.bias

    @property
    def emax(self):
        return self.bias + self.finite_only

    @property
    def unit(self):
        return 1 << self.fraction

    @property
    def infinity(self):
        if self.finite_only:
            return None
        return self.sign - self.unit

    @property
    def nan(self):
        return self.sign - 1 if self.finite_only else self.infinity + self.unit // 2

    @property
    def maximum(self):
        if self.finite_only:
            return self.sign - 2
        return self.infinity - 1 - (self.unit if self.explicit else 0)

    def pack(self, exponent, significand):
        """Encode an already-rounded positive finite value."""
        if significand < self.unit:
            return significand
        if self.explicit:
            return ((exponent + self.bias) << 64) | significand
        return ((exponent + self.bias - 1) << self.fraction) + significand

    def unpack(self, bits):
        if not 0 <= bits < 1 << self.storage:
            raise ValueError(f"expected an unsigned {self.storage}-bit word")
        if self.explicit and bits >> 80:
            return Number(False, "snan")
        negative = bool(bits & self.sign)
        mag = bits & (self.sign - 1)
        e = mag >> (self.fraction + self.explicit)
        frac = mag % self.unit
        if self.explicit:
            integer = bool(mag & self.unit)
            if e and not integer:
                return Number(False, "snan")
            if integer and not e:
                e = 1
        if self.finite_only:
            if mag == self.nan:
                return Number(negative, "nan")
        elif e == (1 << self.exponent) - 1:
            if not frac:
                return Number(negative, "inf")
            return Number(negative, "nan" if frac >= self.unit // 2 else "snan")
        m = self.unit + frac if e else frac
        return Number(negative, "finite", m * power2(max(1, e) - self.bias - self.fraction))

    def overflow(self, negative, mode):
        inward = mode == TO_ZERO or mode == (UP if negative else DOWN)
        if self.finite_only and not inward:
            bits = self.nan
        else:
            bits = (self.maximum if inward else self.infinity) | (self.sign if negative else 0)
        return bits, OVERFLOW | INEXACT

    def quantize(self, number, mode=NEAREST_EVEN):
        """Round a Number directly to this format, returning (bits, flags)."""
        if mode not in range(5):
            return self.nan, INVALID
        sign = self.sign if number.negative else 0
        if number.nan:
            return self.nan, INVALID if number.kind == "snan" else 0
        if number.infinite:
            return (self.nan, INVALID) if self.finite_only else (sign | self.infinity, 0)
        if number.zero:
            return sign, 0
        value = number.magnitude
        exponent = log2_floor(value)
        if exponent > self.emax:
            return self.overflow(number.negative, mode)
        # Round the exact rational divided by the local spacing, without
        # using any of the guard-bit or multiword operations in float.rt.
        tiny = False
        if exponent < self.emin:
            if exponent + 1 == self.emin:
                q, _ = rounded_integer(
                    value / power2(exponent - self.fraction), number.negative, mode
                )
                tiny = q < 2 * self.unit
            else:
                tiny = True
            exponent = self.emin
        scaled = value / power2(exponent - self.fraction)
        q, inexact = rounded_integer(scaled, number.negative, mode)
        if q == 2 * self.unit:
            q = self.unit
            exponent += 1
        raw = self.pack(exponent, q)
        if raw > self.maximum:
            return self.overflow(number.negative, mode)
        status = (INEXACT | (UNDERFLOW if tiny else 0)) if inexact else 0
        return sign | raw, status

    def decimal(self, bits):
        """A decimal string with sufficient digits to recover the same finite value."""
        number = self.unpack(bits)
        if number.nan:
            return "NaN"
        sign = "-" if number.negative else ""
        if number.infinite:
            return sign + "Infinity"
        if number.zero:
            return sign + "0"
        digits = {2: 2, 3: 3, 7: 4, 10: 5, 23: 9, 52: 17, 63: 21, 112: 36}
        with localcontext(decimal.Context(prec=digits[self.fraction], rounding=ROUND_HALF_EVEN)):
            n = number.magnitude
            return sign + str(Decimal(n.numerator) / Decimal(n.denominator))


FORMATS = {
    p.name: p
    for p in (
        Format("e4m3fn", 8, 4, 3, finite_only=True),
        Format("e5m2", 8, 5, 2),
        Format("f16", 16, 5, 10),
        Format("bf16", 16, 8, 7),
        Format("f32", 32, 8, 23),
        Format("f64", 64, 11, 52),
        Format("f80", 80, 15, 63, explicit=True),
        Format("f128", 128, 15, 112),
    )
}


DECIMAL_MODES = (
    decimal.ROUND_HALF_EVEN,
    decimal.ROUND_DOWN,
    decimal.ROUND_FLOOR,
    decimal.ROUND_CEILING,
    decimal.ROUND_HALF_UP,
)


def decimal_flags(ctx):
    return sum(
        value
        for signal, value in (
            (decimal.Inexact, INEXACT),
            (decimal.Underflow, UNDERFLOW),
            (decimal.Overflow, OVERFLOW),
            (decimal.DivisionByZero, DIV_BY_ZERO),
            (decimal.InvalidOperation, INVALID),
        )
        if ctx.flags[signal]
    )


@dataclass(frozen=True)
class DecimalFormat(Word):
    """BID interchange bits. The decimal exponent preserves trailing zeros."""

    precision: int
    max_adjusted: int
    coefficient_bits: int

    @property
    def bias(self):
        return self.max_adjusted + self.precision - 2

    @property
    def sign(self):
        return 1 << (self.bits - 1)

    @property
    def nan(self):
        return 31 << (self.bits - 6)

    @property
    def infinity(self):
        return 30 << (self.bits - 6)

    @property
    def maximum(self):
        return self.pack(self.context().Etop(), 10**self.precision - 1)

    def context(self, mode=NEAREST_EVEN):
        return decimal.Context(
            prec=self.precision,
            Emin=1 - self.max_adjusted,
            Emax=self.max_adjusted,
            rounding=DECIMAL_MODES[mode],
            clamp=1,
            traps=[],
        )

    def pack(self, exponent, coefficient):
        k = self.coefficient_bits
        encoded = exponent + self.bias
        if not -self.bias <= exponent <= self.max_adjusted - self.precision + 1:
            raise ValueError("decimal exponent out of range")
        if not 0 <= coefficient < 10**self.precision:
            raise ValueError("decimal coefficient out of range")
        if coefficient < 1 << k:
            return (encoded << k) | coefficient
        return (3 << (self.bits - 3)) | (encoded << (k - 2)) | (coefficient - (1 << k))

    def bits_for(self, value):
        """Encode an already rounded Decimal, canonicalizing NaN."""
        sign = self.sign if value.is_signed() else 0
        if value.is_nan():
            return self.nan
        if value.is_infinite():
            return sign | self.infinity
        _, digits, exponent = value.as_tuple()
        return sign | self.pack(exponent, int("".join(map(str, digits))))

    def quantize(self, number, mode=NEAREST_EVEN):
        if mode not in range(5):
            return self.nan, INVALID
        if number.is_nan():
            return self.nan, INVALID if number.is_snan() else 0
        ctx = self.context(mode)
        value = ctx.create_decimal(number)
        return self.bits_for(value), decimal_flags(ctx)

    def unpack(self, bits):
        if not 0 <= bits < 1 << self.bits:
            raise ValueError(f"expected an unsigned {self.bits}-bit word")
        mag = bits & (self.sign - 1)
        sign = int(bool(bits & self.sign))
        if mag >= self.nan:
            return Decimal("sNaN" if mag & (self.sign >> 6) else "NaN")
        if mag >= self.infinity:
            return Decimal("-Infinity" if sign else "Infinity")
        k = self.coefficient_bits
        steering = 3 << (self.bits - 3)
        if mag >= steering:
            exponent = (mag ^ steering) >> (k - 2)
            coefficient = (1 << k) | (mag & ((1 << (k - 2)) - 1))
        else:
            exponent = mag >> k
            coefficient = mag & ((1 << k) - 1)
        if coefficient >= 10**self.precision:
            coefficient = 0
        return Decimal((sign, tuple(map(int, str(coefficient))), exponent - self.bias))

    def decimal(self, bits):
        return str(self.unpack(bits))


DECIMALS = {
    p.name: p
    for p in (
        DecimalFormat("d32", 32, 7, 96, 23),
        DecimalFormat("d64", 64, 16, 384, 53),
        DecimalFormat("d128", 128, 34, 6144, 113),
    )
}
ALL_FORMATS = FORMATS | DECIMALS


DECIMAL = re.compile(
    r"[+-]?(?:(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?|inf(?:inity)?|s?nan)",
    re.IGNORECASE,
)


def parse_decimal(text):
    if not isinstance(text, str):
        raise TypeError("pass the decimal as a string to avoid prior rounding")
    if len(text) > 20000 or not DECIMAL.fullmatch(text.strip()):
        raise ValueError("invalid decimal literal")
    text = text.strip()
    # Cap only exponents whose magnitude already exceeds the input
    # length plus the largest supported decimal exponent.
    if "e" in text.lower():
        mantissa, exp = text.lower().split("e")
        if len(exp.lstrip("+-0")) > 5:
            text = mantissa + ("e-99999" if exp.startswith("-") else "e99999")
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise ValueError("invalid decimal literal") from exc


def parse(text):
    value = parse_decimal(text)
    negative = value.is_signed()
    if value.is_nan():
        return Number(negative, "snan" if value.is_snan() else "nan")
    if value.is_infinite():
        return Number(negative, "inf")
    if value.is_zero():
        return Number(negative)
    # Beyond the widest exponent range only the sign and the fact of
    # overflow/underflow matter. Avoid allocating giant powers of ten.
    if abs(value.adjusted()) > 5000:
        magnitude = power2(20000 if value.adjusted() > 0 else -20000)
    else:
        magnitude = Fraction(value.copy_abs())
    return Number(negative, "finite", magnitude)


def encode_status(text, fmt="f64", mode=NEAREST_EVEN):
    number = parse_decimal(text) if fmt in DECIMALS else parse(text)
    return ALL_FORMATS[fmt].quantize(number, mode)


def encode(text, fmt="f64", mode=NEAREST_EVEN):
    return encode_status(text, fmt, mode)[0]


def decode(bits, fmt="f64"):
    return ALL_FORMATS[fmt].decimal(bits)


def exact(bits, fmt="f64"):
    """The exact decimal expansion. A binary128 subnormal can need 16,494 places."""
    if fmt in DECIMALS:
        return decode(bits, fmt)
    number = FORMATS[fmt].unpack(bits)
    if number.kind != "finite" or number.zero:
        return decode(bits, fmt)
    with localcontext(decimal.Context(prec=20000)):
        f = number.value
        return format(Decimal(f.numerator) / Decimal(f.denominator), "f")


def convert(bits, source, target, mode=NEAREST_EVEN):
    """Convert any two formats once, including cross-radix conversions."""
    number = ALL_FORMATS[source].unpack(bits)
    if source in FORMATS and target in FORMATS:
        return FORMATS[target].quantize(number, mode)
    if source in DECIMALS and target in DECIMALS:
        return DECIMALS[target].quantize(number, mode)
    if source in FORMATS and number.kind == "snan":
        return DECIMALS[target].nan, INVALID
    # Every finite binary value has a terminating decimal expansion.
    # Passing all digits avoids a rounded intermediate representation.
    return encode_status(exact(bits, source), target, mode)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("format", choices=[*ALL_FORMATS, "all"])
    parser.add_argument("value", help="decimal string, or 0x... for raw bits")
    parser.add_argument(
        "--from", dest="source", choices=ALL_FORMATS, help="source format of raw 0x... bits"
    )
    parser.add_argument("--round", choices=MODES, default=MODES[0])
    parser.add_argument(
        "--exact", action="store_true", help="print every digit of the stored value"
    )
    # argparse treats negative scientific notation as a switch. Only
    # escape a token that has already passed the decimal grammar.
    argv = [(" " + s) if s.startswith("-") and DECIMAL.fullmatch(s) else s for s in sys.argv[1:]]
    args = parser.parse_args(argv)
    if args.source and not args.value.lower().startswith("0x"):
        parser.error("--from requires a hexadecimal input starting with 0x")
    for name in ALL_FORMATS if args.format == "all" else (args.format,):
        spec = ALL_FORMATS[name]
        try:
            if args.value.lower().startswith("0x"):
                bits, status = int(args.value, 16), 0
                if args.source:
                    bits, status = convert(bits, args.source, name, MODES.index(args.round))
            else:
                bits, status = encode_status(args.value, name, MODES.index(args.round))
            shown = exact(bits, name) if args.exact else spec.decimal(bits)
            print(
                f"{name:7} {spec.literal(bits)}  {shown}  "
                f"LE={spec.wire(bits).hex()}  flags=0x{status:02x}"
            )
        except ValueError as exc:
            parser.error(str(exc))


if __name__ == "__main__":
    main()
