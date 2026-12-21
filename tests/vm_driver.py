"""Build a test-only dispatcher and run the public API inside LiteSVM.

The on-chain program sees ordinary typed Rattle values. The test wire format
pads input words to 128 bits so all formats can share a harness.
"""

import os
import subprocess
from collections import defaultdict
from pathlib import Path
from shutil import copyfile

from solders.instruction import AccountMeta, Instruction
from solders.keypair import Keypair
from solders.litesvm import LiteSVM
from solders.pubkey import Pubkey
from solders.transaction import Transaction
from solders.transaction_metadata import FailedTransactionMetadata

ROOT = Path(__file__).resolve().parents[1]
TYPES = {
    "f16": "u16",
    "bf16": "u16",
    "f32": "u32",
    "f64": "u64",
    "f80": "u128",
    "f128": "u128",
    "e4m3fn": "u8",
    "e5m2": "u8",
}
DECIMALS = {"d32": "u32", "d64": "u64", "d128": "u128"}
ALL_TYPES = TYPES | DECIMALS
BINARY_ONLY = {"frexp", "scalbn"} | {"from_" + n for n in TYPES}
DECIMAL_ONLY = [
    "frexp10",
    "scaleb",
    "quantize",
    "from_parts",
    "normalize",
    "canonicalize",
    "coefficient",
    "exponent",
] + ["from_" + n for n in DECIMALS]
INTS = [f"{prefix}{n}" for n in (8, 16, 32, 64, 128) for prefix in ("i", "u")]
OPS = (
    [
        "add",
        "sub",
        "mul",
        "div",
        "sqrt",
        "mul_add",
        "round_integral",
        "scalbn",
        "rem",
        "remainder",
        "from_ratio",
        "from_ratio_u64",
        "next_up",
        "next_down",
        "min",
        "max",
        "copysign",
        "compare",
        "classify",
        "floor",
        "ceil",
        "round",
        "round_ties_even",
        "trunc",
        "recip",
        "hypot",
        "frexp",
        "from_ratio_i128",
        "from_ratio_u128",
    ]
    + ["from_" + t for t in TYPES]
    + ["from_" + t for t in INTS]
    + ["to_" + t for t in INTS]
    + DECIMAL_ONLY
    + ["is_signaling_nan"]
)
NONE = 256
MASK = (1 << 128) - 1


def source(names):
    modules = []
    if set(names) & TYPES.keys():
        modules.append("mod float;")
    if set(names) & DECIMALS.keys():
        modules.append("mod decimal;")
    bridge = len(modules) == 2
    if bridge:
        modules.append("mod radix;")
    lines = [
        "#![dialect(Rust)]\n"
        + "\n".join(modules)
        + """

#[accounts]
struct Read {
    #[signer]
    viewer: Account,
}

fn log_result(v: u128, status: u64) -> u64 {
    sol::log_u64(v as u64, (v >> 64) as u64, status, 0, 0);
    0
}
"""
    ]
    for ty in sorted(set(TYPES.values())):
        lines.append(f"""fn result_{ty}(r: ({ty}, u8)) -> u64 {{
    log_result(r.0 as u128, r.1 as u64)
}}
""")
    for ty in INTS:
        lines.append(f"""fn opt_{ty}(r: Option<{ty}>) -> u64 {{
    if let Some(n) = r {{ return log_result(n as u128, 0); }}
    log_result(0, {NONE})
}}
""")
    for fmt in names:
        ty = ALL_TYPES[fmt]
        module = "decimal" if fmt in DECIMALS else "float"
        skip = BINARY_ONLY if fmt in DECIMALS else DECIMAL_ONLY
        tag = list(ALL_TYPES).index(fmt)
        lines.append(f"""#[instruction({tag})]
fn check_{fmt}(r: &Read, op: u8, x: u128, y: u128, z: u128, mode: u8) -> u64 {{
    let a = x as {ty};
    let b = y as {ty};
    let c = z as {ty};
    match op {{""")
        for op, method in enumerate(OPS):
            if method in skip and method != "from_parts":
                if method.startswith("from_") and bridge:
                    src = method[5:]
                    n = ALL_TYPES[src]
                    expr = f"radix::{src}_to_{fmt}_round(x as {n}, mode)"
                    lines.append(f"        {op} => result_{ty}({expr}),")
                continue
            api = f"{module}::{fmt}::{method}"
            if method in ("add", "sub", "mul", "div", "hypot"):
                expr = f"{api}_round(a, b, mode)"
            elif method == "sqrt":
                expr = f"{api}_round(a, mode)"
            elif method == "mul_add":
                expr = f"{api}_round(a, b, c, mode)"
            elif method == "round_integral":
                expr = f"{api}(a, mode)"
            elif method in ("scalbn", "scaleb", "quantize"):
                expr = f"{api}_round(a, y as i32, mode)"
            elif method in ("rem", "remainder"):
                expr = f"{api}_status(a, b)"
            elif method in ("frexp", "frexp10"):
                lines.append(
                    f"        {op} => {{ let (v, e) = {api}(a); log_result(v as u128, e as u64) }} ,"
                )
                continue
            elif method == "from_parts":
                expr = f"{api}_round(z != 0, x, y as i32, mode)"
            elif method in ("coefficient", "exponent"):
                output = "u128" if method == "coefficient" else "i32"
                lines.append(f"        {op} => opt_{output}({api}(a)),")
                continue
            elif method.startswith("from_ratio"):
                n = "i64" if method == "from_ratio" else method[11:]
                expr = f"{api}_round(x as {n}, y as {n}, mode)"
            elif method.startswith("from_"):
                src = method[5:]
                if src == fmt:
                    continue
                n = ALL_TYPES.get(src, src)
                expr = f"{api}_round(x as {n}, mode)"
            elif method.startswith("to_"):
                lines.append(f"        {op} => opt_{method[3:]}({api}(a)),")
                continue
            elif method in ("compare", "classify"):
                funcs = (
                    ("eq", "lt", "le")
                    if method == "compare"
                    else (
                        "is_zero",
                        "is_subnormal",
                        "is_normal",
                        "is_infinite",
                        "is_nan",
                        "is_finite",
                        "is_sign_negative",
                    )
                )
                args = "a, b" if method == "compare" else "a"
                bits = " | ".join(
                    f"(({module}::{fmt}::{name}({args}) as u64) << {i})"
                    for i, name in enumerate(funcs)
                )
                lines.append(f"        {op} => log_result(({bits}) as u128, 0),")
                continue
            else:
                args = "a, b" if method in ("min", "max", "copysign") else "a"
                lines.append(f"        {op} => log_result({api}({args}) as u128, 0),")
                continue
            lines.append(f"        {op} => result_{ty}({expr}),")
        lines.append("        _ => 6001,\n    }\n}\n")
    return "\n".join(lines)


def build(directory, names=TYPES):
    work = Path(directory).resolve()
    work.mkdir(exist_ok=True, parents=True)
    if set(names) & TYPES.keys():
        copyfile(ROOT / "float.rt", work / "float.rt")
    if set(names) & DECIMALS.keys():
        copyfile(ROOT / "decimal.rt", work / "decimal.rt")
    if set(names) & TYPES.keys() and set(names) & DECIMALS.keys():
        copyfile(ROOT / "radix.rt", work / "radix.rt")
    (work / "driver.rt").write_text(source(names))
    subprocess.run(
        ["rattlec", "build", "driver.rt", "--strict", "-o", "driver.so"],
        cwd=work,
        check=True,
    )
    return work / "driver.so"


class Driver:
    def __init__(self, program):
        self.vm = LiteSVM().with_transaction_history(0)
        self.program = Pubkey.new_unique()
        self.payer = Keypair()
        self.viewer = AccountMeta(self.payer.pubkey(), True, False)
        self.vm.add_program_from_file(self.program, os.fspath(program))
        self.vm.airdrop(self.payer.pubkey(), 10**11)
        self.count = defaultdict(int)
        self.peak = defaultdict(int)

    def call(self, fmt, method, x, y=0, z=0, mode=0):
        data = bytes([list(ALL_TYPES).index(fmt), OPS.index(method)])
        data += b"".join((n & MASK).to_bytes(16, "little") for n in (x, y, z))
        ix = Instruction(self.program, data + bytes([mode]), [self.viewer])
        tx = Transaction.new_signed_with_payer(
            [ix], self.payer.pubkey(), [self.payer], self.vm.latest_blockhash()
        )
        result = self.vm.send_transaction(tx)
        if isinstance(result, FailedTransactionMetadata):
            raise AssertionError((fmt, method, hex(x), hex(y), hex(z), mode, result))
        self.count[fmt] += 1
        self.peak[fmt, method] = max(self.peak[fmt, method], result.compute_units_consumed())
        prefix = "Program log: "
        (log,) = [s[len(prefix) :] for s in result.logs() if s.startswith(prefix)]
        lo, hi, status, _, _ = (int(n, 16) for n in log.split(", "))
        return lo | (hi << 64), status


if __name__ == "__main__":
    from argparse import ArgumentParser

    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--all", action="store_true", help="include both binary and decimal formats"
    )
    args = parser.parse_args()
    build(args.directory, ALL_TYPES if args.all else TYPES)
