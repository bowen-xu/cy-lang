"""Grounded symbols and primitive native support bindings."""

from __future__ import annotations

from .grounded import *
from .primitive_types import PRIMITIVE_TYPES

GLOBAL_FUNCTIONS: dict[str, GroundedFunction] = {
    "_int8_to_str": GroundedFunction(
        "_int8_to_str", ("int8",), "str", support_source="support/basic_types.cpp"
    ),
    "_int16_to_str": GroundedFunction(
        "_int16_to_str", ("int16",), "str", support_source="support/basic_types.cpp"
    ),
    "_int32_to_str": GroundedFunction(
        "_int32_to_str", ("int32",), "str", support_source="support/basic_types.cpp"
    ),
    "_int64_to_str": GroundedFunction(
        "_int64_to_str", ("int64",), "str", support_source="support/basic_types.cpp"
    ),
    "_uint8_to_str": GroundedFunction(
        "_uint8_to_str", ("uint8",), "str", support_source="support/basic_types.cpp"
    ),
    "_uint16_to_str": GroundedFunction(
        "_uint16_to_str", ("uint16",), "str", support_source="support/basic_types.cpp"
    ),
    "_uint32_to_str": GroundedFunction(
        "_uint32_to_str", ("uint32",), "str", support_source="support/basic_types.cpp"
    ),
    "_uint64_to_str": GroundedFunction(
        "_uint64_to_str", ("uint64",), "str", support_source="support/basic_types.cpp"
    ),
    "_float32_to_str": GroundedFunction(
        "_float32_to_str", ("float32",), "str", support_source="support/basic_types.cpp"
    ),
    "_float64_to_str": GroundedFunction(
        "_float64_to_str", ("float64",), "str", support_source="support/basic_types.cpp"
    ),
    "_bool_to_str": GroundedFunction(
        "_bool_to_str", ("bool",), "str", support_source="support/basic_types.cpp"
    ),
}

MODULE_FUNCTIONS: dict[str, dict[str, GroundedFunction]] = {
    "print": {
        "_print": GroundedFunction(
            "_print",
            ("str",),
            "NoneType",
            support_source="support/_print.cpp",
        ),
    },
    "time": {
        "_time": GroundedFunction(
            "_time",
            (),
            "float64",
            support_source="support/_time.cpp",
        ),
    },
}


class GroundingSpace:
    def __init__(self, module_name: str | None = None):
        self.module_name = module_name

    def function(self, name: str) -> GroundedFunction | None:
        if name in GLOBAL_FUNCTIONS:
            return GLOBAL_FUNCTIONS[name]
        for module_name in self._visible_module_names():
            funcs = MODULE_FUNCTIONS.get(module_name, {})
            if name in funcs:
                return funcs[name]
        for func in all_primitive_functions():
            if name == func.name or name == (func.c_symbol or func.name):
                return func
        return None

    def is_function(self, name: str) -> bool:
        return self.function(name) is not None

    def primitive_method(self, type_name: str, method_name: str) -> str | None | bool:
        target = self.primitive_method_function(type_name, method_name)
        if target is False:
            return False
        if target is None:
            return None
        return target.c_symbol or target.name

    def primitive_method_function(
        self,
        type_name: str,
        method_name: str,
        arg_types: tuple[str, ...] = (),
    ) -> GroundedFunction | None | bool:
        primitive = PRIMITIVE_TYPES.get(type_name)
        if primitive is None:
            return False
        overloads = primitive.methods.get(method_name)
        if overloads is None:
            return False
        expected = (type_name, *arg_types)
        for target in overloads:
            if target.params == expected:
                return target
        if not arg_types and len(overloads) == 1:
            return overloads[0]
        return None

    def visible_function_names(self) -> frozenset[str]:
        names = set(GLOBAL_FUNCTIONS)
        for module_name in self._visible_module_names():
            names.update(MODULE_FUNCTIONS.get(module_name, {}))
        return frozenset(names)

    def _visible_module_names(self) -> tuple[str, ...]:
        if not self.module_name:
            return ()
        if self.module_name == "print" or self.module_name.startswith("print__va_"):
            return ("print",)
        return (self.module_name,)


def grounding_for_module(module_name: str | None) -> GroundingSpace:
    return GroundingSpace(module_name)


def all_grounded_functions() -> tuple[GroundedFunction, ...]:
    funcs = list(GLOBAL_FUNCTIONS.values())
    for module_funcs in MODULE_FUNCTIONS.values():
        funcs.extend(module_funcs.values())
    funcs.extend(all_primitive_functions())
    seen = set()
    unique = []
    for func in funcs:
        key = func.c_symbol or func.name
        if key in seen:
            continue
        seen.add(key)
        unique.append(func)
    return tuple(unique)


def all_primitive_functions() -> tuple[GroundedFunction, ...]:
    funcs: list[GroundedFunction] = []
    for primitive in PRIMITIVE_TYPES.values():
        for overloads in primitive.methods.values():
            funcs.extend(overloads)
    return tuple(funcs)


def requires_runtime_support_source(func: GroundedFunction) -> bool:
    if not func.support_source:
        return False
    return not (
        func.kind == GroundedFunctionKind.INLINE_PRIMITIVE
        and func.inline_policy == InlinePolicy.ALWAYS
    )


def support_sources() -> tuple[str, ...]:
    sources = {func.support_source for func in all_grounded_functions() if requires_runtime_support_source(func)}
    sources.add("support/basic_types.hpp")
    sources.add("support/list.hpp")
    sources.add("support/list.cpp")
    sources.add("support/hash_table.hpp")
    sources.add("support/hash_table.cpp")
    sources.add("support/memory.hpp")
    sources.add("support/memory.cpp")
    sources.add("support/vref.hpp")
    sources.add("support/vref.cpp")
    sources.add("support/eh.cpp")
    return tuple(sorted(sources))


def primitive_methods() -> dict[str, dict[str, str | None]]:
    return {
        name: {method: (overloads[0].c_symbol or overloads[0].name) if len(overloads) == 1 else None for method, overloads in primitive.methods.items()}
        for name, primitive in PRIMITIVE_TYPES.items()
    }
