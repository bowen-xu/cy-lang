#include "list.hpp"

#include <stdlib.h>
#include <string.h>

struct cy_list_impl_t
{
    char *data;
    uint8_t *elem_states;
    int64_t len;
    int64_t cap;
    int64_t elem_size;
};

static void cy_list_ensure_elem_states(cy_list_impl_t *list)
{
    if (list->elem_states != nullptr) {
        return;
    }
    int64_t alloc_cap = list->cap > 0 ? list->cap : 1;
    uint8_t *states = (uint8_t *)malloc((size_t)alloc_cap);
    if (!states) {
        abort();
    }
    memset(states, 1, (size_t)alloc_cap);
    list->elem_states = states;
}

static void cy_list_reserve(cy_list_impl_t *list, int64_t needed)
{
    if (needed <= list->cap) {
        return;
    }
    int64_t next_cap = list->cap == 0 ? 4 : list->cap;
    while (next_cap < needed) {
        next_cap *= 2;
    }
    char *next = (char *)realloc(list->data, (size_t)(next_cap * list->elem_size));
    if (!next) {
        abort();
    }
    list->data = next;
    if (list->elem_states != nullptr) {
        uint8_t *next_states = (uint8_t *)realloc(list->elem_states, (size_t)next_cap);
        if (!next_states) {
            abort();
        }
        memset(next_states + list->cap, 1, (size_t)(next_cap - list->cap));
        list->elem_states = next_states;
    }
    list->cap = next_cap;
}

static void cy_list_normalize_slice(
    int64_t len,
    int64_t *start,
    int64_t *stop,
    int64_t step,
    int64_t has_start,
    int64_t has_stop)
{
    if (step == 0) {
        abort();
    }
    if (!has_start) {
        *start = step > 0 ? 0 : len - 1;
    }
    if (!has_stop) {
        *stop = step > 0 ? len : -1;
    }
    if (*start < 0) {
        *start += len;
    }
    if (has_stop && *stop < 0) {
        *stop += len;
    }

    if (step > 0) {
        if (*start < 0) {
            *start = 0;
        }
        if (*start > len) {
            *start = len;
        }
        if (*stop < 0) {
            *stop = 0;
        }
        if (*stop > len) {
            *stop = len;
        }
    } else {
        if (*start < -1) {
            *start = -1;
        }
        if (*start >= len) {
            *start = len - 1;
        }
        if (*stop < -1) {
            *stop = -1;
        }
        if (*stop >= len) {
            *stop = len - 1;
        }
    }
}

static int64_t cy_list_slice_count(int64_t start, int64_t stop, int64_t step)
{
    int64_t count = 0;
    if (step > 0) {
        for (int64_t i = start; i < stop; i += step) {
            count += 1;
        }
    } else {
        for (int64_t i = start; i > stop; i += step) {
            count += 1;
        }
    }
    return count;
}

extern "C" {

void *cy_list_create(int64_t elem_size)
{
    if (elem_size <= 0) {
        abort();
    }
    cy_list_impl_t *list = (cy_list_impl_t *)malloc(sizeof(cy_list_impl_t));
    if (!list) {
        abort();
    }
    list->data = 0;
    list->elem_states = nullptr;
    list->len = 0;
    list->cap = 0;
    list->elem_size = elem_size;
    return list;
}

void cy_list_free(void *ptr)
{
    cy_list_impl_t *list = (cy_list_impl_t *)ptr;
    if (!list) {
        return;
    }
    free(list->elem_states);
    free(list->data);
    free(list);
}

void cy_list_append(void *ptr, const void *elem)
{
    cy_list_impl_t *list = (cy_list_impl_t *)ptr;
    if (!list || !elem) {
        abort();
    }
    if (list->len == list->cap) {
        cy_list_reserve(list, list->len + 1);
    }
    char *dst = list->data + list->len * list->elem_size;
    memcpy(dst, elem, (size_t)list->elem_size);
    if (list->elem_states != nullptr) {
        list->elem_states[list->len] = 1;
    }
    list->len += 1;
}

void *cy_list_get_ref(void *ptr, int64_t index)
{
    cy_list_impl_t *list = (cy_list_impl_t *)ptr;
    if (!list || index < 0 || index >= list->len) {
        abort();
    }
    return list->data + index * list->elem_size;
}

int64_t cy_list_len(void *ptr)
{
    cy_list_impl_t *list = (cy_list_impl_t *)ptr;
    if (!list) {
        abort();
    }
    return list->len;
}

void *cy_list_slice(void *ptr, int64_t start, int64_t stop, int64_t step, int64_t has_start, int64_t has_stop)
{
    cy_list_impl_t *list = (cy_list_impl_t *)ptr;
    if (!list || step == 0) {
        abort();
    }

    cy_list_normalize_slice(list->len, &start, &stop, step, has_start, has_stop);

    cy_list_impl_t *result = (cy_list_impl_t *)cy_list_create(list->elem_size);
    if (step > 0) {
        for (int64_t i = start; i < stop; i += step) {
            cy_list_append(result, list->data + i * list->elem_size);
            if (list->elem_states != nullptr && list->elem_states[i] == 0) {
                cy_list_elem_set_initialized(result, result->len - 1, 0);
            }
        }
    } else {
        for (int64_t i = start; i > stop; i += step) {
            cy_list_append(result, list->data + i * list->elem_size);
            if (list->elem_states != nullptr && list->elem_states[i] == 0) {
                cy_list_elem_set_initialized(result, result->len - 1, 0);
            }
        }
    }
    return result;
}

void cy_list_set_slice(void *ptr, int64_t start, int64_t stop, int64_t step, int64_t has_start, int64_t has_stop, void *replacement_ptr)
{
    cy_list_impl_t *list = (cy_list_impl_t *)ptr;
    cy_list_impl_t *replacement = (cy_list_impl_t *)replacement_ptr;
    if (!list || !replacement || list->elem_size != replacement->elem_size || step == 0) {
        abort();
    }

    cy_list_normalize_slice(list->len, &start, &stop, step, has_start, has_stop);

    char *replacement_copy = 0;
    uint8_t *replacement_states = nullptr;
    if (replacement->len > 0) {
        replacement_copy = (char *)malloc((size_t)(replacement->len * replacement->elem_size));
        if (!replacement_copy) {
            abort();
        }
        memcpy(replacement_copy, replacement->data, (size_t)(replacement->len * replacement->elem_size));
        if (replacement->elem_states != nullptr) {
            replacement_states = (uint8_t *)malloc((size_t)replacement->len);
            if (!replacement_states) {
                free(replacement_copy);
                abort();
            }
            memcpy(replacement_states, replacement->elem_states, (size_t)replacement->len);
        }
    }

    if (step != 1) {
        int64_t selected = cy_list_slice_count(start, stop, step);
        if (selected != replacement->len) {
            free(replacement_states);
            free(replacement_copy);
            abort();
        }
        bool track_states = list->elem_states != nullptr || replacement_states != nullptr;
        if (track_states) {
            cy_list_ensure_elem_states(list);
        }
        for (int64_t idx = 0, i = start; idx < replacement->len; idx += 1, i += step) {
            memcpy(
                list->data + i * list->elem_size,
                replacement_copy + idx * list->elem_size,
                (size_t)list->elem_size);
            if (track_states) {
                list->elem_states[i] = replacement_states != nullptr ? replacement_states[idx] : 1;
            }
        }
        free(replacement_states);
        free(replacement_copy);
        return;
    }

    if (stop < start) {
        stop = start;
    }
    int64_t removed = stop - start;
    int64_t new_len = list->len - removed + replacement->len;
    cy_list_reserve(list, new_len);

    char *dst = list->data + start * list->elem_size;
    char *tail_src = list->data + stop * list->elem_size;
    int64_t tail_count = list->len - stop;
    memmove(dst + replacement->len * list->elem_size, tail_src, (size_t)(tail_count * list->elem_size));
    if (replacement->len > 0) {
        memcpy(dst, replacement_copy, (size_t)(replacement->len * list->elem_size));
    }
    if (list->elem_states != nullptr || replacement_states != nullptr) {
        cy_list_ensure_elem_states(list);
        if (tail_count > 0) {
            memmove(
                list->elem_states + start + replacement->len,
                list->elem_states + stop,
                (size_t)tail_count);
        }
        if (replacement->len > 0) {
            if (replacement_states != nullptr) {
                memcpy(list->elem_states + start, replacement_states, (size_t)replacement->len);
            } else {
                memset(list->elem_states + start, 1, (size_t)replacement->len);
            }
        }
    }
    list->len = new_len;
    free(replacement_states);
    free(replacement_copy);
}

int64_t cy_list_elem_is_initialized(void *ptr, int64_t index)
{
    cy_list_impl_t *list = (cy_list_impl_t *)ptr;
    if (!list || index < 0 || index >= list->len) {
        abort();
    }
    if (list->elem_states == nullptr) {
        return 1;
    }
    return list->elem_states[index] != 0 ? 1 : 0;
}

void cy_list_elem_set_initialized(void *ptr, int64_t index, int64_t initialized)
{
    cy_list_impl_t *list = (cy_list_impl_t *)ptr;
    if (!list || index < 0 || index >= list->len) {
        abort();
    }
    if (initialized != 0) {
        if (list->elem_states != nullptr) {
            list->elem_states[index] = 1;
        }
        return;
    }
    cy_list_ensure_elem_states(list);
    list->elem_states[index] = 0;
}

int64_t cy_list_elem_begin_destroy(void *ptr, int64_t index)
{
    cy_list_impl_t *list = (cy_list_impl_t *)ptr;
    if (!list || index < 0 || index >= list->len) {
        abort();
    }
    if (list->elem_states == nullptr) {
        cy_list_ensure_elem_states(list);
        list->elem_states[index] = 0;
        return 1;
    }
    if (list->elem_states[index] == 0) {
        return 0;
    }
    list->elem_states[index] = 0;
    return 1;
}

}
