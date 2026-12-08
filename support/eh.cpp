#include <exception>
#include <stdint.h>
#include <stdlib.h>
#include <unwind.h>

#include "eh.hpp"

namespace {

// 仅用于跨越无法扩展签名的间接 void(ptr) 回调边界传递活动异常清理模式。
thread_local int64_t cy_active_unwind_depth = 0;

} // namespace

extern "C" {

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

__attribute__((noreturn)) void cy_terminate(void *exception_object)
{
    // 在调用 std::terminate 前绑定当前异常，使 terminate handler 中的
    // std::current_exception() 指向触发终止的二次异常。
    if (exception_object)
    {
        __cxa_begin_catch(exception_object);
    }
    std::terminate();
}

int64_t cy_eh_enter_active_unwind(void)
{
    int64_t previous = cy_active_unwind_depth;
    cy_active_unwind_depth = previous + 1;
    return previous;
}

void cy_eh_leave_active_unwind(int64_t previous)
{
    cy_active_unwind_depth = previous;
}

int64_t cy_eh_is_active_unwind(void)
{
    return cy_active_unwind_depth > 0 ? 1 : 0;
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
