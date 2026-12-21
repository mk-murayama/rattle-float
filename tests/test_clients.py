"""Cross-check the Python and JavaScript clients, including wire order."""

import json
import random
import struct
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import rattle_float as rf  # noqa: E402


def random_word(spec, rng):
    word = rng.getrandbits(spec.bits)
    if spec.explicit:
        word &= ~spec.unit
        if (word >> 64) & 0x7FFF:
            word |= spec.unit
    return word


def check_python():
    for value in (
        1.25,
        42,
        "",
        " ",
        ".",
        "1..2",
        "1_2",
        "0x1",
        "e10",
        "NaN9",
        "1e",
        "2e-1.1",
        "3e+2e1",
        "1" * 20001,
        "--3",
    ):
        try:
            rf.encode(value)
        except (TypeError, ValueError):
            continue
        raise AssertionError(value)
    rng = random.Random(0xB001)
    count = 0
    for name, spec in rf.FORMATS.items():
        words = (
            range(1 << spec.bits)
            if spec.bits <= 16
            else (random_word(spec, rng) for _ in range(2048))
        )
        for word in words:
            decoded = rf.decode(word, name)
            expected = spec.nan if spec.unpack(word).nan else word
            assert rf.encode(decoded, name) == expected, (name, word, decoded)
            assert spec.from_wire(spec.wire(word)) == word
            count += 1
        for data in (spec.storage // 8, None, b"", b"\0" * 17):
            try:
                spec.from_wire(data)
            except ValueError:
                continue
            raise AssertionError(data)
    for name, spec in rf.ALL_FORMATS.items():
        for word in (1, spec.maximum, spec.sign | 1, rf.encode("-0", name)):
            assert rf.encode(rf.exact(word, name), name) == word
    assert len(rf.exact(1, "f128")) == 16496
    assert rf.convert(0x3FB999999999999A, "f64", "d128")[0] == 0x2FFC314DC6448D933986922312364CE3
    assert rf.convert(0x7F800001, "f32", "d64") == (rf.DECIMALS["d64"].nan, rf.INVALID)
    for name, code in (("f16", "e"), ("f32", "f"), ("f64", "d")):
        for text in ("-0", "-.125", "0.1", "65504", "-Infinity", "3.141592653589793"):
            assert rf.FORMATS[name].wire(rf.encode(text, name)) == struct.pack(
                "<" + code, float(text)
            )
    assert (
        rf.encode("1.00000000000000011102230246251565404236316680908203125") == 0x3FF0000000000000
    )
    above = "1.00000000000000011102230246251565404236316680908203125000001"
    assert rf.encode(above) == 0x3FF0000000000001
    assert rf.encode("0.1", "f128") == 0x3FFB999999999999999999999999999A
    assert rf.encode("0.1", "f80") == 0x3FFBCCCCCCCCCCCCCCCD
    for value in ("-0", "-1e-4932", "-inf", "-.2", "-snan"):
        result = subprocess.check_output(
            [sys.executable, ROOT / "rattle_float.py", "f128", value], text=True
        )
        assert rf.FORMATS["f128"].literal(rf.encode(value, "f128")) in result
    print(f"Python decimal and byte round trips passed for {count:,} encodings")


def vectors():
    rng = random.Random(0xABCDEF)
    values = [
        "-0",
        "+0.0",
        "  12.e4 ",
        ".1",
        "-.5",
        "1.5",
        "0.1",
        "3.141592653589793238462643383279502884197",
        "9007199254740993",
        "-Infinity",
        "nan",
        "-snan",
        "+INF",
        "448",
        "464",
        "465",
        "480",
        "65519",
        "-65520",
        "1e-5",
        "-1e+99",
        "1e309",
        "1.7976931348623157e308",
        "1e4932",
        "-1e-4932",
        "6.4751751194380251109244389582276465525e-4966",
        "-1e-5000",
        "9e+5000",
        "1e99999999999999999999",
        "-1e-999999999999999999",
        "0e-999999999999999999",
        "1e" + "0" * 200 + "1",
        "0." + "1" * 8190,
    ]
    for name, spec in rf.FORMATS.items():
        for k in (spec.fraction, spec.fraction + 1, spec.fraction + 2):
            values.append("1." + str(5**k).zfill(k))
        for word in (1, spec.maximum, spec.pack(spec.emin, spec.unit)):
            values.append(spec.decimal(word))
    for spec in rf.DECIMALS.values():
        for word in (0, 1, spec.maximum, spec.pack(0, 10**spec.precision - 1), spec.pack(-2, 120)):
            values.append(spec.decimal(word))
    values += [
        "1.0000005",
        "12345665",
        "1.20",
        "1.20E+99",
        "1E-6176",
        "-9.90000E6144",
        "1E-6177",
        "-9.9999999999999999999999999999999995E6144",
        "-0.00",
        "0E-398",
        "1.2345678901234567890123456789e-6000",
    ]
    for _ in range(300):
        digits = str(rng.getrandbits(128))
        exponent = rng.choice([10, 60, 340, 5000, 6200])
        values.append(f"{rng.choice(['-', ''])}{digits}e{rng.randint(-exponent, exponent)}")
    for text in values:
        for name, spec in rf.ALL_FORMATS.items():
            number = rf.parse_decimal(text) if name in rf.DECIMALS else rf.parse(text)
            for mode in range(6):  # also test the invalid-mode response
                word, flags = spec.quantize(number, mode)
                yield [
                    name,
                    text,
                    mode,
                    spec.literal(word),
                    spec.wire(word).hex(),
                    flags,
                    spec.decimal(word),
                ]


def conversions():
    rng = random.Random(31279)
    for source, p in rf.ALL_FORMATS.items():
        words = [
            0,
            p.sign,
            1,
            p.maximum,
            p.nan,
            rf.encode("0.1", source),
            rf.encode("-1.50", source),
        ]
        if p.infinity is not None:
            words += [p.infinity, p.infinity | p.sign]
            words += [p.nan | (p.sign >> 6) if source in rf.DECIMALS else p.infinity + 1]
        words += [rng.getrandbits(p.bits) for _ in range(8)]
        for target in rf.ALL_FORMATS:
            if source == target:
                continue
            for bits in words:
                for m in range(5):
                    answer, flags = rf.convert(bits, source, target, m)
                    yield [source, target, hex(bits), m, hex(answer), flags]


def main():
    if not __debug__:
        raise SystemExit("Run tests without Python's -O flag")
    check_python()
    cases = list(vectors())
    pairs = list(conversions())
    result = subprocess.run(
        ["node", ROOT / "tests" / "client.js"],
        check=True,
        input=json.dumps([cases, pairs]),
        text=True,
        stdout=subprocess.PIPE,
    )
    outputs = json.loads(result.stdout)
    assert len(outputs) == len(cases)
    for case, actual in zip(cases, outputs):
        expected = case[-1]
        if case[0] in rf.DECIMALS or expected in ("NaN", "-0", "0", "Infinity", "-Infinity"):
            assert expected == actual, (case, actual)
        else:
            assert Decimal(expected) == Decimal(actual), (case, actual)
    print(f"All 110 format directions matched on {len(pairs):,} conversions")
    print(f"Python and JavaScript agreed on {len(cases):,} conversions including status flags")


if __name__ == "__main__":
    main()
