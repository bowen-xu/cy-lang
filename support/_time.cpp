#include "basic_types.hpp"

#include <chrono>

extern "C" cy_float64_t _time()
{
    using clock = std::chrono::system_clock;
    const auto now = clock::now().time_since_epoch();
    return std::chrono::duration<cy_float64_t>(now).count();
}
