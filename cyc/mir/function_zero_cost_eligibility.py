"""Function zero-cost EH eligibility determination."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace

__all__: list[str] = ["FunctionZeroCostEligibilityMixin"]

from cyc.exceptions import exception_class_matches
from cyc.hir.class_layout import (
    direct_nominal_base_names,
    is_interface_only_class,
)
from cyc.hir.exception_effects import PayloadBorrowEffect
from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirConstType,
    HirCrefType,
    HirFunction,
    HirFuncType,
    HirModule,
    HirProtocol,
    HirPtrType,
    HirRefType,
    HirTry,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirUnresolvedType,
    HirVarDecl,
    HirVrefType,
)
from cyc.hir.symbol_identity import FunctionCapability
from cyc.hir.type_identity import structural_type_key
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.exception_abi import ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS
from cyc.mir.exception_abi_reason import (
    ExceptionAbiFallbackCode,
    ExceptionAbiFallbackReason,
)
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirFunction


def _type_walk_contains_runtime_callable_storage(
    typ: HirType | None,
    *,
    classes: Mapping[str, HirClass],
    canonical_type: Callable[[HirType | None], HirType | None],
) -> bool:
    """Walk a type once and tell whether it stores a callable that is lowered at runtime.

    Args:
        typ: Type to walk.
        classes: Class table that resolves the classes the type names; their fields are
            walked too. A class that is already being walked is left out, which stops a
            recursive class.
        canonical_type: Normalization applied to each type before it is inspected.

    Returns:
        Whether the type, or something it stores, is a callable.
    """

    active_classes: set[str] = set()

    def contains(current: HirType | None) -> bool:
        current = canonical_type(current)
        if current is None:
            return False
        if isinstance(current, HirFuncType):
            return True
        if isinstance(
            current,
            (
                HirConstType,
                HirPtrType,
                HirRefType,
                HirCrefType,
                HirVrefType,
                HirArrayType,
            ),
        ):
            return contains(current.inner)
        if isinstance(current, HirTupleType):
            return any(contains(element) for element in current.elements)
        if is_variant_family_type(current):
            return any(contains(member) for member in current.members)
        if isinstance(current, HirUnresolvedType):
            if current.name in active_classes:
                return False
            cls = classes.get(current.name)
            if cls is None:
                return False
            active_classes.add(current.name)
            try:
                fields = cls.field_types or cls.direct_field_types
                return any(contains(field_type) for field_type in fields.values())
            finally:
                active_classes.remove(current.name)
        return False

    return contains(typ)


class FunctionZeroCostEligibilityMixin:
    """Encapsulate MIR lowering behavior for declaration_lowering."""

    def _annotate_exception_abi_fallback_reason(
        self: FunctionLoweringHost, mf: MirFunction, func: HirFunction
    ) -> None:
        if self._function_supports_zero_cost_fast_path(func):
            mf.explicit_exception_abi_reason = None
            return
        mf.explicit_exception_abi_reason = self._function_explicit_exception_abi_reason(
            func
        ) or ExceptionAbiFallbackReason(
            ExceptionAbiFallbackCode.UNSUPPORTED_ZERO_COST_BOUNDARY
        )

    def _reject_unsupported_exception_abi_fallback(
        self: FunctionLoweringHost, mf: MirFunction, func: HirFunction
    ) -> None:
        reason = (mf).explicit_exception_abi_reason
        if (
            reason is not None
            and reason.code
            is ExceptionAbiFallbackCode.UNSUPPORTED_CATCH_BINDING_PAYLOAD_ACCESS
        ):
            message = "".join(
                (
                    f"{func.source_name or func.name}: unsupported ExceptionRecord ",
                    "payload access; payload unsafe_cast from a catch-all binding ",
                    "requires a matching type guard or a unique user exception payload type",
                )
            )
            raise TypeError(message)
        if (
            reason is not None
            and reason.code
            is ExceptionAbiFallbackCode.UNSUPPORTED_USER_EXCEPTION_PAYLOAD_REF_ESCAPE
        ):
            message = "".join(
                (
                    f"{func.source_name or func.name}: unsupported user exception ",
                    "payload ref escape; an except-bound user exception ref is only ",
                    "valid inside the handler",
                )
            )
            raise TypeError(message)
        if (
            reason is not None
            and not self._legacy_exception_abi_reason_is_allowed_boundary(reason)
        ):
            message = "".join(
                (
                    f"{func.source_name or func.name}: unsupported zero-cost ",
                    f"exception boundary ({reason or 'unknown'}); this function must ",
                    "use zero-cost exception lowering or be rejected at the boundary",
                )
            )
            raise TypeError(message)

    def _legacy_exception_abi_reason_is_allowed_boundary(
        self: FunctionLoweringHost,
        reason: ExceptionAbiFallbackReason | None,
    ) -> bool:
        return (
            reason is not None
            and reason.code in ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS
        )

    def _function_explicit_exception_abi_reason(
        self: FunctionLoweringHost,
        func: HirFunction,
    ) -> ExceptionAbiFallbackReason | None:
        lowered_name = self._lowered_function_name(func)
        if self._is_legacy_callable_storage_target_name(lowered_name):
            return ExceptionAbiFallbackReason(
                ExceptionAbiFallbackCode.LEGACY_CALLABLE_STORAGE_TARGET
            )
        if func.provenance.builtin_module:
            return None
        if lowered_name in (self).function_runtime_vref_method_names:
            return ExceptionAbiFallbackReason(
                ExceptionAbiFallbackCode.RUNTIME_VREF_METHOD_BOUNDARY
            )
        owner_class_name = func.symbol_identity.owner_name
        if (
            owner_class_name is not None
            and self._method_binds_receiver(func)
            and not self._method_owner_supports_zero_cost_fast_path(
                func, owner_class_name
            )
        ):
            return ExceptionAbiFallbackReason(
                ExceptionAbiFallbackCode.METHOD_OWNER_STORAGE_BOUNDARY
            )
        if (
            func.symbol_identity.has(FunctionCapability.ENTRYPOINT)
            and self._function_contains_try(func)
            and self._needs_module_lifecycle_functions()
            and not self._module_lifecycle_is_zero_cost_main_safe()
        ):
            return ExceptionAbiFallbackReason(
                ExceptionAbiFallbackCode.MODULE_LIFECYCLE_BOUNDARY
            )
        if self._is_generic_function_template(func):
            return ExceptionAbiFallbackReason(
                ExceptionAbiFallbackCode.GENERIC_FUNCTION_TEMPLATE
            )
        if not self._captured_values_support_zero_cost_fast_path(
            func, allow_by_ref=True
        ):
            return ExceptionAbiFallbackReason(
                ExceptionAbiFallbackCode.CAPTURED_VALUE_STORAGE_BOUNDARY
            )
        if not self._function_decorators_support_zero_cost_fast_path(func):
            return ExceptionAbiFallbackReason(
                ExceptionAbiFallbackCode.DECORATOR_BOUNDARY
            )
        if self._is_varargs_template(func):
            return ExceptionAbiFallbackReason(ExceptionAbiFallbackCode.VARARGS_TEMPLATE)
        if self._is_kwargs_template(func):
            return ExceptionAbiFallbackReason(ExceptionAbiFallbackCode.KWARGS_TEMPLATE)
        for param in func.params:
            param_type = param.type_annotation or (param).resolved_type
            if (
                not self._type_supports_zero_cost_fast_path(param_type)
                and not self._type_can_use_clean_callable_storage_context(param_type)
                and not self._type_is_top_level_vref_list(param_type)
                and not self._type_is_top_level_vref_dict_value(param_type)
                and not self._type_is_top_level_vref_tuple(param_type)
                and not self._type_is_clean_vref_storage_container(param_type)
            ):
                return ExceptionAbiFallbackReason(
                    ExceptionAbiFallbackCode.UNSUPPORTED_PARAM_TYPE,
                    parameter_name=param.name,
                )
        if (
            not self._type_supports_zero_cost_fast_path(func.return_type)
            and not self._type_can_use_clean_callable_storage_context(func.return_type)
            and not self._function_returns_clean_callable_storage_value(func)
            and not self._type_is_top_level_vref_list(func.return_type)
            and not self._type_is_top_level_vref_dict_value(func.return_type)
            and not self._type_is_top_level_vref_tuple(func.return_type)
            and not self._type_is_clean_vref_storage_container(func.return_type)
        ):
            return ExceptionAbiFallbackReason(
                ExceptionAbiFallbackCode.UNSUPPORTED_RETURN_TYPE
            )
        if self._function_supports_zero_cost_fast_path(func):
            return None
        if self._function_has_unsupported_catch_binding_payload_access(func):
            return ExceptionAbiFallbackReason(
                ExceptionAbiFallbackCode.UNSUPPORTED_CATCH_BINDING_PAYLOAD_ACCESS
            )
        payload_effect = self._function_payload_borrow_effect_summary(func)
        if PayloadBorrowEffect.ESCAPE in payload_effect.payload_borrow_effects:
            return ExceptionAbiFallbackReason(
                ExceptionAbiFallbackCode.UNSUPPORTED_USER_EXCEPTION_PAYLOAD_REF_ESCAPE
            )
        return ExceptionAbiFallbackReason(
            ExceptionAbiFallbackCode.UNSUPPORTED_BODY_OR_DYNAMIC_ABI_BOUNDARY
        )

    def _function_has_unsupported_catch_binding_payload_access(
        self: FunctionLoweringHost, func: HirFunction
    ) -> bool:
        clean_context = self._zero_cost_support_clean_context_from_function(func)
        for stmt in self._walk_statements((func).body or []):
            if not isinstance(stmt, HirTry):
                continue
            body_effect = self._zero_cost_try_body_effect_summary(
                stmt,
                func,
                set(),
                clean_callable_names=clean_context["callable"],
                clean_callable_list_names=clean_context["callable_list"],
                clean_callable_dict_names=clean_context["callable_dict"],
                clean_callable_set_names=clean_context["callable_set"],
                clean_callable_tuple_names=clean_context["callable_tuple"],
                clean_callable_array_names=clean_context["callable_array"],
                clean_callable_list_iterator_names=clean_context[
                    "callable_list_iterator"
                ],
                clean_callable_set_iterator_names=clean_context[
                    "callable_set_iterator"
                ],
                clean_callable_tuple_iterator_names=clean_context[
                    "callable_tuple_iterator"
                ],
                clean_callable_array_iterator_names=clean_context[
                    "callable_array_iterator"
                ],
                clean_callable_dict_view_iterator_names=clean_context[
                    "callable_dict_view_iterator"
                ],
                legacy_callable_boundary_names=clean_context[
                    "legacy_callable_boundary"
                ],
            )
            thrown_names = self._legacy_thrown_names_from_summary(body_effect)
            for caught_name, as_name, body in stmt.except_clauses:
                if self._zero_cost_catch_binding_needs_dynamic_payload(
                    caught_name, as_name, body, thrown_names
                ):
                    return True
        return False

    def _module_lifecycle_supports_zero_cost_fast_path(
        self: FunctionLoweringHost, hir_module: HirModule
    ) -> bool:
        for decl in hir_module.declarations:
            if decl.provenance.builtin_module:
                continue
            if isinstance(decl, HirFunction):
                continue
            if isinstance(decl, HirVarDecl):
                continue
            if isinstance(decl, HirClass):
                if self._is_generic_class_template(decl):
                    continue
                continue
            if isinstance(decl, HirProtocol):
                continue
            if isinstance(decl, HirTypeAlias):
                continue
            if isinstance(decl, HirModule):
                continue
            return False
        return self._module_lifecycle_is_zero_cost_main_safe()

    def _class_value_storage_supports_zero_cost_fast_path(
        self: FunctionLoweringHost, cls: HirClass
    ) -> bool:
        if self._exception_class_matches_builtin_base(cls.name):
            return True
        support_stack = self._zero_cost_support_stack
        class_key = id(cls)
        if class_key in support_stack:
            # Recursive fields (e.g., list[Node] / dict[str, TrieNode]) are already being verified on the current analysis stack.
            return True
        support_stack.add(class_key)
        try:
            if not self._class_nominal_bases_support_zero_cost_storage(cls):
                return False
            return self._class_fields_support_zero_cost_fast_path(cls)
        finally:
            support_stack.discard(class_key)

    def _class_nominal_bases_support_zero_cost_storage(
        self: FunctionLoweringHost,
        cls: HirClass,
        seen: set[str] | None = None,
    ) -> bool:
        classes = (self)._classes
        seen = set() if seen is None else seen
        for base_name in direct_nominal_base_names(cls):
            base = classes.get(base_name)
            if base is None:
                if self._missing_imported_dependency_base_supports_zero_cost_storage(
                    cls
                ):
                    continue
                return False
            if is_interface_only_class(base, classes):
                continue
            if base.name in seen:
                continue
            seen.add(base.name)
            if not self._class_fields_support_zero_cost_fast_path(base):
                return False
            if not self._class_nominal_bases_support_zero_cost_storage(base, seen):
                return False
        return True

    def _missing_imported_dependency_base_supports_zero_cost_storage(
        self: FunctionLoweringHost, cls: HirClass
    ) -> bool:
        """Allow imported dependency classes whose base layout is owned elsewhere.

        When a module consumes an imported class through type-object constructor
        tables, the current module may see the concrete class but not every
        nominal base declaration from the origin module. Rejecting that missing
        base would incorrectly force the caller onto the legacy exception ABI.
        Local classes still require all nominal bases to be present here.
        """

        origin_module = cls.provenance.origin_module_name
        return origin_module is not None and origin_module != (self)._module_name

    def _class_fields_support_zero_cost_fast_path(
        self: FunctionLoweringHost, cls: HirClass
    ) -> bool:
        fields = cls.field_types or cls.direct_field_types
        return all(
            self._class_field_supports_zero_cost_fast_path(field_type)
            for field_type in fields.values()
        )

    def _class_field_supports_zero_cost_fast_path(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirFuncType):
            return True
        if self._type_is_top_level_callable_tuple(typ):
            return True
        if self._type_is_top_level_callable_list(typ):
            return True
        if self._type_is_top_level_callable_dict_value(typ):
            return True
        if self._type_can_use_clean_callable_storage_context(typ):
            return True
        if self._type_is_top_level_vref_tuple(typ):
            return True
        if self._type_is_clean_vref_storage_container(typ):
            return True
        return not self._type_contains_runtime_callable_storage(
            typ
        ) and self._type_supports_zero_cost_fast_path(typ)

    def _type_contains_runtime_callable_storage(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        """Return whether a type stores a callable that is lowered through the runtime.

        The zero-cost checks ask for many types and for the same type many times, and a
        walk of a nested type follows the nesting to the bottom. A query always starts
        without a class on its path, so the answer depends on the type and the class
        table only; it is kept from the class table and the class fields it was read
        from, until either is replaced or grows.
        """

        typ = self._canonical_type(typ)
        if typ is None:
            return False
        key = structural_type_key(typ)
        classes, class_fields = self._classes, self._class_fields
        memo = self._type_contains_callable_storage
        known = memo.value_for(classes, class_fields)
        answers: dict[tuple[object, ...], bool] = {} if known is None else known
        if known is None:
            memo.read(classes, class_fields, answers)
        answer = answers.get(key)
        if answer is not None:
            return answer
        answer = _type_walk_contains_runtime_callable_storage(
            typ, classes=classes, canonical_type=self._canonical_type
        )
        answers[key] = answer
        return answer

    def _exception_class_matches_builtin_base(
        self: FunctionLoweringHost, cls_name: str
    ) -> bool:
        return exception_class_matches(
            cls_name,
            "BaseException",
            self._classes,
            direct_nominal_base_names,
        )

    def _function_supports_zero_cost_fast_path(
        self: FunctionLoweringHost, func: HirFunction
    ) -> bool:
        module_state = self.capture_function_module_state()
        support_stack = module_state.zero_cost_support_stack
        cache = self._zero_cost_analysis_cache
        if id(func) in support_stack:
            # Functions already on the active verification stack have passed header
            # checks and are co-inductively eligible unless another path fails.
            cache.assumptions += 1
            return True
        # The question is asked again for every call site that may reach the function, so
        # the answer is kept for the rest of the query. It is kept only when no function was
        # assumed eligible while it was computed, because the answer then depends on the
        # functions that were being checked; a query made for a function of its own is the
        # answer whatever was assumed below it.
        cache.depth += 1
        try:
            cached = cache.eligibility.get(id(func))
            if cached is not None:
                return cached
            lowered_name = self._lowered_function_name(func)
            externalize_imported = bool(self._externalize_imported_dependencies)
            module_cached = cache.module_eligibility.get(
                func,
                lowered_name=lowered_name,
                module_state=module_state,
                class_fields=self._class_fields,
                externalize_imported=externalize_imported,
            )
            if module_cached is not None:
                return module_cached
            is_root_query = not support_stack
            only_functions_on_stack = len(support_stack) == cache.function_depth
            assumptions = cache.assumptions
            cache.function_depth += 1
            self.apply_function_module_state(
                replace(
                    module_state,
                    zero_cost_support_stack=support_stack | {id(func)},
                )
            )
            try:
                result = self._function_supports_zero_cost_fast_path_uncached(func)
            finally:
                cache.function_depth -= 1
                self.apply_function_module_state(module_state)
            if is_root_query or cache.assumptions == assumptions:
                cache.eligibility[id(func)] = result
                cache.nodes.append(func)
            if only_functions_on_stack and cache.assumptions == assumptions:
                cache.module_eligibility.put(
                    func,
                    result,
                    lowered_name=lowered_name,
                    module_state=module_state,
                    class_fields=self._class_fields,
                    externalize_imported=externalize_imported,
                )
            return result
        finally:
            cache.depth -= 1
            if cache.depth == 0:
                cache.clear()

    def _function_is_exception_record_identity_helper(
        self: FunctionLoweringHost, func: HirFunction
    ) -> bool:
        params = list((func).params or [])
        if len(params) != 1:
            return False
        param = params[0]
        if not self._is_exception_record_type(
            param.type_annotation or (param).resolved_type
        ):
            return False
        return self._function_is_exception_record_identity_return(func, param.name)
