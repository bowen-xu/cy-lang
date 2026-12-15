"""Map TypeFlow types and bootstrap results back to Cy semantic HIR."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Protocol, cast

if TYPE_CHECKING:
    from cyc.hir.nodes import HirType

__all__: list[str] = [
    "apply_cy_typeflow_local_variant_bootstrap",
    "apply_cy_typeflow_missing_return_type_bootstrap",
    "cy_hir_class_type_from_type_key",
    "cy_hir_type_from_type_key",
    "cy_hir_type_from_typeflow_type",
    "single_inner",
]

from typeflow.adapters import CyHIRAdapter
from typeflow.adapters.metadata import optional_attribute
from typeflow.cy_bridge_context import (
    CyTypeFlowBridgeError,
    CyTypeFlowReturnBootstrapDecision,
    CyTypeFlowReturnBootstrapResult,
)
from typeflow.engine_model import TypeFlowError
from typeflow.reporting import analyze_semantic_hir_function_with_typeflow
from typeflow.types import TypeKey, TypeKind, parse_type

from .cy_bridge_return_analysis import (
    cy_typeflow_bootstrap_functions,
    cy_typeflow_bootstrap_local_storage_type,
    cy_typeflow_builtin_exception_classes,
    cy_typeflow_has_value_return,
    cy_typeflow_local_var_decls,
    cy_typeflow_result_binding,
    cy_typeflow_runtime_intrinsic_functions,
    split_type_args,
)


class _HIRFunctionTarget(Protocol):
    return_type: object


class _HIRVarDeclTarget(Protocol):
    type_annotation: object
    redefined_target: object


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
    for label, function in cy_typeflow_bootstrap_functions(module):
        match_names = {
            label,
            optional_attribute(function, "name", ""),
            optional_attribute(function, "source_name", "") or "",
        }
        if wanted is not None and not (wanted & match_names):
            continue
        existing_return_type = optional_attribute(function, "return_type", None)
        has_value_return = cy_typeflow_has_value_return(function)
        local_candidates = cy_typeflow_local_var_decls(function)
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
            local_decisions = apply_cy_typeflow_local_variant_bootstrap(
                label,
                function,
                typeflow_result,
                local_candidates=local_candidates,
            )
        except (
            AttributeError,
            CyTypeFlowBridgeError,
            KeyError,
            TypeError,
            TypeFlowError,
            ValueError,
        ) as exc:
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
        cast(_HIRFunctionTarget, function).return_type = hir_type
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


def apply_cy_typeflow_local_variant_bootstrap(
    label: str,
    function: object,
    typeflow_result: object,
    *,
    local_candidates: tuple[object, ...] | None = None,
) -> tuple[CyTypeFlowReturnBootstrapDecision, ...]:
    """Provide the apply_cy_typeflow_local_variant_bootstrap operation for the Cy TypeFlow bridge."""
    decisions: list[CyTypeFlowReturnBootstrapDecision] = []
    for index, decl in enumerate(
        local_candidates or cy_typeflow_local_var_decls(function), start=1
    ):
        decl_name = optional_attribute(decl, "name", "")
        if not isinstance(decl_name, str):
            continue
        binding = cy_typeflow_result_binding(typeflow_result, decl_name)
        if binding is None:
            continue
        typeflow_type = optional_attribute(binding, "storage_type", None)
        if not isinstance(typeflow_type, str):
            continue
        if not cy_typeflow_bootstrap_local_storage_type(typeflow_type):
            continue
        hir_type = cy_hir_type_from_typeflow_type(typeflow_type)
        typed_decl = cast(_HIRVarDeclTarget, decl)
        typed_decl.type_annotation = hir_type
        target = typed_decl.redefined_target
        if (
            type(target).__name__ == "HirVarDecl"
            and optional_attribute(target, "type_annotation", None) is None
        ):
            cast(
                _HIRVarDeclTarget, target
            ).type_annotation = cy_hir_type_from_typeflow_type(typeflow_type)
        decisions.append(
            CyTypeFlowReturnBootstrapDecision(
                f"{label}.{optional_attribute(decl, 'name', '<var>')}#{index}",
                function,
                typeflow_type,
                "applied",
                target_node=decl,
                target_attribute="type_annotation",
            )
        )
    return tuple(decisions)


def cy_hir_type_from_typeflow_type(value: TypeKey | str) -> HirType:
    """Provide the cy_hir_type_from_typeflow_type operation for TypeFlow."""
    typ = parse_type(value)
    return cy_hir_type_from_type_key(typ)


def cy_hir_type_from_type_key(typ: TypeKey) -> HirType:
    """Provide the cy_hir_type_from_type_key operation for the Cy TypeFlow bridge."""
    from cyc.hir.nodes import (
        HirArrayType,
        HirCrefType,
        HirDictType,
        HirFuncType,
        HirGenericClassType,
        HirIListType,
        HirListType,
        HirPrimitiveType,
        HirPtrType,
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
        if typ.name == "str":
            return HirUnresolvedType(name="str")
        kind = primitive_kinds.get(typ.name or "")
        if kind is None:
            raise CyTypeFlowBridgeError(
                f"cannot convert unknown primitive TypeFlow type to Cy HIR: {typ}"
            )
        return HirPrimitiveType(kind=kind)
    if typ.kind == TypeKind.CLASS:
        if (
            typ.name is not None
            and typ.name.startswith("ptr[")
            and typ.name.endswith("]")
        ):
            args = split_type_args(typ.name[4:-1])
            if len(args) == 1:
                return HirPtrType(
                    inner=cy_hir_type_from_type_key(parse_type(args[0]))
                )
        return cy_hir_class_type_from_type_key(
            typ, HirGenericClassType, HirUnresolvedType
        )
    if typ.kind == TypeKind.VARIANT:
        return HirVariantType(
            members=[cy_hir_type_from_type_key(arg) for arg in typ.args]
        )
    if typ.kind == TypeKind.UNION_CONSTRAINT:
        return HirUnionType(
            members=[cy_hir_type_from_type_key(arg) for arg in typ.args]
        )
    if typ.kind == TypeKind.REF:
        return HirRefType(inner=single_inner(typ))
    if typ.kind == TypeKind.CREF:
        return HirCrefType(inner=single_inner(typ))
    if typ.kind == TypeKind.VREF:
        return HirVrefType(inner=single_inner(typ))
    if typ.kind == TypeKind.UREF:
        if not typ.args:
            return HirUrefType()
        return HirUrefType()
    if typ.kind == TypeKind.LIST:
        return HirListType(inner=single_inner(typ))
    if typ.kind == TypeKind.ILIST:
        return HirIListType(inner=single_inner(typ))
    if typ.kind == TypeKind.SET:
        return HirSetType(inner=single_inner(typ))
    if typ.kind == TypeKind.DICT:
        if len(typ.args) != 2:
            raise CyTypeFlowBridgeError(
                f"dict TypeFlow type expects 2 arguments: {typ}"
            )
        return HirDictType(
            key=cy_hir_type_from_type_key(typ.args[0]),
            value=cy_hir_type_from_type_key(typ.args[1]),
        )
    if typ.kind == TypeKind.TUPLE:
        return HirTupleType(
            elements=[cy_hir_type_from_type_key(arg) for arg in typ.args]
        )
    if typ.kind == TypeKind.ARRAY:
        return HirArrayType(inner=single_inner(typ), size=typ.name or "...")
    if typ.kind == TypeKind.TYPE_OBJECT:
        return HirTypeObjectType(inner=single_inner(typ))
    if typ.kind == TypeKind.CALLABLE:
        if not typ.args:
            raise CyTypeFlowBridgeError(
                f"callable TypeFlow type expects return type: {typ}"
            )
        return HirFuncType(
            params=[cy_hir_type_from_type_key(arg) for arg in typ.args[:-1]],
            return_type=cy_hir_type_from_type_key(typ.args[-1]),
        )
    raise CyTypeFlowBridgeError(f"cannot convert TypeFlow type to Cy HIR: {typ}")


def single_inner(typ: TypeKey) -> HirType:
    """Provide the single_inner operation for the Cy TypeFlow bridge."""
    if len(typ.args) != 1:
        raise CyTypeFlowBridgeError(
            f"{typ.kind.value} TypeFlow type expects 1 argument: {typ}"
        )
    return cy_hir_type_from_type_key(typ.args[0])


def cy_hir_class_type_from_type_key(
    typ: TypeKey,
    generic_class_type: Callable[..., HirType],
    unresolved_type: Callable[..., HirType],
) -> HirType:
    """Provide the cy_hir_class_type_from_type_key operation for the Cy TypeFlow bridge."""
    name = typ.name or ""
    if not name:
        raise CyTypeFlowBridgeError(f"class TypeFlow type is missing a name: {typ}")
    if "[" in name and name.endswith("]"):
        base, args_text = name.split("[", 1)
        args_text = args_text[:-1]
        args = split_type_args(args_text)
        return generic_class_type(
            name=base,
            type_args=[cy_hir_type_from_type_key(parse_type(arg)) for arg in args],
        )
    return unresolved_type(name=name)
