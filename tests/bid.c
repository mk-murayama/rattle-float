// Independent decimal arithmetic using GCC's BID implementation.
// For a mode change the C code is compiled separately with -frounding-math.
#include <stdint.h>

#ifndef __DECIMAL_BID_FORMAT__
#error "This test requires GCC with BID decimal floating point"
#endif

extern void __dfp_set_round(int mode);

void bid_round(int mode) {
    const int modes[5] = {0, 3, 1, 2, 4};
    __dfp_set_round(modes[mode]);
}

#define ARITHMETIC(name, bits, decimal)                           \
    void name(bits x, bits y, bits *out) {                       \
        union word { bits u; decimal f; };                       \
        const union word a = {.u = x}, b = {.u = y};             \
        out[0] = ((union word){.f = a.f + b.f}).u;               \
        out[1] = ((union word){.f = a.f - b.f}).u;               \
        out[2] = ((union word){.f = a.f * b.f}).u;               \
        out[3] = ((union word){.f = a.f / b.f}).u;               \
    }

ARITHMETIC(bid32, uint32_t, _Decimal32)
ARITHMETIC(bid64, uint64_t, _Decimal64)
ARITHMETIC(bid128, __uint128_t, _Decimal128)
