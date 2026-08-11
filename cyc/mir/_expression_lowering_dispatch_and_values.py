"""Expression lowering 的 dispatch_and_values 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.expressions import (
    Any,
    HirArrayType,
    HirAttr,
    HirBinOp,
    HirCall,
    HirClass,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirFunction,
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
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
    is_variant_family_type,
)


class _ExpressionLoweringDispatchAndValues:
    """封装 MIR expression 的 dispatch_and_values 阶段。"""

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
            fallback = expr.call_metadata.fallback
            if fallback is not None:
                return self._lower_expr(fallback)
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
            if self._callable_target_can_use_clean_abi(resolved) and not self._force_legacy_callable_value_active():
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
            v.mark_callable_environment_owned(bool(captured_args))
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
            if self._callable_target_can_use_clean_abi(target) and not self._force_legacy_callable_value_active():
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
                or (
                    isinstance(resolved, HirVarDecl)
                    and isinstance(resolved.class_alias_target, HirClass)
                )
            )
        ):
            return self._lower_type_object_value(getattr(expr, "_type_object_actual_type", None) or expr.resolved_type)

        if getattr(alloc, "type_hint", None) and self._class_name_from_type(expr.resolved_type or getattr(alloc, "type", None)) is not None:
            return alloc, None

        expr_storage_type = self._canonical_type(expr.resolved_type or getattr(alloc, "type", None))
        if isinstance(expr_storage_type, HirFuncType):
            pass
        elif (
            isinstance(expr_storage_type, (HirListType, HirDictType, HirSetType, HirTupleType))
            or is_variant_family_type(expr_storage_type)
        ):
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
            self._copy_callable_storage_abi(v, alloc)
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
        self._copy_callable_storage_abi(v, alloc)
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
