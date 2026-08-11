"""HIR 跨阶段稳定 metadata 模型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from cyc.hir._nodes_declarations import HirClass, HirFunction
    from cyc.hir._nodes_expressions import HirCall, HirExpression
    from cyc.hir._nodes_module import HirModule, HirResolvedImport
    from cyc.hir._nodes_types import HirType, HirVariantType
    from typeflow.cy_bridge import CyTypeFlowReturnBootstrapResult

__all__: list[str] = [
    "HirImportMetadata",
    "HirModuleMetadata",
    "HirProvenance",
    "HirResolvedCallMetadata",
    "HirRuntimeDispatchMetadata",
    "HirTypeObjectConstructorCase",
    "HirVariantMethodCase",
]


@dataclass(slots=True)
class HirProvenance:
    """声明的来源、源码顺序与 import/builtin 身份。"""

    origin_module_name: str | None = None
    module_order: int | None = None
    class_member_order: int | None = None
    builtin_module: str | None = None
    imported_dependency: bool = False


@dataclass(slots=True)
class HirImportMetadata:
    """单条 import 在解析阶段产出的模块与名称绑定。"""

    resolved_modules: tuple[HirModule, ...] = ()
    resolved_imports: tuple[HirResolvedImport, ...] = ()


@dataclass(slots=True)
class HirModuleMetadata:
    """模块图与可选 TypeFlow bridge 的跨阶段结果。"""

    resolved_import_modules: tuple[HirModule, ...] = ()
    typeflow_report_modules: tuple[HirModule, ...] = ()
    typeflow_return_bootstrap_result: CyTypeFlowReturnBootstrapResult | None = field(
        default=None,
        repr=False,
    )


@dataclass(slots=True)
class HirResolvedCallMetadata:
    """表达式在语义阶段解析出的替代调用。"""

    fallback: HirCall | None = None


@dataclass(frozen=True, slots=True)
class HirVariantMethodCase:
    """variant method dispatch 的一个已解析 tag/method 分支。"""

    member_index: int
    member_type: HirType
    method: HirFunction


@dataclass(frozen=True, slots=True)
class HirTypeObjectConstructorCase:
    """运行时 type-object constructor 的一个已解析分支。"""

    class_definition: HirClass
    constructor: HirFunction | None
    arguments: tuple[HirExpression, ...]
    keyword_arguments: dict[str, HirExpression]
    result_index: int
    result_variant_type: HirVariantType
    actual_type: HirType | None = None
    type_object_index: int | None = None


@dataclass(slots=True)
class HirRuntimeDispatchMetadata:
    """调用表达式供 MIR 消费的运行时 dispatch 结果。"""

    variant_method_cases: tuple[HirVariantMethodCase, ...] = ()
    class_static_method_call: bool = False
    type_object_static_method_cases: tuple[tuple[HirType, HirFunction], ...] = ()
    type_object_static_requirement: HirFunction | None = None
    type_object_static_target_name: str | None = None
    type_object_static_witness_table_symbol: str | None = None
    cref_method_receiver: HirExpression | None = None
    interface_type_object_constructor_cases: tuple[
        HirTypeObjectConstructorCase, ...
    ] = ()
    variant_type_object_constructor_cases: tuple[HirTypeObjectConstructorCase, ...] = ()
    type_object_constructor_target_name: str | None = None
    type_object_constructor_table_symbol: str | None = None
    type_object_constructor_result_kind: Literal["owned"] | None = None
