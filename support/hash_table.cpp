#include "hash_table.hpp"

#include <stdlib.h>
#include <string.h>

#include <exception>
#include <memory>

// Candidate storage only borrows the raw bytes of existing entries; rollback frees
// the buffers without running destructors on their contents.
template <typename T>
using cy_allocation_t = std::unique_ptr<T, decltype(&free)>;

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
    cy_dtor_fn_t key_active_dtor_fn;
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
    cy_dtor_fn_t elem_active_dtor_fn;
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

static std::exception_ptr cy_destroy_live_slots_ex(
    char *items,
    unsigned char *states,
    int64_t cap,
    int64_t item_size,
    cy_dtor_fn_t normal_dtor_fn,
    cy_dtor_fn_t active_dtor_fn,
    int64_t active_unwind)
{
    if (!normal_dtor_fn && !active_dtor_fn)
    {
        return nullptr;
    }
    cy_dtor_fn_t resolved_active = active_dtor_fn ? active_dtor_fn : normal_dtor_fn;
    std::exception_ptr first_exception = nullptr;
    bool unwinding = active_unwind != 0;
    for (int64_t i = 0; i < cap; i += 1)
    {
        if (!states || states[i] != 1)
        {
            continue;
        }
        // Mark the slot inactive before destruction to prevent double destruction on
        // re-entry or exception paths.
        states[i] = 2;
        cy_dtor_fn_t dtor = unwinding ? resolved_active : normal_dtor_fn;
        if (!dtor)
        {
            continue;
        }
        if (unwinding)
        {
            try
            {
                dtor(items + i * item_size);
            }
            catch (...)
            {
                std::terminate();
            }
        }
        else
        {
            try
            {
                dtor(items + i * item_size);
            }
            catch (...)
            {
                first_exception = std::current_exception();
                unwinding = true;
            }
        }
    }
    return first_exception;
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
    if (dict->cap != 0 && needed * 3 < dict->cap * 2)
    {
        return;
    }
    // Step 1: Candidate owns independent buffers; the original container remains
    // observably unchanged until all callbacks succeed.
    cy_dict_impl_t candidate = *dict;
    candidate.cap = cy_next_cap(dict->cap);
    while (needed * 3 >= candidate.cap * 2)
    {
        candidate.cap = cy_next_cap(candidate.cap);
    }
    cy_allocation_t<char> keys((char *)calloc((size_t)candidate.cap, (size_t)dict->key_size), &free);
    cy_allocation_t<char> values((char *)calloc((size_t)candidate.cap, (size_t)dict->value_size), &free);
    cy_allocation_t<unsigned char> states((unsigned char *)calloc((size_t)candidate.cap, 1), &free);
    if (!keys || !values || !states)
    {
        abort();
    }
    candidate.keys = keys.get();
    candidate.values = values.get();
    candidate.states = states.get();
    candidate.len = 0;
    for (int64_t i = 0; i < dict->cap; i += 1)
    {
        if (dict->states[i] == 1)
        {
            cy_dict_set(&candidate, dict->keys + i * dict->key_size, dict->values + i * dict->value_size);
        }
    }

    // Step 2: No throwing callbacks after commit; ownership of entries has been moved
    // bitwise out of the old buffers, so do not run destructors on them.
    free(dict->keys);
    free(dict->values);
    free(dict->states);
    dict->keys = keys.release();
    dict->values = values.release();
    dict->states = states.release();
    dict->cap = candidate.cap;
}

static void cy_set_reserve(cy_set_impl_t *set, int64_t needed)
{
    if (set->cap != 0 && needed * 3 < set->cap * 2)
    {
        return;
    }
    // Step 1: Share the candidate-commit protocol with dict so failures never publish
    // partially migrated state.
    cy_set_impl_t candidate = *set;
    candidate.cap = cy_next_cap(set->cap);
    while (needed * 3 >= candidate.cap * 2)
    {
        candidate.cap = cy_next_cap(candidate.cap);
    }
    cy_allocation_t<char> elems((char *)calloc((size_t)candidate.cap, (size_t)set->elem_size), &free);
    cy_allocation_t<unsigned char> states((unsigned char *)calloc((size_t)candidate.cap, 1), &free);
    if (!elems || !states)
    {
        abort();
    }
    candidate.elems = elems.get();
    candidate.states = states.get();
    candidate.len = 0;
    for (int64_t i = 0; i < set->cap; i += 1)
    {
        if (set->states[i] == 1)
        {
            cy_set_add(&candidate, set->elems + i * set->elem_size);
        }
    }

    // Step 2: Commit ownership of the rehashed storage atomically without invoking user
    // destructors.
    free(set->elems);
    free(set->states);
    set->elems = elems.release();
    set->states = states.release();
    set->cap = candidate.cap;
}

extern "C" {

void *cy_dict_create_ex(
    int64_t key_size,
    int64_t value_size,
    int64_t key_kind,
    cy_hash_fn_t hash_fn,
    cy_eq_fn_t eq_fn,
    cy_dtor_fn_t key_dtor_fn,
    cy_dtor_fn_t key_active_dtor_fn)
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
    // Active-unwind cleanup must invoke the destructor variant that does not continue
    // cleaning up sibling entries; fall back to the normal destructor when unspecified.
    dict->key_active_dtor_fn = key_active_dtor_fn ? key_active_dtor_fn : key_dtor_fn;
    cy_dict_reserve(dict, 1);
    return dict;
}

void *cy_dict_create(int64_t key_size, int64_t value_size, int64_t key_kind, cy_hash_fn_t hash_fn, cy_eq_fn_t eq_fn, cy_dtor_fn_t key_dtor_fn)
{
    return cy_dict_create_ex(key_size, value_size, key_kind, hash_fn, eq_fn, key_dtor_fn, key_dtor_fn);
}

void cy_dict_free_ex(void *ptr, int64_t active_unwind)
{
    cy_dict_impl_t *dict = (cy_dict_impl_t *)ptr;
    if (!dict)
    {
        return;
    }
    std::exception_ptr first_exception = cy_destroy_live_slots_ex(
        dict->keys,
        dict->states,
        dict->cap,
        dict->key_size,
        dict->key_dtor_fn,
        dict->key_active_dtor_fn,
        active_unwind);
    free(dict->keys);
    free(dict->values);
    free(dict->states);
    free(dict);
    if (first_exception)
    {
        std::rethrow_exception(first_exception);
    }
}

void cy_dict_free(void *ptr)
{
    cy_dict_free_ex(ptr, 0);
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
    if (!dict || !key)
    {
        abort();
    }
    int64_t found = 0;
    int64_t idx = cy_probe_slot(dict->keys, dict->states, dict->cap, dict->key_size, dict->key_kind, dict->hash_fn,
                                dict->eq_fn, key, &found);
    if (!found)
    {
        return 0;
    }
    // Destructor may throw; deactivate the entry first so a subsequent free will not
    // destroy it again.
    dict->states[idx] = 2;
    dict->len -= 1;
    if (dict->key_dtor_fn)
    {
        dict->key_dtor_fn(dict->keys + idx * dict->key_size);
    }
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

void *cy_set_create_ex(
    int64_t elem_size,
    int64_t elem_kind,
    cy_hash_fn_t hash_fn,
    cy_eq_fn_t eq_fn,
    cy_dtor_fn_t elem_dtor_fn,
    cy_dtor_fn_t elem_active_dtor_fn)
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
    set->elem_active_dtor_fn = elem_active_dtor_fn ? elem_active_dtor_fn : elem_dtor_fn;
    cy_set_reserve(set, 1);
    return set;
}

void *cy_set_create(int64_t elem_size, int64_t elem_kind, cy_hash_fn_t hash_fn, cy_eq_fn_t eq_fn, cy_dtor_fn_t elem_dtor_fn)
{
    return cy_set_create_ex(elem_size, elem_kind, hash_fn, eq_fn, elem_dtor_fn, elem_dtor_fn);
}

void cy_set_free_ex(void *ptr, int64_t active_unwind)
{
    cy_set_impl_t *set = (cy_set_impl_t *)ptr;
    if (!set)
    {
        return;
    }
    std::exception_ptr first_exception = cy_destroy_live_slots_ex(
        set->elems,
        set->states,
        set->cap,
        set->elem_size,
        set->elem_dtor_fn,
        set->elem_active_dtor_fn,
        active_unwind);
    free(set->elems);
    free(set->states);
    free(set);
    if (first_exception)
    {
        std::rethrow_exception(first_exception);
    }
}

void cy_set_free(void *ptr)
{
    cy_set_free_ex(ptr, 0);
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
    if (!set || !elem)
    {
        abort();
    }
    int64_t found = 0;
    int64_t idx = cy_probe_slot(set->elems, set->states, set->cap, set->elem_size, set->elem_kind, set->hash_fn,
                                set->eq_fn, elem, &found);
    if (!found)
    {
        return 0;
    }
    // Same as dict: state deactivation must precede the potentially throwing destructor.
    set->states[idx] = 2;
    set->len -= 1;
    if (set->elem_dtor_fn)
    {
        set->elem_dtor_fn(set->elems + idx * set->elem_size);
    }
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
