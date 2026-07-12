"""Function lowering 的 dynamic_abi_analysis 职责分片 3。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.functions import (
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirNameRef,
    HirVarDecl,
)

class _FunctionLoweringDynamicAbiAnalysis03:
    """封装 dynamic_abi_analysis 相关的 MIR lowering 行为。"""

    def _module_global_initializer_is_zero_cost_safe(self, initializer: HirExpression) -> bool:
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
                if self._call_target_uses_unbridgeable_explicit_exception_abi(node, resolved):
                    return False
        return True

    def _module_global_call_is_zero_cost_data_construction(self, call: HirCall) -> bool:
        callee = getattr(call, "callee", None)
        if not isinstance(callee, HirNameRef):
            return False
        target = getattr(callee, "resolved_def", None)
        if isinstance(target, HirVarDecl):
            target = getattr(target, "_class_alias", None)
        if not isinstance(target, HirClass):
            return False
        if getattr(call, "resolved_ctor", None) is not None:
            return False
        if getattr(call, "kw_unpack_args", None):
            return False
        if getattr(call, "kwargs", None):
            return False
        if not self._class_value_storage_supports_zero_cost_fast_path(target):
            return False
        return True

    def _call_target_functions(self, expr: HirCall) -> list[HirFunction]:
        targets: list[HirFunction] = []
        resolved = getattr(expr, "resolved_func", None)
        if isinstance(resolved, HirFunction):
            targets.append(resolved)
        for case in getattr(expr, "_variant_method_cases", []) or []:
            if len(case) >= 3 and isinstance(case[2], HirFunction):
                targets.append(case[2])
        for case in getattr(expr, "_type_object_static_method_cases", []) or []:
            if len(case) >= 2 and isinstance(case[1], HirFunction):
                targets.append(case[1])
        resolved = getattr(expr, "resolved_ctor", None)
        if isinstance(resolved, HirFunction):
            targets.append(resolved)
        for case in getattr(expr, "_interface_type_object_constructor_cases", []) or []:
            if isinstance(case, dict):
                ctor = case.get("ctor")
                if isinstance(ctor, HirFunction):
                    targets.append(ctor)
        for case in getattr(expr, "_variant_type_object_constructor_cases", []) or []:
            if isinstance(case, dict):
                ctor = case.get("ctor")
                if isinstance(ctor, HirFunction):
                    targets.append(ctor)
        if not targets and isinstance(getattr(expr, "callee", None), HirNameRef):
            resolved = getattr(expr.callee, "resolved_def", None)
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

    def _module_global_class_initializer_is_zero_cost_safe(self, decl: HirVarDecl, class_name: str) -> bool:
        cls = self._classes.get(class_name)
        if cls is None or not self._module_global_class_supports_zero_cost_lifecycle(cls):
            return False
        initializer = getattr(decl, "initializer", None)
        if initializer is None:
            return True
        assign_func = getattr(decl, "_assign_func", None)
        if isinstance(assign_func, HirFunction):
            if self._static_function_uses_unbridgeable_explicit_exception_abi(assign_func):
                return False
            return self._module_global_initializer_is_zero_cost_safe(initializer)
        if not isinstance(initializer, HirCall) or not isinstance(initializer.callee, HirNameRef):
            return False
        target = initializer.callee.resolved_def
        if isinstance(target, HirVarDecl):
            target = getattr(target, "_class_alias", None)
        if not isinstance(target, HirClass) or target.name != class_name:
            return False
        ctor = self._resolved_constructor_for_call(initializer)
        if self._static_function_uses_unbridgeable_explicit_exception_abi(ctor):
            return False
        return self._module_global_initializer_is_zero_cost_safe(initializer)

    def _module_global_class_supports_zero_cost_lifecycle(self, cls: HirClass) -> bool:
        if self._is_generic_class_template(cls):
            return False
        if not self._exception_class_matches_builtin_base(cls.name):
            if not self._class_nominal_bases_support_zero_cost_storage(cls):
                return False
            if not self._class_fields_support_zero_cost_fast_path(cls):
                return False
        return True
