#include <stdint.h>
#include <stdlib.h>
#include <unwind.h>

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

_Unwind_Reason_Code __gxx_personality_v0(
    int version,
    _Unwind_Action actions,
    uint64_t exception_class,
    _Unwind_Exception *exception_object,
    _Unwind_Context *context);
void *__cxa_begin_catch(void *);
void __cxa_end_catch();

__attribute__((noreturn)) void cy_throw(cy_eh_exception_object *object)
{
    if (!object)
    {
        throw cy_runtime_exception{0, nullptr, 0, nullptr};
    }
    throw cy_runtime_exception{
        object->type_id,
        object->message.ptr,
        object->message.len,
        object->payload,
    };
}

__attribute__((noreturn)) void cy_rethrow(void *)
{
    throw;
}

void *cy_begin_catch(void *exception_object)
{
    return __cxa_begin_catch(exception_object);
}

void cy_end_catch()
{
    __cxa_end_catch();
}

int64_t cy_caught_exception_type_id(void *caught_exception)
{
    if (!caught_exception)
    {
        return 0;
    }
    return static_cast<cy_runtime_exception *>(caught_exception)->type_id;
}

void *cy_caught_exception_message_ptr(void *caught_exception)
{
    if (!caught_exception)
    {
        return nullptr;
    }
    return static_cast<cy_runtime_exception *>(caught_exception)->message_ptr;
}

int64_t cy_caught_exception_message_len(void *caught_exception)
{
    if (!caught_exception)
    {
        return 0;
    }
    return static_cast<cy_runtime_exception *>(caught_exception)->message_len;
}

void *cy_caught_exception_payload(void *caught_exception)
{
    if (!caught_exception)
    {
        return nullptr;
    }
    return static_cast<cy_runtime_exception *>(caught_exception)->payload;
}

char __cy_typeinfo_BaseException;
char __cy_typeinfo_Exception;
char __cy_typeinfo_ValueError;
char __cy_typeinfo_StopIteration;

}

extern "C" _Unwind_Reason_Code __cy_personality_v0(
    int version,
    _Unwind_Action actions,
    uint64_t exception_class,
    _Unwind_Exception *exception_object,
    _Unwind_Context *context)
{
    return __gxx_personality_v0(version, actions, exception_class, exception_object, context);
}
