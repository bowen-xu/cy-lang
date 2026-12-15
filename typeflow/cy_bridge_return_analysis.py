"""Audit Cy semantic HIR return paths and collect TypeFlow bootstrap inputs."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Iterable
from typing import Protocol, cast

__all__: list[str] = [
    "audit_cy_semantic_hir_returns",
    "cy_typeflow_bootstrap_functions",
    "cy_typeflow_bootstrap_local_storage_type",
    "cy_typeflow_builtin_exception_classes",
    "cy_typeflow_has_value_return",
    "cy_typeflow_local_var_decls",
    "cy_typeflow_local_var_decls_from_statements",
    "cy_typeflow_result_binding",
    "cy_typeflow_runtime_intrinsic_functions",
    "normalize_cy_typeflow_return_gate_mode",
    "split_type_args",
]

from typeflow.adapters import CyHIRAdapter
from typeflow.adapters.metadata import optional_attribute
from typeflow.classes import ClassDef, FieldDef
from typeflow.cy_bridge_context import (
    BUILTIN_EXCEPTIONS,
    CY_TYPEFLOW_RETURN_GATE_ENV,
    CY_TYPEFLOW_RETURN_GATE_MODES,
    CyTypeFlowBridgeError,
    CyTypeFlowReturnGateResult,
    exception_matches,
)
from typeflow.functions import FunctionDef, FunctionParam
from typeflow.incremental import TypeFlowIncrementalSession
from typeflow.model import FieldAssign, Literal, Name
from typeflow.reporting import (
    semantic_hir_report_return_batch_report,
    semantic_hir_return_enforcement_plan,
    semantic_hir_return_statements,
    semantic_hir_typeflow_incremental_session,
)
from typeflow.reporting_hir_contract import (
    HIRClassContract,
    HIRFunctionContract,
    HIRIfContract,
    HIRLoopContract,
    HIRMatchCaseContract,
    HIRMatchContract,
    HIRModuleContract,
    HIRReturnContract,
    HIRTryContract,
    HIRVarDeclContract,
)
from typeflow.types import TypeKind, parse_type


class _TypeFlowResultLike(Protocol):
    return_env: _ReturnEnvironmentLike | None


class _ReturnEnvironmentLike(Protocol):
    def lookup(self, name: str) -> object | None:
        """Return the binding for one local name when present."""


_IncrementalSessionFactory = Callable[..., TypeFlowIncrementalSession]


def _incremental_session_factory() -> _IncrementalSessionFactory:
    """Resolve the facade patch seam without importing the facade statically."""

    bridge_module = sys.modules.get("typeflow.cy_bridge")
    if bridge_module is None:
        return semantic_hir_typeflow_incremental_session
    candidate = cast(
        object,
        vars(bridge_module).get(
            "semantic_hir_typeflow_incremental_session",
            semantic_hir_typeflow_incremental_session,
        ),
    )
    if callable(candidate):
        return cast(_IncrementalSessionFactory, candidate)
    return semantic_hir_typeflow_incremental_session


def normalize_cy_typeflow_return_gate_mode(mode: str | None) -> str:
    """Normalize the Cy TypeFlow return gate mode."""
    if mode is None:
        mode = os.environ.get(CY_TYPEFLOW_RETURN_GATE_ENV, "off")
    normalized = str(mode).strip().lower()
    if normalized not in CY_TYPEFLOW_RETURN_GATE_MODES:
        known = ", ".join(CY_TYPEFLOW_RETURN_GATE_MODES)
        raise CyTypeFlowBridgeError(
            f"unknown Cy TypeFlow return gate mode {mode!r}; expected one of: {known}"
        )
    return normalized


def audit_cy_semantic_hir_returns(
    module: object,
    *,
    function_names: Iterable[str] | None = None,
    include_imported: bool = True,
    continue_on_error: bool = True,
) -> CyTypeFlowReturnGateResult:
    """Audit semantic HIR return types and produce enforcement results."""
    adapter = CyHIRAdapter()
    builtin_classes = cy_typeflow_builtin_exception_classes()
    builtin_functions = cy_typeflow_runtime_intrinsic_functions()
    # Resolve collaborators via the public facade so tests and hosts can override facade symbols.
    incremental_session = _incremental_session_factory()(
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


def cy_typeflow_bootstrap_functions(module: object) -> tuple[tuple[str, object], ...]:
    """Provide the cy_typeflow_bootstrap_functions operation for the Cy TypeFlow bridge."""
    typed_module = cast(HIRModuleContract, module)
    result: list[tuple[str, object]] = []
    seen: set[int] = set()
    module_name = typed_module.name

    def add_function(function: object, *, owner: str | None = None) -> None:
        """Provide the add_function operation for the Cy TypeFlow bridge."""
        typed_function = cast(HIRFunctionContract, function)
        marker = id(function)
        if marker in seen:
            return
        seen.add(marker)
        function_name = (
            typed_function.source_name or typed_function.name or "<function>"
        )
        if function_name == "print":
            return
        if typed_function.is_ellipsis_body:
            return
        if typed_function.is_interface_abi:
            return
        prefix = f"{module_name}.{owner}." if owner else f"{module_name}."
        result.append((prefix + function_name, function))

    for decl in typed_module.declarations:
        provenance = optional_attribute(decl, "provenance", None)
        if bool(optional_attribute(provenance, "is_std_prelude", False)):
            continue
        if type(decl).__name__ == "HirFunction":
            add_function(decl)
        elif type(decl).__name__ == "HirClass":
            typed_class = cast(HIRClassContract, decl)
            owner = typed_class.name
            for member in typed_class.members:
                if type(member).__name__ == "HirFunction":
                    add_function(member, owner=owner)
    return tuple(result)


def cy_typeflow_has_value_return(function: object) -> bool:
    """Provide the cy_typeflow_has_value_return operation for the Cy TypeFlow bridge."""
    typed_function = cast(HIRFunctionContract, function)
    return any(
        cast(HIRReturnContract, stmt).value is not None
        for stmt in semantic_hir_return_statements(typed_function.body)
    )


def cy_typeflow_local_var_decls(function: object) -> tuple[object, ...]:
    """Provide the cy_typeflow_local_var_decls operation for the Cy TypeFlow bridge."""
    return cy_typeflow_local_var_decls_from_statements(
        cast(HIRFunctionContract, function).body
    )


def cy_typeflow_local_var_decls_from_statements(
    statements: Iterable[object],
) -> tuple[object, ...]:
    """Provide the cy_typeflow_local_var_decls_from_statements operation for the Cy TypeFlow bridge."""
    result: list[object] = []
    for stmt in statements:
        kind = type(stmt).__name__
        if kind == "HirVarDecl":
            typed_decl = cast(HIRVarDeclContract, stmt)
            if (
                typed_decl.type_annotation is None
                and typed_decl.initializer is not None
            ):
                result.append(stmt)
            continue
        if kind == "HirIf":
            typed_stmt = cast(HIRIfContract, stmt)
            result.extend(
                cy_typeflow_local_var_decls_from_statements(typed_stmt.then_body)
            )
            for _cond, body in typed_stmt.elif_clauses:
                result.extend(cy_typeflow_local_var_decls_from_statements(body or ()))
            result.extend(
                cy_typeflow_local_var_decls_from_statements(typed_stmt.else_body or ())
            )
            continue
        if kind in {"HirWhile", "HirFor"}:
            result.extend(
                cy_typeflow_local_var_decls_from_statements(
                    cast(HIRLoopContract, stmt).body
                )
            )
            continue
        if kind == "HirMatch":
            for case in cast(HIRMatchContract, stmt).cases:
                result.extend(
                    cy_typeflow_local_var_decls_from_statements(
                        cast(HIRMatchCaseContract, case).body
                    )
                )
            continue
        if kind == "HirTry":
            typed_stmt = cast(HIRTryContract, stmt)
            result.extend(cy_typeflow_local_var_decls_from_statements(typed_stmt.body))
            for _exc_type, _as_name, body in typed_stmt.except_clauses:
                result.extend(cy_typeflow_local_var_decls_from_statements(body or ()))
            result.extend(
                cy_typeflow_local_var_decls_from_statements(typed_stmt.finally_body)
            )
    return tuple(result)


def cy_typeflow_result_binding(typeflow_result: object, name: str) -> object | None:
    """Provide the cy_typeflow_result_binding operation for the Cy TypeFlow bridge."""
    return_env = cast(_TypeFlowResultLike, typeflow_result).return_env
    if return_env is not None:
        binding = return_env.lookup(name)
        if binding is not None:
            return binding
    return None


def cy_typeflow_bootstrap_local_storage_type(typeflow_type: str | None) -> bool:
    """Provide the cy_typeflow_bootstrap_local_storage_type operation for the Cy TypeFlow bridge."""
    if not typeflow_type or typeflow_type in {"unknown", "never"}:
        return False
    try:
        parsed = parse_type(typeflow_type)
    except ValueError:
        return False
    return parsed.kind == TypeKind.VARIANT and len(parsed.args) > 1


def cy_typeflow_builtin_exception_classes() -> tuple[ClassDef, ...]:
    """Construct built-in exception class models used by the TypeFlow return gate."""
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
        result.append(
            ClassDef(name, fields=record_fields, methods=(init,), bases=bases)
        )
    result.append(
        ClassDef("ExceptionRecord", fields=record_fields, bases=("BaseException",))
    )
    return tuple(result)


def cy_typeflow_runtime_intrinsic_functions() -> tuple[FunctionDef, ...]:
    """Construct TypeFlow runtime intrinsic function models."""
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


def split_type_args(text: str) -> list[str]:
    """Provide the split_type_args operation for the Cy TypeFlow bridge."""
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
