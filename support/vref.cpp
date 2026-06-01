#include "vref.hpp"

#include <stdlib.h>

extern "C" {

cy_vref_t cy_make_vref(void *obj, const cy_vtable_t *vtable)
{
    cy_vref_t ref;
    ref.obj = obj;
    ref.vtable = vtable;
    return ref;
}

void *cy_vref_object(cy_vref_t ref)
{
    return ref.obj;
}

const cy_vtable_t *cy_vref_vtable(cy_vref_t ref)
{
    return ref.vtable;
}

void cy_panic_null_ref(void)
{
    abort();
}

}
