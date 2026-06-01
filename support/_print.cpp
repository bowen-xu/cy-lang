// Cy compiler grounded functions
// All __str__ implementations return str.
// _print receives the lowered str ABI: (ptr, len).
// Compile: clang -c _print.c -o _print.o

#include "basic_types.hpp"
#include <unistd.h>

// ---- _print (grounded output) ----

extern "C" void _print(cy_str_t s) { write(1, s.ptr, (size_t)s.len); }
