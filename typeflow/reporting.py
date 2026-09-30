"""Report-mode helpers for comparing semantic HIR with TypeFlow."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Protocol, TypeVar

from typeflow.classes import ClassDef, InterfaceDef
from typeflow.differential import (
    TypeRelation,
)
from typeflow.reporting_models import (
    SemanticHIRAnnotationSuggestion,
    SemanticHIRBatchFailure,
    SemanticHIRBatchReport,
    SemanticHIREnforcementDecision,
    SemanticHIREnforcementPlan,
    SemanticHIRFunctionReport,
)


class _NamedDefinition(Protocol):
    """reporting 类型索引所需的名称属性。"""

    @property
    def name(self) -> str:
        """提供用于 reporting 索引的名称。"""

        ...


_NamedDefinitionT = TypeVar("_NamedDefinitionT", bound=_NamedDefinition)


def _unique_by_short_name(
    items: Iterable[_NamedDefinitionT], *, key: Callable[[_NamedDefinitionT], str]
) -> dict[str, _NamedDefinitionT]:
    buckets: dict[str, list[_NamedDefinitionT]] = {}
    for item in items:
        buckets.setdefault(_short_type_name(key(item)), []).append(item)
    return {short_name: matches[0] for short_name, matches in buckets.items() if len(matches) == 1}


def _short_type_name(name: str) -> str:
    return name.rsplit(".", 1)[-1]


class SemanticHIRTypeRelation(TypeRelation):
    """按语义 HIR 类与协议定义判断 TypeFlow 子类型关系。"""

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
        """判断实际类是否满足期望类或协议。"""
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
            self._qualified_class_name(class_def),
            self._qualified_class_name(interface_class),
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
    analyze_semantic_hir_function_with_typeflow,
    last_semantic_hir_return,
    semantic_hir_module_functions,
    semantic_hir_report_functions,
    semantic_hir_report_modules,
    semantic_hir_return_statements,
)
from .reporting_return_analysis import (
    local_module_type_view,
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
    "SemanticHIRTypeRelation",
    "analyze_semantic_hir_function_with_typeflow",
    "apply_semantic_hir_annotation_suggestions",
    "apply_semantic_hir_enforcement_plan",
    "last_semantic_hir_return",
    "local_module_type_view",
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

# 保持公开函数的模块身份，兼容基于限定名的诊断与序列化。
for _function_name in [
    "semantic_hir_report_modules",
    "semantic_hir_module_functions",
    "semantic_hir_report_functions",
    "semantic_hir_return_statements",
    "last_semantic_hir_return",
    "analyze_semantic_hir_function_with_typeflow",
    "semantic_hir_typeflow_incremental_session",
    "semantic_hir_function_return_report",
    "semantic_hir_function_return_reports",
    "local_module_type_view",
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
