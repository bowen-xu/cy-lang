#pragma once

#include <stdint.h>

extern "C" {

void *cy_alloc(int64_t elem_size, int64_t count);
void cy_dealloc(void *ptr);

typedef void (*cy_type_object_result_drop_fn_t)(void *);

enum
{
    CY_TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION = 1,
    CY_TYPE_OBJECT_OWNED_RESULT_ABI_VERSION = 1,
};

struct cy_type_object_result_layout_t
{
    int64_t abi_version;
    int64_t actual_type_id;
    int64_t size;
    int64_t align;
    cy_type_object_result_drop_fn_t drop_fn;
};

struct cy_type_object_owned_result_t
{
    int64_t actual_type_id;
    void *data;
    const cy_type_object_result_layout_t *layout;
};

void *cy_type_object_owned_result_alloc(
    cy_type_object_owned_result_t *result,
    const cy_type_object_result_layout_t *layout
);
void cy_type_object_owned_result_destroy(cy_type_object_owned_result_t *result);

}
