"""MIR lowering for static reflection expressions."""

from __future__ import annotations

from typing import Any

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import (
    HirClass,
    HirHasattr,
    HirIsinstance,
    HirNameRef,
    HirPrimitiveType,
    HirTypeExpr,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class ReflectionLoweringMixin:
    """Lower ``isinstance``, ``type(...)``, and ``hasattr`` expressions."""

    def _lower_isinstance_expr(self, expr: HirIsinstance) -> tuple[MirVar, Any]:
        if getattr(expr, "_except_exception_runtime_check", False):
            return self._lower_except_exception_isinstance_expr(expr)
        if getattr(expr, "_exception_record_runtime_check", False):
            return self._lower_exception_record_isinstance_expr(expr)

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

        if isinstance(expr_type, HirVrefType):
            target_type = self._canonical_type(expr.type)
            target_name = getattr(target_type, "name", None)
            protocol_name = self._protocol_type_name(target_type)
            if (
                self._is_runtime_class_type(target_type)
            ) or (
                protocol_name in getattr(self, "_protocols", {})
            ):
                obj_var, _ = self._lower_expr(expr.expr)
                v = self._current_func.new_var("is_inst")
                v.type = expr.resolved_type
                if protocol_name in getattr(self, "_protocols", {}):
                    check_type_ids = self._protocol_runtime_type_ids(target_type)
                else:
                    check_type_ids = self._class_runtime_type_ids(target_type)
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.VREF_CALL,
                    dest=v,
                    lhs=MirOperand(kind="var", value=obj_var),
                    rhs=MirOperand(kind="const", value={
                        "check_type_ids": check_type_ids,
                    }),
                ))
                return v, None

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
        if getattr(expr, "_except_exception_runtime_type", False):
            return self._lower_except_exception_type_expr(expr)
        if getattr(expr, "_exception_record_runtime_type", False):
            return self._lower_exception_record_type_expr(expr)

        if isinstance(expr.expr, HirNameRef):
            target_name = self._type_expr_target_name(expr.expr)
            if (
                target_name in BUILTIN_EXCEPTIONS
                or target_name in getattr(self, "_class_fields", {})
                or target_name in getattr(self, "_protocols", {})
            ):
                type_id = self._type_id(HirUnresolvedType(name=target_name))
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

        if isinstance(expr_type, HirVrefType):
            obj_var, _ = self._lower_expr(expr.expr)
            type_id_var = self._current_func.new_var("vref_type_id")
            type_id_var.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.VREF_CALL,
                dest=type_id_var,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(kind="const", value={"extract_type_id": True}),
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

    def _lower_except_exception_type_expr(self, expr: HirTypeExpr) -> tuple[MirVar, Any]:
        resolved_def = getattr(expr.expr, "resolved_def", None)
        except_decl = resolved_def if isinstance(resolved_def, HirVarDecl) else None
        slots = self._exception_slots_for_binding(except_decl)
        if slots is None:
            raise TypeError("except binding is missing exception type slot")
        return self._load_int64(slots.type_id, f"{expr.expr.name}_runtime_type"), expr.resolved_type

    def _lower_except_exception_isinstance_expr(self, expr: HirIsinstance) -> tuple[MirVar, Any]:
        resolved_def = getattr(expr.expr, "resolved_def", None)
        except_decl = resolved_def if isinstance(resolved_def, HirVarDecl) else None
        slots = self._exception_slots_for_binding(except_decl)
        if slots is None:
            raise TypeError("except binding is missing exception type slot")
        exc_type_value = self._load_int64(slots.type_id, f"{expr.expr.name}_isinstance_type")
        target_name = getattr(self._canonical_type(expr.type), "name", None)
        if target_name is None or (target_name not in BUILTIN_EXCEPTIONS and target_name not in getattr(self, "_class_fields", {})):
            return self._const_bool_reflection_var("is_inst", 0, expr.resolved_type), None
        return self._except_match_var(exc_type_value, target_name), None

    def _type_expr_target_name(self, expr: HirNameRef) -> str:
        target = getattr(expr, "resolved_def", None)
        if isinstance(target, HirVarDecl) and isinstance(
            target.class_alias_target,
            HirClass,
        ):
            return target.class_alias_target.name
        return expr.name

    def _lower_exception_record_type_expr(self, expr: HirTypeExpr) -> tuple[MirVar, Any]:
        record_addr = self._exception_record_addr(expr.expr)
        return self._load_exception_record_field(
            record_addr,
            "type_id",
            "record_runtime_type",
        ), expr.resolved_type

    def _lower_exception_record_isinstance_expr(self, expr: HirIsinstance) -> tuple[MirVar, Any]:
        record_addr = self._exception_record_addr(expr.expr)
        exc_type_value = self._load_exception_record_field(
            record_addr,
            "type_id",
            "record_isinstance_type",
        )
        target_name = getattr(self._canonical_type(expr.type), "name", None)
        if target_name is None or (target_name not in BUILTIN_EXCEPTIONS and target_name not in getattr(self, "_class_fields", {})):
            return self._const_bool_reflection_var("is_inst", 0, expr.resolved_type), None
        return self._except_match_var(exc_type_value, target_name), None

    def _exception_record_addr(self, expr) -> MirVar:
        if self._is_lowerable_lvalue_expr(expr):
            return self._lower_lvalue_addr(expr)
        return self._lower_record_temp_addr(expr)

    def _const_bool_reflection_var(self, name: str, value: int, result_type) -> MirVar:
        result = self._current_func.new_var(name)
        result.type = result_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=result,
            lhs=MirOperand(kind="const", value=value),
            rhs=MirOperand(kind="const", value=0),
        ))
        return result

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

    def _class_runtime_type_ids(self, target_type) -> list[int]:
        target_name = target_type.name
        names = {target_name}
        runtime_names = (
            self._runtime_class_interface_class_names(target_type)
            if self._is_runtime_class_interface_type(target_type)
            else []
        )
        if runtime_names:
            names.update(runtime_names)
        for class_name in sorted(getattr(self, "_classes", {})):
            if self._is_subclass_name(class_name, target_name):
                names.add(class_name)
        ids = [self._type_id(HirUnresolvedType(name=class_name)) for class_name in sorted(names)]
        return ids

    def _protocol_runtime_type_ids(self, target_type) -> list[int]:
        return [
            self._type_id(HirUnresolvedType(name=class_name))
            for class_name in self._runtime_protocol_class_names(target_type)
        ]
