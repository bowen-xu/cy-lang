"""MIR unary expression, attribute, and narrowing value lowering."""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, override

__all__: list[str] = ["ExpressionUnaryAndAttributeLoweringMixin"]

from cyc.hir.match_narrowing import match_expr_key
from cyc.hir.nodes import (
    HirAttr,
    HirCrefType,
    HirExpression,
    HirFunction,
    HirNameRef,
    HirPrimitiveType,
    HirRefType,
    HirType,
    HirUnaryOp,
    HirUnresolvedType,
    HirVarDecl,
)
from cyc.mir.expression_contract import (
    INLINE_PRIMITIVE_OPERATOR_KINDS,
    ExpressionLoweringResult,
    mir_hir_type,
)
from cyc.mir.ir import (
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)

if TYPE_CHECKING:
    from cyc.mir.expression_host import ExpressionLoweringContext

    _ExpressionUnaryAndAttributeHost = ExpressionLoweringContext
else:

    class _ExpressionUnaryAndAttributeHost:
        """Empty runtime base class; replaced by the full host contract during static checking."""


class ExpressionUnaryAndAttributeLoweringMixin(_ExpressionUnaryAndAttributeHost, ABC):
    """Lower unary expressions, attribute reads, and match narrowing values."""

    @override
    def _lower_unary_expr(self, expr: HirUnaryOp) -> ExpressionLoweringResult:
        ov, _ = self._lower_expr(expr.operand)
        primitive_target = self._primitive_unary_target(expr)
        if primitive_target is not None:
            v = self._current_func.new_var("uopcall")
            v.type = expr.resolved_type
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.CALL,
                    dest=v,
                    lhs=MirOperand(
                        kind="const",
                        value=primitive_target.c_symbol or primitive_target.name,
                    ),
                    rhs=MirOperand(kind="const", value=[ov]),
                )
            )
            return v, expr.resolved_type
        if self._requires_inline_primitive_unary(expr):
            message = (
                f"operator {expr.op!r} did not resolve to an overload or inline primitive "
                "builtin; direct numeric MIR opcode fallback is reserved for "
                "compiler-internal lowering"
            )
            raise TypeError(message)
        if expr.op == "-":
            v = self._current_func.new_var("neg")
            v.type = expr.resolved_type
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.NEG,
                    dest=v,
                    lhs=MirOperand(kind="var", value=ov),
                )
            )
            return v, expr.resolved_type
        if expr.op == "not":
            v = self._current_func.new_var("not")
            v.type = expr.resolved_type
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.CMP_EQ,
                    dest=v,
                    lhs=MirOperand(kind="var", value=ov),
                    rhs=MirOperand(kind="const", value=0),
                )
            )
            return v, expr.resolved_type
        return ov, expr.resolved_type

    def _requires_inline_primitive_unary(self, expr: HirUnaryOp) -> bool:
        if expr.op not in {"+", "-", "~"}:
            return False
        return self._type_requires_inline_primitive_operator(expr.operand.resolved_type)

    @override
    def _type_requires_inline_primitive_operator(self, typ: HirType | None) -> bool:
        canonical = self._canonical_type(typ)
        return (
            isinstance(canonical, HirPrimitiveType)
            and canonical.kind in INLINE_PRIMITIVE_OPERATOR_KINDS
        )

    @override
    def _lower_attr_expr(self, expr: HirAttr) -> ExpressionLoweringResult:
        function_target = expr.function_value_target
        if isinstance(function_target, HirFunction):
            v = self._current_func.new_var("function_ptr")
            target_type = expr.resolved_type
            if (
                self._callable_target_can_use_clean_abi(function_target)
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
                        value=[
                            self._lowered_function_name(function_target),
                            function_target,
                        ],
                    ),
                )
            )
            return v, expr.resolved_type

        narrowed = self._match_narrowed_expr_var(expr)
        if narrowed is not None:
            return self._lower_match_narrowed_expr_value(expr, narrowed)
        except_field = self._lower_except_exception_attr_expr(expr)
        if except_field is not None:
            return except_field
        narrowed_obj = self._match_narrowed_expr_var(expr.obj)
        if narrowed_obj is not None:
            obj_var = narrowed_obj
        else:
            obj_var = None
        obj_resolved_type = self._canonical_type(self._expr_storage_type_hint(expr.obj))
        if obj_var is not None and isinstance(obj_resolved_type, (HirRefType, HirCrefType)):
            obj_var, _ = self._lower_match_narrowed_expr_value(expr.obj, obj_var)
        elif obj_var is not None:
            pass
        elif self._is_lowerable_lvalue_expr(expr.obj) and isinstance(
            obj_resolved_type, HirUnresolvedType
        ):
            obj_var = self._lower_lvalue_addr(expr.obj)
        elif self._class_name_from_type(obj_resolved_type) is not None:
            obj_var = self._lower_class_value_temp_addr(expr.obj, obj_resolved_type)
        else:
            obj_var, _ = self._lower_expr(expr.obj)
        field_idx = self._get_field_idx(expr)
        v = self._current_func.new_var("field")
        v.type = expr.resolved_type
        gep_var = self._current_func.new_var("gep")
        field_type = self._class_field_type_for_attr(expr) or expr.resolved_type
        gep_var.type = field_type
        class_hint = self._class_hint_for_expr(expr.obj)
        self._apply_class_field_callable_storage_metadata(
            gep_var, class_hint, expr.name, field_type
        )
        self._apply_class_field_callable_storage_metadata(
            v, class_hint, expr.name, field_type
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.GEP,
                dest=gep_var,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(kind="const", value=field_idx),
            )
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=v,
                lhs=MirOperand(kind="var", value=gep_var),
            )
        )
        return v, None

    def _lower_except_exception_attr_expr(
        self,
        expr: HirAttr,
    ) -> ExpressionLoweringResult | None:
        if not isinstance(expr.obj, HirNameRef) or not isinstance(
            expr.obj.resolved_def, HirVarDecl
        ):
            return None
        except_decl = expr.obj.resolved_def
        if not except_decl.is_exception_binding:
            return None
        if self._except_binding_has_object_field(except_decl, expr.name):
            return None
        slots = self._exception_slots_for_binding(except_decl)
        if slots is None:
            return None
        if expr.name == "message":
            return self._load_str(
                slots.message, f"{expr.obj.name}_message_field"
            ), expr.resolved_type
        if expr.name == "type_id":
            return self._load_int64(
                slots.type_id, f"{expr.obj.name}_type_id_field"
            ), expr.resolved_type
        if expr.name == "payload":
            return self._load_payload(
                slots.payload, f"{expr.obj.name}_payload_field"
            ), expr.resolved_type
        return None

    def _except_binding_has_object_field(
        self,
        except_decl: HirVarDecl,
        field_name: str,
    ) -> bool:
        typ = self._canonical_type(
            self._active_except_binding_resolved_type(except_decl)
        )
        if isinstance(typ, (HirRefType, HirCrefType)):
            typ = self._canonical_type(typ.inner)
        if isinstance(typ, HirUnresolvedType) and typ.name in self._class_fields:
            return field_name in self._class_fields.get(typ.name, {})
        return False

    @override
    def _match_narrowed_expr_var(self, expr: HirExpression) -> MirVar | None:
        key = match_expr_key(expr)
        if key is None:
            return None
        for mapping in reversed(self._match_narrowing_stack):
            if key in mapping:
                return mapping[key]
        return None

    @override
    def _lower_match_narrowed_expr_value(
        self,
        expr: HirExpression,
        narrowed: MirVar,
    ) -> ExpressionLoweringResult:
        narrowed_type = mir_hir_type(narrowed)
        if (
            narrowed.type_hint is not None
            and self._class_name_from_type(expr.resolved_type or narrowed_type)
            is not None
        ):
            return narrowed, expr.resolved_type
        v = self._current_func.new_var("match_narrow_load")
        v.type = expr.resolved_type or narrowed_type
        self._copy_callable_storage_abi(v, narrowed)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=v,
                lhs=MirOperand(kind="var", value=narrowed),
            )
        )
        return v, expr.resolved_type
