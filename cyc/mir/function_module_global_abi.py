"""模块全局初始化 ABI 分析。"""

from __future__ import annotations

__all__: list[str] = ["FunctionModuleGlobalAbiMixin"]

from cyc.hir.class_assignment import resolved_class_assign_function
from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirNameRef,
    HirVarDecl,
)
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.variant_contract import (
    resolved_type_object_constructor_cases,
    resolved_type_object_static_cases,
    resolved_variant_method_cases,
)


class FunctionModuleGlobalAbiMixin:
    """封装 dynamic_abi_analysis 相关的 MIR lowering 行为。"""

    def _module_global_initializer_is_zero_cost_safe(
        self: FunctionLoweringHost, initializer: HirExpression
    ) -> bool:
        for node in self._walk_expressions(initializer):
            if self._expr_uses_dynamic_exception_abi_call(node):
                return False
            if not isinstance(node, HirCall):
                continue
            targets = self._call_target_functions(node)
            if not targets:
                if self._module_global_call_is_zero_cost_data_construction(node):
                    continue
                return False
            for resolved in targets:
                if self._call_target_uses_unbridgeable_explicit_exception_abi(
                    node, resolved
                ):
                    return False
        return True

    def _module_global_call_is_zero_cost_data_construction(
        self: FunctionLoweringHost, call: HirCall
    ) -> bool:
        callee = (call).callee
        if not isinstance(callee, HirNameRef):
            return False
        target = (callee).resolved_def
        if isinstance(target, HirVarDecl):
            target = target.class_alias_target
        if not isinstance(target, HirClass):
            return False
        if (call).resolved_ctor is not None:
            return False
        if (call).kw_unpack_args:
            return False
        if (call).kwargs:
            return False
        return self._class_value_storage_supports_zero_cost_fast_path(target)

    def _call_target_functions(
        self: FunctionLoweringHost, expr: HirCall
    ) -> list[HirFunction]:
        targets: list[HirFunction] = []
        resolved = (expr).resolved_func
        if isinstance(resolved, HirFunction):
            targets.append(resolved)
        for case in resolved_variant_method_cases(
            expr.runtime_dispatch.variant_method_cases
        ):
            targets.append(case.method)
        for (
            _actual_type,
            method,
        ) in resolved_type_object_static_cases(
            expr.runtime_dispatch.type_object_static_method_cases
        ):
            targets.append(method)
        resolved = (expr).resolved_ctor
        if isinstance(resolved, HirFunction):
            targets.append(resolved)
        constructor_cases = (
            *expr.runtime_dispatch.interface_type_object_constructor_cases,
            *expr.runtime_dispatch.variant_type_object_constructor_cases,
        )
        for case in resolved_type_object_constructor_cases(constructor_cases):
            if case.constructor is not None:
                targets.append(case.constructor)
        if not targets and isinstance((expr).callee, HirNameRef):
            resolved = (expr.callee).resolved_def
            if isinstance(resolved, HirFunction):
                targets.append(resolved)
        seen: set[int] = set()
        unique: list[HirFunction] = []
        for target in targets:
            target_id = id(target)
            if target_id in seen:
                continue
            seen.add(target_id)
            unique.append(target)
        return unique

    def _module_global_class_initializer_is_zero_cost_safe(
        self: FunctionLoweringHost, decl: HirVarDecl, class_name: str
    ) -> bool:
        cls = self._classes.get(class_name)
        if cls is None or not self._module_global_class_supports_zero_cost_lifecycle(
            cls
        ):
            return False
        initializer = (decl).initializer
        if initializer is None:
            return True
        assign_func = resolved_class_assign_function(decl)
        if isinstance(assign_func, HirFunction):
            if self._static_function_uses_unbridgeable_explicit_exception_abi(
                assign_func
            ):
                return False
            return self._module_global_initializer_is_zero_cost_safe(initializer)
        if not isinstance(initializer, HirCall) or not isinstance(
            initializer.callee, HirNameRef
        ):
            return False
        target = initializer.callee.resolved_def
        if isinstance(target, HirVarDecl):
            target = target.class_alias_target
        if not isinstance(target, HirClass) or target.name != class_name:
            return False
        ctor = self._resolved_constructor_for_call(initializer)
        if self._static_function_uses_unbridgeable_explicit_exception_abi(ctor):
            return False
        return self._module_global_initializer_is_zero_cost_safe(initializer)

    def _module_global_class_supports_zero_cost_lifecycle(
        self: FunctionLoweringHost, cls: HirClass
    ) -> bool:
        if self._is_generic_class_template(cls):
            return False
        if not self._exception_class_matches_builtin_base(cls.name):
            if not self._class_nominal_bases_support_zero_cost_storage(cls):
                return False
            if not self._class_fields_support_zero_cost_fast_path(cls):
                return False
        return True
