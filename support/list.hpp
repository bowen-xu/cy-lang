#pragma once

#include <stdint.h>

extern "C" {

void *cy_list_create(int64_t elem_size);
void cy_list_free(void *list);
void cy_list_append(void *list, const void *elem);
void *cy_list_get_ref(void *list, int64_t index);
int64_t cy_list_len(void *list);
void *cy_list_slice(void *list, int64_t start, int64_t stop, int64_t step, int64_t has_start, int64_t has_stop);
void cy_list_set_slice(void *list, int64_t start, int64_t stop, int64_t step, int64_t has_start, int64_t has_stop, void *replacement);
int64_t cy_list_elem_is_initialized(void *list, int64_t index);
void cy_list_elem_set_initialized(void *list, int64_t index, int64_t initialized);
int64_t cy_list_elem_begin_destroy(void *list, int64_t index);

}
