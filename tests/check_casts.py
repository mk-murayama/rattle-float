"""Recheck exact integer inputs where the GCC 14 BID cast loses one unit.

The checks below intentionally use neither the crate nor its clients.
A difference of any other kind fails the comparison.
"""

import sys
from collections import Counter

LAYOUTS = {
    "f32": (8, 23, 0),
    "f64": (11, 52, 0),
    "f80": (15, 63, 1),
    "f128": (15, 112, 0),
}


def verify(line):
    op, mode, bits, result, flags, gcc = line.split()
    src, dest = op.split("_to_")
    x, word, other = (int(s, 16) for s in (bits, result, gcc))
    assert src in LAYOUTS and dest == "d128_round" and flags == "0", line
    width, f, explicit = LAYOUTS[src]
    sign = x >> (width + f + explicit)
    biased = (x >> (f + explicit)) & ((1 << width) - 1)
    assert 0 < biased < (1 << width) - 1 and sign in (0, 1), line
    assert int(mode) in (1, 3 if sign else 2), line
    shift = biased - ((1 << (width - 1)) - 1) - f
    m = (1 << f) | (x & ((1 << f) - 1))
    n, rest = divmod(m << max(0, shift), 1 << max(0, -shift))
    assert rest == 0, line
    q = 0
    while n >= 10**34:
        n, rest = divmod(n, 10)
        assert rest == 0, line
        q += 1
    # Reconstruct the exact decimal128 encoding at the preferred quantum.
    assert 0 <= q <= 6111, line
    assert word == (sign << 127) | ((q + 6176) << 113) | n, line
    assert other == word - 1 and n != 0, line
    return src


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O to enable assertions")
    counts = Counter(verify(line) for line in sys.stdin)
    print(f"{sum(counts.values()):,} GCC differences confirmed by exact integer reconstruction")
    for src, n in sorted(counts.items()):
        print(f"  {src} to d128, {n:,} exact values preserved by Rattle Float")
