"""Resolve static call targets and non-unwinding boundaries for exception unwind analysis."""

from __future__ import annotations

from cyc.hir.class_assignment import resolved_class_assign_function
from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirClass,
    HirCrefType,
    HirDictLiteral,
    HirExpression,
    HirFor,
    HirFunction,
    HirGenericClassConsExpr,
    HirListLiteral,
    HirNameRef,
    HirRaise,
    HirRefType,
    HirSetLiteral,
    HirStatement,
    HirSubscript,
    HirTry,
    HirTupleType,
    HirUnresolvedType,
    HirVarDecl,
    HirWhile,
)
from cyc.hir.type_identity import std_class_template_name
from cyc.mir.exception_flow_contract import ExceptionUnwindAnalysisState
from cyc.mir.exception_unwind_host import ExceptionUnwindHost

__all__: list[str] = ["ExceptionUnwindTargetAnalysisMixin"]


def _unique_metadata_targets(targets: list[HirFunction]) -> list[HirFunction]:
    """Deduplicate by object identity while preserving the original target order in HIR metadata."""

    seen: set[int] = set()
    unique: list[HirFunction] = []
    for target in targets:
        target_id = id(target)
        if target_id in seen:
            continue
        seen.add(target_id)
        unique.append(target)
    return unique


def _name_is_proven(name: str, names: set[str] | None) -> bool:
    """Check whether a name belongs to the set proven safe on the current path."""

    return names is not None and name in names


def _resolve_default_container_init_method(cls: HirClass) -> HirFunction | None:
    """Return the 0-argument ``__init__(self)`` overload on a stdlib container class."""

    if cls.scope is not None:
        overload_set = cls.scope.overloads.get("__init__")
        if overload_set is not None:
            for candidate in overload_set.funcs:
                if len(candidate.params) == 1:
                    return candidate
    init_fn = cls.method_definitions.get("__init__")
    return (
        init_fn
        if isinstance(init_fn, HirFunction) and len(init_fn.params) == 1
        else None
    )


class ExceptionUnwindTargetAnalysisMixin:
    """Collect resolved call targets and identify stable non-unwinding call forms."""

    def _metadata_expr_target_functions(
        self: ExceptionUnwindHost,
        expression: HirExpression,
    ) -> list[HirFunction]:
        """Return function targets directly referenced by expression metadata."""

        targets: list[HirFunction] = []
        if isinstance(expression, HirBinOp):
            resolved = expression.resolved_operator_function
            if isinstance(resolved, HirFunction):
                targets.append(resolved)
            for function in (
                expression.membership_dispatch.contains_function,
                expression.membership_dispatch.sequence_len_function,
                expression.membership_dispatch.sequence_getitem_function,
            ):
                if isinstance(function, HirFunction):
                    targets.append(function)
        elif isinstance(expression, HirSubscript):
            resolved = expression.resolved_getitem_function
            if isinstance(resolved, HirFunction):
                targets.append(resolved)
        elif isinstance(expression, HirCall):
            if isinstance(expression.class_assign_function, HirFunction):
                targets.append(expression.class_assign_function)
            if isinstance(expression.resolved_func, HirFunction):
                for param in expression.resolved_func.params:
                    if isinstance(param.class_assign_function, HirFunction):
                        targets.append(param.class_assign_function)
        elif isinstance(expression, HirGenericClassConsExpr):
            resolved_cons = (
                expression.call_metadata.fallback or expression.resolved_call
            )
            if isinstance(resolved_cons, HirCall):
                if isinstance(resolved_cons.resolved_func, HirFunction):
                    targets.append(resolved_cons.resolved_func)
                if isinstance(resolved_cons.class_assign_function, HirFunction):
                    targets.append(resolved_cons.class_assign_function)
        elif isinstance(expression, (HirListLiteral, HirDictLiteral, HirSetLiteral)):
            resolved_type = self._canonical_type(expression.resolved_type)
            if isinstance(resolved_type, HirUnresolvedType):
                cls = self._classes.get(resolved_type.name)
                if cls is not None and cls.is_generic_class_instance:
                    template_name = std_class_template_name(cls)
                    if (
                        (
                            isinstance(expression, HirListLiteral)
                            and template_name == "list"
                        )
                        or (
                            isinstance(expression, HirDictLiteral)
                            and template_name == "dict"
                        )
                        or (
                            isinstance(expression, HirSetLiteral)
                            and template_name == "set"
                        )
                    ):
                        init_fn = _resolve_default_container_init_method(cls)
                        if init_fn is not None:
                            targets.append(init_fn)
                        method_names: tuple[str, ...] = ()
                        if isinstance(expression, HirListLiteral) and expression.elements:
                            method_names = ("__reserve__", "append")
                        elif isinstance(expression, HirDictLiteral) and expression.entries:
                            method_names = ("__setitem__",)
                        elif isinstance(expression, HirSetLiteral) and expression.elements:
                            method_names = ("add",)
                        for method_name in method_names:
                            method = cls.method_definitions.get(method_name)
                            if isinstance(method, HirFunction):
                                targets.append(method)
        return _unique_metadata_targets(targets)

    def _metadata_stmt_target_functions(
        self: ExceptionUnwindHost,
        statement: HirStatement,
    ) -> list[HirFunction]:
        """Return function targets directly referenced by statement metadata."""

        targets: list[HirFunction] = []
        if isinstance(statement, (HirAssign, HirVarDecl)):
            assign_function = resolved_class_assign_function(statement)
            if isinstance(assign_function, HirFunction):
                targets.append(assign_function)
            if isinstance(statement, HirAssign):
                for target in self._assignment_targets_with_resolved_setitem(
                    statement.target
                ):
                    setitem = target.resolved_setitem
                    if isinstance(setitem, HirFunction):
                        targets.append(setitem)
        elif isinstance(statement, HirFor):
            for function in (
                statement.loop_dispatch.iterator_iter_function,
                statement.loop_dispatch.iterator_next_opt_function,
                statement.loop_dispatch.sequence_len_function,
                statement.loop_dispatch.sequence_getitem_function,
            ):
                if isinstance(function, HirFunction):
                    targets.append(function)
        return _unique_metadata_targets(targets)

    def _call_is_known_no_unwind_runtime_method(
        self: ExceptionUnwindHost,
        call: HirCall,
    ) -> bool:
        """Check whether a call is a pointer intrinsic known to MIR not to unwind."""

        if call.ptr_intrinsic_kind is not None:
            return call.class_assign_function is None
        return False

    def _call_is_known_no_unwind_builtin_name(
        self: ExceptionUnwindHost,
        call: HirCall,
    ) -> bool:
        """Check whether a call is a builtin statically proven not to unwind."""

        if call.ptr_intrinsic_kind is not None:
            return call.class_assign_function is None
        callee = call.callee
        if not isinstance(callee, HirNameRef):
            return False
        if callee.name in {"len", "alloc", "dealloc"} and call.resolved_func is None:
            return True
        if (
            callee.name in {"iter", "enumerate"}
            and len(call.args) == 1
            and not call.kwargs
        ):
            source_type = self._canonical_type(call.args[0].resolved_type)
            return isinstance(source_type, HirTupleType)
        return False

    def _call_is_known_no_unwind_ref_deref(
        self: ExceptionUnwindHost,
        call: HirCall,
    ) -> bool:
        """Check whether a call is merely an argument-free ref/cref dereference."""

        if call.args or call.kwargs or call.kw_unpack_args:
            return False
        callee_type = self._canonical_type(call.callee.resolved_type)
        return isinstance(callee_type, (HirRefType, HirCrefType))

    def _call_is_known_no_unwind_default_class_construction(
        self: ExceptionUnwindHost,
        call: HirCall,
    ) -> bool:
        """Check whether a call is default construction of a class value requiring no user constructor."""

        if call.args or call.kwargs or call.kw_unpack_args:
            return False
        class_definition = self._constructor_class_for_call(call)
        if not isinstance(class_definition, HirClass):
            return False
        if self._resolved_constructor_for_call(call) is not None:
            return False
        return self._class_value_storage_supports_zero_cost_fast_path(class_definition)

    def _call_is_known_no_unwind_clean_callable_iter(
        self: ExceptionUnwindHost,
        call: HirCall,
        *,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        """Check whether the source of iter/enumerate is proven to use clean callable storage."""

        del legacy_callable_boundary_names
        callee = call.callee
        if not (
            isinstance(callee, HirNameRef)
            and callee.name in {"iter", "enumerate"}
            and len(call.args) == 1
            and not call.kwargs
        ):
            return False
        source = call.args[0]
        if isinstance(source, HirNameRef):
            return any(
                _name_is_proven(source.name, names)
                for names in (
                    clean_callable_list_names,
                    clean_callable_set_names,
                    clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names,
                    clean_callable_tuple_names,
                    clean_callable_tuple_iterator_names,
                    clean_callable_dict_view_iterator_names,
                )
            )
        if self._expr_is_clean_callable_list_value(
            source,
            clean_list_names=clean_callable_list_names,
            clean_tuple_names=clean_callable_tuple_names,
        ):
            return True
        if self._expr_is_clean_callable_tuple_value(
            source,
            clean_tuple_names=clean_callable_tuple_names,
            clean_list_names=clean_callable_list_names,
            clean_dict_names=clean_callable_dict_names,
        ):
            return True
        if self._expr_is_clean_callable_set_value(
            source,
            clean_set_names=clean_callable_set_names,
        ):
            return True
        if self._expr_is_clean_callable_list_iterator_value(
            source,
            clean_callable_list_names,
            clean_callable_list_iterator_names,
        ):
            return True
        if self._expr_is_clean_callable_set_iterator_value(
            source,
            clean_callable_set_names,
            clean_callable_set_iterator_names,
        ):
            return True
        if self._expr_is_clean_callable_tuple_iterator_value(
            source,
            clean_callable_tuple_names,
            clean_callable_tuple_iterator_names,
        ):
            return True
        if self._expr_is_clean_callable_dict_view_iterator_value(
            source,
            clean_callable_dict_names,
            clean_callable_dict_view_iterator_names,
        ):
            return True
        return (
            isinstance(source, HirCall)
            and isinstance(source.callee, HirAttr)
            and source.callee.name in {"values", "items"}
            and not source.args
            and not source.kwargs
            and self._expr_is_clean_callable_dict_value(
                source.callee.obj,
                clean_dict_names=clean_callable_dict_names,
            )
        )

    def _try_finally_supports_zero_cost_no_unwind_control_flow(
        self: ExceptionUnwindHost,
        statement: HirTry,
        current_func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> bool:
        """Check whether try/finally control flow will not propagate exceptions outward."""

        state = ExceptionUnwindAnalysisState.for_query(visiting)
        if not (
            self._try_finally_supports_zero_cost_return_cleanup(
                statement,
                current_func=current_func,
                visiting=state,
            )
            or self._try_finally_supports_zero_cost_loop_exit_cleanup(
                statement,
                current_func=current_func,
                visiting=state,
            )
        ):
            return False
        for nested in self._walk_statements_skipping_supported_nested_try(
            [*statement.body, *statement.finally_body],
            current_func=current_func,
            visiting=state,
        ):
            if nested is statement:
                continue
            if isinstance(nested, HirRaise):
                return False
            if isinstance(nested, HirTry):
                if self._nested_try_can_be_skipped_in_zero_cost_finally_scan(
                    nested,
                    current_func,
                    state,
                ):
                    continue
                if not self._try_finally_supports_zero_cost_normal_only(
                    nested,
                    current_func=current_func,
                    visiting=state,
                ):
                    return False
                continue
            if isinstance(nested, (HirFor, HirWhile, HirFunction)):
                return False
            if self._statement_dynamic_call_effect_summary(
                nested,
                allow_clean_vref_dispatch=True,
            ).dynamic_call_boundary:
                return False
            if self._stmt_calls_explicit_exception_abi_function(
                nested,
                current_func,
            ):
                return False
            for expression in self._stmt_expressions(nested):
                for node in self._walk_expressions(expression):
                    if not isinstance(node, HirCall):
                        continue
                    targets = self._call_target_functions(node)
                    if not targets:
                        return False
                    for target in targets:
                        if self._function_exception_effect_summary(
                            target,
                            state,
                        ).may_unwind:
                            return False
        return True
