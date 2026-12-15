"""Module global initialization ABI analysis."""

from __future__ import annotations

from dataclasses import dataclass

__all__: list[str] = [
    "FunctionModuleGlobalAbiMixin",
    "FunctionModuleGlobalAbiOrchestrator",
]

from cyc.hir.class_assignment import resolved_class_assign_function
from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirDictLiteral,
    HirExpression,
    HirFunction,
    HirListLiteral,
    HirNameRef,
    HirSetLiteral,
    HirVarDecl,
)
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.std_container_literals import std_container_class_for_literal
from cyc.mir.variant_contract import (
    resolved_type_object_constructor_cases,
    resolved_type_object_static_cases,
    resolved_variant_method_cases,
)


@dataclass(slots=True)
class FunctionModuleGlobalAbiOrchestrator:
    """Owns zero-cost ABI queries for module global initialization."""

    host: FunctionLoweringHost

    def module_global_initializer_is_zero_cost_safe(
        self,
        initializer: HirExpression,
    ) -> bool:
        """Determine whether a module global initializer can use the zero-cost ABI."""

        host = self.host
        for node in host._walk_expressions(initializer):
            if host._expr_uses_dynamic_exception_abi_call(node):
                return False
            if not isinstance(node, HirCall):
                continue
            targets = self.call_target_functions(node)
            if not targets:
                if self.module_global_call_is_zero_cost_data_construction(node):
                    continue
                return False
            for resolved in targets:
                if host._call_target_uses_unbridgeable_explicit_exception_abi(
                    node, resolved
                ):
                    return False
        return True

    def module_global_call_is_zero_cost_data_construction(self, call: HirCall) -> bool:
        """Determine whether a call only constructs a safe module-level class value."""

        host = self.host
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
        return host._class_value_storage_supports_zero_cost_fast_path(target)

    def call_target_functions(self, expr: HirCall) -> list[HirFunction]:
        """Collect the unique target functions resolved from a call expression."""

        targets: list[HirFunction] = []
        resolved = (expr).resolved_func
        if isinstance(resolved, HirFunction):
            targets.append(resolved)
        for case in resolved_variant_method_cases(expr.runtime_dispatch.variant_method_cases):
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

    def module_global_class_initializer_is_zero_cost_safe(
        self,
        decl: HirVarDecl,
        class_name: str,
    ) -> bool:
        """Determine whether a class global initialization satisfies zero-cost lifetime constraints."""

        host = self.host
        cls = host._classes.get(class_name)
        if cls is None or not self.module_global_class_supports_zero_cost_lifecycle(
            cls
        ):
            return False
        initializer = (decl).initializer
        if initializer is None:
            return True
        assign_func = resolved_class_assign_function(decl)
        if isinstance(assign_func, HirFunction):
            if host._static_function_uses_unbridgeable_explicit_exception_abi(
                assign_func
            ):
                return False
            return self.module_global_initializer_is_zero_cost_safe(initializer)
        if isinstance(initializer, (HirListLiteral, HirDictLiteral, HirSetLiteral)):
            std_cls = std_container_class_for_literal(
                host._classes,
                host._canonical_type(initializer.resolved_type),
                initializer,
            )
            if std_cls is not None and std_cls.name == class_name:
                return self.module_global_initializer_is_zero_cost_safe(initializer)
        if not isinstance(initializer, HirCall) or not isinstance(
            initializer.callee, HirNameRef
        ):
            return False
        target = initializer.callee.resolved_def
        if isinstance(target, HirVarDecl):
            target = target.class_alias_target
        if not isinstance(target, HirClass) or target.name != class_name:
            return False
        ctor = host._resolved_constructor_for_call(initializer)
        if host._static_function_uses_unbridgeable_explicit_exception_abi(ctor):
            return False
        return self.module_global_initializer_is_zero_cost_safe(initializer)

    def module_global_class_supports_zero_cost_lifecycle(
        self,
        cls: HirClass,
    ) -> bool:
        """Determine whether a class's field and inheritance layout supports zero-cost lifetimes."""

        host = self.host
        if host._is_generic_class_template(cls):
            return False
        if not host._exception_class_matches_builtin_base(cls.name):
            if not host._class_nominal_bases_support_zero_cost_storage(cls):
                return False
            if not host._class_fields_support_zero_cost_fast_path(cls):
                return False
        return True


class FunctionModuleGlobalAbiMixin:
    """Compatibility façade delegating to the module global ABI query collaborator."""

    def _module_global_initializer_is_zero_cost_safe(
        self: FunctionLoweringHost,
        initializer: HirExpression,
    ) -> bool:
        return FunctionModuleGlobalAbiOrchestrator(
            self
        ).module_global_initializer_is_zero_cost_safe(initializer)

    def _module_global_call_is_zero_cost_data_construction(
        self: FunctionLoweringHost,
        call: HirCall,
    ) -> bool:
        return FunctionModuleGlobalAbiOrchestrator(
            self
        ).module_global_call_is_zero_cost_data_construction(call)

    def _call_target_functions(
        self: FunctionLoweringHost,
        expr: HirCall,
    ) -> list[HirFunction]:
        return FunctionModuleGlobalAbiOrchestrator(self).call_target_functions(expr)

    def _module_global_class_initializer_is_zero_cost_safe(
        self: FunctionLoweringHost,
        decl: HirVarDecl,
        class_name: str,
    ) -> bool:
        return FunctionModuleGlobalAbiOrchestrator(
            self
        ).module_global_class_initializer_is_zero_cost_safe(
            decl,
            class_name,
        )

    def _module_global_class_supports_zero_cost_lifecycle(
        self: FunctionLoweringHost,
        cls: HirClass,
    ) -> bool:
        return FunctionModuleGlobalAbiOrchestrator(
            self
        ).module_global_class_supports_zero_cost_lifecycle(cls)
