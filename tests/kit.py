"""Optional interoperability check with a local mk-murayama/rattle-kit checkout."""

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from solders.instruction import AccountMeta, Instruction
from solders.keypair import Keypair
from solders.litesvm import LiteSVM
from solders.pubkey import Pubkey
from solders.transaction import Transaction
from solders.transaction_metadata import FailedTransactionMetadata

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rattle_float import ALL_FORMATS, encode

ROOT = Path(__file__).resolve().parents[1]


def traces():
    # Parse only the frame arrays, without running the JavaScript.
    source = (ROOT / "trace.js").read_text(encoding="utf8")
    groups = re.findall(r'(\w+): \{drift: "[^"]+", frames: (\[.*?\])\},', source, re.S)
    assert len(groups) == len(ALL_FORMATS)
    assert {name for name, _ in groups} == set(ALL_FORMATS)
    for name, rows in groups:
        frames = json.loads(rows)
        assert len(frames) == 240
        yield name, frames


def decode_logs(result, wide):
    prefix = "Program log: "
    logs = [
        tuple(int(s, 16) for s in line[len(prefix) :].split(", "))
        for line in result.logs()
        if line.startswith(prefix)
    ]
    if not wide:
        (words,) = logs
        return words
    (xl, xh, yl, yh, contact), (pl, ph, ql, qh, zero) = logs
    assert zero == 0
    return xl | xh << 64, yl | yh << 64, pl | ph << 64, ql | qh << 64, contact


def replay(so, codec):
    vm = LiteSVM().with_transaction_history(0)
    program = Pubkey.new_unique()
    payer = Keypair()
    vm.add_program_from_file(program, str(so))
    vm.airdrop(payer.pubkey(), 10**11)
    viewer = AccountMeta(payer.pubkey(), True, False)
    total = 0
    for name, frames in traces():
        inst = "orbit" + (name[1:] if re.fullmatch("f[0-9]+", name) else "_" + name)
        p = ALL_FORMATS[name]
        x, y = encode("1", name), encode("0", name)
        for i, (px, py, hit, cu) in enumerate(frames, 1):
            args = {"x": x, "y": y}
            data = codec.encode(inst, args)
            assert codec.decode(data)["args"] == args
            assert data[1:] == p.wire(x) + p.wire(y)
            ix = Instruction(program, data, [viewer])
            tx = Transaction.new_signed_with_payer(
                [ix], payer.pubkey(), [payer], vm.latest_blockhash()
            )
            result = vm.send_transaction(tx)
            assert not isinstance(result, FailedTransactionMetadata), result
            x, y, u, v, contact = decode_logs(result, p.bits > 64)
            expected = (int(px, 16), int(py, 16), hit, cu)
            assert (u, v, contact, result.compute_units_consumed()) == expected, (
                name,
                i,
            )
            total += 1
        print(f"{inst:14} {len(frames)} frames matched")
    print(f"Rattle Wire and the LiteSVM replay matched for {total:,} frames")


def main():
    if not __debug__:
        raise RuntimeError("Run without -O to enable assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kit", type=Path, help="path to a trusted Rattle Kit checkout")
    parser.add_argument(
        "--before", type=Path, help="also compare a previous IDL with Rattle Diff"
    )
    args = parser.parse_args()
    kit = args.kit.resolve()
    sys.path.insert(0, str(kit / "wire"))
    from rattle_wire import Codec

    idl = ROOT / "demo.json"
    if args.before:
        subprocess.run(
            ["node", kit / "diff/cli.js", args.before, idl, "--strict"],
            check=True,
        )
    with tempfile.TemporaryDirectory() as directory:
        so = Path(directory) / "demo.so"
        generated = so.with_suffix(".json")
        subprocess.run(
            ["rattlec", "build", "demo.rt", "--strict", "-o", so, "--idl", generated],
            cwd=ROOT,
            check=True,
        )
        assert idl.read_bytes() == generated.read_bytes()
        replay(so, Codec(json.loads(idl.read_text(encoding="utf8"))))


if __name__ == "__main__":
    main()
