"""Adapt Cy HIR function, class, and constructor field declarations into TypeFlow models."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, override

from cyc.hir.nodes import HirClass

if TYPE_CHECKING:
    from typeflow.adapters.cy_hir_contract import (
        CyHIRAdapterContract as _CyHIRAdapterHost,
    )
else:
    _CyHIRAdapterHost = object


__all__: list[str] = ["CyHIRDeclarationAdapter"]

from typeflow.adapters.cy_hir_context import cy
from typeflow.adapters.hir import UnsupportedHIRNode
from typeflow.adapters.metadata import optional_attribute
from typeflow.classes import ClassDef, FieldDef
from typeflow.functions import FunctionDef, FunctionParam


# Statically inherit host contract only
class CyHIRDeclarationAdapter(  # pyright: ignore[reportImplicitAbstractClass]
    _CyHIRAdapterHost
):
    """Internal implementation slice preserving the original collaborator method contract."""

    @override
    def adapt_function(
        self: _CyHIRAdapterHost,
        node: object,
        *,
        module: str | None = None,
        name: str | None = None,
        owner_class: str | None = None,
    ) -> FunctionDef:
        """Provide the TypeFlow adapt_function operation."""
        if not isinstance(node, (cy.HirFunction, cy.HirProtocolMethod)):
            raise UnsupportedHIRNode(node)
        params = tuple(self.adapt_param(param) for param in node.params)
        if owner_class is not None:
            params = self._adapt_method_params(node, params, owner_class)
        function = FunctionDef(
            name=name or node.name,
            params=params,
            body=tuple(self.adapt_stmts(node.body)),
            return_annotation=self.adapt_type(node.return_type),
            module=module,
            type_params=tuple(param.name for param in node.generic_params),
            type_param_bounds={
                param.name: bound
                for param in node.generic_params
                if param.constraint is not None
                if (bound := self.adapt_type(param.constraint)) is not None
            },
            type_param_defaults={
                param.name: default
                for param in node.generic_params
                if param.default is not None
                if (default := self.adapt_type(param.default)) is not None
            },
            generic_bindings=self._adapt_generic_bindings(node),
            declared_effects=self._adapt_declared_effects(node),
            external=bool(
                optional_attribute(node, "is_ellipsis_body", False)
                or (
                    optional_attribute(node, "is_interface_abi", False)
                    and bool(node.params)
                    and node.params[0].name == "self"
                )
            ),
        )
        function = self._adapt_function_return_contract(node, function)
        function = self._adapt_function_write_contract(node, function)
        return self._adapt_function_delete_contract(node, function)

    @override
    def _adapt_function_return_contract(
        self: _CyHIRAdapterHost,
        node: object,
        function: FunctionDef,
    ) -> FunctionDef:
        return replace(
            function,
            declared_return_param=self._adapt_return_param(node),
            declared_return_param_contained=self._adapt_return_param_contained(node),
            declared_return_param_field=self._adapt_return_param_field(node),
            declared_return_param_field_path=self._adapt_return_param_field_path(node),
            declared_return_param_field_index=self._adapt_return_param_field_index(
                node
            ),
            declared_return_param_field_index_param=self._adapt_return_param_field_index_param(
                node
            ),
            declared_return_param_field_index_param_field=(
                self._adapt_return_param_field_index_param_field(node)
            ),
            declared_return_param_field_index_field=self._adapt_return_param_field_index_field(
                node
            ),
            declared_return_param_contained_field=self._adapt_return_param_contained_field(
                node
            ),
            declared_return_param_index=self._adapt_return_param_index(node),
            declared_return_param_index_param=self._adapt_return_param_index_param(
                node
            ),
            declared_return_param_index_param_field=self._adapt_return_param_index_param_field(
                node
            ),
            declared_return_param_index_field=self._adapt_return_param_index_field(
                node
            ),
            declared_return_deref_param=self._adapt_return_deref_param(node),
        )

    @override
    def _adapt_function_write_contract(
        self: _CyHIRAdapterHost,
        node: object,
        function: FunctionDef,
    ) -> FunctionDef:
        return replace(
            function,
            declared_param_field_writes=self._adapt_param_field_writes(
                node, "_typeflow_param_field_writes", "param_field_writes"
            ),
            declared_maybe_param_field_writes=self._adapt_param_field_writes(
                node,
                "_typeflow_maybe_param_field_writes",
                "maybe_param_field_writes",
            ),
            declared_param_index_writes=self._adapt_param_index_writes(
                node,
                "_typeflow_param_index_writes",
                "param_index_writes",
            ),
            declared_maybe_param_index_writes=self._adapt_param_index_writes(
                node,
                "_typeflow_maybe_param_index_writes",
                "maybe_param_index_writes",
            ),
            declared_param_field_index_writes=self._adapt_param_field_index_writes(
                node,
                "_typeflow_param_field_index_writes",
                "param_field_index_writes",
            ),
            declared_maybe_param_field_index_writes=self._adapt_param_field_index_writes(
                node,
                "_typeflow_maybe_param_field_index_writes",
                "maybe_param_field_index_writes",
            ),
            declared_param_index_field_writes=self._adapt_param_index_field_writes(
                node,
                "_typeflow_param_index_field_writes",
                "param_index_field_writes",
            ),
            declared_maybe_param_index_field_writes=self._adapt_param_index_field_writes(
                node,
                "_typeflow_maybe_param_index_field_writes",
                "maybe_param_index_field_writes",
            ),
            declared_param_field_index_field_writes=self._adapt_param_field_index_field_writes(
                node,
                "_typeflow_param_field_index_field_writes",
                "param_field_index_field_writes",
            ),
            declared_maybe_param_field_index_field_writes=(
                self._adapt_param_field_index_field_writes(
                    node,
                    "_typeflow_maybe_param_field_index_field_writes",
                    "maybe_param_field_index_field_writes",
                )
            ),
            declared_param_contained_field_writes=self._adapt_param_field_writes(
                node,
                "_typeflow_param_contained_field_writes",
                "param_contained_field_writes",
            ),
            declared_maybe_param_contained_field_writes=self._adapt_param_field_writes(
                node,
                "_typeflow_maybe_param_contained_field_writes",
                "maybe_param_contained_field_writes",
            ),
            declared_return_field_writes=self._adapt_return_field_writes(
                node,
                "_typeflow_return_field_writes",
                "return_field_writes",
            ),
            declared_maybe_return_field_writes=self._adapt_return_field_writes(
                node,
                "_typeflow_maybe_return_field_writes",
                "maybe_return_field_writes",
            ),
        )

    @override
    def _adapt_function_delete_contract(
        self: _CyHIRAdapterHost,
        node: object,
        function: FunctionDef,
    ) -> FunctionDef:
        return replace(
            function,
            declared_param_field_deletes=self._adapt_param_field_deletes(node),
            declared_param_index_deletes=self._adapt_param_index_deletes(node),
            declared_param_field_index_deletes=self._adapt_param_field_index_deletes(
                node
            ),
            declared_param_index_field_deletes=self._adapt_param_index_field_deletes(
                node
            ),
            declared_param_field_index_field_deletes=self._adapt_param_field_index_field_deletes(
                node
            ),
            declared_maybe_param_deletes=self._adapt_param_deletes(node),
            declared_maybe_param_field_deletes=self._adapt_param_field_deletes(
                node, maybe=True
            ),
            declared_maybe_param_index_deletes=self._adapt_param_index_deletes(
                node, maybe=True
            ),
            declared_maybe_param_field_index_deletes=self._adapt_param_field_index_deletes(
                node, maybe=True
            ),
            declared_maybe_param_index_field_deletes=self._adapt_param_index_field_deletes(
                node, maybe=True
            ),
            declared_maybe_param_field_index_field_deletes=(
                self._adapt_param_field_index_field_deletes(
                    node,
                    maybe=True,
                )
            ),
            declared_global_writes=self._adapt_global_writes(node),
            declared_maybe_global_writes=self._adapt_global_writes(
                node,
                "_typeflow_maybe_global_writes",
                "maybe_global_writes",
            ),
        )

    @override
    def _adapt_method_params(
        self: _CyHIRAdapterHost,
        node: object,
        params: tuple[FunctionParam, ...],
        owner_class: str,
    ) -> tuple[FunctionParam, ...]:
        if not params or params[0].name != "self" or params[0].annotation is not None:
            return params
        return (FunctionParam("self", owner_class, params[0].default), *params[1:])

    @override
    def adapt_class(
        self: _CyHIRAdapterHost, node: object, *, module: str | None = None
    ) -> ClassDef:
        """Provide the TypeFlow adapt_class operation."""
        if not isinstance(node, cy.HirClass):
            raise UnsupportedHIRNode(node)
        fields: list[FieldDef] = []
        methods: list[FunctionDef] = []
        associated_types: dict[str, str | None] = {}
        resolved_associated_types = node.associated_type_bindings
        for member in node.members:
            if isinstance(member, cy.HirVarDecl):
                annotation = self.adapt_type(member.type_annotation)
                if annotation is None:
                    raise UnsupportedHIRNode(member)
                fields.append(FieldDef(member.name, annotation))
            elif isinstance(member, cy.HirFunction):
                methods.append(
                    self.adapt_function(
                        member,
                        module=module,
                        name=self._method_source_name(member),
                        owner_class=node.name,
                    )
                )
            elif isinstance(member, cy.HirAssociatedTypeDecl):
                associated_types[member.name] = self.adapt_type(member.type_annotation)
        if resolved_associated_types:
            associated_types.update(
                {
                    name: self.adapt_type(annotation)
                    for name, annotation in resolved_associated_types.items()
                }
            )
        known_fields: set[str] = {field.name for field in fields}
        for name, annotation in node.field_types.items():
            if name in known_fields:
                continue
            fields.append(FieldDef(name, self.adapt_type(annotation) or "unknown"))
            known_fields.add(name)
        fields.extend(self._constructor_field_defs(node, known_fields))
        bases = tuple(
            base_name
            for base in (
                node.base_types or ([node.base_type] if node.base_type else [])
            )
            if (base_name := self.adapt_type(base)) is not None
        )
        implements = tuple(
            name
            for name in (self.adapt_type(base) for base in node.protocol_impls)
            if name is not None
        )
        return ClassDef(
            node.name,
            fields=tuple(fields),
            methods=tuple(methods),
            bases=bases,
            implements=implements,
            associated_types=associated_types,
            type_params=tuple(param.name for param in node.generic_params),
            type_param_bounds={
                param.name: bound
                for param in node.generic_params
                if param.constraint is not None
                if (bound := self.adapt_type(param.constraint)) is not None
            },
            type_param_defaults={
                param.name: default
                for param in node.generic_params
                if param.default is not None
                if (default := self.adapt_type(param.default)) is not None
            },
            module=module,
        )

    @override
    def _constructor_field_defs(
        self: _CyHIRAdapterHost, node: HirClass, known_fields: set[str]
    ) -> tuple[FieldDef, ...]:
        fields: list[FieldDef] = []
        for member in node.members:
            if not isinstance(member, cy.HirFunction) or member.name != "__init__":
                continue
            param_types = {
                param.name: self.adapt_type(param.type_annotation)
                for param in member.params
                if param.type_annotation is not None
            }
            for stmt in member.body:
                field = self._constructor_field_def_from_stmt(
                    stmt, param_types, known_fields
                )
                if field is None:
                    continue
                fields.append(field)
                known_fields.add(field.name)
        return tuple(fields)

    @override
    def _constructor_field_def_from_stmt(
        self: _CyHIRAdapterHost,
        stmt: object,
        param_types: dict[str, str | None],
        known_fields: set[str],
    ) -> FieldDef | None:
        if not isinstance(stmt, cy.HirAssign):
            return None
        target = stmt.target
        if not isinstance(target, cy.HirAttr):
            return None
        receiver = target.obj
        if not isinstance(receiver, cy.HirNameRef) or receiver.name != "self":
            return None
        if target.name in known_fields:
            return None
        annotation = self._constructor_field_value_type(stmt.value, param_types)
        if annotation is None:
            return None
        return FieldDef(target.name, annotation)
