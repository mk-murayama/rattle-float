"""Build a test-only dispatcher and run the public API inside LiteSVM.

The on-chain program sees ordinary typed Rattle values. The test wire format
pads input words to 128 bits so all formats can share a harness.
"""

import os
import subprocess
from collections import defaultdict
from pathlib import Path
from shutil import copyfile

from dispatch import ALL_TYPES, DECIMALS, MASK, OPS, TYPES, solana_source
from solders.instruction import AccountMeta, Instruction
from solders.keypair import Keypair
from solders.litesvm import LiteSVM
from solders.pubkey import Pubkey
from solders.transaction import Transaction
from solders.transaction_metadata import FailedTransactionMetadata

ROOT = Path(__file__).resolve().parents[1]


def build(directory, names=TYPES, bundle=None):
    work = Path(directory).resolve()
    work.mkdir(exist_ok=True, parents=True)
    if bundle:
        copyfile(bundle, work / "rattle_float.rt")
    else:
        if set(names) & TYPES.keys():
            copyfile(ROOT / "float.rt", work / "float.rt")
        if set(names) & DECIMALS.keys():
            copyfile(ROOT / "decimal.rt", work / "decimal.rt")
        if set(names) & TYPES.keys() and set(names) & DECIMALS.keys():
            copyfile(ROOT / "radix.rt", work / "radix.rt")
    (work / "driver.rt").write_text(solana_source(names, bundled=bool(bundle)))
    subprocess.run(
        ["rattlec", "build", "driver.rt", "--strict", "-o", "driver.so"],
        cwd=work,
        check=True,
    )
    return work / "driver.so"


class Driver:
    def __init__(self, program, native=None):
        self.vm = LiteSVM().with_transaction_history(0)
        self.program = Pubkey.new_unique()
        self.payer = Keypair()
        self.viewer = AccountMeta(self.payer.pubkey(), True, False)
        self.vm.add_program_from_file(self.program, os.fspath(program))
        self.vm.airdrop(self.payer.pubkey(), 10**11)
        self.count = defaultdict(int)
        self.peak = defaultdict(int)
        self.native = native
        self.batch = []
        self.matched = 0

    def call(self, fmt, method, x, y=0, z=0, mode=0):
        data = bytes([list(ALL_TYPES).index(fmt), OPS.index(method)])
        data += b"".join((n & MASK).to_bytes(16, "little") for n in (x, y, z))
        data += bytes([mode])
        ix = Instruction(self.program, data, [self.viewer])
        tx = Transaction.new_signed_with_payer(
            [ix], self.payer.pubkey(), [self.payer], self.vm.latest_blockhash()
        )
        result = self.vm.send_transaction(tx)
        match result:
            case FailedTransactionMetadata():
                call = f"{fmt}::{method}({x:#x}, {y:#x}, {z:#x}) mode={mode}"
                raise AssertionError(f"LiteSVM rejected {call}\n{result}")
        self.count[fmt] += 1
        self.peak[fmt, method] = max(self.peak[fmt, method], result.compute_units_consumed())
        prefix = "Program log: "
        (log,) = [s[len(prefix) :] for s in result.logs() if s.startswith(prefix)]
        lo, hi, status, _, _ = (int(n, 16) for n in log.split(", "))
        bits = lo | (hi << 64)
        if self.native:
            self.batch.append((data, bits, status))
            if len(self.batch) == 8192:
                self._compare()
        return bits, status

    def _compare(self):
        # Bounded batches avoid a subprocess or a pipe round-trip per instruction.
        request = b"".join(data for data, _, _ in self.batch)
        result = subprocess.run(
            [self.native], input=request, stdout=subprocess.PIPE, check=True
        ).stdout
        if len(result) != 24 * len(self.batch):
            raise AssertionError(
                f"native driver returned {len(result)} bytes for {len(self.batch)} calls"
            )
        for i, (data, want, flags) in enumerate(self.batch):
            row = result[i * 24 : i * 24 + 24]
            got = int.from_bytes(row[:16], "little")
            status = int.from_bytes(row[16:], "little")
            if (got, status) != (want, flags):
                fmt, op = list(ALL_TYPES)[data[0]], OPS[data[1]]
                raise AssertionError(
                    f"{fmt}::{op} request={data.hex()} "
                    f"native=({got:#x}, {status}) LiteSVM=({want:#x}, {flags})"
                )
        self.matched += len(self.batch)
        self.batch.clear()

    def finish(self):
        if self.native:
            if self.batch:
                self._compare()
            if self.matched != sum(self.count.values()) or not self.matched:
                raise AssertionError("incomplete native replay")
            print(f"Native and LiteSVM matched on {self.matched:,} result and status pairs.")


if __name__ == "__main__":
    from argparse import ArgumentParser

    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--all", action="store_true", help="include both binary and decimal formats"
    )
    parser.add_argument("--bundle", type=Path, help="use one portable module for all formats")
    args = parser.parse_args()
    build(args.directory, ALL_TYPES if args.all or args.bundle else TYPES, args.bundle)
