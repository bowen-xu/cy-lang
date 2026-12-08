#pragma once

#include <stdint.h>

struct cy_runtime_exception
{
    int64_t type_id;
    void *message_ptr;
    int64_t message_len;
    void *payload;
};

extern "C" {

struct cy_eh_exception_object
{
    int64_t type_id;
    struct
    {
        void *ptr;
        int64_t len;
    } message;
    void *payload;
};

__attribute__((noreturn)) void cy_throw(cy_eh_exception_object *object);
__attribute__((noreturn)) void cy_rethrow(void *object);
__attribute__((noreturn)) void cy_terminate(void *exception_object);
int64_t cy_eh_enter_active_unwind(void);
void cy_eh_leave_active_unwind(int64_t previous);
int64_t cy_eh_is_active_unwind(void);
void cy_cleanup_stack_init(void *stack_raw);
int64_t cy_cleanup_stack_mark(void *stack_raw);
int64_t cy_cleanup_stack_push(
    void *stack_raw,
    void *ptr,
    void (*normal_dtor)(void *),
    void (*active_dtor)(void *),
    int64_t owns_heap
);
void cy_cleanup_stack_deactivate(void *stack_raw, int64_t slot_id);
void cy_cleanup_stack_destroy_slot(
    void *stack_raw,
    int64_t *slot_id_ptr,
    int64_t active_unwind
);
void cy_cleanup_stack_drain(
    void *stack_raw,
    int64_t target_mark,
    int64_t active_unwind
);
void cy_cleanup_stack_drain_and_destroy(void *stack_raw, int64_t active_unwind);
void *cy_begin_catch(void *exception_object);
void cy_end_catch(void);
int64_t cy_caught_exception_type_id(void *caught_exception);
void *cy_caught_exception_message_ptr(void *caught_exception);
int64_t cy_caught_exception_message_len(void *caught_exception);
void *cy_caught_exception_payload(void *caught_exception);

extern char __cy_typeinfo_BaseException;
extern char __cy_typeinfo_Exception;
extern char __cy_typeinfo_ValueError;
extern char __cy_typeinfo_StopIteration;

}
