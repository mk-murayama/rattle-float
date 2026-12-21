"""Compare every pair of formats on native Rattle, LiteSVM and the Python client."""

import argparse
import sys
from itertools import permutations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vm_driver import Driver

from rattle_float import ALL_FORMATS, convert, encode

VALUES = ("0", "-0", "0.1", "0.3", "-123.456", "-1e-30", "-1e25", "0.5", "NaN", "Inf", "-Inf")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--program", type=Path, required=True)
    parser.add_argument("--native", type=Path, required=True)
    args = parser.parse_args()
    vm = Driver(args.program, args.native)
    for src, dst in permutations(ALL_FORMATS, 2):
        for value in VALUES:
            bits = encode(value, src)
            for mode in range(5):
                actual = vm.call(dst, "from_" + src, bits, mode=mode)
                expected = convert(bits, src, dst, mode)
                if actual != expected:
                    raise AssertionError((src, dst, value, hex(bits), mode, actual, expected))
    vm.finish()
    directions = len(ALL_FORMATS) * (len(ALL_FORMATS) - 1)
    print(
        f"Python matched both targets for {directions} directions × 5 modes × {len(VALUES)} inputs."
    )


if __name__ == "__main__":
    main()
