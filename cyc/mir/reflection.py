"""MIR lowering for static reflection expressions."""

from __future__ import annotations

from typing import Any

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import (
    HirHasattr,
    HirIsinstance,
    HirNameRef,
    HirPrimitiveType,
    HirTypeExpr,
    HirUnresolvedType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class ReflectionLoweringMixin:
    """Lower ``isinstance``, ``type(...)``, and ``hasattr`` expressions."""

    def _lower_isinstance_expr(self, expr: HirIsinstance) -> tuple[MirVar, Any]:
        expr_type = self._canonical_type(expr.expr.resolved_type)
        if isinstance(expr_type, HirVariantType):
            obj_var, _ = self._lower_expr(expr.expr)
            target_indexes = self._variant_member_indexes(expr_type, expr.type)
            if not target_indexes:
                result = 0
                v = self._current_func.new_var("is_inst")
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.ADD,
                    dest=v,
                    lhs=MirOperand(kind="const", value=result),
                    rhs=MirOperand(kind="const", value=0),
                ))
                return v, None

            tag_var = self._current_func.new_var("variant_tag")
            tag_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.VARIANT_TAG,
                dest=tag_var,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(kind="const", value={"variant_type": expr_type}),
            ))
            return self._combine_variant_tag_matches(tag_var, target_indexes, expr.resolved_type), None

        self._lower_expr(expr.expr)
        result = 1 if self._type_matches(expr.expr.resolved_type, expr.type) else 0
        v = self._current_func.new_var("is_inst")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=v,
            lhs=MirOperand(kind="const", value=result),
            rhs=MirOperand(kind="const", value=0),
        ))
        return v, None

    def _combine_variant_tag_matches(self, tag_var: MirVar, target_indexes: list[int], result_type) -> MirVar:
        result_var = None
        for target_index in target_indexes:
            tag_match = self._current_func.new_var("is_inst_tag")
            tag_match.type = result_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=tag_match,
                lhs=MirOperand(kind="var", value=tag_var),
                rhs=MirOperand(kind="const", value=target_index),
            ))
            if result_var is None:
                result_var = tag_match
                continue
            combined = self._current_func.new_var("is_inst")
            combined.type = result_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.OR,
                dest=combined,
                lhs=MirOperand(kind="var", value=result_var),
                rhs=MirOperand(kind="var", value=tag_match),
            ))
            result_var = combined
        return result_var

    def _lower_type_expr(self, expr: HirTypeExpr) -> tuple[MirVar, Any]:
        if isinstance(expr.expr, HirNameRef) and expr.expr.name in BUILTIN_EXCEPTIONS:
            type_id = self._type_id(HirUnresolvedType(name=expr.expr.name))
            v = self._current_func.new_var("type_id")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.ADD,
                dest=v,
                lhs=MirOperand(kind="const", value=type_id, type=expr.resolved_type),
                rhs=MirOperand(kind="const", value=0, type=expr.resolved_type),
            ))
            return v, None

        expr_type = self._canonical_type(expr.expr.resolved_type)
        if isinstance(expr_type, HirVariantType):
            obj_var, _ = self._lower_expr(expr.expr)
            type_id_var = self._current_func.new_var("variant_type_id")
            type_id_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.VARIANT_TYPE_ID,
                dest=type_id_var,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(kind="const", value={
                    "variant_type": expr_type,
                    "type_ids": [self._runtime_type_id(member) for member in expr_type.members],
                }),
            ))
            return type_id_var, None

        self._lower_expr(expr.expr)
        type_id = self._runtime_type_id(expr.expr.resolved_type)
        v = self._current_func.new_var("type_id")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=v,
            lhs=MirOperand(kind="const", value=type_id),
            rhs=MirOperand(kind="const", value=0),
        ))
        return v, None

    def _lower_hasattr_expr(self, expr: HirHasattr) -> tuple[MirVar, Any]:
        expr_type = self._canonical_type(expr.obj.resolved_type)
        if isinstance(expr_type, HirVariantType):
            obj_var, _ = self._lower_expr(expr.obj)
            v = self._current_func.new_var("hasattr")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.VARIANT_HASATTR,
                dest=v,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(kind="const", value={
                    "variant_type": expr_type,
                    "member_results": [
                        1 if self._type_has_member(member, expr.name) else 0
                        for member in expr_type.members
                    ],
                }),
            ))
            return v, None

        self._lower_expr(expr.obj)
        result = 1 if self._type_has_member(expr.obj.resolved_type, expr.name) else 0
        v = self._current_func.new_var("hasattr")
        v.type = expr.resolved_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=v,
            lhs=MirOperand(kind="const", value=result),
            rhs=MirOperand(kind="const", value=0),
        ))
        return v, None
