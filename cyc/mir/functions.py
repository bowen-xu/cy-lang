"""MIR lowering for modules, functions, methods, and nested functions."""

from __future__ import annotations

from dataclasses import fields, is_dataclass

from cyc.exceptions import BUILTIN_EXCEPTIONS, exception_matches
from cyc.grounding.grounding_space import grounding_for_module
from cyc.hir.decorators import decorators_mark_const_method, decorators_mark_overload, decorators_mark_staticmethod
from cyc.hir.class_layout import direct_nominal_base_names
from cyc.hir.class_layout import ordered_class_field_names
from cyc.hir.nodes import (
    HirAssign,
    HirArrayType,
    HirAttr,
    HirClass,
    HirConstType,
    HirCall,
    HirExpression,
    HirFor,
    HirFuncType,
    HirFunction,
    HirIf,
    HirMatch,
    HirModule,
    HirNameRef,
    HirNewExpr,
    HirParam,
    HirProtocol,
    HirPrimitiveType,
    HirRaise,
    HirReturn,
    HirListLiteral,
    HirListType,
    HirCrefType,
    HirDictLiteral,
    HirDictType,
    HirSetLiteral,
    HirSetType,
    HirType,
    HirTypeObjectType,
    HirRefType,
    HirTry,
    HirTupleLiteral,
    HirTupleType,
    HirUnionType,
    HirUnresolvedType,
    HirUrefType,
    HirVariantType,
    HirVarDecl,
    HirVrefType,
    HirWhile,
)
from cyc.hir.protocol_defaults import protocol_default_function
from cyc.mir.eh import (
    DEFAULT_EH_PERSONALITY,
    MirCatchClause,
    MirEHRegion,
    MirEndCatchInstr,
    MirLandingPad,
    build_catch_landing_sequence,
)
from cyc.mir.exception_abi import (
    DEFAULT_EXCEPTION_LOWERING_MODE,
    ExceptionLoweringMode,
    EXCEPTION_OBJECT_FIELDS,
    EXCEPTION_STATE_FIELDS,
    ExceptionStateSlots,
    HiddenExceptionStateParam,
    append_hidden_exception_params,
    exception_state_slots,
    exception_state_value_type,
    function_uses_exception_abi,
    hidden_exception_param_vars,
    method_uses_exception_abi,
    patch_exception_abi_calls,
    uses_explicit_exception_state_abi,
)
from cyc.mir.ir import MirFunction, MirInstr, MirModule, MirOperand, MirVar, Opcode


MODULE_INIT_FUNCTION_NAME = "__cy_module_init"
MODULE_FINI_FUNCTION_NAME = "__cy_module_fini"


class FunctionLoweringMixin:
    """Lower function-shaped HIR declarations into MIR functions."""

    def _build_class_fields(self, hir_module: HirModule):
        """Pre-scan classes to build field index maps."""
        self._classes = {
            decl.name: decl
            for decl in hir_module.declarations
            if isinstance(decl, HirClass)
            and not self._is_generic_class_template(decl)
        }
        self._protocols = {
            decl.name: decl
            for decl in hir_module.declarations
            if isinstance(decl, HirProtocol)
        }
        for decl in hir_module.declarations:
            if isinstance(decl, HirClass):
                if self._is_generic_class_template(decl):
                    continue
                methods: set[str] = set()
                for member in decl.members:
                    if isinstance(member, HirFunction):
                        member._owner_class_name = decl.name
                        methods.add(member.name)
                        methods.add(f"{decl.name}__{member.name}")
                field_names = ordered_class_field_names(decl, self._classes)
                fields = {name: idx for idx, name in enumerate(field_names)}
                self._class_fields[decl.name] = fields
                self._class_methods[decl.name] = methods

    def lower_module(self, hir_module: HirModule) -> MirModule:
        self._grounding = grounding_for_module(hir_module.name)
        self._build_class_fields(hir_module)
        self._nested_functions = []
        self._lowered_protocol_default_names = set()
        self._module_global_decls = self._collect_module_global_decls(hir_module)
        self._zero_cost_exceptions_enabled = self._module_supports_zero_cost_fast_path(hir_module)
        self._runtime_callable_function_names = self._collect_runtime_callable_function_names(hir_module)
        self._runtime_vref_method_names = self._collect_runtime_vref_method_names(hir_module)
        self._exception_abi_function_names = self._collect_exception_abi_function_names(hir_module)
        mir = MirModule(name=hir_module.name)
        mir.global_vars.extend(self._collect_module_globals(hir_module))
        for decl in hir_module.declarations:
            if isinstance(decl, HirFunction):
                if getattr(decl, '_owner_class_name', None) or self._is_class_member_alias(decl):
                    continue
                if self._is_varargs_template(decl):
                    continue
                if self._is_kwargs_template(decl):
                    continue
                if self._is_generic_function_template(decl):
                    continue
                if self._is_union_param_template(decl):
                    continue
                if self._is_duck_param_template(decl):
                    continue
                mir_func = self._lower_function(decl)
                mir.functions.append(mir_func)
            elif isinstance(decl, HirClass):
                if self._is_generic_class_template(decl):
                    continue
                self._lower_class(decl, mir)
            elif isinstance(decl, HirProtocol):
                self._lower_protocol_defaults(decl, mir)
        if self._needs_module_lifecycle_functions():
            mir.functions.append(self._lower_module_init_function())
            mir.functions.append(self._lower_module_fini_function())
        mir.functions.extend(self._nested_functions)
        self._patch_exception_abi_calls(mir)
        return mir

    def _lower_protocol_defaults(self, protocol: HirProtocol, mir: MirModule) -> None:
        for method in getattr(protocol, "_all_methods", protocol.methods):
            default_func = protocol_default_function(protocol, method)
            if default_func is not None:
                if default_func.name in self._lowered_protocol_default_names:
                    continue
                self._lowered_protocol_default_names.add(default_func.name)
                mir.functions.append(self._lower_function(default_func))

    def _collect_exception_abi_function_names(self, hir_module: HirModule) -> set[str]:
        names: set[str] = set()
        functions: list[HirFunction] = []
        for decl in hir_module.declarations:
            if not isinstance(decl, HirFunction):
                if isinstance(decl, HirClass):
                    if self._is_generic_class_template(decl):
                        continue
                    for member in decl.members:
                        if not isinstance(member, HirFunction):
                            continue
                        if self._is_generic_function_template(member):
                            continue
                        if self._is_kwargs_template(member):
                            continue
                        if self._is_union_param_template(member):
                            continue
                        if self._is_duck_param_template(member):
                            continue
                        if self._function_exception_lowering_mode(member) == ExceptionLoweringMode.ZERO_COST:
                            continue
                        if method_uses_exception_abi(member):
                            names.add(f"{decl.name}__{member.name}")
                            functions.append(member)
                elif isinstance(decl, HirProtocol):
                    for method in getattr(decl, "_all_methods", decl.methods):
                        default_func = protocol_default_function(decl, method)
                        if (
                            default_func is not None
                            and self._function_exception_lowering_mode(default_func) != ExceptionLoweringMode.ZERO_COST
                            and function_uses_exception_abi(default_func)
                        ):
                            names.add(default_func.name)
                            functions.append(default_func)
                continue
            if decl.name == "main" and self._function_exception_lowering_mode(decl) != ExceptionLoweringMode.ZERO_COST:
                functions.append(decl)
            if self._function_exception_lowering_mode(decl) == ExceptionLoweringMode.ZERO_COST:
                functions.append(decl)
                continue
            if not function_uses_exception_abi(decl):
                functions.append(decl)
                continue
            if getattr(decl, '_owner_class_name', None) or self._is_class_member_alias(decl):
                continue
            if self._is_varargs_template(decl):
                continue
            if self._is_kwargs_template(decl):
                continue
            if self._is_generic_function_template(decl):
                continue
            if self._is_union_param_template(decl):
                continue
            if self._is_duck_param_template(decl):
                continue
            names.add(decl.name)
            functions.append(decl)
        for callable_name in getattr(self, "_runtime_callable_function_names", set()):
            names.add(callable_name)
        roots = set(names)
        roots.update(
            self._lowered_function_name(func)
            for func in functions
            if func.name == "main" and self._function_exception_lowering_mode(func) != ExceptionLoweringMode.ZERO_COST
        )
        self._close_exception_abi_call_graph(names, functions, roots)
        return names

    def _collect_runtime_vref_method_names(self, hir_module: HirModule) -> set[str]:
        names: set[str] = set()
        for target in self._collect_runtime_vref_target_names(hir_module):
            if target in getattr(self, "_classes", {}):
                for cls in self._vref_runtime_classes_for_target(target):
                    for method in self._vref_class_interface_methods(cls):
                        names.add(self._lowered_function_name(method))
        for protocol in getattr(self, "_protocols", {}).values():
            self._collect_runtime_vref_methods_for_protocol(protocol, names)
        return names

    def _collect_runtime_vref_target_names(self, hir_module: HirModule) -> set[str]:
        names: set[str] = set()
        for decl in hir_module.declarations:
            if isinstance(decl, HirFunction):
                self._collect_runtime_vref_target_names_from_function(decl, names)
            elif isinstance(decl, HirClass):
                for member in decl.members:
                    if isinstance(member, HirFunction):
                        self._collect_runtime_vref_target_names_from_function(member, names)
                    elif isinstance(member, HirVarDecl):
                        self._collect_runtime_vref_target_names_from_type(member.type_annotation, names)
            elif isinstance(decl, HirVarDecl):
                self._collect_runtime_vref_target_names_from_type(decl.type_annotation or decl.resolved_type, names)
                if decl.initializer is not None:
                    self._collect_runtime_vref_target_names_from_expr(decl.initializer, names)
        return names

    def _collect_runtime_vref_target_names_from_function(self, func: HirFunction, names: set[str]) -> None:
        self._collect_runtime_vref_target_names_from_type(func.return_type, names)
        for param in func.params:
            self._collect_runtime_vref_target_names_from_type(param.type_annotation or getattr(param, "resolved_type", None), names)
        for stmt in self._walk_statements(func.body):
            if isinstance(stmt, HirVarDecl):
                self._collect_runtime_vref_target_names_from_type(stmt.type_annotation or stmt.resolved_type, names)
            for expr in self._stmt_expressions(stmt):
                self._collect_runtime_vref_target_names_from_expr(expr, names)

    def _collect_runtime_vref_target_names_from_expr(self, expr: HirExpression, names: set[str]) -> None:
        for node in self._walk_expressions(expr):
            self._collect_runtime_vref_target_names_from_type(getattr(node, "resolved_type", None), names)
            target_type = getattr(node, "target_type", None)
            if target_type is not None:
                self._collect_runtime_vref_target_names_from_type(target_type, names)

    def _collect_runtime_vref_target_names_from_type(self, typ: HirType | None, names: set[str]) -> None:
        typ = self._canonical_type(typ)
        if typ is None:
            return
        if isinstance(typ, HirVrefType):
            inner = self._canonical_type(typ.inner)
            if isinstance(inner, HirUnresolvedType):
                names.add(inner.name)
            self._collect_runtime_vref_target_names_from_type(inner, names)
            return
        if isinstance(typ, HirTypeObjectType):
            self._collect_runtime_vref_target_names_from_type(typ.inner, names)
        elif isinstance(typ, (HirRefType, HirCrefType)):
            self._collect_runtime_vref_target_names_from_type(typ.inner, names)
        elif isinstance(typ, HirArrayType):
            self._collect_runtime_vref_target_names_from_type(typ.inner, names)
        elif isinstance(typ, (HirListType, HirSetType)):
            self._collect_runtime_vref_target_names_from_type(typ.inner, names)
        elif isinstance(typ, HirDictType):
            self._collect_runtime_vref_target_names_from_type(typ.key, names)
            self._collect_runtime_vref_target_names_from_type(typ.value, names)
        elif isinstance(typ, HirTupleType):
            for element in typ.elements:
                self._collect_runtime_vref_target_names_from_type(element, names)
        elif isinstance(typ, HirVariantType):
            for member in typ.members:
                self._collect_runtime_vref_target_names_from_type(member, names)
        elif isinstance(typ, HirFuncType):
            self._collect_runtime_vref_target_names_from_type(typ.return_type, names)
            for param in typ.params:
                self._collect_runtime_vref_target_names_from_type(param, names)

    def _vref_class_interface_methods(self, cls: HirClass) -> list[HirFunction]:
        methods: list[HirFunction] = []
        for current in reversed(self._class_inheritance_chain(cls)):
            if getattr(current, "scope", None) is None:
                for member in current.members:
                    if isinstance(member, HirFunction) and (member.source_name or member.name) not in {"__init__", "__del__"}:
                        methods.append(member)
                continue
            for overloads in current.scope.overloads.values():
                for member in overloads.funcs:
                    if (member.source_name or member.name) not in {"__init__", "__del__"}:
                        methods.append(member)
        return methods

    def _vref_runtime_classes_for_target(self, target_name: str) -> list[HirClass]:
        result: list[HirClass] = []
        for cls in getattr(self, "_classes", {}).values():
            if cls.name == target_name or self._class_derives_from(cls, target_name):
                result.append(cls)
        return result

    def _class_derives_from(self, cls: HirClass, base_name: str) -> bool:
        seen: set[str] = set()
        stack = list(direct_nominal_base_names(cls))
        while stack:
            current_name = stack.pop()
            if current_name in seen:
                continue
            if current_name == base_name:
                return True
            seen.add(current_name)
            current = getattr(self, "_classes", {}).get(current_name)
            if current is not None:
                stack.extend(direct_nominal_base_names(current))
        return False

    def _class_inheritance_chain(self, cls: HirClass) -> list[HirClass]:
        ordered: list[HirClass] = []
        seen: set[str] = set()

        def visit(current: HirClass) -> None:
            if current.name in seen:
                return
            seen.add(current.name)
            for base_name in direct_nominal_base_names(current):
                base = getattr(self, "_classes", {}).get(base_name)
                if base is not None:
                    visit(base)
            ordered.append(current)

        visit(cls)
        return ordered

    def _collect_runtime_vref_methods_for_protocol(self, protocol: HirProtocol, names: set[str]) -> None:
        protocol_type = HirUnresolvedType(name=protocol.name)
        runtime_class_names = set(getattr(protocol, "_runtime_class_names", []) or [])
        for keyed_names in (getattr(protocol, "_runtime_class_names_by_key", {}) or {}).values():
            runtime_class_names.update(keyed_names)
        for class_name in runtime_class_names:
            cls = getattr(self, "_classes", {}).get(class_name)
            if cls is None:
                continue
            for method in getattr(protocol, "_all_methods", protocol.methods):
                resolved = self._runtime_vref_requirement_method(cls, protocol, method, protocol_type)
                if resolved is not None:
                    names.add(self._lowered_function_name(resolved))

    def _runtime_vref_requirement_method(
        self,
        cls: HirClass,
        protocol: HirProtocol,
        method,
        protocol_type: HirType,
    ) -> HirFunction | None:
        resolver = getattr(self, "_resolve_protocol_requirement", None)
        if resolver is None:
            return None
        bindings_for_class = getattr(self, "_protocol_associated_type_bindings_for_class", None)
        if bindings_for_class is None:
            bindings = {}
        else:
            bindings = bindings_for_class(protocol, cls)
        try:
            return resolver(cls, method, bindings)
        except Exception:
            return None

    def _collect_runtime_callable_function_names(self, hir_module: HirModule) -> set[str]:
        """Functions stored behind runtime callable values must keep explicit ABI."""
        names: set[str] = set()
        functions = self._all_runtime_callable_scan_functions(hir_module)
        for func in functions:
            runtime_callable_names = self._runtime_callable_local_names(func)
            for stmt in self._walk_statements(func.body):
                self._collect_runtime_callable_function_names_from_stmt(
                    stmt,
                    names,
                    current_func=func,
                    runtime_callable_names=runtime_callable_names,
                )
        for decl in hir_module.declarations:
            if isinstance(decl, HirVarDecl):
                self._collect_runtime_callable_function_names_from_var_decl(decl, names)
        return names

    def _all_runtime_callable_scan_functions(self, hir_module: HirModule) -> list[HirFunction]:
        functions: list[HirFunction] = []
        for decl in hir_module.declarations:
            if isinstance(decl, HirFunction):
                functions.append(decl)
                continue
            if isinstance(decl, HirClass):
                for member in decl.members:
                    if isinstance(member, HirFunction):
                        functions.append(member)
                continue
            if isinstance(decl, HirProtocol):
                functions.extend(
                    default
                    for method in getattr(decl, "_all_methods", decl.methods)
                    for default in [protocol_default_function(decl, method)]
                    if default is not None
                )
        return functions

    def _runtime_callable_local_names(self, func: HirFunction) -> set[str]:
        names = {
            param.name
            for param in getattr(func, "params", [])
            if isinstance(self._canonical_type(param.type_annotation or getattr(param, "resolved_type", None)), HirFuncType)
        }
        for stmt in self._walk_statements(func.body):
            if isinstance(stmt, HirVarDecl) and isinstance(
                self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None)),
                HirFuncType,
            ):
                if stmt.type_annotation is not None or getattr(stmt, "_function_alias", None) is None:
                    names.add(stmt.name)
        return names

    def _collect_runtime_callable_function_names_from_stmt(
        self,
        stmt,
        names: set[str],
        *,
        current_func: HirFunction | None = None,
        runtime_callable_names: set[str] | None = None,
    ) -> None:
        if isinstance(stmt, HirVarDecl):
            self._collect_runtime_callable_function_names_from_var_decl(
                stmt,
                names,
                runtime_callable_names=runtime_callable_names,
            )
        elif isinstance(stmt, HirAssign):
            self._collect_runtime_callable_function_names_from_expr(stmt.target, names)
            self._collect_runtime_callable_function_names_from_expr(
                stmt.value,
                names,
                expected_type=self._runtime_callable_assignment_target_type(stmt.target, current_func),
            )
        elif isinstance(stmt, HirReturn) and stmt.value is not None:
            self._collect_runtime_callable_function_names_from_expr(
                stmt.value,
                names,
                expected_type=getattr(current_func, "return_type", None),
            )
        else:
            for expr in self._stmt_expressions(stmt):
                self._collect_runtime_callable_function_names_from_expr(expr, names)

    def _collect_runtime_callable_function_names_from_var_decl(
        self,
        decl: HirVarDecl,
        names: set[str],
        *,
        runtime_callable_names: set[str] | None = None,
    ) -> None:
        if decl.initializer is None:
            return
        if getattr(decl, "_function_alias", None) is not None and not self._function_alias_decl_is_runtime_value(
            decl,
            runtime_callable_names=runtime_callable_names,
        ):
            return
        target_type = self._canonical_type(decl.type_annotation or getattr(decl, "resolved_type", None))
        self._collect_runtime_callable_function_names_from_expr(
            decl.initializer,
            names,
            expected_type=target_type,
        )

    def _runtime_callable_assignment_target_type(
        self,
        target: HirExpression,
        current_func: HirFunction | None,
    ) -> HirType | None:
        target_type = getattr(target, "resolved_type", None)
        if target_type is not None:
            return target_type
        if isinstance(target, HirNameRef) and isinstance(target.resolved_def, HirVarDecl):
            return target.resolved_def.type_annotation or getattr(target.resolved_def, "resolved_type", None)
        if isinstance(target, HirNameRef) and current_func is not None:
            for stmt in self._walk_statements(current_func.body):
                if isinstance(stmt, HirVarDecl) and stmt.name == target.name:
                    return stmt.type_annotation or getattr(stmt, "resolved_type", None)
        return None

    def _function_alias_decl_is_runtime_value(
        self,
        decl: HirVarDecl,
        *,
        runtime_callable_names: set[str] | None = None,
    ) -> bool:
        target = getattr(decl, "_function_alias", None)
        if not isinstance(target, HirFunction):
            return False
        if runtime_callable_names is not None and decl.name in runtime_callable_names:
            return True
        if getattr(target, "captured_vars", None):
            return True
        if decl.type_annotation is None and self._function_alias_has_duck_params(target):
            return False
        return decl.type_annotation is not None and isinstance(self._canonical_type(decl.type_annotation), HirFuncType)

    def _function_alias_has_duck_params(self, target: HirFunction) -> bool:
        return any(
            param.type_annotation is None
            for param in target.params
            if not param.is_args and not param.is_kwargs
        )

    def _collect_runtime_callable_function_names_from_expr(
        self,
        expr: HirExpression,
        names: set[str],
        *,
        expected_type: HirType | None = None,
    ) -> None:
        expected_type = self._canonical_type(expected_type)
        callable_context = isinstance(expected_type, HirFuncType)
        if callable_context:
            target = getattr(expr, "_function_value_target", None)
            if not isinstance(target, HirFunction) and isinstance(expr, HirNameRef):
                if isinstance(expr.resolved_def, HirFunction):
                    target = expr.resolved_def
                elif isinstance(expr.resolved_def, HirVarDecl):
                    target = getattr(expr.resolved_def, "_function_alias", None)
            if isinstance(target, HirFunction):
                names.add(self._lowered_function_name(target))
        expr_type = self._canonical_type(getattr(expr, "resolved_type", None))
        if expected_type is None:
            expected_type = expr_type
        if isinstance(expr, HirListLiteral):
            element_expected = expected_type.inner if isinstance(expected_type, (HirListType, HirSetType)) else None
            for element in expr.elements:
                self._collect_runtime_callable_function_names_from_expr(
                    element,
                    names,
                    expected_type=element_expected,
                )
            return
        if isinstance(expr, HirTupleLiteral):
            expected_elements = expected_type.elements if isinstance(expected_type, HirTupleType) else []
            for index, element in enumerate(expr.elements):
                self._collect_runtime_callable_function_names_from_expr(
                    element,
                    names,
                    expected_type=expected_elements[index] if index < len(expected_elements) else None,
                )
            return
        if isinstance(expr, HirSetLiteral):
            element_expected = expected_type.inner if isinstance(expected_type, HirSetType) else None
            for element in expr.elements:
                self._collect_runtime_callable_function_names_from_expr(
                    element,
                    names,
                    expected_type=element_expected,
                )
            return
        if isinstance(expr, HirDictLiteral):
            key_expected = expected_type.key if isinstance(expected_type, HirDictType) else None
            value_expected = expected_type.value if isinstance(expected_type, HirDictType) else None
            for key, value in expr.entries:
                self._collect_runtime_callable_function_names_from_expr(key, names, expected_type=key_expected)
                self._collect_runtime_callable_function_names_from_expr(
                    value,
                    names,
                    expected_type=value_expected,
                )
            return
        if isinstance(expr, HirCall):
            self._collect_runtime_callable_function_names_from_call(expr, names)
        if callable_context:
            return
        for node in self._walk_expressions(expr):
            if node is expr:
                continue
            self._collect_runtime_callable_function_names_from_expr(node, names)

    def _collect_runtime_callable_function_names_from_call(self, expr: HirCall, names: set[str]) -> None:
        resolved = self._call_target_function(expr)
        if not isinstance(resolved, HirFunction):
            return
        params = [
            param for param in getattr(resolved, "params", [])
            if not getattr(param, "is_args", False) and not getattr(param, "is_kwargs", False)
        ]
        receiver_offset = 1 if params and getattr(params[0], "name", None) == "self" and len(params) == len(expr.args) + 1 else 0
        supplied_param_indices: set[int] = set()
        for index, arg in enumerate(expr.args):
            param_index = index + receiver_offset
            supplied_param_indices.add(param_index)
            expected = params[param_index].type_annotation if param_index < len(params) else None
            self._collect_runtime_callable_function_names_from_expr(arg, names, expected_type=expected)
        kwargs = expr.kwargs or {}
        for name, arg in kwargs.items():
            expected = next(
                (
                    param.type_annotation or getattr(param, "resolved_type", None)
                    for param in params
                    if param.name == name
                ),
                None,
            )
            self._collect_runtime_callable_function_names_from_expr(arg, names, expected_type=expected)
        for param_index, param in enumerate(params):
            if param_index in supplied_param_indices or param.name in kwargs:
                continue
            if param.default is None:
                continue
            expected = param.type_annotation or getattr(param, "resolved_type", None)
            self._collect_runtime_callable_function_names_from_expr(
                param.default,
                names,
                expected_type=expected,
            )

    def _close_exception_abi_call_graph(
        self,
        names: set[str],
        functions: list[HirFunction],
        roots: set[str],
    ) -> None:
        changed = True
        while changed:
            changed = False
            for func in functions:
                caller_name = self._lowered_function_name(func)
                if caller_name not in roots:
                    continue
                for callee in self._direct_called_functions(func):
                    callee_name = self._lowered_function_name(callee)
                    if callee_name in names or not self._explicit_caller_should_absorb_callee_abi(callee):
                        continue
                    names.add(callee_name)
                    roots.add(callee_name)
                    changed = True

    def _explicit_caller_should_absorb_callee_abi(self, func: HirFunction | None) -> bool:
        if func is None:
            return False
        if func.name == "main":
            return False
        if not function_uses_exception_abi(func):
            return False
        if (
            self._function_exception_lowering_mode(func) == ExceptionLoweringMode.ZERO_COST
            and not self._function_may_unwind_in_zero_cost_context(func)
        ):
            return False
        return True

    def _call_site_should_use_explicit_exception_abi(
        self,
        func: HirFunction | None,
        lowered_name: str,
    ) -> bool:
        if lowered_name in getattr(self, "_exception_abi_function_names", set()):
            return True
        if func is None:
            return False
        if func.name == "main":
            return False
        if self._function_exception_lowering_mode(func) == ExceptionLoweringMode.ZERO_COST:
            return False
        if getattr(func, "_owner_class_name", None):
            return method_uses_exception_abi(func)
        if func.params and func.params[0].name == "self":
            return method_uses_exception_abi(func)
        return function_uses_exception_abi(func)

    def _direct_called_functions(self, func: HirFunction) -> list[HirFunction]:
        called: list[HirFunction] = []
        called_ids: set[int] = set()
        for stmt in self._walk_statements(func.body):
            for expr in self._stmt_expressions(stmt):
                for node in self._walk_expressions(expr):
                    if isinstance(node, HirNewExpr):
                        for ctor in (
                            getattr(node, "resolved_ctor", None),
                            getattr(node, "resolved_elem_ctor", None),
                        ):
                            if isinstance(ctor, HirFunction) and id(ctor) not in called_ids:
                                called_ids.add(id(ctor))
                                called.append(ctor)
                    if not isinstance(node, HirCall):
                        continue
                    resolved = self._call_target_function(node)
                    if isinstance(resolved, HirFunction) and id(resolved) not in called_ids:
                        called_ids.add(id(resolved))
                        called.append(resolved)
        return called

    def _is_varargs_template(self, func: HirFunction) -> bool:
        """Static *args calls are lowered through generated fixed-arity instances."""
        return any(param.is_args for param in func.params)

    def _is_kwargs_template(self, func: HirFunction) -> bool:
        """Static **kwargs calls are lowered through generated fixed-key instances."""
        return any(param.is_kwargs for param in func.params)

    def _is_generic_function_template(self, func: HirFunction) -> bool:
        """Generic function templates are lowered through monomorphized instances."""
        return bool(func.generic_params) and not getattr(func, "_monomorphized", False)

    def _is_union_param_template(self, func: HirFunction) -> bool:
        """Static union-constraint calls are lowered through concrete instances."""
        return (
            getattr(func, "_union_param_template", False)
            and not getattr(func, "_union_param_instance", False)
        )

    def _is_duck_param_template(self, func: HirFunction) -> bool:
        """Unannotated-parameter calls are lowered through concrete instances."""
        return (
            getattr(func, "_duck_param_template", False)
            and not getattr(func, "_duck_param_instance", False)
        )

    def _is_generic_class_template(self, cls: HirClass) -> bool:
        return bool(cls.generic_params) and not getattr(cls, "_generic_class_instance", False)

    def _is_class_member_alias(self, func: HirFunction) -> bool:
        for cls in self._classes.values():
            for member in cls.members:
                if isinstance(member, HirFunction) and member is func:
                    return True
        return False

    def _lower_class(self, cls: HirClass, mir: MirModule):
        """Lower class methods as functions with mangled names."""
        for member in cls.members:
            if isinstance(member, HirFunction):
                if self._is_generic_function_template(member):
                    continue
                if self._is_kwargs_template(member):
                    continue
                if self._is_union_param_template(member):
                    continue
                if self._is_duck_param_template(member):
                    continue
                member.name = f"{cls.name}__{member.name}"
                mir_func = self._lower_method(member, cls)
                mir.functions.append(mir_func)

    def _lower_method(self, func: HirFunction, cls: HirClass) -> MirFunction:
        """Lower a method. First param (self) is a struct pointer with no alloca."""
        prev_exc_state = self._exc_state
        prev_origin_module = self._current_function_origin_module
        self._current_function_origin_module = getattr(func, "_origin_module_name", None)
        self._var_map = {}
        self._cleanup_vars = []
        self._by_ref_capture_names = set()
        mf = MirFunction(name=func.name, return_type=func.return_type)
        mf.is_method = True
        mf.binds_receiver = self._method_binds_receiver(func)
        mf.uses_exception_abi = method_uses_exception_abi(func)
        mf.exception_lowering_mode = self._function_exception_lowering_mode(func)
        self._configure_exception_lowering(mf)
        self._current_func = mf

        entry = mf.new_block("entry")
        mf.entry_block = entry
        self._current_block = entry

        if mf.binds_receiver:
            self._append_method_self_param(func, cls.name)
            user_params = func.params[1:]
        else:
            user_params = func.params
        pending_params = self._append_user_param_vars(user_params)
        self._setup_function_exception_state(mf)
        self._materialize_param_slots(pending_params)
        self._preallocate_implicit_destructure_locals(func)

        field_init_tracking = (
            mf.binds_receiver
            and (func.source_name or func.name) == "__init__"
        )
        if field_init_tracking:
            self._constructor_initialized_fields_stack.append(set())
        try:
            for stmt in func.body:
                if self._current_block.terminator is not None:
                    break
                self._lower_stmt(stmt)
        finally:
            if field_init_tracking:
                self._constructor_initialized_fields_stack.pop()

        if self._current_block.terminator is None:
            self._emit_function_exit_cleanups()

        self._terminate_open_function_block()

        self._exc_state = prev_exc_state
        self._current_function_origin_module = prev_origin_module
        return mf

    def _lower_function(self, func: HirFunction) -> MirFunction:
        prev_grounding = self._grounding
        prev_exc_state = self._exc_state
        prev_origin_module = self._current_function_origin_module
        self._current_function_origin_module = getattr(func, "_origin_module_name", None)
        if func.name.startswith('print__va_'):
            self._grounding = grounding_for_module(func.name)
        self._var_map = {}
        self._cleanup_vars = []
        self._by_ref_capture_names = set()
        mf = MirFunction(name=func.name, return_type=func.return_type)
        mf.uses_exception_abi = function_uses_exception_abi(func)
        mf.exception_lowering_mode = self._function_exception_lowering_mode(func)
        self._configure_exception_lowering(mf)
        self._current_func = mf

        entry = mf.new_block("entry")
        mf.entry_block = entry
        self._current_block = entry
        self._append_capture_params(func)

        pending_params = self._append_user_param_vars(func.params)
        self._setup_function_exception_state(mf)
        self._materialize_param_slots(pending_params)
        self._preallocate_implicit_destructure_locals(func)

        top_level_eh = self._build_zero_cost_main_uncaught_region() if (
            func.name == "main"
            and mf.exception_lowering_mode == ExceptionLoweringMode.ZERO_COST
        ) else None
        if top_level_eh is not None:
            with self._zero_cost_eh_region(top_level_eh):
                self._emit_module_lifecycle_call(MODULE_INIT_FUNCTION_NAME)
                for stmt in func.body:
                    if self._current_block.terminator is not None:
                        break
                    self._lower_stmt(stmt)
        else:
            if func.name == "main":
                self._emit_module_lifecycle_call(MODULE_INIT_FUNCTION_NAME)
            for stmt in func.body:
                if self._current_block.terminator is not None:
                    break
                self._lower_stmt(stmt)

        if self._current_block.terminator is None:
            self._emit_function_exit_cleanups()

        self._terminate_open_function_block()
        self._grounding = prev_grounding
        self._exc_state = prev_exc_state
        self._current_function_origin_module = prev_origin_module
        return mf

    def _build_zero_cost_main_uncaught_region(self) -> MirEHRegion | None:
        if self._current_func is None:
            return None
        landing_block = self._current_func.new_block("main_uncaught_landing")
        trap_block = self._current_func.new_block("main_uncaught_trap")
        landing_pad = MirLandingPad(
            label=landing_block.label,
            cleanup=False,
            catches=[MirCatchClause(type_name=None, type_id=None, target_label=trap_block.label)],
        )
        sequence = build_catch_landing_sequence(
            self._current_func,
            landing_block,
            landing_pad=landing_pad,
            catches=(MirCatchClause(type_name=None, type_id=None, target_label=trap_block.label),),
            unmatched_label=trap_block.label,
            name_prefix="main_uncaught",
        )
        previous_block = self._current_block
        self._current_block = trap_block
        self._emit_exception_payload_dynamic_value_cleanup(sequence.payload, sequence.type_id)
        self._current_block.instructions.append(MirEndCatchInstr())
        self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)
        self._current_block = previous_block
        return MirEHRegion(
            name="main_uncaught",
            landing_pad=landing_pad,
        )

    def _setup_function_exception_state(self, mf: MirFunction) -> None:
        if mf.exception_lowering_mode == ExceptionLoweringMode.ZERO_COST:
            self._exc_state = None
            return
        if uses_explicit_exception_state_abi(mf):
            hidden = hidden_exception_param_vars()
            append_hidden_exception_params(mf.params, hidden)
            self._bind_exception_state_param_slots(hidden)
            return

        self._exc_state = self._alloc_exception_state("entry_exc_state")

    def _configure_exception_lowering(self, mf: MirFunction) -> None:
        if (
            mf.exception_lowering_mode == ExceptionLoweringMode.ZERO_COST
            and getattr(mf, "landing_blocks", None)
        ):
            mf.personality = DEFAULT_EH_PERSONALITY

    def _function_exception_lowering_mode(self, func: HirFunction) -> ExceptionLoweringMode:
        if self._lowered_function_name(func) in getattr(self, "_exception_abi_function_names", set()):
            return DEFAULT_EXCEPTION_LOWERING_MODE
        if (
            getattr(self, "_zero_cost_exceptions_enabled", False)
            and self._function_supports_zero_cost_fast_path(func)
        ):
            return ExceptionLoweringMode.ZERO_COST
        return DEFAULT_EXCEPTION_LOWERING_MODE

    def _module_supports_zero_cost_fast_path(self, hir_module: HirModule) -> bool:
        for decl in hir_module.declarations:
            if getattr(decl, "_builtin_module", None):
                continue
            if isinstance(decl, HirFunction):
                continue
            if isinstance(decl, HirVarDecl):
                continue
            if isinstance(decl, HirClass):
                if self._is_generic_class_template(decl):
                    return False
                continue
            if isinstance(decl, HirProtocol):
                continue
        return self._module_lifecycle_is_zero_cost_main_safe()

    def _class_supports_zero_cost_fast_path(self, cls: HirClass) -> bool:
        if not self._exception_class_matches_builtin_base(cls.name):
            if direct_nominal_base_names(cls):
                return False
            if not self._class_fields_support_zero_cost_fast_path(cls):
                return False
            if getattr(cls, "_method_defs", {}).get("__del__") is not None:
                return False
        for member in getattr(cls, "members", []):
            if isinstance(member, HirFunction) and not self._function_supports_zero_cost_fast_path(member):
                return False
        return True

    def _class_fields_support_zero_cost_fast_path(self, cls: HirClass) -> bool:
        fields = getattr(cls, "_field_types", {}) or getattr(cls, "_direct_field_types", {}) or {}
        return all(self._type_supports_zero_cost_fast_path(field_type) for field_type in fields.values())

    def _exception_class_matches_builtin_base(self, cls_name: str) -> bool:
        seen: set[str] = set()
        stack = [cls_name]
        while stack:
            current_name = stack.pop()
            if current_name in seen:
                continue
            seen.add(current_name)
            current = self._classes.get(current_name)
            if current is None:
                continue
            for base_name in direct_nominal_base_names(current):
                if base_name in BUILTIN_EXCEPTIONS:
                    return exception_matches(base_name, "BaseException")
                stack.append(base_name)
        return False

    def _function_supports_zero_cost_fast_path(self, func: HirFunction) -> bool:
        support_stack = getattr(self, "_zero_cost_support_stack", set())
        if id(func) in support_stack:
            return False
        self._zero_cost_support_stack = support_stack | {id(func)}
        try:
            return self._function_supports_zero_cost_fast_path_uncached(func)
        finally:
            self._zero_cost_support_stack = support_stack

    def _function_supports_zero_cost_fast_path_uncached(self, func: HirFunction) -> bool:
        if getattr(func, "_builtin_module", None):
            return True
        if self._lowered_function_name(func) in getattr(self, "_runtime_vref_method_names", set()):
            return False
        owner_class_name = getattr(func, "_owner_class_name", None)
        if (
            owner_class_name is not None
            and self._method_binds_receiver(func)
            and not self._method_owner_supports_zero_cost_fast_path(func, owner_class_name)
        ):
            return False
        if (
            func.name == "main"
            and self._function_contains_try(func)
            and self._needs_module_lifecycle_functions()
            and not self._module_lifecycle_is_zero_cost_main_safe()
        ):
            return False
        if (
            func.generic_params
            or getattr(func, "captured_vars", None)
            or getattr(func, "captured_by_ref", None)
            or not self._function_decorators_support_zero_cost_fast_path(func)
        ):
            return False
        if any(param.is_args or param.is_kwargs for param in func.params):
            return False
        for param in func.params:
            if not self._type_supports_zero_cost_fast_path(param.type_annotation or getattr(param, "resolved_type", None)):
                return False
        if not self._type_supports_zero_cost_fast_path(func.return_type):
            return False
        visiting: set[int] = set()
        zero_cost_try_raise_ids = self._zero_cost_try_nested_raise_ids(func.body, func, visiting)
        for stmt in self._walk_statements(func.body):
            if (
                self._stmt_uses_iterator_protocol_lowering(stmt)
                and not self._iterator_protocol_stmt_supports_zero_cost_fast_path(stmt)
            ):
                return False
            if isinstance(stmt, HirTry) and not self._try_supports_zero_cost_fast_path(
                stmt,
                current_func=func,
                visiting=visiting,
            ):
                return False
            if (
                isinstance(stmt, HirRaise)
                and id(stmt) not in zero_cost_try_raise_ids
                and not self._raise_supports_zero_cost_fast_path(stmt, visiting=visiting)
            ):
                return False
            if isinstance(stmt, HirFunction):
                return False
            if isinstance(stmt, HirVarDecl):
                if not self._local_var_decl_supports_zero_cost_fast_path(stmt, func):
                    return False
            if self._stmt_uses_dynamic_exception_abi_call(stmt):
                return False
            if self._stmt_calls_explicit_exception_abi_function(stmt, func):
                return False
        return True

    def _function_decorators_support_zero_cost_fast_path(self, func: HirFunction) -> bool:
        calls = getattr(func, "decorator_calls", None) or []
        names = set(getattr(func, "decorators", None) or [])
        if not calls and not names:
            return True
        if getattr(func, "_owner_class_name", None) or (func.params and func.params[0].name == "self"):
            return self._method_decorators_support_zero_cost_fast_path(func)
        if calls:
            return all(decorators_mark_overload([decorator]) for decorator in calls)
        return names <= {"overload"}

    def _method_decorators_support_zero_cost_fast_path(self, func: HirFunction) -> bool:
        calls = getattr(func, "decorator_calls", None) or []
        names = set(getattr(func, "decorators", None) or [])
        if calls:
            return all(
                decorators_mark_const_method([decorator])
                or decorators_mark_staticmethod([decorator])
                or decorators_mark_overload([decorator])
                for decorator in calls
            )
        return names <= {"const", "staticmethod", "overload"}

    def _class_methods_support_zero_cost_fast_path(self, class_name: str) -> bool:
        cls = getattr(self, "_classes", {}).get(class_name)
        if cls is None:
            return False
        if self._exception_class_matches_builtin_base(class_name):
            return True
        if not self._class_fields_support_zero_cost_fast_path(cls):
            return False
        return True

    def _method_owner_supports_zero_cost_fast_path(self, func: HirFunction, class_name: str) -> bool:
        if self._class_methods_support_zero_cost_fast_path(class_name):
            return True
        cls = getattr(self, "_classes", {}).get(class_name)
        if cls is None:
            return False
        if self._exception_class_matches_builtin_base(class_name):
            return True
        if func.name == "__del__":
            return False
        return True

    def _zero_cost_try_nested_raise_ids(
        self,
        body,
        current_func: HirFunction,
        visiting: set[int],
    ) -> set[int]:
        raise_ids: set[int] = set()
        for stmt in self._walk_statements(body):
            if not isinstance(stmt, HirTry) or not self._try_supports_zero_cost_fast_path(
                stmt,
                current_func=current_func,
                visiting=visiting,
            ):
                continue
            for nested in self._walk_statements(stmt.body):
                if isinstance(nested, HirRaise):
                    raise_ids.add(id(nested))
            for _, _, except_body in stmt.except_clauses:
                for nested in self._walk_statements(except_body):
                    if isinstance(nested, HirRaise):
                        raise_ids.add(id(nested))
        return raise_ids

    def _stmt_uses_iterator_protocol_lowering(self, stmt) -> bool:
        return (
            isinstance(stmt, HirFor)
            and getattr(stmt, "_iterator_iter_func", None) is not None
            and getattr(stmt, "_iterator_next_func", None) is not None
        )

    def _iterator_protocol_stmt_supports_zero_cost_fast_path(self, stmt) -> bool:
        iter_method = getattr(stmt, "_iterator_iter_func", None)
        next_method = getattr(stmt, "_iterator_next_func", None)
        if not isinstance(iter_method, HirFunction) or not isinstance(next_method, HirFunction):
            return False
        if not self._function_supports_zero_cost_fast_path(iter_method):
            return False
        if not self._function_supports_zero_cost_fast_path(next_method):
            return False
        return True

    def _local_var_decl_supports_zero_cost_fast_path(self, stmt: HirVarDecl, current_func: HirFunction) -> bool:
        typ = stmt.type_annotation or stmt.resolved_type
        if self._type_supports_zero_cost_fast_path(typ):
            return True
        typ = self._canonical_type(typ)
        if not isinstance(typ, (HirListType, HirDictType, HirSetType)):
            return False
        if self._type_contains_explicit_dynamic_exception_abi(typ):
            return False
        return self._function_allows_owned_runtime_container_fast_path(current_func)

    def _function_allows_owned_runtime_container_fast_path(self, func: HirFunction) -> bool:
        return self._function_allows_owned_runtime_container_fast_path_closure(func, set())

    def _function_allows_owned_runtime_container_fast_path_closure(
        self,
        func: HirFunction,
        visiting: set[int],
    ) -> bool:
        if id(func) in visiting:
            return True
        visiting.add(id(func))
        try:
            return self._function_allows_owned_runtime_container_fast_path_body(func, visiting)
        finally:
            visiting.remove(id(func))

    def _function_allows_owned_runtime_container_fast_path_body(
        self,
        func: HirFunction,
        visiting: set[int],
    ) -> bool:
        if not self._function_signature_supports_no_unwind_container_fast_path(func):
            return False
        for stmt in self._walk_statements(func.body):
            if isinstance(stmt, (HirTry, HirRaise)):
                return False
            if isinstance(stmt, HirVarDecl):
                typ = stmt.type_annotation or stmt.resolved_type
                canonical_type = self._canonical_type(typ)
                if (
                    isinstance(canonical_type, (HirListType, HirDictType, HirSetType))
                    and self._type_contains_explicit_dynamic_exception_abi(canonical_type)
                ):
                    return False
                if (
                    not isinstance(canonical_type, (HirListType, HirDictType, HirSetType))
                    and not self._type_supports_zero_cost_fast_path(typ)
                ):
                    return False
            for expr in self._stmt_expressions(stmt):
                if self._expr_uses_dynamic_exception_abi_call(expr):
                    return False
                for node in self._walk_expressions(expr):
                    if isinstance(node, HirNewExpr):
                        elem_ctor = getattr(node, "resolved_elem_ctor", None)
                        if (
                            isinstance(elem_ctor, HirFunction)
                            and elem_ctor is not func
                            and not self._function_allows_owned_runtime_container_fast_path_closure(elem_ctor, visiting)
                        ):
                            return False
                    if isinstance(node, HirCall):
                        resolved = self._call_target_function(node)
                        if (
                            isinstance(resolved, HirFunction)
                            and resolved is not func
                            and not self._function_allows_owned_runtime_container_fast_path_closure(resolved, visiting)
                        ):
                            return False
        return True

    def _function_signature_supports_no_unwind_container_fast_path(self, func: HirFunction) -> bool:
        if getattr(func, "_builtin_module", None):
            return True
        if self._lowered_function_name(func) in getattr(self, "_runtime_vref_method_names", set()):
            return False
        owner_class_name = getattr(func, "_owner_class_name", None)
        if (
            owner_class_name is not None
            and self._method_binds_receiver(func)
            and not self._method_owner_supports_zero_cost_fast_path(func, owner_class_name)
        ):
            return False
        if (
            func.generic_params
            or getattr(func, "captured_vars", None)
            or getattr(func, "captured_by_ref", None)
            or not self._function_decorators_support_zero_cost_fast_path(func)
        ):
            return False
        if any(param.is_args or param.is_kwargs for param in func.params):
            return False
        for param in func.params:
            if not self._type_supports_zero_cost_fast_path(param.type_annotation or getattr(param, "resolved_type", None)):
                return False
        return self._type_supports_zero_cost_fast_path(func.return_type)

    def _stmt_calls_explicit_exception_abi_function(self, stmt, current_func: HirFunction) -> bool:
        for expr in self._stmt_expressions(stmt):
            if self._expr_calls_explicit_exception_abi_function(expr, current_func):
                return True
        return False

    def _stmt_uses_vref_dynamic_method_call(self, stmt) -> bool:
        for expr in self._stmt_expressions(stmt):
            if self._expr_uses_vref_dynamic_method_call(expr):
                return True
        return False

    def _stmt_uses_dynamic_exception_abi_call(self, stmt) -> bool:
        for expr in self._stmt_expressions(stmt):
            if self._expr_uses_dynamic_exception_abi_call(expr):
                return True
        return False

    def _expr_uses_dynamic_exception_abi_call(self, expr: HirExpression) -> bool:
        return (
            self._expr_uses_vref_dynamic_method_call(expr)
            or self._expr_uses_runtime_callable_call(expr)
        )

    def _expr_uses_vref_dynamic_method_call(self, expr: HirExpression) -> bool:
        for node in self._walk_expressions(expr):
            if not isinstance(node, HirCall):
                continue
            callee = getattr(node, "callee", None)
            if not isinstance(callee, HirAttr):
                continue
            receiver_type = self._canonical_type(getattr(callee.obj, "resolved_type", None))
            if isinstance(receiver_type, HirVrefType):
                return True
        return False

    def _expr_uses_runtime_callable_call(self, expr: HirExpression) -> bool:
        for node in self._walk_expressions(expr):
            if not isinstance(node, HirCall):
                continue
            if isinstance(self._call_target_function(node), HirFunction):
                continue
            callee = getattr(node, "callee", None)
            callee_type = self._canonical_type(getattr(callee, "resolved_type", None))
            if isinstance(callee_type, HirFuncType):
                return True
        return False

    def _expr_calls_explicit_exception_abi_function(self, expr, current_func: HirFunction) -> bool:
        for node in self._walk_expressions(expr):
            if isinstance(node, HirNewExpr):
                elem_ctor = getattr(node, "resolved_elem_ctor", None)
                if (
                    isinstance(elem_ctor, HirFunction)
                    and function_uses_exception_abi(elem_ctor)
                    and not self._function_supports_zero_cost_fast_path(elem_ctor)
                ):
                    return True
            if not isinstance(node, HirCall):
                continue
            resolved = self._call_target_function(node)
            if not isinstance(resolved, HirFunction) or resolved is current_func:
                continue
            if not function_uses_exception_abi(resolved):
                continue
            if self._function_supports_zero_cost_fast_path(resolved):
                continue
            return True
        return False

    def _stmt_expressions(self, stmt) -> list[HirExpression]:
        result: list[HirExpression] = []
        for name in (
            "initializer",
            "value",
            "expr",
            "target",
            "cond",
            "iterable",
            "subject",
        ):
            value = getattr(stmt, name, None)
            if isinstance(value, HirExpression):
                result.append(value)
        if isinstance(stmt, HirIf):
            for cond, _ in stmt.elif_clauses:
                result.append(cond)
        if isinstance(stmt, HirMatch):
            for case in stmt.cases:
                if isinstance(case.pattern_expr, HirExpression):
                    result.append(case.pattern_expr)
                if isinstance(case.guard, HirExpression):
                    result.append(case.guard)
        return result

    def _walk_expressions(self, expr):
        stack = [expr]
        seen: set[int] = set()
        while stack:
            node = stack.pop()
            if not isinstance(node, HirExpression) or id(node) in seen:
                continue
            seen.add(id(node))
            yield node
            if not is_dataclass(node):
                continue
            for field in fields(node):
                if field.name in {"resolved_def", "resolved_func", "resolved_class", "scope"}:
                    continue
                value = getattr(node, field.name, None)
                if isinstance(value, HirExpression):
                    stack.append(value)
                elif isinstance(value, list):
                    stack.extend(item for item in value if isinstance(item, HirExpression))
                elif isinstance(value, dict):
                    stack.extend(item for item in value.values() if isinstance(item, HirExpression))
                elif isinstance(value, tuple):
                    stack.extend(item for item in value if isinstance(item, HirExpression))

    def _type_supports_zero_cost_fast_path(
        self,
        typ: HirType | None,
        *,
        allow_top_level_dynamic_data: bool = True,
    ) -> bool:
        typ = self._canonical_type(typ)
        if typ is None:
            return True
        if isinstance(typ, HirPrimitiveType):
            return True
        if isinstance(typ, HirUrefType):
            return True
        if isinstance(typ, HirFuncType):
            # A callable value can be passed through a clean zero-cost function
            # as top-level data. Actual runtime callable calls remain blocked by
            # the statement scanner until indirect invoke support exists.
            return allow_top_level_dynamic_data
        if isinstance(typ, HirVrefType):
            # A vref value can be passed through a clean zero-cost function as
            # data. Actual dynamic vref calls remain blocked by the statement
            # scanner until indirect invoke support exists.
            return allow_top_level_dynamic_data
        if isinstance(typ, HirUnresolvedType):
            if typ.name == "slice":
                return True
            if self._is_array_iterator_type(typ):
                return self._type_supports_zero_cost_fast_path(self._array_iterator_value_type(typ))
            if self._is_tuple_iterator_type(typ):
                return self._type_supports_zero_cost_fast_path(self._tuple_iterator_value_type(typ))
            if typ.name in getattr(self, "_classes", {}):
                return self._class_supports_zero_cost_fast_path(self._classes[typ.name])
            return typ.name in {
                "int8",
                "int16",
                "int32",
                "int64",
                "uint8",
                "uint16",
                "uint32",
                "uint64",
                "float32",
                "float64",
                "bool",
                "str",
                "None",
                "NoneType",
                "ExceptionRecord",
            }
        if isinstance(typ, HirTypeObjectType):
            # Runtime type objects are lowered as stable type ids (i64). They do
            # not own class storage and should not inherit class-value cleanup or
            # dynamic-dispatch ABI restrictions from their inner type.
            return True
        if isinstance(typ, HirConstType):
            return self._type_supports_zero_cost_fast_path(
                typ.inner,
                allow_top_level_dynamic_data=allow_top_level_dynamic_data,
            )
        if isinstance(typ, (HirRefType, HirCrefType)):
            inner = self._canonical_type(typ.inner)
            if isinstance(inner, HirUnresolvedType) and inner.name in getattr(self, "_classes", {}):
                return self._class_ref_supports_zero_cost_fast_path(self._classes[inner.name])
            return not self._type_contains_explicit_dynamic_exception_abi(typ.inner)
        if isinstance(typ, HirArrayType):
            return self._type_supports_zero_cost_fast_path(
                typ.inner,
                allow_top_level_dynamic_data=False,
            )
        if isinstance(typ, (HirListType, HirDictType, HirSetType)):
            # Runtime containers own heap-backed handles and still rely on
            # explicit-state cleanup paths while their unwind cleanup model is
            # being migrated.
            return False
        if isinstance(typ, HirTupleType):
            return all(
                self._type_supports_zero_cost_fast_path(
                    element,
                    allow_top_level_dynamic_data=False,
                )
                for element in typ.elements
            )
        if isinstance(typ, HirVariantType):
            return all(self._variant_member_supports_zero_cost_fast_path(member) for member in typ.members)
        return False

    def _variant_member_supports_zero_cost_fast_path(self, typ: HirType) -> bool:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirUnresolvedType) and typ.name in getattr(self, "_classes", {}):
            return self._class_supports_zero_cost_fast_path(self._classes[typ.name])
        return self._type_supports_zero_cost_fast_path(
            typ,
            allow_top_level_dynamic_data=False,
        )

    def _class_ref_supports_zero_cost_fast_path(self, cls: HirClass) -> bool:
        if self._exception_class_matches_builtin_base(cls.name):
            return True
        return True

    def _type_contains_explicit_dynamic_exception_abi(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        if typ is None:
            return False
        if isinstance(typ, (HirFuncType, HirVrefType)):
            return True
        if isinstance(typ, HirUrefType):
            return False
        if isinstance(typ, HirTypeObjectType):
            return False
        if isinstance(typ, HirConstType):
            return self._type_contains_explicit_dynamic_exception_abi(typ.inner)
        if isinstance(typ, (HirRefType, HirCrefType)):
            return self._type_contains_explicit_dynamic_exception_abi(typ.inner)
        if isinstance(typ, HirArrayType):
            return self._type_contains_explicit_dynamic_exception_abi(typ.inner)
        if isinstance(typ, HirListType):
            return self._type_contains_explicit_dynamic_exception_abi(typ.inner)
        if isinstance(typ, HirDictType):
            return (
                self._type_contains_explicit_dynamic_exception_abi(typ.key)
                or self._type_contains_explicit_dynamic_exception_abi(typ.value)
            )
        if isinstance(typ, HirSetType):
            return self._type_contains_explicit_dynamic_exception_abi(typ.inner)
        if isinstance(typ, HirTupleType):
            return any(self._type_contains_explicit_dynamic_exception_abi(element) for element in typ.elements)
        if isinstance(typ, (HirVariantType, HirUnionType)):
            return any(self._type_contains_explicit_dynamic_exception_abi(member) for member in typ.members)
        if isinstance(typ, HirUnresolvedType):
            if self._is_array_iterator_type(typ):
                return self._type_contains_explicit_dynamic_exception_abi(self._array_iterator_value_type(typ))
            if self._is_tuple_iterator_type(typ):
                return self._type_contains_explicit_dynamic_exception_abi(self._tuple_iterator_value_type(typ))
        if isinstance(typ, HirUnresolvedType) and typ.name in getattr(self, "_classes", {}):
            fields = (
                getattr(self._classes[typ.name], "_field_types", {})
                or getattr(self._classes[typ.name], "_direct_field_types", {})
                or {}
            )
            return any(self._type_contains_explicit_dynamic_exception_abi(field_type) for field_type in fields.values())
        return False

    def _function_contains_try(self, func: HirFunction) -> bool:
        return any(isinstance(stmt, HirTry) for stmt in self._walk_statements(func.body))

    def _module_lifecycle_is_zero_cost_main_safe(self) -> bool:
        for decl in getattr(self, "_module_global_decls", []):
            if not self._module_global_is_zero_cost_main_safe(decl):
                return False
        return True

    def _module_global_is_zero_cost_main_safe(self, decl: HirVarDecl) -> bool:
        if getattr(decl, "name", None) == "__name__":
            return True
        typ = decl.resolved_type or decl.type_annotation
        class_name = self._class_name_from_type(typ)
        if class_name is not None:
            return self._module_global_class_initializer_is_zero_cost_safe(decl, class_name)
        if self._type_needs_cleanup(typ):
            return False
        initializer = getattr(decl, "initializer", None)
        if initializer is None:
            return True
        return self._module_global_initializer_is_zero_cost_safe(initializer)

    def _module_global_initializer_is_zero_cost_safe(self, initializer: HirExpression) -> bool:
        for node in self._walk_expressions(initializer):
            if self._expr_uses_dynamic_exception_abi_call(node):
                return False
            if not isinstance(node, HirCall):
                continue
            resolved = self._call_target_function(node)
            if not isinstance(resolved, HirFunction):
                return False
            if function_uses_exception_abi(resolved) and not self._function_supports_zero_cost_fast_path(resolved):
                return False
        return True

    def _call_target_function(self, expr: HirCall) -> HirFunction | None:
        resolved = getattr(expr, "resolved_func", None)
        if isinstance(resolved, HirFunction):
            return resolved
        resolved = getattr(expr, "resolved_ctor", None)
        if isinstance(resolved, HirFunction):
            return resolved
        if isinstance(getattr(expr, "callee", None), HirNameRef):
            resolved = getattr(expr.callee, "resolved_def", None)
            if isinstance(resolved, HirFunction):
                return resolved
        return None

    def _module_global_class_initializer_is_zero_cost_safe(self, decl: HirVarDecl, class_name: str) -> bool:
        cls = self._classes.get(class_name)
        if cls is None or not self._module_global_class_supports_zero_cost_lifecycle(cls):
            return False
        initializer = getattr(decl, "initializer", None)
        if initializer is None:
            return True
        assign_func = getattr(decl, "_assign_func", None)
        if isinstance(assign_func, HirFunction):
            if not self._function_supports_zero_cost_fast_path(assign_func):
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
        if ctor is not None and not self._function_supports_zero_cost_fast_path(ctor):
            return False
        return self._module_global_initializer_is_zero_cost_safe(initializer)

    def _module_global_class_supports_zero_cost_lifecycle(self, cls: HirClass) -> bool:
        if self._is_generic_class_template(cls):
            return False
        if not self._exception_class_matches_builtin_base(cls.name):
            if direct_nominal_base_names(cls):
                return False
            if not self._class_fields_support_zero_cost_fast_path(cls):
                return False
        for member in getattr(cls, "members", []):
            if not isinstance(member, HirFunction):
                continue
            if member.name == "__del__":
                continue
            if not self._function_supports_zero_cost_fast_path(member):
                return False
        return True

    def _try_supports_zero_cost_fast_path(self, stmt: HirTry) -> bool:
        return False

    def _bind_exception_state_param_slots(self, hidden: HiddenExceptionStateParam) -> None:
        self._bind_exception_state_field_slots(hidden.param, hidden.slots)
        self._exc_state = hidden.slots

    def _alloc_exception_state(self, name: str) -> ExceptionStateSlots:
        state_var = MirVar(name=f"%{name}", type=exception_state_value_type())
        self._current_func.locals.append(state_var)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=state_var))
        slots = exception_state_slots(name, abi_arg=state_var)
        self._bind_exception_state_field_slots(state_var, slots)
        self._store_inactive_exception_state(
            slots,
            flag_name=f"{name}_off",
            type_name=f"{name}_type_none",
            message_name=f"{name}_message_empty",
        )
        return slots

    def _store_null_payload(self, payload_slot: MirVar) -> None:
        null_payload = self._current_func.new_var("exc_payload_null")
        null_payload.type = HirUrefType()
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ZERO, dest=null_payload))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=null_payload),
            rhs=MirOperand(kind="var", value=payload_slot),
        ))

    def _bind_exception_state_field_slots(self, state_addr: MirVar, slots: ExceptionStateSlots) -> None:
        slot_by_name = slots.as_meta()
        for field in EXCEPTION_STATE_FIELDS:
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.GEP,
                dest=slot_by_name[field.name],
                lhs=MirOperand(kind="var", value=state_addr),
                rhs=MirOperand(kind="const", value=field.index),
            ))
        self._bind_exception_object_field_slots(slots.object, slots)

    def _bind_exception_object_field_slots(self, object_addr: MirVar, slots) -> None:
        slot_by_name = slots.as_meta()
        for field in EXCEPTION_OBJECT_FIELDS:
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.GEP,
                dest=slot_by_name[field.name],
                lhs=MirOperand(kind="var", value=object_addr),
                rhs=MirOperand(kind="const", value=field.index),
            ))

    def _patch_exception_abi_calls(self, mir: MirModule) -> None:
        patch_exception_abi_calls(mir.functions)

    def _lower_nested_function(self, func: HirFunction):
        """Lower a nested function with captured variables."""
        saved_block = self._current_block
        saved_var_map = self._var_map.copy()
        saved_func = self._current_func
        saved_origin_module = self._current_function_origin_module
        saved_by_ref_capture_names = set(getattr(self, "_by_ref_capture_names", set()))
        original_name = func.name

        lowered_name = self._nested_function_names.get(id(func))
        if lowered_name is None:
            owner_name = saved_func.name if saved_func is not None else "module"
            lowered_name = f"{owner_name}__local_{original_name}_{self._nested_function_counter}"
            self._nested_function_counter += 1
            self._nested_function_names[id(func)] = lowered_name

        func.name = lowered_name
        mir_func = self._lower_function(func)
        func.name = original_name
        self._nested_functions.append(mir_func)

        self._current_block = saved_block
        self._var_map = saved_var_map
        self._current_func = saved_func
        self._current_function_origin_module = saved_origin_module
        self._by_ref_capture_names = saved_by_ref_capture_names

    def _emit_function_exit_cleanups(self) -> None:
        self._emit_pending_destructors()
        if self._current_func is not None and self._current_func.name == "main":
            self._emit_module_lifecycle_call(MODULE_FINI_FUNCTION_NAME)

    def _needs_module_lifecycle_functions(self) -> bool:
        return bool(getattr(self, "_module_global_decls", []))

    def _emit_module_lifecycle_call(self, name: str) -> None:
        if not self._needs_module_lifecycle_functions():
            return
        if self._uses_zero_cost_exceptions() and self._active_zero_cost_unwind_label() is not None:
            self._emit_call_or_invoke(
                callee=MirOperand(kind="const", value=name),
                args=[],
                dest=None,
                return_type=None,
            )
            return
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALL,
            lhs=MirOperand(kind="const", value=name),
            rhs=MirOperand(kind="const", value=[]),
        ))

    def _lower_module_init_function(self) -> MirFunction:
        mf = self._begin_internal_module_function(MODULE_INIT_FUNCTION_NAME)
        self._emit_module_global_initializers()
        self._terminate_open_function_block()
        self._end_internal_module_function()
        return mf

    def _lower_module_fini_function(self) -> MirFunction:
        mf = self._begin_internal_module_function(MODULE_FINI_FUNCTION_NAME)
        self._emit_module_global_finalizers()
        self._terminate_open_function_block()
        self._end_internal_module_function()
        return mf

    def _begin_internal_module_function(self, name: str) -> MirFunction:
        self._saved_internal_module_state = (
            self._current_func,
            self._current_block,
            self._var_map,
            self._cleanup_vars,
            self._by_ref_capture_names,
            self._exc_state,
            self._current_function_origin_module,
        )
        self._var_map = {}
        self._cleanup_vars = []
        self._by_ref_capture_names = set()
        self._current_function_origin_module = None
        exception_lowering_mode = self._internal_module_function_exception_lowering_mode(name)
        mf = MirFunction(
            name=name,
            return_type=None,
            uses_exception_abi=False,
            exception_lowering_mode=exception_lowering_mode,
        )
        self._configure_exception_lowering(mf)
        self._current_func = mf
        entry = mf.new_block("entry")
        mf.entry_block = entry
        self._current_block = entry
        self._setup_function_exception_state(mf)
        return mf

    def _internal_module_function_exception_lowering_mode(self, name: str) -> ExceptionLoweringMode:
        if not getattr(self, "_zero_cost_exceptions_enabled", False):
            return DEFAULT_EXCEPTION_LOWERING_MODE
        if name not in {MODULE_INIT_FUNCTION_NAME, MODULE_FINI_FUNCTION_NAME}:
            return DEFAULT_EXCEPTION_LOWERING_MODE
        if not self._module_lifecycle_is_zero_cost_main_safe():
            return DEFAULT_EXCEPTION_LOWERING_MODE
        return ExceptionLoweringMode.ZERO_COST

    def _end_internal_module_function(self) -> None:
        (
            self._current_func,
            self._current_block,
            self._var_map,
            self._cleanup_vars,
            self._by_ref_capture_names,
            self._exc_state,
            self._current_function_origin_module,
        ) = self._saved_internal_module_state
        self._saved_internal_module_state = None

    def _terminate_open_function_block(self) -> None:
        if self._current_block is None or self._current_block.terminator is not None:
            return
        if (
            self._current_func is None
            or self._current_func.return_type is None
            or self._is_none_type(self._current_func.return_type)
        ):
            self._current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)
            return
        default_value = self._zero_value(self._current_func, self._current_func.return_type)
        self._current_block.terminator = MirInstr(
            opcode=Opcode.RET,
            lhs=MirOperand(kind="var", value=default_value),
        )

    def _append_capture_params(self, func: HirFunction) -> None:
        by_ref_ids = {id(captured) for captured in getattr(func, "captured_by_ref", [])}
        for captured in getattr(func, "captured_vars", []):
            if any(param.name == captured.name for param in func.params):
                continue
            captured_type = captured.type_annotation or captured.resolved_type
            if id(captured) in by_ref_ids:
                captured_type = HirRefType(inner=captured_type)
            param = HirParam(name=captured.name, type_annotation=captured_type)
            if id(captured) in by_ref_ids:
                param._captured_by_ref = True
            else:
                param._captured_by_value = True
            func.params.append(param)

    def _preallocate_implicit_destructure_locals(self, func: HirFunction) -> None:
        for stmt in self._walk_statements(func.body):
            if not isinstance(stmt, HirAssign) or not isinstance(stmt.target, HirTupleLiteral):
                continue
            for target in stmt.target.elements:
                if not isinstance(target, HirNameRef) or target.name in self._var_map:
                    continue
                resolved = getattr(target, "resolved_def", None)
                if not isinstance(resolved, HirVarDecl) or not getattr(resolved, "_implicit_from_assignment", False):
                    continue
                typ = resolved.resolved_type or resolved.type_annotation
                if typ is None:
                    continue
                alloc_var = MirVar(name=f"%{target.name}_addr", type=typ)
                self._current_func.locals.append(alloc_var)
                self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc_var))
                self._var_map[target.name] = alloc_var

    def _walk_statements(self, body):
        for stmt in body:
            yield stmt
            if isinstance(stmt, HirIf):
                yield from self._walk_statements(stmt.then_body)
                for _, elif_body in stmt.elif_clauses:
                    yield from self._walk_statements(elif_body)
                if stmt.else_body:
                    yield from self._walk_statements(stmt.else_body)
            elif isinstance(stmt, HirMatch):
                for case in stmt.cases:
                    yield from self._walk_statements(case.body)
            elif isinstance(stmt, HirWhile):
                yield from self._walk_statements(stmt.body)
            elif isinstance(stmt, HirFor):
                yield from self._walk_statements(stmt.body)
            elif isinstance(stmt, HirTry):
                yield from self._walk_statements(stmt.body)
                for _, _, except_body in stmt.except_clauses:
                    yield from self._walk_statements(except_body)
                yield from self._walk_statements(stmt.finally_body)

    def _walk_top_level_statements(self, body):
        yield from body

    def _lowered_function_name(self, func: HirFunction) -> str:
        if getattr(func, "_local_function", False):
            return self._nested_function_names.get(id(func), func.name)
        owner = getattr(func, "_owner_class_name", None)
        if owner is not None and not func.name.startswith(f"{owner}__"):
            return f"{owner}__{func.name}"
        return func.name
