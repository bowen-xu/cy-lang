"""Function, class, and variable body resolution helpers."""

import copy
from dataclasses import field

from cyc.hir.decorators import (
    DecoratorSemanticError,
    decorators_mark_const_method,
    decorators_mark_interface,
    decorators_mark_overload,
    decorators_mark_staticmethod,
    validate_decorators,
)
from cyc.hir.class_layout import class_linearization
from cyc.hir.interface_keys import (
    interface_method_call_key,
    interface_method_slot_key,
    interface_type_signature_key,
)
from cyc.hir.nodes import (
    HirArrayType,
    HirAssign,
    HirAssociatedTypeDecl,
    HirAttr,
    HirClass,
    HirConstType,
    HirConstrainedProtocolType,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirFunction,
    HirGenericClassType,
    HirIListType,
    HirListType,
    HirNameRef,
    HirNode,
    HirParam,
    HirProtocol,
    HirRefType,
    HirScope,
    HirSetType,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
    HirVrefType,
)
from cyc.hir.protocol_defaults import protocol_default_function


class BodyNameResolutionMixin:
    """Resolve declaration bodies after module-level bindings are prepared."""

    def _resolve_decl_body(self, node: HirNode):
        if isinstance(node, HirFunction):
            if getattr(node, "_imported_dependency", False):
                return
            if getattr(node, "_lambda_resolved_in_enclosing_scope", False):
                return
            self._resolve_function_body(node)
        elif isinstance(node, HirClass):
            if getattr(node, "_imported_dependency", False):
                return
            self._resolve_class_body(node)
        elif isinstance(node, HirProtocol):
            self._resolve_protocol_body(node)
        elif isinstance(node, HirTypeAlias):
            self._resolve_type_exprs(node.target_type)
        elif isinstance(node, HirVarDecl):
            self._resolve_type_exprs(node.type_annotation)
            if node.initializer:
                self._resolve_expr(node.initializer)
                self._record_function_alias_initializer(node)

    def _resolve_function_body(self, func: HirFunction):
        prev_scope = self._current_scope
        prev_function = self._current_function
        func.scope = HirScope(parent=prev_scope)
        self._current_scope = func.scope
        self._current_function = func

        for param in func.params:
            self._resolve_type_exprs(param.type_annotation)
            if param.default is not None:
                self._resolve_expr(param.default)

        for param in func.params:
            decl = HirVarDecl(name=param.name, type_annotation=param.type_annotation)
            decl.resolved_type = param.type_annotation
            decl._param_decl = param
            param._var_decl = decl
            self._current_scope.define(param.name, decl)
        self._resolve_type_exprs(func.return_type)

        if decorators_mark_overload(getattr(func, "decorator_calls", [])):
            func._is_overload = True

        self._resolve_body_with_outer_read_marker(func.body, set())

        self._collect_captures(func)

        self._current_function = prev_function
        self._current_scope = prev_scope

    def _resolve_class_body(self, cls: HirClass):
        self._validate_class_decorators(cls)
        self._validate_class_interface_overloads(cls)
        prev_scope = self._current_scope
        cls.scope = HirScope(parent=prev_scope)
        self._current_scope = cls.scope

        self._prepare_class_field_initializers(cls)

        for member in cls.members:
            if isinstance(member, HirFunction):
                self._register_function_binding(cls.scope, member, context="class method")
            elif isinstance(member, HirAssociatedTypeDecl):
                self._resolve_type_exprs(member.type_annotation)
            elif isinstance(member, HirVarDecl):
                self._resolve_type_exprs(member.type_annotation)

        for member in cls.members:
            if isinstance(member, HirFunction):
                self._resolve_function_body(member)

        self._current_scope = prev_scope

    def _validate_class_interface_overloads(self, cls: HirClass) -> None:
        inherited_interface_signatures, inherited_returns_by_call = self._inherited_interface_signatures_by_name(cls)
        seen_interface_signatures: dict[str, set[tuple]] = {}
        local_returns_by_call: dict[str, dict[tuple, tuple]] = {}
        for member in cls.members:
            if not isinstance(member, HirFunction):
                continue
            if getattr(member, "_interface_slot_instance", False):
                continue
            if not decorators_mark_interface(getattr(member, "decorator_calls", [])):
                continue
            source_name = member.source_name or member.name
            signature = self._interface_declaration_signature_key(member)
            call_signature = self._interface_declaration_call_signature_key(member)
            return_signature = interface_type_signature_key(member.return_type)
            inherited_return = inherited_returns_by_call.get(source_name, {}).get(call_signature)
            if inherited_return is not None and inherited_return != return_signature:
                raise self._name_error(
                    f"class {cls.name} interface method {source_name} cannot overload by return type only"
                )
            local_returns = local_returns_by_call.setdefault(source_name, {})
            local_return = local_returns.get(call_signature)
            if local_return is not None and local_return != return_signature:
                raise self._name_error(
                    f"class {cls.name} interface method {source_name} cannot overload by return type only"
                )
            if local_return is not None and local_return == return_signature:
                raise self._name_error(
                    f"class {cls.name} interface method {source_name} has duplicate closed ABI signature"
                )
            local_seen = seen_interface_signatures.setdefault(source_name, set())
            inherited_seen = inherited_interface_signatures.get(source_name, set())
            overload_required = source_name in seen_interface_signatures and bool(local_seen)
            overload_required = overload_required or (
                bool(inherited_seen)
                and signature not in inherited_seen
            )
            if overload_required and not decorators_mark_overload(getattr(member, "decorator_calls", [])):
                raise self._name_error(
                    f"class {cls.name} interface method {source_name} overload must be marked @overload"
                )
            local_seen.add(signature)
            local_returns[call_signature] = return_signature

    def _inherited_interface_signatures_by_name(
        self,
        cls: HirClass,
    ) -> tuple[dict[str, set[tuple]], dict[str, dict[tuple, tuple]]]:
        signatures: dict[str, set[tuple]] = {}
        returns_by_call: dict[str, dict[tuple, tuple]] = {}
        for base_type in getattr(cls, "base_types", []) or []:
            base_name = getattr(base_type, "name", None)
            base_cls = getattr(self, "_classes", {}).get(base_name)
            if base_cls is None:
                continue
            self._collect_interface_signatures_by_name(
                base_cls,
                signatures,
                returns_by_call,
                owner_name=cls.name,
                inherited=True,
                seen={cls.name},
            )
        return signatures, returns_by_call

    def _collect_interface_signatures_by_name(
        self,
        cls: HirClass,
        signatures: dict[str, set[tuple]],
        returns_by_call: dict[str, dict[tuple, tuple]],
        *,
        owner_name: str,
        inherited: bool,
        seen: set[str] | None = None,
    ) -> None:
        seen = seen or set()
        if cls.name in seen:
            return
        seen.add(cls.name)
        for base_type in getattr(cls, "base_types", []) or []:
            base_name = getattr(base_type, "name", None)
            base_cls = getattr(self, "_classes", {}).get(base_name)
            if base_cls is not None:
                self._collect_interface_signatures_by_name(
                    base_cls,
                    signatures,
                    returns_by_call,
                    owner_name=owner_name,
                    inherited=inherited,
                    seen=seen,
                )
        for member in getattr(cls, "members", []):
            if not isinstance(member, HirFunction):
                continue
            if getattr(member, "_interface_slot_instance", False):
                continue
            if not decorators_mark_interface(getattr(member, "decorator_calls", [])):
                continue
            source_name = member.source_name or member.name
            signature = self._interface_declaration_signature_key(member)
            call_signature = self._interface_declaration_call_signature_key(member)
            return_signature = interface_type_signature_key(member.return_type)
            previous_return = returns_by_call.setdefault(source_name, {}).get(call_signature)
            if previous_return is not None and previous_return != return_signature:
                qualifier = "inherited " if inherited else ""
                raise self._name_error(
                    f"class {owner_name} {qualifier}interface method {source_name} cannot overload by return type only"
                )
            existing_signatures = signatures.setdefault(source_name, set())
            if (
                inherited
                and existing_signatures
                and signature not in existing_signatures
                and not decorators_mark_overload(getattr(member, "decorator_calls", []))
            ):
                raise self._name_error(
                    f"class {owner_name} inherited interface method {source_name} overload must be marked @overload"
                )
            existing_signatures.add(signature)
            returns_by_call[source_name][call_signature] = return_signature

    def _interface_declaration_signature_key(self, method: HirFunction) -> tuple:
        return interface_method_slot_key(method)

    def _interface_declaration_call_signature_key(self, method: HirFunction) -> tuple:
        return interface_method_call_key(method)

    def _prepare_class_field_initializers(self, cls: HirClass) -> None:
        field_decls = self._class_field_initializer_decls(cls)
        if not field_decls:
            return

        init_methods = [
            member for member in cls.members
            if isinstance(member, HirFunction)
            and (member.source_name or member.name) == "__init__"
        ]
        if not init_methods:
            init_methods = [self._make_synthetic_class_init(cls)]
            cls.members.append(init_methods[0])

        for method in init_methods:
            if getattr(method, "_class_field_initializers_prepared", False):
                continue
            prefix = [
                HirAssign(
                    target=HirAttr(
                        obj=HirNameRef(name="self"),
                        name=field.name,
                    ),
                    value=copy.deepcopy(field.initializer),
                )
                for field in field_decls
            ]
            for stmt in prefix:
                stmt._class_field_initializer = True
            method.body = prefix + method.body
            method._class_field_initializers_prepared = True

    def _make_synthetic_class_init(self, cls: HirClass) -> HirFunction:
        init = HirFunction(
            name="__init__",
            params=[HirParam(name="self")],
            return_type=None,
            body=[],
        )
        init._synthetic_class_init = True
        init._owner_class_name = cls.name
        return init

    def _class_field_initializer_decls(self, cls: HirClass) -> list[HirVarDecl]:
        field_decls: list[HirVarDecl] = []
        for scan_cls in class_linearization(cls, getattr(self, "_classes", {})):
            for member in scan_cls.members:
                if isinstance(member, HirVarDecl) and member.initializer is not None:
                    field_decls.append(member)
        return field_decls

    def _resolve_protocol_body(self, protocol: HirProtocol):
        for associated_type in getattr(protocol, "associated_types", []):
            self._resolve_type_exprs(associated_type.type_annotation)
        for method in protocol.methods:
            method._declaring_protocol_name = protocol.name
            default_func = protocol_default_function(protocol, method)
            if default_func is not None:
                self._resolve_function_body(default_func)

    def _validate_non_module_function(self, func: HirFunction, *, context: str):
        source_name = func.source_name or func.name
        self._validate_function_decorators(func, context=context)
        if context != "local function":
            return
        if decorators_mark_overload(getattr(func, "decorator_calls", [])):
            raise self._name_error(f"@overload function {source_name} must be defined at module or class level")
        if func.generic_params:
            raise self._name_error(f"Generic function {source_name} must be defined at module or class level")
        if func.return_type is None:
            raise self._name_error(f"Local function {source_name} must have an explicit return type")
        for param in func.params:
            if param.type_annotation is None:
                raise self._name_error(f"Local function {source_name} parameter {param.name} must have an explicit type")
        existing = self._current_scope.lookup_local(source_name)
        if isinstance(existing, HirFunction):
            raise self._name_error(f"Local function {source_name} cannot redefine another local function")

    def _validate_class_decorators(self, cls: HirClass) -> None:
        try:
            validate_decorators(
                getattr(cls, "decorator_calls", []),
                target="class",
                display_name=cls.name,
            )
        except DecoratorSemanticError as exc:
            raise self._name_error(str(exc)) from exc

    def _validate_function_decorators(self, func: HirFunction, *, context: str) -> None:
        try:
            validate_decorators(
                getattr(func, "decorator_calls", []),
                target=context,
                display_name=func.source_name or func.name,
            )
        except DecoratorSemanticError as exc:
            raise self._name_error(str(exc)) from exc
        if decorators_mark_interface(getattr(func, "decorator_calls", [])):
            self._validate_interface_function_signature(func, context=context)

    def _validate_interface_function_signature(self, func: HirFunction, *, context: str) -> None:
        source_name = func.source_name or func.name
        if context not in {"module function", "class method"}:
            raise self._name_error(f"@interface decorator is not supported on {context} {source_name}")
        if context == "module function" and getattr(func, "is_ellipsis_body", False):
            raise self._name_error(f"Interface function {source_name} is signature-only and has no implementation")
        if context == "class method" and source_name in {"__init__", "__del__"}:
            raise self._name_error(f"@interface cannot decorate lifecycle method {source_name}")
        if (
            context == "class method"
            and not decorators_mark_staticmethod(getattr(func, "decorator_calls", []))
            and (not func.params or func.params[0].name != "self")
        ):
            raise self._name_error(f"Interface method {source_name} must declare self or be marked @staticmethod")
        if func.generic_params:
            raise self._name_error(f"@interface cannot decorate generic function {source_name}")
        skip_self = (
            context == "class method"
            and not decorators_mark_staticmethod(getattr(func, "decorator_calls", []))
            and bool(func.params)
            and func.params[0].name == "self"
        )
        value_params = func.params[1:] if skip_self else func.params
        label = "Interface method" if context == "class method" else "Interface function"
        closed_member_text = "vtable/static interface members" if context == "class method" else "interface ABI functions"
        for param in value_params:
            if param.is_args or param.is_kwargs:
                raise self._name_error(
                    f"{label} {source_name} cannot use *args or **kwargs; "
                    f"{closed_member_text} require closed ABI signatures"
                )
            if param.type_annotation is None:
                raise self._name_error(
                    f"{label} {source_name} has open parameter {param.name}; "
                    f"{closed_member_text} require closed ABI signatures"
                )
            param.type_annotation = self._close_interface_default_generic_type(param.type_annotation)
            reason = self._interface_open_type_reason(param.type_annotation)
            if reason is not None:
                raise self._name_error(
                    f"{label} {source_name} has open parameter {param.name}: {reason}; "
                    f"{closed_member_text} require closed ABI signatures"
                )
        if func.return_type is None:
            raise self._name_error(
                f"{label} {source_name} has open return type; "
                f"{closed_member_text} require explicit closed return annotations"
            )
        func.return_type = self._close_interface_default_generic_type(func.return_type)
        reason = self._interface_open_type_reason(func.return_type)
        if reason is not None:
            raise self._name_error(
                f"{label} {source_name} has open return type: {reason}; "
                f"{closed_member_text} require closed ABI signatures"
            )

    def _close_interface_default_generic_type(self, typ: HirType | None) -> HirType | None:
        if typ is None:
            return None
        if isinstance(typ, HirUnresolvedType):
            cls = getattr(self, "_classes", {}).get(typ.name)
            if cls is not None and getattr(cls, "generic_params", None):
                if all(getattr(param, "default", None) is not None for param in cls.generic_params):
                    return HirGenericClassType(
                        name=typ.name,
                        type_args=[copy.deepcopy(param.default) for param in cls.generic_params],
                    )
            return typ
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType, HirConstType, HirTypeObjectType)):
            typ.inner = self._close_interface_default_generic_type(typ.inner)
            return typ
        if isinstance(typ, HirFuncType):
            typ.params = [self._close_interface_default_generic_type(param) for param in typ.params]
            typ.return_type = self._close_interface_default_generic_type(typ.return_type)
            return typ
        if isinstance(typ, (HirListType, HirIListType, HirSetType)):
            typ.inner = self._close_interface_default_generic_type(typ.inner)
            return typ
        if isinstance(typ, HirDictType):
            typ.key = self._close_interface_default_generic_type(typ.key)
            typ.value = self._close_interface_default_generic_type(typ.value)
            return typ
        if isinstance(typ, HirTupleType):
            typ.elements = [self._close_interface_default_generic_type(element) for element in typ.elements]
            return typ
        if isinstance(typ, HirArrayType):
            typ.inner = self._close_interface_default_generic_type(typ.inner)
            return typ
        if isinstance(typ, (HirVariantType, HirUnionType)):
            typ.members = [self._close_interface_default_generic_type(member) for member in typ.members]
            return typ
        if isinstance(typ, HirConstrainedProtocolType):
            typ.associated_types = {
                name: self._close_interface_default_generic_type(associated_type)
                for name, associated_type in typ.associated_types.items()
            }
            return typ
        if isinstance(typ, HirGenericClassType):
            typ.type_args = [self._close_interface_default_generic_type(type_arg) for type_arg in typ.type_args]
            return typ
        return typ

    def _interface_open_type_reason(self, typ: HirType | None) -> str | None:
        if typ is None:
            return None
        if isinstance(typ, HirUnionType):
            return "union constraints are not closed ABI types"
        if isinstance(typ, HirUnresolvedType):
            cls = getattr(self, "_classes", {}).get(typ.name)
            if cls is not None and getattr(cls, "generic_params", None):
                missing = [
                    param.name
                    for param in cls.generic_params
                    if getattr(param, "default", None) is None
                ]
                if missing:
                    return f"generic class {typ.name} requires type arguments for closed ABI"
            protocol = getattr(self, "_protocols", {}).get(typ.name)
            if protocol is not None and getattr(protocol, "generic_params", None):
                missing = [
                    param.name
                    for param in protocol.generic_params
                    if getattr(param, "default", None) is None
                ]
                if missing:
                    return f"generic protocol {typ.name} requires type arguments for closed ABI"
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType, HirConstType, HirTypeObjectType)):
            return self._interface_open_type_reason(typ.inner)
        if isinstance(typ, HirFuncType):
            for param in typ.params:
                reason = self._interface_open_type_reason(param)
                if reason is not None:
                    return reason
                reason = self._interface_callable_class_boundary_unsupported_reason(param, position="parameters")
                if reason is not None:
                    return reason
            reason = self._interface_open_type_reason(typ.return_type)
            if reason is not None:
                return reason
            reason = self._interface_callable_class_boundary_unsupported_reason(typ.return_type, position="return types")
            if reason is not None:
                return reason
            return None
        if isinstance(typ, (HirListType, HirIListType, HirSetType)):
            return self._interface_open_type_reason(typ.inner)
        if isinstance(typ, HirDictType):
            return self._interface_open_type_reason(typ.key) or self._interface_open_type_reason(typ.value)
        if isinstance(typ, HirTupleType):
            for element in typ.elements:
                reason = self._interface_open_type_reason(element)
                if reason is not None:
                    return reason
            return None
        if isinstance(typ, HirArrayType):
            return self._interface_open_type_reason(typ.inner)
        if isinstance(typ, HirVariantType):
            for member in typ.members:
                reason = self._interface_open_type_reason(member)
                if reason is not None:
                    return reason
            return None
        if isinstance(typ, HirConstrainedProtocolType):
            for associated_type in typ.associated_types.values():
                reason = self._interface_open_type_reason(associated_type)
                if reason is not None:
                    return reason
            return None
        if isinstance(typ, HirGenericClassType):
            for type_arg in typ.type_args:
                reason = self._interface_open_type_reason(type_arg)
                if reason is not None:
                    return reason
            return None
        return None

    def _interface_callable_class_boundary_unsupported_reason(self, typ: HirType | None, *, position: str) -> str | None:
        if typ is None:
            return None
        if isinstance(typ, HirUnresolvedType):
            if typ.name in getattr(self, "_classes", {}):
                return f"callable by-value class {position} do not have a stable closed interface ABI yet; use vref or variant"
            return None
        if isinstance(typ, HirGenericClassType):
            return f"callable by-value class {position} do not have a stable closed interface ABI yet; use vref or variant"
        if isinstance(typ, (HirRefType, HirCrefType)):
            if self._interface_callable_class_boundary_unsupported_reason(typ.inner, position=position) is not None:
                return f"callable ref/cref class {position} do not have a stable closed interface wrapper ABI yet; use vref or variant"
            return None
        if isinstance(typ, HirConstType):
            return self._interface_callable_class_boundary_unsupported_reason(typ.inner, position=position)
        return None

    def _resolve_var_decl(self, decl: HirVarDecl):
        self._resolve_type_exprs(decl.type_annotation)
        existing = self._current_scope.lookup(decl.name)
        if existing and existing is not decl:
            if self._current_scope.lookup_local(decl.name) is None:
                self._check_implicit_local_write_after_outer_read(decl.name)
            decl._is_redefinition = True
            decl._redefined_target = existing
        else:
            self._current_scope.define(decl.name, decl)
        if decl.initializer:
            self._resolve_expr(decl.initializer)
            self._record_function_alias_initializer(decl)
            self._resolve_lambda_alias_initializer(decl.initializer)
        decl._static_name_resolution_type = self._static_var_decl_type(decl)

    def _static_var_decl_type(self, decl: HirVarDecl) -> HirType | None:
        if decl.type_annotation is not None:
            return decl.type_annotation
        if decl.initializer is not None:
            return self._static_expr_type(decl.initializer)
        return None

    def _record_function_alias_initializer(self, decl: HirVarDecl) -> None:
        if not isinstance(decl.initializer, HirNameRef):
            return
        if isinstance(decl.initializer.resolved_def, HirFunction):
            decl._function_alias = decl.initializer.resolved_def

    def _resolve_lambda_alias_initializer(self, initializer: HirExpression) -> None:
        if not isinstance(initializer, HirNameRef):
            return
        func = initializer.resolved_def
        if not isinstance(func, HirFunction):
            return
        if not getattr(func, "_lambda_function", False):
            return
        if getattr(func, "_lambda_resolved_in_enclosing_scope", False):
            return

        func._lambda_resolved_in_enclosing_scope = True
        func._lambda_enclosing_function = self._current_function
        func._lambda_enclosing_scope = self._current_scope
        self._resolve_function_body(func)
        self._find_outer_refs(func, self._current_function)
