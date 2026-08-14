"""cy_bridge 的第 1 个函数职责分片。"""

from __future__ import annotations

import os
from collections.abc import Iterable

import typeflow.cy_bridge as _cy_bridge

__all__: list[str] = []

from typeflow.adapters import CyHIRAdapter
from typeflow.classes import ClassDef, FieldDef
from typeflow.cy_bridge import (
    BUILTIN_EXCEPTIONS,
    CY_TYPEFLOW_RETURN_GATE_ENV,
    CY_TYPEFLOW_RETURN_GATE_MODES,
    CyTypeFlowBridgeError,
    CyTypeFlowReturnGateResult,
    exception_matches,
)
from typeflow.functions import FunctionDef, FunctionParam
from typeflow.model import FieldAssign, Literal, Name
from typeflow.reporting import (
    semantic_hir_report_return_batch_report,
    semantic_hir_return_enforcement_plan,
    semantic_hir_return_statements,
)
from typeflow.types import TypeKind, parse_type


def normalize_cy_typeflow_return_gate_mode(mode: str | None) -> str:
    if mode is None:
        mode = os.environ.get(CY_TYPEFLOW_RETURN_GATE_ENV, "off")
    normalized = str(mode).strip().lower()
    if normalized not in CY_TYPEFLOW_RETURN_GATE_MODES:
        known = ", ".join(CY_TYPEFLOW_RETURN_GATE_MODES)
        raise CyTypeFlowBridgeError(f"unknown Cy TypeFlow return gate mode {mode!r}; expected one of: {known}")
    return normalized

def audit_cy_semantic_hir_returns(
    module: object,
    *,
    function_names: Iterable[str] | None = None,
    include_imported: bool = True,
    continue_on_error: bool = True,
) -> CyTypeFlowReturnGateResult:
    adapter = CyHIRAdapter()
    builtin_classes = cy_typeflow_builtin_exception_classes()
    builtin_functions = cy_typeflow_runtime_intrinsic_functions()
    # 通过公共门面解析协作者，保留测试和宿主对门面符号的替换能力。
    incremental_session = _cy_bridge.semantic_hir_typeflow_incremental_session(
        module,
        adapter=adapter,
        builtin_classes=builtin_classes,
        builtin_functions=builtin_functions,
    )
    report = semantic_hir_report_return_batch_report(
        module,
        adapter=adapter,
        function_names=function_names,
        include_imported=include_imported,
        builtin_classes=builtin_classes,
        builtin_functions=builtin_functions,
        continue_on_error=continue_on_error,
        incremental_session=incremental_session,
        include_all_return_sites=True,
    )
    return CyTypeFlowReturnGateResult(
        "audit",
        report,
        semantic_hir_return_enforcement_plan(report),
    )

def _cy_typeflow_bootstrap_functions(module: object) -> tuple[tuple[str, object], ...]:
    result: list[tuple[str, object]] = []
    seen: set[int] = set()
    module_name = getattr(module, "name", "<module>")

    def add_function(function: object, *, owner: str | None = None) -> None:
        marker = id(function)
        if marker in seen:
            return
        seen.add(marker)
        function_name = getattr(function, "source_name", None) or getattr(function, "name", "<function>")
        if function_name == "print":
            return
        if getattr(function, "is_ellipsis_body", False):
            return
        if getattr(function, "is_interface_abi", False):
            return
        prefix = f"{module_name}.{owner}." if owner else f"{module_name}."
        result.append((prefix + function_name, function))

    for decl in getattr(module, "declarations", ()):
        if type(decl).__name__ == "HirFunction":
            add_function(decl)
        elif type(decl).__name__ == "HirClass":
            owner = getattr(decl, "name", None)
            for member in getattr(decl, "members", ()):
                if type(member).__name__ == "HirFunction":
                    add_function(member, owner=owner)
    return tuple(result)

def _cy_typeflow_has_value_return(function: object) -> bool:
    return any(getattr(stmt, "value", None) is not None for stmt in semantic_hir_return_statements(getattr(function, "body", ())))

def _cy_typeflow_local_var_decls(function: object) -> tuple[object, ...]:
    return _cy_typeflow_local_var_decls_from_statements(getattr(function, "body", ()) or ())

def _cy_typeflow_local_var_decls_from_statements(statements: Iterable[object]) -> tuple[object, ...]:
    result: list[object] = []
    for stmt in statements:
        kind = type(stmt).__name__
        if kind == "HirVarDecl":
            if getattr(stmt, "type_annotation", None) is None and getattr(stmt, "initializer", None) is not None:
                result.append(stmt)
            continue
        if kind == "HirIf":
            result.extend(_cy_typeflow_local_var_decls_from_statements(getattr(stmt, "then_body", ()) or ()))
            for _cond, body in getattr(stmt, "elif_clauses", ()) or ():
                result.extend(_cy_typeflow_local_var_decls_from_statements(body or ()))
            result.extend(_cy_typeflow_local_var_decls_from_statements(getattr(stmt, "else_body", ()) or ()))
            continue
        if kind in {"HirWhile", "HirFor"}:
            result.extend(_cy_typeflow_local_var_decls_from_statements(getattr(stmt, "body", ()) or ()))
            continue
        if kind == "HirMatch":
            for case in getattr(stmt, "cases", ()) or ():
                result.extend(_cy_typeflow_local_var_decls_from_statements(getattr(case, "body", ()) or ()))
            continue
        if kind == "HirTry":
            result.extend(_cy_typeflow_local_var_decls_from_statements(getattr(stmt, "body", ()) or ()))
            for _exc_type, _as_name, body in getattr(stmt, "except_clauses", ()) or ():
                result.extend(_cy_typeflow_local_var_decls_from_statements(body or ()))
            result.extend(_cy_typeflow_local_var_decls_from_statements(getattr(stmt, "finally_body", ()) or ()))
    return tuple(result)

def _cy_typeflow_result_binding(typeflow_result: object, name: str) -> object | None:
    for env_name in ("return_env", "env"):
        env = getattr(typeflow_result, env_name, None)
        if env is None:
            continue
        binding = env.lookup(name)
        if binding is not None:
            return binding
    return None

def _cy_typeflow_bootstrap_local_storage_type(typeflow_type: str | None) -> bool:
    if not typeflow_type or typeflow_type in {"unknown", "never"}:
        return False
    try:
        parsed = parse_type(typeflow_type)
    except ValueError:
        return False
    return parsed.kind == TypeKind.VARIANT and len(parsed.args) > 1

def cy_typeflow_builtin_exception_classes() -> tuple[ClassDef, ...]:
    result: list[ClassDef] = []
    record_fields = (
        FieldDef("message", "str"),
        FieldDef("type_id", "type[BaseException]"),
        FieldDef("payload", "uref"),
    )
    for name in sorted(BUILTIN_EXCEPTIONS):
        if name == "BaseException":
            bases = ()
        elif name in {"Exception", "StopIteration"}:
            bases = ("BaseException",)
        elif exception_matches(name, "Exception"):
            bases = ("Exception",)
        else:
            bases = ("BaseException",)
        init = FunctionDef(
            "__init__",
            params=(
                FunctionParam("self", name),
                FunctionParam("message", "str", default=Literal("")),
            ),
            body=(FieldAssign(Name("self"), "message", Name("message")),),
            return_annotation="NoneType",
        )
        result.append(ClassDef(name, fields=record_fields, methods=(init,), bases=bases))
    result.append(ClassDef("ExceptionRecord", fields=record_fields, bases=("BaseException",)))
    return tuple(result)

def cy_typeflow_runtime_intrinsic_functions() -> tuple[FunctionDef, ...]:
    return (
        FunctionDef(
            "_print",
            params=(FunctionParam("value", "str"),),
            body=(),
            return_annotation="NoneType",
            external=True,
        ),
        FunctionDef(
            "_time",
            params=(),
            body=(),
            return_annotation="float64",
            external=True,
        ),
    )

def _split_type_args(text: str) -> list[str]:
    if not text.strip():
        return []
    result: list[str] = []
    depth = 0
    start = 0
    for index, char in enumerate(text):
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
        elif char == "," and depth == 0:
            result.append(text[start:index].strip())
            start = index + 1
    result.append(text[start:].strip())
    return result
