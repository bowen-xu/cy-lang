"""外部函数依赖中的运行时容器类型来源分析。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from cyc.hir.nodes import (
    HirArrayType,
    HirCrefType,
    HirDictType,
    HirFunction,
    HirFuncType,
    HirListType,
    HirModule,
    HirNode,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVrefType,
)
from cyc.hir.type_normalization import is_variant_family_type

__all__: list[str] = [
    "ExternalDependencyTypeHost",
    "collect_external_dependency_value_type_origins",
]


class ExternalDependencyTypeHost(Protocol):
    """外部依赖类型来源分析所需的最小 lowering 能力。"""

    _canonical_type: Callable[[HirType | None], HirType | None]
    _should_externalize_imported_dependency: Callable[[HirNode], bool]


def collect_external_dependency_value_type_origins(
    host: ExternalDependencyTypeHost,
    hir_module: HirModule,
) -> dict[str, str]:
    """收集外部函数运行时容器中未解析类型的来源模块。"""

    origins: dict[str, str] = {}

    def collect_type(
        typ: HirType | None,
        *,
        origin_module: str | None,
        in_runtime_container: bool = False,
    ) -> None:
        # 跨职责 host contract。
        typ = host._canonical_type(typ)  # pyright: ignore[reportPrivateUsage]
        if typ is None or origin_module is None:
            return
        if isinstance(typ, HirUnresolvedType):
            if (
                in_runtime_container
                and typ.name
                not in {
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
                and "." not in typ.name
            ):
                _ = origins.setdefault(typ.name, origin_module)
            return
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType)):
            collect_type(
                typ.inner,
                origin_module=origin_module,
                in_runtime_container=in_runtime_container,
            )
            return
        if isinstance(typ, HirArrayType):
            collect_type(
                typ.inner,
                origin_module=origin_module,
                in_runtime_container=in_runtime_container,
            )
            return
        if isinstance(typ, (HirListType, HirSetType)):
            collect_type(
                typ.inner,
                origin_module=origin_module,
                in_runtime_container=True,
            )
            return
        if isinstance(typ, HirDictType):
            collect_type(
                typ.key,
                origin_module=origin_module,
                in_runtime_container=True,
            )
            collect_type(
                typ.value,
                origin_module=origin_module,
                in_runtime_container=True,
            )
            return
        if isinstance(typ, HirTupleType):
            for element in typ.elements:
                collect_type(
                    element,
                    origin_module=origin_module,
                    in_runtime_container=in_runtime_container,
                )
            return
        if is_variant_family_type(typ):
            for member in typ.members:
                collect_type(
                    member,
                    origin_module=origin_module,
                    in_runtime_container=in_runtime_container,
                )
            return
        if isinstance(typ, HirFuncType):
            collect_type(
                typ.return_type,
                origin_module=origin_module,
                in_runtime_container=in_runtime_container,
            )
            for param in typ.params:
                collect_type(
                    param,
                    origin_module=origin_module,
                    in_runtime_container=in_runtime_container,
                )

    for decl in hir_module.declarations:
        if not isinstance(decl, HirFunction):
            continue
        # 跨职责 host contract。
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
