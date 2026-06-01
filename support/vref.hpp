#pragma once

#include <stdint.h>

extern "C" {

typedef void (*cy_vfn_t)(void);

struct cy_vtable_t
{
    const cy_vfn_t *slots;
    int64_t slot_count;
};

struct cy_vref_t
{
    void *obj;
    const cy_vtable_t *vtable;
};

cy_vref_t cy_make_vref(void *obj, const cy_vtable_t *vtable);
void *cy_vref_object(cy_vref_t ref);
const cy_vtable_t *cy_vref_vtable(cy_vref_t ref);
void cy_panic_null_ref(void);

}
