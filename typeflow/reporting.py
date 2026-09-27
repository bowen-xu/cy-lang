"""Report-mode helpers for comparing semantic HIR with TypeFlow."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from typeflow.classes import ClassDef, InterfaceDef
from typeflow.differential import (
    DifferentialCategory,
    DifferentialEntry,
    DifferentialReport,
    TypeRelation,
)
from typeflow.engine import TypeFlowResult


@dataclass(frozen=True)
class SemanticHIRFunctionReport:
    """保存一个语义 HIR 函数与 TypeFlow 结果的差异报告。"""

    label: str
    current_node: object
    typeflow_result: TypeFlowResult
    entry: DifferentialEntry


@dataclass(frozen=True)
class SemanticHIRAnnotationSuggestion:
    """描述一个可选的语义 HIR 返回类型注解建议。"""

    label: str
    target_node: object
    target_attribute: str
    current_type: str
    typeflow_type: str
    category: DifferentialCategory
    action: str
    reason: str

    @property
    def should_apply(self) -> bool:
        """判断建议是否允许写回 TypeFlow 推导类型。"""

        return self.action == "write_typeflow_type"


@dataclass(frozen=True)
class SemanticHIREnforcementDecision:
    """记录一条返回类型建议的门禁决策。"""

    label: str
    target_node: object
    target_attribute: str
    current_type: str
    typeflow_type: str
    category: DifferentialCategory
    suggestion_action: str
    enforcement_status: str
    reason: str

    @property
    def is_violation(self) -> bool:
        """判断当前决策是否仍违反返回类型门禁。"""

        return self.enforcement_status != "accepted"

    @property
    def can_apply(self) -> bool:
        """判断当前决策是否可通过受控写回修复。"""

        return self.enforcement_status == "pending_write"


@dataclass(frozen=True)
class SemanticHIREnforcementPlan:
    """汇总一批返回类型建议的门禁决策。"""

    decisions: tuple[SemanticHIREnforcementDecision, ...]

    @property
    def violation_count(self) -> int:
        """返回未接受决策的数量。"""

        return sum(1 for decision in self.decisions if decision.is_violation)

    @property
    def pending_write_count(self) -> int:
        """返回等待受控写回的决策数量。"""

        return sum(
            1 for decision in self.decisions if decision.enforcement_status == "pending_write"
        )

    @property
    def accepted_count(self) -> int:
        """返回已接受决策的数量。"""

        return sum(1 for decision in self.decisions if decision.enforcement_status == "accepted")

    def counts(self) -> dict[str, int]:
        """按门禁状态统计决策数量。"""

        result: dict[str, int] = {}
        for decision in self.decisions:
            result[decision.enforcement_status] = result.get(decision.enforcement_status, 0) + 1
        return result


@dataclass(frozen=True)
class SemanticHIRBatchFailure:
    """记录一条 TypeFlow 批量分析失败。"""

    label: str
    error_type: str
    message: str


@dataclass(frozen=True)
class SemanticHIRBatchReport:
    """汇总一批语义 HIR 函数的差异结果和失败项。"""

    reports: tuple[SemanticHIRFunctionReport, ...]
    failures: tuple[SemanticHIRBatchFailure, ...] = ()

    @property
    def differential_report(self) -> DifferentialReport:
        """返回由批量结果组成的差异报告。"""

        return DifferentialReport(tuple(report.entry for report in self.reports))

    def counts(self) -> dict[DifferentialCategory, int]:
        """按差异类别统计报告结果。"""

        return self.differential_report.counts()

    def by_category(self, category: DifferentialCategory) -> tuple[SemanticHIRFunctionReport, ...]:
        """返回指定差异类别的函数报告。"""

        return tuple(report for report in self.reports if report.entry.result.category == category)

    @property
    def ok_count(self) -> int:
        """返回成功生成报告的函数数量。"""

        return len(self.reports)

    @property
    def failure_count(self) -> int:
        """返回批量分析失败数量。"""

        return len(self.failures)


class _SemanticHIRTypeRelation(TypeRelation):
    def __init__(self, classes: Iterable[ClassDef], interfaces: Iterable[InterfaceDef]) -> None:
        class_by_qualified_name = {
            self._qualified_class_name(class_def): class_def for class_def in classes
        }
        interface_by_qualified_name = {
            self._qualified_interface_name(interface): interface for interface in interfaces
        }
        self._classes = tuple(class_by_qualified_name.values())
        self._interfaces = tuple(interface_by_qualified_name.values())
        self._class_by_qualified_name = {
            self._qualified_class_name(class_def): class_def for class_def in self._classes
        }
        self._class_by_short_name = _unique_by_short_name(
            self._classes,
            key=lambda class_def: class_def.name,
        )
        self._interface_by_qualified_name = {
            self._qualified_interface_name(interface): interface for interface in self._interfaces
        }
        self._interface_by_short_name = _unique_by_short_name(
            self._interfaces,
            key=lambda interface: interface.name,
        )

    def class_is_subtype(self, actual_name: str, expected_name: str) -> bool:
        if self._same_class_name(actual_name, expected_name):
            return True
        actual = self._lookup_class(actual_name)
        if actual is None:
            return False
        if any(
            self._same_class_name(self._qualified_class_name(base), expected_name)
            for base in self._class_mro(actual)
        ):
            return True
        expected_interface = self._lookup_interface(expected_name)
        if expected_interface is not None:
            return self._class_satisfies_interface(actual, expected_interface)
        expected_class = self._lookup_class(expected_name)
        if expected_class is not None and self._is_soft_interface_class(expected_class):
            return self._class_satisfies_soft_interface(actual, expected_class)
        return False

    def _qualified_class_name(self, class_def: ClassDef) -> str:
        if class_def.module is None or "." in class_def.name:
            return class_def.name
        return f"{class_def.module}.{class_def.name}"

    def _qualified_interface_name(self, interface: InterfaceDef) -> str:
        if interface.module is None or "." in interface.name:
            return interface.name
        return f"{interface.module}.{interface.name}"

    def _lookup_class(self, name: str) -> ClassDef | None:
        direct = self._class_by_qualified_name.get(name)
        if direct is not None:
            return direct
        return self._class_by_short_name.get(_short_type_name(name))

    def _lookup_interface(self, name: str) -> InterfaceDef | None:
        direct = self._interface_by_qualified_name.get(name)
        if direct is not None:
            return direct
        return self._interface_by_short_name.get(_short_type_name(name))

    def _same_class_name(self, actual_name: str, expected_name: str) -> bool:
        if actual_name == expected_name or _short_type_name(actual_name) == _short_type_name(
            expected_name
        ):
            actual = self._lookup_class(actual_name)
            expected = self._lookup_class(expected_name)
            if actual is not None and expected is not None:
                return actual is expected
            if actual_name == expected_name:
                return True
            return ("." in actual_name) != ("." in expected_name)
        return False

    def _class_mro(self, class_def: ClassDef, stack: tuple[str, ...] = ()) -> tuple[ClassDef, ...]:
        class_name = self._qualified_class_name(class_def)
        if class_name in stack:
            return (class_def,)
        result = [class_def]
        for base_name in class_def.bases:
            base = self._lookup_class(base_name)
            if base is not None:
                result.extend(self._class_mro(base, (*stack, class_name)))
        deduped: list[ClassDef] = []
        seen: set[str] = set()
        for item in result:
            key = self._qualified_class_name(item)
            if key in seen:
                continue
            deduped.append(item)
            seen.add(key)
        return tuple(deduped)

    def _interface_mro(
        self, interface: InterfaceDef, stack: tuple[str, ...] = ()
    ) -> tuple[InterfaceDef, ...]:
        interface_name = self._qualified_interface_name(interface)
        if interface_name in stack:
            return (interface,)
        result = [interface]
        for base_name in interface.bases:
            base = self._lookup_interface(base_name)
            if base is not None:
                result.extend(self._interface_mro(base, (*stack, interface_name)))
        deduped: list[InterfaceDef] = []
        seen: set[str] = set()
        for item in result:
            key = self._qualified_interface_name(item)
            if key in seen:
                continue
            deduped.append(item)
            seen.add(key)
        return tuple(deduped)

    def _interface_methods(self, interface: InterfaceDef) -> tuple[str, ...]:
        methods: list[str] = []
        seen: set[str] = set()
        for item in reversed(self._interface_mro(interface)):
            for method in item.methods:
                if method.name in seen:
                    continue
                methods.append(method.name)
                seen.add(method.name)
        return tuple(methods)

    def _soft_interface_methods(self, class_def: ClassDef) -> tuple[str, ...]:
        methods: list[str] = []
        seen: set[str] = set()
        for item in reversed(self._class_mro(class_def)):
            for method in item.methods:
                if not method.external or method.name.startswith("__") or method.name in seen:
                    continue
                methods.append(method.name)
                seen.add(method.name)
        return tuple(methods)

    def _is_soft_interface_class(self, class_def: ClassDef) -> bool:
        if class_def.fields:
            return False
        return any(
            method.external and not method.name.startswith("__") for method in class_def.methods
        )

    def _class_method_names(self, class_def: ClassDef) -> set[str]:
        return {
            method.name
            for item in self._class_mro(class_def)
            for method in item.methods
            if not method.external
        }

    def _class_satisfies_interface(self, class_def: ClassDef, interface: InterfaceDef) -> bool:
        class_methods = self._class_method_names(class_def)
        return all(method in class_methods for method in self._interface_methods(interface))

    def _class_satisfies_soft_interface(
        self, class_def: ClassDef, interface_class: ClassDef
    ) -> bool:
        if self._same_class_name(
            self._qualified_class_name(class_def), self._qualified_class_name(interface_class)
        ):
            return False
        class_methods = self._class_method_names(class_def)
        return all(
            method in class_methods for method in self._soft_interface_methods(interface_class)
        )


from .reporting_enforcement import (
    apply_semantic_hir_annotation_suggestions,
    apply_semantic_hir_enforcement_plan,
    semantic_hir_annotation_suggestion_from_report,
    semantic_hir_enforcement_decision_from_suggestion,
    semantic_hir_function_return_batch_report,
    semantic_hir_module_return_batch_report,
    semantic_hir_report_return_batch_report,
    semantic_hir_return_annotation_suggestions,
    semantic_hir_return_enforcement_plan,
)
from .reporting_hir_selection import (
    _is_default_semantic_hir_report_function,
    _semantic_hir_function_initial_env,
    _semantic_hir_method_owner,
    _semantic_hir_param_annotation_is_ref_boundary,
    _semantic_hir_param_static_array_slots,
    analyze_semantic_hir_function_with_typeflow,
    last_semantic_hir_return,
    semantic_hir_module_functions,
    semantic_hir_report_functions,
    semantic_hir_report_modules,
    semantic_hir_return_statements,
)
from .reporting_return_analysis import (
    _local_module_type_view,
    _selected_semantic_hir_returns,
    _semantic_hir_return_report_for_stmt,
    _semantic_hir_return_site_type,
    _semantic_hir_type_relation,
    _short_type_name,
    _strip_local_module_prefix,
    _typeflow_return_statements,
    _unique_by_short_name,
    semantic_hir_function_return_report,
    semantic_hir_function_return_reports,
    semantic_hir_typeflow_incremental_session,
)

__all__: list[str] = [
    "SemanticHIRAnnotationSuggestion",
    "SemanticHIRBatchFailure",
    "SemanticHIRBatchReport",
    "SemanticHIREnforcementDecision",
    "SemanticHIREnforcementPlan",
    "SemanticHIRFunctionReport",
    "analyze_semantic_hir_function_with_typeflow",
    "apply_semantic_hir_annotation_suggestions",
    "apply_semantic_hir_enforcement_plan",
    "last_semantic_hir_return",
    "semantic_hir_annotation_suggestion_from_report",
    "semantic_hir_enforcement_decision_from_suggestion",
    "semantic_hir_function_return_batch_report",
    "semantic_hir_function_return_report",
    "semantic_hir_function_return_reports",
    "semantic_hir_module_functions",
    "semantic_hir_module_return_batch_report",
    "semantic_hir_report_functions",
    "semantic_hir_report_modules",
    "semantic_hir_report_return_batch_report",
    "semantic_hir_return_annotation_suggestions",
    "semantic_hir_return_enforcement_plan",
    "semantic_hir_return_statements",
    "semantic_hir_typeflow_incremental_session",
]

_PRIVATE_FRAGMENT_FUNCTIONS = (
    _is_default_semantic_hir_report_function,
    _semantic_hir_function_initial_env,
    _semantic_hir_method_owner,
    _semantic_hir_param_annotation_is_ref_boundary,
    _semantic_hir_param_static_array_slots,
    _local_module_type_view,
    _selected_semantic_hir_returns,
    _semantic_hir_return_report_for_stmt,
    _semantic_hir_return_site_type,
    _semantic_hir_type_relation,
    _strip_local_module_prefix,
    _typeflow_return_statements,
)

# 保持公开函数的模块身份，兼容基于限定名的诊断与序列化。
for _function_name in [
    "semantic_hir_report_modules",
    "semantic_hir_module_functions",
    "semantic_hir_report_functions",
    "_is_default_semantic_hir_report_function",
    "semantic_hir_return_statements",
    "last_semantic_hir_return",
    "_semantic_hir_method_owner",
    "_semantic_hir_function_initial_env",
    "_semantic_hir_param_static_array_slots",
    "_semantic_hir_param_annotation_is_ref_boundary",
    "analyze_semantic_hir_function_with_typeflow",
    "semantic_hir_typeflow_incremental_session",
    "_semantic_hir_type_relation",
    "_unique_by_short_name",
    "_short_type_name",
    "semantic_hir_function_return_report",
    "semantic_hir_function_return_reports",
    "_selected_semantic_hir_returns",
    "_semantic_hir_return_report_for_stmt",
    "_semantic_hir_return_site_type",
    "_typeflow_return_statements",
    "_local_module_type_view",
    "_strip_local_module_prefix",
    "semantic_hir_function_return_batch_report",
    "semantic_hir_annotation_suggestion_from_report",
    "semantic_hir_return_annotation_suggestions",
    "apply_semantic_hir_annotation_suggestions",
    "semantic_hir_enforcement_decision_from_suggestion",
    "semantic_hir_return_enforcement_plan",
    "apply_semantic_hir_enforcement_plan",
    "semantic_hir_module_return_batch_report",
    "semantic_hir_report_return_batch_report",
]:
    globals()[_function_name].__module__ = __name__
