"""Expression inference helpers for HIR type analysis."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, override

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.features.exceptions import is_exception_record_type
from cyc.grounding.grounded import GroundedFunction
from cyc.hir.call_resolution import lookup_method_overloads, resolve_call_overload
from cyc.hir.decorators import (
    decorators_mark_const_method,
    decorators_mark_staticmethod,
)
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirArrayType,
    HirAttr,
    HirBinOp,
    HirCall,
    HirClass,
    HirConstType,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirCrefType,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirHasattr,
    HirIsinstance,
    HirKwStarArg,
    HirListLiteral,
    HirListType,
    HirLiteral,
    HirModule,
    HirNameRef,
    HirNewExpr,
    HirPrimitiveType,
    HirProtocol,
    HirPtrType,
    HirRefExpr,
    HirRefType,
    HirSetLiteral,
    HirSetType,
    HirSlice,
    HirStarArg,
    HirSubscript,
    HirTernary,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirTypeExpr,
    HirTypeObjectType,
    HirUnaryOp,
    HirUnresolvedType,
    HirUnsafeCastExpr,
    HirVarDecl,
    HirVariantConsExpr,
    HirVrefExpr,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.call_expressions import BUILTIN_CALL_NAMES
from cyc.hir.semantic_analysis.ptr_intrinsic_calls import (
    check_same_ptr_element_types,
    is_none_or_void_primitive,
)
from cyc.hir.type_identity import semantic_types_equal

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.expression_host import ExpressionInferenceHost

    _ExpressionInferenceHostBase = ExpressionInferenceHost
else:

    class _ExpressionInferenceHostBase:
        pass

__all__: list[str] = ["ExpressionInferenceMixin"]


class ExpressionInferenceMixin(_ExpressionInferenceHostBase):
    """Infer types for HIR expressions and expression-local helper forms."""

    def _check_name_ref_definite_assignment(self, expr: HirExpression) -> None:
        if not isinstance(expr, HirNameRef):
            return
        declaration = expr.resolved_def
        if not isinstance(declaration, HirVarDecl) or declaration.is_global:
            return
        if expr.name not in self._assigned:
            raise self._type_error_cls(f"Variable used before assignment: {expr.name}")

    @override
    def _infer_expr(self, expr: HirExpression) -> None:
        # resolved_type is a type cache reused across flow branches and must not bypass
        # the current path's definite-assignment check; a NameRef may be inferred on another path.
        self._check_name_ref_definite_assignment(expr)
        narrowed_type = self._match_narrowed_expr_type(expr)
        if narrowed_type is not None:
            # Post-write narrowing on member/subscript writes only overrides result type;
            # MIR still needs the full address-chain type and resolved __getitem__ metadata.
            if isinstance(expr, HirAttr):
                self._infer_expr(expr.obj)
            elif isinstance(expr, HirSubscript):
                self._infer_subscript_expr(expr)
            expr.resolved_type = narrowed_type
            return

        if expr.resolved_type is not None:
            return

        if isinstance(expr, HirNameRef):
            self._infer_name_ref_expr(expr)
        elif isinstance(expr, HirLiteral):
            expr.resolved_type = self._literal_type(expr)
        elif isinstance(expr, HirBinOp):
            self._infer_expr(expr.left)
            self._infer_expr(expr.right)
            original_right = expr.right
            expr.left = self._coerce_cref_rvalue(expr.left)
            expr.right = self._coerce_cref_rvalue(expr.right)
            if (
                expr.op in ("in", "notin", "not in")
                and expr.right is not original_right
            ):
                expr.membership_dispatch.cref_receiver = original_right
            expr.resolved_type = self._binop_type(expr)
        elif isinstance(expr, HirUnaryOp):
            self._infer_expr(expr.operand)
            expr.resolved_type = self._unary_type(expr)
        elif isinstance(expr, HirCall):
            self._infer_call_expr(expr)
        elif isinstance(expr, (HirStarArg, HirKwStarArg)):
            self._infer_expr(expr.value)
            expr.resolved_type = expr.value.resolved_type
        elif isinstance(expr, HirGenericClassConsExpr):
            self._infer_generic_class_cons_expr(expr)
        elif isinstance(expr, HirGenericClassTypeObjectExpr):
            self._infer_generic_class_type_object_expr(expr)
        elif isinstance(expr, HirTernary):
            self._infer_expr(expr.cond)
            self._infer_expr(expr.true_val)
            self._infer_expr(expr.false_val)
            expr.resolved_type = expr.true_val.resolved_type
            if expr.true_val.resolved_type and expr.false_val.resolved_type:
                self._check_assignable(
                    expr.true_val.resolved_type, expr.false_val.resolved_type
                )
        elif isinstance(expr, (HirIsinstance, HirTypeExpr, HirHasattr)):
            self._infer_reflection_expr(expr)
        elif isinstance(expr, HirRefExpr):
            self._infer_ref_expr(expr)
        elif isinstance(expr, HirCrefExpr):
            self._infer_cref_expr(expr)
        elif isinstance(expr, HirCrefLoadExpr):
            self._infer_cref_load_expr(expr)
        elif isinstance(expr, HirVrefExpr):
            self._infer_vref_expr(expr)
        elif isinstance(expr, HirUnsafeCastExpr):
            self._infer_unsafe_cast_expr(expr)
        elif isinstance(expr, HirNewExpr):
            self._infer_new_expr(expr)
        elif isinstance(expr, HirAttr):
            self._infer_attr_expr(expr)
        elif isinstance(expr, HirSubscript):
            self._infer_subscript_expr(expr)
        elif isinstance(expr, HirSlice):
            self._infer_slice(expr)
        elif isinstance(expr, HirArrayConsExpr):
            self._infer_array_cons_expr(expr)
        elif isinstance(expr, HirVariantConsExpr):
            self._infer_variant_cons_expr(expr)
        elif isinstance(expr, HirListLiteral):
            self._infer_list_literal(expr)
        elif isinstance(expr, HirTupleLiteral):
            self._infer_tuple_literal(expr)
        elif isinstance(expr, HirDictLiteral):
            self._infer_dict_literal(expr)
        elif isinstance(expr, HirSetLiteral):
            self._infer_set_literal(expr)
        elif isinstance(expr, HirVarDecl):
            self._infer_var_decl(expr)

    def _infer_reflection_expr(
        self, expr: HirIsinstance | HirTypeExpr | HirHasattr
    ) -> None:
        """Infer reflection semantics and result types for isinstance/type/hasattr."""

        subject = expr.expr if isinstance(expr, (HirIsinstance, HirTypeExpr)) else expr.obj
        self._infer_expr(subject)
        if isinstance(expr, HirIsinstance):
            expr.type = self._resolve_type(expr.type)
            if self._is_class_interface_type(expr.type):
                self._record_class_interface_runtime_target(expr.type)
            result_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        elif isinstance(expr, HirTypeExpr):
            result_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        else:
            result_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        if isinstance(expr, (HirIsinstance, HirTypeExpr)):
            if self._is_except_exception_binding_expr(subject):
                expr.exception_reflection_kind = "except_exception"
            elif self._is_exception_record_type(
                self._resolve_type(subject.resolved_type)
            ):
                expr.exception_reflection_kind = "exception_record"
        expr.resolved_type = result_type

    def _infer_name_ref_expr(self, expr: HirNameRef) -> None:
        """Infer variable, function, type-object, and builtin semantics for a name reference."""

        generic_type_object = expr.generic_type_object_type
        if generic_type_object is not None:
            expr.resolved_type = HirTypeObjectType(inner=generic_type_object)
        elif expr.resolved_def and isinstance(expr.resolved_def, HirVarDecl):
            expr.resolved_type = expr.resolved_def.resolved_type
            if expr.resolved_type is None:
                expr.resolved_type = self._redefined_var_type(expr.resolved_def)
            if (
                expr.resolved_type is None
                and expr.name == "self"
                and self._current_class is not None
            ):
                expr.resolved_type = HirUnresolvedType(name=self._current_class.name)
        elif expr.resolved_def and isinstance(
            expr.resolved_def, (HirFunction, HirClass, HirProtocol, HirModule)
        ):
            if isinstance(expr.resolved_def, HirFunction):
                func = expr.resolved_def
                self._ensure_function_inferred(func)
                expr.resolved_type = HirFuncType(
                    params=[
                        param.type_annotation or HirUnresolvedType(name="?")
                        for param in func.params
                    ],
                    return_type=self._function_effective_return_type(func)
                    or HirPrimitiveType(kind=PrimitiveKind.NONETYPE),
                )
            elif isinstance(expr.resolved_def, (HirClass, HirProtocol)):
                expr.resolved_type = HirTypeObjectType(
                    inner=HirUnresolvedType(name=expr.resolved_def.name)
                )
        elif (
            expr.name in BUILTIN_CALL_NAMES
            or expr.name in BUILTIN_EXCEPTIONS
            or self._grounding.is_function(expr.name)
        ):
            return
        else:
            raise self._type_error_cls(f"Undefined name: {expr.name}")

    def _literal_type(self, lit: HirLiteral) -> HirType:
        if lit.kind == "int":
            return HirPrimitiveType(kind=PrimitiveKind.INT64)
        elif lit.kind == "float":
            return HirPrimitiveType(kind=PrimitiveKind.FLOAT64)
        elif lit.kind == "str":
            return HirUnresolvedType(name="str")
        elif lit.kind == "bool":
            return HirPrimitiveType(kind=PrimitiveKind.BOOL)
        elif lit.kind == "none":
            return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        return HirPrimitiveType(kind=PrimitiveKind.INT64)

    def _unary_type(self, expr: HirUnaryOp) -> HirType:
        operand_type = self._resolve_type(expr.operand.resolved_type)
        if expr.op == "not":
            return HirPrimitiveType(kind=PrimitiveKind.BOOL)
        method_name = {
            "+": "__pos__",
            "-": "__neg__",
            "~": "__invert__",
        }.get(expr.op)
        if method_name is not None and isinstance(operand_type, HirPrimitiveType):
            type_name = operand_type.kind.name.lower()
            target = self._grounding.primitive_method_function(
                type_name, method_name, ()
            )
            if isinstance(target, GroundedFunction):
                return self._resolve_type(HirUnresolvedType(name=target.return_type))
            raise self._type_error_cls(
                f"Unsupported unary operator {expr.op} for {operand_type}"
            )
        raise self._type_error_cls(
            f"Unsupported unary operator {expr.op} for {operand_type}"
        )

    def _binop_type(self, expr: HirBinOp) -> HirType:
        lt = expr.left.resolved_type
        rt = expr.right.resolved_type

        if lt is None or rt is None:
            return HirPrimitiveType(kind=PrimitiveKind.INT64)

        if self._is_exception_record_type(
            self._resolve_type(lt)
        ) or self._is_exception_record_type(self._resolve_type(rt)):
            raise self._type_error_cls(
                "ExceptionRecord does not implicitly convert to str; use e.message"
            )

        lk = self._kind_name(lt)
        rk = self._kind_name(rt)

        operator_func = self._resolve_operator_overload(expr)
        if operator_func is not None:
            return (
                self._resolve_type(operator_func.return_type)
                if operator_func.return_type
                else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
            )

        comparison_type = self._comparison_binop_type(expr, lt, rt, lk, rk)
        if comparison_type is not None:
            return comparison_type

        # Logical operators → bool
        if expr.op in ("and", "or"):
            return HirPrimitiveType(kind=PrimitiveKind.BOOL)

        pointer_type = self._pointer_binop_type(expr, lt, rt)
        if pointer_type is not None:
            return pointer_type

        resolved_left = self._resolve_type(lt)
        resolved_right = self._resolve_type(rt)
        if expr.op == "+" and isinstance(resolved_left, HirListType):
            if not isinstance(resolved_right, HirListType):
                raise self._type_error_cls(
                    f"Cannot concatenate list with non-list: {lt} + {rt}"
                )
            self._check_assignable(resolved_left, resolved_right)
            self._check_assignable(resolved_right, resolved_left)
            return resolved_left

        unwrapped_left = (
            self._resolve_type(resolved_left.inner)
            if isinstance(resolved_left, HirConstType)
            else resolved_left
        )
        unwrapped_right = (
            self._resolve_type(resolved_right.inner)
            if isinstance(resolved_right, HirConstType)
            else resolved_right
        )
        if (
            expr.op == "%"
            and isinstance(unwrapped_left, HirPrimitiveType)
            and isinstance(unwrapped_right, HirPrimitiveType)
        ):
            result_kind = self._primitive_mod_result_kind(
                unwrapped_left.kind, unwrapped_right.kind
            )
            if result_kind is None:
                raise self._type_error_cls(
                    f"Unsupported primitive operator {lk} {expr.op} {rk}"
                )
            return HirPrimitiveType(kind=result_kind)

        method_name = self._operator_method_name(expr.op)
        if method_name and isinstance(unwrapped_left, HirPrimitiveType):
            if isinstance(unwrapped_right, HirPrimitiveType):
                left_name = unwrapped_left.kind.name.lower()
                right_name = unwrapped_right.kind.name.lower()
                target = self._grounding.primitive_method_function(
                    left_name, method_name, (right_name,)
                )
                if target is False or target is None:
                    raise self._type_error_cls(
                        f"Unsupported primitive operator {left_name} {expr.op} {right_name}"
                    )
                if not isinstance(target, GroundedFunction):
                    raise self._type_error_cls(
                        "Invalid primitive operator metadata for "
                        + f"{left_name} {expr.op} {right_name}"
                    )
                return self._resolve_type(HirUnresolvedType(name=target.return_type))
            if not (
                isinstance(unwrapped_right, HirUnresolvedType)
                and unwrapped_right.name == "?"
            ):
                raise self._type_error_cls(
                    f"Unsupported primitive operator {unwrapped_left.kind.name.lower()} "
                    + f"{expr.op} {unwrapped_right}"
                )

        # Arithmetic → promote to wider type
        key = (lk, rk)
        if key in self._BINOP_RESULT:
            return HirPrimitiveType(kind=self._BINOP_RESULT[key])

        # Fallback: return left type
        return lt

    def _pointer_binop_type(
        self, expr: HirBinOp, left_type: HirType, right_type: HirType
    ) -> HirType | None:
        """Resolve ptr/ref/cref/vref binary operations and isolate pointer error boundaries."""

        if isinstance(left_type, HirPtrType) or isinstance(right_type, HirPtrType):
            if (
                isinstance(left_type, HirPtrType)
                and isinstance(right_type, HirPrimitiveType)
                and right_type.kind in self._INTEGER_PRIMITIVE_WIDTHS
                and expr.op in ("+", "-")
            ):
                return left_type
            if (
                isinstance(right_type, HirPtrType)
                and isinstance(left_type, HirPrimitiveType)
                and left_type.kind in self._INTEGER_PRIMITIVE_WIDTHS
                and expr.op == "+"
            ):
                return right_type
            if (
                isinstance(left_type, HirPtrType)
                and isinstance(right_type, HirPtrType)
                and expr.op == "-"
            ):
                check_same_ptr_element_types(self, left_type, right_type, "-")
                return HirPrimitiveType(kind=PrimitiveKind.INT64)
            raise self._type_error_cls(
                f"Unsupported raw pointer operator {left_type} {expr.op} {right_type}"
            )
        if isinstance(left_type, HirRefType) or isinstance(right_type, HirRefType):
            if (
                isinstance(left_type, HirRefType)
                and isinstance(right_type, HirPrimitiveType)
                and right_type.kind == PrimitiveKind.INT64
                and expr.op in ("+", "-")
            ):
                return left_type
            if (
                isinstance(left_type, HirRefType)
                and isinstance(right_type, HirRefType)
                and expr.op == "-"
            ):
                if self._resolve_type(left_type.inner) != self._resolve_type(right_type.inner):
                    message = "Cannot subtract refs with different element types: "
                    raise self._type_error_cls(
                        f"{message}{left_type} - {right_type}"
                    )
                return HirPrimitiveType(kind=PrimitiveKind.INT64)
            raise self._type_error_cls(
                f"Unsupported ref pointer operator {left_type} {expr.op} {right_type}"
            )
        if isinstance(left_type, (HirCrefType, HirVrefType)) or isinstance(
            right_type, (HirCrefType, HirVrefType)
        ):
            raise self._type_error_cls(
                f"Unsupported pointer operator {left_type} {expr.op} {right_type}"
            )
        return None

    @override
    def _comparison_binop_type(
        self,
        expr: HirBinOp,
        left_type: HirType,
        right_type: HirType,
        left_kind: str,
        right_kind: str,
    ) -> HirType | None:
        """Infer comparison or membership operators and attach dispatch metadata."""

        if expr.op not in ("==", "!=", "<", ">", "<=", ">=", "in", "notin", "not in"):
            return None
        if expr.op in ("in", "notin", "not in"):
            container = self._resolve_type(right_type)
            if isinstance(container, HirDictType):
                self._check_hashable_runtime_type(container.key, "dict key")
                expr.left = self._coerce_storage_value(expr.left, container.key)
                coerced_left_type = expr.left.resolved_type
                assert coerced_left_type is not None
                left_type = coerced_left_type
                self._check_assignable(container.key, left_type)
            elif isinstance(container, (HirArrayType, HirListType)):
                self._check_assignable(container.inner, left_type)
            elif isinstance(container, HirSetType):
                self._check_hashable_runtime_type(container.inner, "set element")
                expr.left = self._coerce_storage_value(expr.left, container.inner)
                coerced_left_type = expr.left.resolved_type
                assert coerced_left_type is not None
                left_type = coerced_left_type
                self._check_assignable(container.inner, left_type)
            elif isinstance(container, HirTupleType):
                self._check_tuple_membership_comparable(left_type, container)
            elif self._is_dict_view_type(container):
                if not isinstance(container, HirUnresolvedType):
                    raise self._type_error_cls(
                        f"Expected a dict view type, got {container}"
                    )
                metadata = container.dict_view_metadata
                if metadata.key is None or metadata.value is None:
                    raise self._type_error_cls(
                        f"{container} is missing its key/value type"
                    )
                if container.name == "dict.values":
                    self._check_assignable(metadata.value, left_type)
                else:
                    item_type = HirTupleType(elements=[metadata.key, metadata.value])
                    self._check_assignable(item_type, left_type)
            else:
                contains_method = self._resolve_class_contains_method(
                    expr, container
                )
                if contains_method is not None:
                    expr.membership_dispatch.contains_function = contains_method
                else:
                    sequence_methods = self._sequence_protocol_methods(container)
                    if sequence_methods is None:
                        raise self._type_error_cls(
                            f"Membership is not supported for {right_type}"
                        )
                    len_method, getitem = sequence_methods
                    item_type = self._sequence_item_type(getitem.return_type)
                    self._check_assignable(item_type, left_type)
                    expr.membership_dispatch.sequence_len_function = len_method
                    expr.membership_dispatch.sequence_getitem_function = getitem
        elif isinstance(self._resolve_type(left_type), HirPtrType) or isinstance(
            self._resolve_type(right_type), HirPtrType
        ):
            self._check_ptr_comparable(
                expr.op,
                self._resolve_type(left_type),
                self._resolve_type(right_type),
            )
        elif isinstance(self._resolve_type(left_type), HirTupleType) or isinstance(
            self._resolve_type(right_type), HirTupleType
        ):
            self._check_tuple_comparable(
                self._resolve_type(left_type), self._resolve_type(right_type)
            )
        elif isinstance(left_type, HirPrimitiveType) and isinstance(
            right_type, HirPrimitiveType
        ):
            method_name = self._operator_method_name(expr.op)
            assert method_name is not None
            target = self._grounding.primitive_method_function(
                left_kind, method_name, (right_kind,)
            )
            if target is False or target is None:
                raise self._type_error_cls(
                    f"Unsupported primitive operator {left_kind} {expr.op} {right_kind}"
                )
        return HirPrimitiveType(kind=PrimitiveKind.BOOL)

    def _check_ptr_comparable(
        self, op: str, left: HirType, right: HirType
    ) -> None:
        if op not in ("==", "!="):
            raise self._type_error_cls(
                f"Raw pointer comparison only supports == and !=, got {left} {op} {right}"
            )
        if isinstance(left, HirPtrType) and is_none_or_void_primitive(right):
            return
        if isinstance(right, HirPtrType) and is_none_or_void_primitive(left):
            return
        if isinstance(left, HirPtrType) and isinstance(right, HirPtrType):
            check_same_ptr_element_types(self, left, right, op)
            return
        raise self._type_error_cls(
            f"Cannot compare raw pointer with {right if isinstance(left, HirPtrType) else left}"
        )

    def _resolve_class_contains_method(
        self, expr: HirBinOp, container: HirType
    ) -> HirFunction | None:
        owner = container
        if isinstance(owner, (HirRefType, HirCrefType, HirVrefType)) and not isinstance(
            owner, HirPtrType
        ):
            owner = self._resolve_type(owner.inner)
        if not isinstance(owner, HirUnresolvedType):
            return None
        cls = self._classes.get(owner.name)
        if cls is None:
            return None
        const_receiver = (
            expr.membership_dispatch.cref_receiver is not None
            or expr.right.is_readonly
        )
        overloads = lookup_method_overloads(
            cls,
            "__contains__",
            self._classes,
            predicate=(
                lambda func: (
                    decorators_mark_const_method(func.decorator_calls)
                    or decorators_mark_staticmethod(func.decorator_calls)
                )
            )
            if const_receiver
            else None,
        )
        if overloads is None:
            if const_receiver and lookup_method_overloads(
                cls, "__contains__", self._classes
            ):
                raise self._type_error_cls(
                    "Cannot call non-const __contains__ through cref"
                )
            return None
        call = HirCall(callee=HirNameRef(name="__contains__"), args=[expr.left])
        method = resolve_call_overload(
            overloads,
            f"{cls.name}.__contains__",
            call,
            resolve_type=self._resolve_type,
            check_assignable=self._check_assignable,
            skip_self=True,
            prefer_mutable_method=not const_receiver,
            error_type=self._type_error_cls,
        )
        method = self._monomorphize_protocol_method_call(method, call, cls)
        return_type = (
            self._resolve_type(method.return_type)
            if method.return_type is not None
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._check_assignable(
            HirPrimitiveType(kind=PrimitiveKind.BOOL), return_type
        )
        if len(method.params) >= 2 and method.params[1].type_annotation is not None:
            param_type = self._resolve_type(method.params[1].type_annotation)
            if isinstance(param_type, HirCrefType):
                if (
                    isinstance(expr.left, HirCrefLoadExpr)
                    and expr.left.resolved_type is not None
                    and semantic_types_equal(
                        self._resolve_type(expr.left.resolved_type),
                        self._resolve_type(param_type.inner),
                    )
                ):
                    expr.left = expr.left.source
                elif not isinstance(
                    self._resolve_type(expr.left.resolved_type), HirCrefType
                ):
                    expr.left = self._coerce_storage_value(
                        expr.left, param_type.inner
                    )
            elif not isinstance(param_type, HirRefType):
                expr.left = self._coerce_storage_value(expr.left, param_type)
        expr.membership_dispatch.contains_argument = expr.left
        return method

    def _is_exception_record_type(self, typ: HirType | None) -> bool:
        return is_exception_record_type(typ)

    @override
    def _is_except_exception_binding_expr(self, expr: HirExpression) -> bool:
        return (
            isinstance(expr, HirNameRef)
            and isinstance(expr.resolved_def, HirVarDecl)
            and expr.resolved_def.is_exception_binding
        )

    @override
    def _check_tuple_comparable(self, left: HirType, right: HirType) -> None:
        if not isinstance(left, HirTupleType) or not isinstance(right, HirTupleType):
            raise self._type_error_cls(
                f"Cannot compare tuple with non-tuple: {left} and {right}"
            )
        if len(left.elements) != len(right.elements):
            raise self._type_error_cls(
                f"Cannot compare tuples with different arity: {left} and {right}"
            )
        for left_elem, right_elem in zip(left.elements, right.elements):
            try:
                self._check_assignable(left_elem, right_elem)
            except self._type_error_cls:
                self._check_assignable(right_elem, left_elem)

    @override
    def _check_tuple_membership_comparable(
        self, value_type: HirType, tuple_type: HirTupleType
    ) -> None:
        if not tuple_type.elements:
            return
        for elem_type in tuple_type.elements:
            try:
                self._check_assignable(elem_type, value_type)
                return
            except self._type_error_cls:
                try:
                    self._check_assignable(value_type, elem_type)
                    return
                except self._type_error_cls:
                    continue
        raise self._type_error_cls(
            f"Cannot compare {value_type} with any element of {tuple_type}"
        )

    @override
    def _kind_name(self, t: HirType) -> str:
        if isinstance(t, HirPrimitiveType):
            return t.kind.name.lower()
        return "int64"

    @override
    def _redefined_var_type(self, decl: HirVarDecl) -> HirType | None:
        seen: set[int] = set()
        target = decl.redefined_target
        while isinstance(target, HirVarDecl) and id(target) not in seen:
            seen.add(id(target))
            if target.resolved_type is not None:
                return target.resolved_type
            target = target.redefined_target
        return None

    _INTEGER_PRIMITIVE_WIDTHS: ClassVar[dict[PrimitiveKind, int]] = {
        PrimitiveKind.INT8: 8,
        PrimitiveKind.INT16: 16,
        PrimitiveKind.INT32: 32,
        PrimitiveKind.INT64: 64,
        PrimitiveKind.UINT8: 8,
        PrimitiveKind.UINT16: 16,
        PrimitiveKind.UINT32: 32,
        PrimitiveKind.UINT64: 64,
    }
    _SIGNED_INTEGER_BY_WIDTH: ClassVar[dict[int, PrimitiveKind]] = {
        8: PrimitiveKind.INT8,
        16: PrimitiveKind.INT16,
        32: PrimitiveKind.INT32,
        64: PrimitiveKind.INT64,
    }
    _UNSIGNED_INTEGER_BY_WIDTH: ClassVar[dict[int, PrimitiveKind]] = {
        8: PrimitiveKind.UINT8,
        16: PrimitiveKind.UINT16,
        32: PrimitiveKind.UINT32,
        64: PrimitiveKind.UINT64,
    }

    def _primitive_mod_result_kind(
        self, left: PrimitiveKind, right: PrimitiveKind
    ) -> PrimitiveKind | None:
        left_width = self._INTEGER_PRIMITIVE_WIDTHS.get(left)
        right_width = self._INTEGER_PRIMITIVE_WIDTHS.get(right)
        if left_width is None or right_width is None:
            return None
        left_unsigned = left in self._UNSIGNED_INTEGER_BY_WIDTH.values()
        right_unsigned = right in self._UNSIGNED_INTEGER_BY_WIDTH.values()
        if left_unsigned != right_unsigned:
            return None
        by_width = (
            self._UNSIGNED_INTEGER_BY_WIDTH
            if left_unsigned
            else self._SIGNED_INTEGER_BY_WIDTH
        )
        return by_width[max(left_width, right_width)]

    @override
    def _infer_slice(self, expr: HirSlice) -> None:
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        for part in (expr.start, expr.stop, expr.step):
            if part is None:
                continue
            self._infer_expr(part)
            if part.resolved_type is not None:
                self._check_assignable(int64_type, part.resolved_type)
        expr.resolved_type = HirUnresolvedType(name="slice")

    @override
    def _check_simple_slice_assignment(self, expr: HirSlice) -> None:
        del expr
