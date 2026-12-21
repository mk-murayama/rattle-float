"""Check the compiled program in LiteSVM and export the two orbit traces."""
import json
import math
from pathlib import Path
from random import Random
from struct import pack, unpack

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


def check_example():
    example = Pubkey.new_unique()
    vm.add_program_from_file(example, "example.so")
    ix = Instruction(example, b"", [])
    tx = Transaction.new_signed_with_payer(
        [ix], payer.pubkey(), [payer], vm.latest_blockhash()
    )
    result = vm.send_transaction(tx)
    assert not isinstance(result, FailedTransactionMetadata), result
    message = "Program log: 0x3ff0000000000001, 0x3f800000, 0x0, 0x0, 0x0"
    assert message in result.logs(), result.logs()
    print("Example verified. One binary64 step above 1 rounds to 1 in binary32.")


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
        ix = Instruction(program, data, [viewer])
        tx = Transaction.new_signed_with_payer(
            [ix], payer.pubkey(), [payer], vm.latest_blockhash()
        )
        result = vm.send_transaction(tx)
        self.count += 1
        if error is not None:
            assert isinstance(result, FailedTransactionMetadata), (op, args, result)
            assert f"Custom({error})" in str(result.err()), result
            return
        assert not isinstance(result, FailedTransactionMetadata), (op, args, result)
        cu = result.compute_units_consumed()
        self.peak[op] = max(self.peak[op], cu)
        prefix = "Program log: "
        log, = [s[len(prefix):] for s in result.logs() if s.startswith(prefix)]
        return tuple(int(n, 16) for n in log.split(", ")), cu

    def check(self, op, args, *expected):
        words, _ = self.invoke(op, *args)
        assert words == expected + (0,) * (5 - len(expected)), (
            self.width, op, [hex(a) for a in args], words, expected,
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
            0, 1, 2, 3, normal // 2, normal - 1, normal, normal + 1,
            self.encode(2 ** (-f - 1)), self.encode(2 ** -f), self.encode(0.5),
            one - 1, one, one + 1, self.encode(2), self.encode(3),
            limit - 1, limit, limit + 1, self.encode(2 * self.sign) - 1,
            self.encode(2 * self.sign), self.inf - 1, self.inf, self.inf + 1, self.nan + 7,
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

    def orbit(self):
        # Feed back only VM state. Recreate every step independently, rounding
        # each host operation to the selected precision before the next step.
        def rnd(n):
            return self.decode(self.encode(n))

        x, y = 1.0, 0.0
        c, s = rnd(math.cos(math.tau / 240)), rnd(math.sin(math.tau / 240))
        for _ in range(240):
            words, cu = self.invoke(8, self.encode(x), self.encode(y))
            u = rnd(rnd(c * x) - rnd(s * y))
            v = rnd(rnd(s * x) + rnd(c * y))
            scale = rnd(4 / rnd(4 + rnd(rnd(0.8) * v)))
            px, py = rnd(u * scale), rnd(rnd(rnd(0.6) * v) * scale)
            dx, dy = rnd(px - 0.5), rnd(py + rnd(0.65))
            hit = rnd(rnd(dx * dx) + rnd(dy * dy)) <= rnd(rnd(0.16) * rnd(0.16))
            assert words == (*map(self.encode, (u, v, px, py)), hit), words
            x, y = self.decode(words[0]), self.decode(words[1])
            # Hex strings keep all 64 bits intact in JavaScript.
            yield (f"{words[2]:0{self.width // 4}x}", f"{words[3]:0{self.width // 4}x}", words[4], cu)
        drift = math.hypot(x - 1.0, y)
        assert drift < (1e-5 if self.width == 32 else 1e-13)
        print(f"binary{self.width} orbit state after one revolution differs by {drift:.3g}")


check_example()
single, double = Format(32), Format(64)
output = "// LiteSVM projected x and y (raw hex bits), hit, CU\nconst traces = {\n"
for current, other in ((single, double), (double, single)):
    current.test(other)
    frames = list(current.orbit())
    hits = sum(row[2] for row in frames)
    assert 0 < hits < len(frames)
    print(f"{len(frames)} VM orbit steps verified, {hits} inside the disk")
    print("Peak observed CU per successful instruction in tag order", current.peak)
    rows = ",\n".join(json.dumps(row, separators=(",", ":")) for row in frames)
    output += f"{current.width}: [\n{rows}\n],\n"
Path("trace.js").write_text(output + "};\n", encoding="utf-8")
