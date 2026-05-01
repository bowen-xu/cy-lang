"""Grounded symbols and primitive runtime bindings."""

from __future__ import annotations

from .grounded import *
from .primitive_types import PRIMITIVE_TYPES

GLOBAL_FUNCTIONS: dict[str, GroundedFunction] = {
    "_int8_to_str": GroundedFunction(
        "_int8_to_str", ("int8",), "str", runtime_source="runtime/_print.c"
    ),
    "_int16_to_str": GroundedFunction(
        "_int16_to_str", ("int16",), "str", runtime_source="runtime/_print.c"
    ),
    "_int32_to_str": GroundedFunction(
        "_int32_to_str", ("int32",), "str", runtime_source="runtime/_print.c"
    ),
    "_int64_to_str": GroundedFunction(
        "_int64_to_str", ("int64",), "str", runtime_source="runtime/_print.c"
    ),
    "_uint8_to_str": GroundedFunction(
        "_uint8_to_str", ("uint8",), "str", runtime_source="runtime/_print.c"
    ),
    "_uint16_to_str": GroundedFunction(
        "_uint16_to_str", ("uint16",), "str", runtime_source="runtime/_print.c"
    ),
    "_uint32_to_str": GroundedFunction(
        "_uint32_to_str", ("uint32",), "str", runtime_source="runtime/_print.c"
    ),
    "_uint64_to_str": GroundedFunction(
        "_uint64_to_str", ("uint64",), "str", runtime_source="runtime/_print.c"
    ),
    "_float32_to_str": GroundedFunction(
        "_float32_to_str", ("float32",), "str", runtime_source="runtime/_print.c"
    ),
    "_float64_to_str": GroundedFunction(
        "_float64_to_str", ("float64",), "str", runtime_source="runtime/_print.c"
    ),
    "_bool_to_str": GroundedFunction(
        "_bool_to_str", ("bool",), "str", runtime_source="runtime/_print.c"
    ),
}

MODULE_FUNCTIONS: dict[str, dict[str, GroundedFunction]] = {
    "print": {
        "_print": GroundedFunction(
            "_print",
            ("str",),
            "NoneType",
            runtime_source="runtime/_print.c",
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
        return None

    def is_function(self, name: str) -> bool:
        return self.function(name) is not None

    def primitive_method(self, type_name: str, method_name: str) -> str | None | bool:
        primitive = PRIMITIVE_TYPES.get(type_name)
        if primitive is None:
            return False
        target = primitive.methods.get(method_name, False)
        return None if target == "" else target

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
    return tuple(funcs)


def runtime_sources() -> tuple[str, ...]:
    return tuple(sorted({func.runtime_source for func in all_grounded_functions()}))


def primitive_methods() -> dict[str, dict[str, str | None]]:
    return {
        name: {method: target or None for method, target in primitive.methods.items()}
        for name, primitive in PRIMITIVE_TYPES.items()
    }
