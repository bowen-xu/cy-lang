"""MIR lowering for HIR expressions."""

from __future__ import annotations

from typing import Any

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import *
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class ExpressionLoweringMixin:
    """Lower HIR expressions to MIR values."""

    def _lower_expr(self, expr: HirExpression) -> tuple[MirVar, Any]:
        """Lower expression, return ``(result_var, result_type)``."""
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

        constructor_result = self._lower_constructor_expr(expr)
        if constructor_result is not None:
            return constructor_result

        raise NotImplementedError(f"Unsupported expression during MIR lowering: {type(expr).__name__}")

    def _lower_literal_expr(self, expr: HirLiteral) -> tuple[MirVar, Any]:
        mf = self._current_func
        if expr.kind == "str":
            v = mf.new_var("strlit")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CALL,
                dest=v,
                lhs=MirOperand(kind="const", value="_str_literal"),
                rhs=MirOperand(kind="const", value=[expr.value.encode("utf-8")]),
            ))
            return v, expr.resolved_type

        v = mf.new_var("lit")
        v.type = expr.resolved_type
        value = 0 if expr.kind == "none" else expr.value
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=v,
            lhs=MirOperand(kind="const", value=value, type=expr.resolved_type),
            rhs=MirOperand(kind="const", value=0, type=expr.resolved_type),
        ))
        return v, expr.resolved_type

    def _lower_name_ref_expr(self, expr: HirNameRef) -> tuple[MirVar, Any]:
        for param in self._current_func.params:
            if param.name == f"%{expr.name}":
                return param, None

        alloc = self._var_map.get(expr.name)
        if alloc is None:
            raise NameError(f"Unknown variable during MIR lowering: {expr.name}")
        if getattr(alloc, "type_hint", None):
            return alloc, None
        if isinstance(self._canonical_type(expr.resolved_type or alloc.type), HirArrayType):
            return alloc, expr.resolved_type or alloc.type

        v = self._current_func.new_var("load")
        v.type = expr.resolved_type or alloc.type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=v,
            lhs=MirOperand(kind="var", value=alloc),
        ))
        return v, None

    def _lower_binop_expr(self, expr: HirBinOp) -> tuple[MirVar, Any]:
        if expr.op in ("in", "notin", "not in"):
            return self._lower_membership_expr(expr)
        if self._is_tuple_comparison_expr(expr):
            return self._lower_tuple_comparison_expr(expr)

        mf = self._current_func
        lv, _ = self._lower_expr(expr.left)
        rv, _ = self._lower_expr(expr.right)

        if (
            isinstance(getattr(expr.left, "resolved_type", None), HirRefType)
            and isinstance(getattr(expr.right, "resolved_type", None), HirPrimitiveType)
            and expr.op in ("+", "-")
        ):
            offset = rv
            if expr.op == "-":
                zero = self._make_const_0(mf)
                neg_offset = mf.new_var("ptr_neg")
                neg_offset.type = expr.right.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.SUB,
                    dest=neg_offset,
                    lhs=MirOperand(kind="var", value=zero),
                    rhs=MirOperand(kind="var", value=rv),
                ))
                offset = neg_offset
            v = mf.new_var("ptradd")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.PTR_ADD,
                dest=v,
                lhs=MirOperand(kind="var", value=lv),
                rhs=MirOperand(kind="var", value=offset),
            ))
            return v, expr.resolved_type

        if (
            isinstance(getattr(expr.left, "resolved_type", None), HirRefType)
            and isinstance(getattr(expr.right, "resolved_type", None), HirRefType)
            and expr.op == "-"
        ):
            v = mf.new_var("ptrdiff")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.PTR_DIFF,
                dest=v,
                lhs=MirOperand(kind="var", value=lv),
                rhs=MirOperand(kind="var", value=rv),
            ))
            return v, expr.resolved_type

        lalloc = self._var_map.get(expr.left.name) if isinstance(expr.left, HirNameRef) else None
        if lalloc and getattr(lalloc, "type_hint", None):
            method = self._get_operator_method(expr.op)
            if method:
                mangled = f"{lalloc.type_hint}__{method}"
                v = self._current_func.new_var("opcall")
                v.type = expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.CALL,
                    dest=v,
                    lhs=MirOperand(kind="const", value=mangled),
                    rhs=MirOperand(kind="const", value=[lalloc, rv]),
                ))
                return v, expr.resolved_type

        primitive_target = self._primitive_binop_target(expr)
        if primitive_target:
            v = self._current_func.new_var("popcall")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CALL,
                dest=v,
                lhs=MirOperand(kind="const", value=primitive_target.c_symbol or primitive_target.name),
                rhs=MirOperand(kind="const", value=[lv, rv]),
            ))
            return v, expr.resolved_type

        v = mf.new_var("binop")
        v.type = expr.resolved_type
        self._current_block.instructions.append(MirInstr(
            opcode=self._map_binop(expr.op),
            dest=v,
            lhs=MirOperand(kind="var", value=lv),
            rhs=MirOperand(kind="var", value=rv),
        ))
        return v, expr.resolved_type

    def _lower_membership_expr(self, expr: HirBinOp) -> tuple[MirVar, Any]:
        mf = self._current_func
        container_type = self._canonical_type(expr.right.resolved_type)
        v = mf.new_var("contains")
        v.type = expr.resolved_type
        if self._is_dict_view_type(container_type):
            v = self._lower_dict_view_membership(expr.right, expr.left)
        elif isinstance(container_type, HirListType):
            v = self._lower_list_membership(expr.right, expr.left, container_type)
        elif isinstance(container_type, HirDictType):
            lv, _ = self._lower_expr(expr.left)
            rv, _ = self._lower_expr(expr.right)
            opcode = Opcode.DICT_CONTAINS
            meta = {"key_type": container_type.key, "key": lv}
            self._current_block.instructions.append(MirInstr(
                opcode=opcode,
                dest=v,
                lhs=MirOperand(kind="var", value=rv),
                rhs=MirOperand(kind="const", value=meta),
            ))
        elif isinstance(container_type, HirSetType):
            lv, _ = self._lower_expr(expr.left)
            rv, _ = self._lower_expr(expr.right)
            opcode = Opcode.SET_CONTAINS
            meta = {"elem_type": container_type.inner, "value": lv}
            self._current_block.instructions.append(MirInstr(
                opcode=opcode,
                dest=v,
                lhs=MirOperand(kind="var", value=rv),
                rhs=MirOperand(kind="const", value=meta),
            ))
        else:
            raise NotImplementedError(f"membership lowering not implemented for {container_type}")
        if expr.op not in ("notin", "not in"):
            return v, expr.resolved_type

        neg = mf.new_var("not_contains")
        neg.type = expr.resolved_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_EQ,
            dest=neg,
            lhs=MirOperand(kind="var", value=v),
            rhs=MirOperand(kind="const", value=0),
        ))
        return neg, expr.resolved_type

    def _lower_unary_expr(self, expr: HirUnaryOp) -> tuple[MirVar, Any]:
        ov, _ = self._lower_expr(expr.operand)
        if expr.op == "-":
            v = self._current_func.new_var("neg")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.NEG,
                dest=v,
                lhs=MirOperand(kind="var", value=ov),
            ))
            return v, expr.resolved_type
        if expr.op == "not":
            v = self._current_func.new_var("not")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=v,
                lhs=MirOperand(kind="var", value=ov),
                rhs=MirOperand(kind="const", value=0),
            ))
            return v, expr.resolved_type
        return ov, expr.resolved_type

    def _lower_attr_expr(self, expr: HirAttr) -> tuple[MirVar, Any]:
        obj_resolved_type = self._canonical_type(getattr(expr.obj, "resolved_type", None))
        if self._is_lowerable_lvalue_expr(expr.obj) and isinstance(obj_resolved_type, HirUnresolvedType):
            obj_var = self._lower_lvalue_addr(expr.obj)
        else:
            obj_var, _ = self._lower_expr(expr.obj)
        field_idx = self._get_field_idx(expr)
        v = self._current_func.new_var("field")
        v.type = expr.resolved_type
        gep_var = self._current_func.new_var("gep")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.GEP,
            dest=gep_var,
            lhs=MirOperand(kind="var", value=obj_var),
            rhs=MirOperand(kind="const", value=field_idx),
        ))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=v,
            lhs=MirOperand(kind="var", value=gep_var),
        ))
        return v, None

    def _lower_isinstance_expr(self, expr: HirIsinstance) -> tuple[MirVar, Any]:
        expr_type = self._canonical_type(expr.expr.resolved_type)
        if isinstance(expr_type, HirVariantType):
            obj_var, _ = self._lower_expr(expr.expr)
            target_index = self._variant_member_index(expr_type, expr.type)
            if target_index is None:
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
            result_var = self._current_func.new_var("is_inst")
            result_var.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=result_var,
                lhs=MirOperand(kind="var", value=tag_var),
                rhs=MirOperand(kind="const", value=target_index),
            ))
            return result_var, None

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
                    "type_ids": [self._type_id(member) for member in expr_type.members],
                }),
            ))
            return type_id_var, None

        self._lower_expr(expr.expr)
        type_id = self._type_id(expr.expr.resolved_type)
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

    def _lower_ternary_expr(self, expr: HirTernary) -> tuple[MirVar, Any]:
        mf = self._current_func
        cond_val, _ = self._lower_expr(expr.cond)
        cond_i1 = self._ensure_i1(cond_val)
        tmp_var = mf.new_var("tern_tmp")
        tmp_var.type = expr.resolved_type
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=tmp_var))

        true_block = mf.new_block("tern_true")
        false_block = mf.new_block("tern_false")
        merge_block = mf.new_block("tern_merge")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=cond_i1),
            rhs=MirOperand(kind="const", value=(true_block.label, false_block.label)),
        )

        self._current_block = true_block
        true_val, _ = self._lower_expr(expr.true_val)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=true_val),
            rhs=MirOperand(kind="var", value=tmp_var),
        ))
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(opcode=Opcode.BR, lhs=MirOperand(kind="const", value=merge_block.label))

        self._current_block = false_block
        false_val, _ = self._lower_expr(expr.false_val)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=false_val),
            rhs=MirOperand(kind="var", value=tmp_var),
        ))
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(opcode=Opcode.BR, lhs=MirOperand(kind="const", value=merge_block.label))

        self._current_block = merge_block
        v = self._current_func.new_var("tern")
        v.type = expr.resolved_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=v,
            lhs=MirOperand(kind="var", value=tmp_var),
        ))
        return v, expr.resolved_type

    def _lower_subscript_expr(self, expr: HirSubscript) -> tuple[MirVar, Any]:
        if isinstance(expr.index, HirSlice):
            return self._lower_slice_subscript(expr)
        obj_type = self._canonical_type(expr.obj.resolved_type)
        if isinstance(obj_type, HirTupleType):
            return self._lower_tuple_subscript_value(expr, obj_type)
        elem_addr = self._lower_subscript_addr(expr)
        if elem_addr is not None:
            v = self._current_func.new_var("subscript")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=v,
                lhs=MirOperand(kind="var", value=elem_addr),
            ))
            return v, expr.resolved_type

        obj_var, _ = self._lower_expr(expr.obj)
        idx_var, _ = self._lower_expr(expr.index)
        resolved_getitem = getattr(expr, "resolved_func", None)
        if resolved_getitem is not None:
            return self._emit_sequence_protocol_getitem(
                obj_var,
                idx_var,
                resolved_getitem,
                expr.resolved_type,
            ), expr.resolved_type
        raise NotImplementedError("subscript lowering not implemented for this type")
