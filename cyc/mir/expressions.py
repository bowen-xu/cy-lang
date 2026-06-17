"""MIR lowering for HIR expressions."""

from __future__ import annotations

from typing import Any

from cyc.hir.nodes import *
from cyc.mir.exception_abi import except_binding_object_slots
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class ExpressionLoweringMixin:
    """Lower HIR expressions to MIR values."""

    def _lower_expr(self, expr: HirExpression) -> tuple[MirVar, Any]:
        """Lower expression, return ``(result_var, result_type)``."""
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
            fallback = getattr(expr, "_call_fallback", None)
            if fallback is not None:
                return self._lower_expr(fallback)
            return self._lower_expr(expr.resolved_call)
        if isinstance(expr, HirGenericClassTypeObjectExpr):
            fallback = getattr(expr, "_subscript_fallback", None)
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

        raise TypeError(f"Unsupported expression during MIR lowering: {type(expr).__name__}")

    def _lower_slice_expr(self, expr: HirSlice) -> tuple[MirVar, Any]:
        start_var = self._lower_slice_part(expr.start, 0)
        stop_var = self._lower_slice_part(expr.stop, 0)
        step_var = self._lower_slice_part(expr.step, 1)
        v = self._current_func.new_var("slice")
        v.type = expr.resolved_type or HirUnresolvedType(name="slice")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.SLICE_NEW,
            dest=v,
            rhs=MirOperand(kind="const", value={
                "start": start_var,
                "stop": stop_var,
                "step": step_var,
                "has_start": expr.start is not None,
                "has_stop": expr.stop is not None,
                "has_step": expr.step is not None,
            }),
        ))
        return v, v.type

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
        resolved = getattr(expr, "resolved_def", None)
        if isinstance(resolved, HirFunction):
            v = self._current_func.new_var("function_ptr")
            target_type = expr.resolved_type
            if self._callable_target_can_use_clean_abi(resolved):
                target_type = self._expected_clean_callable_value_type() or target_type
                v.callable_abi = "clean"
            v.type = target_type
            captured_args = []
            by_ref_ids = {id(captured) for captured in getattr(resolved, "captured_by_ref", [])}
            for captured in getattr(resolved, "captured_vars", []):
                captured_expr = HirNameRef(name=captured.name, resolved_def=captured)
                if id(captured) in by_ref_ids:
                    captured_var = self._lower_lvalue_addr(captured_expr)
                else:
                    captured_var, _ = self._lower_expr(captured_expr)
                captured_args.append(captured_var)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CALL,
                dest=v,
                lhs=MirOperand(kind="const", value="_closure_value" if captured_args else "_function_ptr"),
                rhs=MirOperand(kind="const", value=[
                    self._lowered_function_name(resolved),
                    resolved,
                    *captured_args,
                ] if captured_args else [self._lowered_function_name(resolved), resolved]),
            ))
            v._callable_env_owned = bool(captured_args)
            return v, expr.resolved_type

        alloc = self._var_map.get(expr.name)
        if (
            alloc is None
            and isinstance(resolved, HirVarDecl)
            and isinstance(getattr(resolved, "_function_alias", None), HirFunction)
        ):
            target = resolved._function_alias
            v = self._current_func.new_var("function_ptr")
            target_type = expr.resolved_type
            if self._callable_target_can_use_clean_abi(target):
                target_type = self._expected_clean_callable_value_type() or target_type
                v.callable_abi = "clean"
            v.type = target_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CALL,
                dest=v,
                lhs=MirOperand(kind="const", value="_function_ptr"),
                rhs=MirOperand(kind="const", value=[self._lowered_function_name(target), target]),
            ))
            return v, expr.resolved_type

        if (
            isinstance(self._canonical_type(expr.resolved_type), HirTypeObjectType)
            and (
                isinstance(resolved, (HirClass, HirProtocol))
                or isinstance(getattr(resolved, "_class_alias", None), HirClass)
            )
        ):
            return self._lower_type_object_value(getattr(expr, "_type_object_actual_type", None) or expr.resolved_type)

        if getattr(alloc, "type_hint", None) and self._class_name_from_type(expr.resolved_type or getattr(alloc, "type", None)) is not None:
            return alloc, None

        if isinstance(self._canonical_type(expr.resolved_type or getattr(alloc, "type", None)), HirFuncType):
            pass
        else:
            for param in self._current_func.params:
                if param.name == f"%{expr.name}":
                    if expr.name in getattr(self, "_by_ref_capture_names", set()):
                        break
                    return param, None

        if alloc is None:
            if isinstance(resolved, HirVarDecl) and getattr(resolved, "is_global", False):
                alloc = self._module_global_for_decl(resolved)
            if alloc is None:
                raise NameError(f"Unknown variable during MIR lowering: {expr.name}")

        if getattr(alloc, "type_hint", None) and self._class_name_from_type(expr.resolved_type or getattr(alloc, "type", None)) is not None:
            return alloc, None
        if expr.name in getattr(self, "_by_ref_capture_names", set()):
            inner_type = alloc.type.inner if isinstance(alloc.type, HirRefType) else expr.resolved_type
            v = self._current_func.new_var("load")
            v.type = expr.resolved_type or inner_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=v,
                lhs=MirOperand(kind="var", value=alloc),
            ))
            return v, None
        if isinstance(self._canonical_type(expr.resolved_type or alloc.type), HirArrayType):
            return alloc, expr.resolved_type or alloc.type

        v = self._current_func.new_var("load")
        v.type = expr.resolved_type or alloc.type
        if isinstance(self._canonical_type(v.type), HirFuncType):
            v.callable_abi = getattr(alloc, "callable_abi", None)
        if isinstance(self._canonical_type(v.type), HirListType):
            v.list_elem_callable_abi = getattr(alloc, "list_elem_callable_abi", None)
            v.list_elem_list_elem_callable_abi = getattr(alloc, "list_elem_list_elem_callable_abi", None)
            v.list_elem_tuple_elem_callable_abis = getattr(alloc, "list_elem_tuple_elem_callable_abis", None)
            v.list_elem_tuple_elem_list_elem_callable_abis = getattr(alloc, "list_elem_tuple_elem_list_elem_callable_abis", None)
            v.list_elem_tuple_elem_tuple_elem_callable_abis = getattr(alloc, "list_elem_tuple_elem_tuple_elem_callable_abis", None)
            v.list_elem_tuple_elem_dict_value_callable_abis = getattr(alloc, "list_elem_tuple_elem_dict_value_callable_abis", None)
            v.list_elem_dict_value_callable_abi = getattr(alloc, "list_elem_dict_value_callable_abi", None)
            v.list_elem_dict_value_list_elem_callable_abi = getattr(
                alloc,
                "list_elem_dict_value_list_elem_callable_abi",
                None,
            )
            v.list_elem_dict_value_tuple_elem_callable_abis = getattr(
                alloc,
                "list_elem_dict_value_tuple_elem_callable_abis",
                None,
            )
            v.list_elem_dict_value_tuple_elem_list_elem_callable_abis = getattr(
                alloc,
                "list_elem_dict_value_tuple_elem_list_elem_callable_abis",
                None,
            )
            v.list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = getattr(
                alloc,
                "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis",
                None,
            )
            v.list_elem_dict_value_tuple_elem_dict_value_callable_abis = getattr(
                alloc,
                "list_elem_dict_value_tuple_elem_dict_value_callable_abis",
                None,
            )
        if self._is_list_iterator_type(self._canonical_type(v.type)):
            v.list_elem_callable_abi = getattr(alloc, "list_elem_callable_abi", None)
            v.list_elem_list_elem_callable_abi = getattr(alloc, "list_elem_list_elem_callable_abi", None)
            v.list_elem_tuple_elem_callable_abis = getattr(alloc, "list_elem_tuple_elem_callable_abis", None)
            v.list_elem_tuple_elem_list_elem_callable_abis = getattr(alloc, "list_elem_tuple_elem_list_elem_callable_abis", None)
            v.list_elem_tuple_elem_tuple_elem_callable_abis = getattr(alloc, "list_elem_tuple_elem_tuple_elem_callable_abis", None)
            v.list_elem_tuple_elem_dict_value_callable_abis = getattr(alloc, "list_elem_tuple_elem_dict_value_callable_abis", None)
            v.list_elem_dict_value_callable_abi = getattr(alloc, "list_elem_dict_value_callable_abi", None)
            v.list_elem_dict_value_list_elem_callable_abi = getattr(
                alloc,
                "list_elem_dict_value_list_elem_callable_abi",
                None,
            )
            v.list_elem_dict_value_tuple_elem_callable_abis = getattr(
                alloc,
                "list_elem_dict_value_tuple_elem_callable_abis",
                None,
            )
            v.list_elem_dict_value_tuple_elem_list_elem_callable_abis = getattr(
                alloc,
                "list_elem_dict_value_tuple_elem_list_elem_callable_abis",
                None,
            )
            v.list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = getattr(
                alloc,
                "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis",
                None,
            )
        if isinstance(self._canonical_type(v.type), HirDictType):
            v.dict_value_callable_abi = getattr(alloc, "dict_value_callable_abi", None)
            v.dict_value_list_elem_callable_abi = getattr(alloc, "dict_value_list_elem_callable_abi", None)
            v.dict_value_tuple_elem_callable_abis = getattr(alloc, "dict_value_tuple_elem_callable_abis", None)
            v.dict_value_tuple_elem_list_elem_callable_abis = getattr(alloc, "dict_value_tuple_elem_list_elem_callable_abis", None)
            v.dict_value_tuple_elem_tuple_elem_callable_abis = getattr(alloc, "dict_value_tuple_elem_tuple_elem_callable_abis", None)
            v.dict_value_tuple_elem_dict_value_callable_abis = getattr(alloc, "dict_value_tuple_elem_dict_value_callable_abis", None)
        if self._is_dict_view_iterator_type(self._canonical_type(v.type)):
            v.dict_value_callable_abi = getattr(alloc, "dict_value_callable_abi", None)
            v.dict_value_list_elem_callable_abi = getattr(alloc, "dict_value_list_elem_callable_abi", None)
            v.dict_value_tuple_elem_callable_abis = getattr(alloc, "dict_value_tuple_elem_callable_abis", None)
            v.dict_value_tuple_elem_list_elem_callable_abis = getattr(alloc, "dict_value_tuple_elem_list_elem_callable_abis", None)
            v.dict_value_tuple_elem_tuple_elem_callable_abis = getattr(alloc, "dict_value_tuple_elem_tuple_elem_callable_abis", None)
            v.dict_value_tuple_elem_dict_value_callable_abis = getattr(alloc, "dict_value_tuple_elem_dict_value_callable_abis", None)
        if isinstance(self._canonical_type(v.type), HirSetType):
            v.set_elem_callable_abi = getattr(alloc, "set_elem_callable_abi", None)
        if isinstance(self._canonical_type(v.type), HirTupleType):
            v.tuple_elem_callable_abis = getattr(alloc, "tuple_elem_callable_abis", None)
            v.tuple_elem_list_elem_callable_abis = getattr(alloc, "tuple_elem_list_elem_callable_abis", None)
            v.tuple_elem_tuple_elem_callable_abis = getattr(alloc, "tuple_elem_tuple_elem_callable_abis", None)
            v.tuple_elem_dict_value_callable_abis = getattr(alloc, "tuple_elem_dict_value_callable_abis", None)
        elif getattr(alloc, "tuple_elem_callable_abis", None) is not None:
            v.tuple_elem_callable_abis = getattr(alloc, "tuple_elem_callable_abis", None)
        elif getattr(alloc, "tuple_elem_list_elem_callable_abis", None) is not None:
            v.tuple_elem_list_elem_callable_abis = getattr(alloc, "tuple_elem_list_elem_callable_abis", None)
        elif getattr(alloc, "tuple_elem_tuple_elem_callable_abis", None) is not None:
            v.tuple_elem_tuple_elem_callable_abis = getattr(alloc, "tuple_elem_tuple_elem_callable_abis", None)
        elif getattr(alloc, "tuple_elem_dict_value_callable_abis", None) is not None:
            v.tuple_elem_dict_value_callable_abis = getattr(alloc, "tuple_elem_dict_value_callable_abis", None)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=v,
            lhs=MirOperand(kind="var", value=alloc),
        ))
        return v, None

    def _lower_type_object_value(self, typ: HirType | None) -> tuple[MirVar, Any]:
        type_obj = self._canonical_type(typ)
        if not isinstance(type_obj, HirTypeObjectType):
            raise TypeError(f"Expected type object type, got {typ}")
        v = self._current_func.new_var("type_object")
        v.type = typ
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=v,
            lhs=MirOperand(kind="const", value=self._runtime_type_id(type_obj.inner), type=typ),
            rhs=MirOperand(kind="const", value=0, type=typ),
        ))
        return v, typ

    def _lower_binop_expr(self, expr: HirBinOp) -> tuple[MirVar, Any]:
        if expr.op in ("in", "notin", "not in"):
            return self._lower_membership_expr(expr)
        if self._is_tuple_comparison_expr(expr):
            return self._lower_tuple_comparison_expr(expr)
        if getattr(expr, "resolved_func", None) is not None:
            return self._lower_operator_call_expr(expr)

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

        list_type = self._canonical_type(expr.resolved_type)
        if expr.op == "+" and isinstance(list_type, HirListType):
            elem_callable_abi = None
            if (
                isinstance(self._canonical_type(list_type.inner), HirFuncType)
                and getattr(lv, "list_elem_callable_abi", None) == "clean"
                and getattr(rv, "list_elem_callable_abi", None) == "clean"
            ):
                elem_callable_abi = "clean"
            elem_tuple_elem_callable_abis = None
            left_tuple_abis = getattr(lv, "list_elem_tuple_elem_callable_abis", None)
            elem_tuple_elem_list_elem_callable_abis = None
            left_tuple_list_abis = getattr(lv, "list_elem_tuple_elem_list_elem_callable_abis", None)
            elem_tuple_elem_tuple_elem_callable_abis = None
            left_tuple_tuple_abis = getattr(lv, "list_elem_tuple_elem_tuple_elem_callable_abis", None)
            elem_tuple_elem_dict_value_callable_abis = None
            left_tuple_dict_abis = getattr(lv, "list_elem_tuple_elem_dict_value_callable_abis", None)
            elem_list_elem_callable_abi = None
            elem_dict_value_callable_abi = None
            elem_dict_value_list_elem_callable_abi = None
            elem_dict_value_tuple_elem_callable_abis = None
            elem_dict_value_tuple_elem_list_elem_callable_abis = None
            elem_dict_value_tuple_elem_tuple_elem_callable_abis = None
            elem_dict_value_tuple_elem_dict_value_callable_abis = None
            if (
                isinstance(self._canonical_type(list_type.inner), HirListType)
                and getattr(lv, "list_elem_list_elem_callable_abi", None) == "clean"
                and getattr(rv, "list_elem_list_elem_callable_abi", None) == "clean"
            ):
                elem_list_elem_callable_abi = "clean"
            inner_type = self._canonical_type(list_type.inner)
            if isinstance(inner_type, HirTupleType):
                if left_tuple_abis is not None and left_tuple_abis == getattr(rv, "list_elem_tuple_elem_callable_abis", None):
                    elem_tuple_elem_callable_abis = left_tuple_abis
                if left_tuple_list_abis is not None and left_tuple_list_abis == getattr(rv, "list_elem_tuple_elem_list_elem_callable_abis", None):
                    elem_tuple_elem_list_elem_callable_abis = left_tuple_list_abis
                if left_tuple_tuple_abis is not None and left_tuple_tuple_abis == getattr(rv, "list_elem_tuple_elem_tuple_elem_callable_abis", None):
                    elem_tuple_elem_tuple_elem_callable_abis = left_tuple_tuple_abis
                if left_tuple_dict_abis is not None and left_tuple_dict_abis == getattr(rv, "list_elem_tuple_elem_dict_value_callable_abis", None):
                    elem_tuple_elem_dict_value_callable_abis = left_tuple_dict_abis
            if isinstance(inner_type, HirDictType):
                if (
                    getattr(lv, "list_elem_dict_value_callable_abi", None) == "clean"
                    and getattr(rv, "list_elem_dict_value_callable_abi", None) == "clean"
                ):
                    elem_dict_value_callable_abi = "clean"
                if (
                    getattr(lv, "list_elem_dict_value_list_elem_callable_abi", None) == "clean"
                    and getattr(rv, "list_elem_dict_value_list_elem_callable_abi", None) == "clean"
                ):
                    elem_dict_value_list_elem_callable_abi = "clean"
                left_dict_tuple_abis = getattr(lv, "list_elem_dict_value_tuple_elem_callable_abis", None)
                if left_dict_tuple_abis is not None and left_dict_tuple_abis == getattr(rv, "list_elem_dict_value_tuple_elem_callable_abis", None):
                    elem_dict_value_tuple_elem_callable_abis = left_dict_tuple_abis
                left_dict_tuple_list_abis = getattr(lv, "list_elem_dict_value_tuple_elem_list_elem_callable_abis", None)
                if left_dict_tuple_list_abis is not None and left_dict_tuple_list_abis == getattr(rv, "list_elem_dict_value_tuple_elem_list_elem_callable_abis", None):
                    elem_dict_value_tuple_elem_list_elem_callable_abis = left_dict_tuple_list_abis
                left_dict_tuple_tuple_abis = getattr(lv, "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis", None)
                if left_dict_tuple_tuple_abis is not None and left_dict_tuple_tuple_abis == getattr(rv, "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis", None):
                    elem_dict_value_tuple_elem_tuple_elem_callable_abis = left_dict_tuple_tuple_abis
                left_dict_tuple_dict_abis = getattr(lv, "list_elem_dict_value_tuple_elem_dict_value_callable_abis", None)
                if left_dict_tuple_dict_abis is not None and left_dict_tuple_dict_abis == getattr(rv, "list_elem_dict_value_tuple_elem_dict_value_callable_abis", None):
                    elem_dict_value_tuple_elem_dict_value_callable_abis = left_dict_tuple_dict_abis
            v = mf.new_var("list_concat")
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
                opcode=Opcode.LIST_CONCAT,
                dest=v,
                lhs=MirOperand(kind="var", value=lv),
                rhs=MirOperand(kind="const", value={
                    "right": rv,
                    "elem_type": list_type.inner,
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

        v = mf.new_var("binop")
        v.type = expr.resolved_type
        self._current_block.instructions.append(MirInstr(
            opcode=self._map_binop(expr.op),
            dest=v,
            lhs=MirOperand(kind="var", value=lv),
            rhs=MirOperand(kind="var", value=rv),
        ))
        return v, expr.resolved_type

    def _lower_operator_call_expr(self, expr: HirBinOp) -> tuple[MirVar, Any]:
        receiver = self._lower_lvalue_addr(expr.left) if self._is_lowerable_lvalue_expr(expr.left) else self._lower_expr(expr.left)[0]
        resolved_func = expr.resolved_func
        completed_args = [receiver] + list(getattr(expr, "_operator_args", [expr.right]))
        params = list(getattr(resolved_func, "params", [])) if resolved_func is not None else []
        allow_clean_callable_arg = self._call_site_uses_clean_value_param_abi(resolved_func)

        lowered_args = []
        for index, arg in enumerate(completed_args):
            if isinstance(arg, MirVar):
                lowered_args.append(arg)
            else:
                expected_type = (
                    params[index].type_annotation
                    if index < len(params)
                    else getattr(arg, "resolved_type", None)
                )
                lowered_args.append(
                    self._lower_expr_with_callable_abi_context(
                        arg,
                        expected_type=expected_type,
                        allow_clean_callable=allow_clean_callable_arg,
                    )[0]
                )
        operator_args_need_cleanup = False
        if getattr(self, "_uses_zero_cost_exceptions", lambda: False)() and self._exc_state is None:
            cleanup_vars = getattr(self, "_cleanup_vars", [])
            cleanup_count = len(cleanup_vars)
            materialized_args = [lowered_args[0]]
            if len(lowered_args) > 1:
                materialized_args.extend(
                    self._materialize_owned_call_args(
                        lowered_args[1:],
                        completed_args[1:],
                        params,
                        param_offset=1,
                        clean_callable_params=allow_clean_callable_arg,
                    )
                )
            for _arg_var in materialized_args:
                if len(cleanup_vars) != cleanup_count:
                    operator_args_need_cleanup = True
                    cleanup_count = len(cleanup_vars)
            lowered_args = [
                *materialized_args,
            ]

        callee_name = self._lowered_function_name(resolved_func)

        v = self._current_func.new_var("opcall")
        v.type = expr.resolved_type
        legacy_bridge_state = self._prepare_zero_cost_legacy_call_bridge(
            resolved_func,
            callee_name,
            lowered_args,
        )
        if legacy_bridge_state is not None:
            self._emit_call_with_zero_cost_legacy_bridge(
                callee=MirOperand(kind="const", value=callee_name),
                args=lowered_args,
                dest=v,
                return_type=expr.resolved_type,
                state=legacy_bridge_state,
            )
            return v, expr.resolved_type
        explicit_clean_bridge_state = getattr(
            self,
            "_prepare_explicit_state_clean_call_bridge",
            lambda _func: None,
        )(resolved_func)
        if explicit_clean_bridge_state is not None:
            self._emit_call_with_explicit_state_clean_bridge(
                callee=MirOperand(kind="const", value=callee_name),
                args=lowered_args,
                dest=v,
                return_type=expr.resolved_type,
                state=explicit_clean_bridge_state,
            )
            return v, expr.resolved_type
        uses_exception_abi = self._append_exception_abi_args_for_call(
            resolved_func,
            callee_name,
            lowered_args,
        )
        operator_may_unwind = self._operator_call_may_unwind_in_zero_cost_context(resolved_func)
        if (
            not uses_exception_abi
            and not operator_args_need_cleanup
            and not operator_may_unwind
        ):
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CALL,
                dest=v,
                lhs=MirOperand(kind="const", value=callee_name),
                rhs=MirOperand(kind="const", value=lowered_args),
            ))
            emitted_invoke = False
        else:
            emitted_invoke = self._emit_call_or_invoke(
                callee=MirOperand(kind="const", value=callee_name),
                args=lowered_args,
                dest=v,
                return_type=expr.resolved_type,
                may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(resolved_func, uses_exception_abi),
            )
        if uses_exception_abi and not emitted_invoke:
            self._emit_exception_check_after_call()
        return v, expr.resolved_type

    def _operator_call_may_unwind_in_zero_cost_context(self, resolved_func) -> bool:
        if resolved_func is None:
            return True
        may_unwind = getattr(self, "_function_may_unwind_in_zero_cost_context", None)
        if may_unwind is None:
            return True
        return may_unwind(resolved_func, set())

    def _lower_unary_expr(self, expr: HirUnaryOp) -> tuple[MirVar, Any]:
        ov, _ = self._lower_expr(expr.operand)
        primitive_target = self._primitive_unary_target(expr)
        if primitive_target is not None:
            v = self._current_func.new_var("uopcall")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CALL,
                dest=v,
                lhs=MirOperand(kind="const", value=primitive_target.c_symbol or primitive_target.name),
                rhs=MirOperand(kind="const", value=[ov]),
            ))
            return v, expr.resolved_type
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
        function_target = getattr(expr, "_function_value_target", None)
        if isinstance(function_target, HirFunction):
            v = self._current_func.new_var("function_ptr")
            target_type = expr.resolved_type
            if self._callable_target_can_use_clean_abi(function_target):
                target_type = self._expected_clean_callable_value_type() or target_type
                v.callable_abi = "clean"
            v.type = target_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CALL,
                dest=v,
                lhs=MirOperand(kind="const", value="_function_ptr"),
                rhs=MirOperand(kind="const", value=[
                    self._lowered_function_name(function_target),
                    function_target,
                ]),
            ))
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
        if obj_var is not None:
            pass
        elif self._is_lowerable_lvalue_expr(expr.obj) and isinstance(obj_resolved_type, HirUnresolvedType):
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
        if self._class_field_uses_clean_callable_storage(
            class_hint,
            expr.name,
            field_type,
        ):
            gep_var.callable_abi = "clean"
            v.callable_abi = "clean"
        tuple_abis = self._class_field_clean_callable_tuple_abis(
            class_hint,
            expr.name,
            field_type,
        )
        if tuple_abis is not None:
            gep_var.tuple_elem_callable_abis = tuple_abis
            v.tuple_elem_callable_abis = tuple_abis
        list_elem_callable_abi = self._class_field_clean_callable_list_elem_abi(
            class_hint,
            expr.name,
            field_type,
        )
        if list_elem_callable_abi is not None:
            gep_var.list_elem_callable_abi = list_elem_callable_abi
            v.list_elem_callable_abi = list_elem_callable_abi
        list_list_elem_callable_abi = self._class_field_clean_callable_list_list_elem_abi(
            class_hint,
            expr.name,
            field_type,
        )
        if list_list_elem_callable_abi is not None:
            gep_var.list_elem_list_elem_callable_abi = list_list_elem_callable_abi
            v.list_elem_list_elem_callable_abi = list_list_elem_callable_abi
        list_tuple_abis = self._class_field_clean_callable_list_tuple_abis(
            class_hint,
            expr.name,
            field_type,
        )
        if list_tuple_abis is not None:
            gep_var.list_elem_tuple_elem_callable_abis = list_tuple_abis
            v.list_elem_tuple_elem_callable_abis = list_tuple_abis
        list_tuple_list_abis = self._list_elem_tuple_list_elem_callable_abis_for_clean_signature(field_type)
        if list_tuple_list_abis is not None:
            gep_var.list_elem_tuple_elem_list_elem_callable_abis = list_tuple_list_abis
            v.list_elem_tuple_elem_list_elem_callable_abis = list_tuple_list_abis
        list_tuple_tuple_abis = self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(field_type)
        if list_tuple_tuple_abis is not None:
            gep_var.list_elem_tuple_elem_tuple_elem_callable_abis = list_tuple_tuple_abis
            v.list_elem_tuple_elem_tuple_elem_callable_abis = list_tuple_tuple_abis
        list_tuple_dict_abis = self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(field_type)
        if list_tuple_dict_abis is not None:
            gep_var.list_elem_tuple_elem_dict_value_callable_abis = list_tuple_dict_abis
            v.list_elem_tuple_elem_dict_value_callable_abis = list_tuple_dict_abis
        dict_value_callable_abi = self._class_field_clean_callable_dict_value_abi(
            class_hint,
            expr.name,
            field_type,
        )
        if dict_value_callable_abi is not None:
            gep_var.dict_value_callable_abi = dict_value_callable_abi
            v.dict_value_callable_abi = dict_value_callable_abi
        dict_value_list_elem_callable_abi = self._class_field_clean_callable_dict_list_elem_abi(
            class_hint,
            expr.name,
            field_type,
        )
        if dict_value_list_elem_callable_abi is not None:
            gep_var.dict_value_list_elem_callable_abi = dict_value_list_elem_callable_abi
            v.dict_value_list_elem_callable_abi = dict_value_list_elem_callable_abi
        dict_tuple_abis = self._class_field_clean_callable_dict_tuple_abis(
            class_hint,
            expr.name,
            field_type,
        )
        if dict_tuple_abis is not None:
            gep_var.dict_value_tuple_elem_callable_abis = dict_tuple_abis
            v.dict_value_tuple_elem_callable_abis = dict_tuple_abis
        dict_tuple_list_abis = self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(field_type)
        if dict_tuple_list_abis is not None:
            gep_var.dict_value_tuple_elem_list_elem_callable_abis = dict_tuple_list_abis
            v.dict_value_tuple_elem_list_elem_callable_abis = dict_tuple_list_abis
        dict_tuple_tuple_abis = self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(field_type)
        if dict_tuple_tuple_abis is not None:
            gep_var.dict_value_tuple_elem_tuple_elem_callable_abis = dict_tuple_tuple_abis
            v.dict_value_tuple_elem_tuple_elem_callable_abis = dict_tuple_tuple_abis
        dict_tuple_dict_abis = self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(field_type)
        if dict_tuple_dict_abis is not None:
            gep_var.dict_value_tuple_elem_dict_value_callable_abis = dict_tuple_dict_abis
            v.dict_value_tuple_elem_dict_value_callable_abis = dict_tuple_dict_abis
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

    def _lower_except_exception_attr_expr(self, expr: HirAttr) -> tuple[MirVar, Any] | None:
        if not isinstance(expr.obj, HirNameRef) or not isinstance(expr.obj.resolved_def, HirVarDecl):
            return None
        except_decl = expr.obj.resolved_def
        if not getattr(except_decl, "_except_exception_binding", False):
            return None
        if self._except_binding_has_object_field(except_decl, expr.name):
            return None
        slots = except_binding_object_slots(except_decl)
        if slots is None:
            return None
        if expr.name == "message":
            return self._load_str(slots.message, f"{expr.obj.name}_message_field"), expr.resolved_type
        if expr.name == "type_id":
            return self._load_int64(slots.type_id, f"{expr.obj.name}_type_id_field"), expr.resolved_type
        if expr.name == "payload":
            return self._load_payload(slots.payload, f"{expr.obj.name}_payload_field"), expr.resolved_type
        return None

    def _except_binding_has_object_field(self, except_decl, field_name: str) -> bool:
        typ = self._canonical_type(getattr(except_decl, "resolved_type", None))
        if isinstance(typ, (HirRefType, HirCrefType)):
            typ = self._canonical_type(typ.inner)
        if isinstance(typ, HirUnresolvedType) and typ.name in getattr(self, "_class_fields", {}):
            return field_name in self._class_fields.get(typ.name, {})
        return False

    def _match_narrowed_expr_var(self, expr: HirExpression) -> MirVar | None:
        from cyc.hir.match_narrowing import match_expr_key

        key = match_expr_key(expr)
        if key is None:
            return None
        for mapping in reversed(getattr(self, "_match_narrowing_stack", [])):
            if key in mapping:
                return mapping[key]
        return None

    def _lower_match_narrowed_expr_value(self, expr: HirExpression, narrowed: MirVar) -> tuple[MirVar, Any]:
        if getattr(narrowed, "type_hint", None) and self._class_name_from_type(expr.resolved_type or getattr(narrowed, "type", None)) is not None:
            return narrowed, expr.resolved_type
        v = self._current_func.new_var("match_narrow_load")
        v.type = expr.resolved_type or narrowed.type
        if isinstance(self._canonical_type(v.type), HirFuncType):
            v.callable_abi = getattr(narrowed, "callable_abi", None)
        if isinstance(self._canonical_type(v.type), HirListType):
            v.list_elem_callable_abi = getattr(narrowed, "list_elem_callable_abi", None)
            v.list_elem_list_elem_callable_abi = getattr(narrowed, "list_elem_list_elem_callable_abi", None)
            v.list_elem_tuple_elem_callable_abis = getattr(narrowed, "list_elem_tuple_elem_callable_abis", None)
            v.list_elem_tuple_elem_list_elem_callable_abis = getattr(narrowed, "list_elem_tuple_elem_list_elem_callable_abis", None)
            v.list_elem_tuple_elem_tuple_elem_callable_abis = getattr(narrowed, "list_elem_tuple_elem_tuple_elem_callable_abis", None)
            v.list_elem_tuple_elem_dict_value_callable_abis = getattr(narrowed, "list_elem_tuple_elem_dict_value_callable_abis", None)
            v.list_elem_dict_value_callable_abi = getattr(narrowed, "list_elem_dict_value_callable_abi", None)
            v.list_elem_dict_value_list_elem_callable_abi = getattr(
                narrowed,
                "list_elem_dict_value_list_elem_callable_abi",
                None,
            )
            v.list_elem_dict_value_tuple_elem_callable_abis = getattr(
                narrowed,
                "list_elem_dict_value_tuple_elem_callable_abis",
                None,
            )
            v.list_elem_dict_value_tuple_elem_list_elem_callable_abis = getattr(
                narrowed,
                "list_elem_dict_value_tuple_elem_list_elem_callable_abis",
                None,
            )
            v.list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = getattr(
                narrowed,
                "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis",
                None,
            )
            v.list_elem_dict_value_tuple_elem_dict_value_callable_abis = getattr(
                narrowed,
                "list_elem_dict_value_tuple_elem_dict_value_callable_abis",
                None,
            )
        if self._is_list_iterator_type(self._canonical_type(v.type)):
            v.list_elem_callable_abi = getattr(narrowed, "list_elem_callable_abi", None)
            v.list_elem_list_elem_callable_abi = getattr(narrowed, "list_elem_list_elem_callable_abi", None)
            v.list_elem_tuple_elem_callable_abis = getattr(narrowed, "list_elem_tuple_elem_callable_abis", None)
            v.list_elem_tuple_elem_list_elem_callable_abis = getattr(narrowed, "list_elem_tuple_elem_list_elem_callable_abis", None)
            v.list_elem_tuple_elem_tuple_elem_callable_abis = getattr(narrowed, "list_elem_tuple_elem_tuple_elem_callable_abis", None)
            v.list_elem_tuple_elem_dict_value_callable_abis = getattr(narrowed, "list_elem_tuple_elem_dict_value_callable_abis", None)
            v.list_elem_dict_value_callable_abi = getattr(narrowed, "list_elem_dict_value_callable_abi", None)
            v.list_elem_dict_value_list_elem_callable_abi = getattr(
                narrowed,
                "list_elem_dict_value_list_elem_callable_abi",
                None,
            )
            v.list_elem_dict_value_tuple_elem_callable_abis = getattr(
                narrowed,
                "list_elem_dict_value_tuple_elem_callable_abis",
                None,
            )
            v.list_elem_dict_value_tuple_elem_list_elem_callable_abis = getattr(
                narrowed,
                "list_elem_dict_value_tuple_elem_list_elem_callable_abis",
                None,
            )
            v.list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = getattr(
                narrowed,
                "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis",
                None,
            )
            v.list_elem_dict_value_tuple_elem_dict_value_callable_abis = getattr(
                narrowed,
                "list_elem_dict_value_tuple_elem_dict_value_callable_abis",
                None,
            )
        if isinstance(self._canonical_type(v.type), HirDictType):
            v.dict_value_callable_abi = getattr(narrowed, "dict_value_callable_abi", None)
            v.dict_value_list_elem_callable_abi = getattr(narrowed, "dict_value_list_elem_callable_abi", None)
            v.dict_value_tuple_elem_callable_abis = getattr(narrowed, "dict_value_tuple_elem_callable_abis", None)
            v.dict_value_tuple_elem_list_elem_callable_abis = getattr(narrowed, "dict_value_tuple_elem_list_elem_callable_abis", None)
            v.dict_value_tuple_elem_tuple_elem_callable_abis = getattr(narrowed, "dict_value_tuple_elem_tuple_elem_callable_abis", None)
            v.dict_value_tuple_elem_dict_value_callable_abis = getattr(narrowed, "dict_value_tuple_elem_dict_value_callable_abis", None)
        if self._is_dict_view_iterator_type(self._canonical_type(v.type)):
            v.dict_value_callable_abi = getattr(narrowed, "dict_value_callable_abi", None)
            v.dict_value_list_elem_callable_abi = getattr(narrowed, "dict_value_list_elem_callable_abi", None)
            v.dict_value_tuple_elem_callable_abis = getattr(narrowed, "dict_value_tuple_elem_callable_abis", None)
            v.dict_value_tuple_elem_list_elem_callable_abis = getattr(narrowed, "dict_value_tuple_elem_list_elem_callable_abis", None)
            v.dict_value_tuple_elem_tuple_elem_callable_abis = getattr(narrowed, "dict_value_tuple_elem_tuple_elem_callable_abis", None)
            v.dict_value_tuple_elem_dict_value_callable_abis = getattr(narrowed, "dict_value_tuple_elem_dict_value_callable_abis", None)
        if isinstance(self._canonical_type(v.type), HirSetType):
            v.set_elem_callable_abi = getattr(narrowed, "set_elem_callable_abi", None)
        if isinstance(self._canonical_type(v.type), HirTupleType):
            v.tuple_elem_callable_abis = getattr(narrowed, "tuple_elem_callable_abis", None)
            v.tuple_elem_list_elem_callable_abis = getattr(narrowed, "tuple_elem_list_elem_callable_abis", None)
            v.tuple_elem_tuple_elem_callable_abis = getattr(narrowed, "tuple_elem_tuple_elem_callable_abis", None)
            v.tuple_elem_dict_value_callable_abis = getattr(narrowed, "tuple_elem_dict_value_callable_abis", None)
        elif getattr(narrowed, "tuple_elem_callable_abis", None) is not None:
            v.tuple_elem_callable_abis = getattr(narrowed, "tuple_elem_callable_abis", None)
        elif getattr(narrowed, "tuple_elem_list_elem_callable_abis", None) is not None:
            v.tuple_elem_list_elem_callable_abis = getattr(narrowed, "tuple_elem_list_elem_callable_abis", None)
        elif getattr(narrowed, "tuple_elem_tuple_elem_callable_abis", None) is not None:
            v.tuple_elem_tuple_elem_callable_abis = getattr(narrowed, "tuple_elem_tuple_elem_callable_abis", None)
        elif getattr(narrowed, "tuple_elem_dict_value_callable_abis", None) is not None:
            v.tuple_elem_dict_value_callable_abis = getattr(narrowed, "tuple_elem_dict_value_callable_abis", None)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=v,
            lhs=MirOperand(kind="var", value=narrowed),
        ))
        return v, expr.resolved_type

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
        narrowed = self._match_narrowed_expr_var(expr)
        if narrowed is not None:
            return self._lower_match_narrowed_expr_value(expr, narrowed)
        if (
            (isinstance(expr.index, HirSlice) or getattr(expr, "_slice_value_subscript", False))
            and getattr(expr, "resolved_func", None) is None
        ):
            return self._lower_slice_subscript(expr)
        obj_type = self._canonical_type(self._expr_storage_type_hint(expr.obj))
        if isinstance(obj_type, HirTupleType):
            return self._lower_tuple_subscript_value(expr, obj_type)
        resolved_getitem = getattr(expr, "resolved_func", None)
        if resolved_getitem is not None:
            obj_var, _ = self._lower_expr(expr.obj)
            idx_var, _ = self._lower_expr(expr.index)
            return self._emit_sequence_protocol_getitem(
                obj_var,
                idx_var,
                resolved_getitem,
                expr.resolved_type,
            ), expr.resolved_type
        elem_addr = self._lower_subscript_addr(expr)
        if elem_addr is not None:
            v = self._current_func.new_var("subscript")
            v.type = expr.resolved_type
            v.callable_abi = getattr(elem_addr, "callable_abi", None)
            v.list_elem_callable_abi = getattr(elem_addr, "list_elem_callable_abi", None)
            v.list_elem_list_elem_callable_abi = getattr(elem_addr, "list_elem_list_elem_callable_abi", None)
            v.list_elem_tuple_elem_callable_abis = getattr(elem_addr, "list_elem_tuple_elem_callable_abis", None)
            v.list_elem_tuple_elem_list_elem_callable_abis = getattr(elem_addr, "list_elem_tuple_elem_list_elem_callable_abis", None)
            v.list_elem_tuple_elem_tuple_elem_callable_abis = getattr(elem_addr, "list_elem_tuple_elem_tuple_elem_callable_abis", None)
            v.list_elem_tuple_elem_dict_value_callable_abis = getattr(elem_addr, "list_elem_tuple_elem_dict_value_callable_abis", None)
            v.list_elem_dict_value_callable_abi = getattr(elem_addr, "list_elem_dict_value_callable_abi", None)
            v.list_elem_dict_value_list_elem_callable_abi = getattr(elem_addr, "list_elem_dict_value_list_elem_callable_abi", None)
            v.list_elem_dict_value_tuple_elem_callable_abis = getattr(elem_addr, "list_elem_dict_value_tuple_elem_callable_abis", None)
            v.list_elem_dict_value_tuple_elem_list_elem_callable_abis = getattr(elem_addr, "list_elem_dict_value_tuple_elem_list_elem_callable_abis", None)
            v.list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = getattr(elem_addr, "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis", None)
            v.list_elem_dict_value_tuple_elem_dict_value_callable_abis = getattr(elem_addr, "list_elem_dict_value_tuple_elem_dict_value_callable_abis", None)
            v.dict_value_callable_abi = getattr(elem_addr, "dict_value_callable_abi", None)
            v.dict_value_list_elem_callable_abi = getattr(elem_addr, "dict_value_list_elem_callable_abi", None)
            v.dict_value_tuple_elem_callable_abis = getattr(elem_addr, "dict_value_tuple_elem_callable_abis", None)
            v.dict_value_tuple_elem_list_elem_callable_abis = getattr(elem_addr, "dict_value_tuple_elem_list_elem_callable_abis", None)
            v.dict_value_tuple_elem_tuple_elem_callable_abis = getattr(elem_addr, "dict_value_tuple_elem_tuple_elem_callable_abis", None)
            v.dict_value_tuple_elem_dict_value_callable_abis = getattr(elem_addr, "dict_value_tuple_elem_dict_value_callable_abis", None)
            v.set_elem_callable_abi = getattr(elem_addr, "set_elem_callable_abi", None)
            v.tuple_elem_callable_abis = getattr(elem_addr, "tuple_elem_callable_abis", None)
            v.tuple_elem_list_elem_callable_abis = getattr(elem_addr, "tuple_elem_list_elem_callable_abis", None)
            v.tuple_elem_tuple_elem_callable_abis = getattr(elem_addr, "tuple_elem_tuple_elem_callable_abis", None)
            v.tuple_elem_dict_value_callable_abis = getattr(elem_addr, "tuple_elem_dict_value_callable_abis", None)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=v,
                lhs=MirOperand(kind="var", value=elem_addr),
            ))
            return v, expr.resolved_type

        obj_var, _ = self._lower_expr(expr.obj)
        idx_var, _ = self._lower_expr(expr.index)
        raise NotImplementedError("subscript lowering not implemented for this type")
