"""Function-level state management for HIR type inference."""

from cyc.grounding.grounding_space import grounding_for_module
from cyc.hir.nodes import HirFunction, HirIListType, HirListType


class FunctionInferenceMixin:
    """Infer function bodies while preserving enclosing inference state."""

    def _infer_function(self, func: HirFunction):
        if id(func) in self._inferred_functions:
            return
        if (
            not getattr(func, "_union_param_instance", False)
            and self._function_has_union_params(func)
        ):
            func._union_param_template = True
            self._inferred_functions.add(id(func))
            return
        if id(func) in self._inferring_functions:
            return
        self._inferring_functions.add(id(func))

        prev_return_type = self._current_return_type
        prev_infer_current_return_type = self._infer_current_return_type
        prev_assigned = self._assigned
        prev_deleted_refs = self._deleted_refs
        prev_grounding = self._grounding
        prev_generic_params = self._current_generic_params
        prev_const_method_self = getattr(self, "_const_method_self", False)
        prev_except_depth = self._except_depth
        prev_match_narrowing_stack = self._match_narrowing_stack
        prev_current_function = getattr(self, "_current_function", None)

        self._infer_current_return_type = getattr(func, "_lambda_function", False) and func.return_type is None
        if func.return_type:
            original_return_type = self._storage_type_context(func.return_type)
            func._protocol_return_type = original_return_type if self._is_protocol_type(original_return_type) else None
            func.return_type = self._protocol_storage_type(original_return_type)
        self._current_return_type = self._resolve_type(func.return_type) if func.return_type else None
        self._assigned = set(self._module_assigned)
        self._deleted_refs = set()
        self._current_generic_params = func.generic_params
        self._const_method_self = "const" in getattr(func, "decorators", [])
        self._except_depth = 0
        self._match_narrowing_stack = []
        self._current_function = func

        if getattr(func, "_builtin_module", None):
            self._grounding = grounding_for_module(func._builtin_module)
        elif func.name.startswith("print__va_"):
            self._grounding = grounding_for_module(func.name)

        self._resolve_class_value_param_assign(func)

        for param in func.params:
            if param.type_annotation:
                original_param_type = self._resolve_type(param.type_annotation)
                if isinstance(original_param_type, HirIListType):
                    original_param_type = HirListType(inner=original_param_type.inner)
                param._protocol_annotation = original_param_type if self._is_protocol_type(original_param_type) else None
                param.type_annotation = self._protocol_storage_type(original_param_type)
                param_decl = getattr(param, "_var_decl", None)
                if param_decl is not None:
                    if getattr(param, "_protocol_annotation", None) is not None:
                        param_decl._protocol_annotation = param._protocol_annotation
                    param_decl.type_annotation = param.type_annotation
                    param_decl.resolved_type = param.type_annotation
            if param.default is not None:
                self._infer_expr(param.default)
                if param.type_annotation:
                    protocol_type = getattr(param, "_protocol_annotation", None)
                    param.default = self._coerce_protocol_value(protocol_type, param.default) if protocol_type else param.default
                    param_type = self._resolve_type(param.type_annotation)
                    param.default = self._coerce_argument_expr(param.default, param_type)
                    self._check_assignable(param_type, param.default.resolved_type)
            self._assigned.add(param.name)

        for captured in getattr(func, "captured_vars", []):
            self._assigned.add(captured.name)

        for stmt in func.body:
            self._infer_stmt(stmt)
            if self._stmt_stops_current_flow(stmt):
                break

        if self._infer_current_return_type and self._current_return_type is not None:
            func.return_type = self._current_return_type

        self._current_return_type = prev_return_type
        self._infer_current_return_type = prev_infer_current_return_type
        self._assigned = prev_assigned
        self._deleted_refs = prev_deleted_refs
        self._grounding = prev_grounding
        self._current_generic_params = prev_generic_params
        self._const_method_self = prev_const_method_self
        self._except_depth = prev_except_depth
        self._match_narrowing_stack = prev_match_narrowing_stack
        self._current_function = prev_current_function
        self._inferring_functions.discard(id(func))
        self._inferred_functions.add(id(func))

    def _ensure_function_inferred(self, func: HirFunction) -> None:
        if func.return_type is None or id(func) not in self._inferred_functions:
            self._infer_function(func)
