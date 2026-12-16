"""Runtime container type origin analysis across external function dependencies."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirCrefType,
    HirFunction,
    HirFuncType,
    HirModule,
    HirNode,
    HirRefType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVrefType,
)
from cyc.hir.type_identity import std_class_template_name
from cyc.hir.type_normalization import is_variant_family_type

__all__: list[str] = [
    "ExternalDependencyTypeHost",
    "collect_external_dependency_value_type_origins",
]


class ExternalDependencyTypeHost(Protocol):
    """Minimal lowering capabilities required for external dependency type origin analysis."""

    _canonical_type: Callable[[HirType | None], HirType | None]
    _should_externalize_imported_dependency: Callable[[HirNode], bool]


_BUILTIN_VALUE_TYPE_NAMES: frozenset[str] = frozenset(
    {
        "int8",
        "int16",
        "int32",
        "int64",
        "uint8",
        "uint16",
        "uint32",
        "uint64",
        "float32",
        "float64",
        "bool",
        "str",
        "None",
        "NoneType",
        "ExceptionRecord",
        "slice",
    }
)


def collect_external_dependency_value_type_origins(
    host: ExternalDependencyTypeHost,
    hir_module: HirModule,
) -> dict[str, str]:
    """Collect origin modules for unresolved types inside runtime containers of external functions."""

    origins: dict[str, str] = {}
    classes: dict[str, HirClass] = {
        decl.name: decl
        for decl in hir_module.declarations
        if isinstance(decl, HirClass)
    }

    def collect_type(
        typ: HirType | None,
        *,
        origin_module: str | None,
        in_runtime_container: bool = False,
        seen_classes: frozenset[str] = frozenset(),
    ) -> None:
        # Cross-responsibility host contract.
        typ = host._canonical_type(typ)  # pyright: ignore[reportPrivateUsage]
        if typ is None or origin_module is None:
            return
        if isinstance(typ, HirUnresolvedType):
            cls = classes.get(typ.name)
            if (
                cls is not None
                and cls.is_generic_class_instance
                and cls.generic_type_args
                and std_class_template_name(cls) in {"list", "dict", "set"}
                and cls.name not in seen_classes
            ):
                next_seen = seen_classes | {cls.name}
                for type_arg in cls.generic_type_args:
                    collect_type(
                        type_arg,
                        origin_module=origin_module,
                        in_runtime_container=True,
                        seen_classes=next_seen,
                    )
                return
            if (
                in_runtime_container
                and typ.name not in _BUILTIN_VALUE_TYPE_NAMES
                and "." not in typ.name
            ):
                _ = origins.setdefault(typ.name, origin_module)
            return
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType)):
            collect_type(
                typ.inner,
                origin_module=origin_module,
                in_runtime_container=in_runtime_container,
                seen_classes=seen_classes,
            )
            return
        if isinstance(typ, HirArrayType):
            collect_type(
                typ.inner,
                origin_module=origin_module,
                in_runtime_container=in_runtime_container,
                seen_classes=seen_classes,
            )
            return
        if isinstance(typ, HirTupleType):
            for element in typ.elements:
                collect_type(
                    element,
                    origin_module=origin_module,
                    in_runtime_container=in_runtime_container,
                    seen_classes=seen_classes,
                )
            return
        if is_variant_family_type(typ):
            for member in typ.members:
                collect_type(
                    member,
                    origin_module=origin_module,
                    in_runtime_container=in_runtime_container,
                    seen_classes=seen_classes,
                )
            return
        if isinstance(typ, HirFuncType):
            collect_type(
                typ.return_type,
                origin_module=origin_module,
                in_runtime_container=in_runtime_container,
                seen_classes=seen_classes,
            )
            for param in typ.params:
                collect_type(
                    param,
                    origin_module=origin_module,
                    in_runtime_container=in_runtime_container,
                    seen_classes=seen_classes,
                )

    for decl in hir_module.declarations:
        if not isinstance(decl, HirFunction):
            continue
        # Cross-responsibility host contract.
        _ = host._should_externalize_imported_dependency  # pyright: ignore[reportPrivateUsage]
        should_externalize = _(decl)
        if not should_externalize:
            continue
        origin_module = decl.provenance.origin_module_name
        collect_type(
            decl.return_type or decl.return_constraint_type or decl.surface_return_type,
            origin_module=origin_module,
        )
        for param in decl.params or []:
            collect_type(
                param.type_annotation or param.resolved_type,
                origin_module=origin_module,
            )
    return origins
