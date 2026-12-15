"""Grounded symbols and primitive native support bindings.

Reading guide: grounding is the registry layer between Cy semantic operations
and native/LLVM symbols. HIR type inference asks it for primitive method types;
MIR lowering emits calls to its targets; LLVM codegen either declares runtime
support functions or emits inline primitive bodies. Generated primitive tables
come from ``generate_basictype_ops.py``.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from .grounded import GroundedFunction, GroundedFunctionKind, InlinePolicy
from .primitive_types import PRIMITIVE_TYPES

__all__: list[str] = [
    "GLOBAL_FUNCTIONS",
    "MODULE_FUNCTIONS",
    "GroundingSpace",
    "all_grounded_functions",
    "all_primitive_functions",
    "grounding_for_module",
    "primitive_methods",
    "requires_runtime_support_source",
    "support_sources",
]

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

# Module-scoped support functions are visible only to their builtin module
# wrappers, e.g. builtins/print.cy can call _print but user modules cannot.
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
    "std": {
        "_std_trap": GroundedFunction(
            "_std_trap",
            (),
            "NoneType",
            c_symbol="cy_panic_null_ref",
            support_source="support/vref.cpp",
        ),
        "_std_memcpy": GroundedFunction(
            "_std_memcpy",
            ("uref", "uref", "int64"),
            "uref",
            c_symbol="memcpy",
        ),
        "_std_memcmp": GroundedFunction(
            "_std_memcmp",
            ("uref", "uref", "int64"),
            "int32",
            c_symbol="memcmp",
        ),
    },
}

_BASE_SUPPORT_SOURCES = {
    "support/basic_types.hpp",
    "support/list.hpp",
    "support/list.cpp",
    "support/hash_table.hpp",
    "support/hash_table.cpp",
    "support/memory.hpp",
    "support/memory.cpp",
    "support/vref.hpp",
    "support/vref.cpp",
    "support/eh.cpp",
}


def _collect_primitive_functions() -> tuple[GroundedFunction, ...]:
    funcs: list[GroundedFunction] = []
    for primitive in PRIMITIVE_TYPES.values():
        for overloads in primitive.methods.values():
            funcs.extend(overloads)
    return tuple(funcs)


_PRIMITIVE_FUNCTIONS = _collect_primitive_functions()
_PRIMITIVE_FUNCTION_BY_NAME: dict[str, GroundedFunction] = {}
for _func in _PRIMITIVE_FUNCTIONS:
    _ = _PRIMITIVE_FUNCTION_BY_NAME.setdefault(_func.name, _func)
    _ = _PRIMITIVE_FUNCTION_BY_NAME.setdefault(_func.c_symbol or _func.name, _func)

_PRIMITIVE_METHOD_BY_SIGNATURE: dict[tuple[str, str, tuple[str, ...]], GroundedFunction] = {}
_PRIMITIVE_SINGLE_METHOD: dict[tuple[str, str], GroundedFunction] = {}
for _type_name, _primitive in PRIMITIVE_TYPES.items():
    for _method_name, _overloads in _primitive.methods.items():
        if len(_overloads) == 1:
            _PRIMITIVE_SINGLE_METHOD[(_type_name, _method_name)] = _overloads[0]
        for _func in _overloads:
            _PRIMITIVE_METHOD_BY_SIGNATURE[(_type_name, _method_name, _func.params)] = _func


def _collect_all_grounded_functions() -> tuple[GroundedFunction, ...]:
    funcs = list(GLOBAL_FUNCTIONS.values())
    for module_funcs in MODULE_FUNCTIONS.values():
        funcs.extend(module_funcs.values())
    funcs.extend(_PRIMITIVE_FUNCTIONS)
    seen: set[str] = set()
    unique: list[GroundedFunction] = []
    for func in funcs:
        key = func.c_symbol or func.name
        if key in seen:
            continue
        seen.add(key)
        unique.append(func)
    return tuple(unique)


_ALL_GROUNDED_FUNCTIONS = _collect_all_grounded_functions()
_PRIMITIVE_METHODS: Mapping[str, Mapping[str, str | None]] = MappingProxyType(
    {
        name: MappingProxyType(
            {
                method: (
                    overloads[0].c_symbol or overloads[0].name
                    if len(overloads) == 1
                    else None
                )
                for method, overloads in primitive.methods.items()
            }
        )
        for name, primitive in PRIMITIVE_TYPES.items()
    }
)


class GroundingSpace:
    """Look up grounded functions and primitive methods by module visibility."""

    def __init__(
        self,
        module_name: str | None = None,
        *,
        visible_builtin_module: str | None = None,
    ) -> None:
        self.module_name: str | None = module_name
        self.visible_builtin_module: str | None = visible_builtin_module

    def function(self, name: str) -> GroundedFunction | None:
        """Resolve a grounded function within the current module's visibility scope."""

        if name in GLOBAL_FUNCTIONS:
            return GLOBAL_FUNCTIONS[name]
        for module_name in self._visible_module_names():
            funcs = MODULE_FUNCTIONS.get(module_name, {})
            if name in funcs:
                return funcs[name]
        return _PRIMITIVE_FUNCTION_BY_NAME.get(name)

    def is_function(self, name: str) -> bool:
        """Check whether a name resolves to a callable grounded function."""

        return self.function(name) is not None

    def primitive_method(self, type_name: str, method_name: str) -> str | None | bool:
        """Return the C symbol of a primitive method, or report an unknown type or method."""

        target = self.primitive_method_function(type_name, method_name)
        if isinstance(target, GroundedFunction):
            return target.c_symbol or target.name
        return target

    def primitive_method_function(
        self,
        type_name: str,
        method_name: str,
        arg_types: tuple[str, ...] = (),
    ) -> GroundedFunction | None | bool:
        """Resolve full grounded metadata for a primitive method by parameter types."""

        primitive = PRIMITIVE_TYPES.get(type_name)
        if primitive is None:
            return False
        method_key = (type_name, method_name)
        if method_name not in primitive.methods:
            return False
        expected = (type_name, *arg_types)
        target = _PRIMITIVE_METHOD_BY_SIGNATURE.get((type_name, method_name, expected))
        if target is not None:
            return target
        if not arg_types:
            return _PRIMITIVE_SINGLE_METHOD.get(method_key)
        return None

    def visible_function_names(self) -> frozenset[str]:
        """Return the grounded function names directly referenceable from the current module."""

        names = set(GLOBAL_FUNCTIONS)
        for module_name in self._visible_module_names():
            names.update(MODULE_FUNCTIONS.get(module_name, {}))
        return frozenset(names)

    def _visible_module_names(self) -> tuple[str, ...]:
        if self.visible_builtin_module is not None:
            return (self.visible_builtin_module,)
        if not self.module_name:
            return ()
        return (self.module_name,)


def grounding_for_module(
    module_name: str | None,
    *,
    visible_builtin_module: str | None = None,
) -> GroundingSpace:
    """Create a grounding facade bound to the specified module visibility scope."""

    return GroundingSpace(
        module_name,
        visible_builtin_module=visible_builtin_module,
    )


def all_grounded_functions() -> tuple[GroundedFunction, ...]:
    """Return all deduplicated global, module, and primitive grounded functions."""

    return _ALL_GROUNDED_FUNCTIONS


def all_primitive_functions() -> tuple[GroundedFunction, ...]:
    """Return all grounded functions in the primitive registry."""

    return _PRIMITIVE_FUNCTIONS


def requires_runtime_support_source(func: GroundedFunction) -> bool:
    """Check whether a grounded function requires linking a runtime support source."""

    if not func.support_source:
        return False
    return not (
        func.kind == GroundedFunctionKind.INLINE_PRIMITIVE
        and func.inline_policy == InlinePolicy.ALWAYS
    )


def _collect_support_sources() -> tuple[str, ...]:
    sources = {
        func.support_source
        for func in _ALL_GROUNDED_FUNCTIONS
        if requires_runtime_support_source(func)
    }
    sources.update(_BASE_SUPPORT_SOURCES)
    return tuple(sorted(sources))


_SUPPORT_SOURCES = _collect_support_sources()


def support_sources() -> tuple[str, ...]:
    """Return the stable set of support source paths required by the current registry."""

    return _SUPPORT_SOURCES


def primitive_methods() -> Mapping[str, Mapping[str, str | None]]:
    """Return a read-only mapping from primitive types to method symbols."""

    return _PRIMITIVE_METHODS
