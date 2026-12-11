"""MIR expression dispatch and basic value lowering."""

from __future__ import annotations

from abc import ABC
from contextlib import nullcontext
from typing import TYPE_CHECKING, cast, override

__all__: list[str] = ["ExpressionDispatchAndValueLoweringMixin"]

from cyc.hir.nodes import (
    HirArrayType,
    HirAttr,
    HirBinOp,
    HirCall,
    HirClass,
    HirDictType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirHasattr,
    HirIsinstance,
    HirListType,
    HirLiteral,
    HirNameRef,
    HirProtocol,
    HirRefType,
    HirSetType,
    HirSlice,
    HirSubscript,
    HirTernary,
    HirTupleType,
    HirType,
    HirTypeExpr,
    HirTypeObjectType,
    HirUnaryOp,
    HirUnresolvedType,
    HirVarDecl,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.expression_contract import (
    ExpressionLoweringResult,
    SliceConstructionPayload,
    mir_hir_type,
)
from cyc.mir.ir import (
    MirFunction,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)

if TYPE_CHECKING:
    from cyc.mir.expression_host import ExpressionLoweringContext

    _ExpressionDispatchAndValueHost = ExpressionLoweringContext
else:

    class _ExpressionDispatchAndValueHost:
        """Runtime empty base class; replaced by the full host contract during static checking."""


class ExpressionDispatchAndValueLoweringMixin(_ExpressionDispatchAndValueHost, ABC):
    """Dispatch HIR expressions and lower literal, name, and type-object values."""

    @override
    def _lower_expr(self, expression: HirExpression) -> ExpressionLoweringResult:
        """Lower expression, return ``(result_var, result_type)``."""
        active_func = cast(MirFunction | None, self._current_func)
        span_ctx = (
            active_func.push_debug_span(expression.span)
            if active_func is not None
            else nullcontext()
        )
        with span_ctx:
            return self._lower_expr_inner(expression)

    def _lower_expr_inner(self, expression: HirExpression) -> ExpressionLoweringResult:
        expr = expression
        narrowed = self._match_narrowed_expr_var(expr)
        if narrowed is not None:
            return self._lower_match_narrowed_expr_value(expr, narrowed)

        if isinstance(expr, HirLiteral):
            return self._lower_literal_expr(expr)
        if isinstance(expr, HirNameRef):
            return self._lower_name_ref_expr(expr)
        if isinstance(expr, HirBinOp):
            return self._lower_binop_expr(expr)
        if isinstance(expr, HirUnaryOp):
            return self._lower_unary_expr(expr)
        if isinstance(expr, HirCall):
            return self._lower_call_expr(expr)
        if isinstance(expr, HirGenericClassConsExpr):
            fallback = expr.call_metadata.fallback
            if fallback is not None:
                return self._lower_expr(fallback)
            if expr.resolved_call is None:
                raise TypeError(
                    "generic constructor expression is missing its resolved call"
                )
            return self._lower_expr(expr.resolved_call)
        if isinstance(expr, HirGenericClassTypeObjectExpr):
            fallback = expr.subscript_fallback
            if fallback is not None:
                return self._lower_expr(fallback)
            return self._lower_type_object_value(expr.resolved_type)
        if isinstance(expr, HirAttr):
            return self._lower_attr_expr(expr)
        if isinstance(expr, HirIsinstance):
            return self._lower_isinstance_expr(expr)
        if isinstance(expr, HirTypeExpr):
            return self._lower_type_expr(expr)
        if isinstance(expr, HirHasattr):
            return self._lower_hasattr_expr(expr)
        if isinstance(expr, HirTernary):
            return self._lower_ternary_expr(expr)
        if isinstance(expr, HirSubscript):
            return self._lower_subscript_expr(expr)
        if isinstance(expr, HirSlice):
            return self._lower_slice_expr(expr)

        constructor_result = self._lower_constructor_expr(expr)
        if constructor_result is not None:
            return constructor_result

        raise TypeError(
            f"Unsupported expression during MIR lowering: {type(expr).__name__}"
        )

    @override
    def _lower_slice_expr(self, expr: HirSlice) -> ExpressionLoweringResult:
        start_var = self._lower_slice_part(expr.start, 0)
        stop_var = self._lower_slice_part(expr.stop, 0)
        step_var = self._lower_slice_part(expr.step, 1)
        v = self._current_func.new_var("slice")
        result_type = expr.resolved_type or HirUnresolvedType(name="slice")
        v.type = result_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.SLICE_NEW,
                dest=v,
                rhs=MirOperand(
                    kind="const",
                    value=SliceConstructionPayload(
                        start=start_var,
                        stop=stop_var,
                        step=step_var,
                        has_start=expr.start is not None,
                        has_stop=expr.stop is not None,
                        has_step=expr.step is not None,
                    ).as_metadata(),
                ),
            )
        )
        return v, result_type

    @override
    def _lower_literal_expr(self, expr: HirLiteral) -> ExpressionLoweringResult:
        mf = self._current_func
        if expr.kind == "str":
            if not isinstance(expr.value, str):
                raise TypeError("string literal must carry a str value")
            v = mf.new_var("strlit")
            v.type = expr.resolved_type
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.CALL,
                    dest=v,
                    lhs=MirOperand(kind="const", value="_str_literal"),
                    rhs=MirOperand(kind="const", value=[expr.value.encode("utf-8")]),
                )
            )
            return v, expr.resolved_type

        v = mf.new_var("lit")
        v.type = expr.resolved_type
        value = 0 if expr.kind == "none" else expr.value
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=v,
                lhs=MirOperand(kind="const", value=value, type=expr.resolved_type),
                rhs=MirOperand(kind="const", value=0, type=expr.resolved_type),
            )
        )
        return v, expr.resolved_type

    @override
    def _lower_name_ref_expr(self, expr: HirNameRef) -> ExpressionLoweringResult:
        if expr.generic_type_object_type is not None:
            return self._lower_type_object_value(expr.resolved_type)
        resolved = expr.resolved_def
        if isinstance(resolved, HirFunction):
            v = self._current_func.new_var("function_ptr")
            target_type = expr.resolved_type
            if (
                self._callable_target_can_use_clean_abi(resolved)
                and not self._force_legacy_callable_value_active()
            ):
                target_type = self._expected_clean_callable_value_type() or target_type
                v.callable_abi = "clean"
            v.type = target_type
            captured_args: list[MirVar] = []
            by_ref_ids = {id(captured) for captured in resolved.captured_by_ref}
            for captured in resolved.captured_vars:
                captured_expr = HirNameRef(name=captured.name, resolved_def=captured)
                if id(captured) in by_ref_ids:
                    captured_var = self._lower_lvalue_addr(captured_expr)
                else:
                    captured_var, _ = self._lower_expr(captured_expr)
                captured_args.append(captured_var)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.CALL,
                    dest=v,
                    lhs=MirOperand(
                        kind="const",
                        value="_closure_value" if captured_args else "_function_ptr",
                    ),
                    rhs=MirOperand(
                        kind="const",
                        value=[
                            self._lowered_function_name(resolved),
                            resolved,
                            *captured_args,
                        ]
                        if captured_args
                        else [self._lowered_function_name(resolved), resolved],
                    ),
                )
            )
            v.mark_callable_environment_owned(bool(captured_args))
            return v, expr.resolved_type

        is_global = isinstance(resolved, HirVarDecl) and resolved.is_global
        if isinstance(resolved, HirVarDecl) and resolved.is_global:
            alloc = self._module_global_for_decl(resolved)
        else:
            alloc = self._var_map.get(expr.name)
        if (
            alloc is None
            and isinstance(resolved, HirVarDecl)
            and isinstance(resolved.function_alias_target, HirFunction)
        ):
            target = resolved.function_alias_target
            v = self._current_func.new_var("function_ptr")
            target_type = expr.resolved_type
            if (
                self._callable_target_can_use_clean_abi(target)
                and not self._force_legacy_callable_value_active()
            ):
                target_type = self._expected_clean_callable_value_type() or target_type
                v.callable_abi = "clean"
            v.type = target_type
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.CALL,
                    dest=v,
                    lhs=MirOperand(kind="const", value="_function_ptr"),
                    rhs=MirOperand(
                        kind="const",
                        value=[self._lowered_function_name(target), target],
                    ),
                )
            )
            return v, expr.resolved_type

        if isinstance(self._canonical_type(expr.resolved_type), HirTypeObjectType) and (
            isinstance(resolved, (HirClass, HirProtocol))
            or (
                isinstance(resolved, HirVarDecl)
                and isinstance(resolved.class_alias_target, HirClass)
            )
        ):
            return self._lower_type_object_value(
                expr.type_object_actual_type or expr.resolved_type,
            )

        alloc_type = mir_hir_type(alloc) if alloc is not None else None
        if (
            alloc is not None
            and alloc.type_hint is not None
            and self._class_name_from_type(expr.resolved_type or alloc_type) is not None
        ):
            return alloc, None

        expr_storage_type = self._canonical_type(expr.resolved_type or alloc_type)
        aggregate_value_types = (
            HirFuncType,
            HirListType,
            HirDictType,
            HirSetType,
            HirTupleType,
        )
        if (
            not is_global
            and not isinstance(expr_storage_type, aggregate_value_types)
            and not (is_variant_family_type(expr_storage_type))
        ):
            # Parameter entry SSA value is only valid while bound to the entry variable; once a slot is materialized, read from the slot,
            # otherwise assignments, branch merges, and loop backedges would keep observing the stale parameter value.
            for param in self._current_func.params:
                if param.name == f"%{expr.name}" and (alloc is None or alloc is param):
                    if expr.name in self._by_ref_capture_names:
                        break
                    return param, None

        if alloc is None:
            raise NameError(f"Unknown variable during MIR lowering: {expr.name}")

        alloc_type = mir_hir_type(alloc)
        if (
            alloc.type_hint is not None
            and self._class_name_from_type(expr.resolved_type or alloc_type) is not None
        ):
            return alloc, None
        if not is_global and expr.name in self._by_ref_capture_names:
            inner_type = (
                alloc_type.inner
                if isinstance(alloc_type, HirRefType)
                else expr.resolved_type
            )
            v = self._current_func.new_var("load")
            v.type = expr.resolved_type or inner_type
            self._copy_callable_storage_abi(v, alloc)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=v,
                    lhs=MirOperand(kind="var", value=alloc),
                )
            )
            return v, None
        if isinstance(
            self._canonical_type(expr.resolved_type or alloc_type), HirArrayType
        ):
            return alloc, expr.resolved_type or alloc_type

        v = self._current_func.new_var("load")
        v.type = expr.resolved_type or alloc_type
        self._copy_callable_storage_abi(v, alloc)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=v,
                lhs=MirOperand(kind="var", value=alloc),
            )
        )
        return v, None

    @override
    def _lower_type_object_value(self, typ: HirType | None) -> ExpressionLoweringResult:
        type_obj = self._canonical_type(typ)
        if not isinstance(type_obj, HirTypeObjectType):
            raise TypeError(f"Expected type object type, got {typ}")
        v = self._current_func.new_var("type_object")
        v.type = typ
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=v,
                lhs=MirOperand(
                    kind="const", value=self._runtime_type_id(type_obj.inner), type=typ
                ),
                rhs=MirOperand(kind="const", value=0, type=typ),
            )
        )
        return v, typ
