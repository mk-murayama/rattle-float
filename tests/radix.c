// Use explicit C conversions to exercise GCC's independent BID runtime.
#include <stdint.h>

#ifndef __DECIMAL_BID_FORMAT__
#error "This test requires GCC with BID decimal floating point"
#endif

#if __LDBL_MANT_DIG__ != 64 || __SIZEOF_LONG_DOUBLE__ != 16
#error "This test requires 80-bit x87 long double in 16-byte storage"
#endif

typedef __uint128_t u128;
typedef union { float f; uint32_t u; } f32;
typedef union { double f; uint64_t u; } f64;
typedef union { long double f; u128 u; } f80;
typedef union { _Float128 f; u128 u; } f128;
typedef union { _Decimal32 f; uint32_t u; } d32;
typedef union { _Decimal64 f; uint64_t u; } d64;
typedef union { _Decimal128 f; u128 u; } d128;

#define TO_DECIMAL(name)                                         \
    void name##_casts(u128 bits, u128 *results) {                \
        const name source = {.u = bits};                         \
        results[0] = ((d32){.f = source.f}).u;                   \
        results[1] = ((d64){.f = source.f}).u;                   \
        results[2] = ((d128){.f = source.f}).u;                  \
    }
#define TO_BINARY(name)                                          \
    void name##_casts(u128 bits, u128 *results) {                \
        const name source = {.u = bits};                         \
        results[0] = ((f32){.f = source.f}).u;                   \
        results[1] = ((f64){.f = source.f}).u;                   \
        results[2] = ((f80){.f = source.f}).u & (((u128)1 << 80) - 1); \
        results[3] = ((f128){.f = source.f}).u;                  \
    }

TO_DECIMAL(f32)
TO_DECIMAL(f64)
TO_DECIMAL(f80)
TO_DECIMAL(f128)
TO_BINARY(d32)
TO_BINARY(d64)
TO_BINARY(d128)
