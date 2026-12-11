"""Second function responsibility slice of reporting."""

from __future__ import annotations

from collections.abc import Iterable
from typing import cast

__all__: list[str] = []

from typeflow.classes import ClassDef
from typeflow.differential import (
    TypeRelation,
    classify_type_map_differences,
    resolved_hir_type_map,
)
from typeflow.engine import TypeFlowResult
from typeflow.functions import FunctionDef
from typeflow.incremental import TypeFlowIncrementalSession
from typeflow.model import For, If, Match, Stmt, Try, While
from typeflow.model import Return as TypeFlowReturn
from typeflow.reporting_hir_contract import (
    HIRAdapterContract,
    HIRFunctionContract,
    HIRModuleContract,
    HIRReturnContract,
    has_resolved_type,
)
from typeflow.reporting_models import SemanticHIRFunctionReport
from typeflow.reporting_type_relation import SemanticHIRTypeRelation
from typeflow.types import TypeKey, TypeKind, parse_type

from .reporting_hir_selection import (
    analyze_semantic_hir_function_with_typeflow,
    semantic_hir_report_modules,
    semantic_hir_return_statements,
)


def semantic_hir_typeflow_incremental_session(
    module: object,
    *,
    adapter: object,
    builtin_classes: Iterable[ClassDef] = (),
    builtin_functions: Iterable[FunctionDef] = (),
) -> TypeFlowIncrementalSession:
    """Create an incremental TypeFlow session for semantic HIR reporting."""
    modules = semantic_hir_report_modules(module)
    typed_adapter = cast(HIRAdapterContract, adapter)
    builtin_classes = tuple(builtin_classes)
    builtin_functions = tuple(builtin_functions)
    return TypeFlowIncrementalSession(
        modules=tuple(typed_adapter.adapt_module(item) for item in modules),
        classes=(
            *builtin_classes,
            *(
                class_def
                for item in modules
                for class_def in typed_adapter.adapt_classes(item)
            ),
        ),
        functions=builtin_functions,
        interfaces=tuple(
            interface
            for item in modules
            for interface in typed_adapter.adapt_protocols(item)
        ),
    )


def _semantic_hir_type_relation(
    module: object,
    *,
    adapter: object,
    builtin_classes: Iterable[ClassDef] = (),
) -> TypeRelation:
    modules = semantic_hir_report_modules(module)
    typed_adapter = cast(HIRAdapterContract, adapter)
    return SemanticHIRTypeRelation(
        (
            *tuple(builtin_classes),
            *(
                class_def
                for item in modules
                for class_def in typed_adapter.adapt_classes(item)
            ),
        ),
        tuple(
            interface
            for item in modules
            for interface in typed_adapter.adapt_protocols(item)
        ),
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
    incremental_session: TypeFlowIncrementalSession | None = None,
) -> SemanticHIRFunctionReport:
    """Generate a type-diff report for the final return site of a function."""
    typed_function = cast(HIRFunctionContract, function)
    return_stmt = _selected_semantic_hir_returns(
        function, require_resolved=require_resolved_return
    )[-1]
    adapted_statements = cast(HIRAdapterContract, adapter).adapt_stmts(
        typed_function.body
    )
    typeflow_result = analyze_semantic_hir_function_with_typeflow(
        module,
        function,
        adapter=adapter,
        builtin_classes=builtin_classes,
        builtin_functions=builtin_functions,
        incremental_session=incremental_session,
        adapted_statements=adapted_statements,
    )
    report_label = label or f"{typed_function.name}.return"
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
    """Generate type-diff reports for all return sites of a function."""
    typed_function = cast(HIRFunctionContract, function)
    return_stmts = _selected_semantic_hir_returns(
        function, require_resolved=require_resolved_return
    )
    adapted_statements = cast(HIRAdapterContract, adapter).adapt_stmts(
        typed_function.body
    )
    typeflow_result = analyze_semantic_hir_function_with_typeflow(
        module,
        function,
        adapter=adapter,
        builtin_classes=builtin_classes,
        builtin_functions=builtin_functions,
        incremental_session=incremental_session,
        adapted_statements=adapted_statements,
    )
    report_label = label or f"{typed_function.name}.return"
    type_relation = _semantic_hir_type_relation(
        module,
        adapter=adapter,
        builtin_classes=builtin_classes,
    )
    if len(return_stmts) == 1:
        labels = (report_label,)
    else:
        labels = tuple(
            f"{report_label}#return{index}" for index in range(1, len(return_stmts) + 1)
        )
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
    typed_function = cast(HIRFunctionContract, function)
    returns = semantic_hir_return_statements(typed_function.body)
    if require_resolved:
        returns = tuple(
            stmt
            for stmt in returns
            if (return_stmt := cast(HIRReturnContract, stmt)).value is not None
            and has_resolved_type(return_stmt.value)
        )
    if not returns:
        name = typed_function.name
        suffix = (
            " resolved return expressions" if require_resolved else " return statements"
        )
        raise ValueError(f"function {name} has no{suffix}")
    return returns


def _semantic_hir_return_report_for_stmt(
    module: object,
    function: object,
    return_stmt: object,
    *,
    adapted_statements: list[Stmt],
    typeflow_result: TypeFlowResult,
    type_relation: TypeRelation | None = None,
    label: str,
) -> SemanticHIRFunctionReport:
    typed_module = cast(HIRModuleContract, module)
    typed_return = cast(HIRReturnContract, return_stmt)
    current_node = typed_return.value
    module_name = typed_module.name
    current_types = {
        key: local_module_type_view(value, module_name)
        for key, value in resolved_hir_type_map({label: current_node}).items()
    }
    typeflow_types = {
        label: local_module_type_view(
            _semantic_hir_return_site_type(
                function,
                return_stmt,
                adapted_statements,
                typeflow_result,
            ),
            module_name,
        )
    }
    report = classify_type_map_differences(
        current_types,
        typeflow_types,
        type_relation=type_relation,
    )
    return SemanticHIRFunctionReport(
        label, current_node, typeflow_result, report.entries[0]
    )


def _semantic_hir_return_site_type(
    function: object,
    return_stmt: object,
    adapted_statements: list[Stmt],
    typeflow_result: TypeFlowResult,
) -> str:
    hir_returns = semantic_hir_return_statements(
        cast(HIRFunctionContract, function).body
    )
    adapted_returns = _typeflow_return_statements(adapted_statements)
    try:
        index = next(
            index for index, item in enumerate(hir_returns) if item is return_stmt
        )
    except StopIteration:
        return typeflow_result.return_type or "never"
    if index >= len(adapted_returns):
        return typeflow_result.return_type or "never"
    value = typeflow_result.return_site_values.get(id(adapted_returns[index]))
    if value is None or value.type_set.is_bottom:
        return typeflow_result.return_type or "never"
    return value.type_set.to_storage_type()


def _typeflow_return_statements(
    statements: Iterable[object],
) -> tuple[TypeFlowReturn, ...]:
    returns: list[TypeFlowReturn] = []
    for stmt in statements:
        if isinstance(stmt, TypeFlowReturn):
            returns.append(stmt)
        elif isinstance(stmt, If):
            returns.extend(_typeflow_return_statements(stmt.then_body))
            returns.extend(_typeflow_return_statements(stmt.else_body))
        elif isinstance(stmt, (While, For)):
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


def local_module_type_view(type_text: str, module_name: str | None) -> str:
    """Return the type text with the current module qualifier prefix removed."""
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
