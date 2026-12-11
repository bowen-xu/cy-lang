#include <exception>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <unwind.h>

#include "eh.hpp"

namespace {

// Used solely to propagate active-unwind cleanup mode across indirect void(ptr)
// callback boundaries whose signatures cannot be extended.
thread_local int64_t cy_active_unwind_depth = 0;

constexpr int64_t kCyCleanupInlineCap = 8;
constexpr int64_t kCyCleanupFlagActive = 1;
constexpr int64_t kCyCleanupFlagOwnsHeap = 2;

struct cy_cleanup_entry
{
    void *ptr;
    void (*normal_dtor)(void *);
    void (*active_dtor)(void *);
    int64_t flags;
};

struct cy_cleanup_stack
{
    cy_cleanup_entry *entries;
    int64_t len;
    int64_t cap;
    cy_cleanup_entry inline_storage[kCyCleanupInlineCap];
};

static_assert(sizeof(cy_cleanup_stack) == 280, "cy_cleanup_stack LLVM layout mismatch");
static_assert(alignof(cy_cleanup_stack) == 8, "cy_cleanup_stack alignment mismatch");

struct cy_cleanup_stack_release_guard
{
    cy_cleanup_stack *stack;

    ~cy_cleanup_stack_release_guard()
    {
        if (!stack)
        {
            return;
        }
        if (stack->entries && stack->entries != stack->inline_storage)
        {
            free(stack->entries);
        }
        stack->entries = stack->inline_storage;
        stack->len = 0;
        stack->cap = kCyCleanupInlineCap;
    }
};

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
    // Bind the current exception before calling std::terminate so that
    // std::current_exception() in the terminate handler refers to the secondary exception.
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

void cy_cleanup_stack_init(void *stack_raw)
{
    if (!stack_raw)
    {
        return;
    }
    auto *stack = static_cast<cy_cleanup_stack *>(stack_raw);
    stack->entries = stack->inline_storage;
    stack->len = 0;
    stack->cap = kCyCleanupInlineCap;
}

int64_t cy_cleanup_stack_mark(void *stack_raw)
{
    if (!stack_raw)
    {
        return 0;
    }
    return static_cast<cy_cleanup_stack *>(stack_raw)->len;
}

int64_t cy_cleanup_stack_push(
    void *stack_raw,
    void *ptr,
    void (*normal_dtor)(void *),
    void (*active_dtor)(void *),
    int64_t owns_heap
)
{
    if (!stack_raw)
    {
        return -1;
    }
    auto *stack = static_cast<cy_cleanup_stack *>(stack_raw);
    if (owns_heap == 0 && ptr != nullptr)
    {
        // When an outer-scope local slot is overwritten, cy_cleanup_stack_destroy_slot
        // keeps its inactive placeholder; re-pushing reactivates it in place so it is not
        // pushed above an inner while/try mark and destroyed prematurely.
        for (int64_t i = stack->len - 1; i >= 0; --i)
        {
            cy_cleanup_entry &existing = stack->entries[i];
            if ((existing.flags & kCyCleanupFlagOwnsHeap) == 0 &&
                (existing.flags & kCyCleanupFlagActive) == 0 &&
                existing.ptr == ptr)
            {
                existing.normal_dtor = normal_dtor;
                existing.active_dtor = active_dtor;
                existing.flags = kCyCleanupFlagActive;
                return i;
            }
        }
    }
    if (stack->len >= stack->cap)
    {
        int64_t new_cap = stack->cap > 0 ? stack->cap * 2 : kCyCleanupInlineCap;
        cy_cleanup_entry *new_entries = nullptr;
        if (stack->entries == stack->inline_storage)
        {
            new_entries = static_cast<cy_cleanup_entry *>(
                malloc(static_cast<size_t>(new_cap) * sizeof(cy_cleanup_entry))
            );
            if (!new_entries)
            {
                abort();
            }
            memcpy(
                new_entries,
                stack->inline_storage,
                static_cast<size_t>(stack->len) * sizeof(cy_cleanup_entry)
            );
        }
        else
        {
            new_entries = static_cast<cy_cleanup_entry *>(
                realloc(
                    stack->entries,
                    static_cast<size_t>(new_cap) * sizeof(cy_cleanup_entry)
                )
            );
            if (!new_entries)
            {
                abort();
            }
        }
        stack->entries = new_entries;
        stack->cap = new_cap;
    }
    int64_t slot_id = stack->len;
    stack->len = slot_id + 1;
    stack->entries[slot_id] = cy_cleanup_entry{
        ptr,
        normal_dtor,
        active_dtor,
        kCyCleanupFlagActive | (owns_heap ? kCyCleanupFlagOwnsHeap : 0),
    };
    return slot_id;
}

void cy_cleanup_stack_deactivate(void *stack_raw, int64_t slot_id)
{
    if (!stack_raw || slot_id < 0)
    {
        return;
    }
    auto *stack = static_cast<cy_cleanup_stack *>(stack_raw);
    if (slot_id >= stack->len)
    {
        return;
    }
    stack->entries[slot_id].flags &= ~kCyCleanupFlagActive;
    // Slots whose ownership was transferred or revoked must not be reused in place by
    // later temporaries at the same address.
    stack->entries[slot_id].ptr = nullptr;
}

void cy_cleanup_stack_destroy_slot(
    void *stack_raw,
    int64_t *slot_id_ptr,
    int64_t active_unwind
)
{
    if (!stack_raw || !slot_id_ptr)
    {
        return;
    }
    int64_t slot_id = *slot_id_ptr;
    *slot_id_ptr = -1;
    if (slot_id < 0)
    {
        return;
    }
    auto *stack = static_cast<cy_cleanup_stack *>(stack_raw);
    if (slot_id >= stack->len)
    {
        return;
    }
    cy_cleanup_entry &entry = stack->entries[slot_id];
    if ((entry.flags & kCyCleanupFlagActive) == 0)
    {
        return;
    }
    // Clear the active flag before destruction starts to prevent double destruction if
    // the destructor throws or re-enters.
    entry.flags &= ~kCyCleanupFlagActive;
    void *ptr = entry.ptr;
    bool owns_heap = (entry.flags & kCyCleanupFlagOwnsHeap) != 0;
    void (*dtor)(void *) = active_unwind ? entry.active_dtor : entry.normal_dtor;
    if (dtor)
    {
        try
        {
            dtor(ptr);
        }
        catch (...)
        {
            if (owns_heap && ptr)
            {
                free(ptr);
            }
            if (active_unwind)
            {
                std::terminate();
            }
            throw;
        }
    }
    if (owns_heap && ptr)
    {
        free(ptr);
    }
}

void cy_cleanup_stack_drain(
    void *stack_raw,
    int64_t target_mark,
    int64_t active_unwind
)
{
    if (!stack_raw)
    {
        return;
    }
    if (target_mark < 0)
    {
        target_mark = 0;
    }
    auto *stack = static_cast<cy_cleanup_stack *>(stack_raw);
    std::exception_ptr first_exception;
    bool unwinding = (active_unwind != 0);
    while (stack->len > target_mark)
    {
        int64_t index = stack->len - 1;
        stack->len = index;
        cy_cleanup_entry entry = stack->entries[index];
        if ((entry.flags & kCyCleanupFlagActive) == 0)
        {
            continue;
        }
        void *ptr = entry.ptr;
        bool owns_heap = (entry.flags & kCyCleanupFlagOwnsHeap) != 0;
        void (*dtor)(void *) = unwinding ? entry.active_dtor : entry.normal_dtor;
        if (dtor)
        {
            try
            {
                dtor(ptr);
            }
            catch (...)
            {
                if (owns_heap && ptr)
                {
                    free(ptr);
                    ptr = nullptr;
                }
                if (unwinding)
                {
                    std::terminate();
                }
                first_exception = std::current_exception();
                unwinding = true;
                continue;
            }
        }
        if (owns_heap && ptr)
        {
            free(ptr);
        }
    }
    if (first_exception)
    {
        std::rethrow_exception(first_exception);
    }
}

void cy_cleanup_stack_drain_and_destroy(void *stack_raw, int64_t active_unwind)
{
    if (!stack_raw)
    {
        return;
    }
    auto *stack = static_cast<cy_cleanup_stack *>(stack_raw);
    cy_cleanup_stack_release_guard guard{stack};
    cy_cleanup_stack_drain(stack_raw, 0, active_unwind);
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
