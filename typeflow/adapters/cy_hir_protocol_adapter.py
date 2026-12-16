"""Adapt Cy HIR protocols, associated types, and parameter declarations."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, override

if TYPE_CHECKING:
    from typeflow.adapters.cy_hir_contract import (
        CyHIRAdapterContract as _CyHIRAdapterHost,
    )
else:
    _CyHIRAdapterHost = object

__all__: list[str] = ["CyHIRProtocolAdapter"]

from typeflow.adapters.cy_hir_context import cy
from typeflow.adapters.hir import UnsupportedHIRNode
from typeflow.adapters.metadata import optional_attribute
from typeflow.classes import InterfaceDef
from typeflow.functions import FunctionDef, FunctionParam
from typeflow.types import TypeKey, TypeKind, parse_type


# Statically inherit host contract only.
class CyHIRProtocolAdapter(  # pyright: ignore[reportImplicitAbstractClass]
    _CyHIRAdapterHost
):
    """Internal implementation slice preserving the original collaborator method contract."""

    @override
    def _constructor_field_value_type(
        self: _CyHIRAdapterHost,
        value: object,
        param_types: dict[str, str | None],
    ) -> str | None:
        if isinstance(value, cy.HirNameRef) and value.name in param_types:
            return param_types[value.name]
        resolved = self.adapt_type(optional_attribute(value, "resolved_type", None))
        if resolved is not None:
            return resolved
        if isinstance(value, cy.HirNewExpr):
            return self.adapt_type(value.target_type)
        if isinstance(value, cy.HirGenericClassConsExpr):
            resolved_name = self.adapt_type(
                optional_attribute(value, "resolved_type", None)
            )
            if resolved_name is not None and "Unresolved_" not in resolved_name:
                return resolved_name
            return self._generic_class_name(value.class_name, value.type_args)
        return None

    @override
    def _method_source_name(self: _CyHIRAdapterHost, node: object) -> str:
        if not isinstance(node, cy.HirFunction):
            raise UnsupportedHIRNode(node)
        source_name = optional_attribute(node, "source_name", None)
        return source_name if isinstance(source_name, str) else node.name

    @override
    def adapt_protocol(
        self: _CyHIRAdapterHost, node: object, *, module: str | None = None
    ) -> InterfaceDef:
        """Provide the adapt_protocol operation for TypeFlow."""
        if not isinstance(node, cy.HirProtocol):
            raise UnsupportedHIRNode(node)
        associated_types = {
            associated.name: self.adapt_type(associated.type_annotation)
            if associated.type_annotation is not None
            else None
            for associated in node.all_associated_types or node.associated_types
        }
        associated_names = set(associated_types)
        methods = tuple(
            self._qualify_owner_associated_type_function_annotations(
                replace(self.adapt_function(method, module=module), external=False),
                node.name,
                associated_names,
            )
            for method in node.all_methods or node.methods
        )
        bases = tuple(
            name
            for name in (self.adapt_type(base) for base in node.base_types)
            if name is not None
        )
        return InterfaceDef(
            node.name,
            methods=methods,
            associated_types=associated_types,
            bases=bases,
            module=module,
        )

    @override
    def _qualify_owner_associated_type_function_annotations(
        self: _CyHIRAdapterHost,
        function: FunctionDef,
        owner_ref: str,
        associated_names: set[str],
    ) -> FunctionDef:
        if not associated_names:
            return function
        return replace(
            function,
            params=tuple(
                replace(
                    param,
                    annotation=self._qualify_owner_associated_type_annotation(
                        param.annotation,
                        owner_ref,
                        associated_names,
                    ),
                )
                for param in function.params
            ),
            return_annotation=self._qualify_owner_associated_type_annotation(
                function.return_annotation,
                owner_ref,
                associated_names,
            ),
        )

    @override
    def _qualify_owner_associated_type_annotation(
        self: _CyHIRAdapterHost,
        annotation: str | None,
        owner_ref: str,
        associated_names: set[str],
    ) -> str | None:
        if annotation is None:
            return None
        try:
            typ = parse_type(annotation)
        except ValueError:
            return (
                f"{owner_ref}.{annotation}"
                if annotation in associated_names
                else annotation
            )
        return str(
            self._qualify_owner_associated_type_key(typ, owner_ref, associated_names)
        )

    @override
    def _qualify_owner_associated_type_key(
        self: _CyHIRAdapterHost,
        typ: TypeKey,
        owner_ref: str,
        associated_names: set[str],
    ) -> TypeKey:
        if typ.kind == TypeKind.CLASS and typ.name in associated_names:
            return TypeKey.class_type(f"{owner_ref}.{typ.name}")
        if not typ.args:
            return typ
        return TypeKey(
            typ.kind,
            name=typ.name,
            args=tuple(
                self._qualify_owner_associated_type_key(
                    arg, owner_ref, associated_names
                )
                for arg in typ.args
            ),
            module=typ.module,
        )

    @override
    def adapt_param(self: _CyHIRAdapterHost, node: object) -> FunctionParam:
        """Provide the adapt_param operation for TypeFlow."""
        if not isinstance(node, cy.HirParam):
            raise UnsupportedHIRNode(node)
        literal_list_only = bool(optional_attribute(node, "literal_list_only", False))
        raw_annotation = (
            optional_attribute(node, "surface_type_annotation", None)
            or node.type_annotation
            if literal_list_only
            else node.type_annotation
        )
        annotation = self.adapt_type(raw_annotation)
        if literal_list_only and annotation is not None:
            if annotation.startswith("cref[") and annotation.endswith("]"):
                annotation = annotation[5:-1]
            if annotation.startswith("list[") and annotation.endswith("]"):
                annotation = f"ilist[{annotation[5:-1]}]"
        return FunctionParam(
            node.name,
            annotation,
            self.adapt_expr(node.default) if node.default is not None else None,
            bool(optional_attribute(node, "is_args", False)),
            bool(optional_attribute(node, "is_kwargs", False)),
        )
