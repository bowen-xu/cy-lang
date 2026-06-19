"""Report-mode helpers for comparing semantic HIR with TypeFlow."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Mapping

from typeflow.classes import ClassDef, InterfaceDef
from typeflow.differential import (
    DifferentialCategory,
    DifferentialEntry,
    DifferentialReport,
    TypeRelation,
    classify_type_map_differences,
    resolved_hir_type_map,
)
from typeflow.domain import AbstractValue, TypeEnv, TypeSet
from typeflow.engine import TypeFlowEngine, TypeFlowResult
from typeflow.functions import FunctionDef, FunctionParam
from typeflow.incremental import TypeFlowIncrementalSession
from typeflow.model import For, If, Match, Return as TypeFlowReturn, Try, While
from typeflow.types import TypeKey, TypeKind, parse_type, type_members_from_storage_type


@dataclass(frozen=True)
class SemanticHIRFunctionReport:
    label: str
    current_node: object
    typeflow_result: TypeFlowResult
    entry: DifferentialEntry


@dataclass(frozen=True)
class SemanticHIRAnnotationSuggestion:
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
        return self.action == "write_typeflow_type"


@dataclass(frozen=True)
class SemanticHIREnforcementDecision:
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
        return self.enforcement_status != "accepted"

    @property
    def can_apply(self) -> bool:
        return self.enforcement_status == "pending_write"


@dataclass(frozen=True)
class SemanticHIREnforcementPlan:
    decisions: tuple[SemanticHIREnforcementDecision, ...]

    @property
    def violation_count(self) -> int:
        return sum(1 for decision in self.decisions if decision.is_violation)

    @property
    def pending_write_count(self) -> int:
        return sum(1 for decision in self.decisions if decision.enforcement_status == "pending_write")

    @property
    def accepted_count(self) -> int:
        return sum(1 for decision in self.decisions if decision.enforcement_status == "accepted")

    def counts(self) -> dict[str, int]:
        result: dict[str, int] = {}
        for decision in self.decisions:
            result[decision.enforcement_status] = result.get(decision.enforcement_status, 0) + 1
        return result


@dataclass(frozen=True)
class SemanticHIRBatchFailure:
    label: str
    error_type: str
    message: str


@dataclass(frozen=True)
class SemanticHIRBatchReport:
    reports: tuple[SemanticHIRFunctionReport, ...]
    failures: tuple[SemanticHIRBatchFailure, ...] = ()

    @property
    def differential_report(self) -> DifferentialReport:
        return DifferentialReport(tuple(report.entry for report in self.reports))

    def counts(self) -> dict[DifferentialCategory, int]:
        return self.differential_report.counts()

    def by_category(self, category: DifferentialCategory) -> tuple[SemanticHIRFunctionReport, ...]:
        return tuple(report for report in self.reports if report.entry.result.category == category)

    @property
    def ok_count(self) -> int:
        return len(self.reports)

    @property
    def failure_count(self) -> int:
        return len(self.failures)


def semantic_hir_report_modules(module: object) -> tuple[object, ...]:
    return tuple(getattr(module, "_typeflow_report_modules", (module,)))


def semantic_hir_module_functions(
    module: object,
    *,
    names: Iterable[str] | None = None,
) -> dict[str, tuple[object, object]]:
    wanted = set(names) if names is not None else None
    found: dict[str, tuple[object, object]] = {}
    matched: set[str] = set()
    module_name = getattr(module, "name", "<module>")
    for decl in getattr(module, "declarations", ()):
        if type(decl).__name__ != "HirFunction":
            continue
        function_name = getattr(decl, "source_name", None) or getattr(decl, "name", None)
        if function_name is None:
            continue
        actual_name = getattr(decl, "name", function_name)
        if wanted is not None and function_name not in wanted and actual_name not in wanted:
            continue
        matched.add(function_name)
        matched.add(actual_name)
        found[f"{module_name}.{function_name}"] = (module, decl)
    if wanted is not None:
        missing = sorted(wanted - matched)
        if missing:
            raise ValueError(f"semantic HIR module {module_name} is missing function(s): {', '.join(missing)}")
    return found


def semantic_hir_report_functions(
    module: object,
    *,
    names: Iterable[str] | None = None,
    include_imported: bool = True,
) -> dict[str, tuple[object, object]]:
    wanted = set(names) if names is not None else None
    modules = semantic_hir_report_modules(module) if include_imported else (module,)
    found: dict[str, tuple[object, object]] = {}
    matched: set[str] = set()
    for item in modules:
        module_name = getattr(item, "name", "<module>")
        for decl in getattr(item, "declarations", ()):
            if type(decl).__name__ != "HirFunction":
                continue
            function_name = getattr(decl, "source_name", None) or getattr(decl, "name", None)
            if function_name is None:
                continue
            actual_name = getattr(decl, "name", function_name)
            label = f"{module_name}.{function_name}"
            match_names = {function_name, actual_name, label, f"{module_name}.{actual_name}"}
            if wanted is None and not _is_default_semantic_hir_report_function(function_name, actual_name, decl):
                continue
            if wanted is not None and not (wanted & match_names):
                continue
            matched.update(match_names)
            found[label] = (item, decl)
    if wanted is not None:
        missing = sorted(wanted - matched)
        if missing:
            raise ValueError(f"semantic HIR report modules are missing function(s): {', '.join(missing)}")
    return found


def _is_default_semantic_hir_report_function(function_name: str, actual_name: str, function: object) -> bool:
    if actual_name != function_name:
        return False
    if getattr(function, "captured_vars", ()):
        return False
    if getattr(function, "is_interface_abi", False):
        return False
    if function_name == "print":
        return False
    return any(
        getattr(stmt, "value", None) is not None
        and getattr(getattr(stmt, "value"), "resolved_type", None) is not None
        for stmt in semantic_hir_return_statements(getattr(function, "body", ()))
    )


def semantic_hir_return_statements(statements: Iterable[object]) -> tuple[object, ...]:
    returns: list[object] = []
    for stmt in statements:
        kind = type(stmt).__name__
        if kind == "HirReturn":
            returns.append(stmt)
        elif kind == "HirIf":
            returns.extend(semantic_hir_return_statements(getattr(stmt, "then_body")))
            for _, body in getattr(stmt, "elif_clauses"):
                returns.extend(semantic_hir_return_statements(body))
            returns.extend(semantic_hir_return_statements(getattr(stmt, "else_body") or ()))
        elif kind in {"HirWhile", "HirFor"}:
            returns.extend(semantic_hir_return_statements(getattr(stmt, "body")))
        elif kind == "HirMatch":
            for case in getattr(stmt, "cases"):
                returns.extend(semantic_hir_return_statements(getattr(case, "body")))
        elif kind == "HirTry":
            returns.extend(semantic_hir_return_statements(getattr(stmt, "body")))
            for _, _, body in getattr(stmt, "except_clauses"):
                returns.extend(semantic_hir_return_statements(body))
            returns.extend(semantic_hir_return_statements(getattr(stmt, "finally_body")))
    return tuple(returns)


def last_semantic_hir_return(function: object, *, require_resolved: bool = False) -> object:
    returns = semantic_hir_return_statements(getattr(function, "body"))
    if require_resolved:
        returns = tuple(
            stmt
            for stmt in returns
            if getattr(stmt, "value", None) is not None
            and getattr(getattr(stmt, "value"), "resolved_type", None) is not None
        )
    if not returns:
        name = getattr(function, "name", "<unknown>")
        suffix = " resolved return expressions" if require_resolved else " return statements"
        raise ValueError(f"function {name} has no{suffix}")
    return returns[-1]


def _semantic_hir_method_owner(module: object, function: object) -> str | None:
    function_name = getattr(function, "source_name", None) or getattr(function, "name", None)
    actual_name = getattr(function, "name", function_name)
    module_order = getattr(function, "_module_order", None)
    class_member_order = getattr(function, "_class_member_order", None)
    for class_node in (*getattr(module, "body", ()), *getattr(module, "declarations", ())):
        if type(class_node).__name__ != "HirClass":
            continue
        for member in getattr(class_node, "members", ()):
            if member is function:
                return getattr(class_node, "name", None)
    order_matches: list[object] = []
    for class_node in (*getattr(module, "body", ()), *getattr(module, "declarations", ())):
        if type(class_node).__name__ != "HirClass":
            continue
        for member in getattr(class_node, "members", ()):
            if (
                module_order is not None
                and class_member_order is not None
                and getattr(class_node, "_module_order", None) == module_order
                and getattr(member, "_class_member_order", None) == class_member_order
            ):
                order_matches.append(class_node)
                break
    if order_matches:
        for class_node in order_matches:
            if getattr(class_node, "_generic_class_instance", False):
                return getattr(class_node, "name", None)
        return getattr(order_matches[0], "name", None)
    for class_node in (*getattr(module, "body", ()), *getattr(module, "declarations", ())):
        if type(class_node).__name__ != "HirClass":
            continue
        for member in getattr(class_node, "members", ()):
            member_name = getattr(member, "source_name", None) or getattr(member, "name", None)
            member_actual_name = getattr(member, "name", member_name)
            if function_name is not None and {function_name, actual_name} & {member_name, member_actual_name}:
                return getattr(class_node, "name", None)
    return None


def _semantic_hir_function_initial_env(function: object, *, adapter: object, owner_class: str | None = None) -> TypeEnv:
    env = TypeEnv()
    for param in getattr(function, "params", ()):
        function_param = adapter.adapt_param(param)
        if owner_class is not None and function_param.name == "self" and function_param.annotation is None:
            function_param = FunctionParam("self", owner_class, function_param.default)
        origin = f"parameter {function_param.name}"
        if function_param.annotation is None:
            env = env.assign(function_param.name, AbstractValue.unknown(origin=origin), scope="param")
            continue
        value = AbstractValue.of_type(
            function_param.annotation,
            param_ref_targets=(
                (function_param.name,)
                if _semantic_hir_param_annotation_is_ref_boundary(function_param.annotation)
                else ()
            ),
            origin=origin,
        )
        param_const = _semantic_hir_param_static_array_slots(function_param.annotation)
        if param_const is not None:
            value = replace(value, const_value=param_const)
        env = env.assign(
            function_param.name,
            value,
            declared_type=function_param.annotation,
            storage_type=function_param.annotation,
            scope="param",
        )
    return env


def _semantic_hir_param_static_array_slots(annotation: str) -> object | None:
    try:
        typ = parse_type(annotation)
    except ValueError:
        return None
    target = typ.args[0] if typ.kind == TypeKind.CREF and typ.args else typ
    if target.kind != TypeKind.ARRAY or len(target.args) != 1:
        return None
    try:
        size = int(target.name) if target.name is not None else None
    except ValueError:
        return None
    if size is None or size < 0 or size > 64:
        return None
    element_type: TypeKey = target.args[0]
    element_set = TypeSet.from_iterable(type_members_from_storage_type(element_type))
    return tuple(
        AbstractValue.from_type_set(
            element_set,
            storage_type=str(element_type),
            origin="array parameter slot",
        )
        for _ in range(size)
    )


def _semantic_hir_param_annotation_is_ref_boundary(annotation: str) -> bool:
    try:
        typ = parse_type(annotation)
    except ValueError:
        return False
    return typ.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF, TypeKind.UREF}


def analyze_semantic_hir_function_with_typeflow(
    module: object,
    function: object,
    *,
    adapter: object,
    builtin_classes: Iterable[ClassDef] = (),
    builtin_functions: Iterable[FunctionDef] = (),
    incremental_session: TypeFlowIncrementalSession | None = None,
    adapted_statements: list[object] | None = None,
) -> TypeFlowResult:
    initial_env = _semantic_hir_function_initial_env(
        function,
        adapter=adapter,
        owner_class=_semantic_hir_method_owner(module, function),
    )
    statements = adapted_statements if adapted_statements is not None else adapter.adapt_stmts(getattr(function, "body"))
    if incremental_session is not None:
        return incremental_session.analyze_module(
            getattr(module, "name"),
            statements,
            initial_env=initial_env,
        ).result
    modules = semantic_hir_report_modules(module)
    engine = TypeFlowEngine(
        modules=tuple(adapter.adapt_module(item) for item in modules),
        classes=(
            *tuple(builtin_classes),
            *(class_def for item in modules for class_def in adapter.adapt_classes(item)),
        ),
        functions=tuple(builtin_functions),
        interfaces=tuple(interface for item in modules for interface in adapter.adapt_protocols(item)),
    )
    return engine.analyze_module(
        getattr(module, "name"),
        statements,
        initial_env=initial_env,
    )


def semantic_hir_typeflow_incremental_session(
    module: object,
    *,
    adapter: object,
    builtin_classes: Iterable[ClassDef] = (),
    builtin_functions: Iterable[FunctionDef] = (),
) -> TypeFlowIncrementalSession:
    modules = semantic_hir_report_modules(module)
    builtin_classes = tuple(builtin_classes)
    builtin_functions = tuple(builtin_functions)
    return TypeFlowIncrementalSession(
        modules=tuple(adapter.adapt_module(item) for item in modules),
        classes=(
            *builtin_classes,
            *(class_def for item in modules for class_def in adapter.adapt_classes(item)),
        ),
        functions=builtin_functions,
        interfaces=tuple(interface for item in modules for interface in adapter.adapt_protocols(item)),
    )


class _SemanticHIRTypeRelation(TypeRelation):
    def __init__(self, classes: Iterable[ClassDef], interfaces: Iterable[InterfaceDef]):
        class_by_qualified_name = {
            self._qualified_class_name(class_def): class_def
            for class_def in classes
        }
        interface_by_qualified_name = {
            self._qualified_interface_name(interface): interface
            for interface in interfaces
        }
        self._classes = tuple(class_by_qualified_name.values())
        self._interfaces = tuple(interface_by_qualified_name.values())
        self._class_by_qualified_name = {
            self._qualified_class_name(class_def): class_def
            for class_def in self._classes
        }
        self._class_by_short_name = _unique_by_short_name(
            self._classes,
            key=lambda class_def: class_def.name,
        )
        self._interface_by_qualified_name = {
            self._qualified_interface_name(interface): interface
            for interface in self._interfaces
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
        if any(self._same_class_name(self._qualified_class_name(base), expected_name) for base in self._class_mro(actual)):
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
        if actual_name == expected_name or _short_type_name(actual_name) == _short_type_name(expected_name):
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

    def _interface_mro(self, interface: InterfaceDef, stack: tuple[str, ...] = ()) -> tuple[InterfaceDef, ...]:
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
        return any(method.external and not method.name.startswith("__") for method in class_def.methods)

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

    def _class_satisfies_soft_interface(self, class_def: ClassDef, interface_class: ClassDef) -> bool:
        if self._same_class_name(self._qualified_class_name(class_def), self._qualified_class_name(interface_class)):
            return False
        class_methods = self._class_method_names(class_def)
        return all(method in class_methods for method in self._soft_interface_methods(interface_class))


def _semantic_hir_type_relation(
    module: object,
    *,
    adapter: object,
    builtin_classes: Iterable[ClassDef] = (),
) -> TypeRelation:
    modules = semantic_hir_report_modules(module)
    return _SemanticHIRTypeRelation(
        (
            *tuple(builtin_classes),
            *(class_def for item in modules for class_def in adapter.adapt_classes(item)),
        ),
        tuple(interface for item in modules for interface in adapter.adapt_protocols(item)),
    )


def _unique_by_short_name(items: Iterable[object], *, key) -> dict[str, object]:
    buckets: dict[str, list[object]] = {}
    for item in items:
        buckets.setdefault(_short_type_name(key(item)), []).append(item)
    return {
        short_name: matches[0]
        for short_name, matches in buckets.items()
        if len(matches) == 1
    }


def _short_type_name(name: str) -> str:
    return name.rsplit(".", 1)[-1]


def semantic_hir_function_return_report(
    module: object,
    function: object,
    *,
    adapter: object,
    label: str | None = None,
    builtin_classes: Iterable[ClassDef] = (),
    builtin_functions: Iterable[FunctionDef] = (),
    require_resolved_return: bool = True,
    incremental_session: TypeFlowIncrementalSession | None = None,
) -> SemanticHIRFunctionReport:
    return_stmt = _selected_semantic_hir_returns(function, require_resolved=require_resolved_return)[-1]
    adapted_statements = adapter.adapt_stmts(getattr(function, "body"))
    typeflow_result = analyze_semantic_hir_function_with_typeflow(
        module,
        function,
        adapter=adapter,
        builtin_classes=builtin_classes,
        builtin_functions=builtin_functions,
        incremental_session=incremental_session,
        adapted_statements=adapted_statements,
    )
    report_label = label or f"{getattr(function, 'name', '<function>')}.return"
    type_relation = _semantic_hir_type_relation(
        module,
        adapter=adapter,
        builtin_classes=builtin_classes,
    )
    return _semantic_hir_return_report_for_stmt(
        module,
        function,
        return_stmt,
        adapted_statements=adapted_statements,
        typeflow_result=typeflow_result,
        type_relation=type_relation,
        label=report_label,
    )


def semantic_hir_function_return_reports(
    module: object,
    function: object,
    *,
    adapter: object,
    label: str | None = None,
    builtin_classes: Iterable[ClassDef] = (),
    builtin_functions: Iterable[FunctionDef] = (),
    require_resolved_return: bool = True,
    incremental_session: TypeFlowIncrementalSession | None = None,
) -> tuple[SemanticHIRFunctionReport, ...]:
    return_stmts = _selected_semantic_hir_returns(function, require_resolved=require_resolved_return)
    adapted_statements = adapter.adapt_stmts(getattr(function, "body"))
    typeflow_result = analyze_semantic_hir_function_with_typeflow(
        module,
        function,
        adapter=adapter,
        builtin_classes=builtin_classes,
        builtin_functions=builtin_functions,
        incremental_session=incremental_session,
        adapted_statements=adapted_statements,
    )
    report_label = label or f"{getattr(function, 'name', '<function>')}.return"
    type_relation = _semantic_hir_type_relation(
        module,
        adapter=adapter,
        builtin_classes=builtin_classes,
    )
    if len(return_stmts) == 1:
        labels = (report_label,)
    else:
        labels = tuple(f"{report_label}#return{index}" for index in range(1, len(return_stmts) + 1))
    return tuple(
        _semantic_hir_return_report_for_stmt(
            module,
            function,
            return_stmt,
            adapted_statements=adapted_statements,
            typeflow_result=typeflow_result,
            type_relation=type_relation,
            label=return_label,
        )
        for return_stmt, return_label in zip(return_stmts, labels)
    )


def _selected_semantic_hir_returns(
    function: object,
    *,
    require_resolved: bool,
) -> tuple[object, ...]:
    returns = semantic_hir_return_statements(getattr(function, "body"))
    if require_resolved:
        returns = tuple(
            stmt
            for stmt in returns
            if getattr(stmt, "value", None) is not None
            and getattr(getattr(stmt, "value"), "resolved_type", None) is not None
        )
    if not returns:
        name = getattr(function, "name", "<unknown>")
        suffix = " resolved return expressions" if require_resolved else " return statements"
        raise ValueError(f"function {name} has no{suffix}")
    return returns


def _semantic_hir_return_report_for_stmt(
    module: object,
    function: object,
    return_stmt: object,
    *,
    adapted_statements: list[object],
    typeflow_result: TypeFlowResult,
    type_relation: TypeRelation | None = None,
    label: str,
) -> SemanticHIRFunctionReport:
    current_node = getattr(return_stmt, "value")
    module_name = getattr(module, "name", None)
    current_types = {
        key: _local_module_type_view(value, module_name)
        for key, value in resolved_hir_type_map({label: current_node}).items()
    }
    typeflow_types = {label: _local_module_type_view(
        _semantic_hir_return_site_type(
            function,
            return_stmt,
            adapted_statements,
            typeflow_result,
        ),
        module_name,
    )}
    report = classify_type_map_differences(
        current_types,
        typeflow_types,
        type_relation=type_relation,
    )
    return SemanticHIRFunctionReport(label, current_node, typeflow_result, report.entries[0])


def _semantic_hir_return_site_type(
    function: object,
    return_stmt: object,
    adapted_statements: list[object],
    typeflow_result: TypeFlowResult,
) -> str:
    hir_returns = semantic_hir_return_statements(getattr(function, "body"))
    adapted_returns = _typeflow_return_statements(adapted_statements)
    try:
        index = next(index for index, item in enumerate(hir_returns) if item is return_stmt)
    except StopIteration:
        return typeflow_result.return_type or "never"
    if index >= len(adapted_returns):
        return typeflow_result.return_type or "never"
    value = typeflow_result.return_site_values.get(id(adapted_returns[index]))
    if value is None or value.type_set.is_bottom:
        return typeflow_result.return_type or "never"
    return value.type_set.to_storage_type()


def _typeflow_return_statements(statements: Iterable[object]) -> tuple[TypeFlowReturn, ...]:
    returns: list[TypeFlowReturn] = []
    for stmt in statements:
        if isinstance(stmt, TypeFlowReturn):
            returns.append(stmt)
        elif isinstance(stmt, If):
            returns.extend(_typeflow_return_statements(stmt.then_body))
            returns.extend(_typeflow_return_statements(stmt.else_body))
        elif isinstance(stmt, While):
            returns.extend(_typeflow_return_statements(stmt.body))
        elif isinstance(stmt, For):
            returns.extend(_typeflow_return_statements(stmt.body))
        elif isinstance(stmt, Match):
            for case in stmt.cases:
                returns.extend(_typeflow_return_statements(case.body))
        elif isinstance(stmt, Try):
            returns.extend(_typeflow_return_statements(stmt.try_body))
            for handler in stmt.handlers:
                returns.extend(_typeflow_return_statements(handler.body))
            returns.extend(_typeflow_return_statements(stmt.finally_body))
    return tuple(returns)


def _local_module_type_view(type_text: str, module_name: str | None) -> str:
    if module_name is None:
        return type_text
    try:
        typ = parse_type(type_text)
    except ValueError:
        return type_text
    return str(_strip_local_module_prefix(typ, module_name))


def _strip_local_module_prefix(typ: TypeKey, module_name: str) -> TypeKey:
    if typ.kind == TypeKind.CLASS and typ.name is not None:
        prefix = f"{module_name}."
        if typ.name.startswith(prefix):
            return TypeKey.class_type(typ.name[len(prefix) :])
        return typ
    if not typ.args:
        return typ
    return TypeKey(
        typ.kind,
        name=typ.name,
        args=tuple(_strip_local_module_prefix(arg, module_name) for arg in typ.args),
        module=typ.module,
    )


def semantic_hir_function_return_batch_report(
    functions: Mapping[str, tuple[object, object]],
    *,
    adapter: object,
    builtin_classes: Iterable[ClassDef] = (),
    builtin_functions: Iterable[FunctionDef] = (),
    require_resolved_return: bool = True,
    continue_on_error: bool = False,
    incremental_session: TypeFlowIncrementalSession | None = None,
    include_all_return_sites: bool = False,
) -> SemanticHIRBatchReport:
    builtin_classes = tuple(builtin_classes)
    builtin_functions = tuple(builtin_functions)
    sessions: dict[tuple[int, ...], TypeFlowIncrementalSession] = {}

    def session_for(module: object) -> TypeFlowIncrementalSession:
        if incremental_session is not None:
            return incremental_session
        report_modules = semantic_hir_report_modules(module)
        key = tuple(id(item) for item in report_modules)
        session = sessions.get(key)
        if session is None:
            session = semantic_hir_typeflow_incremental_session(
                module,
                adapter=adapter,
                builtin_classes=builtin_classes,
                builtin_functions=builtin_functions,
            )
            sessions[key] = session
        return session

    reports: list[SemanticHIRFunctionReport] = []
    failures: list[SemanticHIRBatchFailure] = []
    for label, (module, function) in sorted(functions.items()):
        try:
            if include_all_return_sites:
                reports.extend(
                    semantic_hir_function_return_reports(
                        module,
                        function,
                        adapter=adapter,
                        label=label,
                        builtin_classes=builtin_classes,
                        builtin_functions=builtin_functions,
                        require_resolved_return=require_resolved_return,
                        incremental_session=session_for(module),
                    )
                )
            else:
                reports.append(
                    semantic_hir_function_return_report(
                        module,
                        function,
                        adapter=adapter,
                        label=label,
                        builtin_classes=builtin_classes,
                        builtin_functions=builtin_functions,
                        require_resolved_return=require_resolved_return,
                        incremental_session=session_for(module),
                    )
                )
        except Exception as exc:
            if not continue_on_error:
                raise
            failures.append(SemanticHIRBatchFailure(label, type(exc).__name__, str(exc)))
    return SemanticHIRBatchReport(tuple(reports), tuple(failures))


def semantic_hir_annotation_suggestion_from_report(
    report: SemanticHIRFunctionReport,
    *,
    target_attribute: str = "resolved_type",
) -> SemanticHIRAnnotationSuggestion:
    result = report.entry.result
    if result.category == DifferentialCategory.TYPEFLOW_MORE_PRECISE:
        if result.typeflow_type.kind == TypeKind.NEVER:
            action = "unchanged"
        else:
            action = "write_typeflow_type"
    elif result.category == DifferentialCategory.SAME:
        action = "unchanged"
    elif result.category == DifferentialCategory.CURRENT_MORE_PRECISE:
        action = "keep_current_type"
    elif result.category == DifferentialCategory.POLICY_DIFFERENCE:
        action = "manual_review"
    else:
        action = "blocked"
    return SemanticHIRAnnotationSuggestion(
        label=report.label,
        target_node=report.current_node,
        target_attribute=target_attribute,
        current_type=str(result.current_type),
        typeflow_type=str(result.typeflow_type),
        category=result.category,
        action=action,
        reason=result.reason,
    )


def semantic_hir_return_annotation_suggestions(
    report: SemanticHIRBatchReport,
    *,
    target_attribute: str = "resolved_type",
) -> tuple[SemanticHIRAnnotationSuggestion, ...]:
    return tuple(
        semantic_hir_annotation_suggestion_from_report(item, target_attribute=target_attribute)
        for item in report.reports
    )


def apply_semantic_hir_annotation_suggestions(
    suggestions: Iterable[SemanticHIRAnnotationSuggestion],
    *,
    type_factory,
) -> int:
    applied = 0
    for suggestion in suggestions:
        if not suggestion.should_apply:
            continue
        setattr(
            suggestion.target_node,
            suggestion.target_attribute,
            type_factory(suggestion.typeflow_type),
        )
        applied += 1
    return applied


def semantic_hir_enforcement_decision_from_suggestion(
    suggestion: SemanticHIRAnnotationSuggestion,
) -> SemanticHIREnforcementDecision:
    if suggestion.action == "unchanged":
        status = "accepted"
    elif suggestion.action == "write_typeflow_type":
        status = "pending_write"
    elif suggestion.action == "keep_current_type":
        status = "current_more_precise"
    elif suggestion.action == "manual_review":
        status = "manual_review"
    else:
        status = "blocked"
    return SemanticHIREnforcementDecision(
        label=suggestion.label,
        target_node=suggestion.target_node,
        target_attribute=suggestion.target_attribute,
        current_type=suggestion.current_type,
        typeflow_type=suggestion.typeflow_type,
        category=suggestion.category,
        suggestion_action=suggestion.action,
        enforcement_status=status,
        reason=suggestion.reason,
    )


def semantic_hir_return_enforcement_plan(
    report: SemanticHIRBatchReport,
    *,
    target_attribute: str = "resolved_type",
) -> SemanticHIREnforcementPlan:
    return SemanticHIREnforcementPlan(
        tuple(
            semantic_hir_enforcement_decision_from_suggestion(suggestion)
            for suggestion in semantic_hir_return_annotation_suggestions(report, target_attribute=target_attribute)
        )
    )


def apply_semantic_hir_enforcement_plan(
    plan: SemanticHIREnforcementPlan,
    *,
    type_factory,
) -> int:
    applied = 0
    for decision in plan.decisions:
        if not decision.can_apply:
            continue
        setattr(
            decision.target_node,
            decision.target_attribute,
            type_factory(decision.typeflow_type),
        )
        applied += 1
    return applied


def semantic_hir_module_return_batch_report(
    module: object,
    *,
    adapter: object,
    function_names: Iterable[str] | None = None,
    builtin_classes: Iterable[ClassDef] = (),
    builtin_functions: Iterable[FunctionDef] = (),
    require_resolved_return: bool = True,
    continue_on_error: bool = False,
    incremental_session: TypeFlowIncrementalSession | None = None,
    include_all_return_sites: bool = False,
) -> SemanticHIRBatchReport:
    return semantic_hir_function_return_batch_report(
        semantic_hir_module_functions(module, names=function_names),
        adapter=adapter,
        builtin_classes=builtin_classes,
        builtin_functions=builtin_functions,
        require_resolved_return=require_resolved_return,
        continue_on_error=continue_on_error,
        incremental_session=incremental_session,
        include_all_return_sites=include_all_return_sites,
    )


def semantic_hir_report_return_batch_report(
    module: object,
    *,
    adapter: object,
    function_names: Iterable[str] | None = None,
    include_imported: bool = True,
    builtin_classes: Iterable[ClassDef] = (),
    builtin_functions: Iterable[FunctionDef] = (),
    require_resolved_return: bool = True,
    continue_on_error: bool = False,
    incremental_session: TypeFlowIncrementalSession | None = None,
    include_all_return_sites: bool = False,
) -> SemanticHIRBatchReport:
    return semantic_hir_function_return_batch_report(
        semantic_hir_report_functions(
            module,
            names=function_names,
            include_imported=include_imported,
        ),
        adapter=adapter,
        builtin_classes=builtin_classes,
        builtin_functions=builtin_functions,
        require_resolved_return=require_resolved_return,
        continue_on_error=continue_on_error,
        incremental_session=incremental_session,
        include_all_return_sites=include_all_return_sites,
    )
