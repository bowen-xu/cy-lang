"""reporting 的第 1 个函数职责分片。"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

__all__: list[str] = []

from typeflow.classes import ClassDef
from typeflow.domain import AbstractValue, TypeEnv, TypeSet
from typeflow.engine import TypeFlowEngine, TypeFlowResult
from typeflow.functions import FunctionDef, FunctionParam
from typeflow.incremental import TypeFlowIncrementalSession
from typeflow.types import TypeKey, TypeKind, parse_type, type_members_from_storage_type


def semantic_hir_report_modules(module: object) -> tuple[object, ...]:
    """返回用于报告的语义 HIR 模块集合。"""
    report_modules = module.module_metadata.typeflow_report_modules
    return report_modules or (module,)

def semantic_hir_module_functions(
    module: object,
    *,
    names: Iterable[str] | None = None,
) -> dict[str, tuple[object, object]]:
    """按名称收集单个语义 HIR 模块中的函数。"""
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
    """收集当前模块及其导入模块中的报告函数。"""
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
        and getattr(stmt.value, "resolved_type", None) is not None
        for stmt in semantic_hir_return_statements(getattr(function, "body", ()))
    )

def semantic_hir_return_statements(statements: Iterable[object]) -> tuple[object, ...]:
    """递归提取语义 HIR 控制流中的返回语句。"""
    returns: list[object] = []
    for stmt in statements:
        kind = type(stmt).__name__
        if kind == "HirReturn":
            returns.append(stmt)
        elif kind == "HirIf":
            returns.extend(semantic_hir_return_statements(stmt.then_body))
            for _, body in stmt.elif_clauses:
                returns.extend(semantic_hir_return_statements(body))
            returns.extend(semantic_hir_return_statements(stmt.else_body or ()))
        elif kind in {"HirWhile", "HirFor"}:
            returns.extend(semantic_hir_return_statements(stmt.body))
        elif kind == "HirMatch":
            for case in stmt.cases:
                returns.extend(semantic_hir_return_statements(case.body))
        elif kind == "HirTry":
            returns.extend(semantic_hir_return_statements(stmt.body))
            for _, _, body in stmt.except_clauses:
                returns.extend(semantic_hir_return_statements(body))
            returns.extend(semantic_hir_return_statements(stmt.finally_body))
    return tuple(returns)

def last_semantic_hir_return(function: object, *, require_resolved: bool = False) -> object:
    """返回函数最后一个可用的语义 HIR 返回语句。"""
    returns = semantic_hir_return_statements(function.body)
    if require_resolved:
        returns = tuple(
            stmt
            for stmt in returns
            if getattr(stmt, "value", None) is not None
            and getattr(stmt.value, "resolved_type", None) is not None
        )
    if not returns:
        name = getattr(function, "name", "<unknown>")
        suffix = " resolved return expressions" if require_resolved else " return statements"
        raise ValueError(f"function {name} has no{suffix}")
    return returns[-1]

def _semantic_hir_method_owner(module: object, function: object) -> str | None:
    function_name = getattr(function, "source_name", None) or getattr(function, "name", None)
    actual_name = getattr(function, "name", function_name)
    module_order = function.provenance.module_order
    class_member_order = function.provenance.class_member_order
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
                and class_node.provenance.module_order == module_order
                and member.provenance.class_member_order == class_member_order
            ):
                order_matches.append(class_node)
                break
    if order_matches:
        for class_node in order_matches:
            if class_node.is_generic_class_instance:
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
    """使用 TypeFlow 分析一个语义 HIR 函数并返回结果。"""
    initial_env = _semantic_hir_function_initial_env(
        function,
        adapter=adapter,
        owner_class=_semantic_hir_method_owner(module, function),
    )
    statements = adapted_statements if adapted_statements is not None else adapter.adapt_stmts(function.body)
    if incremental_session is not None:
        return incremental_session.analyze_module(
            module.name,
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
        module.name,
        statements,
        initial_env=initial_env,
    )
