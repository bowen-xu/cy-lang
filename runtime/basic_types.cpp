#include "basic_types.hpp"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

// ---- Helpers ----

static cy_str_t _itoa_impl(int64_t val)
{
    char *buf = (char *)malloc(32);
    int i = 30, neg = 0;
    if (val < 0)
    {
        neg = 1;
        val = -val;
    }
    buf[31] = 0;
    if (val == 0)
        buf[i--] = '0';
    while (val > 0 && i >= 0)
    {
        buf[i--] = '0' + (val % 10);
        val /= 10;
    }
    if (neg)
        buf[i--] = '-';
    int64_t len = 30 - i;
    memmove(buf, buf + i + 1, len);
    cy_str_t s = {buf, len};
    return s;
}

static cy_str_t _utoa_impl(uint64_t val)
{
    char *buf = (char *)malloc(32);
    int i = 30;
    buf[31] = 0;
    if (val == 0)
        buf[i--] = '0';
    while (val > 0 && i >= 0)
    {
        buf[i--] = '0' + (val % 10);
        val /= 10;
    }
    int64_t len = 30 - i;
    memmove(buf, buf + i + 1, len);
    cy_str_t s = {buf, len};
    return s;
}

// ---- int8_t ~ int64_t ----

extern "C" {

cy_str_t _int8_to_str(int8_t val) { return _itoa_impl((int64_t)val); }
cy_str_t _int16_to_str(int16_t val) { return _itoa_impl((int64_t)val); }
cy_str_t _int32_to_str(int32_t val) { return _itoa_impl((int64_t)val); }
cy_str_t _int64_to_str(int64_t val) { return _itoa_impl(val); }

// ---- uint8_t ~ uint64_t ----

cy_str_t _uint8_to_str(uint8_t val) { return _utoa_impl((uint64_t)val); }
cy_str_t _uint16_to_str(uint16_t val) { return _utoa_impl((uint64_t)val); }
cy_str_t _uint32_to_str(uint32_t val) { return _utoa_impl((uint64_t)val); }
cy_str_t _uint64_to_str(uint64_t val) { return _utoa_impl(val); }

// ---- float32 / float64 ----

cy_str_t _float32_to_str(float val)
{
    char *buf = (char *)malloc(32);
    // Simple placeholder: convert to double and format
    int len = snprintf(buf, 32, "%g", (double)val);
    if (len < 0)
        len = 0;
    cy_str_t s = {buf, (int64_t)len};
    return s;
}

cy_str_t _float64_to_str(double val)
{
    char *buf = (char *)malloc(32);
    int len = snprintf(buf, 32, "%g", val);
    if (len < 0)
        len = 0;
    cy_str_t s = {buf, (int64_t)len};
    return s;
}

// ---- bool ----

cy_str_t _bool_to_str(bool val)
{
    // Use static literals (no malloc needed)
    cy_str_t s;
    if (val)
    {
        s.ptr = "True";
        s.len = 4;
    }
    else
    {
        s.ptr = "False";
        s.len = 5;
    }
    return s;
}

cy_str_t _str_to_str(cy_str_t s) { return s; }

}

#include <math.h>
#define inline extern "C" __attribute__((used))
#include "basic_types_arith.hpp"
#undef inline
