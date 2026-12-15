"""MIR lowering helpers for lvalue addresses and subscript forms."""

from __future__ import annotations

import copy
from dataclasses import dataclass

from cyc.hir.nodes import (
    HirArrayType,
    HirAttr,
    HirCall,
    HirCrefLoadExpr,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirListType,
    HirLiteral,
    HirNameRef,
    HirPrimitiveType,
    HirPtrType,
    HirRefType,
    HirSetType,
    HirSlice,
    HirSubscript,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.cleanup_contract import CleanupEntry
from cyc.mir.eh import MirHashQueryInvokeTerminator, MirListSliceInvokeTerminator
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.lvalue_host import LvalueLoweringHost

__all__: list[str] = ["LvalueLoweringMixin", "LvalueLoweringOrchestrator"]


class LvalueLoweringMixin:
    """Lower addressable HIR expressions into MIR address variables."""

    @staticmethod
    def _is_lowerable_lvalue_expr(
        host: LvalueLoweringHost, expression: HirExpression
    ) -> bool:
        expr = expression
        if isinstance(expr, (HirNameRef, HirAttr, HirSubscript, HirCrefLoadExpr)):
            return True
        if isinstance(expr, HirCall) and not expr.args and not expr.kwargs:
            callee_type = host._canonical_type(expr.callee.resolved_type)
            return isinstance(callee_type, (HirRefType, HirCrefType)) or isinstance(
                expr.resolved_type, HirRefType
            )
        return False

    @staticmethod
    def _materialize_owned_subscript_source(
        host: LvalueLoweringHost,
        value: MirVar,
        typ: HirType | None,
        *,
        transfer_callable_ownership: bool = False,
        transfer_container_ownership: bool = False,
        transfer_tuple_ownership: bool = False,
        transfer_variant_ownership: bool = False,
    ) -> MirVar:
        self = host
        typ = self._canonical_type(typ)
        kind: str | None = None
        if isinstance(typ, HirListType) and value.owns_cleanup_resource("list"):
            kind = "list"
        elif isinstance(typ, HirDictType) and value.owns_cleanup_resource("dict"):
            kind = "dict"
        elif isinstance(typ, HirSetType) and value.owns_cleanup_resource("set"):
            kind = "set"
        elif isinstance(typ, HirTupleType) and value.owns_tuple_environment:
            kind = "tuple"
        elif is_variant_family_type(typ) and value.owns_cleanup_resource("variant"):
            kind = "variant"
        elif isinstance(typ, HirFuncType) and value.owns_callable_environment:
            kind = "callable"
        if kind is None:
            return value
        if kind == "callable" and transfer_callable_ownership:
            return value
        if kind in {"list", "dict", "set"} and transfer_container_ownership:
            return value
        if kind == "tuple" and transfer_tuple_ownership:
            return value
        if kind == "variant" and transfer_variant_ownership:
            return value

        slot = self._current_func.new_var(f"{kind}_temp_cleanup_addr")
        slot.type = typ
        self._copy_callable_storage_abi(slot, value)
        entry_block = self._current_func.entry_block or self._current_block
        alloca_instr = MirInstr(opcode=Opcode.ALLOCA, dest=slot)
        insert_at = 0
        while insert_at < len(entry_block.instructions):
            instruction = entry_block.instructions[insert_at]
            if (
                not isinstance(instruction, MirInstr)
                or instruction.opcode != Opcode.ALLOCA
            ):
                break
            insert_at += 1
        entry_block.instructions.insert(insert_at, alloca_instr)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(kind="var", value=slot),
            )
        )
        if kind in {"list", "dict", "set"}:
            self._cleanup_vars.append(CleanupEntry(kind, slot.name, typ))
        elif kind == "tuple":
            self._cleanup_vars.append(CleanupEntry("tuple", slot.name, typ))
        elif kind == "variant":
            self._cleanup_vars.append(CleanupEntry("variant", slot.name, typ))
        else:
            self._cleanup_vars.append(CleanupEntry("callable", slot.name, typ))
        return value

    @staticmethod
    def _lower_slice_subscript(
        host: LvalueLoweringHost, expr: HirSubscript
    ) -> ExpressionLoweringResult:
        self = host
        obj_type = self._canonical_type(self._expr_storage_type_hint(expr.obj))
        if not isinstance(obj_type, HirListType):
            raise TypeError(f"Slice subscript is not supported for {obj_type}")
        list_var, _ = self._lower_expr(expr.obj)
        slice_meta = self._lower_slice_index_parts(expr.index)
        list_callable_storage_abi = list_var.callable_storage_abi
        elem_metadata = self._project_list_element_callable_metadata(
            list_var, list_callable_storage_abi
        )
        v = self._current_func.new_var("list_slice")
        v.type = expr.resolved_type
        self._copy_callable_storage_abi(v, list_var)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LIST_SLICE,
                dest=v,
                lhs=MirOperand(kind="var", value=list_var),
                rhs=MirOperand(
                    kind="const",
                    value={
                        **slice_meta,
                        "elem_type": obj_type.inner,
                        **elem_metadata,
                        "callable_storage_abi": list_callable_storage_abi,
                    },
                ),
            )
        )
        v.mark_cleanup_resource_owned("list")
        return v, expr.resolved_type

    @staticmethod
    def _lower_slice_index_parts(
        host: LvalueLoweringHost, expr: HirExpression
    ) -> dict[str, MirVar | bool]:
        self = host
        if isinstance(expr, HirSlice):
            return {
                "start": self._lower_slice_part(expr.start, 0),
                "stop": self._lower_slice_part(expr.stop, 0),
                "step": self._lower_slice_part(expr.step, 1),
                "has_start": expr.start is not None,
                "has_stop": expr.stop is not None,
                "has_step": expr.step is not None,
            }
        slice_type = self._canonical_type(expr.resolved_type)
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

    @staticmethod
    def _lower_slice_field(
        host: LvalueLoweringHost, expr: HirExpression, field_name: str
    ) -> MirVar:
        self = host
        attr = HirAttr(obj=copy.deepcopy(expr), name=field_name)
        attr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        value, _ = self._lower_expr(attr)
        return value

    @staticmethod
    def _lower_slice_bool_field(
        host: LvalueLoweringHost, expr: HirExpression, field_name: str
    ) -> MirVar:
        self = host
        attr = HirAttr(obj=copy.deepcopy(expr), name=field_name)
        attr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        value, _ = self._lower_expr(attr)
        return value

    @staticmethod
    def _lower_slice_part(
        host: LvalueLoweringHost, expr: HirExpression | None, default_value: int
    ) -> MirVar:
        self = host
        if expr is not None:
            value, _ = self._lower_expr(expr)
            return value
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        v = self._current_func.new_var("slice_default")
        v.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=v,
                lhs=MirOperand(kind="const", value=default_value, type=int64_type),
                rhs=MirOperand(kind="const", value=0, type=int64_type),
            )
        )
        return v

    @staticmethod
    def _lower_slice_assign(
        host: LvalueLoweringHost, target: HirSubscript, value: MirVar
    ) -> bool:
        self = host
        obj_type = self._canonical_type(self._expr_storage_type_hint(target.obj))
        if not isinstance(obj_type, HirListType):
            return False
        idx = target.index
        if not isinstance(idx, HirSlice) and not target.is_slice_value_subscript:
            return False
        list_var, _ = self._lower_expr(target.obj)
        slice_meta = self._lower_slice_index_parts(idx)
        list_callable_storage_abi = list_var.callable_storage_abi
        elem_metadata = self._project_list_element_callable_metadata(
            list_var, list_callable_storage_abi
        )
        transactional = self._owned_cleanup_has_user_destructor(obj_type.inner)
        may_unwind = self._owned_cleanup_may_unwind(obj_type.inner)
        instruction = MirInstr(
            opcode=Opcode.LIST_SET_SLICE,
            lhs=MirOperand(kind="var", value=list_var),
            rhs=MirOperand(
                kind="const",
                value={
                    **slice_meta,
                    "replacement": value,
                    "elem_type": obj_type.inner,
                    "transactional": transactional,
                    **elem_metadata,
                    "callable_storage_abi": list_callable_storage_abi,
                },
            ),
        )
        if may_unwind:
            unwind = self._active_zero_cost_call_unwind_label()
            if unwind is None:
                unwind = self._zero_cost_function_cleanup_unwind_label()
            if unwind is not None:
                normal = self._current_func.new_block("slice_cleanup_normal")
                self._current_block.terminator = MirListSliceInvokeTerminator(
                    instruction=instruction,
                    normal_label=normal.label,
                    unwind_label=unwind,
                )
                self._set_current_block(normal)
                return True
        self._current_block.instructions.append(instruction)
        return True

    @staticmethod
    def _lower_lvalue_addr(
        host: LvalueLoweringHost,
        expression: HirExpression,
        *,
        use_narrowing: bool = True,
    ) -> MirVar:
        self = host
        expr = expression
        narrowed = self._match_narrowed_expr_var(expr) if use_narrowing else None
        if narrowed is not None:
            return narrowed

        if isinstance(expr, HirCrefLoadExpr):
            ref_var, _ = self._lower_expr(expr.source)
            return ref_var

        if isinstance(expr, HirNameRef):
            resolved = expr.resolved_def
            if isinstance(resolved, HirVarDecl) and resolved.is_global:
                alloc = self._module_global_for_decl(resolved)
                if alloc is not None:
                    return alloc
                raise NameError(f"Unknown global during MIR lowering: {expr.name}")
            alloc = self._var_map.get(expr.name)
            if alloc:
                return alloc
            for p in self._current_func.params:
                if p.name == f"%{expr.name}":
                    return p
            raise NameError(f"Unknown lvalue during MIR lowering: {expr.name}")

        if isinstance(expr, HirAttr):
            narrowed_obj = self._match_narrowed_expr_var(expr.obj)
            if narrowed_obj is not None:
                obj_var = narrowed_obj
            else:
                obj_var = None
            obj_type = self._canonical_type(self._expr_storage_type_hint(expr.obj))
            if obj_var is not None and isinstance(obj_type, (HirRefType, HirCrefType)):
                obj_var, _ = self._lower_match_narrowed_expr_value(expr.obj, obj_var)
            elif obj_var is not None:
                pass
            elif self._is_lowerable_lvalue_expr(expr.obj) and isinstance(
                obj_type, HirUnresolvedType
            ):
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
            self._apply_class_field_callable_storage_metadata(
                gep_var, class_hint, expr.name, field_type
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.GEP,
                    dest=gep_var,
                    lhs=MirOperand(kind="var", value=obj_var),
                    rhs=MirOperand(kind="const", value=field_idx),
                )
            )
            return gep_var

        if isinstance(expr, HirCall) and not expr.args and not expr.kwargs:
            callee_type = self._canonical_type(expr.callee.resolved_type)
            if isinstance(callee_type, (HirRefType, HirCrefType)):
                ref_var, _ = self._lower_expr(expr.callee)
                # Reuse the same SSA value for the address, while downstream consumes the pointee type and ABI;
                # Use a separate metadata view to avoid mutating and polluting the reference value itself.
                address = copy.copy(ref_var)
                address.type = expr.resolved_type
                if isinstance(callee_type, HirPtrType):
                    self._mark_clean_callable_storage_abi(address, expr.resolved_type)
                    if isinstance(self._canonical_type(expr.resolved_type), HirFuncType):
                        address.callable_abi = "clean"
                elif (
                    isinstance(self._canonical_type(expr.resolved_type), HirFuncType)
                    and ref_var.ref_inner_callable_abi == "clean"
                ):
                    address.callable_abi = "clean"
                self._apply_ref_inner_callable_storage_abi(
                    address, expr.resolved_type, ref_var
                )
                return address
            else:
                ref_var, _ = self._lower_expr(expr)
            return ref_var

        if isinstance(expr, HirSubscript):
            elem_addr = self._lower_subscript_addr(expr)
            if elem_addr is not None:
                return elem_addr
            raise TypeError("subscript expression is not an addressable lvalue")

        raise TypeError(f"unsupported lvalue target: {type(expr).__name__}")

    @staticmethod
    def _lower_class_value_temp_addr(
        host: LvalueLoweringHost,
        expr: HirExpression,
        typ: HirType | None = None,
    ) -> MirVar:
        self = host
        typ = self._canonical_type(typ or expr.resolved_type)
        class_name = self._class_name_from_type(typ)
        if class_name is None:
            raise TypeError(f"Expected class value expression, got {typ}")
        value, value_type = self._lower_expr(expr)
        slot = self._current_func.new_var("class_value_tmp_addr")
        slot.type = typ or value_type
        slot.type_hint = class_name
        self._current_func.locals.append(slot)
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=slot)
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(kind="var", value=slot),
            )
        )
        return slot

    @staticmethod
    def _lower_subscript_addr(host: LvalueLoweringHost, expr: HirSubscript) -> MirVar | None:
        self = host
        if isinstance(expr.index, HirSlice):
            raise TypeError("slice subscript result is not an addressable lvalue")
        if expr.resolved_setitem is not None:
            return None
        resolved_getitem = expr.resolved_getitem_function
        if resolved_getitem is not None:
            if not isinstance(resolved_getitem, HirFunction):
                raise TypeError("resolved getitem target must be a function")
            obj_hint = self._canonical_type(self._expr_storage_type_hint(expr.obj))
            if self._is_lowerable_lvalue_expr(expr.obj) and isinstance(
                obj_hint, HirUnresolvedType
            ):
                obj_var = self._lower_lvalue_addr(expr.obj)
            else:
                obj_var, _ = self._lower_expr(expr.obj)
            idx_var, _ = self._lower_expr(expr.index)
            ref_var = self._emit_sequence_protocol_getitem_addr(
                obj_var, idx_var, resolved_getitem
            )
            if ref_var is None:
                return None
            ref_type = self._canonical_type(
                ref_var.type if isinstance(ref_var.type, HirType) else None
            )
            if isinstance(ref_type, (HirRefType, HirCrefType)):
                pointee_type = self._canonical_type(expr.resolved_type or ref_type.inner)
                address = copy.copy(ref_var)
                address.type = pointee_type
                if (
                    isinstance(pointee_type, HirFuncType)
                    and ref_var.ref_inner_callable_abi == "clean"
                ):
                    address.callable_abi = "clean"
                self._apply_ref_inner_callable_storage_abi(
                    address, pointee_type, ref_var
                )
                return address
            return ref_var
        obj_type = self._canonical_type(self._expr_storage_type_hint(expr.obj))
        if isinstance(obj_type, HirRefType):
            ptr_var, _ = self._lower_expr(expr.obj)
            idx_var, _ = self._lower_expr(expr.index)
            elem_addr = self._current_func.new_var("ref_elem")
            elem_addr.type = obj_type
            if isinstance(obj_type, HirPtrType):
                self._mark_ref_inner_clean_callable_storage_abi(elem_addr, obj_type)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.PTR_ADD,
                    dest=elem_addr,
                    lhs=MirOperand(kind="var", value=ptr_var),
                    rhs=MirOperand(kind="var", value=idx_var),
                )
            )
            return elem_addr

        if isinstance(obj_type, HirArrayType):
            obj_var = self._lower_lvalue_addr(expr.obj)
            idx_var, _ = self._lower_expr(expr.index)
            elem_addr = self._current_func.new_var("arr_elem")
            elem_addr.type = obj_type.inner
            _ = self._apply_array_element_callable_storage_metadata(
                elem_addr,
                obj_type.inner,
                obj_var,
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.GEP,
                    dest=elem_addr,
                    lhs=MirOperand(kind="var", value=obj_var),
                    rhs=MirOperand(kind="var", value=idx_var),
                )
            )
            return elem_addr

        if isinstance(obj_type, HirTupleType):
            if not isinstance(expr.index, HirLiteral) or expr.index.kind != "int":
                return self._lower_dynamic_tuple_subscript_addr(expr, obj_type)
            literal_index = expr.index.value
            if not isinstance(literal_index, int) or isinstance(literal_index, bool):
                raise TypeError("tuple index literal must be an integer")
            idx = literal_index
            if idx < 0 or idx >= len(obj_type.elements):
                raise IndexError(f"tuple index {idx} out of bounds")
            obj_var = self._lower_lvalue_addr(expr.obj)
            return self._tuple_elem_addr(
                obj_var, obj_type.elements[idx], idx, "tuple_elem"
            )

        if isinstance(obj_type, HirListType):
            obj_var, _ = self._lower_expr(expr.obj)
            obj_var = self._materialize_owned_subscript_source(obj_var, obj_type)
            idx_var, _ = self._lower_expr(expr.index)
            elem_addr = self._current_func.new_var("list_elem")
            elem_addr.type = obj_type.inner
            list_callable_storage_abi = obj_var.callable_storage_abi
            elem_addr.callable_storage_abi = self._list_element_callable_storage_abi(
                obj_var, list_callable_storage_abi
            )
            elem_metadata = self._project_list_element_callable_metadata(
                obj_var, list_callable_storage_abi
            )
            self._apply_list_element_callable_metadata(
                elem_addr,
                obj_type.inner,
                **elem_metadata,
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.LIST_GET_ADDR,
                    dest=elem_addr,
                    lhs=MirOperand(kind="var", value=obj_var),
                    rhs=MirOperand(
                        kind="const",
                        value={
                            "elem_type": obj_type.inner,
                            "index": idx_var,
                            **elem_metadata,
                            "callable_storage_abi": list_callable_storage_abi,
                        },
                    ),
                )
            )
            return elem_addr

        if isinstance(obj_type, HirDictType):
            obj_var, _ = self._lower_expr(expr.obj)
            obj_var = self._materialize_owned_subscript_source(obj_var, obj_type)
            key_var, _ = self._lower_expr(expr.index)
            value_addr = self._current_func.new_var("dict_value")
            value_addr.type = obj_type.value
            dict_callable_storage_abi = obj_var.callable_storage_abi
            value_addr.callable_storage_abi = self._dict_value_callable_storage_abi(
                obj_var, dict_callable_storage_abi
            )
            value_metadata = self._project_dict_value_callable_metadata(
                obj_var, dict_callable_storage_abi
            )
            self._apply_dict_value_callable_metadata(
                value_addr,
                obj_type.value,
                **value_metadata,
            )
            instruction = MirInstr(
                opcode=Opcode.DICT_GET_ADDR,
                dest=value_addr,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "key_type": obj_type.key,
                        "value_type": obj_type.value,
                        "key": key_var,
                        **value_metadata,
                        "callable_storage_abi": dict_callable_storage_abi,
                    },
                ),
            )
            unwind = self._active_zero_cost_call_unwind_label()
            if unwind is None:
                unwind = self._zero_cost_function_cleanup_unwind_label()
            if unwind is not None:
                normal = self._current_func.new_block("hash_query_normal")
                self._current_block.terminator = MirHashQueryInvokeTerminator(
                    instruction=instruction,
                    normal_label=normal.label,
                    unwind_label=unwind,
                )
                self._set_current_block(normal)
            else:
                self._current_block.instructions.append(instruction)
            return value_addr

        return None


@dataclass(slots=True)
class LvalueLoweringOrchestrator:
    """Own lvalue address and slice lowering via an explicit host."""

    host: LvalueLoweringHost

    def is_lowerable_lvalue_expr(self, expression: HirExpression) -> bool:
        """Check whether an expression is addressable."""

        # Use static kernel to avoid restoring root MRO.
        lower = LvalueLoweringMixin._is_lowerable_lvalue_expr  # pyright: ignore[reportPrivateUsage]
        return lower(self.host, expression)

    def materialize_owned_subscript_source(
        self,
        value: MirVar,
        typ: HirType | None,
        *,
        transfer_callable_ownership: bool = False,
        transfer_container_ownership: bool = False,
        transfer_tuple_ownership: bool = False,
        transfer_variant_ownership: bool = False,
    ) -> MirVar:
        """Create a temporary slot for a subscript source that requires cleanup."""

        # Use static kernel to avoid restoring root MRO.
        lower = LvalueLoweringMixin._materialize_owned_subscript_source  # pyright: ignore[reportPrivateUsage]
        return lower(
            self.host,
            value,
            typ,
            transfer_callable_ownership=transfer_callable_ownership,
            transfer_container_ownership=transfer_container_ownership,
            transfer_tuple_ownership=transfer_tuple_ownership,
            transfer_variant_ownership=transfer_variant_ownership,
        )

    def lower_slice_subscript(
        self, expr: HirSubscript
    ) -> ExpressionLoweringResult:
        """lower list slice subscript。"""

        # Use static kernel to avoid restoring root MRO.
        lower = LvalueLoweringMixin._lower_slice_subscript  # pyright: ignore[reportPrivateUsage]
        return lower(self.host, expr)

    def lower_slice_index_parts(
        self, expr: HirExpression
    ) -> dict[str, MirVar | bool]:
        """lower slice index metadata。"""

        # Use static kernel to avoid restoring root MRO.
        lower = LvalueLoweringMixin._lower_slice_index_parts  # pyright: ignore[reportPrivateUsage]
        return lower(self.host, expr)

    def lower_slice_field(
        self, expr: HirExpression, field_name: str
    ) -> MirVar:
        """lower slice integer field。"""

        # Use static kernel to avoid restoring root MRO.
        lower = LvalueLoweringMixin._lower_slice_field  # pyright: ignore[reportPrivateUsage]
        return lower(self.host, expr, field_name)

    def lower_slice_bool_field(
        self, expr: HirExpression, field_name: str
    ) -> MirVar:
        """lower slice boolean field。"""

        # Use static kernel to avoid restoring root MRO.
        lower = LvalueLoweringMixin._lower_slice_bool_field  # pyright: ignore[reportPrivateUsage]
        return lower(self.host, expr, field_name)

    def lower_slice_part(
        self, expr: HirExpression | None, default_value: int
    ) -> MirVar:
        """lower slice boundary。"""

        # Use static kernel to avoid restoring root MRO.
        lower = LvalueLoweringMixin._lower_slice_part  # pyright: ignore[reportPrivateUsage]
        return lower(self.host, expr, default_value)

    def lower_slice_assign(
        self, target: HirSubscript, value: MirVar
    ) -> bool:
        """lower list slice assignment。"""

        # Use static kernel to avoid restoring root MRO.
        lower = LvalueLoweringMixin._lower_slice_assign  # pyright: ignore[reportPrivateUsage]
        return lower(self.host, target, value)

    def lower_lvalue_addr(
        self, expression: HirExpression, *, use_narrowing: bool = True
    ) -> MirVar:
        """lower addressable HIR expression。"""

        # Use static kernel to avoid restoring root MRO.
        lower = LvalueLoweringMixin._lower_lvalue_addr  # pyright: ignore[reportPrivateUsage]
        return lower(self.host, expression, use_narrowing=use_narrowing)

    def lower_class_value_temp_addr(
        self, expr: HirExpression, typ: HirType | None = None
    ) -> MirVar:
        """Materialize an addressable temporary slot for a class value."""

        # Use static kernel to avoid restoring root MRO.
        lower = LvalueLoweringMixin._lower_class_value_temp_addr  # pyright: ignore[reportPrivateUsage]
        return lower(self.host, expr, typ)

    def lower_subscript_addr(
        self, expr: HirSubscript
    ) -> MirVar | None:
        """lower subscript address。"""

        # Use static kernel to avoid restoring root MRO.
        lower = LvalueLoweringMixin._lower_subscript_addr  # pyright: ignore[reportPrivateUsage]
        return lower(self.host, expr)
