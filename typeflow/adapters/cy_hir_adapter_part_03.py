"""CyHIRAdapter 的第 3 个有界职责分片。"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typeflow.adapters.cy_hir_contract import (
        CyHIRAdapterContract as _CyHIRAdapterHost,
    )
else:
    _CyHIRAdapterHost = object

__all__: list[str] = ["CyHIRAdapterPart03"]

from typeflow.adapters.cy_hir_context import cy
from typeflow.adapters.hir import UnsupportedHIRNode
from typeflow.adapters.metadata import optional_attribute
from typeflow.classes import InterfaceDef
from typeflow.functions import FunctionDef, FunctionParam
from typeflow.types import TypeKey, TypeKind, parse_type


class CyHIRAdapterPart03(  # pyright: ignore[reportImplicitAbstractClass]  # 仅静态继承 host contract
    _CyHIRAdapterHost
):
    """保留原协作类方法契约的内部实现分片。"""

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

    def _method_source_name(self: _CyHIRAdapterHost, node: object) -> str:
        if not isinstance(node, cy.HirFunction):
            raise UnsupportedHIRNode(node)
        source_name = optional_attribute(node, "source_name", None)
        return source_name if isinstance(source_name, str) else node.name

    def adapt_protocol(
        self: _CyHIRAdapterHost, node: object, *, module: str | None = None
    ) -> InterfaceDef:
        """提供 TypeFlow 的 adapt_protocol 操作。"""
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
                FunctionDef(
                    name=method.name,
                    params=tuple(self.adapt_param(param) for param in method.params),
                    body=tuple(self.adapt_stmts(method.body)),
                    return_annotation=self.adapt_type(method.return_type),
                    module=module,
                    type_params=tuple(param.name for param in method.generic_params),
                    type_param_bounds={
                        param.name: bound
                        for param in method.generic_params
                        if param.constraint is not None
                        if (bound := self.adapt_type(param.constraint)) is not None
                    },
                    type_param_defaults={
                        param.name: default
                        for param in method.generic_params
                        if param.default is not None
                        if (default := self.adapt_type(param.default)) is not None
                    },
                    generic_bindings=self._adapt_generic_bindings(method),
                    declared_effects=self._adapt_declared_effects(method),
                    declared_return_param=self._adapt_return_param(method),
                    declared_return_param_contained=self._adapt_return_param_contained(
                        method
                    ),
                    declared_return_param_field=self._adapt_return_param_field(method),
                    declared_return_param_field_path=self._adapt_return_param_field_path(
                        method
                    ),
                    declared_return_param_field_index=self._adapt_return_param_field_index(
                        method
                    ),
                    declared_return_param_field_index_param=(
                        self._adapt_return_param_field_index_param(
                            method
                        )
                    ),
                    declared_return_param_field_index_param_field=(
                        self._adapt_return_param_field_index_param_field(
                            method
                        )
                    ),
                    declared_return_param_field_index_field=(
                        self._adapt_return_param_field_index_field(
                            method
                        )
                    ),
                    declared_return_param_contained_field=self._adapt_return_param_contained_field(
                        method
                    ),
                    declared_return_param_index=self._adapt_return_param_index(method),
                    declared_return_param_index_param=self._adapt_return_param_index_param(
                        method
                    ),
                    declared_return_param_index_param_field=(
                        self._adapt_return_param_index_param_field(method)
                    ),
                    declared_return_param_index_field=self._adapt_return_param_index_field(
                        method
                    ),
                    declared_return_deref_param=self._adapt_return_deref_param(method),
                    declared_param_field_writes=self._adapt_param_field_writes(
                        method,
                        "_typeflow_param_field_writes",
                        "param_field_writes",
                    ),
                    declared_maybe_param_field_writes=self._adapt_param_field_writes(
                        method,
                        "_typeflow_maybe_param_field_writes",
                        "maybe_param_field_writes",
                    ),
                    declared_param_index_writes=self._adapt_param_index_writes(
                        method,
                        "_typeflow_param_index_writes",
                        "param_index_writes",
                    ),
                    declared_maybe_param_index_writes=self._adapt_param_index_writes(
                        method,
                        "_typeflow_maybe_param_index_writes",
                        "maybe_param_index_writes",
                    ),
                    declared_param_field_index_writes=self._adapt_param_field_index_writes(
                        method,
                        "_typeflow_param_field_index_writes",
                        "param_field_index_writes",
                    ),
                    declared_maybe_param_field_index_writes=self._adapt_param_field_index_writes(
                        method,
                        "_typeflow_maybe_param_field_index_writes",
                        "maybe_param_field_index_writes",
                    ),
                    declared_param_index_field_writes=self._adapt_param_index_field_writes(
                        method,
                        "_typeflow_param_index_field_writes",
                        "param_index_field_writes",
                    ),
                    declared_maybe_param_index_field_writes=self._adapt_param_index_field_writes(
                        method,
                        "_typeflow_maybe_param_index_field_writes",
                        "maybe_param_index_field_writes",
                    ),
                    declared_param_field_index_field_writes=(
                        self._adapt_param_field_index_field_writes(
                            method,
                            "_typeflow_param_field_index_field_writes",
                            "param_field_index_field_writes",
                        )
                    ),
                    declared_maybe_param_field_index_field_writes=(
                        self._adapt_param_field_index_field_writes(
                            method,
                            "_typeflow_maybe_param_field_index_field_writes",
                            "maybe_param_field_index_field_writes",
                        )
                    ),
                    declared_param_contained_field_writes=self._adapt_param_field_writes(
                        method,
                        "_typeflow_param_contained_field_writes",
                        "param_contained_field_writes",
                    ),
                    declared_maybe_param_contained_field_writes=self._adapt_param_field_writes(
                        method,
                        "_typeflow_maybe_param_contained_field_writes",
                        "maybe_param_contained_field_writes",
                    ),
                    declared_param_field_deletes=self._adapt_param_field_deletes(
                        method
                    ),
                    declared_param_index_deletes=self._adapt_param_index_deletes(
                        method
                    ),
                    declared_param_field_index_deletes=self._adapt_param_field_index_deletes(
                        method
                    ),
                    declared_param_index_field_deletes=self._adapt_param_index_field_deletes(
                        method
                    ),
                    declared_param_field_index_field_deletes=(
                        self._adapt_param_field_index_field_deletes(
                            method
                        )
                    ),
                    declared_maybe_param_deletes=self._adapt_param_deletes(method),
                    declared_maybe_param_field_deletes=self._adapt_param_field_deletes(
                        method, maybe=True
                    ),
                    declared_maybe_param_index_deletes=self._adapt_param_index_deletes(
                        method, maybe=True
                    ),
                    declared_maybe_param_field_index_deletes=self._adapt_param_field_index_deletes(
                        method,
                        maybe=True,
                    ),
                    declared_maybe_param_index_field_deletes=self._adapt_param_index_field_deletes(
                        method,
                        maybe=True,
                    ),
                    declared_maybe_param_field_index_field_deletes=(
                        self._adapt_param_field_index_field_deletes(
                            method,
                            maybe=True,
                        )
                    ),
                    declared_return_field_writes=self._adapt_return_field_writes(
                        method,
                        "_typeflow_return_field_writes",
                        "return_field_writes",
                    ),
                    declared_maybe_return_field_writes=self._adapt_return_field_writes(
                        method,
                        "_typeflow_maybe_return_field_writes",
                        "maybe_return_field_writes",
                    ),
                    declared_global_writes=self._adapt_global_writes(method),
                    declared_maybe_global_writes=self._adapt_global_writes(
                        method,
                        "_typeflow_maybe_global_writes",
                        "maybe_global_writes",
                    ),
                ),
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

    def adapt_param(self: _CyHIRAdapterHost, node: object) -> FunctionParam:
        """提供 TypeFlow 的 adapt_param 操作。"""
        if not isinstance(node, cy.HirParam):
            raise UnsupportedHIRNode(node)
        return FunctionParam(
            node.name,
            self.adapt_type(node.type_annotation),
            self.adapt_expr(node.default) if node.default is not None else None,
            bool(optional_attribute(node, "is_args", False)),
            bool(optional_attribute(node, "is_kwargs", False)),
        )
