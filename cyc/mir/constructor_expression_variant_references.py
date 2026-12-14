"""MIR lowering for variant/ref/cref/vref constructor expressions."""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, cast, override

from cyc.hir.nodes import (
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirExpression,
    HirNameRef,
    HirPtrType,
    HirRefExpr,
    HirRefType,
    HirSubscript,
    HirType,
    HirUnsafeCastExpr,
    HirVariantConsExpr,
    HirVrefExpr,
    HirVrefType,
)
from cyc.mir.constructor_expression_host import ConstructorExpressionHost
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.ptr_primitives import emit_ptr_null_trap_if_needed
from cyc.mir.ref_owner_tracking import (
    RefOwnerTrackingHost,
    record_ref_expr_owner,
)
from cyc.mir.variant_contract import resolved_type_object_constructor_cases

if TYPE_CHECKING:
    _ConstructorExpressionHostBase = ConstructorExpressionHost
else:
    class _ConstructorExpressionHostBase:
        pass

__all__: list[str] = ["ConstructorVariantReferenceMixin"]


def _target_comes_from_raw_ptr(
    host: ConstructorExpressionHost,
    target: HirExpression,
) -> bool:
    if isinstance(target, HirSubscript):
        return isinstance(host._canonical_type(target.obj.resolved_type), HirPtrType)
    if isinstance(target, HirCall) and not target.args and not target.kwargs:
        return isinstance(host._canonical_type(target.callee.resolved_type), HirPtrType)
    return False


class ConstructorVariantReferenceMixin(_ConstructorExpressionHostBase, ABC):
    """Lower variant/ref/cref/vref constructors and unsafe casts."""

    @override
    def _lower_variant_constructor(
        self: ConstructorExpressionHost,
        expr: HirVariantConsExpr,
    ) -> tuple[MirVar, HirType | None]:
        """Wrap a selected variant case into an MIR value."""

        value_var, _ = self._lower_expr(expr.value)
        variant_var = self._current_func.new_var("variant")
        variant_var.type = expr.resolved_type
        if (
            self._class_name_from_type(expr.value.resolved_type) is not None
            and not isinstance(expr.value, HirNameRef)
            and all(alloc is not value_var for alloc in self._var_map.values())
        ):
            self._discard_class_cleanup_for_var(value_var)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VARIANT_NEW,
                dest=variant_var,
                lhs=MirOperand(kind="var", value=value_var),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "variant_type": expr.variant_type,
                        "selected_index": expr.selected_index,
                        "value_type": expr.value.resolved_type,
                        "callable_storage_abi": value_var.callable_storage_abi,
                        "callable_abi": value_var.callable_abi,
                        "tuple_elem_callable_abis": value_var.tuple_elem_callable_abis,
                        "tuple_elem_tuple_elem_callable_abis": (
                            value_var.tuple_elem_tuple_elem_callable_abis
                        ),
                    },
                ),
            )
        )
        self._mark_clean_callable_storage_abi(variant_var, expr.resolved_type)
        return variant_var, expr.resolved_type

    @override
    def _lower_ref_constructor(
        self: ConstructorExpressionHost,
        expr: HirRefExpr,
    ) -> tuple[MirVar, HirType | None]:
        """Construct a writable reference and adjust its address to the expected base class."""

        address = self._lower_lvalue_addr(expr.target)
        adjusted = self._adjust_reference_base_addr(
            address,
            expr.target.resolved_type,
            expr.expected_reference_type,
        )
        result = self._ref_like_address_value(adjusted, expr.resolved_type)
        if _target_comes_from_raw_ptr(self, expr.target):
            emit_ptr_null_trap_if_needed(
                cast(FunctionLoweringHost, cast(object, self)),
                result,
            )
        record_ref_expr_owner(
            cast(RefOwnerTrackingHost, cast(object, self)),
            expr,
            address,
            result,
        )
        return result, expr.resolved_type

    @override
    def _lower_cref_constructor(
        self: ConstructorExpressionHost,
        expr: HirCrefExpr,
    ) -> tuple[MirVar, HirType | None]:
        """Construct a read-only reference and adjust its address to the expected base class."""

        address = self._lower_lvalue_addr(expr.target)
        address = self._adjust_reference_base_addr(
            address,
            expr.target.resolved_type,
            expr.expected_reference_type or expr.resolved_type,
        )
        result = self._ref_like_address_value(address, expr.resolved_type)
        if _target_comes_from_raw_ptr(self, expr.target):
            emit_ptr_null_trap_if_needed(
                cast(FunctionLoweringHost, cast(object, self)),
                result,
            )
        return result, expr.resolved_type

    @override
    def _lower_cref_load(
        self: ConstructorExpressionHost,
        expr: HirCrefLoadExpr,
    ) -> tuple[MirVar, HirType | None]:
        """Load a value from a read-only reference and propagate its inner callable ABI."""

        reference_var, _ = self._lower_expr(expr.source)
        value_var = self._current_func.new_var("cref_load")
        value_var.type = expr.resolved_type
        self._apply_ref_inner_callable_storage_abi(
            value_var,
            expr.resolved_type,
            reference_var,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=value_var,
                lhs=MirOperand(kind="var", value=reference_var),
            )
        )
        return value_var, expr.resolved_type

    @override
    def _lower_vref_constructor(
        self: ConstructorExpressionHost,
        expr: HirVrefExpr,
    ) -> tuple[MirVar, HirType | None]:
        """Construct a vref in priority order: owned result, existing slot, or regular expression."""

        target_expr = expr.target

        # 1. Owned results from type-object constructors must go through the closed ABI table first.
        if expr.uses_owned_type_object_constructor_result and isinstance(
            target_expr,
            HirCall,
        ):
            return self._lower_owned_type_object_vref(expr, target_expr)

        # A reference expression evaluates to the target address; its variable slot is not the borrowed object.
        source_type = self._canonical_type(target_expr.resolved_type)
        if isinstance(source_type, HirRefType):
            object_var, _ = self._lower_expr(target_expr)
            return self._emit_vref_construct(expr, object_var, source_type.inner)

        # 2. Prefer reusing an existing address slot for name references to avoid copying the class value again.
        if isinstance(target_expr, HirNameRef):
            object_var = self._var_map.get(target_expr.name)
            if object_var:
                actual_type = target_expr.resolved_type
                return self._emit_vref_construct(expr, object_var, actual_type)

        # 3. A vref to a class subobject must borrow its actual address rather than loading and copying it by value.
        actual_type = target_expr.resolved_type
        if (
            self._class_name_from_type(actual_type) is not None
            and self._is_lowerable_lvalue_expr(target_expr)
        ):
            object_var = self._lower_lvalue_addr(target_expr)
            return self._emit_vref_construct(expr, object_var, actual_type)

        # 4. Lower other expressions normally first, then build the witness from the static concrete type.
        object_var, _ = self._lower_expr(target_expr)
        return self._emit_vref_construct(
            expr,
            object_var,
            target_expr.resolved_type,
        )

    @override
    def _lower_owned_type_object_vref(
        self: ConstructorExpressionHost,
        expr: HirVrefExpr,
        target_call: HirCall,
    ) -> tuple[MirVar, HirType | None]:
        """Construct a dynamic object held by a vref via the closed constructor table."""

        dispatch = target_call.runtime_dispatch
        cases = resolved_type_object_constructor_cases(
            dispatch.interface_type_object_constructor_cases
        )
        target_name = dispatch.type_object_constructor_target_name
        type_object_value, _ = self._lower_expr(target_call.callee)
        table_symbol: str | None = None
        if target_name is not None:
            table_symbol = self._register_type_object_constructor_table(
                target_name=target_name,
                cases=cases,
            )
            dispatch.type_object_constructor_table_symbol = table_symbol
        if not self._can_emit_interface_type_object_constructor_table_call(
            target_call,
            cases,
            table_symbol,
            owned_result=True,
        ):
            target_label = target_name or "interface"
            raise TypeError(
                f"vref[{target_label}](type-object constructor call) cannot be lowered to "
                + "the required closed ABI constructor table: all possible actual "
                + "constructors must share the same normalized closed argument list; "
                + "multi-actual default arguments are supported only when every default "
                + "is the same literal at the same ABI position; constructors that require "
                + "the legacy explicit exception-state ABI are not supported on this "
                + "owned-result vref path"
            )
        owned_slot, _ = self._emit_interface_type_object_owned_constructor_local(
            target_call,
            type_object_value,
            cases,
            table_symbol,
            target_call.resolved_type,
        )
        vref_var = self._current_func.new_var("vref")
        vref_var.type = expr.resolved_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.TYPE_OBJECT_OWNED_RESULT_VREF,
                dest=vref_var,
                lhs=MirOperand(kind="var", value=owned_slot),
                rhs=MirOperand(
                    kind="const",
                    value={"target_type": expr.target_type},
                ),
            )
        )
        return vref_var, expr.resolved_type

    @override
    def _emit_vref_construct(
        self: ConstructorExpressionHost,
        expr: HirVrefExpr,
        object_var: MirVar,
        actual_type: HirType | None,
    ) -> tuple[MirVar, HirType | None]:
        """Emit regular vref construction instructions and record the concrete witness type."""

        vref_var = self._current_func.new_var("vref")
        vref_var.type = expr.resolved_type
        vref_var.vref_actual_type = actual_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VREF_CONSTRUCT,
                dest=vref_var,
                lhs=MirOperand(kind="var", value=object_var),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "target_type": expr.target_type,
                        "actual_type": actual_type,
                    },
                ),
            )
        )
        return vref_var, expr.resolved_type

    @override
    def _lower_unsafe_cast(
        self: ConstructorExpressionHost,
        expr: HirUnsafeCastExpr,
    ) -> tuple[MirVar, HirType | None]:
        """Lower an HIR-validated unsafe cast; a vref requires explicit object address extraction."""

        source_var, _ = self._lower_expr(expr.value)
        if isinstance(expr.value.resolved_type, HirVrefType):
            target_type = self._canonical_type(expr.target_type)
            if not isinstance(target_type, HirRefType):
                raise TypeError("vref unsafe_cast 的目标类型必须是 ref[T]")
            result_var = self._current_func.new_var("vref_obj")
            result_var.type = expr.resolved_type
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.VREF_CALL,
                    dest=result_var,
                    lhs=MirOperand(kind="var", value=source_var),
                    rhs=MirOperand(
                        kind="const",
                        value={
                            "extract_object": True,
                            "target_type": expr.target_type,
                            "target_type_ids": self._vref_unsafe_cast_type_ids(
                                target_type.inner
                            ),
                        },
                    ),
                )
            )
            return result_var, expr.resolved_type
        source_var.type = expr.resolved_type
        return source_var, expr.resolved_type
