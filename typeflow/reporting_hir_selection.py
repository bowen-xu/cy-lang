"""Function responsibility shard 1 for reporting."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from typing import cast

__all__: list[str] = []

from typeflow.classes import ClassDef
from typeflow.domain import AbstractValue, TypeEnv, TypeSet
from typeflow.engine import TypeFlowEngine, TypeFlowResult
from typeflow.engine_api import TypeFlowEngineAPI, TypeFlowEngineFactory
from typeflow.functions import FunctionDef, FunctionParam
from typeflow.incremental import TypeFlowIncrementalSession
from typeflow.model import Stmt
from typeflow.reporting_hir_contract import (
    HIRAdapterContract,
    HIRClassContract,
    HIRFunctionContract,
    HIRIfContract,
    HIRLoopContract,
    HIRMatchCaseContract,
    HIRMatchContract,
    HIRModuleContract,
    HIRReturnContract,
    HIRTryContract,
    has_resolved_type,
)
from typeflow.types import TypeKey, TypeKind, parse_type, type_members_from_storage_type


def semantic_hir_report_modules(module: object) -> tuple[object, ...]:
    """Return the semantic HIR modules used for reporting."""
    typed_module = cast(HIRModuleContract, module)
    report_modules = typed_module.module_metadata.typeflow_report_modules
    return report_modules or (module,)


def semantic_hir_module_functions(
    module: object,
    *,
    names: Iterable[str] | None = None,
) -> dict[str, tuple[object, object]]:
    """Collect functions by name from a single semantic HIR module."""
    wanted = set(names) if names is not None else None
    found: dict[str, tuple[object, object]] = {}
    matched: set[str] = set()
    typed_module = cast(HIRModuleContract, module)
    module_name = typed_module.name
    for decl in typed_module.declarations:
        if type(decl).__name__ != "HirFunction":
            continue
        typed_decl = cast(HIRFunctionContract, decl)
        function_name = typed_decl.source_name or typed_decl.name
        actual_name = typed_decl.name or function_name
        if (
            wanted is not None
            and function_name not in wanted
            and actual_name not in wanted
        ):
            continue
        matched.add(function_name)
        matched.add(actual_name)
        found[f"{module_name}.{function_name}"] = (module, decl)
    if wanted is not None:
        missing = sorted(wanted - matched)
        if missing:
            raise ValueError(
                f"semantic HIR module {module_name} is missing function(s): {', '.join(missing)}"
            )
    return found


def semantic_hir_report_functions(
    module: object,
    *,
    names: Iterable[str] | None = None,
    include_imported: bool = True,
) -> dict[str, tuple[object, object]]:
    """Collect reporting functions from the current module and its imported modules."""
    wanted = set(names) if names is not None else None
    modules = semantic_hir_report_modules(module) if include_imported else (module,)
    found: dict[str, tuple[object, object]] = {}
    matched: set[str] = set()
    for item in modules:
        typed_item = cast(HIRModuleContract, item)
        module_name = typed_item.name
        for decl in typed_item.declarations:
            if type(decl).__name__ != "HirFunction":
                continue
            typed_decl = cast(HIRFunctionContract, decl)
            function_name = typed_decl.source_name or typed_decl.name
            actual_name = typed_decl.name or function_name
            label = f"{module_name}.{function_name}"
            match_names = {
                function_name,
                actual_name,
                label,
                f"{module_name}.{actual_name}",
            }
            if wanted is None and not _is_default_semantic_hir_report_function(
                function_name, actual_name, decl
            ):
                continue
            if wanted is not None and not (wanted & match_names):
                continue
            matched.update(match_names)
            found[label] = (item, decl)
    if wanted is not None:
        missing = sorted(wanted - matched)
        if missing:
            raise ValueError(
                f"semantic HIR report modules are missing function(s): {', '.join(missing)}"
            )
    return found


def _is_default_semantic_hir_report_function(
    function_name: str, actual_name: str, function: object
) -> bool:
    typed_function = cast(HIRFunctionContract, function)
    if actual_name != function_name:
        return False
    if typed_function.captured_vars:
        return False
    if typed_function.is_interface_abi:
        return False
    if function_name == "print":
        return False
    body = typed_function.body
    return any(
        (return_stmt := cast(HIRReturnContract, stmt)).value is not None
        and has_resolved_type(return_stmt.value)
        for stmt in semantic_hir_return_statements(body)
    )


def semantic_hir_return_statements(statements: Iterable[object]) -> tuple[object, ...]:
    """Recursively extract return statements from semantic HIR control flow."""
    returns: list[object] = []
    for stmt in statements:
        kind = type(stmt).__name__
        if kind == "HirReturn":
            returns.append(stmt)
        elif kind == "HirIf":
            typed_stmt = cast(HIRIfContract, stmt)
            returns.extend(semantic_hir_return_statements(typed_stmt.then_body))
            for _, body in typed_stmt.elif_clauses:
                returns.extend(semantic_hir_return_statements(body))
            returns.extend(semantic_hir_return_statements(typed_stmt.else_body or ()))
        elif kind in {"HirWhile", "HirFor"}:
            returns.extend(
                semantic_hir_return_statements(cast(HIRLoopContract, stmt).body)
            )
        elif kind == "HirMatch":
            for case in cast(HIRMatchContract, stmt).cases:
                returns.extend(
                    semantic_hir_return_statements(
                        cast(HIRMatchCaseContract, case).body
                    )
                )
        elif kind == "HirTry":
            typed_stmt = cast(HIRTryContract, stmt)
            returns.extend(semantic_hir_return_statements(typed_stmt.body))
            for _, _, body in typed_stmt.except_clauses:
                returns.extend(semantic_hir_return_statements(body))
            returns.extend(semantic_hir_return_statements(typed_stmt.finally_body))
    return tuple(returns)


def last_semantic_hir_return(
    function: object, *, require_resolved: bool = False
) -> object:
    """Return the last usable semantic HIR return statement of a function."""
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
    return returns[-1]


def _semantic_hir_method_owner(module: object, function: object) -> str | None:
    typed_module = cast(HIRModuleContract, module)
    typed_function = cast(HIRFunctionContract, function)
    function_name = typed_function.source_name or typed_function.name
    actual_name = typed_function.name
    module_order = typed_function.provenance.module_order
    class_member_order = typed_function.provenance.class_member_order
    module_nodes = (*typed_module.body, *typed_module.declarations)
    for class_node in module_nodes:
        if type(class_node).__name__ != "HirClass":
            continue
        typed_class = cast(HIRClassContract, class_node)
        for member in typed_class.members:
            if type(member).__name__ != "HirFunction":
                continue
            if member is function:
                return typed_class.name
    order_matches: list[object] = []
    for class_node in module_nodes:
        if type(class_node).__name__ != "HirClass":
            continue
        typed_class = cast(HIRClassContract, class_node)
        for member in typed_class.members:
            if type(member).__name__ != "HirFunction":
                continue
            typed_member = cast(HIRFunctionContract, member)
            if (
                module_order is not None
                and class_member_order is not None
                and typed_class.provenance.module_order == module_order
                and typed_member.provenance.class_member_order == class_member_order
            ):
                order_matches.append(typed_class)
                break
    if order_matches:
        for class_node in order_matches:
            typed_class = cast(HIRClassContract, class_node)
            if typed_class.is_generic_class_instance:
                return typed_class.name
        return cast(HIRClassContract, order_matches[0]).name
    for class_node in module_nodes:
        if type(class_node).__name__ != "HirClass":
            continue
        typed_class = cast(HIRClassContract, class_node)
        for member in typed_class.members:
            if type(member).__name__ != "HirFunction":
                continue
            typed_member = cast(HIRFunctionContract, member)
            member_name = typed_member.source_name or typed_member.name
            member_actual_name = typed_member.name
            if {function_name, actual_name} & {
                member_name,
                member_actual_name,
            }:
                return typed_class.name
    return None


def _semantic_hir_function_initial_env(
    function: object, *, adapter: object, owner_class: str | None = None
) -> TypeEnv:
    typed_function = cast(HIRFunctionContract, function)
    typed_adapter = cast(HIRAdapterContract, adapter)
    env = TypeEnv()
    for param in typed_function.params:
        function_param = typed_adapter.adapt_param(param)
        if (
            owner_class is not None
            and function_param.name == "self"
            and function_param.annotation is None
        ):
            function_param = FunctionParam("self", owner_class, function_param.default)
        origin = f"parameter {function_param.name}"
        if function_param.annotation is None:
            env = env.assign(
                function_param.name,
                AbstractValue.unknown(origin=origin),
                scope="param",
            )
            continue
        annotation = (
            f"dict[str, {function_param.annotation}]"
            if function_param.is_kwargs
            else function_param.annotation
        )
        value = AbstractValue.of_type(
            annotation,
            param_ref_targets=(
                (function_param.name,)
                if _semantic_hir_param_annotation_is_ref_boundary(annotation)
                else ()
            ),
            origin=origin,
        )
        param_const = _semantic_hir_param_static_array_slots(annotation)
        if param_const is not None:
            value = replace(value, const_value=param_const)
        env = env.assign(
            function_param.name,
            value,
            declared_type=annotation,
            storage_type=annotation,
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
    adapted_statements: list[Stmt] | None = None,
) -> TypeFlowResult:
    """Analyze a semantic HIR function with TypeFlow and return the result."""
    typed_module = cast(HIRModuleContract, module)
    typed_function = cast(HIRFunctionContract, function)
    typed_adapter = cast(HIRAdapterContract, adapter)
    initial_env = _semantic_hir_function_initial_env(
        function,
        adapter=adapter,
        owner_class=_semantic_hir_method_owner(module, function),
    )
    statements = (
        adapted_statements
        if adapted_statements is not None
        else typed_adapter.adapt_stmts(typed_function.body)
    )
    if incremental_session is not None:
        return incremental_session.analyze_module(
            typed_module.name,
            statements,
            initial_env=initial_env,
        ).result
    modules = semantic_hir_report_modules(module)
    engine_factory = cast(TypeFlowEngineFactory, cast(object, TypeFlowEngine))
    engine: TypeFlowEngineAPI = engine_factory(
        modules=tuple(typed_adapter.adapt_module(item) for item in modules),
        classes=(
            *tuple(builtin_classes),
            *(
                class_def
                for item in modules
                for class_def in typed_adapter.adapt_classes(item)
            ),
        ),
        functions=tuple(builtin_functions),
        interfaces=tuple(
            interface
            for item in modules
            for interface in typed_adapter.adapt_protocols(item)
        ),
    )
    return engine.analyze_module(
        typed_module.name,
        statements,
        initial_env=initial_env,
    )
