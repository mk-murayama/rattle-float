"""Check the compiled program in LiteSVM and export all eleven orbit traces."""

import json
import math
import sys
from fractions import Fraction
from pathlib import Path
from random import Random
from struct import pack, unpack

from rattle_float import ALL_FORMATS, DECIMALS, encode

sys.path.insert(0, str(Path(__file__).resolve().parent / "tests"))
from reference import reference
from solders.instruction import AccountMeta, Instruction
from solders.keypair import Keypair
from solders.litesvm import LiteSVM
from solders.pubkey import Pubkey
from solders.transaction import Transaction
from solders.transaction_metadata import FailedTransactionMetadata

if not __debug__:
    raise RuntimeError("Run without -O to enable assertions")

vm = LiteSVM().with_transaction_history(0)
program = Pubkey.new_unique()
payer = Keypair()
viewer = AccountMeta(payer.pubkey(), True, False)
vm.add_program_from_file(program, "demo.so")
vm.airdrop(payer.pubkey(), 10**10)


def run_example(filename):
    example = Pubkey.new_unique()
    vm.add_program_from_file(example, filename)
    ix = Instruction(example, b"", [])
    tx = Transaction.new_signed_with_payer([ix], payer.pubkey(), [payer], vm.latest_blockhash())
    result = vm.send_transaction(tx)
    assert not isinstance(result, FailedTransactionMetadata), result
    return result


def check_examples():
    run_example("portable.so")  # A nonzero status fails the transaction.
    result = run_example("example.so")
    message = "Program log: 0x3ff0000000000001, 0x3f800000, 0x0, 0x0, 0x0"
    assert message in result.logs(), result.logs()
    result = run_example("precision.so")
    above = (1, 0x3FFF000000000000, 0x3FF0000000000000, 1, 0)
    root = encode("1.414213562373095048801688724209698", "d128")
    decimal = (encode("0.3", "d64"), encode("1.00", "d64"), 1, root & (2**64 - 1), root >> 64)
    converted = (0x3F800001, 0x3F800000, 1, encode("1.5", "d64"), 0)
    assert list(records(result)) == [above, decimal, converted], result.logs()
    print("Examples verified. Binary, decimal and cross-radix results matched the expected words.")


def invoke(data):
    ix = Instruction(program, data, [viewer])
    tx = Transaction.new_signed_with_payer([ix], payer.pubkey(), [payer], vm.latest_blockhash())
    return vm.send_transaction(tx)


def records(result):
    prefix = "Program log: "
    for line in result.logs():
        if line.startswith(prefix):
            yield tuple(int(n, 16) for n in line[len(prefix) :].split(", "))


class Format:
    def __init__(self, width):
        self.width = width
        self.word, self.value = ("I", "f") if width == 32 else ("Q", "d")
        self.fraction = 23 if width == 32 else 52
        self.base = 0 if width == 32 else 16
        self.sign = 1 << (width - 1)
        self.mask = (1 << width) - 1
        self.inf = self.encode(math.inf)
        self.nan = self.inf | (1 << (self.fraction - 1))
        self.peak = [0] * 12
        self.count = 0

    def decode(self, bits):
        return unpack("<" + self.value, pack("<" + self.word, bits))[0]

    def encode(self, value):
        if math.isnan(value):
            return self.nan
        try:
            return unpack("<" + self.word, pack("<" + self.value, value))[0]
        except OverflowError:
            return self.encode(math.copysign(math.inf, value))

    def invoke(self, op, *args, error=None):
        data = pack("<B" + self.word * len(args), self.base + op, *args)
        result = invoke(data)
        self.count += 1
        if error is not None:
            assert isinstance(result, FailedTransactionMetadata), (op, args, result)
            assert f"Custom({error})" in str(result.err()), result
            return
        assert not isinstance(result, FailedTransactionMetadata), (op, args, result)
        cu = result.compute_units_consumed()
        self.peak[op] = max(self.peak[op], cu)
        (words,) = records(result)
        return words, cu

    def check(self, op, args, *expected):
        words, _ = self.invoke(op, *args)
        assert words == expected + (0,) * (5 - len(expected)), (
            self.width,
            op,
            [hex(a) for a in args],
            words,
            expected,
        )

    def pair(self, a, b):
        x, y = self.decode(a), self.decode(b)
        self.check(0, (a, b), self.encode(x + y))
        self.check(1, (a, b), self.encode(x - y))
        self.check(2, (a, b), self.encode(x * y))
        if y != 0:
            quotient = self.encode(x / y)
        elif x == 0 or math.isnan(x):
            quotient = self.nan
        else:
            quotient = self.inf | ((a ^ b) & self.sign)
        self.check(3, (a, b), quotient)
        self.check(5, (a, b), x == y, x < y, x <= y, math.isfinite(x), math.isnan(x))

    def unary(self, a, other):
        x = self.decode(a)
        self.check(4, (a,), self.encode(math.sqrt(x) if x >= 0 else math.nan))
        n = a if a < self.sign else a - (1 << self.width)
        self.check(6, (a,), self.encode(n))
        if -self.sign <= x < self.sign:
            self.check(7, (a,), int(x) & self.mask)
        else:
            self.invoke(7, a, error=6000)
        self.check(9, (a,), self.encode(a))
        if 0 <= x < 1 << self.width:
            self.check(10, (a,), int(x))
        else:
            self.invoke(10, a, error=6000)
        self.check(11, (a,), other.encode(x))

    def test(self, other):
        f = self.fraction
        normal = 1 << f
        one = self.encode(1)
        limit = self.encode(self.sign)
        # Zeros, subnormals, ties at one, cancellation, conversion limits,
        # overflow, infinities, signaling and quiet NaNs, with both signs.
        magnitudes = [
            0,
            1,
            2,
            3,
            normal // 2,
            normal - 1,
            normal,
            normal + 1,
            self.encode(2 ** (-f - 1)),
            self.encode(2**-f),
            self.encode(0.5),
            one - 1,
            one,
            one + 1,
            self.encode(2),
            self.encode(3),
            limit - 1,
            limit,
            limit + 1,
            self.encode(2 * self.sign) - 1,
            self.encode(2 * self.sign),
            self.inf - 1,
            self.inf,
            self.inf + 1,
            self.nan + 7,
        ]
        edges = [m | sign for m in magnitudes for sign in (0, self.sign)]
        for a in edges:
            self.unary(a, other)
            for b in edges:
                self.pair(a, b)

        for n in (2 ** (f + 1) + 1, 2 ** (f + 1) + 3, self.sign - 1):
            self.unary(n, other)
            self.unary(-n & self.mask, other)
        if self.width == 64:
            for n in (2**-150, 2**-126 - 2**-150, 1 + 2**-24, 2**128 - 2**103):
                for offset in (-1, 0, 1):
                    self.unary(self.encode(n) + offset, other)

        rng = Random(314159)
        subnormal = self.sign | (normal - 1)
        for _ in range(1024):
            a, b = rng.getrandbits(self.width), rng.getrandbits(self.width)
            self.pair(a, b)
            self.pair(a & subnormal, b & subnormal)
            self.unary(a, other)
        print(f"binary{self.width} passed {self.count:,} arithmetic and conversion checks")


def record(name, tag):
    """Check every operation with exact rationals. Feed back only VM output."""
    p = ALL_FORMATS[name]
    decimal = name in DECIMALS
    if decimal:
        ctx = p.context()
        operations = {"add": ctx.add, "sub": ctx.subtract, "mul": ctx.multiply, "div": ctx.divide}

    def value(text):
        return encode(text, name)

    def op(method, a, b):
        if decimal:
            return p.bits_for(operations[method](p.unpack(a), p.unpack(b)))
        return reference(p, method, a, b)[0]

    def rational(bits):
        return Fraction(p.unpack(bits)) if decimal else p.unpack(bits).value

    # Independent high-precision values of cos(pi/120), sin(pi/120).
    cosine = value("0.99965732497555728003676088836767987594987597124107846126460636623924229747")
    sine = value("0.02617694830787315261061168555411266379339102768010863821878634505083489384")
    tilt, depth, focal = map(value, ("0.6", "0.8", "4"))
    cx, cy, r = map(value, ("0.5", "-0.65", "0.16"))
    radius2 = op("mul", r, r)
    x, y = value("1"), value("0")
    frames = []
    for i in range(240):
        result = invoke(bytes([tag]) + p.wire(x) + p.wire(y))
        assert not isinstance(result, FailedTransactionMetadata), (name, i, result)
        if p.bits <= 64:
            (words,) = records(result)
        else:
            state, projected = records(result)
            words = (
                state[0] | (state[1] << 64),
                state[2] | (state[3] << 64),
                projected[0] | (projected[1] << 64),
                projected[2] | (projected[3] << 64),
                state[4],
            )
        u = op("sub", op("mul", cosine, x), op("mul", sine, y))
        v = op("add", op("mul", sine, x), op("mul", cosine, y))
        scale = op("div", focal, op("add", focal, op("mul", depth, v)))
        px = op("mul", u, scale)
        py = op("mul", op("mul", tilt, v), scale)
        dx, dy = op("sub", px, cx), op("sub", py, cy)
        dist = op("add", op("mul", dx, dx), op("mul", dy, dy))
        hit = rational(dist) <= rational(radius2)
        assert words == (u, v, px, py, hit), (name, i, words, u, v, px, py, hit)
        x, y = words[:2]
        frames.append(
            (
                f"{words[2]:0{p.bits // 4}x}",
                f"{words[3]:0{p.bits // 4}x}",
                words[4],
                result.compute_units_consumed(),
            )
        )

    drift_squared = (rational(x) - 1) ** 2 + rational(y) ** 2
    drift = f"{math.sqrt(drift_squared):.3g}"
    hits = [i + 1 for i, row in enumerate(frames) if row[2]]
    if p.bits >= 32:
        assert hits == list(range(192, 202))
    peak = max(row[3] for row in frames)
    print(f"{name:7} drift={drift}  hits={hits}  peak CU={peak}")
    rows = ",\n".join(json.dumps(row, separators=(",", ":")) for row in frames)
    return f'{name}: {{drift: "{drift}", frames: [\n{rows}\n]}},\n', peak


check_examples()
single, double = Format(32), Format(64)
for current, other in ((single, double), (double, single)):
    current.test(other)
tags = {
    "f32": 8,
    "f64": 24,
    "f16": 32,
    "bf16": 33,
    "f80": 34,
    "f128": 35,
    "e4m3fn": 36,
    "e5m2": 37,
    "d32": 38,
    "d64": 39,
    "d128": 40,
}
output = "// LiteSVM projected x and y (raw hex bits), hit, CU\nconst traces = {\n"
for name, tag in tags.items():
    trace, peak = record(name, tag)
    output += trace
    if name == "f32":
        single.peak[8] = peak
    if name == "f64":
        double.peak[8] = peak
for p in (single, double):
    print(f"binary{p.width} peak observed CU per successful instruction", p.peak)
Path("trace.js").write_text(output + "};\n", encoding="utf-8")
