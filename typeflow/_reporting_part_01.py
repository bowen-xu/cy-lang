"""reporting 的第 1 个函数职责分片。"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from typing import Protocol, cast

__all__: list[str] = []

from typeflow.classes import ClassDef
from typeflow.domain import AbstractValue, TypeEnv, TypeSet
from typeflow.engine import TypeFlowEngine, TypeFlowResult
from typeflow.functions import FunctionDef, FunctionParam
from typeflow.incremental import TypeFlowIncrementalSession
from typeflow.types import TypeKey, TypeKind, parse_type, type_members_from_storage_type


class _HirProvenanceLike(Protocol):
    module_order: int | None
    class_member_order: int | None


class _HirMetadataLike(Protocol):
    typeflow_report_modules: tuple[object, ...]


class _HirModuleLike(Protocol):
    name: str
    declarations: Iterable[object]
    body: Iterable[object]
    module_metadata: _HirMetadataLike


class _HirFunctionLike(Protocol):
    name: str
    source_name: str
    body: Iterable[object]
    params: Iterable[object]
    captured_vars: Iterable[object]
    is_interface_abi: bool
    provenance: _HirProvenanceLike


class _HirClassLike(Protocol):
    name: str
    members: Iterable[object]
    provenance: _HirProvenanceLike
    is_generic_class_instance: bool


class _HirReturnLike(Protocol):
    value: object | None


class _HirResolvedValueLike(Protocol):
    resolved_type: object | None


class _HirIfLike(Protocol):
    then_body: Iterable[object]
    elif_clauses: Iterable[tuple[object, Iterable[object]]]
    else_body: Iterable[object] | None


class _HirLoopLike(Protocol):
    body: Iterable[object]


class _HirMatchLike(Protocol):
    cases: Iterable[object]


class _HirMatchCaseLike(Protocol):
    body: Iterable[object]


class _HirTryLike(Protocol):
    body: Iterable[object]
    except_clauses: Iterable[tuple[str, str | None, Iterable[object]]]
    finally_body: Iterable[object]


class _HirAdapterLike(Protocol):
    def adapt_param(self, node: object) -> FunctionParam:
        """将 HIR 参数转换为 TypeFlow 参数。"""
        ...

    def adapt_stmts(self, nodes: Iterable[object]) -> list[object]:
        """将 HIR 语句转换为 TypeFlow 语句。"""
        ...

    def adapt_module(self, node: object) -> object:
        """将 HIR 模块转换为 TypeFlow 模块。"""
        ...

    def adapt_classes(self, node: object) -> Iterable[object]:
        """返回模块中的 TypeFlow 类定义。"""
        ...

    def adapt_protocols(self, node: object) -> Iterable[object]:
        """返回模块中的 TypeFlow 协议定义。"""
        ...


def _has_resolved_hir_type(value: object | None) -> bool:
    if value is None:
        return False
    try:
        return cast(_HirResolvedValueLike, value).resolved_type is not None
    except AttributeError:
        return False


def semantic_hir_report_modules(module: object) -> tuple[object, ...]:
    """返回用于报告的语义 HIR 模块集合。"""
    typed_module = cast(_HirModuleLike, module)
    report_modules = typed_module.module_metadata.typeflow_report_modules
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
    typed_module = cast(_HirModuleLike, module)
    module_name = typed_module.name
    for decl in typed_module.declarations:
        if type(decl).__name__ != "HirFunction":
            continue
        typed_decl = cast(_HirFunctionLike, decl)
        function_name = typed_decl.source_name or typed_decl.name
        actual_name = typed_decl.name or function_name
        if wanted is not None and function_name not in wanted and actual_name not in wanted:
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
    """收集当前模块及其导入模块中的报告函数。"""
    wanted = set(names) if names is not None else None
    modules = semantic_hir_report_modules(module) if include_imported else (module,)
    found: dict[str, tuple[object, object]] = {}
    matched: set[str] = set()
    for item in modules:
        typed_item = cast(_HirModuleLike, item)
        module_name = typed_item.name
        for decl in typed_item.declarations:
            if type(decl).__name__ != "HirFunction":
                continue
            typed_decl = cast(_HirFunctionLike, decl)
            function_name = typed_decl.source_name or typed_decl.name
            actual_name = typed_decl.name or function_name
            label = f"{module_name}.{function_name}"
            match_names = {function_name, actual_name, label, f"{module_name}.{actual_name}"}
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
    typed_function = cast(_HirFunctionLike, function)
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
        (return_stmt := cast(_HirReturnLike, stmt)).value is not None
        and _has_resolved_hir_type(return_stmt.value)
        for stmt in semantic_hir_return_statements(body)
    )

def semantic_hir_return_statements(statements: Iterable[object]) -> tuple[object, ...]:
    """递归提取语义 HIR 控制流中的返回语句。"""
    returns: list[object] = []
    for stmt in statements:
        kind = type(stmt).__name__
        if kind == "HirReturn":
            returns.append(stmt)
        elif kind == "HirIf":
            typed_stmt = cast(_HirIfLike, stmt)
            returns.extend(semantic_hir_return_statements(typed_stmt.then_body))
            for _, body in typed_stmt.elif_clauses:
                returns.extend(semantic_hir_return_statements(body))
            returns.extend(semantic_hir_return_statements(typed_stmt.else_body or ()))
        elif kind in {"HirWhile", "HirFor"}:
            returns.extend(semantic_hir_return_statements(cast(_HirLoopLike, stmt).body))
        elif kind == "HirMatch":
            for case in cast(_HirMatchLike, stmt).cases:
                returns.extend(semantic_hir_return_statements(cast(_HirMatchCaseLike, case).body))
        elif kind == "HirTry":
            typed_stmt = cast(_HirTryLike, stmt)
            returns.extend(semantic_hir_return_statements(typed_stmt.body))
            for _, _, body in typed_stmt.except_clauses:
                returns.extend(semantic_hir_return_statements(body))
            returns.extend(semantic_hir_return_statements(typed_stmt.finally_body))
    return tuple(returns)

def last_semantic_hir_return(function: object, *, require_resolved: bool = False) -> object:
    """返回函数最后一个可用的语义 HIR 返回语句。"""
    typed_function = cast(_HirFunctionLike, function)
    returns = semantic_hir_return_statements(typed_function.body)
    if require_resolved:
        returns = tuple(
            stmt
            for stmt in returns
            if (return_stmt := cast(_HirReturnLike, stmt)).value is not None
            and _has_resolved_hir_type(return_stmt.value)
        )
    if not returns:
        name = typed_function.name
        suffix = " resolved return expressions" if require_resolved else " return statements"
        raise ValueError(f"function {name} has no{suffix}")
    return returns[-1]

def _semantic_hir_method_owner(module: object, function: object) -> str | None:
    typed_module = cast(_HirModuleLike, module)
    typed_function = cast(_HirFunctionLike, function)
    function_name = typed_function.source_name or typed_function.name
    actual_name = typed_function.name or function_name
    module_order = typed_function.provenance.module_order
    class_member_order = typed_function.provenance.class_member_order
    module_nodes = (*typed_module.body, *typed_module.declarations)
    for class_node in module_nodes:
        if type(class_node).__name__ != "HirClass":
            continue
        typed_class = cast(_HirClassLike, class_node)
        for member in typed_class.members:
            if type(member).__name__ != "HirFunction":
                continue
            if member is function:
                return typed_class.name
    order_matches: list[object] = []
    for class_node in module_nodes:
        if type(class_node).__name__ != "HirClass":
            continue
        typed_class = cast(_HirClassLike, class_node)
        for member in typed_class.members:
            if type(member).__name__ != "HirFunction":
                continue
            typed_member = cast(_HirFunctionLike, member)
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
            typed_class = cast(_HirClassLike, class_node)
            if typed_class.is_generic_class_instance:
                return typed_class.name
        return cast(_HirClassLike, order_matches[0]).name
    for class_node in module_nodes:
        if type(class_node).__name__ != "HirClass":
            continue
        typed_class = cast(_HirClassLike, class_node)
        for member in typed_class.members:
            if type(member).__name__ != "HirFunction":
                continue
            typed_member = cast(_HirFunctionLike, member)
            member_name = typed_member.source_name or typed_member.name
            member_actual_name = typed_member.name or member_name
            if function_name is not None and {function_name, actual_name} & {
                member_name,
                member_actual_name,
            }:
                return typed_class.name
    return None

def _semantic_hir_function_initial_env(
    function: object, *, adapter: object, owner_class: str | None = None
) -> TypeEnv:
    typed_function = cast(_HirFunctionLike, function)
    typed_adapter = cast(_HirAdapterLike, adapter)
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
    typed_module = cast(_HirModuleLike, module)
    typed_function = cast(_HirFunctionLike, function)
    typed_adapter = cast(_HirAdapterLike, adapter)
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
    engine = TypeFlowEngine(
        modules=tuple(typed_adapter.adapt_module(item) for item in modules),
        classes=(
            *tuple(builtin_classes),
            *(class_def for item in modules for class_def in typed_adapter.adapt_classes(item)),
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
