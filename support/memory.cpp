#include "memory.hpp"

#include <stdlib.h>

extern "C" {

void *cy_alloc(int64_t elem_size, int64_t count)
{
    if (elem_size <= 0 || count <= 0) {
        return 0;
    }
    return malloc((size_t)elem_size * (size_t)count);
}

void cy_dealloc(void *ptr)
{
    free(ptr);
}

static int cy_is_power_of_two_i64(int64_t value)
{
    return value > 0 && (value & (value - 1)) == 0;
}

void *cy_type_object_owned_result_alloc(
    cy_type_object_owned_result_t *result,
    const cy_type_object_result_layout_t *layout
)
{
    if (!result) {
        return 0;
    }
    result->actual_type_id = 0;
    result->data = 0;
    result->layout = 0;
    if (
        !layout
        || layout->abi_version != CY_TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION
        || layout->size <= 0
        || !cy_is_power_of_two_i64(layout->align)
    ) {
        return 0;
    }
    size_t alignment = (size_t)layout->align;
    if (alignment < sizeof(void *)) {
        alignment = sizeof(void *);
    }
    void *data = 0;
    if (posix_memalign(&data, alignment, (size_t)layout->size) != 0) {
        return 0;
    }
    result->actual_type_id = 0;
    result->data = data;
    result->layout = layout;
    return data;
}

void cy_type_object_owned_result_destroy(cy_type_object_owned_result_t *result)
{
    if (!result) {
        return;
    }
    void *data = result->data;
    const cy_type_object_result_layout_t *layout = result->layout;
    if (result->actual_type_id != 0 && data && layout && layout->drop_fn) {
        layout->drop_fn(data);
    }
    free(data);
    result->actual_type_id = 0;
    result->data = 0;
    result->layout = 0;
}

}
