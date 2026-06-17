"""MIR lowering helpers for lvalue addresses and subscript forms."""

from __future__ import annotations

import copy
from typing import Any

from cyc.hir.nodes import *
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class LvalueLoweringMixin:
    """Lower addressable HIR expressions into MIR address variables."""

    def _is_lowerable_lvalue_expr(self, expr: HirExpression) -> bool:
        if isinstance(expr, (HirNameRef, HirAttr, HirSubscript, HirCrefLoadExpr)):
            return True
        if isinstance(expr, HirCall) and not expr.args:
            return isinstance(getattr(expr, "resolved_type", None), HirRefType)
        return False

    def _materialize_owned_subscript_source(
        self,
        value: MirVar,
        typ,
        *,
        transfer_callable_ownership: bool = False,
        transfer_tuple_ownership: bool = False,
    ) -> MirVar:
        typ = self._canonical_type(typ)
        kind = None
        if isinstance(typ, HirListType) and getattr(value, "_list_owned", False):
            kind = "list"
        elif isinstance(typ, HirDictType) and getattr(value, "_dict_owned", False):
            kind = "dict"
        elif isinstance(typ, HirSetType) and getattr(value, "_set_owned", False):
            kind = "set"
        elif isinstance(typ, HirTupleType) and getattr(value, "_tuple_env_owned", False):
            kind = "tuple"
        elif isinstance(typ, HirFuncType) and getattr(value, "_callable_env_owned", False):
            kind = "callable"
        if kind is None:
            return value
        if kind == "callable" and transfer_callable_ownership:
            return value
        if kind == "tuple" and transfer_tuple_ownership:
            return value

        slot = self._current_func.new_var(f"{kind}_temp_cleanup_addr")
        slot.type = typ
        slot.callable_abi = getattr(value, "callable_abi", None)
        slot.list_elem_callable_abi = getattr(value, "list_elem_callable_abi", None)
        slot.list_elem_list_elem_callable_abi = getattr(value, "list_elem_list_elem_callable_abi", None)
        slot.list_elem_tuple_elem_callable_abis = getattr(value, "list_elem_tuple_elem_callable_abis", None)
        slot.list_elem_tuple_elem_list_elem_callable_abis = getattr(value, "list_elem_tuple_elem_list_elem_callable_abis", None)
        slot.list_elem_tuple_elem_tuple_elem_callable_abis = getattr(value, "list_elem_tuple_elem_tuple_elem_callable_abis", None)
        slot.list_elem_tuple_elem_dict_value_callable_abis = getattr(value, "list_elem_tuple_elem_dict_value_callable_abis", None)
        slot.list_elem_dict_value_callable_abi = getattr(value, "list_elem_dict_value_callable_abi", None)
        slot.list_elem_dict_value_list_elem_callable_abi = getattr(value, "list_elem_dict_value_list_elem_callable_abi", None)
        slot.list_elem_dict_value_tuple_elem_callable_abis = getattr(value, "list_elem_dict_value_tuple_elem_callable_abis", None)
        slot.list_elem_dict_value_tuple_elem_list_elem_callable_abis = getattr(value, "list_elem_dict_value_tuple_elem_list_elem_callable_abis", None)
        slot.list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = getattr(value, "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis", None)
        slot.list_elem_dict_value_tuple_elem_dict_value_callable_abis = getattr(value, "list_elem_dict_value_tuple_elem_dict_value_callable_abis", None)
        slot.dict_value_callable_abi = getattr(value, "dict_value_callable_abi", None)
        slot.dict_value_list_elem_callable_abi = getattr(value, "dict_value_list_elem_callable_abi", None)
        slot.dict_value_tuple_elem_callable_abis = getattr(value, "dict_value_tuple_elem_callable_abis", None)
        slot.dict_value_tuple_elem_list_elem_callable_abis = getattr(value, "dict_value_tuple_elem_list_elem_callable_abis", None)
        slot.dict_value_tuple_elem_tuple_elem_callable_abis = getattr(value, "dict_value_tuple_elem_tuple_elem_callable_abis", None)
        slot.dict_value_tuple_elem_dict_value_callable_abis = getattr(value, "dict_value_tuple_elem_dict_value_callable_abis", None)
        slot.set_elem_callable_abi = getattr(value, "set_elem_callable_abi", None)
        slot.tuple_elem_callable_abis = getattr(value, "tuple_elem_callable_abis", None)
        slot.tuple_elem_list_elem_callable_abis = getattr(value, "tuple_elem_list_elem_callable_abis", None)
        slot.tuple_elem_tuple_elem_callable_abis = getattr(value, "tuple_elem_tuple_elem_callable_abis", None)
        slot.tuple_elem_dict_value_callable_abis = getattr(value, "tuple_elem_dict_value_callable_abis", None)
        entry_block = getattr(self._current_func, "entry_block", None) or self._current_block
        alloca_instr = MirInstr(opcode=Opcode.ALLOCA, dest=slot)
        insert_at = 0
        while (
            insert_at < len(entry_block.instructions)
            and getattr(entry_block.instructions[insert_at], "opcode", None) == Opcode.ALLOCA
        ):
            insert_at += 1
        entry_block.instructions.insert(insert_at, alloca_instr)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=value),
            rhs=MirOperand(kind="var", value=slot),
        ))
        if kind in {"list", "dict", "set"}:
            self._cleanup_vars.append((kind, slot.name, typ))
        elif kind == "tuple":
            self._cleanup_vars.append(("tuple", slot.name, typ))
        else:
            self._cleanup_vars.append(("callable", slot.name, typ))
        return value

    def _lower_slice_subscript(self, expr: HirSubscript) -> tuple[MirVar, Any]:
        obj_type = self._canonical_type(self._expr_storage_type_hint(expr.obj))
        if not isinstance(obj_type, HirListType):
            raise TypeError(f"Slice subscript is not supported for {obj_type}")
        list_var, _ = self._lower_expr(expr.obj)
        slice_meta = self._lower_slice_index_parts(expr.index)
        elem_callable_abi = getattr(list_var, "list_elem_callable_abi", None)
        elem_list_elem_callable_abi = getattr(list_var, "list_elem_list_elem_callable_abi", None)
        elem_tuple_elem_callable_abis = getattr(list_var, "list_elem_tuple_elem_callable_abis", None)
        elem_tuple_elem_list_elem_callable_abis = getattr(list_var, "list_elem_tuple_elem_list_elem_callable_abis", None)
        elem_tuple_elem_tuple_elem_callable_abis = getattr(list_var, "list_elem_tuple_elem_tuple_elem_callable_abis", None)
        elem_tuple_elem_dict_value_callable_abis = getattr(list_var, "list_elem_tuple_elem_dict_value_callable_abis", None)
        elem_dict_value_callable_abi = getattr(list_var, "list_elem_dict_value_callable_abi", None)
        elem_dict_value_list_elem_callable_abi = getattr(list_var, "list_elem_dict_value_list_elem_callable_abi", None)
        elem_dict_value_tuple_elem_callable_abis = getattr(list_var, "list_elem_dict_value_tuple_elem_callable_abis", None)
        elem_dict_value_tuple_elem_list_elem_callable_abis = getattr(list_var, "list_elem_dict_value_tuple_elem_list_elem_callable_abis", None)
        elem_dict_value_tuple_elem_tuple_elem_callable_abis = getattr(list_var, "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis", None)
        elem_dict_value_tuple_elem_dict_value_callable_abis = getattr(list_var, "list_elem_dict_value_tuple_elem_dict_value_callable_abis", None)
        v = self._current_func.new_var("list_slice")
        v.type = expr.resolved_type
        v.list_elem_callable_abi = elem_callable_abi
        v.list_elem_list_elem_callable_abi = elem_list_elem_callable_abi
        v.list_elem_tuple_elem_callable_abis = elem_tuple_elem_callable_abis
        v.list_elem_tuple_elem_list_elem_callable_abis = elem_tuple_elem_list_elem_callable_abis
        v.list_elem_tuple_elem_tuple_elem_callable_abis = elem_tuple_elem_tuple_elem_callable_abis
        v.list_elem_tuple_elem_dict_value_callable_abis = elem_tuple_elem_dict_value_callable_abis
        v.list_elem_dict_value_callable_abi = elem_dict_value_callable_abi
        v.list_elem_dict_value_list_elem_callable_abi = elem_dict_value_list_elem_callable_abi
        v.list_elem_dict_value_tuple_elem_callable_abis = elem_dict_value_tuple_elem_callable_abis
        v.list_elem_dict_value_tuple_elem_list_elem_callable_abis = elem_dict_value_tuple_elem_list_elem_callable_abis
        v.list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = elem_dict_value_tuple_elem_tuple_elem_callable_abis
        v.list_elem_dict_value_tuple_elem_dict_value_callable_abis = elem_dict_value_tuple_elem_dict_value_callable_abis
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LIST_SLICE,
            dest=v,
            lhs=MirOperand(kind='var', value=list_var),
            rhs=MirOperand(kind='const', value={
                **slice_meta,
                "elem_type": obj_type.inner,
                "elem_callable_abi": elem_callable_abi,
                "elem_list_elem_callable_abi": elem_list_elem_callable_abi,
                "elem_tuple_elem_callable_abis": elem_tuple_elem_callable_abis,
                "elem_tuple_elem_list_elem_callable_abis": elem_tuple_elem_list_elem_callable_abis,
                "elem_tuple_elem_tuple_elem_callable_abis": elem_tuple_elem_tuple_elem_callable_abis,
                "elem_tuple_elem_dict_value_callable_abis": elem_tuple_elem_dict_value_callable_abis,
                "elem_dict_value_callable_abi": elem_dict_value_callable_abi,
                "elem_dict_value_list_elem_callable_abi": elem_dict_value_list_elem_callable_abi,
                "elem_dict_value_tuple_elem_callable_abis": elem_dict_value_tuple_elem_callable_abis,
                "elem_dict_value_tuple_elem_list_elem_callable_abis": elem_dict_value_tuple_elem_list_elem_callable_abis,
                "elem_dict_value_tuple_elem_tuple_elem_callable_abis": elem_dict_value_tuple_elem_tuple_elem_callable_abis,
                "elem_dict_value_tuple_elem_dict_value_callable_abis": elem_dict_value_tuple_elem_dict_value_callable_abis,
            }),
        ))
        v._list_owned = True
        return v, expr.resolved_type

    def _lower_slice_index_parts(self, expr: HirExpression) -> dict[str, MirVar | bool]:
        if isinstance(expr, HirSlice):
            return {
                "start": self._lower_slice_part(expr.start, 0),
                "stop": self._lower_slice_part(expr.stop, 0),
                "step": self._lower_slice_part(expr.step, 1),
                "has_start": expr.start is not None,
                "has_stop": expr.stop is not None,
                "has_step": expr.step is not None,
            }
        slice_type = self._canonical_type(getattr(expr, "resolved_type", None))
        if not isinstance(slice_type, HirUnresolvedType) or slice_type.name != "slice":
            raise TypeError("expected slice index")
        return {
            "start": self._lower_slice_field(expr, "start"),
            "stop": self._lower_slice_field(expr, "stop"),
            "step": self._lower_slice_field(expr, "step"),
            "has_start": self._lower_slice_bool_field(expr, "has_start"),
            "has_stop": self._lower_slice_bool_field(expr, "has_stop"),
            "has_step": self._lower_slice_bool_field(expr, "has_step"),
        }

    def _lower_slice_field(self, expr: HirExpression, field_name: str) -> MirVar:
        attr = HirAttr(obj=copy.deepcopy(expr), name=field_name)
        attr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        value, _ = self._lower_expr(attr)
        return value

    def _lower_slice_bool_field(self, expr: HirExpression, field_name: str) -> MirVar:
        attr = HirAttr(obj=copy.deepcopy(expr), name=field_name)
        attr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        value, _ = self._lower_expr(attr)
        return value

    def _lower_slice_part(self, expr: HirExpression | None, default_value: int) -> MirVar:
        if expr is not None:
            value, _ = self._lower_expr(expr)
            return value
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        v = self._current_func.new_var("slice_default")
        v.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=v,
            lhs=MirOperand(kind='const', value=default_value, type=int64_type),
            rhs=MirOperand(kind='const', value=0, type=int64_type),
        ))
        return v

    def _lower_slice_assign(self, target: HirSubscript, value: MirVar) -> bool:
        obj_type = self._canonical_type(self._expr_storage_type_hint(target.obj))
        if not isinstance(obj_type, HirListType):
            return False
        idx = target.index
        if not isinstance(idx, HirSlice) and not getattr(target, "_slice_value_subscript", False):
            return False
        list_var, _ = self._lower_expr(target.obj)
        slice_meta = self._lower_slice_index_parts(idx)
        elem_callable_abi = getattr(list_var, "list_elem_callable_abi", None)
        elem_list_elem_callable_abi = getattr(list_var, "list_elem_list_elem_callable_abi", None)
        elem_tuple_elem_callable_abis = getattr(list_var, "list_elem_tuple_elem_callable_abis", None)
        elem_tuple_elem_list_elem_callable_abis = getattr(list_var, "list_elem_tuple_elem_list_elem_callable_abis", None)
        elem_tuple_elem_tuple_elem_callable_abis = getattr(list_var, "list_elem_tuple_elem_tuple_elem_callable_abis", None)
        elem_tuple_elem_dict_value_callable_abis = getattr(list_var, "list_elem_tuple_elem_dict_value_callable_abis", None)
        elem_dict_value_callable_abi = getattr(list_var, "list_elem_dict_value_callable_abi", None)
        elem_dict_value_list_elem_callable_abi = getattr(list_var, "list_elem_dict_value_list_elem_callable_abi", None)
        elem_dict_value_tuple_elem_callable_abis = getattr(list_var, "list_elem_dict_value_tuple_elem_callable_abis", None)
        elem_dict_value_tuple_elem_list_elem_callable_abis = getattr(list_var, "list_elem_dict_value_tuple_elem_list_elem_callable_abis", None)
        elem_dict_value_tuple_elem_tuple_elem_callable_abis = getattr(list_var, "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis", None)
        elem_dict_value_tuple_elem_dict_value_callable_abis = getattr(list_var, "list_elem_dict_value_tuple_elem_dict_value_callable_abis", None)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LIST_SET_SLICE,
            lhs=MirOperand(kind='var', value=list_var),
            rhs=MirOperand(kind='const', value={
                **slice_meta,
                "replacement": value,
                "elem_type": obj_type.inner,
                "elem_callable_abi": elem_callable_abi,
                "elem_list_elem_callable_abi": elem_list_elem_callable_abi,
                "elem_tuple_elem_callable_abis": elem_tuple_elem_callable_abis,
                "elem_tuple_elem_list_elem_callable_abis": elem_tuple_elem_list_elem_callable_abis,
                "elem_tuple_elem_tuple_elem_callable_abis": elem_tuple_elem_tuple_elem_callable_abis,
                "elem_tuple_elem_dict_value_callable_abis": elem_tuple_elem_dict_value_callable_abis,
                "elem_dict_value_callable_abi": elem_dict_value_callable_abi,
                "elem_dict_value_list_elem_callable_abi": elem_dict_value_list_elem_callable_abi,
                "elem_dict_value_tuple_elem_callable_abis": elem_dict_value_tuple_elem_callable_abis,
                "elem_dict_value_tuple_elem_list_elem_callable_abis": elem_dict_value_tuple_elem_list_elem_callable_abis,
                "elem_dict_value_tuple_elem_tuple_elem_callable_abis": elem_dict_value_tuple_elem_tuple_elem_callable_abis,
                "elem_dict_value_tuple_elem_dict_value_callable_abis": elem_dict_value_tuple_elem_dict_value_callable_abis,
            }),
        ))
        return True

    def _lower_lvalue_addr(self, expr: HirExpression, *, use_narrowing: bool = True) -> MirVar:
        narrowed = self._match_narrowed_expr_var(expr) if use_narrowing else None
        if narrowed is not None:
            return narrowed

        if isinstance(expr, HirCrefLoadExpr):
            ref_var, _ = self._lower_expr(expr.source)
            return ref_var

        if isinstance(expr, HirNameRef):
            alloc = self._var_map.get(expr.name)
            if alloc:
                return alloc
            for p in self._current_func.params:
                if p.name == f"%{expr.name}":
                    return p
            resolved = getattr(expr, "resolved_def", None)
            if isinstance(resolved, HirVarDecl) and getattr(resolved, "is_global", False):
                alloc = self._module_global_for_decl(resolved)
                if alloc is not None:
                    return alloc
            raise NameError(f"Unknown lvalue during MIR lowering: {expr.name}")

        if isinstance(expr, HirAttr):
            narrowed_obj = self._match_narrowed_expr_var(expr.obj)
            if narrowed_obj is not None:
                obj_var = narrowed_obj
            else:
                obj_var = None
            obj_type = self._canonical_type(self._expr_storage_type_hint(expr.obj))
            if obj_var is not None:
                pass
            elif self._is_lowerable_lvalue_expr(expr.obj) and isinstance(obj_type, HirUnresolvedType):
                obj_var = self._lower_lvalue_addr(expr.obj)
            elif self._class_name_from_type(obj_type) is not None:
                obj_var = self._lower_class_value_temp_addr(expr.obj, obj_type)
            else:
                obj_var, _ = self._lower_expr(expr.obj)
            field_idx = self._get_field_idx(expr)
            gep_var = self._current_func.new_var("lvalue_gep")
            field_type = self._class_field_type_for_attr(expr) or expr.resolved_type
            gep_var.type = field_type
            gep_var.type_hint = self._class_name_from_type(field_type)
            class_hint = self._class_hint_for_expr(expr.obj)
            if self._class_field_uses_clean_callable_storage(
                class_hint,
                expr.name,
                field_type,
            ):
                gep_var.callable_abi = "clean"
            gep_var.tuple_elem_callable_abis = self._class_field_clean_callable_tuple_abis(
                class_hint,
                expr.name,
                field_type,
            )
            gep_var.list_elem_callable_abi = self._class_field_clean_callable_list_elem_abi(
                class_hint,
                expr.name,
                field_type,
            )
            gep_var.list_elem_list_elem_callable_abi = self._class_field_clean_callable_list_list_elem_abi(
                class_hint,
                expr.name,
                field_type,
            )
            gep_var.list_elem_tuple_elem_callable_abis = self._class_field_clean_callable_list_tuple_abis(
                class_hint,
                expr.name,
                field_type,
            )
            gep_var.dict_value_callable_abi = self._class_field_clean_callable_dict_value_abi(
                class_hint,
                expr.name,
                field_type,
            )
            gep_var.dict_value_list_elem_callable_abi = self._class_field_clean_callable_dict_list_elem_abi(
                class_hint,
                expr.name,
                field_type,
            )
            gep_var.dict_value_tuple_elem_callable_abis = self._class_field_clean_callable_dict_tuple_abis(
                class_hint,
                expr.name,
                field_type,
            )
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.GEP, dest=gep_var,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value=field_idx),
            ))
            return gep_var

        if isinstance(expr, HirCall) and len(expr.args) == 0:
            ref_var, _ = self._lower_expr(expr.callee)
            return ref_var

        if isinstance(expr, HirSubscript):
            elem_addr = self._lower_subscript_addr(expr)
            if elem_addr is not None:
                return elem_addr
            raise TypeError("subscript expression is not an addressable lvalue")

        raise TypeError(f"unsupported lvalue target: {type(expr).__name__}")

    def _lower_class_value_temp_addr(self, expr: HirExpression, typ=None) -> MirVar:
        typ = self._canonical_type(typ or getattr(expr, "resolved_type", None))
        class_name = self._class_name_from_type(typ)
        if class_name is None:
            raise TypeError(f"Expected class value expression, got {typ}")
        value, value_type = self._lower_expr(expr)
        slot = self._current_func.new_var("class_value_tmp_addr")
        slot.type = typ or value_type
        slot.type_hint = class_name
        self._current_func.locals.append(slot)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=slot))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=value),
            rhs=MirOperand(kind="var", value=slot),
        ))
        return slot

    def _lower_subscript_addr(self, expr: HirSubscript) -> MirVar | None:
        if isinstance(expr.index, HirSlice):
            raise TypeError("slice subscript result is not an addressable lvalue")
        if getattr(expr, "resolved_setitem", None) is not None:
            return None
        resolved_getitem = getattr(expr, "resolved_func", None)
        if resolved_getitem is not None:
            obj_var, _ = self._lower_expr(expr.obj)
            idx_var, _ = self._lower_expr(expr.index)
            return self._emit_sequence_protocol_getitem_addr(obj_var, idx_var, resolved_getitem)
        obj_type = self._canonical_type(self._expr_storage_type_hint(expr.obj))
        if isinstance(obj_type, HirRefType):
            ptr_var, _ = self._lower_expr(expr.obj)
            idx_var, _ = self._lower_expr(expr.index)
            elem_addr = self._current_func.new_var("ref_elem")
            elem_addr.type = obj_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.PTR_ADD,
                dest=elem_addr,
                lhs=MirOperand(kind="var", value=ptr_var),
                rhs=MirOperand(kind="var", value=idx_var),
            ))
            return elem_addr

        if isinstance(obj_type, HirArrayType):
            obj_var = self._lower_lvalue_addr(expr.obj)
            idx_var, _ = self._lower_expr(expr.index)
            elem_addr = self._current_func.new_var("arr_elem")
            elem_addr.type = obj_type.inner
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.GEP,
                dest=elem_addr,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='var', value=idx_var),
            ))
            return elem_addr

        if isinstance(obj_type, HirTupleType):
            if not isinstance(expr.index, HirLiteral) or expr.index.kind != 'int':
                return self._lower_dynamic_tuple_subscript_addr(expr, obj_type)
            idx = int(expr.index.value)
            if idx < 0 or idx >= len(obj_type.elements):
                raise IndexError(f"tuple index {idx} out of bounds")
            obj_var = self._lower_lvalue_addr(expr.obj)
            return self._tuple_elem_addr(obj_var, obj_type.elements[idx], idx, "tuple_elem")

        if isinstance(obj_type, HirListType):
            obj_var, _ = self._lower_expr(expr.obj)
            obj_var = self._materialize_owned_subscript_source(obj_var, obj_type)
            idx_var, _ = self._lower_expr(expr.index)
            elem_addr = self._current_func.new_var("list_elem")
            elem_addr.type = obj_type.inner
            elem_callable_abi = getattr(obj_var, "list_elem_callable_abi", None)
            elem_list_elem_callable_abi = getattr(obj_var, "list_elem_list_elem_callable_abi", None)
            elem_tuple_abis = getattr(obj_var, "list_elem_tuple_elem_callable_abis", None)
            elem_tuple_list_abis = getattr(obj_var, "list_elem_tuple_elem_list_elem_callable_abis", None)
            elem_tuple_tuple_abis = getattr(obj_var, "list_elem_tuple_elem_tuple_elem_callable_abis", None)
            elem_tuple_dict_abis = getattr(obj_var, "list_elem_tuple_elem_dict_value_callable_abis", None)
            elem_dict_value_callable_abi = getattr(obj_var, "list_elem_dict_value_callable_abi", None)
            elem_dict_value_list_elem_callable_abi = getattr(obj_var, "list_elem_dict_value_list_elem_callable_abi", None)
            elem_dict_value_tuple_elem_callable_abis = getattr(obj_var, "list_elem_dict_value_tuple_elem_callable_abis", None)
            elem_dict_value_tuple_elem_list_elem_callable_abis = getattr(obj_var, "list_elem_dict_value_tuple_elem_list_elem_callable_abis", None)
            elem_dict_value_tuple_elem_tuple_elem_callable_abis = getattr(obj_var, "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis", None)
            elem_dict_value_tuple_elem_dict_value_callable_abis = getattr(obj_var, "list_elem_dict_value_tuple_elem_dict_value_callable_abis", None)
            self._apply_list_element_callable_metadata(
                elem_addr,
                obj_type.inner,
                elem_callable_abi=elem_callable_abi,
                elem_list_elem_callable_abi=elem_list_elem_callable_abi,
                elem_tuple_elem_callable_abis=elem_tuple_abis,
                elem_tuple_elem_list_elem_callable_abis=elem_tuple_list_abis,
                elem_tuple_elem_tuple_elem_callable_abis=elem_tuple_tuple_abis,
                elem_tuple_elem_dict_value_callable_abis=elem_tuple_dict_abis,
                elem_dict_value_callable_abi=elem_dict_value_callable_abi,
                elem_dict_value_list_elem_callable_abi=elem_dict_value_list_elem_callable_abi,
                elem_dict_value_tuple_elem_callable_abis=elem_dict_value_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_list_elem_callable_abis=elem_dict_value_tuple_elem_list_elem_callable_abis,
                elem_dict_value_tuple_elem_tuple_elem_callable_abis=elem_dict_value_tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_dict_value_callable_abis=elem_dict_value_tuple_elem_dict_value_callable_abis,
            )
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LIST_GET_ADDR,
                dest=elem_addr,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value={
                    "elem_type": obj_type.inner,
                    "index": idx_var,
                    "elem_callable_abi": elem_callable_abi,
                    "elem_list_elem_callable_abi": elem_list_elem_callable_abi,
                    "elem_tuple_elem_callable_abis": elem_tuple_abis,
                    "elem_tuple_elem_list_elem_callable_abis": elem_tuple_list_abis,
                    "elem_tuple_elem_tuple_elem_callable_abis": elem_tuple_tuple_abis,
                    "elem_tuple_elem_dict_value_callable_abis": elem_tuple_dict_abis,
                    "elem_dict_value_callable_abi": elem_dict_value_callable_abi,
                    "elem_dict_value_list_elem_callable_abi": elem_dict_value_list_elem_callable_abi,
                    "elem_dict_value_tuple_elem_callable_abis": elem_dict_value_tuple_elem_callable_abis,
                    "elem_dict_value_tuple_elem_list_elem_callable_abis": elem_dict_value_tuple_elem_list_elem_callable_abis,
                    "elem_dict_value_tuple_elem_tuple_elem_callable_abis": elem_dict_value_tuple_elem_tuple_elem_callable_abis,
                    "elem_dict_value_tuple_elem_dict_value_callable_abis": elem_dict_value_tuple_elem_dict_value_callable_abis,
                }),
            ))
            return elem_addr

        if isinstance(obj_type, HirDictType):
            obj_var, _ = self._lower_expr(expr.obj)
            obj_var = self._materialize_owned_subscript_source(obj_var, obj_type)
            key_var, _ = self._lower_expr(expr.index)
            value_addr = self._current_func.new_var("dict_value")
            value_addr.type = obj_type.value
            value_callable_abi = getattr(obj_var, "dict_value_callable_abi", None)
            value_list_elem_callable_abi = getattr(obj_var, "dict_value_list_elem_callable_abi", None)
            value_tuple_abis = getattr(obj_var, "dict_value_tuple_elem_callable_abis", None)
            value_tuple_list_abis = getattr(obj_var, "dict_value_tuple_elem_list_elem_callable_abis", None)
            value_tuple_tuple_abis = getattr(obj_var, "dict_value_tuple_elem_tuple_elem_callable_abis", None)
            value_tuple_dict_abis = getattr(obj_var, "dict_value_tuple_elem_dict_value_callable_abis", None)
            self._apply_dict_value_callable_metadata(
                value_addr,
                obj_type.value,
                value_callable_abi=value_callable_abi,
                value_list_elem_callable_abi=value_list_elem_callable_abi,
                value_tuple_elem_callable_abis=value_tuple_abis,
                value_tuple_elem_list_elem_callable_abis=value_tuple_list_abis,
                value_tuple_elem_tuple_elem_callable_abis=value_tuple_tuple_abis,
                value_tuple_elem_dict_value_callable_abis=value_tuple_dict_abis,
            )
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.DICT_GET_ADDR,
                dest=value_addr,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value={
                    "key_type": obj_type.key,
                    "value_type": obj_type.value,
                    "key": key_var,
                    "value_callable_abi": value_callable_abi,
                    "value_list_elem_callable_abi": value_list_elem_callable_abi,
                    "value_tuple_elem_callable_abis": value_tuple_abis,
                    "value_tuple_elem_list_elem_callable_abis": value_tuple_list_abis,
                    "value_tuple_elem_tuple_elem_callable_abis": value_tuple_tuple_abis,
                    "value_tuple_elem_dict_value_callable_abis": value_tuple_dict_abis,
                }),
            ))
            return value_addr

        return None
