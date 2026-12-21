// Compare finite inputs directly against MPFR. No host float is involved.
#include <assert.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <mpfr.h>

_Static_assert(sizeof(unsigned long) * CHAR_BIT == 64, "requires 64-bit long");
typedef __uint128_t word;
extern word result_word(uint32_t, uint32_t, word, word, word, uint8_t, uint8_t *);

static const struct {
    const char *name;
    int fraction, exponent;
} formats[] = {
    {"e4m3fn", 3, 4}, {"e5m2", 2, 5}, {"f16", 10, 5}, {"bf16", 7, 8},
    {"f32", 23, 8}, {"f64", 52, 11}, {"f80", 63, 15}, {"f128", 112, 15}
};
static const mpfr_rnd_t modes[] = {MPFR_RNDN, MPFR_RNDZ, MPFR_RNDD, MPFR_RNDU};
static const char *ops[] = {"mul_add", "hypot", "sqrt", "remainder"};

static int f, bias, x87, finite_only, emax, emin;
static word sign, infinity, maximum, unit;

static word bit(int n) { return (word)1 << n; }

static void select_format(int fmt) {
    f = formats[fmt].fraction;
    int k = formats[fmt].exponent;
    bias = (1 << (k - 1)) - 1;
    x87 = fmt == 6;
    finite_only = fmt == 0;
    emax = bias + finite_only;
    emin = 1 - bias;
    sign = bit(f + k + x87);
    unit = bit(f);
    infinity = sign - unit;
    maximum = finite_only ? 126 : infinity - 1 - x87 * unit;
}

static uint64_t draw(void) {
    static uint64_t seed = 0x18c36a3f229b43d7ULL;
    seed ^= seed << 13;
    seed ^= seed >> 7;
    seed ^= seed << 17;
    return seed;
}

// Bias part of the sample toward the normal/subnormal boundary,
// the largest finite binade, the smallest value, and numbers near 1.
static word operand(void) {
    unsigned style = draw() & 15;
    word x = (word)draw() << 64;
    x |= draw();
    word mag = x & (sign - 1);
    if (x87) mag = (mag & ~unit) | ((mag >> 64) ? unit : 0);
    if (mag > maximum) mag = maximum;
    word frac = mag & (unit - 1);
    switch (style) {
        case 0: mag = frac; break;
        case 1: mag = (x87 ? 3 : 1) * unit + frac; break;
        case 2: mag = maximum - frac; break;
        case 3: mag = 1; break;
        case 4: mag = ((word)bias << (f + x87)) | x87 * unit | (x & (unit - 1)); break;
    }
    return mag | (sign & x);
}

static void wide_range(void) {
    mpfr_set_emin(-100000);
    mpfr_set_emax(100000);
}

// Decode the raw word into an exact MPFR value at 128-bit precision.
static void decode(mpfr_t out, word raw) {
    word mag = raw & (sign - 1);
    if (mag > maximum) {
        if (!finite_only && mag == infinity) mpfr_set_inf(out, raw & sign ? -1 : 1);
        else mpfr_set_nan(out);
        return;
    }
    int exp = mag >> (f + x87);
    if (x87) assert(!!(mag & unit) == !!exp);
    word m = (mag & (unit - 1)) | (exp ? unit : 0);
    if (!m) {
        mpfr_set_zero(out, raw & sign ? -1 : 1);
        return;
    }
    int e = (exp ? exp : 1) - bias - f;
    mpfr_set_ui(out, (uint64_t)(m >> 64), MPFR_RNDN);
    mpfr_mul_2ui(out, out, 64, MPFR_RNDN);
    mpfr_add_ui(out, out, (uint64_t)m, MPFR_RNDN);
    mpfr_mul_2si(out, out, e, MPFR_RNDN);
    if (raw & sign) mpfr_neg(out, out, MPFR_RNDN);
}

static void compare(int fmt, int count) {
    select_format(fmt);
    mpfr_t a, b, c, ref, actual, abs_a;
    mpfr_inits2(128, a, b, c, actual, abs_a, NULL);
    mpfr_init2(ref, f + 1);
    for (int i = 0; i < count; ++i) {
        word x = operand();
        word y = operand();
        word z = operand();
        if (i % 7 == 0) z = x ^ sign;
        if (i % 13 == 0) y = x;
        if (!(y & (sign - 1))) y |= 1;
        wide_range();
        decode(a, x);
        decode(b, y);
        decode(c, z);
        mpfr_abs(abs_a, a, MPFR_RNDN);
        for (int op = 0; op < 4; ++op) {
            // IEEE remainder has a fixed nearest-even quotient rule.
            for (int mode = 0; mode < (op == 3 ? 1 : 4); ++mode) {
                mpfr_rnd_t rnd = modes[mode];
                uint8_t flags;
                word bits = result_word(fmt, op, x, y, z, mode, &flags);
                decode(actual, bits);
                mpfr_set_emin(emin - f + 1);
                mpfr_set_emax(emax + 1);
                mpfr_clear_flags();
                int tern = 0;
                switch (op) {
                    case 0: tern = mpfr_fma(ref, a, b, c, rnd); break;
                    case 1: tern = mpfr_hypot(ref, a, b, rnd); break;
                    case 2: tern = mpfr_sqrt(ref, abs_a, rnd); break;
                    case 3: tern = mpfr_remainder(ref, a, b, rnd); break;
                }
                tern = mpfr_subnormalize(ref, tern, rnd);
                int status = (tern != 0 ? 1 : 0) | (mpfr_overflow_p() ? 4 : 0);
                wide_range();
                // In E4M3FN the last magnitude code is reserved for NaN.
                if (finite_only && mpfr_cmpabs_ui(ref, 448) > 0) {
                    int negative = mpfr_signbit(ref);
                    int inward = mode == 1 || (negative ? mode == 3 : mode == 2);
                    if (inward) mpfr_set_si(ref, negative ? -448 : 448, MPFR_RNDN);
                    else mpfr_set_nan(ref);
                    status = 5;
                }
                int same = mpfr_nan_p(ref) ? mpfr_nan_p(actual) :
                    (mpfr_equal_p(ref, actual) && mpfr_signbit(ref) == mpfr_signbit(actual));
                // MPFR's subnormalize can raise underflow on exact values.
                // The SoftFloat and VM suites check the underflow bit.
                if (!same || (flags & ~2) != status) {
                    fprintf(stderr, "%s %s sample %d mode %d flags %d expected %d\n",
                            formats[fmt].name, ops[op], i, mode, flags, status);
                    mpfr_fprintf(stderr, "a=%Ra b=%Ra c=%Ra expected=%Ra actual=%Ra\n",
                                 a, b, c, ref, actual);
                    exit(1);
                }
            }
        }
    }
    mpfr_clears(a, b, c, ref, actual, abs_a, NULL);
    printf("%s matched %ld MPFR checks\n", formats[fmt].name, 13L * count);
    fflush(stdout);
}

int main(int argc, char **argv) {
    int count = argc > 1 ? atoi(argv[1]) : 100000;
    if (count <= 0) return 2;
    printf("MPFR %s\n", mpfr_get_version());
    for (int fmt = 0; fmt < 8; ++fmt) compare(fmt, count);
    printf("%ld checks passed\n", 104L * count);
    return 0;
}
