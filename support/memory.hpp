#pragma once

#include <stdint.h>

extern "C" {

void *cy_alloc(int64_t elem_size, int64_t count);
void cy_dealloc(void *ptr);

}
