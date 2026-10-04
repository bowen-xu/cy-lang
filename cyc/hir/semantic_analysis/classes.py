"""Class-level HIR type inference helpers."""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, cast, override

from cyc.hir.class_layout import (
    class_init_functions,
    class_linearization,
    is_interface_only_class,
    ordered_class_field_names,
    ordered_class_field_types,
)
from cyc.hir.nodes import (
    HirAssign,
    HirAssociatedTypeDecl,
    HirAttr,
    HirClass,
    HirConstrainedProtocolType,
    HirExpression,
    HirFunction,
    HirNameRef,
    HirParam,
    HirPass,
    HirType,
    HirTypeAlias,
    HirUnresolvedType,
    HirVarDecl,
)
from cyc.hir.type_identity import semantic_types_equal

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.class_host import ClassInferenceHost

    _ClassInferenceHostBase = ClassInferenceHost
else:

    class _ClassInferenceHostBase:
        pass

__all__: list[str] = ["ClassInferenceMixin"]


class ClassInferenceMixin(_ClassInferenceHostBase):
    """Infer class metadata shared by field access and method resolution."""

    @override
    def _infer_class(self, cls: HirClass) -> None:
        """Infer field types from ``__init__`` overloads and record methods."""
        state = self._state
        if cls.generic_params and not cls.is_generic_class_instance:
            self._inferred_classes.add(id(cls))
            return
        if id(cls) in self._inferred_classes:
            return
        if id(cls) in self._inferring_classes:
            return
        self._inferring_classes.add(id(cls))
        self._normalize_class_protocol_impls(cls)
        prev_class = state.current_class
        state.current_class = cls
        fields: dict[str, HirType] = {}
        methods: dict[str, HirFunction] = {}
        functions = [
            member for member in cls.members if isinstance(member, HirFunction)
        ]
        for member in functions:
            methods[member.source_name or member.name] = member

        cls.base_types = [self._resolve_type(base_type) for base_type in cls.base_types]
        cls.base_type = cls.base_types[0] if cls.base_types else None
        base_classes = [
            self._classes[base_type.name]
            for base_type in cls.base_types
            if isinstance(
                base_type,
                (HirConstrainedProtocolType, HirUnresolvedType),
            )
            and base_type.name in self._classes
        ]
        for base_cls in base_classes:
            if id(base_cls) in self._inferring_classes:
                raise self._type_error_cls(
                    f"class inheritance cycle involving {base_cls.name}"
                )
            self._infer_class(base_cls)
        self._validate_hard_protocol_class(cls, base_classes)
        self._check_multiple_base_field_conflicts(cls, base_classes)
        external_field_types = self._existing_external_field_types(cls)

        local_concrete_associated_types = {
            member.name
            for member in cls.members
            if isinstance(member, HirAssociatedTypeDecl)
            and member.type_annotation is not None
        }
        associated_types: dict[str, HirType] = {}
        base_default_conflicts: set[str] = set()
        for base_cls in base_classes:
            for name, typ in (base_cls.associated_type_bindings).items():
                previous = associated_types.get(name)
                if previous is not None and not semantic_types_equal(
                    self._resolve_type(previous),
                    self._resolve_type(typ),
                ):
                    if name not in local_concrete_associated_types:
                        raise self._type_error_cls(
                            f"class {cls.name} associated type {name} conflicts "
                            + "between base classes"
                        )
                    base_default_conflicts.add(name)
                    continue
                associated_types[name] = typ
        for base_type in cls.base_types:
            if not isinstance(base_type, HirConstrainedProtocolType):
                continue
            base_cls = self._classes.get(base_type.name)
            if base_cls is None:
                continue
            allowed = {
                member.name
                for current in class_linearization(base_cls, self._classes)
                for member in current.members
                if isinstance(member, HirAssociatedTypeDecl)
            }
            for name, typ in base_type.associated_types.items():
                if name not in allowed:
                    raise self._type_error_cls(
                        f"class {base_cls.name} has no associated type {name}"
                    )
                resolved = self._resolve_type(typ)
                previous = associated_types.get(name)
                if previous is not None and not semantic_types_equal(
                    self._resolve_type(previous),
                    resolved,
                ):
                    raise self._type_error_cls(
                        f"class {cls.name} associated type {name} conflicts with inherited binding"
                    )
                associated_types[name] = resolved
        local_associated_types: set[str] = set()
        for member in cls.members:
            if not isinstance(member, HirAssociatedTypeDecl):
                continue
            if member.name in local_associated_types:
                raise self._type_error_cls(
                    f"class {cls.name} defines duplicate associated type {member.name}"
                )
            local_associated_types.add(member.name)
            if member.type_annotation is None:
                if cls.is_hard_protocol or is_interface_only_class(cls, self._classes):
                    continue
                raise self._type_error_cls(
                    f"class {cls.name} associated type {member.name} must define a concrete type"
                )
            resolved = self._resolve_type(member.type_annotation)
            previous = associated_types.get(member.name)
            if (
                previous is not None
                and member.name not in base_default_conflicts
                and not semantic_types_equal(self._resolve_type(previous), resolved)
            ):
                raise self._type_error_cls(
                    f"class {cls.name} associated type {member.name} conflicts "
                    + "with inherited binding"
                )
            associated_types[member.name] = resolved
            member.type_annotation = resolved

        cls.associated_type_bindings = associated_types
        self._close_concrete_class_method_associated_types(cls, associated_types)

        inherited_field_types = self._inherited_field_types(base_classes)
        self._collect_declared_field_types(cls, fields)
        cls.direct_field_types = fields
        cls.field_types = ordered_class_field_types(cls, self._classes)
        init_members = class_init_functions(cls)
        for member in init_members:
            self._infer_function(member)
            self._collect_init_field_types(member, fields, inherited_field_types)
        self._collect_external_field_types(
            cls, fields, inherited_field_types, external_field_types
        )

        cls.direct_field_types = fields
        cls.field_types = ordered_class_field_types(cls, self._classes)
        cls.method_definitions = methods
        cls.associated_type_bindings = associated_types
        for member in functions:
            if member.is_interface_abi and member.is_ellipsis_body:
                self._validate_interface_signature_defaults(cls, member)
        for member in functions:
            if member not in init_members:
                self._infer_function(member)
        state.current_class = prev_class
        self._inferring_classes.discard(id(cls))
        self._inferred_classes.add(id(cls))

    @override
    def _close_concrete_class_method_associated_types(
        self, cls: HirClass, bindings: dict[str, HirType]
    ) -> None:
        if not bindings:
            return
        associated_names = set(bindings)
        for member in cls.members:
            if not isinstance(member, HirFunction):
                continue
            if member.is_interface_abi:
                continue
            for param in member.params:
                if param.type_annotation is None:
                    continue
                param.type_annotation = self._close_type_with_class_associated_bindings(
                    param.type_annotation,
                    associated_names,
                    bindings,
                )
                if param.declaration is not None:
                    param.declaration.type_annotation = param.type_annotation
                    param.declaration.resolved_type = param.type_annotation
            if member.return_type is not None:
                member.return_type = self._close_type_with_class_associated_bindings(
                    member.return_type,
                    associated_names,
                    bindings,
                )

    @override
    def _close_type_with_class_associated_bindings(
        self,
        typ: HirType,
        associated_names: set[str],
        bindings: dict[str, HirType],
    ) -> HirType:
        mentioned = self._type_unresolved_associated_names(typ, associated_names)
        mentioned.update(self._type_associated_type_ref_names(typ))
        if not mentioned:
            return typ
        if not mentioned <= set(bindings):
            return typ
        return self._substitute_associated_types(typ, bindings)

    @override
    def _validate_hard_protocol_class(
        self, cls: HirClass, base_classes: list[HirClass]
    ) -> None:
        if not cls.is_hard_protocol:
            return
        for base_cls in base_classes:
            if not base_cls.is_hard_protocol:
                raise self._type_error_cls(
                    f"hard protocol class {cls.name} cannot inherit non-protocol "
                    + f"base {base_cls.name}"
                )
        for member in cls.members:
            if isinstance(member, (HirAssociatedTypeDecl, HirPass)):
                continue
            if isinstance(member, HirTypeAlias):
                raise self._type_error_cls(
                    f"hard protocol class {cls.name} cannot declare type alias {member.name}"
                )
            if isinstance(member, HirVarDecl):
                raise self._type_error_cls(
                    f"hard protocol class {cls.name} cannot declare field {member.name}"
                )
            if not isinstance(member, HirFunction):
                member_name = type(member).__name__
                raise self._type_error_cls(
                    f"hard protocol class {cls.name} cannot declare member {member_name}"
                )
            source_name = member.source_name or member.name
            if not member.is_interface_abi:
                raise self._type_error_cls(
                    f"hard protocol class {cls.name} method {source_name} must be marked @interface"
                )
            if not member.is_ellipsis_body:
                raise self._type_error_cls(
                    f"hard protocol class {cls.name} cannot define default method {source_name}"
                )

    @override
    def _validate_interface_signature_defaults(
        self, cls: HirClass, method: HirFunction
    ) -> None:
        for param in method.params:
            if param.default is None or param.name == "self":
                continue
            if param.type_annotation is None:
                continue
            self._infer_expr(param.default)
            param_type = self._interface_signature_default_param_type(
                cls, param.type_annotation
            )
            if param_type is None:
                continue
            self._validate_interface_default_against_type(param, param_type)

    @override
    def _validate_interface_default_against_type(
        self,
        param: HirParam,
        param_type: HirType,
    ) -> None:
        if param.default is None:
            return
        self._infer_expr(param.default)
        resolved_param_type = cast(HirType | None, self._resolve_type(param_type))
        if resolved_param_type is None:
            raise self._type_error_cls("interface default parameter type is unresolved")
        param_type = resolved_param_type
        protocol_type = param_type if self._is_protocol_type(param_type) else None
        if protocol_type is not None:
            param.default = self._coerce_protocol_value(protocol_type, param.default)
            param_type = self._resolve_type(self._protocol_storage_type(protocol_type))
        param.default = self._coerce_argument_expr(param.default, param_type)
        default_type = param.default.resolved_type
        if default_type is None:
            raise self._type_error_cls("interface default has no inferred type")
        self._check_assignable(param_type, default_type)

    @override
    def _validate_closed_interface_signature_defaults(
        self, method: HirFunction
    ) -> None:
        for param in method.params:
            if param.default is None or param.name == "self":
                continue
            if param.type_annotation is None:
                continue
            param_type = self._resolve_type(param.type_annotation)
            protocol_type = param_type if self._is_protocol_type(param_type) else None
            if protocol_type is not None:
                param_type = self._resolve_type(
                    self._protocol_storage_type(protocol_type)
                )
            self._validate_interface_default_against_type(param, param_type)

    @override
    def _interface_signature_default_param_type(
        self, cls: HirClass, typ: HirType
    ) -> HirType | None:
        typ = self._resolve_type(typ)
        associated_names = {
            decl.name for decl in self._class_associated_type_decls(cls)
        }
        mentioned = self._type_unresolved_associated_names(typ, associated_names)
        mentioned.update(self._type_associated_type_ref_names(typ))
        if not mentioned:
            return typ
        bindings = cls.associated_type_bindings or self._class_associated_type_defaults(
            cls
        )
        if not mentioned <= set(bindings):
            return None
        return self._substitute_associated_types(copy.deepcopy(typ), bindings)

    @override
    def _inherited_field_types(
        self, base_classes: list[HirClass]
    ) -> dict[str, HirType]:
        fields: dict[str, HirType] = {}
        for base_cls in base_classes:
            fields.update(ordered_class_field_types(base_cls, self._classes))
        return fields

    @override
    def _check_multiple_base_field_conflicts(
        self, cls: HirClass, base_classes: list[HirClass]
    ) -> None:
        if len(base_classes) < 2:
            return
        seen_direct_bases: set[str] = set()
        for base_cls in base_classes:
            if base_cls.name in seen_direct_bases:
                raise self._type_error_cls(
                    f"class {cls.name} cannot inherit base class {base_cls.name} more than once"
                )
            seen_direct_bases.add(base_cls.name)

        owner_by_ancestor: dict[str, str] = {}
        owner_by_field: dict[str, str] = {}
        for base_cls in base_classes:
            for ancestor in class_linearization(base_cls, self._classes):
                if is_interface_only_class(ancestor, self._classes):
                    continue
                previous = owner_by_ancestor.get(ancestor.name)
                if previous is not None and previous != base_cls.name:
                    if ancestor.name in {previous, base_cls.name}:
                        repeated_owner = (
                            previous if previous == ancestor.name else base_cls.name
                        )
                        nested_owner = (
                            base_cls.name if repeated_owner == previous else previous
                        )
                        raise self._type_error_cls(
                            f"class {cls.name} cannot inherit base class "
                            + f"{repeated_owner} directly and through {nested_owner}"
                        )
                    raise self._type_error_cls(
                        f"class {cls.name} cannot inherit shared ancestor "
                        + f"{ancestor.name} through both {previous} and {base_cls.name}"
                    )
                owner_by_ancestor[ancestor.name] = base_cls.name
            for name in ordered_class_field_names(base_cls, self._classes):
                previous = owner_by_field.get(name)
                if previous is not None and previous != base_cls.name:
                    raise self._type_error_cls(
                        f"class {cls.name} inherits field {name} from both "
                        + f"{previous} and {base_cls.name}"
                    )
                owner_by_field[name] = base_cls.name

    @override
    def _collect_declared_field_types(
        self, cls: HirClass, fields: dict[str, HirType]
    ) -> None:
        for member in cls.members:
            if not isinstance(member, HirVarDecl):
                continue
            if member.name in fields:
                raise self._type_error_cls(
                    f"class {cls.name} defines duplicate field {member.name}"
                )
            if member.type_annotation is None:
                raise self._type_error_cls(
                    f"class {cls.name} field {member.name} must define a type"
                )
            member.type_annotation = self._protocol_storage_type(
                self._storage_type_context(member.type_annotation)
            )
            field_type = member.type_annotation
            assert field_type is not None
            member.resolved_type = field_type
            fields[member.name] = field_type

    @override
    def _collect_init_field_types(
        self,
        member: HirFunction,
        fields: dict[str, HirType],
        inherited_fields: dict[str, HirType],
    ) -> None:
        for stmt in member.body:
            if not isinstance(stmt, HirAssign):
                continue
            target = stmt.target
            if (
                isinstance(target, HirAttr)
                and isinstance(target.obj, HirNameRef)
                and target.obj.name == "self"
            ):
                assigned_type = self._init_field_assignment_type(target, stmt.value)
                if assigned_type is None:
                    continue
                if target.name in fields:
                    self._check_assignable(fields[target.name], assigned_type)
                    continue
                if target.name in inherited_fields:
                    self._check_assignable(inherited_fields[target.name], assigned_type)
                    continue
                fields[target.name] = assigned_type

    @override
    def _existing_external_field_types(self, cls: HirClass) -> dict[str, HirType]:
        existing = cls.direct_field_types
        return {
            name: existing[name]
            for name in cls.external_field_order
            if name in existing
        }

    @override
    def _collect_external_field_types(
        self,
        cls: HirClass,
        fields: dict[str, HirType],
        inherited_fields: dict[str, HirType],
        external_field_types: dict[str, HirType],
    ) -> None:
        for name, typ in external_field_types.items():
            if name in fields:
                self._check_assignable(fields[name], typ)
                continue
            if name in inherited_fields:
                self._check_assignable(inherited_fields[name], typ)
                continue
            fields[name] = typ

    @override
    def _init_field_assignment_type(
        self,
        target: HirAttr,
        value: HirExpression,
    ) -> HirType | None:
        target_type = self._resolve_type(target.resolved_type)
        if not self._is_unknown_type(target_type):
            return target_type
        value_type = self._resolve_type(value.resolved_type)
        if not self._is_unknown_type(value_type):
            return value_type
        return None

    @override
    def _record_external_class_field(
        self, cls: HirClass, name: str, typ: HirType
    ) -> HirType:
        existing = cls.field_types.get(name)
        if existing is not None:
            self._check_assignable(existing, typ)
            self._check_assignable(typ, existing)
            return existing

        direct = dict(cls.direct_field_types)
        direct[name] = typ
        cls.direct_field_types = direct
        order = list(cls.external_field_order)
        if name not in order:
            order.append(name)
        cls.external_field_order = order
        self._refresh_class_field_types()
        return typ

    @override
    def _refresh_class_field_types(self) -> None:
        for cls in self._classes.values():
            cls.field_types = ordered_class_field_types(cls, self._classes)

    @override
    def _is_unknown_type(self, typ: HirType | None) -> bool:
        return typ is None or (isinstance(typ, HirUnresolvedType) and typ.name == "?")
