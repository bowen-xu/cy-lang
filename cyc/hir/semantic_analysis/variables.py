"""Variable declaration inference helpers."""

import copy
from typing import TYPE_CHECKING, cast

from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirCrefExpr,
    HirCrefType,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirGenericClassConsExpr,
    HirGenericClassType,
    HirGenericClassTypeObjectExpr,
    HirListLiteral,
    HirListType,
    HirNameRef,
    HirPrimitiveType,
    HirRefExpr,
    HirSetLiteral,
    HirSetType,
    HirType,
    HirTypeAlias,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantConsExpr,
    HirVariantType,
    PrimitiveKind,
)
from cyc.hir.type_identity import semantic_types_equal, std_container_type_args
from cyc.hir.typed_direct_init import (
    build_typed_direct_init,
    direct_init_args_from_call,
)

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.variable_host import VariableInferenceHost

    _VariableInferenceHostBase = VariableInferenceHost
else:

    class _VariableInferenceHostBase:
        pass

__all__: list[str] = ["VariableInferenceMixin"]


def _same_generic_class_template(first: HirClass, second: HirClass) -> bool:
    """Compare template source declarations; unknown sources or concrete instances must not be merged by source declaration."""

    if first is second:
        return True
    if (
        first.is_generic_class_instance
        or second.is_generic_class_instance
        or not first.generic_params
        or not second.generic_params
    ):
        return False
    source = first.provenance.source_declaration_identity()
    return (
        source is not None and source == second.provenance.source_declaration_identity()
    )


class VariableInferenceMixin(_VariableInferenceHostBase):
    """Infer variable declarations and track ref reassignment/delete state."""

    def _infer_var_decl(self, decl: HirVarDecl) -> None:
        if decl.is_redefinition:
            self._infer_var_redefinition(decl)
            return

        if decl.initializer:
            self._infer_initialized_var_decl(decl)
        elif decl.type_annotation:
            decl.type_annotation = self._protocol_storage_type(
                self._storage_type_context(decl.type_annotation)
            )
            decl.resolved_type = decl.type_annotation

    def _infer_var_redefinition(self, decl: HirVarDecl) -> None:
        target = decl.redefined_target
        initializer = decl.initializer
        if initializer is None:
            return

        if (
            isinstance(target, HirVarDecl)
            and target.resolved_type is not None
            and isinstance(initializer, (HirListLiteral, HirDictLiteral, HirSetLiteral))
        ):
            initializer = self._infer_storage_expr(initializer, target.resolved_type)
            decl.initializer = initializer
        else:
            self._infer_expr(initializer)
        if isinstance(target, HirVarDecl) and target.resolved_type:
            if target.is_const or decl.is_const:
                raise self._type_error_cls(
                    f"Cannot reassign const variable {decl.name}"
                )
            if isinstance(self._resolve_type(target.resolved_type), HirCrefType):
                raise self._type_error_cls(f"Cannot reassign cref variable {decl.name}")
            if self._is_protocol_type(target.resolved_type):
                target.resolved_type = self._protocol_storage_type(target.resolved_type)
            initializer = self._coerce_protocol_value(
                target.protocol_annotation or target.resolved_type,
                initializer,
            )
            decl.initializer = initializer
            if self._is_variant_target(target.resolved_type) and not isinstance(
                initializer, HirVariantConsExpr
            ):
                initializer = self._box_variant_expr(target.resolved_type, initializer)
                decl.initializer = initializer
            self._check_function_value_runtime_escape(
                target.resolved_type, initializer
            )
            initializer_type = initializer.resolved_type
            if initializer_type is None:
                raise self._type_error_cls(
                    f"Initializer for {decl.name} has no inferred type"
                )
            self._check_assignable(target.resolved_type, initializer_type)
            decl.resolved_type = target.resolved_type
            self._resolve_class_assign_initializer(decl)
        elif initializer.resolved_type is not None:
            decl.resolved_type = initializer.resolved_type
            if isinstance(target, HirVarDecl) and target.resolved_type is None:
                target.resolved_type = initializer.resolved_type
                self._resolve_class_assign_initializer(decl)
        self._assigned.add(decl.name)
        self._mark_ref_reassigned(decl.name)
        self._mark_destructor_local_constructor_receiver(decl)
        self._mark_destructor_self_ref_receiver(decl)
        self._invalidate_match_narrowing_for_var_redefinition(decl)

    def _invalidate_match_narrowing_for_var_redefinition(
        self, decl: HirVarDecl
    ) -> None:
        key = f"name:{decl.name}"
        if not any(key in frame for frame in self._match_narrowing_stack):
            return
        target = decl.redefined_target
        if not isinstance(target, HirVarDecl) or target.resolved_type is None:
            return
        target_type = cast(HirType | None, self._resolve_type(target.resolved_type))
        if target_type is not None:
            self._match_narrowing_stack.append({key: target_type})

    def _infer_initialized_var_decl(self, decl: HirVarDecl) -> None:
        initializer = decl.initializer
        if initializer is None:
            raise self._type_error_cls(
                f"Initialized variable {decl.name} is missing its initializer"
            )
        type_alias_target = (
            None if decl.type_annotation else self._type_alias_target(initializer)
        )
        if type_alias_target is not None:
            self._bind_type_alias_var(decl, type_alias_target)
            return

        decl_type = None
        if decl.type_annotation:
            if decl.resolved_type is None:
                decl.resolved_type = decl.type_annotation
            decl_type = self._storage_type_context(decl.type_annotation)
            if not semantic_types_equal(decl_type, decl.type_annotation):
                decl.type_annotation = decl_type
            decl.resolved_type = decl_type
            initializer = self._rewrite_type_alias_direct_initializer(decl, decl_type)
            decl.initializer = initializer
        if decl_type and isinstance(
            initializer, (HirListLiteral, HirDictLiteral, HirSetLiteral)
        ):
            initializer = self._infer_storage_expr(initializer, decl_type)
            decl.initializer = initializer
        else:
            self._infer_expr(initializer)
        class_alias_target = self._class_alias_target(initializer)
        if class_alias_target is not None and not self._declares_type_object_context(
            decl
        ):
            self._bind_class_alias(decl, class_alias_target)
            return

        alias_target = self._function_alias_target(initializer)
        if alias_target is not None:
            if decl.type_annotation and isinstance(
                self._resolve_type(decl.type_annotation), HirFuncType
            ):
                self._ensure_function_inferred(alias_target)
                alias_target = self._specialize_function_value_for_callable_type(
                    alias_target, decl.type_annotation
                )
                self._ensure_function_inferred(alias_target)
                initializer.function_value_target = alias_target
                initializer.resolved_type = HirFuncType(
                    params=[
                        param.type_annotation or HirUnresolvedType(name="?")
                        for param in alias_target.params
                    ],
                    return_type=alias_target.return_type
                    or HirPrimitiveType(kind=PrimitiveKind.NONETYPE),
                )
                decl.function_alias_target = alias_target
                decl.resolved_type = cast(
                    HirType | None, self._resolve_type(decl.type_annotation)
                )
                if decl.resolved_type is None:
                    raise self._type_error_cls(
                        f"Callable type for {decl.name} is unresolved"
                    )
                self._check_function_value_runtime_escape(
                    decl.resolved_type, initializer
                )
                initializer_type = cast(HirType | None, initializer.resolved_type)
                if initializer_type is None:
                    raise self._type_error_cls(
                        f"Callable initializer for {decl.name} has no inferred type"
                    )
                self._check_assignable(
                    decl.resolved_type, initializer_type
                )
                self._assigned.add(decl.name)
                return
            else:
                self._bind_function_alias(decl, alias_target)
                return

        inferred = initializer.resolved_type
        if decl.type_annotation is None:
            self._check_untyped_empty_container_initializer(decl)
        if decl.type_annotation and inferred:
            decl_type = decl.type_annotation
            initializer = self._coerce_type_object_value(initializer, decl_type)
            decl.initializer = initializer
            inferred = initializer.resolved_type
            if self._is_protocol_type(decl_type):
                decl.protocol_annotation = decl_type
                initializer = self._coerce_protocol_value(decl_type, initializer)
                decl.initializer = initializer
                inferred = initializer.resolved_type
                decl_type = self._protocol_storage_type(decl_type)
                decl.type_annotation = decl_type
            resolved_decl_type = self._resolve_type(decl_type)
            if isinstance(resolved_decl_type, HirCrefType) and not isinstance(
                self._resolve_type(inferred), HirCrefType
            ):
                initializer = self._bind_cref_argument(initializer, resolved_decl_type)
                decl.initializer = initializer
                inferred = initializer.resolved_type
            initializer = self._coerce_storage_value(initializer, decl_type)
            decl.initializer = initializer
            inferred = initializer.resolved_type
            self._check_function_value_runtime_escape(
                decl.type_annotation, initializer
            )
            if inferred is None:
                raise self._type_error_cls(
                    f"Initializer for {decl.name} has no inferred type"
                )
            self._check_explicit_numeric_conversion_assignable(
                decl.type_annotation, inferred
            )
            self._pin_container_literal_type(decl, decl_type)
        decl.resolved_type = decl.type_annotation or inferred
        self._resolve_class_assign_initializer(decl)
        self._assigned.add(decl.name)
        self._mark_ref_reassigned(decl.name)
        self._mark_destructor_local_constructor_receiver(decl)
        self._mark_destructor_self_ref_receiver(decl)

    def _mark_destructor_local_constructor_receiver(self, decl: HirVarDecl) -> None:
        receivers = self._destructor_local_constructor_receivers
        receivers.discard(decl.name)
        if not self._current_function_is_destructor():
            return
        initializer = decl.initializer
        if isinstance(initializer, HirNameRef) and initializer.name in receivers:
            receivers.add(decl.name)
            return
        if self._destructor_expr_is_safe_local_constructor_field_receiver(
            initializer, receivers
        ):
            receivers.add(decl.name)
            return
        if not isinstance(initializer, HirCall):
            return
        ctor = initializer.resolved_ctor
        target_class = self._destructor_constructor_expr_class(initializer)
        if target_class is None:
            return
        if ctor is None:
            if not self._destructor_class_has_cleanup_risk(target_class, set()):
                receivers.add(decl.name)
            return
        if not isinstance(ctor, HirFunction):
            return
        if self._destructor_constructor_call_is_static_no_unwind(target_class, ctor):
            receivers.add(decl.name)

    def _mark_destructor_self_ref_receiver(self, decl: HirVarDecl) -> None:
        receivers = self._destructor_self_ref_receivers
        receivers.discard(decl.name)
        if not self._current_function_is_destructor():
            return
        initializer = decl.initializer
        if isinstance(initializer, HirNameRef) and initializer.name in receivers:
            receivers.add(decl.name)
            return
        if (
            isinstance(initializer, (HirRefExpr, HirCrefExpr))
            and isinstance(initializer.target, HirNameRef)
            and initializer.target.name == "self"
        ):
            receivers.add(decl.name)

    def _check_untyped_empty_container_initializer(self, decl: HirVarDecl) -> None:
        if (
            isinstance(decl.initializer, HirListLiteral)
            and not decl.initializer.elements
        ):
            raise self._type_error_cls(
                f"empty list initializer for {decl.name} requires an explicit type annotation"
            )
        if (
            isinstance(decl.initializer, HirDictLiteral)
            and not decl.initializer.entries
        ):
            raise self._type_error_cls(
                f"empty dict initializer for {decl.name} requires an explicit type annotation"
            )
        if (
            isinstance(decl.initializer, HirSetLiteral)
            and not decl.initializer.elements
        ):
            raise self._type_error_cls(
                f"empty set initializer for {decl.name} requires an explicit type annotation"
            )

    def _bind_class_alias(self, decl: HirVarDecl, alias_target: HirClass) -> None:
        decl.class_alias_target = alias_target
        decl.resolved_type = HirUnresolvedType(name=alias_target.name)
        if decl.is_global:
            self._class_aliases[decl.name] = alias_target
        self._assigned.add(decl.name)

    def _declares_type_object_context(self, decl: HirVarDecl) -> bool:
        if decl.type_annotation is None:
            return False
        return self._type_contains_type_object(self._resolve_type(decl.type_annotation))

    def _type_contains_type_object(self, typ: HirType) -> bool:
        typ = self._resolve_type(typ)
        if isinstance(typ, HirTypeObjectType):
            return True
        if isinstance(typ, (HirVariantType, HirUnionType)):
            return any(
                self._type_contains_type_object(member) for member in typ.members
            )
        return False

    def _coerce_type_object_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        expected_type = self._resolve_type(expected_type)
        if not isinstance(expected_type, HirTypeObjectType):
            return expr
        target = self._class_alias_target(expr)
        if target is not None:
            if self._type_object_expected_inner_is_generic_instance_of(
                expected_type, target
            ):
                expr.type_object_actual_type = copy.deepcopy(expected_type)
                expr.resolved_type = copy.deepcopy(expected_type)
            else:
                actual_type = HirTypeObjectType(
                    inner=HirUnresolvedType(name=target.name)
                )
                expr.type_object_actual_type = actual_type
                expr.resolved_type = actual_type
        return expr

    def _type_object_expected_inner_is_generic_instance_of(
        self, expected_type: HirTypeObjectType, template: HirClass
    ) -> bool:
        inner = self._resolve_type(expected_type.inner)
        if not isinstance(inner, HirUnresolvedType):
            return False
        concrete = self._classes.get(inner.name)
        if not isinstance(concrete, HirClass):
            return False
        concrete_template = concrete.generic_class_template
        return concrete_template is not None and _same_generic_class_template(
            concrete_template, template
        )

    def _bind_function_alias(self, decl: HirVarDecl, alias_target: HirFunction) -> None:
        self._ensure_function_inferred(alias_target)
        decl.function_alias_target = alias_target
        decl.resolved_type = HirFuncType(
            params=[
                param.type_annotation or HirUnresolvedType(name="?")
                for param in alias_target.params
            ],
            return_type=alias_target.return_type
            or HirPrimitiveType(kind=PrimitiveKind.NONETYPE),
        )
        self._assigned.add(decl.name)

    def _bind_type_alias_var(
        self, decl: HirVarDecl, alias_target: HirTypeAlias
    ) -> None:
        if alias_target.declared_target_type is None:
            alias_target.declared_target_type = copy.deepcopy(alias_target.target_type)
        self._attach_type_alias_constructor_metadata(alias_target)
        decl.type_alias_target = alias_target
        decl.resolved_type = self._resolve_type(alias_target.target_type)
        if decl.is_global:
            self._type_aliases[decl.name] = alias_target.target_type
        self._assigned.add(decl.name)

    def _pin_container_literal_type(self, decl: HirVarDecl, decl_type: HirType) -> None:
        if not isinstance(
            decl.initializer, (HirListLiteral, HirDictLiteral, HirSetLiteral)
        ):
            return
        resolved_decl = decl_type
        if isinstance(resolved_decl, (HirListType, HirDictType, HirSetType)):
            decl.initializer.resolved_type = resolved_decl
            return
        if (
            (
                isinstance(decl.initializer, HirListLiteral)
                and std_container_type_args(resolved_decl, self._classes, "list")
                is not None
            )
            or (
                isinstance(decl.initializer, HirDictLiteral)
                and std_container_type_args(resolved_decl, self._classes, "dict")
                is not None
            )
            or (
                isinstance(decl.initializer, HirSetLiteral)
                and std_container_type_args(resolved_decl, self._classes, "set")
                is not None
            )
        ):
            decl.initializer.resolved_type = resolved_decl

    def _rewrite_type_alias_direct_initializer(
        self, decl: HirVarDecl, decl_type: HirType
    ) -> HirExpression:
        init = decl.initializer
        if init is None:
            raise self._type_error_cls(
                f"Initialized variable {decl.name} is missing its initializer"
            )
        if not isinstance(init, HirCall) or not isinstance(init.callee, HirNameRef):
            return init
        target = init.callee.resolved_def
        alias_decl = None
        if isinstance(target, HirTypeAlias):
            alias_decl = target
            alias_type = target.target_type
            declared_alias_type = target.declared_target_type or alias_type
        elif isinstance(target, HirVarDecl) and isinstance(
            target.type_alias_target,
            HirTypeAlias,
        ):
            alias_decl = target.type_alias_target
            alias_type = alias_decl.target_type
            declared_alias_type = alias_decl.declared_target_type or alias_type
        else:
            return init
        resolved_alias_type = self._storage_type_context(alias_type)
        if not semantic_types_equal(resolved_alias_type, decl_type):
            return init
        direct_init_type = (
            declared_alias_type
            if isinstance(declared_alias_type, HirGenericClassType)
            else decl_type
        )
        try:
            rewritten = build_typed_direct_init(
                direct_init_type, direct_init_args_from_call(init)
            )
        except ValueError as exc:
            raise self._type_error_cls(str(exc)) from exc
        if isinstance(rewritten, HirGenericClassConsExpr):
            rewritten.scope = init.scope
            template = alias_decl.generic_class_template
            if isinstance(template, HirClass):
                rewritten.resolved_def = template
            else:
                scope = rewritten.scope
                target = (
                    scope.lookup(rewritten.class_name) if scope is not None else None
                )
                if isinstance(target, HirClass):
                    rewritten.resolved_def = target
        return rewritten

    def _function_alias_target(self, expr: HirExpression) -> HirFunction | None:
        target = expr.function_value_target
        if isinstance(target, HirFunction):
            return target
        if isinstance(expr, HirNameRef) and isinstance(expr.resolved_def, HirFunction):
            return expr.resolved_def
        return None

    def _class_alias_target(self, expr: HirExpression) -> HirClass | None:
        if not isinstance(expr, HirNameRef):
            return None
        if isinstance(expr.resolved_def, HirClass):
            return expr.resolved_def
        if isinstance(expr.resolved_def, HirVarDecl):
            target = expr.resolved_def.class_alias_target
            if isinstance(target, HirClass):
                return target
        return None

    def _type_alias_target(self, expr: HirExpression) -> HirTypeAlias | None:
        if isinstance(expr, HirNameRef) and isinstance(expr.resolved_def, HirTypeAlias):
            return expr.resolved_def
        if isinstance(expr, HirNameRef) and isinstance(expr.resolved_def, HirVarDecl):
            target = expr.resolved_def.type_alias_target
            if isinstance(target, HirTypeAlias):
                return target
        if isinstance(expr, HirGenericClassTypeObjectExpr) and isinstance(
            expr.resolved_def, HirClass
        ):
            alias = HirTypeAlias(
                name=expr.class_name,
                target_type=HirGenericClassType(
                    name=expr.class_name, type_args=list(expr.type_args)
                ),
            )
            alias.declared_target_type = copy.deepcopy(alias.target_type)
            alias.generic_class_template = expr.resolved_def
            return alias
        return None

    def _mark_ref_reassigned(self, name: str) -> None:
        self._deleted_refs.discard(name)

    def _mark_deleted_ref_name(self, target: HirExpression) -> None:
        if not isinstance(target, HirNameRef):
            return
        if target.name in self._deleted_refs:
            raise self._type_error_cls(
                f"ref variable {target.name} has already been deleted"
            )
        self._deleted_refs.add(target.name)
