"""Function-level state management for HIR type inference."""

from cyc.grounding.grounding_space import grounding_for_module
from cyc.hir.decorators import decorators_mark_const_method
from cyc.hir.nodes import HirClass, HirFunction, HirIListType, HirListType, HirModule, HirProtocol, HirTypeAlias


class FunctionInferenceMixin:
    """Infer function bodies while preserving enclosing inference state."""

    def _infer_function(self, func: HirFunction):
        if id(func) in self._inferred_functions:
            return
        if getattr(func, "is_ellipsis_body", False):
            if func.return_type:
                func.return_type = self._storage_type_context(func.return_type)
                func.return_type = self._resolve_type(func.return_type)
            self._inferred_functions.add(id(func))
            return
        skip_self_param = self._should_skip_self_for_template_detection(func)
        if (
            not getattr(func, "_varargs_instance", False)
            and self._function_has_varargs(func, skip_self=skip_self_param)
        ):
            func._varargs_template = True
            self._inferred_functions.add(id(func))
            return
        if (
            not getattr(func, "_kwargs_instance", False)
            and self._function_has_kwargs(func, skip_self=skip_self_param)
        ):
            func._kwargs_template = True
            self._inferred_functions.add(id(func))
            return
        if (
            not getattr(func, "_union_param_instance", False)
            and self._function_has_union_params(func)
        ):
            func._union_param_template = True
            self._inferred_functions.add(id(func))
            return
        if (
            not getattr(func, "_class_constraint_param_instance", False)
            and not getattr(func, "_union_param_instance", False)
            and self._function_has_class_constraint_params(func, skip_self=skip_self_param)
        ):
            func._class_constraint_param_template = True
            self._inferred_functions.add(id(func))
            return
        if (
            not getattr(func, "_duck_param_instance", False)
            and not getattr(func, "_union_param_instance", False)
            and not getattr(func, "_class_constraint_param_instance", False)
            and self._function_has_duck_params(func, skip_self=skip_self_param)
        ):
            func._duck_param_template = True
            self._inferred_functions.add(id(func))
            return
        if func.generic_params and not getattr(func, "_monomorphized", False):
            func._generic_template = True
            self._inferred_functions.add(id(func))
            return
        if id(func) in self._inferring_functions:
            return
        self._inferring_functions.add(id(func))

        prev_return_type = self._current_return_type
        prev_return_constraint_type = self._current_return_constraint_type
        prev_return_closed_abi = self._current_return_closed_abi
        prev_infer_current_return_type = self._infer_current_return_type
        prev_infer_current_return_none_seen = self._infer_current_return_none_seen
        prev_assigned = self._assigned
        prev_deleted_refs = self._deleted_refs
        prev_grounding = self._grounding
        prev_generic_params = self._current_generic_params
        prev_const_method_self = getattr(self, "_const_method_self", False)
        prev_except_depth = self._except_depth
        prev_match_narrowing_stack = self._match_narrowing_stack
        prev_current_function = getattr(self, "_current_function", None)
        prev_destructor_local_receivers = getattr(self, "_destructor_local_constructor_receivers", set())
        prev_destructor_self_ref_receivers = getattr(self, "_destructor_self_ref_receivers", set())
        prev_classes = self._classes
        prev_protocols = self._protocols
        prev_type_aliases = self._type_aliases

        self._merge_origin_module_type_bindings(func)

        declared_return_type = None
        if func.return_type:
            declared_return_type = self._storage_type_context(func.return_type)
        closed_return_abi = self._function_uses_closed_return_abi(func) or (
            declared_return_type is not None and self._is_protocol_type(declared_return_type)
        )
        self._current_return_closed_abi = closed_return_abi
        self._infer_current_return_type = func.return_type is None or not closed_return_abi
        self._infer_current_return_none_seen = False
        if declared_return_type is not None:
            func._surface_return_type = declared_return_type
            if closed_return_abi:
                func._protocol_return_type = declared_return_type if self._is_protocol_type(declared_return_type) else None
                func.return_type = self._protocol_storage_type(declared_return_type)
                self._current_return_type = self._resolve_type(func.return_type) if func.return_type else None
                self._current_return_constraint_type = None
            else:
                func._return_constraint_type = declared_return_type
                func.return_type = None
                self._current_return_type = None
                self._current_return_constraint_type = self._resolve_type(declared_return_type)
        else:
            self._current_return_type = None
            self._current_return_constraint_type = None
        self._assigned = set(self._module_assigned)
        self._deleted_refs = set()
        self._current_generic_params = func.generic_params
        self._const_method_self = decorators_mark_const_method(getattr(func, "decorator_calls", []))
        self._except_depth = 0
        self._match_narrowing_stack = []
        self._current_function = func
        self._destructor_local_constructor_receivers = set()
        self._destructor_self_ref_receivers = set()

        if getattr(func, "_builtin_module", None):
            self._grounding = grounding_for_module(func._builtin_module)
        elif func.name.startswith("print__va_"):
            self._grounding = grounding_for_module(func.name)

        success = False
        try:
            self._resolve_class_value_param_assign(func)

            for param in func.params:
                if param.type_annotation:
                    original_param_type = self._resolve_type(param.type_annotation)
                    param._surface_type_annotation = original_param_type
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
            elif self._infer_current_return_type and self._current_return_constraint_type is not None:
                func.return_type = self._current_return_constraint_type
            success = True
        finally:
            self._current_return_type = prev_return_type
            self._current_return_constraint_type = prev_return_constraint_type
            self._current_return_closed_abi = prev_return_closed_abi
            self._infer_current_return_type = prev_infer_current_return_type
            self._infer_current_return_none_seen = prev_infer_current_return_none_seen
            self._assigned = prev_assigned
            self._deleted_refs = prev_deleted_refs
            self._grounding = prev_grounding
            self._current_generic_params = prev_generic_params
            self._const_method_self = prev_const_method_self
            self._except_depth = prev_except_depth
            self._match_narrowing_stack = prev_match_narrowing_stack
            self._current_function = prev_current_function
            self._destructor_local_constructor_receivers = prev_destructor_local_receivers
            self._destructor_self_ref_receivers = prev_destructor_self_ref_receivers
            self._classes = prev_classes
            self._protocols = prev_protocols
            self._type_aliases = prev_type_aliases
            self._inferring_functions.discard(id(func))
            if success:
                self._inferred_functions.add(id(func))

    def _ensure_function_inferred(self, func: HirFunction) -> None:
        if func.return_type is None or id(func) not in self._inferred_functions:
            self._infer_function(func)

    def _function_effective_return_type(self, func: HirFunction):
        return (
            func.return_type
            or getattr(func, "_return_constraint_type", None)
            or getattr(func, "_surface_return_type", None)
        )

    def _function_uses_closed_return_abi(self, func: HirFunction) -> bool:
        return (
            getattr(func, "is_interface_abi", False)
            or getattr(func, "_interface_slot_instance", False)
            or getattr(func, "_protocol_default_method", False)
        )

    def _merge_origin_module_type_bindings(self, func: HirFunction) -> None:
        origin_module = self._function_origin_module(func)
        if origin_module is None or origin_module is getattr(self, "_module", None):
            return
        self._classes = dict(self._classes)
        self._protocols = dict(self._protocols)
        self._type_aliases = dict(self._type_aliases)
        for decl in getattr(origin_module, "declarations", []) or []:
            if isinstance(decl, HirClass):
                self._classes.setdefault(decl.name, decl)
            elif isinstance(decl, HirProtocol):
                self._protocols.setdefault(decl.name, decl)
            elif isinstance(decl, HirTypeAlias):
                self._type_aliases.setdefault(decl.name, decl.target_type)

    def _function_origin_module(self, func: HirFunction) -> HirModule | None:
        origin_name = getattr(func, "_origin_module_name", None)
        root = getattr(self, "_module", None)
        if origin_name is None or root is None:
            return None
        for module in self._reachable_hir_modules(root):
            if module.name == origin_name:
                return module
        return None

    def _reachable_hir_modules(self, root: HirModule) -> list[HirModule]:
        modules: list[HirModule] = []
        seen: set[int] = set()

        def add(module: HirModule) -> None:
            if id(module) in seen:
                return
            seen.add(id(module))
            modules.append(module)

        add(root)
        for decl in list(getattr(root, "body", []) or []) + list(getattr(root, "declarations", []) or []):
            if isinstance(decl, HirModule):
                add(decl)
            for namespace in getattr(decl, "_resolved_modules", []) or []:
                if isinstance(namespace, HirModule):
                    add(namespace)
            for import_info in getattr(decl, "_resolved_imports", []) or []:
                imported = getattr(import_info, "imported_module", None)
                if isinstance(imported, HirModule):
                    add(imported)
        return modules

    def _should_skip_self_for_template_detection(self, func: HirFunction) -> bool:
        if not (func.params and func.params[0].name == "self"):
            return False
        if getattr(func, "_owner_class_name", None) is not None:
            return True
        if getattr(func, "_declaring_protocol_name", None) is not None:
            return True
        current_class = getattr(self, "_current_class", None)
        return current_class is not None and func in getattr(current_class, "members", [])
