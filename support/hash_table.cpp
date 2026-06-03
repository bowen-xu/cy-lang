#include "hash_table.hpp"

#include <stdlib.h>
#include <string.h>

struct cy_dict_impl_t
{
    char *keys;
    char *values;
    unsigned char *states;
    int64_t len;
    int64_t cap;
    int64_t key_size;
    int64_t value_size;
    int64_t key_kind;
    cy_hash_fn_t hash_fn;
    cy_eq_fn_t eq_fn;
    cy_dtor_fn_t key_dtor_fn;
};

struct cy_set_impl_t
{
    char *elems;
    unsigned char *states;
    int64_t len;
    int64_t cap;
    int64_t elem_size;
    int64_t elem_kind;
    cy_hash_fn_t hash_fn;
    cy_eq_fn_t eq_fn;
    cy_dtor_fn_t elem_dtor_fn;
};

struct cy_str_key_t
{
    const char *ptr;
    int64_t len;
};

static uint64_t cy_hash_bytes(const void *data, int64_t size)
{
    const unsigned char *bytes = (const unsigned char *)data;
    uint64_t hash = 1469598103934665603ULL;
    for (int64_t i = 0; i < size; i += 1) {
        hash ^= (uint64_t)bytes[i];
        hash *= 1099511628211ULL;
    }
    return hash ? hash : 1ULL;
}

static uint64_t cy_hash_item(const void *data, int64_t size, int64_t kind, cy_hash_fn_t hash_fn)
{
    if (hash_fn) {
        uint64_t hash = hash_fn(data);
        return hash ? hash : 1ULL;
    }
    if (kind == 1) {
        const cy_str_key_t *s = (const cy_str_key_t *)data;
        if (!s->ptr && s->len != 0) {
            abort();
        }
        return cy_hash_bytes(s->ptr, s->len);
    }
    return cy_hash_bytes(data, size);
}

static int64_t cy_item_eq(const void *left, const void *right, int64_t size, int64_t kind, cy_eq_fn_t eq_fn)
{
    if (eq_fn) {
        return eq_fn(left, right) ? 1 : 0;
    }
    if (kind == 1) {
        const cy_str_key_t *a = (const cy_str_key_t *)left;
        const cy_str_key_t *b = (const cy_str_key_t *)right;
        if (a->len != b->len) {
            return 0;
        }
        if (a->len == 0) {
            return 1;
        }
        if (!a->ptr || !b->ptr) {
            return 0;
        }
        return memcmp(a->ptr, b->ptr, (size_t)a->len) == 0;
    }
    return memcmp(left, right, (size_t)size) == 0;
}

static void cy_destroy_live_slots(char *items, unsigned char *states, int64_t cap, int64_t item_size, cy_dtor_fn_t dtor_fn)
{
    if (!dtor_fn) {
        return;
    }
    for (int64_t i = 0; i < cap; i += 1) {
        if (states && states[i] == 1) {
            dtor_fn(items + i * item_size);
        }
    }
}

static int64_t cy_next_cap(int64_t cap)
{
    return cap == 0 ? 8 : cap * 2;
}

static int64_t cy_probe_slot(
    char *items,
    unsigned char *states,
    int64_t cap,
    int64_t item_size,
    int64_t item_kind,
    cy_hash_fn_t hash_fn,
    cy_eq_fn_t eq_fn,
    const void *key,
    int64_t *found)
{
    uint64_t hash = cy_hash_item(key, item_size, item_kind, hash_fn);
    int64_t start = (int64_t)(hash % (uint64_t)cap);
    int64_t first_deleted = -1;
    for (int64_t step = 0; step < cap; step += 1) {
        int64_t idx = (start + step) % cap;
        if (!states[idx]) {
            *found = 0;
            return first_deleted >= 0 ? first_deleted : idx;
        }
        if (states[idx] == 2) {
            if (first_deleted < 0) {
                first_deleted = idx;
            }
            continue;
        }
        if (cy_item_eq(items + idx * item_size, key, item_size, item_kind, eq_fn)) {
            *found = 1;
            return idx;
        }
    }
    if (first_deleted >= 0) {
        *found = 0;
        return first_deleted;
    }
    abort();
}

static void cy_dict_reserve(cy_dict_impl_t *dict, int64_t needed)
{
    if (dict->cap != 0 && needed * 3 < dict->cap * 2) {
        return;
    }
    int64_t old_cap = dict->cap;
    char *old_keys = dict->keys;
    char *old_values = dict->values;
    unsigned char *old_states = dict->states;

    dict->cap = cy_next_cap(dict->cap);
    while (needed * 3 >= dict->cap * 2) {
        dict->cap = cy_next_cap(dict->cap);
    }
    dict->keys = (char *)calloc((size_t)dict->cap, (size_t)dict->key_size);
    dict->values = (char *)calloc((size_t)dict->cap, (size_t)dict->value_size);
    dict->states = (unsigned char *)calloc((size_t)dict->cap, 1);
    if (!dict->keys || !dict->values || !dict->states) {
        abort();
    }

    int64_t old_len = dict->len;
    dict->len = 0;
    for (int64_t i = 0; i < old_cap; i += 1) {
        if (old_states && old_states[i] == 1) {
            cy_dict_set(dict, old_keys + i * dict->key_size, old_values + i * dict->value_size);
        }
    }
    dict->len = old_len;
    free(old_keys);
    free(old_values);
    free(old_states);
}

static void cy_set_reserve(cy_set_impl_t *set, int64_t needed)
{
    if (set->cap != 0 && needed * 3 < set->cap * 2) {
        return;
    }
    int64_t old_cap = set->cap;
    char *old_elems = set->elems;
    unsigned char *old_states = set->states;

    set->cap = cy_next_cap(set->cap);
    while (needed * 3 >= set->cap * 2) {
        set->cap = cy_next_cap(set->cap);
    }
    set->elems = (char *)calloc((size_t)set->cap, (size_t)set->elem_size);
    set->states = (unsigned char *)calloc((size_t)set->cap, 1);
    if (!set->elems || !set->states) {
        abort();
    }

    int64_t old_len = set->len;
    set->len = 0;
    for (int64_t i = 0; i < old_cap; i += 1) {
        if (old_states && old_states[i] == 1) {
            cy_set_add(set, old_elems + i * set->elem_size);
        }
    }
    set->len = old_len;
    free(old_elems);
    free(old_states);
}

extern "C" {

void *cy_dict_create(int64_t key_size, int64_t value_size, int64_t key_kind, cy_hash_fn_t hash_fn, cy_eq_fn_t eq_fn, cy_dtor_fn_t key_dtor_fn)
{
    if (key_size <= 0 || value_size <= 0) {
        abort();
    }
    cy_dict_impl_t *dict = (cy_dict_impl_t *)malloc(sizeof(cy_dict_impl_t));
    if (!dict) {
        abort();
    }
    dict->keys = 0;
    dict->values = 0;
    dict->states = 0;
    dict->len = 0;
    dict->cap = 0;
    dict->key_size = key_size;
    dict->value_size = value_size;
    dict->key_kind = key_kind;
    dict->hash_fn = hash_fn;
    dict->eq_fn = eq_fn;
    dict->key_dtor_fn = key_dtor_fn;
    cy_dict_reserve(dict, 1);
    return dict;
}

void cy_dict_free(void *ptr)
{
    cy_dict_impl_t *dict = (cy_dict_impl_t *)ptr;
    if (!dict) {
        return;
    }
    cy_destroy_live_slots(dict->keys, dict->states, dict->cap, dict->key_size, dict->key_dtor_fn);
    free(dict->keys);
    free(dict->values);
    free(dict->states);
    free(dict);
}

void cy_dict_set(void *ptr, const void *key, const void *value)
{
    cy_dict_impl_t *dict = (cy_dict_impl_t *)ptr;
    if (!dict || !key || !value) {
        abort();
    }
    cy_dict_reserve(dict, dict->len + 1);
    int64_t found = 0;
    int64_t idx = cy_probe_slot(dict->keys, dict->states, dict->cap, dict->key_size, dict->key_kind, dict->hash_fn, dict->eq_fn, key, &found);
    if (!found) {
        memcpy(dict->keys + idx * dict->key_size, key, (size_t)dict->key_size);
        dict->states[idx] = 1;
        dict->len += 1;
    }
    memcpy(dict->values + idx * dict->value_size, value, (size_t)dict->value_size);
}

void *cy_dict_get_ref(void *ptr, const void *key)
{
    cy_dict_impl_t *dict = (cy_dict_impl_t *)ptr;
    if (!dict || !key) {
        abort();
    }
    int64_t found = 0;
    int64_t idx = cy_probe_slot(dict->keys, dict->states, dict->cap, dict->key_size, dict->key_kind, dict->hash_fn, dict->eq_fn, key, &found);
    if (!found) {
        abort();
    }
    return dict->values + idx * dict->value_size;
}

void *cy_dict_key_ref(void *ptr, int64_t index)
{
    cy_dict_impl_t *dict = (cy_dict_impl_t *)ptr;
    if (!dict || index < 0 || index >= dict->len) {
        abort();
    }
    int64_t seen = 0;
    for (int64_t i = 0; i < dict->cap; i += 1) {
        if (!dict->states[i]) {
            continue;
        }
        if (dict->states[i] != 1) {
            continue;
        }
        if (seen == index) {
            return dict->keys + i * dict->key_size;
        }
        seen += 1;
    }
    abort();
}

void *cy_dict_value_ref(void *ptr, int64_t index)
{
    cy_dict_impl_t *dict = (cy_dict_impl_t *)ptr;
    if (!dict || index < 0 || index >= dict->len) {
        abort();
    }
    int64_t seen = 0;
    for (int64_t i = 0; i < dict->cap; i += 1) {
        if (!dict->states[i]) {
            continue;
        }
        if (dict->states[i] != 1) {
            continue;
        }
        if (seen == index) {
            return dict->values + i * dict->value_size;
        }
        seen += 1;
    }
    abort();
}

int64_t cy_dict_contains(void *ptr, const void *key)
{
    cy_dict_impl_t *dict = (cy_dict_impl_t *)ptr;
    if (!dict || !key) {
        abort();
    }
    int64_t found = 0;
    cy_probe_slot(dict->keys, dict->states, dict->cap, dict->key_size, dict->key_kind, dict->hash_fn, dict->eq_fn, key, &found);
    return found ? 1 : 0;
}

int64_t cy_dict_remove(void *ptr, const void *key)
{
    cy_dict_impl_t *dict = (cy_dict_impl_t *)ptr;
    if (!dict || !key) {
        abort();
    }
    int64_t found = 0;
    int64_t idx = cy_probe_slot(dict->keys, dict->states, dict->cap, dict->key_size, dict->key_kind, dict->hash_fn, dict->eq_fn, key, &found);
    if (!found) {
        return 0;
    }
    if (dict->key_dtor_fn) {
        dict->key_dtor_fn(dict->keys + idx * dict->key_size);
    }
    dict->states[idx] = 2;
    dict->len -= 1;
    return 1;
}

int64_t cy_dict_len(void *ptr)
{
    cy_dict_impl_t *dict = (cy_dict_impl_t *)ptr;
    if (!dict) {
        abort();
    }
    return dict->len;
}

void *cy_set_create(int64_t elem_size, int64_t elem_kind, cy_hash_fn_t hash_fn, cy_eq_fn_t eq_fn, cy_dtor_fn_t elem_dtor_fn)
{
    if (elem_size <= 0) {
        abort();
    }
    cy_set_impl_t *set = (cy_set_impl_t *)malloc(sizeof(cy_set_impl_t));
    if (!set) {
        abort();
    }
    set->elems = 0;
    set->states = 0;
    set->len = 0;
    set->cap = 0;
    set->elem_size = elem_size;
    set->elem_kind = elem_kind;
    set->hash_fn = hash_fn;
    set->eq_fn = eq_fn;
    set->elem_dtor_fn = elem_dtor_fn;
    cy_set_reserve(set, 1);
    return set;
}

void cy_set_free(void *ptr)
{
    cy_set_impl_t *set = (cy_set_impl_t *)ptr;
    if (!set) {
        return;
    }
    cy_destroy_live_slots(set->elems, set->states, set->cap, set->elem_size, set->elem_dtor_fn);
    free(set->elems);
    free(set->states);
    free(set);
}

void cy_set_add(void *ptr, const void *elem)
{
    cy_set_impl_t *set = (cy_set_impl_t *)ptr;
    if (!set || !elem) {
        abort();
    }
    cy_set_reserve(set, set->len + 1);
    int64_t found = 0;
    int64_t idx = cy_probe_slot(set->elems, set->states, set->cap, set->elem_size, set->elem_kind, set->hash_fn, set->eq_fn, elem, &found);
    if (!found) {
        memcpy(set->elems + idx * set->elem_size, elem, (size_t)set->elem_size);
        set->states[idx] = 1;
        set->len += 1;
    }
}

void *cy_set_elem_ref(void *ptr, int64_t index)
{
    cy_set_impl_t *set = (cy_set_impl_t *)ptr;
    if (!set || index < 0 || index >= set->len) {
        abort();
    }
    int64_t seen = 0;
    for (int64_t i = 0; i < set->cap; i += 1) {
        if (!set->states[i]) {
            continue;
        }
        if (set->states[i] != 1) {
            continue;
        }
        if (seen == index) {
            return set->elems + i * set->elem_size;
        }
        seen += 1;
    }
    abort();
}

int64_t cy_set_contains(void *ptr, const void *elem)
{
    cy_set_impl_t *set = (cy_set_impl_t *)ptr;
    if (!set || !elem) {
        abort();
    }
    int64_t found = 0;
    cy_probe_slot(set->elems, set->states, set->cap, set->elem_size, set->elem_kind, set->hash_fn, set->eq_fn, elem, &found);
    return found ? 1 : 0;
}

int64_t cy_set_remove(void *ptr, const void *elem)
{
    cy_set_impl_t *set = (cy_set_impl_t *)ptr;
    if (!set || !elem) {
        abort();
    }
    int64_t found = 0;
    int64_t idx = cy_probe_slot(set->elems, set->states, set->cap, set->elem_size, set->elem_kind, set->hash_fn, set->eq_fn, elem, &found);
    if (!found) {
        return 0;
    }
    if (set->elem_dtor_fn) {
        set->elem_dtor_fn(set->elems + idx * set->elem_size);
    }
    set->states[idx] = 2;
    set->len -= 1;
    return 1;
}

int64_t cy_set_len(void *ptr)
{
    cy_set_impl_t *set = (cy_set_impl_t *)ptr;
    if (!set) {
        abort();
    }
    return set->len;
}

}
