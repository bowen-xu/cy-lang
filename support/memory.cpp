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

}
