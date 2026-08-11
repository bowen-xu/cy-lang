"""HIR 跨阶段稳定 metadata 模型。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol

from cyc.hir.provenance import HirProvenance
from cyc.hir.type_nodes import HirNode, HirType, HirVariantType

__all__: list[str] = [
    "HirImportMetadata",
    "HirLoopDispatchMetadata",
    "HirMembershipDispatchMetadata",
    "HirModuleMetadata",
    "HirProvenance",
    "HirRaiseMetadata",
    "HirResolvedCallMetadata",
    "HirRuntimeDispatchMetadata",
    "HirTypeObjectConstructorCase",
    "HirVariantMethodCase",
    "TypeFlowReturnBootstrapDecisionView",
    "TypeFlowReturnBootstrapResultView",
]


class TypeFlowReturnBootstrapDecisionView(Protocol):
    """HIR 模块记录 TypeFlow 决策所需的最小只读契约。"""

    @property
    def label(self) -> str:
        """返回决策的稳定标签。"""

        ...


class TypeFlowReturnBootstrapResultView(Protocol):
    """HIR 模块跨阶段保留 TypeFlow 结果所需的只读契约。"""

    @property
    def decisions(self) -> Sequence[TypeFlowReturnBootstrapDecisionView]:
        """返回逐函数的 bootstrap 决策。"""

        ...

    @property
    def failed_count(self) -> int:
        """返回失败决策数量。"""

        ...

    def counts(self) -> dict[str, int]:
        """按决策状态统计数量。"""

        ...


@dataclass(slots=True)
class HirImportMetadata[ModuleT: HirNode, ResolvedImportT]:
    """单条 import 在解析阶段产出的模块与名称绑定。"""

    resolved_modules: tuple[ModuleT, ...] = ()
    resolved_imports: tuple[ResolvedImportT, ...] = ()


@dataclass(slots=True)
class HirModuleMetadata[ModuleT: HirNode]:
    """模块图与可选 TypeFlow bridge 的跨阶段结果。"""

    resolved_import_modules: tuple[ModuleT, ...] = ()
    typeflow_report_modules: tuple[ModuleT, ...] = ()
    typeflow_return_bootstrap_result: TypeFlowReturnBootstrapResultView | None = field(
        default=None,
        repr=False,
    )


@dataclass(slots=True)
class HirResolvedCallMetadata[CallT: HirNode]:
    """表达式在语义阶段解析出的替代调用。"""

    fallback: CallT | None = None


@dataclass(slots=True)
class HirRaiseMetadata:
    """raise 语句在语义阶段解析出的异常值形态。"""

    is_exception_record: bool = False
    object_class_name: str | None = None
    object_mode: Literal["ref", "cref", "value"] | None = None


@dataclass(slots=True)
class HirLoopDispatchMetadata[
    FunctionT: HirNode,
    ExpressionT: HirNode,
]:
    """for 循环在语义阶段解析出的协议 dispatch 结果。"""

    sequence_len_function: FunctionT | None = None
    sequence_getitem_function: FunctionT | None = None
    iterator_iter_function: FunctionT | None = None
    iterator_next_function: FunctionT | None = None
    cref_receiver: ExpressionT | None = None


@dataclass(slots=True)
class HirMembershipDispatchMetadata[
    FunctionT: HirNode,
    ExpressionT: HirNode,
]:
    """成员运算在语义阶段解析出的序列协议 dispatch 结果。"""

    sequence_len_function: FunctionT | None = None
    sequence_getitem_function: FunctionT | None = None
    cref_receiver: ExpressionT | None = None


@dataclass(frozen=True, slots=True)
class HirVariantMethodCase[FunctionT: HirNode]:
    """variant method dispatch 的一个已解析 tag/method 分支。"""

    member_index: int
    member_type: HirType
    method: FunctionT


@dataclass(frozen=True, slots=True)
class HirTypeObjectConstructorCase[
    DefinitionT: HirNode,
    FunctionT: HirNode,
    ExpressionT: HirNode,
]:
    """运行时 type-object constructor 的一个已解析分支。"""

    class_definition: DefinitionT
    constructor: FunctionT | None
    arguments: tuple[ExpressionT, ...]
    keyword_arguments: dict[str, ExpressionT]
    result_index: int
    result_variant_type: HirVariantType
    actual_type: HirType | None = None
    type_object_index: int | None = None


@dataclass(slots=True)
class HirRuntimeDispatchMetadata[
    FunctionT: HirNode,
    DefinitionT: HirNode,
    ExpressionT: HirNode,
]:
    """调用表达式供 MIR 消费的运行时 dispatch 结果。"""

    variant_method_cases: tuple[HirVariantMethodCase[FunctionT], ...] = ()
    class_static_method_call: bool = False
    type_object_static_method_cases: tuple[tuple[HirType, FunctionT], ...] = ()
    type_object_static_requirement: FunctionT | None = None
    type_object_static_target_name: str | None = None
    type_object_static_witness_table_symbol: str | None = None
    cref_method_receiver: ExpressionT | None = None
    interface_type_object_constructor_cases: tuple[
        HirTypeObjectConstructorCase[DefinitionT, FunctionT, ExpressionT], ...
    ] = ()
    variant_type_object_constructor_cases: tuple[
        HirTypeObjectConstructorCase[DefinitionT, FunctionT, ExpressionT], ...
    ] = ()
    type_object_constructor_target_name: str | None = None
    type_object_constructor_table_symbol: str | None = None
    type_object_constructor_result_kind: Literal["owned"] | None = None
