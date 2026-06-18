"""Report-mode helpers for comparing semantic HIR with TypeFlow."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping

from typeflow.classes import ClassDef
from typeflow.differential import (
    DifferentialCategory,
    DifferentialEntry,
    DifferentialReport,
    classify_hir_resolved_type_differences,
)
from typeflow.domain import AbstractValue, TypeEnv
from typeflow.engine import TypeFlowEngine, TypeFlowResult
from typeflow.functions import FunctionDef, FunctionParam


@dataclass(frozen=True)
class SemanticHIRFunctionReport:
    label: str
    current_node: object
    typeflow_result: TypeFlowResult
    entry: DifferentialEntry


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
    for class_node in (*getattr(module, "body", ()), *getattr(module, "declarations", ())):
        if type(class_node).__name__ != "HirClass":
            continue
        for member in getattr(class_node, "members", ()):
            if member is function:
                return getattr(class_node, "name", None)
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
            env = env.assign(function_param.name, AbstractValue.unknown(origin=origin))
            continue
        value = AbstractValue.of_type(function_param.annotation, origin=origin)
        env = env.assign(
            function_param.name,
            value,
            declared_type=function_param.annotation,
            storage_type=function_param.annotation,
        )
    return env


def analyze_semantic_hir_function_with_typeflow(
    module: object,
    function: object,
    *,
    adapter: object,
    builtin_classes: Iterable[ClassDef] = (),
    builtin_functions: Iterable[FunctionDef] = (),
) -> TypeFlowResult:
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
    initial_env = _semantic_hir_function_initial_env(
        function,
        adapter=adapter,
        owner_class=_semantic_hir_method_owner(module, function),
    )
    return engine.analyze_module(
        getattr(module, "name"),
        adapter.adapt_stmts(getattr(function, "body")),
        initial_env=initial_env,
    )


def semantic_hir_function_return_report(
    module: object,
    function: object,
    *,
    adapter: object,
    label: str | None = None,
    builtin_classes: Iterable[ClassDef] = (),
    builtin_functions: Iterable[FunctionDef] = (),
    require_resolved_return: bool = True,
) -> SemanticHIRFunctionReport:
    return_stmt = last_semantic_hir_return(function, require_resolved=require_resolved_return)
    current_node = getattr(return_stmt, "value")
    typeflow_result = analyze_semantic_hir_function_with_typeflow(
        module,
        function,
        adapter=adapter,
        builtin_classes=builtin_classes,
        builtin_functions=builtin_functions,
    )
    report_label = label or f"{getattr(function, 'name', '<function>')}.return"
    report = classify_hir_resolved_type_differences(
        {report_label: current_node},
        {report_label: typeflow_result.return_type or "never"},
    )
    return SemanticHIRFunctionReport(report_label, current_node, typeflow_result, report.entries[0])


def semantic_hir_function_return_batch_report(
    functions: Mapping[str, tuple[object, object]],
    *,
    adapter: object,
    builtin_classes: Iterable[ClassDef] = (),
    builtin_functions: Iterable[FunctionDef] = (),
    require_resolved_return: bool = True,
    continue_on_error: bool = False,
) -> SemanticHIRBatchReport:
    reports: list[SemanticHIRFunctionReport] = []
    failures: list[SemanticHIRBatchFailure] = []
    for label, (module, function) in sorted(functions.items()):
        try:
            reports.append(
                semantic_hir_function_return_report(
                    module,
                    function,
                    adapter=adapter,
                    label=label,
                    builtin_classes=builtin_classes,
                    builtin_functions=builtin_functions,
                    require_resolved_return=require_resolved_return,
                )
            )
        except Exception as exc:
            if not continue_on_error:
                raise
            failures.append(SemanticHIRBatchFailure(label, type(exc).__name__, str(exc)))
    return SemanticHIRBatchReport(tuple(reports), tuple(failures))


def semantic_hir_module_return_batch_report(
    module: object,
    *,
    adapter: object,
    function_names: Iterable[str] | None = None,
    builtin_classes: Iterable[ClassDef] = (),
    builtin_functions: Iterable[FunctionDef] = (),
    require_resolved_return: bool = True,
    continue_on_error: bool = False,
) -> SemanticHIRBatchReport:
    return semantic_hir_function_return_batch_report(
        semantic_hir_module_functions(module, names=function_names),
        adapter=adapter,
        builtin_classes=builtin_classes,
        builtin_functions=builtin_functions,
        require_resolved_return=require_resolved_return,
        continue_on_error=continue_on_error,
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
    )
