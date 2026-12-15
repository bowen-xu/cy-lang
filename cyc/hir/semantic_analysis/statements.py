"""Statement inference for HIR type analysis."""

from typing import TYPE_CHECKING, cast, override

from cyc.hir.match_narrowing import match_expr_key
from cyc.hir.nodes import (
    HirArrayType,
    HirAssign,
    HirAttr,
    HirCall,
    HirClass,
    HirCrefType,
    HirDel,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirGlobal,
    HirIf,
    HirListLiteral,
    HirListType,
    HirMatch,
    HirNameRef,
    HirNonlocal,
    HirParam,
    HirPtrType,
    HirRaise,
    HirRefType,
    HirReturn,
    HirSetLiteral,
    HirSlice,
    HirStatement,
    HirSubscript,
    HirTry,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirUnresolvedType,
    HirUrefType,
    HirVarDecl,
    HirVariantConsExpr,
    HirVariantType,
    HirVrefExpr,
    HirVrefType,
    HirWhile,
)
from cyc.hir.type_identity import std_container_type_args

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.statement_host import StatementInferenceHost

    _StatementInferenceHostBase = StatementInferenceHost
else:

    class _StatementInferenceHostBase:
        pass

__all__: list[str] = ["StatementInferenceMixin"]


class StatementInferenceMixin(_StatementInferenceHostBase):
    """Infer statement-local types and validate statement constraints."""

    def _infer_stmt(self, stmt: HirStatement) -> None:
        if isinstance(stmt, HirVarDecl):
            self._infer_var_decl(stmt)
        elif isinstance(stmt, HirTypeAlias):
            self._resolve_type_alias(stmt)
        elif isinstance(stmt, HirReturn):
            self._infer_return_stmt(stmt)
        elif isinstance(stmt, HirExprStmt):
            self._infer_expr(stmt.expr)
        elif isinstance(stmt, HirAssign):
            self._infer_assignment(stmt)
        elif isinstance(stmt, HirDel):
            self._infer_del_stmt(stmt)
        elif isinstance(stmt, HirIf):
            self._infer_if_stmt(stmt)
        elif isinstance(stmt, HirMatch):
            self._infer_match_stmt(stmt)
        elif isinstance(stmt, HirWhile):
            self._infer_while_stmt(stmt)
        elif isinstance(stmt, HirFor):
            self._infer_for_stmt_flow(stmt)
        elif isinstance(stmt, HirTry):
            self._infer_try_stmt(stmt)
        elif isinstance(stmt, HirRaise):
            self._infer_raise_stmt(stmt)
        elif isinstance(stmt, (HirNonlocal, HirGlobal)):
            pass
        elif isinstance(stmt, HirFunction):
            self._infer_function(stmt)

    @override
    def _infer_return_stmt(self, stmt: HirReturn) -> None:
        """Infer return value constraints, ABI coercions, and escape rules."""

        if stmt.value:
            return_constraint = self._current_return_constraint_type
            numeric_return_target = (
                return_constraint
                if return_constraint is not None
                and self._is_numeric_primitive_type(return_constraint)
                else None
            )
            storage_return_target = (
                return_constraint
                if isinstance(
                    self._resolve_type(return_constraint),
                    (HirRefType, HirCrefType, HirVrefType, HirUrefType),
                )
                else None
            )
            return_hint_type = self._current_return_type or return_constraint
            self._infer_return_expression(stmt, return_hint_type)
            if self._infer_current_return_type and self._current_return_type is None:
                if (
                    self._is_none_type(cast(HirType, stmt.value.resolved_type))
                    and return_constraint is None
                ):
                    self._set_inferred_return_none_seen(True)
                    return
                if self._infer_current_return_none_seen:
                    raise self._type_error_cls(
                        "Cannot mix bare return and value return in an inferred-return function"
                    )
                # Update the return type via the statement host property.
                self._current_return_type = (  # pyright: ignore[reportUnannotatedClassAttribute]
                    numeric_return_target
                    or storage_return_target
                    or stmt.value.resolved_type
                )
            elif (
                self._infer_current_return_type
                and return_constraint is None
                and self._is_none_type(cast(HirType, stmt.value.resolved_type))
            ):
                # Reject mixed returns only without an explicit constraint; otherwise let the target type validate None.
                raise self._type_error_cls(
                    "Cannot mix bare return and value return in an inferred-return function"
                )

            effective_return_type = (
                numeric_return_target
                or storage_return_target
                or self._current_return_type
            )
            if effective_return_type is None:
                raise self._type_error_cls(
                    "Cannot return a value from a function without an explicit return type"
                )
            if effective_return_type:
                self._validate_return_value(stmt, return_constraint, effective_return_type)
            return

        return_constraint = self._current_return_constraint_type
        if return_constraint is not None and not self._is_none_type(return_constraint):
            raise self._type_error_cls(
                f"Cannot return None from function returning {return_constraint}"
            )
        if self._infer_current_return_type and self._current_return_type is None:
            self._set_inferred_return_none_seen(True)
        elif self._current_return_type and not self._is_none_type(
            self._current_return_type
        ):
            raise self._type_error_cls(
                f"Cannot return None from function returning {self._current_return_type}"
            )

    def _set_inferred_return_none_seen(self, value: bool) -> None:
        """Update bare-return state via the statement host contract."""

        # Provided by the state facade to maintain a single owner.
        (
            # Write return state via the state facade property setter.
            self._infer_current_return_none_seen  # pyright: ignore[reportUnannotatedClassAttribute]
        ) = value

    def _validate_return_value(
        self,
        stmt: HirReturn,
        return_constraint: HirType | None,
        effective_return_type: HirType,
    ) -> None:
        """Apply protocol, closed-ABI, storage, and escape checks to a return value."""

        if stmt.value is None:
            return
        if return_constraint is not None:
            self._check_explicit_numeric_conversion_assignable(
                return_constraint, cast(HirType, stmt.value.resolved_type)
            )
        current_function = self._current_function
        protocol_return = (
            current_function.protocol_return_type
            if current_function is not None
            else None
        )
        if protocol_return is not None:
            self._check_protocol_return_value(protocol_return, stmt.value)
            stmt.value = self._coerce_protocol_value(protocol_return, stmt.value)
        if self._current_return_closed_abi:
            return_type = self._resolve_type(self._current_return_type)
            closed_actual_type = stmt.value.resolved_type
            if isinstance(return_type, HirVariantType) and isinstance(
                stmt.value, HirVariantConsExpr
            ):
                closed_actual_type = stmt.value.value.resolved_type
            reason = self._closed_interface_value_mismatch(
                cast(HirType, self._current_return_type),
                cast(HirType, closed_actual_type),
            )
            if reason is not None:
                if reason.startswith("by-value class interface parameters require"):
                    reason = reason.replace("parameters", "values", 1)
                if reason.startswith("variant interface parameters require"):
                    reason = reason.replace("parameters", "values", 1)
                source_name = (
                    current_function.source_name
                    if current_function is not None
                    else "<function>"
                )
                source_label = self._interface_callable_label(current_function)
                raise self._type_error_cls(
                    f"{source_label} {source_name} return type has closed ABI "
                    + f"type {self._current_return_type}; got {closed_actual_type}: "
                    + reason
                )
            value_type = self._resolve_type(stmt.value.resolved_type)
            if isinstance(return_type, HirVariantType) and (
                isinstance(stmt.value, HirVariantConsExpr)
                or not isinstance(value_type, HirVariantType)
            ):
                stmt.value = self._box_closed_interface_variant_expr(
                    return_type, stmt.value
                )
        stmt.value = self._coerce_storage_value(stmt.value, effective_return_type)
        self._check_vref_return_does_not_escape_local(stmt.value)
        self._check_function_value_runtime_escape(
            effective_return_type, stmt.value, context="return"
        )
        self._check_explicit_numeric_conversion_assignable(
            effective_return_type, cast(HirType, stmt.value.resolved_type)
        )

    def _infer_return_expression(
        self,
        stmt: HirReturn,
        return_hint_type: HirType | None,
    ) -> None:
        """Infer a return expression and apply storage/variant normalization."""

        if stmt.value is None:
            return
        if return_hint_type and isinstance(
            stmt.value, (HirListLiteral, HirDictLiteral, HirSetLiteral)
        ):
            stmt.value = self._infer_storage_expr(stmt.value, return_hint_type)
        else:
            self._infer_expr(stmt.value)
        if (
            return_hint_type
            and self._is_variant_target(return_hint_type)
            and not isinstance(stmt.value, HirVariantConsExpr)
            and not self._current_return_closed_abi
        ):
            stmt.value = self._box_variant_expr(return_hint_type, stmt.value)

    def _check_vref_return_does_not_escape_local(self, expr: HirExpression) -> None:
        if not isinstance(self._resolve_type(expr.resolved_type), HirVrefType):
            return
        if not isinstance(expr, HirVrefExpr):
            return
        target = expr.target
        if isinstance(target, HirNameRef) and isinstance(
            target.resolved_def, HirVarDecl
        ):
            target_type = self._resolve_type(target.resolved_type)
            if isinstance(target_type, (HirRefType, HirCrefType)):
                return
            current = self._current_function
            if self._vref_return_targets_current_self(target):
                return
            scope = current.scope if current is not None else None
            if (
                scope is not None
                and scope.lookup_local(target.name) is target.resolved_def
            ):
                raise self._type_error_cls("Cannot return vref to local value")

    def _vref_return_targets_current_self(self, target: HirNameRef) -> bool:
        if target.name != "self":
            return False
        current = self._current_function
        params = current.params if current is not None else []
        if not params or params[0].name != "self":
            return False
        resolved = target.resolved_def
        if resolved is params[0]:
            return True
        return isinstance(resolved, (HirParam, HirVarDecl)) and resolved.name == "self"

    def _infer_assignment(self, stmt: HirAssign) -> None:
        self._infer_expr(stmt.value)
        stmt.target = self._normalize_lvalue_candidate(stmt.target)
        if isinstance(stmt.target, HirNameRef):
            self._check_writable_target(stmt.target)
            stmt.value = self._infer_name_assignment(stmt.target, stmt.value)
            self._invalidate_match_narrowing_for_name_assignment(stmt.target)
            self._resolve_class_assignment(stmt)
        elif isinstance(stmt.target, HirTupleLiteral):
            self._infer_tuple_assignment(stmt.target, stmt.value)
        elif isinstance(stmt.target, HirAttr):
            self._check_writable_target(stmt.target)
            stmt.value = self._infer_attr_assignment(stmt.target, stmt.value)
            self._invalidate_match_narrowing_for_assignment_target(stmt.target)
            self._resolve_class_assignment(stmt)
        elif isinstance(stmt.target, HirCall):
            self._check_writable_target(stmt.target)
            self._infer_expr(stmt.target)
            self._invalidate_match_narrowing_for_assignment_target(stmt.target)
            self._resolve_class_assignment(stmt)
        elif isinstance(stmt.target, HirSubscript):
            self._check_writable_target(stmt.target)
            stmt.value = self._infer_subscript_assignment(stmt.target, stmt.value)
            self._invalidate_match_narrowing_for_assignment_target(stmt.target)
            self._resolve_class_assignment(stmt)
        else:
            self._check_writable_target(stmt.target)

    def _infer_name_assignment(
        self, target_expr: HirNameRef, value: HirExpression
    ) -> HirExpression:
        target = target_expr.resolved_def
        if isinstance(target, HirVarDecl) and target.resolved_type:
            if target.is_const:
                raise self._type_error_cls(
                    f"Cannot reassign const variable {target_expr.name}"
                )
            if isinstance(self._resolve_type(target.resolved_type), HirCrefType):
                raise self._type_error_cls(
                    f"Cannot reassign cref variable {target_expr.name}"
                )
            if self._is_protocol_type(target.resolved_type):
                target.resolved_type = self._protocol_storage_type(target.resolved_type)
            if isinstance(value, (HirListLiteral, HirDictLiteral, HirSetLiteral)):
                value = self._infer_storage_expr(value, target.resolved_type)
            value = self._coerce_protocol_value(
                target.protocol_annotation or target.resolved_type,
                value,
            )
            if self._is_variant_target(target.resolved_type) and not isinstance(
                value, HirVariantConsExpr
            ):
                value = self._box_variant_expr(target.resolved_type, value)
            self._check_function_value_runtime_escape(target.resolved_type, value)
            self._check_assignable(
                target.resolved_type,
                cast(HirType, value.resolved_type),
            )
        self._assigned.add(target_expr.name)
        self._mark_ref_reassigned(target_expr.name)
        return value

    def _invalidate_match_narrowing_for_name_assignment(
        self, target_expr: HirNameRef
    ) -> None:
        key = match_expr_key(target_expr)
        if key is None:
            return
        target = target_expr.resolved_def
        if not isinstance(target, HirVarDecl) or target.resolved_type is None:
            return
        self._match_narrowing_stack.append(
            {key: self._resolve_type(target.resolved_type)}
        )

    def _invalidate_match_narrowing_for_assignment_target(
        self, target: HirExpression
    ) -> None:
        key = match_expr_key(target)
        if key is None:
            return
        target_type = self._resolve_type(target.resolved_type)
        if target_type is None:
            return
        self._match_narrowing_stack.append({key: target_type})

    def _infer_attr_assignment(
        self, target: HirAttr, value: HirExpression
    ) -> HirExpression:
        declared_type = target.declared_target_type
        if declared_type is not None:
            target_type = self._protocol_storage_type(
                self._storage_type_context(declared_type)
            )
            self._infer_expr(target.obj)
            cls = self._class_for_attr_assignment_target(target)
            if cls is not None:
                target.resolved_type = self._record_external_class_field(
                    cls, target.name, target_type
                )
                target_type = target.resolved_type
            else:
                self._infer_expr(target)
                existing_type = self._resolve_type(target.resolved_type)
                if not (
                    isinstance(existing_type, HirUnresolvedType)
                    and existing_type.name == "?"
                ):
                    assert existing_type is not None
                    self._check_assignable(
                        existing_type, target_type
                    )
                    self._check_assignable(
                        target_type, existing_type
                    )
                target.resolved_type = target_type
        else:
            self._infer_expr(target.obj)
            cls = self._class_for_attr_assignment_target(target)
            if cls is not None:
                target_type = cls.field_types.get(
                    target.name,
                    HirUnresolvedType(name="?"),
                )
                target.resolved_type = target_type
            else:
                self._infer_expr(target)
                target_type = self._resolve_type(target.resolved_type)
        if isinstance(target_type, HirUnresolvedType) and target_type.name == "?":
            return value
        if isinstance(value, (HirListLiteral, HirDictLiteral, HirSetLiteral)):
            value = self._infer_storage_expr(value, cast(HirType, target_type))
        else:
            value = self._coerce_storage_value(value, cast(HirType, target_type))
        self._check_assignable(
            cast(HirType, target_type), cast(HirType, value.resolved_type)
        )
        return value

    def _class_for_attr_assignment_target(self, target: HirAttr) -> HirClass | None:
        obj_type = self._resolve_type(target.obj.resolved_type)
        if isinstance(obj_type, (HirRefType, HirCrefType)):
            obj_type = self._resolve_type(obj_type.inner)
        if isinstance(obj_type, HirUnresolvedType):
            return self._classes.get(obj_type.name)
        return None

    def _infer_tuple_assignment(
        self, target: HirTupleLiteral, value: HirExpression
    ) -> None:
        if not isinstance(value.resolved_type, HirTupleType):
            raise self._type_error_cls("Cannot destructure non-tuple value")
        if len(target.elements) != len(value.resolved_type.elements):
            raise self._type_error_cls("Tuple destructuring arity mismatch")
        for target_expr, value_type in zip(
            target.elements, value.resolved_type.elements
        ):
            self._infer_destructure_target(target_expr, value_type)

    def _infer_destructure_target(
        self, target: HirExpression, value_type: HirType
    ) -> None:
        self._check_writable_target(target)
        if isinstance(target, HirNameRef):
            self._infer_tuple_name_assignment(target, value_type)
            return
        if isinstance(target, HirAttr):
            self._infer_expr(target)
            self._check_assignable(cast(HirType, target.resolved_type), value_type)
            return
        if isinstance(target, HirCall):
            self._infer_expr(target.callee)
            target_type = self._resolve_type(target.callee.resolved_type)
            if not isinstance(target_type, HirRefType):
                raise self._type_error_cls(
                    "Destructuring call target must be ref[T] dereference"
                )
            self._check_assignable(target_type.inner, value_type)
            return
        if isinstance(target, HirSubscript):
            self._infer_expr(target)
            self._check_assignable(cast(HirType, target.resolved_type), value_type)
            return
        raise self._type_error_cls(
            f"Unsupported destructuring target: {type(target).__name__}"
        )

    def _infer_tuple_name_assignment(
        self, target_expr: HirNameRef, value_type: HirType
    ) -> None:
        target = target_expr.resolved_def
        if isinstance(target, HirVarDecl) and target.resolved_type:
            if target.is_const:
                raise self._type_error_cls(
                    f"Cannot reassign const variable {target_expr.name}"
                )
            if isinstance(self._resolve_type(target.resolved_type), HirCrefType):
                raise self._type_error_cls(
                    f"Cannot reassign cref variable {target_expr.name}"
                )
            self._check_assignable(target.resolved_type, value_type)
        elif isinstance(target, HirVarDecl):
            target.resolved_type = value_type
        self._assigned.add(target_expr.name)
        self._mark_ref_reassigned(target_expr.name)

    def _infer_subscript_assignment(
        self, target: HirSubscript, value: HirExpression
    ) -> HirExpression:
        self._infer_expr(target.obj)
        self._infer_expr(target.index)
        if isinstance(target.index, HirSlice):
            self._infer_slice(target.index)
        obj_type = self._resolve_type(target.obj.resolved_type)
        if isinstance(value, (HirListLiteral, HirDictLiteral, HirSetLiteral)):
            expected_subscript_val = self._expected_container_subscript_value_type(
                obj_type, target
            )
            if expected_subscript_val is not None:
                value = self._infer_storage_expr(value, expected_subscript_val)
        setitem = self._resolve_sequence_setitem(cast(HirType, obj_type), target, value)
        if setitem is not None:
            allow_rvalue_cref = (
                setitem.provenance.is_std_prelude
                or setitem.provenance.origin_module_name == "std"
            )
            if (
                not isinstance(target.index, HirSlice)
                and len(setitem.params) >= 2
                and setitem.params[1].type_annotation is not None
            ):
                expected_idx_type = self._resolve_type(setitem.params[1].type_annotation)
                norm_idx = self._normalize_lvalue_candidate(target.index)
                idx_is_lvalue = (
                    (
                        isinstance(norm_idx, HirNameRef)
                        and isinstance(norm_idx.resolved_def, HirVarDecl)
                    )
                    or isinstance(norm_idx, HirAttr)
                    or (
                        isinstance(norm_idx, HirSubscript)
                        and not isinstance(norm_idx.index, HirSlice)
                        and not self._is_slice_type(
                            self._resolve_type(norm_idx.index.resolved_type)
                        )
                    )
                )
                if (
                    allow_rvalue_cref
                    and isinstance(expected_idx_type, HirCrefType)
                    and not isinstance(
                        self._resolve_type(target.index.resolved_type), HirCrefType
                    )
                    and not idx_is_lvalue
                ):
                    target.index = self._coerce_storage_value(
                        target.index, expected_idx_type.inner
                    )
                else:
                    target.index = self._coerce_storage_value(
                        target.index, expected_idx_type
                    )
                idx_check_type = (
                    self._resolve_type(expected_idx_type.inner)
                    if isinstance(expected_idx_type, HirCrefType)
                    else expected_idx_type
                )
                actual_idx_type = self._resolve_type(target.index.resolved_type)
                if isinstance(actual_idx_type, HirCrefType):
                    actual_idx_type = self._resolve_type(actual_idx_type.inner)
                self._check_assignable(
                    idx_check_type,
                    cast(HirType, actual_idx_type),
                )
            if len(setitem.params) >= 3 and setitem.params[2].type_annotation is not None:
                expected_val_type = self._resolve_type(setitem.params[2].type_annotation)
                norm_val = self._normalize_lvalue_candidate(value)
                val_is_lvalue = (
                    (
                        isinstance(norm_val, HirNameRef)
                        and isinstance(norm_val.resolved_def, HirVarDecl)
                    )
                    or isinstance(norm_val, HirAttr)
                    or (
                        isinstance(norm_val, HirSubscript)
                        and not isinstance(norm_val.index, HirSlice)
                        and not self._is_slice_type(
                            self._resolve_type(norm_val.index.resolved_type)
                        )
                    )
                )
                if (
                    allow_rvalue_cref
                    and isinstance(expected_val_type, HirCrefType)
                    and not isinstance(
                        self._resolve_type(value.resolved_type), HirCrefType
                    )
                    and not val_is_lvalue
                ):
                    value = self._coerce_storage_value(value, expected_val_type.inner)
                else:
                    value = self._coerce_storage_value(value, expected_val_type)
                val_check_type = (
                    self._resolve_type(expected_val_type.inner)
                    if isinstance(expected_val_type, HirCrefType)
                    else expected_val_type
                )
                actual_val_type = self._resolve_type(value.resolved_type)
                if isinstance(actual_val_type, HirCrefType):
                    actual_val_type = self._resolve_type(actual_val_type.inner)
                self._check_assignable(
                    val_check_type,
                    cast(HirType, actual_val_type),
                )
            target.resolved_setitem = setitem
            target.resolved_type = value.resolved_type
            return value
        self._infer_expr(target)
        if isinstance(obj_type, (HirListType, HirArrayType)):
            target.resolved_type = obj_type.inner
        elif isinstance(obj_type, HirDictType):
            target.resolved_type = obj_type.value
        resolved_getitem = target.resolved_getitem_function
        if isinstance(resolved_getitem, HirFunction):
            getitem_return = self._resolve_type(resolved_getitem.return_type)
            if not isinstance(getitem_return, HirRefType):
                raise self._type_error_cls(
                    "sequence protocol item assignment requires __getitem__ returning ref[T]"
                )
        target_resolved_type = self._resolve_type(target.resolved_type)
        if (
            isinstance(target_resolved_type, HirUnresolvedType)
            and target_resolved_type.name == "?"
        ):
            raise self._type_error_cls(
                f"{obj_type} does not support subscript assignment"
            )
        declared_type = target.declared_target_type
        if declared_type is not None:
            existing_type = self._resolve_type(target.resolved_type)
            target_type = self._storage_type_context(declared_type)
            if not (
                isinstance(existing_type, HirUnresolvedType)
                and existing_type.name == "?"
            ):
                assert existing_type is not None
                self._check_assignable(
                    existing_type, target_type
                )
                self._check_assignable(
                    target_type, existing_type
                )
            target.resolved_type = target_type
        if isinstance(target.index, HirSlice) or self._is_slice_type(
            self._resolve_type(target.index.resolved_type)
        ):
            target_type = self._resolve_type(
                obj_type if isinstance(obj_type, HirListType) else target.resolved_type
            )
            value_type = self._resolve_type(value.resolved_type)
            if not isinstance(target_type, HirListType) or not isinstance(
                value_type, HirListType
            ):
                raise self._type_error_cls(
                    "Slice assignment currently requires list[T] = list[T]"
                )
            self._check_assignable(target_type, value_type)
            target.resolved_type = target_type
            if isinstance(target.index, HirSlice):
                self._check_simple_slice_assignment(target.index)
            return value
        obj_type = self._resolve_type(target.obj.resolved_type)
        if isinstance(obj_type, HirDictType):
            target.index = self._coerce_storage_value(target.index, obj_type.key)
        value = self._coerce_storage_value(
            value, cast(HirType, target.resolved_type)
        )
        self._check_assignable(
            cast(HirType, target.resolved_type), cast(HirType, value.resolved_type)
        )
        return value

    def _infer_del_stmt(self, stmt: HirDel) -> None:
        self._infer_expr(stmt.target)
        target_type = self._resolve_type(stmt.target.resolved_type)
        if not isinstance(target_type, HirRefType) or isinstance(
            target_type, HirPtrType
        ):
            raise self._type_error_cls("del target must be ref[T]")
        inner = self._resolve_type(target_type.inner)
        if isinstance(inner, HirArrayType):
            self._mark_deleted_ref_name(stmt.target)
            return
        if not isinstance(inner, HirUnresolvedType) or inner.name not in self._classes:
            raise self._type_error_cls(
                "del currently supports only ref[class] and ref[array[T, N]]"
            )
        self._mark_deleted_ref_name(stmt.target)

    def _expected_container_subscript_value_type(
        self,
        obj_type: HirType | None,
        target: HirSubscript,
    ) -> HirType | None:
        if obj_type is None:
            return None
        owner_type = obj_type
        if isinstance(owner_type, HirRefType) and not isinstance(owner_type, HirPtrType):
            owner_type = self._resolve_type(owner_type.inner)
        if isinstance(owner_type, HirArrayType):
            return owner_type.inner
        list_args = std_container_type_args(owner_type, self._classes, "list")
        if list_args is not None:
            is_slice = isinstance(target.index, HirSlice) or self._is_slice_type(
                self._resolve_type(target.index.resolved_type)
            )
            return owner_type if is_slice else list_args[0]
        dict_args = std_container_type_args(owner_type, self._classes, "dict")
        if dict_args is not None:
            return dict_args[1]
        if isinstance(owner_type, HirListType):
            is_slice = isinstance(target.index, HirSlice) or self._is_slice_type(
                self._resolve_type(target.index.resolved_type)
            )
            return owner_type if is_slice else owner_type.inner
        if isinstance(owner_type, HirDictType):
            return owner_type.value
        return None
