#include "eh.hpp"
#include "memory.hpp"

#include <cstdint>

static void drop(void *data)
{
    cy_eh_exception_object exception{42, {data, 1}, nullptr};
    cy_throw(&exception);
}

int main()
{
    const cy_type_object_result_layout_t layout{CY_TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION, 7, 1, alignof(void *), drop};
    cy_type_object_owned_result_t result{};
    auto *data = static_cast<char *>(cy_type_object_owned_result_alloc(&result, &layout));
    if (!data)
    {
        return 2;
    }
    *data = 'x';
    result.actual_type_id = layout.actual_type_id;
    int answer = 1;
    try
    {
        cy_type_object_owned_result_destroy(&result);
    }
    catch (const cy_runtime_exception &exception)
    {
        if (exception.type_id == 42 && exception.message_len == 1 &&
            *static_cast<const char *>(exception.message_ptr) == 'x')
        {
            answer = 0;
        }
        result.actual_type_id = 0;
        cy_type_object_owned_result_destroy(&result);
    }
    return answer;
}
