#pragma once

#include <stdint.h>

extern "C" {

typedef uint64_t (*cy_hash_fn_t)(const void *item);
typedef int64_t (*cy_eq_fn_t)(const void *left, const void *right);
typedef void (*cy_dtor_fn_t)(void *item);

void *cy_dict_create(int64_t key_size, int64_t value_size, int64_t key_kind, cy_hash_fn_t hash_fn, cy_eq_fn_t eq_fn, cy_dtor_fn_t key_dtor_fn);
void cy_dict_free(void *dict);
void *cy_dict_create_ex(int64_t key_size, int64_t value_size, int64_t key_kind, cy_hash_fn_t hash_fn, cy_eq_fn_t eq_fn, cy_dtor_fn_t key_dtor_fn, cy_dtor_fn_t key_active_dtor_fn);
void cy_dict_free_ex(void *dict, int64_t active_unwind);
void cy_dict_set(void *dict, const void *key, const void *value);
void *cy_dict_get_ref(void *dict, const void *key);
void *cy_dict_key_ref(void *dict, int64_t index);
void *cy_dict_value_ref(void *dict, int64_t index);
int64_t cy_dict_contains(void *dict, const void *key);
int64_t cy_dict_remove(void *dict, const void *key);
int64_t cy_dict_len(void *dict);

void *cy_set_create(int64_t elem_size, int64_t elem_kind, cy_hash_fn_t hash_fn, cy_eq_fn_t eq_fn, cy_dtor_fn_t elem_dtor_fn);
void cy_set_free(void *set);
void *cy_set_create_ex(int64_t elem_size, int64_t elem_kind, cy_hash_fn_t hash_fn, cy_eq_fn_t eq_fn, cy_dtor_fn_t elem_dtor_fn, cy_dtor_fn_t elem_active_dtor_fn);
void cy_set_free_ex(void *set, int64_t active_unwind);
void cy_set_add(void *set, const void *elem);
void *cy_set_elem_ref(void *set, int64_t index);
int64_t cy_set_contains(void *set, const void *elem);
int64_t cy_set_remove(void *set, const void *elem);
int64_t cy_set_len(void *set);

}
