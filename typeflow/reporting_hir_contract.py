"""Semantic HIR contracts consumed by the TypeFlow reporting adapters."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol, cast

from typeflow.classes import ClassDef, InterfaceDef
from typeflow.functions import FunctionParam, ModuleDef
from typeflow.model import Stmt

__all__ = [
    "HIRAdapterContract",
    "HIRAnnotationTargetContract",
    "HIRClassContract",
    "HIRFunctionContract",
    "HIRIfContract",
    "HIRLoopContract",
    "HIRMatchCaseContract",
    "HIRMatchContract",
    "HIRMetadataContract",
    "HIRModuleContract",
    "HIRProvenanceContract",
    "HIRResolvedValueContract",
    "HIRReturnContract",
    "HIRTryContract",
    "HIRVarDeclContract",
    "has_resolved_type",
]


class HIRProvenanceContract(Protocol):
    """描述 HIR 节点的来源顺序元数据。"""

    module_order: int | None
    class_member_order: int | None


class HIRMetadataContract(Protocol):
    """描述 HIR 模块提供给 TypeFlow 的元数据。"""

    typeflow_report_modules: tuple[object, ...]


class HIRModuleContract(Protocol):
    """描述 reporting 所需的 HIR 模块字段。"""

    name: str
    declarations: Iterable[object]
    body: Iterable[object]
    module_metadata: HIRMetadataContract


class HIRFunctionContract(Protocol):
    """描述 reporting 所需的 HIR 函数字段。"""

    name: str
    source_name: str
    body: Iterable[object]
    params: Iterable[object]
    captured_vars: Iterable[object]
    is_interface_abi: bool
    is_ellipsis_body: bool
    provenance: HIRProvenanceContract


class HIRClassContract(Protocol):
    """描述 reporting 所需的 HIR 类字段。"""

    name: str
    members: Iterable[object]
    provenance: HIRProvenanceContract
    is_generic_class_instance: bool


class HIRReturnContract(Protocol):
    """描述 HIR 返回语句的值字段。"""

    value: object | None


class HIRResolvedValueContract(Protocol):
    """描述可携带 resolved type 的 HIR 表达式。"""

    resolved_type: object | None


class HIRIfContract(Protocol):
    """描述 HIR 条件语句的分支体。"""

    then_body: Iterable[object]
    elif_clauses: Iterable[tuple[object, Iterable[object]]]
    else_body: Iterable[object] | None


class HIRLoopContract(Protocol):
    """描述 HIR 循环语句的循环体。"""

    body: Iterable[object]


class HIRMatchContract(Protocol):
    """描述 HIR match 语句的 case 集合。"""

    cases: Iterable[object]


class HIRMatchCaseContract(Protocol):
    """描述 HIR match case 的语句体。"""

    body: Iterable[object]


class HIRTryContract(Protocol):
    """描述 HIR try 语句的 body、except 和 finally。"""

    body: Iterable[object]
    except_clauses: Iterable[tuple[str, str | None, Iterable[object]]]
    finally_body: Iterable[object]


class HIRVarDeclContract(Protocol):
    """描述 HIR 局部变量声明的筛选字段。"""

    type_annotation: object | None
    initializer: object | None


class HIRAdapterContract(Protocol):
    """描述 reporting 调用的 HIR 到 TypeFlow 适配能力。"""

    def adapt_param(self, node: object) -> FunctionParam:
        """将 HIR 参数转换为 TypeFlow 参数。"""
        ...

    def adapt_stmts(self, nodes: Iterable[object]) -> list[Stmt]:
        """将 HIR 语句转换为 TypeFlow 语句。"""
        ...

    def adapt_module(self, node: object) -> ModuleDef:
        """将 HIR 模块转换为 TypeFlow 模块。"""
        ...

    def adapt_classes(self, node: object) -> Iterable[ClassDef]:
        """返回模块中的 TypeFlow 类定义。"""
        ...

    def adapt_protocols(self, node: object) -> Iterable[InterfaceDef]:
        """返回模块中的 TypeFlow 协议定义。"""
        ...


class HIRAnnotationTargetContract(Protocol):
    """描述 TypeFlow enforcement 允许写回的 HIR 注解字段。"""

    resolved_type: object | None
    return_type: object | None
    type_annotation: object | None


def has_resolved_type(value: object | None) -> bool:
    """判断外部 HIR 表达式是否提供非空 resolved type。"""
    if value is None:
        return False
    try:
        return cast(HIRResolvedValueContract, value).resolved_type is not None
    except AttributeError:
        return False
