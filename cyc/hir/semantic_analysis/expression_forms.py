"""Non-call expression form inference helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from cyc.features.exceptions import (
    exception_record_field_type,
    is_exception_record_type,
)
from cyc.hir.call_resolution import (
    lookup_module_decl,
)
from cyc.hir.match_narrowing import match_expr_key
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirArrayType,
    HirAttr,
    HirCall,
    HirClass,
    HirConstrainedProtocolType,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirCrefType,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirListLiteral,
    HirListType,
    HirLiteral,
    HirModule,
    HirNameRef,
    HirParam,
    HirPrimitiveType,
    HirPtrType,
    HirRefExpr,
    HirRefType,
    HirSetLiteral,
    HirSetType,
    HirSlice,
    HirSubscript,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirUnsafeCastExpr,
    HirUrefType,
    HirVarDecl,
    HirVariantConsExpr,
    HirVariantType,
    HirVrefExpr,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.type_identity import is_str_hir_type, std_container_type_args

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.expression_form_host import (
        ExpressionFormInferenceHost,
    )

    _ExpressionFormInferenceHostBase = ExpressionFormInferenceHost
else:

    class _ExpressionFormInferenceHostBase:
        pass

__all__: list[str] = ["ExpressionFormInferenceMixin"]


class ExpressionFormInferenceMixin(_ExpressionFormInferenceHostBase):
    """Infer concrete expression forms used by the main expression dispatcher."""

    def _infer_ref_expr(self, expr: HirRefExpr) -> None:
        expr.target = self._normalize_lvalue_candidate(expr.target)
        if not self._is_lvalue_expr(expr.target):
            raise self._type_error_cls("ref(...) target must be an addressable lvalue")
        if isinstance(
            expr.target, HirSubscript
        ) and not self._infer_addressable_subscript_target(expr.target):
            raise self._type_error_cls("ref(...) target must be an addressable lvalue")
        self._infer_expr(expr.target)
        if expr.target.is_readonly:
            raise self._type_error_cls("Cannot bind ref(...) to read-only target")
        if isinstance(expr.target, HirSubscript) and isinstance(
            expr.target.resolved_getitem_function, HirFunction
        ):
            getitem_return = self._resolve_type(
                expr.target.resolved_getitem_function.return_type
            )
            if isinstance(getitem_return, HirCrefType):
                raise self._type_error_cls(
                    "Cannot bind ref(...) to sequence item returned as cref[T]"
                )
            if isinstance(getitem_return, HirRefType):
                expr.resolved_type = getitem_return
                return
        expr.resolved_type = HirRefType(
            inner=expr.target.resolved_type or HirUnresolvedType(name="?")
        )

    def _infer_cref_expr(self, expr: HirCrefExpr) -> None:
        expr.target = self._normalize_lvalue_candidate(expr.target)
        if not self._is_lvalue_expr(expr.target):
            raise self._type_error_cls("cref(...) target must be an addressable lvalue")
        if isinstance(
            expr.target, HirSubscript
        ) and not self._infer_addressable_subscript_target(expr.target):
            raise self._type_error_cls("cref(...) target must be an addressable lvalue")
        self._infer_expr(expr.target)
        expr.resolved_type = HirCrefType(
            inner=expr.target.resolved_type or HirUnresolvedType(name="?")
        )

    def _infer_addressable_subscript_target(self, expr: HirSubscript) -> bool:
        self._infer_expr(expr.obj)
        self._infer_expr(expr.index)
        if self._is_slice_subscript(expr):
            return False
        obj_type = self._resolve_type(expr.obj.resolved_type)
        if isinstance(obj_type, HirCrefType):
            getitem = self._resolve_sequence_getitem(obj_type, expr)
            if getitem is None:
                return False
            item_type = self._resolve_type(getitem.return_type)
            if not isinstance(item_type, HirCrefType):
                return False
            if (
                not isinstance(expr.index, HirSlice)
                and len(getitem.params) >= 2
                and getitem.params[1].type_annotation is not None
            ):
                expr.index = self._coerce_storage_value(
                    expr.index,
                    self._resolve_type(getitem.params[1].type_annotation),
                )
            expr.resolved_getitem_function = getitem
            expr.resolved_type = self._sequence_item_type(getitem.return_type)
            expr.is_readonly = True
            return True
        if isinstance(obj_type, HirPtrType):
            self._check_assignable(
                HirPrimitiveType(kind=PrimitiveKind.INT64),
                cast(HirType, expr.index.resolved_type),
            )
            expr.resolved_type = self._resolve_type(obj_type.inner)
            return True
        if isinstance(obj_type, HirRefType):
            self._check_assignable(
                HirPrimitiveType(kind=PrimitiveKind.INT64),
                cast(HirType, expr.index.resolved_type),
            )
            expr.resolved_type = self._resolve_type(obj_type.inner)
            return True
        if isinstance(obj_type, HirArrayType):
            self._check_assignable(
                HirPrimitiveType(kind=PrimitiveKind.INT64),
                cast(HirType, expr.index.resolved_type),
            )
            expr.resolved_type = obj_type.inner
            return True
        if isinstance(obj_type, HirTupleType):
            self._check_assignable(
                HirPrimitiveType(kind=PrimitiveKind.INT64),
                cast(HirType, expr.index.resolved_type),
            )
            if (
                isinstance(expr.index, HirLiteral)
                and expr.index.kind == "int"
                and isinstance(expr.index.value, int)
            ):
                if 0 <= expr.index.value < len(obj_type.elements):
                    expr.resolved_type = obj_type.elements[expr.index.value]
                    return True
                raise self._type_error_cls(
                    f"Tuple index {expr.index.value} out of bounds for {obj_type}"
                )
            homogeneous = self._tuple_homogeneous_lvalue_type(obj_type)
            if homogeneous is not None:
                expr.resolved_type = homogeneous
                return True
            return False
        if isinstance(obj_type, HirListType):
            self._check_assignable(
                HirPrimitiveType(kind=PrimitiveKind.INT64),
                cast(HirType, expr.index.resolved_type),
            )
            expr.resolved_type = obj_type.inner
            return True
        if isinstance(obj_type, HirDictType):
            self._check_hashable_runtime_type(obj_type.key, "dict key")
            expr.index = self._coerce_storage_value(expr.index, obj_type.key)
            self._check_assignable(
                obj_type.key, cast(HirType, expr.index.resolved_type)
            )
            expr.resolved_type = obj_type.value
            return True
        if obj_type is None:
            return False
        getitem = self._resolve_sequence_getitem(obj_type, expr)
        if getitem is None:
            return False
        item_type = self._resolve_type(getitem.return_type)
        if not isinstance(item_type, (HirRefType, HirCrefType)):
            return False
        expr.index = self._coerce_getitem_index(getitem, expr.index)
        if isinstance(item_type, HirCrefType):
            expr.is_readonly = True
        expr.resolved_getitem_function = getitem
        expr.resolved_type = self._sequence_item_type(getitem.return_type)
        return True

    def _coerce_getitem_index(
        self, getitem: HirFunction, idx: HirExpression
    ) -> HirExpression:
        if (
            isinstance(idx, HirSlice)
            or len(getitem.params) < 2
            or getitem.params[1].type_annotation is None
        ):
            return idx
        expected_idx_type = self._resolve_type(getitem.params[1].type_annotation)
        allow_rvalue_cref = (
            getitem.provenance.is_std_prelude
            or getitem.provenance.origin_module_name == "std"
        )
        idx_is_lvalue = self._is_lvalue_expr(self._normalize_lvalue_candidate(idx))
        if (
            allow_rvalue_cref
            and isinstance(expected_idx_type, HirCrefType)
            and not isinstance(self._resolve_type(idx.resolved_type), HirCrefType)
            and not idx_is_lvalue
        ):
            return self._coerce_storage_value(idx, expected_idx_type.inner)
        return self._coerce_storage_value(idx, expected_idx_type)

    def _infer_cref_load_expr(self, expr: HirCrefLoadExpr) -> None:
        self._infer_expr(expr.source)
        source_type = self._resolve_type(expr.source.resolved_type)
        if not isinstance(source_type, HirCrefType):
            raise self._type_error_cls(
                f"Cannot implicitly load non-cref value {source_type}"
            )
        expr.resolved_type = source_type.inner
        expr.is_readonly = True

    def _infer_vref_expr(self, expr: HirVrefExpr) -> None:
        self._infer_expr(expr.target)
        target_type = self._resolve_type(expr.target_type)
        target_type = self._normalize_class_interface_target_type(target_type)
        source_type = expr.target.resolved_type
        if self._vref_target_is_interface_type_object_constructor(expr, target_type):
            if not isinstance(expr.target, HirCall):
                raise AssertionError("type-object constructor target 必须是 HirCall")
            expr.target.runtime_dispatch.type_object_constructor_result_kind = "owned"
            expr.uses_owned_type_object_constructor_result = True
            expr.target_type = target_type
            expr.resolved_type = HirVrefType(inner=target_type)
            return
        if isinstance(source_type, HirRefType) and not isinstance(
            source_type, HirPtrType
        ):
            source_type = source_type.inner
        if source_type is not None:
            if self._is_protocol_type(target_type):
                self._ensure_protocol_can_be_runtime_vref(target_type)
                source_resolved = self._resolve_type(source_type)
                if not isinstance(
                    source_resolved, HirUnresolvedType
                ) or not self._class_satisfies_protocol_runtime(
                    source_resolved, target_type
                ):
                    raise self._type_error_cls(
                        f"Cannot construct vref[{target_type}] from {source_type}"
                    )
            elif self._is_class_interface_type(target_type):
                if not isinstance(
                    target_type, (HirUnresolvedType, HirConstrainedProtocolType)
                ):
                    raise self._type_error_cls("class interface target must be named")
                source_resolved = self._resolve_type(source_type)
                if (
                    not isinstance(source_resolved, HirUnresolvedType)
                    or source_resolved.name not in self._classes
                ):
                    raise self._type_error_cls(
                        f"Cannot construct vref[{target_type.name}] from {source_type}"
                    )
                target_cls = self._classes[target_type.name]
                source_cls = self._classes[source_resolved.name]
                self._ensure_class_interface_can_be_runtime_vref(target_type)
                self._infer_class(target_cls)
                self._infer_class(source_cls)
                has_interface_surface = bool(
                    self._class_interface_methods_for_type(target_type)
                )
                if target_cls.is_hard_protocol:
                    missing = (
                        self._class_missing_associated_type_bindings_for_interface(
                            target_type, source_cls
                        )
                    )
                    missing.extend(
                        method.source_name or method.name
                        for method in self._class_hard_requirement_methods_for_type(
                            target_type
                        )
                        if self._class_concrete_method_for_requirement(
                            source_cls, method
                        )
                        is None
                    )
                    if missing:
                        names = ", ".join(missing)
                        raise self._type_error_cls(
                            f"{source_resolved.name} does not implement hard "
                            + f"interface requirement(s) {names}"
                        )
                elif has_interface_surface:
                    _ = self._class_missing_interface_methods_for_type(
                        target_type, source_cls
                    )
                else:
                    self._check_assignable(target_type, source_resolved)
                self._ensure_concrete_class(source_cls, f"vref[{target_type.name}]")
            else:
                self._check_assignable(target_type, source_type)
        expr.target_type = target_type
        expr.resolved_type = HirVrefType(inner=target_type)

    def _vref_target_is_interface_type_object_constructor(
        self,
        expr: HirVrefExpr,
        target_type: HirType | None,
    ) -> bool:
        target = expr.target
        if not isinstance(target, HirCall):
            return False
        cases = target.runtime_dispatch.interface_type_object_constructor_cases
        if not cases:
            return False
        if target_type is None:
            return False
        if self._is_protocol_type(target_type):
            self._ensure_protocol_can_be_runtime_vref(target_type)
            return True
        if self._is_class_interface_type(target_type):
            if not isinstance(target_type, HirUnresolvedType):
                return False
            self._ensure_class_interface_can_be_runtime_vref(target_type)
            target_cls = self._classes.get(target_type.name)
            if target_cls is not None:
                self._infer_class(target_cls)
            return True
        return False

    def _infer_unsafe_cast_expr(self, expr: HirUnsafeCastExpr) -> None:
        self._infer_expr(expr.value)
        expr.target_type = self._resolve_type(expr.target_type)
        if not isinstance(expr.target_type, HirRefType):
            raise self._type_error_cls("unsafe_cast target must be ref[T]")
        source_type = self._resolve_type(expr.value.resolved_type)
        if not isinstance(source_type, (HirUrefType, HirVrefType)):
            raise self._type_error_cls(
                "unsafe_cast from non-uref/vref value is not supported"
            )
        expr.resolved_type = expr.target_type

    def _infer_attr_expr(self, expr: HirAttr) -> None:
        self._infer_expr(expr.obj)
        if isinstance(expr.obj, HirNameRef) and isinstance(
            expr.obj.resolved_def, HirModule
        ):
            target = lookup_module_decl(expr.obj.resolved_def, expr.name)
            if isinstance(target, HirFunction):
                self._ensure_function_inferred(target)
                expr.function_value_target = target
                expr.resolved_type = HirFuncType(
                    params=[
                        param.type_annotation or HirUnresolvedType(name="?")
                        for param in target.params
                    ],
                    return_type=self._function_effective_return_type(target)
                    or HirPrimitiveType(kind=PrimitiveKind.NONETYPE),
                )
                return
            if isinstance(target, HirVarDecl):
                expr.resolved_type = target.resolved_type or target.type_annotation
                return
        narrowed_type = self._match_narrowed_expr_type(expr)
        if narrowed_type is not None:
            expr.resolved_type = narrowed_type
            return
        if (
            isinstance(expr.obj, HirNameRef)
            and isinstance(expr.obj.resolved_def, HirVarDecl)
            and expr.obj.resolved_def.is_exception_binding
            and self._is_except_binding_state_view_attr(expr)
        ):
            field_type = exception_record_field_type(expr.name)
            if field_type is not None:
                expr.resolved_type = field_type
                return
        obj_type = self._resolve_type(expr.obj.resolved_type)
        if isinstance(obj_type, (HirRefType, HirCrefType)) and not isinstance(
            obj_type, HirPtrType
        ):
            obj_type = self._resolve_type(obj_type.inner)
        slice_field_type = self._slice_field_type(obj_type, expr.name)
        if slice_field_type is not None:
            expr.resolved_type = slice_field_type
            return
        if isinstance(obj_type, HirUnresolvedType):
            exception_record_field = self._exception_record_field_type(
                obj_type, expr.name
            )
            if exception_record_field is not None:
                expr.resolved_type = exception_record_field
                return
            field_types = self._class_field_types_for_attr_object(obj_type)
            if expr.name in field_types:
                expr.resolved_type = field_types[expr.name]
                return
        obj_display = (
            obj_type.name if isinstance(obj_type, HirUnresolvedType) else str(obj_type)
        )
        raise self._type_error_cls(f"{obj_display} has no field {expr.name}")

    def _class_field_types_for_attr_object(
        self, obj_type: HirUnresolvedType
    ) -> dict[str, HirType]:
        if obj_type.class_field_types:
            return obj_type.class_field_types
        cls = self._classes.get(obj_type.name)
        if isinstance(cls, HirClass):
            self._infer_class(cls)
            return cls.field_types
        return {}

    def _slice_field_type(
        self,
        obj_type: HirType | None,
        field_name: str,
    ) -> HirType | None:
        if not self._is_slice_type(obj_type):
            return None
        if field_name in {"start", "stop", "step"}:
            return HirPrimitiveType(kind=PrimitiveKind.INT64)
        if field_name in {"has_start", "has_stop", "has_step"}:
            return HirPrimitiveType(kind=PrimitiveKind.BOOL)
        raise self._type_error_cls(f"slice has no field {field_name}")

    def _exception_record_field_type(
        self, obj_type: HirUnresolvedType, field_name: str
    ) -> HirType | None:
        if not is_exception_record_type(obj_type):
            return None
        return exception_record_field_type(field_name)

    def _match_narrowed_expr_type(self, expr: HirExpression) -> HirType | None:
        key = match_expr_key(expr)
        if key is None:
            return None
        for mapping in reversed(self._match_narrowing_stack):
            if key in mapping:
                return mapping[key]
        return None

    def _infer_subscript_expr(self, expr: HirSubscript) -> None:
        self._infer_expr(expr.obj)
        self._infer_expr(expr.index)
        narrowed_type = self._match_narrowed_expr_type(expr)
        obj_type = self._resolve_type(expr.obj.resolved_type)
        idx = expr.index
        if isinstance(obj_type, HirCrefType):
            expr.obj = self._coerce_cref_rvalue(expr.obj)
            obj_type = self._resolve_type(expr.obj.resolved_type)
        if isinstance(obj_type, HirPtrType):
            if isinstance(idx, HirSlice) or self._is_slice_type(
                self._resolve_type(idx.resolved_type)
            ):
                raise self._type_error_cls(
                    f"Slice subscript is not supported for {obj_type}"
                )
            self._check_assignable(
                HirPrimitiveType(kind=PrimitiveKind.INT64),
                cast(HirType, idx.resolved_type),
            )
            expr.resolved_type = narrowed_type or self._resolve_type(obj_type.inner)
            return
        if isinstance(obj_type, HirRefType):
            if isinstance(idx, HirSlice):
                self._infer_slice(idx)
            getitem = self._resolve_sequence_getitem(obj_type, expr)
            if getitem is not None:
                expr.index = self._coerce_getitem_index(getitem, idx)
                expr.resolved_getitem_function = getitem
                expr.resolved_type = narrowed_type or self._sequence_item_type(
                    getitem.return_type
                )
                if isinstance(self._resolve_type(getitem.return_type), HirCrefType):
                    expr.is_readonly = True
                return
            if isinstance(idx, HirSlice) or self._is_slice_type(
                self._resolve_type(idx.resolved_type)
            ):
                raise self._type_error_cls(
                    f"Slice subscript is not supported for {obj_type}"
                )
            self._check_assignable(
                HirPrimitiveType(kind=PrimitiveKind.INT64),
                cast(HirType, idx.resolved_type),
            )
            expr.resolved_type = narrowed_type or self._resolve_type(obj_type.inner)
            return
        if is_str_hir_type(obj_type):
            raise self._type_error_cls(
                "str is immutable and does not support subscript or slice access"
            )
        if isinstance(idx, HirSlice):
            self._infer_slice(idx)
            if isinstance(obj_type, HirListType):
                expr.resolved_type = narrowed_type or obj_type
                return
            getitem = self._resolve_sequence_getitem(cast(HirType, obj_type), expr)
            if getitem is not None:
                expr.resolved_getitem_function = getitem
                expr.resolved_type = narrowed_type or self._sequence_item_type(
                    getitem.return_type
                )
                if isinstance(self._resolve_type(getitem.return_type), HirCrefType):
                    expr.is_readonly = True
                return
            raise self._type_error_cls(
                f"Slice subscript is not supported for {obj_type}"
            )
        if self._is_slice_type(self._resolve_type(idx.resolved_type)):
            if isinstance(obj_type, HirListType):
                expr.resolved_type = narrowed_type or obj_type
                expr.is_slice_value_subscript = True
                return
            getitem = self._resolve_sequence_getitem(cast(HirType, obj_type), expr)
            if getitem is not None:
                expr.resolved_getitem_function = getitem
                expr.resolved_type = narrowed_type or self._sequence_item_type(
                    getitem.return_type
                )
                if isinstance(self._resolve_type(getitem.return_type), HirCrefType):
                    expr.is_readonly = True
                return
            raise self._type_error_cls(
                f"Slice subscript is not supported for {obj_type}"
            )
        if isinstance(obj_type, HirVariantType) and narrowed_type is not None:
            expr.resolved_type = narrowed_type
            return
        self._infer_subscript_container(expr, obj_type, idx)
        if narrowed_type is not None:
            expr.resolved_type = narrowed_type

    def _infer_subscript_container(
        self,
        expr: HirSubscript,
        obj_type: HirType | None,
        idx: HirExpression,
    ) -> None:
        """Infer list/array/set/dict/tuple and resolved getitem subscripts."""

        if isinstance(obj_type, HirListType):
            expr.resolved_type = obj_type.inner
        elif isinstance(obj_type, HirArrayType):
            expr.resolved_type = obj_type.inner
            if (
                isinstance(idx, HirLiteral)
                and idx.kind == "int"
                and isinstance(idx.value, int)
            ):
                size = self._resolve_array_size(obj_type.size)
                if isinstance(size, int) and not (0 <= idx.value < size):
                    raise self._type_error_cls(
                        f"Array index {idx.value} out of bounds for {obj_type}"
                    )
        elif (
            isinstance(obj_type, HirSetType)
            or std_container_type_args(obj_type, self._classes, "set") is not None
        ):
            raise self._type_error_cls(
                "set[T] does not support subscript access; use 'value in set' "
                + "or set.contains(value)"
            )
        elif isinstance(obj_type, HirDictType):
            self._check_hashable_runtime_type(obj_type.key, "dict key")
            expr.index = self._coerce_storage_value(idx, obj_type.key)
            self._check_assignable(
                obj_type.key, cast(HirType, expr.index.resolved_type)
            )
            expr.resolved_type = obj_type.value
            resolved_definition = (
                expr.obj.resolved_def if isinstance(expr.obj, HirNameRef) else None
            )
            param_decl = (
                resolved_definition.parameter_declaration
                if isinstance(resolved_definition, HirVarDecl)
                else None
            )
            if (
                isinstance(param_decl, HirParam)
                and param_decl.is_kwargs
                and (
                    not isinstance(expr.index, HirLiteral)
                    or expr.index.kind != "str"
                )
            ):
                raise self._type_error_cls(
                    "**kwargs currently supports only string literal key access"
                )
        elif (
            isinstance(obj_type, HirTupleType)
            and isinstance(idx, HirLiteral)
            and idx.kind == "int"
            and isinstance(idx.value, int)
        ):
            if 0 <= idx.value < len(obj_type.elements):
                expr.resolved_type = obj_type.elements[idx.value]
            else:
                raise self._type_error_cls(
                    f"Tuple index {idx.value} out of bounds for {obj_type}"
                )
        elif isinstance(obj_type, HirTupleType):
            self._check_assignable(
                HirPrimitiveType(kind=PrimitiveKind.INT64),
                cast(HirType, idx.resolved_type),
            )
            expr.resolved_type = self._tuple_iter_value_type(obj_type)
        elif isinstance(obj_type, HirVariantType):
            raise self._type_error_cls(
                f"{obj_type} does not support subscript access without isinstance/match narrowing"
            )
        else:
            getitem = self._resolve_sequence_getitem(cast(HirType, obj_type), expr)
            if getitem is not None:
                expr.index = self._coerce_getitem_index(getitem, idx)
                if std_container_type_args(obj_type, self._classes, "dict") is not None:
                    resolved_definition = (
                        expr.obj.resolved_def
                        if isinstance(expr.obj, HirNameRef)
                        else None
                    )
                    param_decl = (
                        resolved_definition.parameter_declaration
                        if isinstance(resolved_definition, HirVarDecl)
                        else None
                    )
                    if (
                        isinstance(param_decl, HirParam)
                        and param_decl.is_kwargs
                        and (
                            not isinstance(expr.index, HirLiteral)
                            or expr.index.kind != "str"
                        )
                    ):
                        raise self._type_error_cls(
                            "**kwargs currently supports only string literal key access"
                        )
                expr.resolved_getitem_function = getitem
                expr.resolved_type = self._sequence_item_type(getitem.return_type)
                if isinstance(self._resolve_type(getitem.return_type), HirCrefType):
                    expr.is_readonly = True
            else:
                raise self._type_error_cls(
                    f"{obj_type} does not support subscript access"
                )

    def _infer_array_cons_expr(self, expr: HirArrayConsExpr) -> None:
        element_type = self._resolve_type(expr.element_type)
        for element in expr.elements:
            self._infer_expr(element)
            self._check_assignable(
                element_type, cast(HirType, element.resolved_type)
            )
        size = self._resolve_array_size(expr.size)
        if size == "...":
            size = len(expr.elements)
            expr.size = size
        if not isinstance(size, int):
            raise self._type_error_cls("Array size must be a compile-time integer")
        if size < 0:
            raise self._type_error_cls("Array size cannot be negative")
        if not expr.default_initialized and len(expr.elements) != size:
            raise self._type_error_cls(
                f"Array constructor expected {size} elements, got {len(expr.elements)}"
            )
        expr.element_type = element_type
        expr.resolved_type = HirArrayType(inner=element_type, size=size)

    def _infer_variant_cons_expr(self, expr: HirVariantConsExpr) -> None:
        self._infer_expr(expr.value)
        variant_type = self._resolve_type(expr.variant_type)
        if not isinstance(variant_type, HirVariantType):
            raise self._type_error_cls(
                "variant constructor target must be variant[...]"
            )
        selected_index = self._select_variant_member(
            variant_type, cast(HirType, expr.value.resolved_type)
        )
        if selected_index is None:
            raise self._type_error_cls(
                f"Cannot construct {variant_type} from {expr.value.resolved_type}"
            )
        expr.variant_type = variant_type
        expr.selected_index = selected_index
        expr.resolved_type = variant_type
        self._coerce_selected_ref_like_variant_member(expr)

    def _infer_list_literal(self, expr: HirListLiteral) -> None:
        elem_type = None
        for element in expr.elements:
            self._infer_expr(element)
            elem_type = elem_type or element.resolved_type
            if elem_type and element.resolved_type:
                self._check_assignable(elem_type, element.resolved_type)
        if elem_type is not None:
            resolved_elem = self._resolve_type(elem_type)
            expr.elements = [
                self._coerce_storage_value(element, resolved_elem)
                for element in expr.elements
            ]
            expr.resolved_type = self._resolve_type(HirListType(inner=resolved_elem))
            return
        expr.resolved_type = HirListType(inner=HirUnresolvedType(name="?"))

    def _infer_tuple_literal(self, expr: HirTupleLiteral) -> None:
        element_types: list[HirType] = []
        for element in expr.elements:
            self._infer_expr(element)
            element_types.append(element.resolved_type or HirUnresolvedType(name="?"))
        expr.resolved_type = HirTupleType(elements=element_types)

    def _infer_dict_literal(self, expr: HirDictLiteral) -> None:
        key_type = None
        value_type = None
        for key, value in expr.entries:
            self._infer_expr(key)
            self._infer_expr(value)
            key_type = key_type or key.resolved_type
            value_type = value_type or value.resolved_type
            if key_type and key.resolved_type:
                self._check_assignable(key_type, key.resolved_type)
            if value_type and value.resolved_type:
                self._check_assignable(value_type, value.resolved_type)
        if key_type is not None and value_type is not None:
            resolved_key = self._resolve_type(key_type)
            resolved_value = self._resolve_type(value_type)
            self._check_hashable_runtime_type(resolved_key, "dict key")
            expr.entries = [
                (
                    self._coerce_storage_value(key, resolved_key),
                    self._coerce_storage_value(value, resolved_value),
                )
                for key, value in expr.entries
            ]
            expr.resolved_type = self._resolve_type(
                HirDictType(key=resolved_key, value=resolved_value)
            )
            return
        expr.resolved_type = HirDictType(
            key=key_type or HirUnresolvedType(name="?"),
            value=value_type or HirUnresolvedType(name="?"),
        )
        self._check_hashable_runtime_type(expr.resolved_type.key, "dict key")

    def _infer_set_literal(self, expr: HirSetLiteral) -> None:
        elem_type = None
        for element in expr.elements:
            self._infer_expr(element)
            elem_type = elem_type or element.resolved_type
            if elem_type and element.resolved_type:
                self._check_assignable(elem_type, element.resolved_type)
        if elem_type is not None:
            resolved_elem = self._resolve_type(elem_type)
            self._check_hashable_runtime_type(resolved_elem, "set element")
            expr.elements = [
                self._coerce_storage_value(element, resolved_elem)
                for element in expr.elements
            ]
            expr.resolved_type = self._resolve_type(HirSetType(inner=resolved_elem))
            return
        expr.resolved_type = HirSetType(inner=HirUnresolvedType(name="?"))
        self._check_hashable_runtime_type(expr.resolved_type.inner, "set element")
