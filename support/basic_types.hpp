#pragma once

#include <stdbool.h>
#include <stdint.h>

typedef int8_t cy_int8_t;
typedef int16_t cy_int16_t;
typedef int32_t cy_int32_t;
typedef int64_t cy_int64_t;

typedef uint8_t cy_uint8_t;
typedef uint16_t cy_uint16_t;
typedef uint32_t cy_uint32_t;
typedef uint64_t cy_uint64_t;

typedef float cy_float32_t;
typedef double cy_float64_t;
typedef bool cy_bool_t;

struct cy_str_t
{
    const char *ptr;
    int64_t len;
};

struct cy_NoneType_t
{
};
static const cy_NoneType_t cy_None = {};
