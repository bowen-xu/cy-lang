"""Cy semantic-HIR bridge for TypeFlow compiler-entry auditing."""

from __future__ import annotations

from dataclasses import dataclass
import os
from typing import Iterable

from typeflow.adapters import CyHIRAdapter
from typeflow.classes import ClassDef, FieldDef
from typeflow.functions import FunctionDef, FunctionParam
from typeflow.model import FieldAssign, Literal, Name
from typeflow.reporting import (
    SemanticHIRBatchFailure,
    SemanticHIRBatchReport,
    SemanticHIREnforcementPlan,
    analyze_semantic_hir_function_with_typeflow,
    semantic_hir_report_return_batch_report,
    semantic_hir_return_statements,
    semantic_hir_return_enforcement_plan,
    semantic_hir_typeflow_incremental_session,
)
from typeflow.types import TypeKey, TypeKind, parse_type

try:
    from cyc.exceptions import BUILTIN_EXCEPTIONS, exception_matches
except Exception:  # pragma: no cover - keeps the bridge importable outside Cy.
    BUILTIN_EXCEPTIONS = frozenset()

    def exception_matches(name: str, base: str) -> bool:
        return False


CY_TYPEFLOW_RETURN_GATE_MODES = ("off", "audit", "enforce", "apply")
CY_TYPEFLOW_RETURN_GATE_ENV = "CY_TYPEFLOW_RETURN_GATE"
CY_TYPEFLOW_RETURN_GATE_APPLY_MAX_ITERATIONS = 8


class CyTypeFlowBridgeError(Exception):
    pass


class CyTypeFlowEnforcementError(CyTypeFlowBridgeError):
    def __init__(self, result: "CyTypeFlowReturnGateResult"):
        self.result = result
        super().__init__(result.format_failure_message())


@dataclass(frozen=True)
class CyTypeFlowReturnGateResult:
    mode: str
    report: SemanticHIRBatchReport
    enforcement_plan: SemanticHIREnforcementPlan
    applied_write_count: int = 0

    @property
    def failure_count(self) -> int:
        return self.report.failure_count

    @property
    def violation_count(self) -> int:
        return self.enforcement_plan.violation_count

    @property
    def has_blocking_issue(self) -> bool:
        return self.failure_count > 0 or self.violation_count > 0

    @property
    def apply_blocking_count(self) -> int:
        return sum(
            1
            for decision in self.enforcement_plan.decisions
            if decision.is_violation and not decision.can_apply
        )

    @property
    def has_apply_blocking_issue(self) -> bool:
        return self.failure_count > 0 or self.apply_blocking_count > 0

    def counts(self) -> dict[str, int]:
        counts = dict(self.enforcement_plan.counts())
        if self.failure_count:
            counts["analysis_failure"] = self.failure_count
        if self.applied_write_count:
            counts["applied_write"] = self.applied_write_count
        return counts

    def format_failure_message(self) -> str:
        parts = [
            "TypeFlow return enforcement failed",
            f"failures={self.failure_count}",
            f"violations={self.violation_count}",
            f"applied_writes={self.applied_write_count}",
        ]
        details = []
        for failure in self.report.failures[:3]:
            details.append(_format_failure(failure))
        for decision in self.enforcement_plan.decisions:
            if not decision.is_violation:
                continue
            details.append(
                f"{decision.label}: {decision.enforcement_status} "
                f"current={decision.current_type} typeflow={decision.typeflow_type}"
            )
            if len(details) >= 6:
                break
        if details:
            parts.append("; ".join(details))
        return ": ".join(parts)


@dataclass(frozen=True)
class CyTypeFlowReturnBootstrapDecision:
    label: str
    function: object
    typeflow_type: str
    status: str
    reason: str = ""
    target_node: object | None = None
    target_attribute: str = "return_type"

    @property
    def applied(self) -> bool:
        return self.status == "applied"


@dataclass(frozen=True)
class CyTypeFlowReturnBootstrapResult:
    decisions: tuple[CyTypeFlowReturnBootstrapDecision, ...]

    @property
    def applied_count(self) -> int:
        return sum(1 for decision in self.decisions if decision.applied)

    @property
    def skipped_count(self) -> int:
        return sum(1 for decision in self.decisions if decision.status == "skipped")

    @property
    def failed_count(self) -> int:
        return sum(1 for decision in self.decisions if decision.status == "failed")

    def counts(self) -> dict[str, int]:
        result: dict[str, int] = {}
        for decision in self.decisions:
            result[decision.status] = result.get(decision.status, 0) + 1
        return result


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
    incremental_session = semantic_hir_typeflow_incremental_session(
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


def apply_cy_typeflow_missing_return_type_bootstrap(
    module: object,
    *,
    function_names: Iterable[str] | None = None,
    continue_on_error: bool = True,
) -> CyTypeFlowReturnBootstrapResult:
    """Use TypeFlow to fill missing function return types before Cy TypeInferrer.

    This is intentionally narrower than the return gate: it only writes
    ``HirFunction.return_type`` when Cy has no explicit return annotation and
    TypeFlow produces a concrete, convertible storage type.
    """

    adapter = CyHIRAdapter()
    builtin_classes = cy_typeflow_builtin_exception_classes()
    builtin_functions = cy_typeflow_runtime_intrinsic_functions()
    decisions: list[CyTypeFlowReturnBootstrapDecision] = []
    wanted = set(function_names) if function_names is not None else None
    for label, function in _cy_typeflow_bootstrap_functions(module):
        match_names = {label, getattr(function, "name", ""), getattr(function, "source_name", "") or ""}
        if wanted is not None and not (wanted & match_names):
            continue
        existing_return_type = getattr(function, "return_type", None)
        has_value_return = _cy_typeflow_has_value_return(function)
        local_candidates = _cy_typeflow_local_var_decls(function)
        if not has_value_return and not local_candidates:
            decisions.append(
                CyTypeFlowReturnBootstrapDecision(
                    label,
                    function,
                    "NoneType",
                    "skipped",
                    "function has no value return",
                )
            )
            continue
        try:
            typeflow_result = analyze_semantic_hir_function_with_typeflow(
                module,
                function,
                adapter=adapter,
                builtin_classes=builtin_classes,
                builtin_functions=builtin_functions,
            )
            typeflow_type = typeflow_result.return_type or "never"
            local_decisions = _apply_cy_typeflow_local_variant_bootstrap(
                label,
                function,
                typeflow_result,
                local_candidates=local_candidates,
            )
        except Exception as exc:
            if not continue_on_error:
                raise
            decisions.append(
                CyTypeFlowReturnBootstrapDecision(
                    label,
                    function,
                    "unknown",
                    "failed",
                    f"{type(exc).__name__}: {exc}",
                )
            )
            continue
        decisions.extend(local_decisions)
        if not has_value_return:
            decisions.append(
                CyTypeFlowReturnBootstrapDecision(
                    label,
                    function,
                    typeflow_type,
                    "skipped",
                    "function has no value return",
                )
            )
            continue
        if existing_return_type is not None:
            decisions.append(
                CyTypeFlowReturnBootstrapDecision(
                    label,
                    function,
                    str(existing_return_type),
                    "skipped",
                    "function already has a return annotation",
                )
            )
            continue
        hir_type = cy_hir_type_from_typeflow_type(typeflow_type)
        setattr(function, "return_type", hir_type)
        decisions.append(
            CyTypeFlowReturnBootstrapDecision(
                label,
                function,
                typeflow_type,
                "applied",
                target_node=function,
                target_attribute="return_type",
            )
        )
    return CyTypeFlowReturnBootstrapResult(tuple(decisions))


def run_cy_typeflow_return_gate(
    module: object,
    *,
    mode: str | None = "off",
    function_names: Iterable[str] | None = None,
    include_imported: bool = True,
    continue_on_error: bool = True,
) -> CyTypeFlowReturnGateResult | None:
    normalized = normalize_cy_typeflow_return_gate_mode(mode)
    if normalized == "off":
        return None
    result = audit_cy_semantic_hir_returns(
        module,
        function_names=function_names,
        include_imported=include_imported,
        continue_on_error=continue_on_error,
    )
    result = CyTypeFlowReturnGateResult(normalized, result.report, result.enforcement_plan)
    if normalized == "enforce" and result.has_blocking_issue:
        raise CyTypeFlowEnforcementError(result)
    if normalized == "apply":
        applied_total = 0
        for _ in range(CY_TYPEFLOW_RETURN_GATE_APPLY_MAX_ITERATIONS):
            if result.has_apply_blocking_issue:
                raise CyTypeFlowEnforcementError(
                    CyTypeFlowReturnGateResult(
                        normalized,
                        result.report,
                        result.enforcement_plan,
                        applied_write_count=applied_total,
                    )
                )
            applied = apply_cy_typeflow_return_gate_writes(result)
            applied_total += applied
            if applied == 0:
                result = CyTypeFlowReturnGateResult(
                    normalized,
                    result.report,
                    result.enforcement_plan,
                    applied_write_count=applied_total,
                )
                break
            refreshed = audit_cy_semantic_hir_returns(
                module,
                function_names=function_names,
                include_imported=include_imported,
                continue_on_error=continue_on_error,
            )
            result = CyTypeFlowReturnGateResult(
                normalized,
                refreshed.report,
                refreshed.enforcement_plan,
                applied_write_count=applied_total,
            )
        else:
            raise CyTypeFlowEnforcementError(result)
    return result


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


def _apply_cy_typeflow_local_variant_bootstrap(
    label: str,
    function: object,
    typeflow_result: object,
    *,
    local_candidates: tuple[object, ...] | None = None,
) -> tuple[CyTypeFlowReturnBootstrapDecision, ...]:
    decisions: list[CyTypeFlowReturnBootstrapDecision] = []
    for index, decl in enumerate(local_candidates or _cy_typeflow_local_var_decls(function), start=1):
        binding = _cy_typeflow_result_binding(typeflow_result, getattr(decl, "name", ""))
        if binding is None:
            continue
        typeflow_type = getattr(binding, "storage_type", None)
        if not _cy_typeflow_bootstrap_local_storage_type(typeflow_type):
            continue
        hir_type = cy_hir_type_from_typeflow_type(typeflow_type)
        setattr(decl, "type_annotation", hir_type)
        target = getattr(decl, "_redefined_target", None)
        if type(target).__name__ == "HirVarDecl" and getattr(target, "type_annotation", None) is None:
            setattr(target, "type_annotation", cy_hir_type_from_typeflow_type(typeflow_type))
        decisions.append(
            CyTypeFlowReturnBootstrapDecision(
                f"{label}.{getattr(decl, 'name', '<var>')}#{index}",
                function,
                typeflow_type,
                "applied",
                target_node=decl,
                target_attribute="type_annotation",
            )
        )
    return tuple(decisions)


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


def apply_cy_typeflow_return_gate_writes(
    plan_or_result: SemanticHIREnforcementPlan | CyTypeFlowReturnGateResult,
) -> int:
    plan = (
        plan_or_result.enforcement_plan
        if isinstance(plan_or_result, CyTypeFlowReturnGateResult)
        else plan_or_result
    )
    pending = tuple(decision for decision in plan.decisions if decision.can_apply)
    converted = tuple(
        (decision, cy_hir_type_from_typeflow_type(decision.typeflow_type))
        for decision in pending
    )
    for decision, hir_type in converted:
        setattr(decision.target_node, decision.target_attribute, hir_type)
    return len(converted)


def cy_hir_type_from_typeflow_type(value: TypeKey | str) -> object:
    typ = parse_type(value)
    return _cy_hir_type_from_type_key(typ)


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


def _format_failure(failure: SemanticHIRBatchFailure) -> str:
    return f"{failure.label}: {failure.error_type}: {failure.message}"


def _cy_hir_type_from_type_key(typ: TypeKey) -> object:
    from cyc.hir.nodes import (
        HirArrayType,
        HirConstType,
        HirCrefType,
        HirDictType,
        HirFuncType,
        HirGenericClassType,
        HirIListType,
        HirListType,
        HirPrimitiveType,
        HirRefType,
        HirSetType,
        HirTupleType,
        HirTypeObjectType,
        HirUnionType,
        HirUnresolvedType,
        HirUrefType,
        HirVariantType,
        HirVrefType,
        PrimitiveKind,
    )

    primitive_kinds = {
        "int8": PrimitiveKind.INT8,
        "int16": PrimitiveKind.INT16,
        "int32": PrimitiveKind.INT32,
        "int64": PrimitiveKind.INT64,
        "uint8": PrimitiveKind.UINT8,
        "uint16": PrimitiveKind.UINT16,
        "uint32": PrimitiveKind.UINT32,
        "uint64": PrimitiveKind.UINT64,
        "float32": PrimitiveKind.FLOAT32,
        "float64": PrimitiveKind.FLOAT64,
        "bool": PrimitiveKind.BOOL,
        "str": PrimitiveKind.STR,
        "NoneType": PrimitiveKind.NONETYPE,
    }
    if typ.kind == TypeKind.PRIMITIVE:
        kind = primitive_kinds.get(typ.name or "")
        if kind is None:
            raise CyTypeFlowBridgeError(f"cannot convert unknown primitive TypeFlow type to Cy HIR: {typ}")
        return HirPrimitiveType(kind=kind)
    if typ.kind == TypeKind.CLASS:
        return _cy_hir_class_type_from_type_key(typ, HirGenericClassType, HirUnresolvedType)
    if typ.kind == TypeKind.VARIANT:
        return HirVariantType(members=[_cy_hir_type_from_type_key(arg) for arg in typ.args])
    if typ.kind == TypeKind.UNION_CONSTRAINT:
        return HirUnionType(members=[_cy_hir_type_from_type_key(arg) for arg in typ.args])
    if typ.kind == TypeKind.REF:
        return HirRefType(inner=_single_inner(typ))
    if typ.kind == TypeKind.CREF:
        return HirCrefType(inner=_single_inner(typ))
    if typ.kind == TypeKind.VREF:
        return HirVrefType(inner=_single_inner(typ))
    if typ.kind == TypeKind.UREF:
        if not typ.args:
            return HirUrefType()
        return HirUrefType()
    if typ.kind == TypeKind.LIST:
        return HirListType(inner=_single_inner(typ))
    if typ.kind == TypeKind.ILIST:
        return HirIListType(inner=_single_inner(typ))
    if typ.kind == TypeKind.SET:
        return HirSetType(inner=_single_inner(typ))
    if typ.kind == TypeKind.DICT:
        if len(typ.args) != 2:
            raise CyTypeFlowBridgeError(f"dict TypeFlow type expects 2 arguments: {typ}")
        return HirDictType(
            key=_cy_hir_type_from_type_key(typ.args[0]),
            value=_cy_hir_type_from_type_key(typ.args[1]),
        )
    if typ.kind == TypeKind.TUPLE:
        return HirTupleType(elements=[_cy_hir_type_from_type_key(arg) for arg in typ.args])
    if typ.kind == TypeKind.ARRAY:
        return HirArrayType(inner=_single_inner(typ), size=typ.name or "...")
    if typ.kind == TypeKind.TYPE_OBJECT:
        return HirTypeObjectType(inner=_single_inner(typ))
    if typ.kind == TypeKind.CALLABLE:
        if not typ.args:
            raise CyTypeFlowBridgeError(f"callable TypeFlow type expects return type: {typ}")
        return HirFuncType(
            params=[_cy_hir_type_from_type_key(arg) for arg in typ.args[:-1]],
            return_type=_cy_hir_type_from_type_key(typ.args[-1]),
        )
    raise CyTypeFlowBridgeError(f"cannot convert TypeFlow type to Cy HIR: {typ}")


def _single_inner(typ: TypeKey) -> object:
    if len(typ.args) != 1:
        raise CyTypeFlowBridgeError(f"{typ.kind.value} TypeFlow type expects 1 argument: {typ}")
    return _cy_hir_type_from_type_key(typ.args[0])


def _cy_hir_class_type_from_type_key(typ: TypeKey, generic_class_type, unresolved_type) -> object:
    name = typ.name or ""
    if not name:
        raise CyTypeFlowBridgeError(f"class TypeFlow type is missing a name: {typ}")
    if "[" in name and name.endswith("]"):
        base, args_text = name.split("[", 1)
        args_text = args_text[:-1]
        args = _split_type_args(args_text)
        return generic_class_type(
            name=base,
            type_args=[_cy_hir_type_from_type_key(parse_type(arg)) for arg in args],
        )
    return unresolved_type(name=name)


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
