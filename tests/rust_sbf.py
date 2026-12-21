"""Run the independent Cargo-built Solana program with dynamic test vectors."""

import argparse
import sys
from decimal import Decimal
from pathlib import Path
from random import Random

from solders.instruction import Instruction
from solders.keypair import Keypair
from solders.litesvm import LiteSVM
from solders.pubkey import Pubkey
from solders.transaction import Transaction
from solders.transaction_metadata import FailedTransactionMetadata

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reference import finite, quotient, reference
from verify_decimal import boundaries, oracle, random_word
from verify_formats import random_bits, samples
from verify_radix import expected as conversion
from verify_radix import vectors

from rattle_float import ALL_FORMATS, DECIMALS

ROOT = Path(__file__).resolve().parents[1]
PROGRAM = ROOT / "tests" / "sbf" / "target" / "deploy" / "rattle_float_sbf_check.so"


def expected(p, name, x, y, z, mode):
    if p.name in DECIMALS:
        if name == "ratio":
            return oracle(p, "div", Decimal(x), Decimal(y), None, mode)
        return oracle(p, name, p.unpack(x), p.unpack(y), p.unpack(z), mode)
    if name == "ratio":
        return quotient(p, finite(x), finite(y), mode)
    return reference(p, name, x, y, z, mode)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--program", type=Path, default=PROGRAM)
    parser.add_argument(
        "--samples", type=int, default=128, help="triples per mode, per format"
    )
    args = parser.parse_args()
    vm = LiteSVM().with_transaction_history(0)
    program = Pubkey.new_unique()
    payer = Keypair()
    vm.add_program_from_file(program, str(args.program))
    vm.airdrop(payer.pubkey(), 10**11)

    def send(data):
        ix = Instruction(program, data, [])
        tx = Transaction.new_signed_with_payer(
            [ix], payer.pubkey(), [payer], vm.latest_blockhash()
        )
        return vm.send_transaction(tx)

    rng = Random(509)
    total = 0
    for tag, p in enumerate(ALL_FORMATS.values()):
        dec = p.name in DECIMALS
        words = boundaries(p) if dec else samples(p)
        generate = random_word if dec else random_bits
        count = peak = 0
        for i in range(len(words) + args.samples * 5):
            mode = i % 5
            if i < len(words):
                x, y, z = words[i], words[-1 - i], words[5 * i % len(words)]
            else:
                x, y, z = (generate(p, rng) for _ in range(3))
            for op, name in enumerate(
                ("add", "sub", "mul", "div", "sqrt", "mul_add", "ratio")
            ):
                if name == "ratio":
                    x, y = rng.getrandbits(128), rng.getrandbits(128)
                bits, flags = expected(p, name, x, y, z, mode)
                data = bytes([tag, op, mode, flags]) + b"".join(
                    n.to_bytes(16, "little") for n in (x, y, z, bits)
                )
                result = send(data)
                if isinstance(result, FailedTransactionMetadata):
                    raise AssertionError(
                        (
                            p.name,
                            name,
                            mode,
                            hex(x),
                            hex(y),
                            hex(z),
                            hex(bits),
                            flags,
                            result,
                        )
                    )
                if count == 0:
                    # Negative control. Changing just one expected bit must fail.
                    wrong = data[:-1] + bytes([data[-1] ^ 1])
                    if not isinstance(send(wrong), FailedTransactionMetadata):
                        raise AssertionError(
                            "SBF harness accepted a wrong expected word"
                        )
                peak = max(peak, result.compute_units_consumed())
                count += 1
        total += count
        print(f"{p.name:7} {count:,} Rust SBF checks, peak {peak:,} CU", flush=True)
    print(f"{total:,} Rust SBF arithmetic checks passed in LiteSVM", flush=True)
    peak = casts = 0
    for source, src in enumerate(ALL_FORMATS.values()):
        for x, mode in vectors(src, rng, args.samples):
            for target, dst in enumerate(ALL_FORMATS.values()):
                if (src.name in DECIMALS) == (dst.name in DECIMALS):
                    continue
                bits, flags = conversion(src, dst, x, mode)
                data = bytes([source, 7 + target, mode, flags]) + b"".join(
                    n.to_bytes(16, "little") for n in (x, 0, 0, bits)
                )
                result = send(data)
                if isinstance(result, FailedTransactionMetadata):
                    raise AssertionError(
                        (src.name, dst.name, mode, hex(x), hex(bits), flags, result)
                    )
                peak = max(peak, result.compute_units_consumed())
                casts += 1
    print(f"{casts:,} Rust SBF cross-radix conversions passed, peak {peak:,} CU")
    print(f"{total + casts:,} Rust SBF checks passed in LiteSVM")


if __name__ == "__main__":
    main()
