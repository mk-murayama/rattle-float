"""Generate and validate the normalized powers for radix.rt.

No logarithms or other floating-point operations are used. The exhaustive
bound is over the possible exponents, not individual bit patterns.
"""


def log2_ten(k):
    return k * 891_723_283 >> 28


def ratio(k, scale=255):
    """Return 10**k * 2**(scale - floor(log2(10**k))) as n/d."""
    n, d = (5**k, 1) if k >= 0 else (1, 5 ** (-k))
    shift = scale + k - log2_ten(k)
    return n << max(0, shift), d << max(0, -shift)


def nearest_gap(n, d, bound):
    """Minimum nonzero |m*n - a*d| over 0 < m < bound and integers a.

    The remainders of Euclid's algorithm are the errors of the continued
    fraction convergents. Each achieves the best absolute error until the
    next denominator is reached. If an exact multiple occurs, the last
    nonzero remainder is the gcd. Return d for an integer multiplier.
    """
    a, b = d, n % d
    if b == 0:
        return d
    v, w = 0, 1
    while True:
        q, rem = divmod(a, b)
        v, w = w, v + q * w
        if w >= bound or rem == 0:
            return b
        a, b = b, rem


def validate():
    """Check the shift constants, truncation bounds and rounding margins."""
    if not __debug__:
        raise RuntimeError("Run without -O to enable multiplier checks")
    # The coarse multiplier is an exact floor. Check both its exponent
    # and its range, including the first table entry outside the BID range.
    cache = {}
    for g in range(-6215, 6112, 55):
        n, d = ratio(g)
        cache[g] = n // d
        assert 1 << 255 <= cache[g] < 1 << 256
        assert (cache[g] + 1) % (1 << 128) != 0
    for k in range(-6176, 6112):
        n, d = ratio(k)
        assert 1 << 255 <= n // d < 1 << 256
        r = k % 55
        g = k - r
        if r:
            m = 5**r << (127 + r - log2_ten(r))
            assert 1 << 127 <= m < 1 << 128
            left = int(log2_ten(g) + log2_ten(r) == log2_ten(k))
            upper = ((cache[g] * m >> 128) << left) + 4
        else:
            upper = cache[g] + 1
        assert upper < 1 << 256 and 0 <= upper * d - n <= 4 * d

        # The normalized c in scaled() is M << 15, 0 < M < 2^113.
        # For t=119, T = M * 10^k * 2^(7 - floor(log2(10^k))).
        # At smaller t the integer grid is a subset in the same scaled
        # units. A former exact multiple can be at least 2^135 units
        # away if it ceases to be exact. Four units cover the error.
        a, b = ratio(k, 119 - 112)
        assert nearest_gap(a, b, 1 << 113) << 135 > 19 * b

    # Binary128 also covers the ranges of x87 and all narrower inputs.
    for e in range(-16494, 16384):
        k = e * 80_807_124 >> 28
        assert (1 << max(e, 0)) * 10 ** max(-k, 0) >= 10 ** max(k, 0) << max(-e, 0)
        assert (1 << max(e, 0)) * 10 ** max(-k - 1, 0) < 10 ** max(k + 1, 0) << max(
            -e, 0
        )
        assert -6176 <= 35 - k <= 6111
        assert 116 <= e + log2_ten(35 - k) <= 119
    return cache


def table():
    cache = validate()

    def tree(keys, depth):
        pad = "    " * depth
        if len(keys) <= 4:
            lines = []
            for key in keys:
                hi, lo = divmod(cache[key], 1 << 128)
                pair = f"(0x{hi:_x}, 0x{lo:_x})"
                if key == keys[-1]:
                    lines.append(f"{pad}return {pair};")
                else:
                    lines.append(f"{pad}if g == {key} {{ return {pair}; }}")
            return lines
        mid = len(keys) // 2
        return [
            f"{pad}if g < {keys[mid]} {{",
            *tree(keys[:mid], depth + 1),
            f"{pad}}}",
            *tree(keys[mid:], depth),
        ]

    lines = tree(list(cache), 1)
    lines[-1] = lines[-1].replace("return ", "").removesuffix(";")
    return "\n".join(["fn cached(g: i64) -> (u128, u128) {", *lines, "}"])


if __name__ == "__main__":
    powers = validate()
    print(f"Verified {len(powers)} powers, 12,288 decimal and 32,878 binary exponents.")
