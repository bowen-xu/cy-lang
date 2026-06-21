"""Concrete adapter from Cy HIR nodes into the independent TypeFlow model."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from typeflow.adapters.hir import UnsupportedHIRNode
from typeflow.classes import ClassDef, FieldDef, InterfaceDef
from typeflow.functions import EffectSet, FunctionDef, FunctionParam, ModuleDef
from typeflow.types import TypeKey, TypeKind, parse_type
from typeflow.model import (
    Assign,
    AssignmentTarget,
    ArrayLiteral,
    BinOp,
    BoolLiteral,
    Break,
    Call,
    Continue,
    ConditionalExpr,
    Del,
    DictLiteral,
    Deref,
    ExceptHandler,
    Expr,
    ExprStmt,
    FieldAccess,
    FieldAssign,
    For,
    GlobalDecl,
    HasAttr,
    If,
    IndexAccess,
    IndexAssign,
    IsInstance,
    Invoke,
    KwStarArg,
    Literal,
    ListLiteral,
    LocalFunctionExpr,
    Match,
    MatchCase,
    MatchPattern,
    MethodCall,
    Name,
    NewObject,
    NonlocalDecl,
    Pass,
    PlacementArray,
    PlacementNew,
    Raise,
    RefAssign,
    RefOf,
    Return,
    SetLiteral,
    SliceExpr,
    StarArg,
    Stmt,
    TupleAssign,
    Try,
    TupleLiteral,
    TypeLiteral,
    TypeOf,
    UnaryOp,
    UnsafeCast,
    VarDecl,
    VariantCons,
    While,
)

try:
    from cyc.hir import nodes as cy
    from cyc.exceptions import BUILTIN_EXCEPTIONS
except Exception as exc:  # pragma: no cover - exercised only outside Cy repo.
    cy = None
    BUILTIN_EXCEPTIONS = frozenset()
    _IMPORT_ERROR = exc
else:
    _IMPORT_ERROR = None


CY_HIR_DIRECT_STATEMENT_NODES = frozenset(
    {
        "HirAssign",
        "HirBreak",
        "HirContinue",
        "HirDel",
        "HirExprStmt",
        "HirFor",
        "HirGlobal",
        "HirIf",
        "HirMatch",
        "HirNonlocal",
        "HirPass",
        "HirRaise",
        "HirReturn",
        "HirTry",
        "HirTypeAlias",
        "HirVarDecl",
        "HirWhile",
    }
)

CY_HIR_DIRECT_EXPRESSION_NODES = frozenset(
    {
        "HirArrayConsExpr",
        "HirAttr",
        "HirBinOp",
        "HirCall",
        "HirCrefExpr",
        "HirCrefLoadExpr",
        "HirDictLiteral",
        "HirGenericClassConsExpr",
        "HirGenericClassTypeObjectExpr",
        "HirHasattr",
        "HirIsinstance",
        "HirListLiteral",
        "HirLiteral",
        "HirNameRef",
        "HirNewExpr",
        "HirRefExpr",
        "HirSetLiteral",
        "HirSlice",
        "HirSubscript",
        "HirTernary",
        "HirTupleLiteral",
        "HirTypeExpr",
        "HirUnaryOp",
        "HirUnsafeCastExpr",
        "HirVariantConsExpr",
        "HirVarDecl",
        "HirVrefExpr",
    }
)

CY_HIR_DIRECT_TYPE_NODES = frozenset(
    {
        "HirArrayType",
        "HirAssociatedTypeRef",
        "HirConstrainedProtocolType",
        "HirConstType",
        "HirCrefType",
        "HirDictType",
        "HirFuncType",
        "HirGenericClassType",
        "HirIListType",
        "HirListType",
        "HirPrimitiveType",
        "HirRefType",
        "HirSetType",
        "HirTupleType",
        "HirTypeObjectType",
        "HirUnionType",
        "HirUnresolvedType",
        "HirUrefType",
        "HirVariantType",
        "HirVrefType",
    }
)

CY_HIR_MODULE_SURFACE_NODES = frozenset(
    {
        "HirAssociatedTypeDecl",
        "HirClass",
        "HirFunction",
        "HirGenericParam",
        "HirImport",
        "HirMatchCase",
        "HirModule",
        "HirParam",
        "HirProtocol",
        "HirProtocolMethod",
        "HirResolvedImport",
    }
)

CY_HIR_CALL_ARGUMENT_NODES = frozenset(
    {
        "HirKwStarArg",
        "HirStarArg",
    }
)

CY_HIR_METADATA_NODES = frozenset(
    {
        "HirDecorator",
        "HirExpression",
        "HirNode",
        "HirScope",
        "HirStatement",
        "HirType",
    }
)


def cy_hir_node_coverage() -> dict[str, tuple[str, ...]]:
    """Return the adapter's declared coverage over concrete Cy HIR node classes."""
    if cy is None:
        raise RuntimeError("cyc.hir.nodes is not importable") from _IMPORT_ERROR
    all_nodes = frozenset(
        name
        for name, value in vars(cy).items()
        if name.startswith("Hir") and isinstance(value, type)
    )
    covered = (
        CY_HIR_DIRECT_STATEMENT_NODES
        | CY_HIR_DIRECT_EXPRESSION_NODES
        | CY_HIR_DIRECT_TYPE_NODES
        | CY_HIR_CALL_ARGUMENT_NODES
        | CY_HIR_MODULE_SURFACE_NODES
        | CY_HIR_METADATA_NODES
    )
    return {
        "all": tuple(sorted(all_nodes)),
        "direct_statement": tuple(sorted(CY_HIR_DIRECT_STATEMENT_NODES)),
        "direct_expression": tuple(sorted(CY_HIR_DIRECT_EXPRESSION_NODES)),
        "direct_type": tuple(sorted(CY_HIR_DIRECT_TYPE_NODES)),
        "call_argument": tuple(sorted(CY_HIR_CALL_ARGUMENT_NODES)),
        "module_surface": tuple(sorted(CY_HIR_MODULE_SURFACE_NODES)),
        "metadata": tuple(sorted(CY_HIR_METADATA_NODES)),
        "unclassified": tuple(sorted(all_nodes - covered)),
        "stale": tuple(sorted(covered - all_nodes)),
    }


class CyHIRAdapter:
    """Adapt the supported Cy HIR subset without coupling TypeFlow's core to Cy."""

    def __init__(self) -> None:
        if cy is None:
            raise RuntimeError("cyc.hir.nodes is not importable") from _IMPORT_ERROR
        self._local_function_scopes: list[frozenset[str]] = []
        self._class_alias_scopes: list[dict[str, str]] = []
        self._type_alias_scopes: list[dict[str, str]] = []

    def adapt_module_body(self, nodes: object) -> list[Stmt]:
        if isinstance(nodes, cy.HirModule):
            nodes = nodes.body or nodes.declarations
        if not isinstance(nodes, list):
            raise UnsupportedHIRNode(nodes)
        self._push_alias_scope(nodes)
        try:
            statements: list[Stmt] = []
            for node in nodes:
                if isinstance(node, (cy.HirImport, cy.HirResolvedImport, cy.HirFunction, cy.HirClass, cy.HirProtocol)):
                    continue
                statements.append(self.adapt_stmt(node))
            return statements
        finally:
            self._pop_alias_scope()

    def adapt_module(self, node: object) -> ModuleDef:
        if not isinstance(node, cy.HirModule):
            raise UnsupportedHIRNode(node)
        body = node.body or node.declarations
        self._push_alias_scope(body)
        try:
            functions = tuple(self.adapt_function(item, module=node.name) for item in self._module_function_items(node, body))
            globals_ = tuple(
                self.adapt_stmt(item)
                for item in body
                if isinstance(item, cy.HirVarDecl)
                and self._compile_time_alias_kind(item) is None
                and not self._is_runtime_metadata_global(item)
            )
            imports = self._adapt_import_modules(body)
            import_aliases = self._adapt_import_aliases(body)
            import_symbols = self._adapt_import_symbols(body)
            import_wildcards = tuple(item.module for item in body if isinstance(item, cy.HirImport) and item.is_wildcard)
            type_aliases = {
                item.name: self.adapt_type(item.target_type) or "unknown"
                for item in body
                if isinstance(item, cy.HirTypeAlias)
            }
            for item in body:
                alias = self._type_alias_target(item)
                if alias is not None:
                    type_aliases[item.name] = alias
            return ModuleDef(
                node.name,
                functions=functions,
                imports=imports,
                globals=globals_,
                type_aliases=type_aliases,
                import_aliases=import_aliases,
                import_symbols=import_symbols,
                import_wildcards=import_wildcards,
            )
        finally:
            self._pop_alias_scope()

    def _module_function_items(self, node: object, body: list[object]) -> tuple[object, ...]:
        result: list[object] = []
        seen: set[str] = set()
        for item in (*body, *getattr(node, "declarations", ())):
            if not isinstance(item, cy.HirFunction):
                continue
            if getattr(item, "captured_vars", ()):
                continue
            if getattr(item, "_imported_dependency", False):
                continue
            if item.name in seen:
                continue
            seen.add(item.name)
            result.append(item)
        return tuple(result)

    def _adapt_import_modules(self, body: list[object]) -> tuple[str, ...]:
        modules: list[str] = []
        seen: set[str] = set()
        for item in body:
            module_name: str | None = None
            if isinstance(item, cy.HirImport):
                module_name = item.module
            elif isinstance(item, cy.HirResolvedImport):
                module_name = getattr(item.imported_module, "name", None)
            if module_name is None or module_name in seen:
                continue
            seen.add(module_name)
            modules.append(module_name)
        return tuple(modules)

    def _adapt_import_aliases(self, body: list[object]) -> dict[str, str]:
        aliases: dict[str, str] = {}
        for item in body:
            if not isinstance(item, cy.HirImport):
                continue
            if not item.is_namespace_import:
                continue
            for name, alias in item.names:
                local_name = alias or name
                if local_name:
                    aliases[local_name] = item.module
        return aliases

    def _adapt_import_symbols(self, body: list[object]) -> dict[str, str]:
        symbols: dict[str, str] = {}
        for item in body:
            if isinstance(item, cy.HirResolvedImport):
                module_name = getattr(item.imported_module, "name", None)
                if module_name is not None:
                    symbols[item.local_name] = f"{module_name}.{item.source_name}"
                continue
            if not isinstance(item, cy.HirImport):
                continue
            if item.is_namespace_import or item.is_wildcard:
                continue
            for name, alias in item.names:
                local_name = alias or name
                if local_name:
                    symbols[local_name] = f"{item.module}.{name}"
        return symbols

    def adapt_classes(self, node: object) -> tuple[ClassDef, ...]:
        if not isinstance(node, cy.HirModule):
            raise UnsupportedHIRNode(node)
        body = self._module_class_protocol_items(node)
        return tuple(self.adapt_class(item, module=node.name) for item in body if isinstance(item, cy.HirClass))

    def adapt_protocols(self, node: object) -> tuple[InterfaceDef, ...]:
        if not isinstance(node, cy.HirModule):
            raise UnsupportedHIRNode(node)
        body = self._module_class_protocol_items(node)
        return tuple(self.adapt_protocol(item, module=node.name) for item in body if isinstance(item, cy.HirProtocol))

    def _module_class_protocol_items(self, node: object) -> tuple[object, ...]:
        items: list[object] = []
        seen: set[int] = set()
        for item in (*getattr(node, "body", ()), *getattr(node, "declarations", ())):
            if not isinstance(item, (cy.HirClass, cy.HirProtocol)):
                continue
            marker = id(item)
            if marker in seen:
                continue
            seen.add(marker)
            items.append(item)
        return tuple(items)

    def adapt_function(
        self,
        node: object,
        *,
        module: str | None = None,
        name: str | None = None,
        owner_class: str | None = None,
    ) -> FunctionDef:
        if not isinstance(node, cy.HirFunction):
            raise UnsupportedHIRNode(node)
        params = tuple(self.adapt_param(param) for param in node.params)
        if owner_class is not None:
            params = self._adapt_method_params(node, params, owner_class)
        return FunctionDef(
            name=name or node.name,
            params=params,
            body=tuple(self.adapt_stmts(node.body)),
            return_annotation=self.adapt_type(node.return_type),
            module=module,
            type_params=tuple(param.name for param in node.generic_params),
            type_param_bounds={
                param.name: self.adapt_type(param.constraint)
                for param in node.generic_params
                if param.constraint is not None
            },
            type_param_defaults={
                param.name: self.adapt_type(param.default)
                for param in node.generic_params
                if param.default is not None
            },
            generic_bindings=self._adapt_generic_bindings(node),
            declared_effects=self._adapt_declared_effects(node),
            external=bool(
                getattr(node, "is_ellipsis_body", False)
                or (
                    getattr(node, "is_interface_abi", False)
                    and bool(node.params)
                    and node.params[0].name == "self"
                )
            ),
            declared_return_param=self._adapt_return_param(node),
            declared_return_param_contained=self._adapt_return_param_contained(node),
            declared_return_param_field=self._adapt_return_param_field(node),
            declared_return_param_field_path=self._adapt_return_param_field_path(node),
            declared_return_param_field_index=self._adapt_return_param_field_index(node),
            declared_return_param_field_index_param=self._adapt_return_param_field_index_param(node),
            declared_return_param_field_index_param_field=self._adapt_return_param_field_index_param_field(node),
            declared_return_param_field_index_field=self._adapt_return_param_field_index_field(node),
            declared_return_param_contained_field=self._adapt_return_param_contained_field(node),
            declared_return_param_index=self._adapt_return_param_index(node),
            declared_return_param_index_param=self._adapt_return_param_index_param(node),
            declared_return_param_index_param_field=self._adapt_return_param_index_param_field(node),
            declared_return_param_index_field=self._adapt_return_param_index_field(node),
            declared_return_deref_param=self._adapt_return_deref_param(node),
            declared_param_field_writes=self._adapt_param_field_writes(node, "_typeflow_param_field_writes", "param_field_writes"),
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
            declared_maybe_param_field_index_field_writes=self._adapt_param_field_index_field_writes(
                node,
                "_typeflow_maybe_param_field_index_field_writes",
                "maybe_param_field_index_field_writes",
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
            declared_param_field_deletes=self._adapt_param_field_deletes(node),
            declared_param_index_deletes=self._adapt_param_index_deletes(node),
            declared_param_field_index_deletes=self._adapt_param_field_index_deletes(node),
            declared_param_index_field_deletes=self._adapt_param_index_field_deletes(node),
            declared_param_field_index_field_deletes=self._adapt_param_field_index_field_deletes(node),
            declared_maybe_param_deletes=self._adapt_param_deletes(node),
            declared_maybe_param_field_deletes=self._adapt_param_field_deletes(node, maybe=True),
            declared_maybe_param_index_deletes=self._adapt_param_index_deletes(node, maybe=True),
            declared_maybe_param_field_index_deletes=self._adapt_param_field_index_deletes(node, maybe=True),
            declared_maybe_param_index_field_deletes=self._adapt_param_index_field_deletes(node, maybe=True),
            declared_maybe_param_field_index_field_deletes=self._adapt_param_field_index_field_deletes(
                node,
                maybe=True,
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
            declared_global_writes=self._adapt_global_writes(node),
            declared_maybe_global_writes=self._adapt_global_writes(
                node,
                "_typeflow_maybe_global_writes",
                "maybe_global_writes",
            ),
        )

    def _adapt_method_params(
        self,
        node: object,
        params: tuple[FunctionParam, ...],
        owner_class: str,
    ) -> tuple[FunctionParam, ...]:
        if not params or params[0].name != "self" or params[0].annotation is not None:
            return params
        return (FunctionParam("self", owner_class, params[0].default), *params[1:])

    def adapt_class(self, node: object, *, module: str | None = None) -> ClassDef:
        if not isinstance(node, cy.HirClass):
            raise UnsupportedHIRNode(node)
        fields = []
        methods = []
        associated_types: dict[str, str | None] = {}
        resolved_associated_types = getattr(node, "_associated_type_bindings", None)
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
        if resolved_associated_types is not None:
            associated_types.update(
                {
                    name: self.adapt_type(annotation)
                    for name, annotation in resolved_associated_types.items()
                }
            )
        known_fields = {field.name for field in fields}
        for name, annotation in getattr(node, "_field_types", {}).items():
            if name in known_fields:
                continue
            fields.append(FieldDef(name, self.adapt_type(annotation) or "unknown"))
            known_fields.add(name)
        fields.extend(self._constructor_field_defs(node, known_fields))
        bases = tuple(self.adapt_type(base) for base in (node.base_types or ([node.base_type] if node.base_type else [])))
        implements = tuple(self.adapt_type(base) for base in node.protocol_impls)
        return ClassDef(
            node.name,
            fields=tuple(fields),
            methods=tuple(methods),
            bases=bases,
            implements=implements,
            associated_types=associated_types,
            type_params=tuple(param.name for param in getattr(node, "generic_params", ())),
            type_param_bounds={
                param.name: self.adapt_type(param.constraint)
                for param in getattr(node, "generic_params", ())
                if param.constraint is not None
            },
            type_param_defaults={
                param.name: self.adapt_type(param.default)
                for param in getattr(node, "generic_params", ())
                if param.default is not None
            },
            module=module,
        )

    def _constructor_field_defs(self, node: object, known_fields: set[str]) -> tuple[FieldDef, ...]:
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
                field = self._constructor_field_def_from_stmt(stmt, param_types, known_fields)
                if field is None:
                    continue
                fields.append(field)
                known_fields.add(field.name)
        return tuple(fields)

    def _constructor_field_def_from_stmt(
        self,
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

    def _constructor_field_value_type(
        self,
        value: object,
        param_types: dict[str, str | None],
    ) -> str | None:
        if isinstance(value, cy.HirNameRef) and value.name in param_types:
            return param_types[value.name]
        resolved = self.adapt_type(getattr(value, "resolved_type", None))
        if resolved is not None:
            return resolved
        if isinstance(value, cy.HirNewExpr):
            return self.adapt_type(value.target_type)
        if isinstance(value, cy.HirGenericClassConsExpr):
            resolved_name = self.adapt_type(getattr(value, "resolved_type", None))
            if resolved_name is not None and "Unresolved_" not in resolved_name:
                return resolved_name
            return self._generic_class_name(value.class_name, value.type_args)
        return None

    def _method_source_name(self, node: object) -> str:
        if not isinstance(node, cy.HirFunction):
            raise UnsupportedHIRNode(node)
        return getattr(node, "source_name", None) or node.name

    def adapt_protocol(self, node: object, *, module: str | None = None) -> InterfaceDef:
        if not isinstance(node, cy.HirProtocol):
            raise UnsupportedHIRNode(node)
        associated_types = {
            associated.name: self.adapt_type(associated.type_annotation) if associated.type_annotation is not None else None
            for associated in getattr(node, "_all_associated_types", node.associated_types)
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
                        param.name: self.adapt_type(param.constraint)
                        for param in method.generic_params
                        if param.constraint is not None
                    },
                    type_param_defaults={
                        param.name: self.adapt_type(param.default)
                        for param in method.generic_params
                        if param.default is not None
                    },
                    generic_bindings=self._adapt_generic_bindings(method),
                    declared_effects=self._adapt_declared_effects(method),
                    declared_return_param=self._adapt_return_param(method),
                    declared_return_param_contained=self._adapt_return_param_contained(method),
                    declared_return_param_field=self._adapt_return_param_field(method),
                    declared_return_param_field_path=self._adapt_return_param_field_path(method),
                    declared_return_param_field_index=self._adapt_return_param_field_index(method),
                    declared_return_param_field_index_param=self._adapt_return_param_field_index_param(method),
                    declared_return_param_field_index_param_field=self._adapt_return_param_field_index_param_field(method),
                    declared_return_param_field_index_field=self._adapt_return_param_field_index_field(method),
                    declared_return_param_contained_field=self._adapt_return_param_contained_field(method),
                    declared_return_param_index=self._adapt_return_param_index(method),
                    declared_return_param_index_param=self._adapt_return_param_index_param(method),
                    declared_return_param_index_param_field=self._adapt_return_param_index_param_field(method),
                    declared_return_param_index_field=self._adapt_return_param_index_field(method),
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
                    declared_param_field_index_field_writes=self._adapt_param_field_index_field_writes(
                        method,
                        "_typeflow_param_field_index_field_writes",
                        "param_field_index_field_writes",
                    ),
                    declared_maybe_param_field_index_field_writes=self._adapt_param_field_index_field_writes(
                        method,
                        "_typeflow_maybe_param_field_index_field_writes",
                        "maybe_param_field_index_field_writes",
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
                    declared_param_field_deletes=self._adapt_param_field_deletes(method),
                    declared_param_index_deletes=self._adapt_param_index_deletes(method),
                    declared_param_field_index_deletes=self._adapt_param_field_index_deletes(method),
                    declared_param_index_field_deletes=self._adapt_param_index_field_deletes(method),
                    declared_param_field_index_field_deletes=self._adapt_param_field_index_field_deletes(method),
                    declared_maybe_param_deletes=self._adapt_param_deletes(method),
                    declared_maybe_param_field_deletes=self._adapt_param_field_deletes(method, maybe=True),
                    declared_maybe_param_index_deletes=self._adapt_param_index_deletes(method, maybe=True),
                    declared_maybe_param_field_index_deletes=self._adapt_param_field_index_deletes(
                        method,
                        maybe=True,
                    ),
                    declared_maybe_param_index_field_deletes=self._adapt_param_index_field_deletes(
                        method,
                        maybe=True,
                    ),
                    declared_maybe_param_field_index_field_deletes=self._adapt_param_field_index_field_deletes(
                        method,
                        maybe=True,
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
            for method in getattr(node, "_all_methods", node.methods)
        )
        bases = tuple(self.adapt_type(base) for base in node.base_types)
        return InterfaceDef(node.name, methods=methods, associated_types=associated_types, bases=bases, module=module)

    def _qualify_owner_associated_type_function_annotations(
        self,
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
        self,
        annotation: str | None,
        owner_ref: str,
        associated_names: set[str],
    ) -> str | None:
        if annotation is None:
            return None
        try:
            typ = parse_type(annotation)
        except ValueError:
            return f"{owner_ref}.{annotation}" if annotation in associated_names else annotation
        return str(self._qualify_owner_associated_type_key(typ, owner_ref, associated_names))

    def _qualify_owner_associated_type_key(
        self,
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
                self._qualify_owner_associated_type_key(arg, owner_ref, associated_names)
                for arg in typ.args
            ),
            module=typ.module,
        )

    def adapt_param(self, node: object) -> FunctionParam:
        if not isinstance(node, cy.HirParam):
            raise UnsupportedHIRNode(node)
        return FunctionParam(
            node.name,
            self.adapt_type(node.type_annotation),
            self.adapt_expr(node.default) if node.default is not None else None,
            bool(getattr(node, "is_args", False)),
            bool(getattr(node, "is_kwargs", False)),
        )

    def _adapt_declared_effects(self, node: object) -> EffectSet | None:
        raw = (
            getattr(node, "_typeflow_declared_effects", None)
            or getattr(node, "_typeflow_effects", None)
            or getattr(node, "declared_effects", None)
        )
        if raw is None:
            return None
        if isinstance(raw, EffectSet):
            return raw

        def values(name: str) -> frozenset[int]:
            if isinstance(raw, dict):
                source = raw.get(name, ())
            else:
                source = getattr(raw, name, ())
            return frozenset(self._adapt_param_index(node, value) for value in source)

        if isinstance(raw, dict):
            raises_stop_iteration = bool(raw.get("raises_stop_iteration", False))
        else:
            raises_stop_iteration = bool(getattr(raw, "raises_stop_iteration", False))
        return EffectSet(
            mutates_params=values("mutates_params"),
            escapes_params=values("escapes_params"),
            consumes_params=values("consumes_params"),
            deletes_params=values("deletes_params"),
            raises_stop_iteration=raises_stop_iteration,
        )

    def _adapt_generic_bindings(self, node: object) -> dict[str, str]:
        raw = getattr(node, "_typeflow_generic_bindings", None)
        if raw is None:
            raw = getattr(node, "generic_bindings", None)
        if raw is None:
            return {}
        if hasattr(raw, "items"):
            items = raw.items()
        else:
            items = raw
        bindings: dict[str, str] = {}
        for item in items:
            if isinstance(item, dict):
                name = item.get("name", item.get("param", item.get("type_param")))
                annotation = item.get("annotation", item.get("type"))
            else:
                name, annotation = item
            if name is None or annotation is None:
                raise UnsupportedHIRNode(node)
            bindings[str(name)] = self._adapt_type_name(annotation)
        return bindings

    def _adapt_return_param_field(self, node: object) -> tuple[int, str] | None:
        raw = getattr(node, "_typeflow_return_param_field", None) or getattr(node, "return_param_field", None)
        if raw is None:
            return None
        if isinstance(raw, str):
            param, field = self._delete_param_field(raw)
        elif isinstance(raw, dict):
            param = raw.get("param", raw.get("param_name"))
            field = raw.get("field")
        else:
            param, field = raw
        if param is None or field is None:
            raise UnsupportedHIRNode(node)
        return self._adapt_param_index(node, param), str(field)

    def _adapt_return_param_field_path(self, node: object) -> tuple[int, tuple[str, ...]] | None:
        raw = getattr(node, "_typeflow_return_param_field_path", None)
        if raw is None:
            raw = getattr(node, "return_param_field_path", None)
        if raw is None:
            return None
        if isinstance(raw, str):
            param, path = self._delete_param_field(raw)
        elif isinstance(raw, dict):
            param = raw.get("param", raw.get("param_name"))
            path = raw.get("path", raw.get("fields", raw.get("field_path", raw.get("field"))))
        else:
            param, path = raw
        if param is None or path is None:
            raise UnsupportedHIRNode(node)
        return self._adapt_param_index(node, param), self._adapt_field_path(path)

    def _adapt_field_path(self, value: object) -> tuple[str, ...]:
        if isinstance(value, str):
            return tuple(part for part in value.split(".") if part)
        return tuple(str(part) for part in value)

    def _adapt_return_param_field_index(self, node: object) -> tuple[int, tuple[str, ...], object] | None:
        raw = getattr(node, "_typeflow_return_param_field_index", None)
        if raw is None:
            raw = getattr(node, "return_param_field_index", None)
        if raw is None:
            return None
        if isinstance(raw, str):
            param, path, index = self._delete_param_field_index(raw)
        elif isinstance(raw, dict):
            param = raw.get("param", raw.get("param_name"))
            path = raw.get("path", raw.get("fields", raw.get("field_path", raw.get("field"))))
            index = raw.get("index")
        else:
            param, path, index = raw
        if param is None or path is None:
            raise UnsupportedHIRNode(node)
        marker = self._compact_index_marker(index) if isinstance(raw, str) else self._effect_index_marker(index)
        return self._adapt_param_index(node, param), self._adapt_field_path(path), marker

    def _adapt_return_param_field_index_param(self, node: object) -> tuple[int, tuple[str, ...], int] | None:
        raw = getattr(node, "_typeflow_return_param_field_index_param", None)
        if raw is None:
            raw = getattr(node, "return_param_field_index_param", None)
        if raw is None:
            return None
        if isinstance(raw, str):
            param, path, index_param = self._delete_param_field_index_param(raw)
        elif isinstance(raw, dict):
            param = raw.get("param", raw.get("param_name"))
            path = raw.get("path", raw.get("fields", raw.get("field_path", raw.get("field"))))
            index_param = raw.get("index_param", raw.get("index_param_name", raw.get("index_param_index")))
        else:
            param, path, index_param = raw
        if param is None or path is None or index_param is None:
            raise UnsupportedHIRNode(node)
        return self._adapt_param_index(node, param), self._adapt_field_path(path), self._adapt_param_index(node, index_param)

    def _adapt_return_param_field_index_param_field(
        self,
        node: object,
    ) -> tuple[int, tuple[str, ...], int, tuple[str, ...]] | None:
        raw = getattr(node, "_typeflow_return_param_field_index_param_field", None)
        if raw is None:
            raw = getattr(node, "return_param_field_index_param_field", None)
        if raw is None:
            return None
        if isinstance(raw, str):
            param, path, index_param, field_path = self._delete_param_field_index_param_field(raw)
        elif isinstance(raw, dict):
            param = raw.get("param", raw.get("param_name"))
            path = raw.get("path", raw.get("fields", raw.get("field_path", raw.get("field"))))
            index_param = raw.get("index_param", raw.get("index_param_name", raw.get("index_param_index")))
            field_path = raw.get(
                "result_path",
                raw.get("result_fields", raw.get("result_field_path", raw.get("result_field"))),
            )
        else:
            param, path, index_param, field_path = raw
        if param is None or path is None or index_param is None or field_path is None:
            raise UnsupportedHIRNode(node)
        return (
            self._adapt_param_index(node, param),
            self._adapt_field_path(path),
            self._adapt_param_index(node, index_param),
            self._adapt_field_path(field_path),
        )

    def _adapt_return_param_field_index_field(
        self,
        node: object,
    ) -> tuple[int, tuple[str, ...], object, tuple[str, ...]] | None:
        raw = getattr(node, "_typeflow_return_param_field_index_field", None)
        if raw is None:
            raw = getattr(node, "return_param_field_index_field", None)
        if raw is None:
            return None
        if isinstance(raw, str):
            param, path, index, field_path = self._delete_param_field_index_field(raw)
        elif isinstance(raw, dict):
            param = raw.get("param", raw.get("param_name"))
            path = raw.get("path", raw.get("fields", raw.get("field_path", raw.get("field"))))
            index = raw.get("index")
            field_path = raw.get(
                "result_path",
                raw.get("result_fields", raw.get("result_field_path", raw.get("result_field"))),
            )
        else:
            param, path, index, field_path = raw
        if param is None or path is None or field_path is None:
            raise UnsupportedHIRNode(node)
        return (
            self._adapt_param_index(node, param),
            self._adapt_field_path(path),
            self._compact_index_marker(index) if isinstance(raw, str) else self._effect_index_marker(index),
            self._adapt_field_path(field_path),
        )

    def _adapt_return_param_contained_field(self, node: object) -> tuple[int, str] | None:
        raw = getattr(node, "_typeflow_return_param_contained_field", None)
        if raw is None:
            raw = getattr(node, "return_param_contained_field", None)
        if raw is None:
            return None
        if isinstance(raw, str):
            param, field = self._delete_param_field(raw)
        elif isinstance(raw, dict):
            param = raw.get("param", raw.get("param_name"))
            field = raw.get("field")
        else:
            param, field = raw
        if param is None or field is None:
            raise UnsupportedHIRNode(node)
        return self._adapt_param_index(node, param), str(field)

    def _adapt_return_param(self, node: object) -> int | None:
        raw = getattr(node, "_typeflow_return_param", None)
        if raw is None:
            raw = getattr(node, "return_param", None)
        if raw is None:
            return None
        return self._adapt_param_index(node, raw)

    def _adapt_return_param_contained(self, node: object) -> int | None:
        raw = getattr(node, "_typeflow_return_param_contained", None)
        if raw is None:
            raw = getattr(node, "return_param_contained", None)
        if raw is None:
            return None
        return self._adapt_param_index(node, raw)

    def _adapt_return_param_index(self, node: object) -> tuple[int, object] | None:
        raw = getattr(node, "_typeflow_return_param_index", None)
        if raw is None:
            raw = getattr(node, "return_param_index", None)
        if raw is None:
            return None
        if isinstance(raw, str):
            param, index = self._delete_param_index(raw)
        elif isinstance(raw, dict):
            param = raw.get("param", raw.get("param_name"))
            index = raw.get("index")
        else:
            param, index = raw
        if param is None:
            raise UnsupportedHIRNode(node)
        marker = self._compact_index_marker(index) if isinstance(raw, str) else self._effect_index_marker(index)
        return self._adapt_param_index(node, param), marker

    def _adapt_return_param_index_param(self, node: object) -> tuple[int, int] | None:
        raw = getattr(node, "_typeflow_return_param_index_param", None)
        if raw is None:
            raw = getattr(node, "return_param_index_param", None)
        if raw is None:
            return None
        if isinstance(raw, str):
            param, index_param = self._delete_param_index_param(raw)
        elif isinstance(raw, dict):
            param = raw.get("param", raw.get("param_name"))
            index_param = raw.get("index_param", raw.get("index_param_name", raw.get("index_param_index")))
        else:
            param, index_param = raw
        if param is None or index_param is None:
            raise UnsupportedHIRNode(node)
        return self._adapt_param_index(node, param), self._adapt_param_index(node, index_param)

    def _adapt_return_param_index_param_field(self, node: object) -> tuple[int, int, tuple[str, ...]] | None:
        raw = getattr(node, "_typeflow_return_param_index_param_field", None)
        if raw is None:
            raw = getattr(node, "return_param_index_param_field", None)
        if raw is None:
            return None
        if isinstance(raw, str):
            param, index_param, path = self._delete_param_index_param_field(raw)
        elif isinstance(raw, dict):
            param = raw.get("param", raw.get("param_name"))
            index_param = raw.get("index_param", raw.get("index_param_name", raw.get("index_param_index")))
            path = raw.get("path", raw.get("fields", raw.get("field_path", raw.get("field"))))
        else:
            param, index_param, path = raw
        if param is None or index_param is None or path is None:
            raise UnsupportedHIRNode(node)
        return self._adapt_param_index(node, param), self._adapt_param_index(node, index_param), self._adapt_field_path(path)

    def _adapt_return_param_index_field(self, node: object) -> tuple[int, object, tuple[str, ...]] | None:
        raw = getattr(node, "_typeflow_return_param_index_field", None)
        if raw is None:
            raw = getattr(node, "return_param_index_field", None)
        if raw is None:
            return None
        if isinstance(raw, str):
            param, index, path = self._delete_param_index_field(raw)
        elif isinstance(raw, dict):
            param = raw.get("param", raw.get("param_name"))
            index = raw.get("index")
            path = raw.get("path", raw.get("fields", raw.get("field_path", raw.get("field"))))
        else:
            param, index, path = raw
        if param is None or path is None:
            raise UnsupportedHIRNode(node)
        marker = self._compact_index_marker(index) if isinstance(raw, str) else self._effect_index_marker(index)
        return self._adapt_param_index(node, param), marker, self._adapt_field_path(path)

    def _adapt_return_deref_param(self, node: object) -> int | None:
        raw = getattr(node, "_typeflow_return_deref_param", None)
        if raw is None:
            raw = getattr(node, "return_deref_param", None)
        if raw is None:
            return None
        return self._adapt_param_index(node, raw)

    def _adapt_param_field_writes(self, node: object, private_name: str, public_name: str) -> dict[tuple[int, str], str]:
        raw = getattr(node, private_name, None)
        if raw is None:
            raw = getattr(node, public_name, None)
        if raw is None:
            return {}
        if isinstance(raw, dict):
            items = []
            for key, annotation in raw.items():
                if isinstance(key, tuple):
                    param, field = key
                else:
                    param, field = str(key).split(".", 1)
                items.append((param, field, annotation))
        else:
            items = raw
        writes: dict[tuple[int, str], str] = {}
        for item in items:
            if isinstance(item, dict):
                param = item.get("param", item.get("param_name"))
                field = item.get("field")
                annotation = item.get("annotation", item.get("type"))
            else:
                param, field, annotation = item
            if param is None or field is None or annotation is None:
                raise UnsupportedHIRNode(node)
            writes[(self._adapt_param_index(node, param), str(field))] = str(annotation)
        return writes

    def _adapt_param_index_writes(self, node: object, private_name: str, public_name: str) -> dict[tuple[int, object], str]:
        raw = getattr(node, private_name, None)
        if raw is None:
            raw = getattr(node, public_name, None)
        if raw is None:
            return {}
        if isinstance(raw, dict):
            items = []
            for key, annotation in raw.items():
                if isinstance(key, tuple):
                    param, index = key
                else:
                    param, index = str(key).split("[", 1)
                    index = self._compact_index_marker(index.removesuffix("]"))
                items.append((param, index, annotation))
        else:
            items = raw
        writes: dict[tuple[int, object], str] = {}
        for item in items:
            if isinstance(item, dict):
                param = item.get("param", item.get("param_name"))
                index = self._effect_index_marker(item.get("index"))
                annotation = item.get("annotation", item.get("type"))
            else:
                param, index, annotation = item
                index = self._effect_index_marker(index)
            if param is None or annotation is None:
                raise UnsupportedHIRNode(node)
            writes[(self._adapt_param_index(node, param), index)] = str(annotation)
        return writes

    def _adapt_param_field_index_writes(
        self,
        node: object,
        private_name: str,
        public_name: str,
    ) -> dict[tuple[int, tuple[str, ...], object], str]:
        raw = getattr(node, private_name, None)
        if raw is None:
            raw = getattr(node, public_name, None)
        if raw is None:
            return {}
        if isinstance(raw, dict):
            items = [
                (*self._delete_param_field_index_for_effect(str(key)), annotation)
                for key, annotation in raw.items()
            ]
        else:
            items = raw
        writes: dict[tuple[int, tuple[str, ...], object], str] = {}
        for item in items:
            if isinstance(item, dict):
                param = item.get("param", item.get("param_name"))
                path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
                index = self._effect_index_marker(item.get("index"))
                annotation = item.get("annotation", item.get("type"))
            else:
                param, path, index, annotation = item
                index = self._effect_index_marker(index)
            if param is None or path is None or annotation is None:
                raise UnsupportedHIRNode(node)
            writes[(self._adapt_param_index(node, param), self._adapt_field_path(path), index)] = str(annotation)
        return writes

    def _adapt_param_index_field_writes(
        self,
        node: object,
        private_name: str,
        public_name: str,
    ) -> dict[tuple[int, object, tuple[str, ...]], str]:
        raw = getattr(node, private_name, None)
        if raw is None:
            raw = getattr(node, public_name, None)
        if raw is None:
            return {}
        if isinstance(raw, dict):
            items = [
                (*self._delete_param_index_field_for_effect(str(key)), annotation)
                for key, annotation in raw.items()
            ]
        else:
            items = raw
        writes: dict[tuple[int, object, tuple[str, ...]], str] = {}
        for item in items:
            if isinstance(item, dict):
                param = item.get("param", item.get("param_name"))
                index = self._effect_index_marker(item.get("index"))
                path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
                annotation = item.get("annotation", item.get("type"))
            else:
                param, index, path, annotation = item
                index = self._effect_index_marker(index)
            if param is None or path is None or annotation is None:
                raise UnsupportedHIRNode(node)
            writes[(self._adapt_param_index(node, param), index, self._adapt_field_path(path))] = str(annotation)
        return writes

    def _adapt_param_field_index_field_writes(
        self,
        node: object,
        private_name: str,
        public_name: str,
    ) -> dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], str]:
        raw = getattr(node, private_name, None)
        if raw is None:
            raw = getattr(node, public_name, None)
        if raw is None:
            return {}
        if isinstance(raw, dict):
            items = [
                (*self._delete_param_field_index_field_for_effect(str(key)), annotation)
                for key, annotation in raw.items()
            ]
        else:
            items = raw
        writes: dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], str] = {}
        for item in items:
            if isinstance(item, dict):
                param = item.get("param", item.get("param_name"))
                container_path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
                index = self._effect_index_marker(item.get("index"))
                field_path = item.get(
                    "result_path",
                    item.get("result_fields", item.get("result_field_path", item.get("result_field"))),
                )
                annotation = item.get("annotation", item.get("type"))
            else:
                param, container_path, index, field_path, annotation = item
                index = self._effect_index_marker(index)
            if param is None or container_path is None or field_path is None or annotation is None:
                raise UnsupportedHIRNode(node)
            writes[
                (
                    self._adapt_param_index(node, param),
                    self._adapt_field_path(container_path),
                    index,
                    self._adapt_field_path(field_path),
                )
            ] = str(annotation)
        return writes

    def _adapt_param_deletes(self, node: object) -> frozenset[int]:
        raw = getattr(node, "_typeflow_maybe_param_deletes", None)
        if raw is None:
            raw = getattr(node, "maybe_param_deletes", None)
        if raw is None:
            return frozenset()
        return frozenset(self._adapt_param_index(node, item) for item in raw)

    def _adapt_param_field_deletes(self, node: object, *, maybe: bool = False) -> frozenset[tuple[int, tuple[str, ...]]]:
        raw = getattr(node, "_typeflow_maybe_param_field_deletes" if maybe else "_typeflow_param_field_deletes", None)
        if raw is None:
            raw = getattr(node, "maybe_param_field_deletes" if maybe else "param_field_deletes", None)
        if raw is None:
            return frozenset()
        deletes: set[tuple[int, tuple[str, ...]]] = set()
        for item in self._delete_items(raw):
            if isinstance(item, str):
                param, path = self._delete_param_field(item)
            elif isinstance(item, dict):
                param = item.get("param", item.get("param_name"))
                path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
            else:
                param, path = item
            if param is None or path is None:
                raise UnsupportedHIRNode(node)
            deletes.add((self._adapt_param_index(node, param), self._adapt_field_path(path)))
        return frozenset(deletes)

    def _adapt_param_index_deletes(self, node: object, *, maybe: bool = False) -> frozenset[tuple[int, object]]:
        raw = getattr(node, "_typeflow_maybe_param_index_deletes" if maybe else "_typeflow_param_index_deletes", None)
        if raw is None:
            raw = getattr(node, "maybe_param_index_deletes" if maybe else "param_index_deletes", None)
        if raw is None:
            return frozenset()
        deletes: set[tuple[int, object]] = set()
        for item in self._delete_items(raw):
            if isinstance(item, str):
                param, index = self._delete_param_index_for_effect(item)
            elif isinstance(item, dict):
                param = item.get("param", item.get("param_name"))
                index = self._effect_index_marker(item.get("index"))
            else:
                param, index = item
                index = self._effect_index_marker(index)
            if param is None:
                raise UnsupportedHIRNode(node)
            deletes.add((self._adapt_param_index(node, param), index))
        return frozenset(deletes)

    def _adapt_param_field_index_deletes(
        self,
        node: object,
        *,
        maybe: bool = False,
    ) -> frozenset[tuple[int, tuple[str, ...], object]]:
        raw = getattr(
            node,
            "_typeflow_maybe_param_field_index_deletes" if maybe else "_typeflow_param_field_index_deletes",
            None,
        )
        if raw is None:
            raw = getattr(node, "maybe_param_field_index_deletes" if maybe else "param_field_index_deletes", None)
        if raw is None:
            return frozenset()
        deletes: set[tuple[int, tuple[str, ...], object]] = set()
        for item in self._delete_items(raw):
            if isinstance(item, str):
                param, path, index = self._delete_param_field_index_for_effect(item)
            elif isinstance(item, dict):
                param = item.get("param", item.get("param_name"))
                path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
                index = self._effect_index_marker(item.get("index"))
            else:
                param, path, index = item
                index = self._effect_index_marker(index)
            if param is None or path is None:
                raise UnsupportedHIRNode(node)
            deletes.add((self._adapt_param_index(node, param), self._adapt_field_path(path), index))
        return frozenset(deletes)

    def _adapt_param_index_field_deletes(
        self,
        node: object,
        *,
        maybe: bool = False,
    ) -> frozenset[tuple[int, object, tuple[str, ...]]]:
        raw = getattr(
            node,
            "_typeflow_maybe_param_index_field_deletes" if maybe else "_typeflow_param_index_field_deletes",
            None,
        )
        if raw is None:
            raw = getattr(node, "maybe_param_index_field_deletes" if maybe else "param_index_field_deletes", None)
        if raw is None:
            return frozenset()
        deletes: set[tuple[int, object, tuple[str, ...]]] = set()
        for item in self._delete_items(raw):
            if isinstance(item, str):
                param, index, path = self._delete_param_index_field_for_effect(item)
            elif isinstance(item, dict):
                param = item.get("param", item.get("param_name"))
                index = self._effect_index_marker(item.get("index"))
                path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
            else:
                param, index, path = item
                index = self._effect_index_marker(index)
            if param is None or path is None:
                raise UnsupportedHIRNode(node)
            deletes.add((self._adapt_param_index(node, param), index, self._adapt_field_path(path)))
        return frozenset(deletes)

    def _adapt_param_field_index_field_deletes(
        self,
        node: object,
        *,
        maybe: bool = False,
    ) -> frozenset[tuple[int, tuple[str, ...], object, tuple[str, ...]]]:
        raw = getattr(
            node,
            "_typeflow_maybe_param_field_index_field_deletes" if maybe else "_typeflow_param_field_index_field_deletes",
            None,
        )
        if raw is None:
            raw = getattr(
                node,
                "maybe_param_field_index_field_deletes" if maybe else "param_field_index_field_deletes",
                None,
            )
        if raw is None:
            return frozenset()
        deletes: set[tuple[int, tuple[str, ...], object, tuple[str, ...]]] = set()
        for item in self._delete_items(raw):
            if isinstance(item, str):
                param, container_path, index, field_path = self._delete_param_field_index_field_for_effect(item)
            elif isinstance(item, dict):
                param = item.get("param", item.get("param_name"))
                container_path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
                index = self._effect_index_marker(item.get("index"))
                field_path = item.get(
                    "result_path",
                    item.get("result_fields", item.get("result_field_path", item.get("result_field"))),
                )
            else:
                param, container_path, index, field_path = item
                index = self._effect_index_marker(index)
            if param is None or container_path is None or field_path is None:
                raise UnsupportedHIRNode(node)
            deletes.add(
                (
                    self._adapt_param_index(node, param),
                    self._adapt_field_path(container_path),
                    index,
                    self._adapt_field_path(field_path),
                )
            )
        return frozenset(deletes)

    def _delete_items(self, raw: object) -> object:
        if isinstance(raw, dict):
            return raw.keys()
        if isinstance(raw, str):
            return (raw,)
        return raw

    def _delete_param_field(self, item: str) -> tuple[str, str]:
        param, path = item.split(".", 1)
        return param, path

    def _delete_param_index(self, item: str) -> tuple[str, str]:
        param, index = item.split("[", 1)
        return param, index.removesuffix("]")

    def _delete_param_index_for_effect(self, item: str) -> tuple[str, object]:
        param, index = self._delete_param_index(item)
        return param, self._compact_index_marker(index)

    def _delete_param_field_index(self, item: str) -> tuple[str, str, str]:
        owner, index = item.rsplit("[", 1)
        param, path = owner.split(".", 1)
        return param, path, index.removesuffix("]")

    def _delete_param_field_index_for_effect(self, item: str) -> tuple[str, str, object]:
        param, path, index = self._delete_param_field_index(item)
        return param, path, self._compact_index_marker(index)

    def _delete_param_field_index_param(self, item: str) -> tuple[str, str, str]:
        param, path, index_param = self._delete_param_field_index(item)
        return param, path, self._dynamic_index_param(index_param)

    def _delete_param_index_field(self, item: str) -> tuple[str, str, str]:
        param, rest = item.split("[", 1)
        index, path = rest.split("].", 1)
        return param, index, path

    def _delete_param_index_field_for_effect(self, item: str) -> tuple[str, object, str]:
        param, index, path = self._delete_param_index_field(item)
        return param, self._compact_index_marker(index), path

    def _delete_param_index_param(self, item: str) -> tuple[str, str]:
        param, index_param = self._delete_param_index(item)
        return param, self._dynamic_index_param(index_param)

    def _delete_param_index_param_field(self, item: str) -> tuple[str, str, str]:
        param, index_param, path = self._delete_param_index_field(item)
        return param, self._dynamic_index_param(index_param), path

    def _delete_param_field_index_field(self, item: str) -> tuple[str, str, str, str]:
        owner, rest = item.rsplit("[", 1)
        param, container_path = owner.split(".", 1)
        index, field_path = rest.split("].", 1)
        return param, container_path, index, field_path

    def _delete_param_field_index_field_for_effect(self, item: str) -> tuple[str, str, object, str]:
        param, container_path, index, field_path = self._delete_param_field_index_field(item)
        return param, container_path, self._compact_index_marker(index), field_path

    def _delete_param_field_index_param_field(self, item: str) -> tuple[str, str, str, str]:
        param, container_path, index_param, field_path = self._delete_param_field_index_field(item)
        return param, container_path, self._dynamic_index_param(index_param), field_path

    def _effect_index_marker(self, index: object) -> object:
        if not isinstance(index, str):
            return index
        prefix = "param:"
        if index.startswith(prefix):
            if len(index) == len(prefix):
                raise ValueError("dynamic index-param shorthand must use [param:<name>]")
            return Name(index[len(prefix) :])
        return index

    def _compact_index_marker(self, index: object) -> object:
        marker = self._effect_index_marker(index)
        if not isinstance(marker, str):
            return marker
        text = marker.strip()
        if text and (text.isdecimal() or (text[0] == "-" and text[1:].isdecimal())):
            return int(text)
        return marker

    def _dynamic_index_param(self, index: str) -> str:
        prefix = "param:"
        if not index.startswith(prefix) or len(index) == len(prefix):
            raise ValueError("dynamic index-param shorthand must use [param:<name>]")
        return index[len(prefix) :]

    def _adapt_return_field_writes(self, node: object, private_name: str, public_name: str) -> dict[str, Any]:
        raw = getattr(node, private_name, None)
        if raw is None:
            raw = getattr(node, public_name, None)
        if raw is None:
            return {}
        if isinstance(raw, dict):
            return {str(field): self._adapt_return_field_spec(annotation) for field, annotation in raw.items()}
        writes: dict[str, Any] = {}
        for item in raw:
            if isinstance(item, dict):
                field = item.get("field")
                annotation = item.get("annotation", item.get("type"))
                nested = item.get("fields") or item.get("field_writes") or item.get("return_field_writes")
                if field is None:
                    raise UnsupportedHIRNode(node)
                if nested is not None:
                    spec: dict[str, Any] = {"fields": self._adapt_return_field_writes_from_raw(nested)}
                    if annotation is not None:
                        spec["annotation"] = str(annotation)
                    writes[str(field)] = spec
                    continue
            else:
                field, annotation = item
            if field is None or annotation is None:
                raise UnsupportedHIRNode(node)
            writes[str(field)] = str(annotation)
        return writes

    def _adapt_return_field_writes_from_raw(self, raw: object) -> dict[str, Any]:
        if isinstance(raw, dict):
            return {str(field): self._adapt_return_field_spec(annotation) for field, annotation in raw.items()}
        writes: dict[str, Any] = {}
        for item in raw:  # type: ignore[union-attr]
            if isinstance(item, dict):
                field = item.get("field")
                annotation = item.get("annotation", item.get("type"))
                nested = item.get("fields") or item.get("field_writes") or item.get("return_field_writes")
                if field is None:
                    raise UnsupportedHIRNode(item)
                if nested is not None:
                    spec: dict[str, Any] = {"fields": self._adapt_return_field_writes_from_raw(nested)}
                    if annotation is not None:
                        spec["annotation"] = str(annotation)
                    writes[str(field)] = spec
                    continue
                if annotation is None:
                    raise UnsupportedHIRNode(item)
                writes[str(field)] = str(annotation)
                continue
            field, annotation = item
            writes[str(field)] = str(annotation)
        return writes

    def _adapt_return_field_spec(self, item: object) -> Any:
        if isinstance(item, dict):
            result = dict(item)
            for key in ("fields", "field_writes", "return_field_writes"):
                if key in result:
                    result[key] = self._adapt_return_field_writes_from_raw(result[key])
            if "annotation" in result and result["annotation"] is not None:
                result["annotation"] = str(result["annotation"])
            if "type" in result and result["type"] is not None:
                result["type"] = str(result["type"])
            return result
        return str(item)

    def _adapt_global_writes(
        self,
        node: object,
        private_name: str = "_typeflow_global_writes",
        public_name: str = "global_writes",
    ) -> dict[str, str]:
        raw = getattr(node, private_name, None)
        if raw is None:
            raw = getattr(node, public_name, None)
        if raw is None:
            return {}
        if isinstance(raw, dict):
            return {str(name): str(annotation) for name, annotation in raw.items()}
        writes: dict[str, str] = {}
        for item in raw:
            if isinstance(item, dict):
                name = item.get("name")
                annotation = item.get("annotation", item.get("type"))
            else:
                name, annotation = item
            if name is None or annotation is None:
                raise UnsupportedHIRNode(node)
            writes[str(name)] = str(annotation)
        return writes

    def _adapt_param_index(self, node: object, param: object) -> int:
        if isinstance(param, int):
            return param
        if isinstance(param, str):
            for index, hir_param in enumerate(getattr(node, "params", ())):
                if getattr(hir_param, "name", None) == param:
                    return index
        raise UnsupportedHIRNode(node)

    def adapt_stmt(self, node: object) -> Stmt:
        if isinstance(node, cy.HirTypeAlias):
            return ExprStmt(Literal(None))
        if isinstance(node, cy.HirVarDecl):
            if self._compile_time_alias_kind(node) is not None:
                return ExprStmt(Literal(None))
            return VarDecl(node.name, self.adapt_expr(node.initializer) if node.initializer is not None else None, self.adapt_type(node.type_annotation))
        if isinstance(node, cy.HirFunction):
            return VarDecl(node.name, self._adapt_local_function_expr(node))
        if isinstance(node, cy.HirAssign):
            return self._adapt_assignment(node.target, node.value)
        if isinstance(node, cy.HirDel):
            return Del(self.adapt_expr(node.target))
        if isinstance(node, cy.HirGlobal):
            return GlobalDecl(tuple(node.names))
        if isinstance(node, cy.HirNonlocal):
            return NonlocalDecl(tuple(node.names))
        if isinstance(node, cy.HirReturn):
            return Return(self.adapt_expr(node.value) if node.value is not None else None)
        if isinstance(node, cy.HirExprStmt):
            return ExprStmt(self.adapt_expr(node.expr))
        if isinstance(node, cy.HirIf):
            return self._adapt_if(node)
        if isinstance(node, cy.HirWhile):
            return While(self.adapt_expr(node.cond), self.adapt_stmts(node.body))
        if isinstance(node, cy.HirFor):
            raw_targets = tuple(node.targets) if node.targets else (node.target,)
            targets = tuple(self._adapt_for_target(target) for target in raw_targets)
            return For(targets[0] if len(targets) == 1 else targets, self.adapt_expr(node.iterable), self.adapt_stmts(node.body))
        if isinstance(node, cy.HirBreak):
            return Break()
        if isinstance(node, cy.HirContinue):
            return Continue()
        if isinstance(node, cy.HirRaise):
            return Raise(self.adapt_expr(node.expr) if node.expr is not None else None)
        if isinstance(node, cy.HirTry):
            return Try(
                try_body=self.adapt_stmts(node.body),
                handlers=[
                    ExceptHandler(
                        self.adapt_stmts(body),
                        self._adapt_exception_type(exc_type),
                        as_name,
                        self._adapt_except_binding_annotation(node, index),
                    )
                    for index, (exc_type, as_name, body) in enumerate(node.except_clauses)
                ],
                finally_body=self.adapt_stmts(node.finally_body),
            )
        if isinstance(node, cy.HirMatch):
            return Match(
                self.adapt_expr(node.subject),
                [self._adapt_match_case(case) for case in node.cases],
            )
        if isinstance(node, cy.HirPass):
            return Pass()
        raise UnsupportedHIRNode(node)

    def _adapt_match_case(self, case: object) -> MatchCase:
        guard = self.adapt_expr(case.guard) if case.guard is not None else None
        if case.kind == "type":
            return MatchCase(
                self.adapt_stmts(case.body),
                type_name=self.adapt_type(case.pattern_type),
                guard=guard,
                bind_name=case.bind_name,
            )
        if case.kind == "literal":
            if case.pattern_expr is None:
                raise UnsupportedHIRNode(case)
            return MatchCase(
                self.adapt_stmts(case.body),
                literal=self.adapt_expr(case.pattern_expr),
                guard=guard,
                bind_name=case.bind_name,
            )
        if case.kind == "tuple":
            return MatchCase(
                self.adapt_stmts(case.body),
                tuple_pattern=tuple(self._adapt_match_pattern(element) for element in case.pattern_elements),
                guard=guard,
                bind_name=case.bind_name,
            )
        if case.kind == "class":
            return MatchCase(
                self.adapt_stmts(case.body),
                class_pattern=self._adapt_match_pattern(case),
                guard=guard,
            )
        if case.kind == "wildcard":
            return MatchCase(self.adapt_stmts(case.body), guard=guard, bind_name=case.bind_name)
        raise UnsupportedHIRNode(case)

    def _adapt_except_binding_annotation(self, node: object, index: int) -> str | None:
        decls = tuple(getattr(node, "_except_decls", ()) or ())
        if index >= len(decls):
            return None
        decl = decls[index]
        annotation = getattr(decl, "type_annotation", None) or getattr(decl, "resolved_type", None)
        return self.adapt_type(annotation)

    def _adapt_match_pattern(self, case: object) -> MatchPattern:
        if getattr(case, "guard", None) is not None:
            raise UnsupportedHIRNode(case)
        if getattr(case, "is_rest", False):
            return MatchPattern("rest", bind_name=case.bind_name)
        if case.kind == "wildcard":
            return MatchPattern("wildcard", bind_name=case.bind_name)
        if case.kind == "type":
            if case.pattern_type is None:
                raise UnsupportedHIRNode(case)
            return MatchPattern("type", type_name=self.adapt_type(case.pattern_type), bind_name=case.bind_name)
        if case.kind == "literal":
            if case.pattern_expr is None:
                raise UnsupportedHIRNode(case)
            return MatchPattern("literal", literal=self.adapt_expr(case.pattern_expr), bind_name=case.bind_name)
        if case.kind == "tuple":
            return MatchPattern(
                "tuple",
                elements=tuple(self._adapt_match_pattern(element) for element in case.pattern_elements),
                bind_name=case.bind_name,
            )
        if case.kind == "class":
            if case.pattern_type is None:
                raise UnsupportedHIRNode(case)
            if any(field.field_name is None for field in case.pattern_fields):
                raise UnsupportedHIRNode(case)
            return MatchPattern(
                "class",
                type_name=self.adapt_type(case.pattern_type),
                elements=tuple(self._adapt_match_pattern(element) for element in case.pattern_elements),
                fields=tuple(
                    (field.field_name, self._adapt_match_pattern(field))
                    for field in case.pattern_fields
                    if field.field_name is not None
                ),
                bind_name=case.bind_name,
            )
        raise UnsupportedHIRNode(case)

    def adapt_stmts(self, nodes: list[object]) -> list[Stmt]:
        local_functions = frozenset(node.name for node in nodes if isinstance(node, cy.HirFunction))
        self._local_function_scopes.append(local_functions)
        self._push_alias_scope(nodes)
        try:
            return [self.adapt_stmt(node) for node in nodes]
        finally:
            self._pop_alias_scope()
            self._local_function_scopes.pop()

    def _adapt_local_function_expr(self, node: object) -> LocalFunctionExpr:
        if not isinstance(node, cy.HirFunction):
            raise UnsupportedHIRNode(node)
        return LocalFunctionExpr(
            node.name,
            tuple(self.adapt_param(param) for param in node.params),
            tuple(self.adapt_stmts(node.body)),
            self.adapt_type(node.return_type),
            site_key=id(node),
        )

    def adapt_expr(self, node: object) -> Expr:
        subscript_fallback = getattr(node, "_subscript_fallback", None)
        if subscript_fallback is not None:
            return self.adapt_expr(subscript_fallback)
        call_fallback = getattr(node, "_call_fallback", None)
        if call_fallback is not None:
            return self.adapt_expr(call_fallback)
        if isinstance(node, cy.HirLiteral):
            return BoolLiteral(node.value) if node.kind == "bool" else Literal(node.value)
        if isinstance(node, cy.HirNameRef):
            function_value = self._function_value_expr(node)
            if function_value is not None:
                return function_value
            type_object_name = self._type_object_name_ref_target(node)
            if type_object_name is not None:
                return TypeLiteral(type_object_name)
            class_name = self._class_alias_name(node)
            if class_name is not None:
                return TypeLiteral(class_name)
            if node.name in BUILTIN_EXCEPTIONS:
                return TypeLiteral(node.name)
            return Name(node.name)
        if isinstance(node, cy.HirBinOp):
            return BinOp(self._adapt_binop_name(node.op), self.adapt_expr(node.left), self.adapt_expr(node.right))
        if isinstance(node, cy.HirUnaryOp):
            return UnaryOp(node.op, self.adapt_expr(node.operand))
        if isinstance(node, cy.HirTernary):
            return ConditionalExpr(
                self.adapt_expr(node.cond),
                self.adapt_expr(node.true_val),
                self.adapt_expr(node.false_val),
            )
        if isinstance(node, cy.HirListLiteral):
            return ListLiteral(tuple(self.adapt_expr(element) for element in node.elements))
        if isinstance(node, cy.HirSetLiteral):
            return SetLiteral(tuple(self.adapt_expr(element) for element in node.elements))
        if isinstance(node, cy.HirTupleLiteral):
            return TupleLiteral(tuple(self.adapt_expr(element) for element in node.elements))
        if isinstance(node, cy.HirDictLiteral):
            return DictLiteral(tuple((self.adapt_expr(key), self.adapt_expr(value)) for key, value in node.entries))
        if isinstance(node, cy.HirSubscript):
            return IndexAccess(self.adapt_expr(node.obj), self.adapt_expr(node.index))
        if isinstance(node, cy.HirSlice):
            return SliceExpr(
                self.adapt_expr(node.start) if node.start is not None else None,
                self.adapt_expr(node.stop) if node.stop is not None else None,
                self.adapt_expr(node.step) if node.step is not None else None,
            )
        if isinstance(node, cy.HirAttr):
            return FieldAccess(self.adapt_expr(node.obj), node.name)
        if isinstance(node, cy.HirCall):
            return self._adapt_call(node)
        if isinstance(node, cy.HirRefExpr):
            return RefOf(self.adapt_expr(node.target), "ref", self._ref_expr_target_type(node, cy.HirRefType))
        if isinstance(node, cy.HirCrefExpr):
            return RefOf(self.adapt_expr(node.target), "cref", self._ref_expr_target_type(node, cy.HirCrefType))
        if isinstance(node, cy.HirCrefLoadExpr):
            return Deref(self.adapt_expr(node.source))
        if isinstance(node, cy.HirVrefExpr):
            return RefOf(self.adapt_expr(node.target), "vref", self.adapt_type(node.target_type))
        if isinstance(node, cy.HirUnsafeCastExpr):
            return UnsafeCast(self.adapt_type(node.target_type) or "unknown", self.adapt_expr(node.value))
        if isinstance(node, cy.HirArrayConsExpr):
            return ArrayLiteral(
                self.adapt_type(node.element_type) or "unknown",
                tuple(self.adapt_expr(element) for element in node.elements),
                self._array_size(node.size),
                node.default_initialized,
            )
        if isinstance(node, cy.HirVariantConsExpr):
            return VariantCons(
                self.adapt_type(node.variant_type) or "unknown",
                self.adapt_expr(node.value),
                node.selected_index,
            )
        if isinstance(node, cy.HirNewExpr):
            array_literal = self._adapt_array_new_expr(node)
            if array_literal is not None:
                if node.placement is not None:
                    return PlacementArray(self.adapt_expr(node.placement), array_literal)
                return array_literal
            if node.placement is not None:
                return PlacementNew(
                    self.adapt_expr(node.placement),
                    self.adapt_type(node.target_type) or "unknown",
                    self._adapt_call_args(node.args),
                    self._adapt_call_kwargs(node.kwargs),
                    self._adapt_kwarg_unpacks(node.kw_unpack_args),
                )
            new_object = NewObject(
                self.adapt_type(node.target_type),
                self._adapt_call_args(node.args),
                self._adapt_call_kwargs(node.kwargs),
                self._adapt_kwarg_unpacks(node.kw_unpack_args),
            )
            ref_kind = self._new_expr_ref_kind(node)
            if ref_kind is not None:
                return RefOf(new_object, ref_kind, self.adapt_type(node.target_type))
            return new_object
        if isinstance(node, cy.HirGenericClassConsExpr):
            resolved_name = self.adapt_type(getattr(node, "resolved_type", None))
            class_name = (
                resolved_name
                if resolved_name is not None and "Unresolved_" not in resolved_name
                else self._generic_class_name(node.class_name, node.type_args)
            )
            return NewObject(
                class_name,
                self._adapt_call_args(node.args),
                self._adapt_call_kwargs(node.kwargs),
                self._adapt_kwarg_unpacks(node.kw_unpack_args),
            )
        if isinstance(node, cy.HirIsinstance):
            return IsInstance(self.adapt_expr(node.expr), self.adapt_type(node.type))
        if isinstance(node, cy.HirHasattr):
            return HasAttr(self.adapt_expr(node.obj), node.name)
        if isinstance(node, cy.HirTypeExpr):
            return TypeOf(self.adapt_expr(node.expr))
        if isinstance(node, cy.HirGenericClassTypeObjectExpr):
            resolved_type = getattr(node, "resolved_type", None)
            if isinstance(resolved_type, cy.HirTypeObjectType):
                return TypeLiteral(self.adapt_type(resolved_type.inner) or self._generic_class_name(node.class_name, node.type_args))
            return TypeLiteral(self._generic_class_name(node.class_name, node.type_args))
        if isinstance(node, cy.HirVarDecl):
            return Name(node.name)
        raise UnsupportedHIRNode(node)

    def adapt_type(self, node: object | None) -> str | None:
        if node is None:
            return None
        if isinstance(node, str):
            return node
        if isinstance(node, cy.HirPrimitiveType):
            return _primitive_name(node.kind)
        if isinstance(node, cy.HirUnresolvedType):
            return self._resolve_local_type_name(node.name)
        if isinstance(node, cy.HirRefType):
            return f"ref[{self._adapt_type_name(node.inner)}]"
        if isinstance(node, cy.HirCrefType):
            return f"cref[{self._adapt_type_name(node.inner)}]"
        if isinstance(node, cy.HirUrefType):
            return "uref"
        if isinstance(node, cy.HirVrefType):
            return f"vref[{self._adapt_type_name(node.inner)}]"
        if isinstance(node, cy.HirConstType):
            return self.adapt_type(node.inner)
        if isinstance(node, cy.HirTypeObjectType):
            return f"type[{self._adapt_type_name(node.inner)}]"
        if isinstance(node, cy.HirFuncType):
            params = ", ".join(self._adapt_type_name(param) for param in node.params)
            ret = self._adapt_type_name(node.return_type, "NoneType")
            return f"callable[[{params}], {ret}]"
        if isinstance(node, cy.HirListType):
            return f"list[{self._adapt_type_name(node.inner)}]"
        if isinstance(node, cy.HirIListType):
            return f"ilist[{self._adapt_type_name(node.inner)}]"
        if isinstance(node, cy.HirDictType):
            return f"dict[{self._adapt_type_name(node.key)}, {self._adapt_type_name(node.value)}]"
        if isinstance(node, cy.HirSetType):
            return f"set[{self._adapt_type_name(node.inner)}]"
        if isinstance(node, cy.HirArrayType):
            return f"array[{self._adapt_type_name(node.inner)}, {self._array_size(node.size)}]"
        if isinstance(node, cy.HirTupleType):
            return f"tuple[{', '.join(self._adapt_type_name(element) for element in node.elements)}]"
        if isinstance(node, cy.HirVariantType):
            return f"variant[{', '.join(self._adapt_type_name(member) for member in node.members)}]"
        if isinstance(node, cy.HirUnionType):
            return " | ".join(self._adapt_type_name(member) for member in node.members)
        if isinstance(node, cy.HirGenericClassType):
            return self._generic_class_name(node.name, node.type_args)
        if isinstance(node, cy.HirAssociatedTypeRef):
            return f"{node.protocol_name}.{node.name}"
        if isinstance(node, cy.HirConstrainedProtocolType):
            if not node.associated_types:
                return node.name
            bindings = ", ".join(
                f"{name}={self._adapt_type_name(typ)}"
                for name, typ in sorted(node.associated_types.items())
            )
            return f"{node.name}[{bindings}]"
        raise UnsupportedHIRNode(node)

    def _adapt_type_name(self, node: object | None, fallback: str = "unknown") -> str:
        return self.adapt_type(node) or fallback

    def _adapt_exception_type(self, node: object | None) -> str | None:
        return self.adapt_type(node)

    def _adapt_array_new_expr(self, node: object) -> Expr | None:
        if not isinstance(node, cy.HirNewExpr) or not isinstance(node.target_type, cy.HirArrayType):
            return None
        elements: tuple[Expr, ...] = ()
        if len(node.args) == 1 and isinstance(node.args[0], cy.HirListLiteral):
            elements = tuple(self.adapt_expr(element) for element in node.args[0].elements)
        elif node.args:
            raise UnsupportedHIRNode(node)
        return ArrayLiteral(
            self.adapt_type(node.target_type.inner) or "unknown",
            elements,
            self._array_size(node.target_type.size),
        )

    def _new_expr_ref_kind(self, node: object) -> str | None:
        resolved_type = getattr(node, "resolved_type", None)
        if isinstance(resolved_type, cy.HirRefType):
            return "ref"
        if isinstance(resolved_type, cy.HirCrefType):
            return "cref"
        if isinstance(resolved_type, cy.HirVrefType):
            return "vref"
        return None

    def _adapt_assignment(self, target: object, value: object) -> Stmt:
        if isinstance(target, cy.HirNameRef):
            return Assign(target.name, self.adapt_expr(value))
        if isinstance(target, cy.HirAttr):
            return FieldAssign(self.adapt_expr(target.obj), target.name, self.adapt_expr(value))
        if isinstance(target, cy.HirSubscript):
            return IndexAssign(self.adapt_expr(target.obj), self.adapt_expr(target.index), self.adapt_expr(value))
        if isinstance(target, cy.HirCall):
            return RefAssign(self._adapt_call_lvalue_ref(target), self.adapt_expr(value))
        if isinstance(target, (cy.HirTupleLiteral, cy.HirListLiteral)):
            return TupleAssign(self._adapt_destructure_targets(target), self.adapt_expr(value))
        raise UnsupportedHIRNode(target)

    def _adapt_destructure_targets(self, target: object) -> tuple[Expr, ...]:
        if not isinstance(target, (cy.HirTupleLiteral, cy.HirListLiteral)):
            raise UnsupportedHIRNode(target)
        return tuple(self.adapt_expr(element) for element in target.elements)

    def _adapt_for_target(self, target: object) -> AssignmentTarget:
        if isinstance(target, str):
            return target
        if isinstance(target, cy.HirNameRef):
            return Name(target.name)
        if isinstance(target, cy.HirAttr):
            return FieldAccess(self.adapt_expr(target.obj), target.name)
        if isinstance(target, cy.HirSubscript):
            return IndexAccess(self.adapt_expr(target.obj), self.adapt_expr(target.index))
        if isinstance(target, cy.HirCall):
            return Deref(self._adapt_call_lvalue_ref(target))
        if isinstance(target, (cy.HirTupleLiteral, cy.HirListLiteral)):
            return tuple(self._adapt_for_target(element) for element in target.elements)
        raise UnsupportedHIRNode(target)

    def _adapt_call_lvalue_ref(self, target: object) -> Expr:
        if not isinstance(target, cy.HirCall) or target.args or target.kwargs or target.kw_unpack_args:
            raise UnsupportedHIRNode(target)
        if not isinstance(getattr(target.callee, "resolved_type", None), cy.HirRefType):
            raise UnsupportedHIRNode(target)
        return self.adapt_expr(target.callee)

    def _adapt_if(self, node: object) -> If:
        else_body = self.adapt_stmts(node.else_body or [])
        for cond, body in reversed(node.elif_clauses):
            else_body = [If(self.adapt_expr(cond), self.adapt_stmts(body), else_body)]
        return If(self.adapt_expr(node.cond), self.adapt_stmts(node.then_body), else_body)

    def _adapt_call(self, node: object) -> Expr:
        args = self._adapt_call_args_for_call(node)
        kwargs = self._adapt_call_kwargs(node.kwargs)
        kwarg_unpacks = self._adapt_kwarg_unpacks(node.kw_unpack_args)
        if self._is_ref_like_load_call(node):
            return Deref(self.adapt_expr(node.callee))
        if isinstance(node.callee, cy.HirNameRef):
            class_name = self._class_alias_name(node.callee)
            if class_name is not None:
                return NewObject(class_name, args, kwargs, kwarg_unpacks)
            if node.callee.name == "type" and len(args) == 1 and not kwargs and not kwarg_unpacks:
                return TypeOf(args[0])
            type_object_name = self._type_object_name_ref_target(node.callee)
            if type_object_name is not None:
                return Invoke(TypeLiteral(type_object_name), args, kwargs, kwarg_unpacks)
            if self._is_captured_function_alias_call(node.callee):
                return Invoke(Name(node.callee.name), args, kwargs, kwarg_unpacks)
            if self._is_local_function_name(node.callee):
                return Invoke(Name(node.callee.name), args, kwargs, kwarg_unpacks)
            resolved_call_name = self._resolved_call_function_name(node)
            if resolved_call_name is not None:
                return Call(resolved_call_name, args, kwargs, kwarg_unpacks)
            if self._is_callable_value_name(node.callee):
                return Invoke(Name(node.callee.name), args, kwargs, kwarg_unpacks)
            return Call(self._call_function_name(node.callee), args, kwargs, kwarg_unpacks)
        if isinstance(node.callee, cy.HirAttr):
            module_call_name = self._module_attr_call_name(node.callee)
            if module_call_name is not None:
                return Call(module_call_name, args, kwargs, kwarg_unpacks)
            if isinstance(getattr(node.callee, "resolved_type", None), cy.HirFuncType):
                return Invoke(
                    FieldAccess(self.adapt_expr(node.callee.obj), node.callee.name),
                    args,
                    kwargs,
                    kwarg_unpacks,
                )
            return MethodCall(self.adapt_expr(node.callee.obj), node.callee.name, args, kwargs, kwarg_unpacks)
        if isinstance(getattr(node.callee, "resolved_type", None), cy.HirFuncType):
            return Invoke(self.adapt_expr(node.callee), args, kwargs, kwarg_unpacks)
        if args or kwargs or kwarg_unpacks:
            return Invoke(self.adapt_expr(node.callee), args, kwargs, kwarg_unpacks)
        if not kwargs and not kwarg_unpacks:
            return Deref(self.adapt_expr(node.callee))
        raise UnsupportedHIRNode(node)

    def _module_attr_call_name(self, node: object) -> str | None:
        if not isinstance(node, cy.HirAttr):
            return None
        obj = getattr(node, "obj", None)
        resolved = getattr(obj, "resolved_def", None)
        if isinstance(resolved, cy.HirModule):
            return f"{resolved.name}.{node.name}"
        return None

    def _call_function_name(self, node: object) -> str:
        resolved = getattr(node, "resolved_def", None)
        if isinstance(resolved, cy.HirFunction):
            imported_name = self._imported_dependency_function_name(resolved)
            if imported_name is not None:
                return imported_name
            return resolved.name
        return node.name

    def _resolved_call_function_name(self, node: object) -> str | None:
        if not isinstance(node, cy.HirCall) or not isinstance(node.callee, cy.HirNameRef):
            return None
        if not isinstance(getattr(node.callee, "resolved_def", None), cy.HirFunction):
            return None
        resolved = getattr(node, "resolved_func", None)
        if not isinstance(resolved, cy.HirFunction):
            return None
        imported_name = self._imported_dependency_function_name(resolved)
        if imported_name is not None:
            return imported_name
        return resolved.name

    def _imported_dependency_function_name(self, function: object) -> str | None:
        if not isinstance(function, cy.HirFunction):
            return None
        if not getattr(function, "_imported_dependency", False):
            return None
        module_name = getattr(function, "_origin_module_name", None)
        source_name = getattr(function, "source_name", None) or getattr(function, "name", None)
        if module_name is None or source_name is None:
            return None
        actual_name = getattr(function, "name", None)
        module_prefix = f"{module_name.replace('.', '__')}__"
        if isinstance(actual_name, str) and actual_name.startswith(module_prefix):
            return f"{module_name}.{actual_name[len(module_prefix):]}"
        return f"{module_name}.{source_name}"

    def _type_object_name_ref_target(self, node: object) -> str | None:
        if not isinstance(node, cy.HirNameRef):
            return None
        resolved = getattr(node, "resolved_def", None)
        if isinstance(resolved, (cy.HirVarDecl, cy.HirParam)):
            return None
        generic_type_object = getattr(node, "_generic_type_object_type", None)
        if generic_type_object is not None:
            return self.adapt_type(generic_type_object)
        resolved_type = getattr(node, "resolved_type", None)
        if isinstance(resolved_type, cy.HirTypeObjectType):
            return self.adapt_type(resolved_type.inner)
        return None

    def _ref_expr_target_type(self, node: object, ref_type: type[object]) -> str | None:
        resolved_type = getattr(node, "resolved_type", None)
        if isinstance(resolved_type, ref_type):
            return self.adapt_type(resolved_type.inner)
        return None

    def _is_ref_like_load_call(self, node: object) -> bool:
        if not isinstance(node, cy.HirCall) or node.args or node.kwargs or node.kw_unpack_args:
            return False
        return isinstance(
            getattr(node.callee, "resolved_type", None),
            (cy.HirRefType, cy.HirCrefType, cy.HirVrefType, cy.HirUrefType),
        )

    def _is_callable_value_name(self, node: object) -> bool:
        if not isinstance(node, cy.HirNameRef):
            return False
        if self._is_local_function_name(node):
            return True
        resolved = node.resolved_def
        if isinstance(resolved, cy.HirFunction):
            source_name = getattr(resolved, "source_name", None) or resolved.name
            return node.name != source_name
        if isinstance(resolved, cy.HirVarDecl):
            resolved_type = resolved.resolved_type or resolved.type_annotation
            return isinstance(resolved_type, cy.HirFuncType)
        if isinstance(resolved, cy.HirParam):
            return isinstance(getattr(node, "resolved_type", None), cy.HirFuncType)
        return False

    def _is_local_function_name(self, node: object) -> bool:
        return isinstance(node, cy.HirNameRef) and any(node.name in scope for scope in self._local_function_scopes)

    def _is_captured_function_alias_call(self, node: object) -> bool:
        if not isinstance(node, cy.HirNameRef):
            return False
        resolved = getattr(node, "resolved_def", None)
        return (
            isinstance(resolved, cy.HirFunction)
            and bool(getattr(resolved, "captured_vars", ()))
            and node.name != resolved.name
        )

    def _function_value_expr(self, node: object) -> LocalFunctionExpr | None:
        if not isinstance(node, cy.HirNameRef):
            return None
        target = node.resolved_def
        if isinstance(target, cy.HirVarDecl):
            target = getattr(target, "_function_alias", None)
        if not isinstance(target, cy.HirFunction):
            return None
        return self._adapt_local_function_expr(target)

    def _class_alias_name(self, node: object) -> str | None:
        if not isinstance(node, cy.HirNameRef):
            return None
        target = node.resolved_def
        if isinstance(target, cy.HirVarDecl):
            target = getattr(target, "_class_alias", None)
        if isinstance(target, cy.HirClass):
            return self._resolve_local_type_name(target.name)
        for scope in reversed(self._class_alias_scopes):
            alias = scope.get(node.name)
            if alias is not None:
                return alias
        return None

    def _compile_time_alias_kind(self, node: object) -> str | None:
        if not isinstance(node, cy.HirVarDecl):
            return None
        if getattr(node, "_class_alias", None) is not None:
            return "class"
        if getattr(node, "_type_alias", None) is not None:
            return "type"
        return None

    def _is_runtime_metadata_global(self, node: object) -> bool:
        if not isinstance(node, cy.HirVarDecl):
            return False
        if node.name != "__name__":
            return False
        return isinstance(node.initializer, cy.HirLiteral) and node.initializer.kind == "str"

    def _push_alias_scope(self, nodes: list[object]) -> None:
        class_aliases: dict[str, str] = {}
        type_aliases: dict[str, str] = {}
        self._class_alias_scopes.append(class_aliases)
        self._type_alias_scopes.append(type_aliases)
        for node in nodes:
            if isinstance(node, cy.HirTypeAlias):
                type_aliases[node.name] = self.adapt_type(node.target_type) or "unknown"
                continue
            if not isinstance(node, cy.HirVarDecl):
                continue
            class_alias = getattr(node, "_class_alias", None)
            if isinstance(class_alias, cy.HirClass):
                class_aliases[node.name] = self._resolve_local_type_name(class_alias.name)
            type_alias = self._type_alias_target(node)
            if type_alias is not None:
                type_aliases[node.name] = type_alias

    def _pop_alias_scope(self) -> None:
        self._type_alias_scopes.pop()
        self._class_alias_scopes.pop()

    def _type_alias_target(self, node: object) -> str | None:
        if not isinstance(node, cy.HirVarDecl):
            return None
        alias = getattr(node, "_type_alias", None)
        if not isinstance(alias, cy.HirTypeAlias):
            return None
        return self.adapt_type(alias.target_type) or "unknown"

    def _resolve_local_type_name(self, name: str) -> str:
        for scope in reversed(self._type_alias_scopes):
            target = scope.get(name)
            if target is not None:
                return target
        for scope in reversed(self._class_alias_scopes):
            target = scope.get(name)
            if target is not None:
                return target
        return name

    def _adapt_call_args(self, args: list[object]) -> tuple[Expr, ...]:
        adapted: list[Expr] = []
        for arg in args:
            if isinstance(arg, cy.HirStarArg):
                adapted.append(StarArg(self.adapt_expr(arg.value)))
            else:
                adapted.append(self.adapt_expr(arg))
        return tuple(adapted)

    def _adapt_call_args_for_call(self, node: object) -> tuple[Expr, ...]:
        unpack_temps = tuple(getattr(node, "_unpack_temps", ()) or ())
        if not unpack_temps:
            return self._adapt_call_args(node.args)
        temp_by_name = {
            temp.name: temp
            for temp in unpack_temps
            if isinstance(temp, cy.HirVarDecl)
            and getattr(temp, "_synthetic_call_unpack_temp", False)
            and temp.initializer is not None
        }
        if not temp_by_name:
            return self._adapt_call_args(node.args)
        adapted: list[Expr] = []
        index = 0
        while index < len(node.args):
            temp_name, position = self._call_unpack_temp_index(node.args[index])
            if temp_name is None or position != 0:
                adapted.append(self.adapt_expr(node.args[index]))
                index += 1
                continue
            temp = temp_by_name.get(temp_name)
            if temp is None:
                adapted.append(self.adapt_expr(node.args[index]))
                index += 1
                continue
            end = index
            expected = 0
            while end < len(node.args):
                next_name, next_position = self._call_unpack_temp_index(node.args[end])
                if next_name != temp_name or next_position != expected:
                    break
                end += 1
                expected += 1
            adapted.append(StarArg(self.adapt_expr(temp.initializer)))
            index = end
        return tuple(adapted)

    def _call_unpack_temp_index(self, node: object) -> tuple[str | None, int | None]:
        if not isinstance(node, cy.HirSubscript):
            return None, None
        obj = node.obj
        if not isinstance(obj, cy.HirNameRef):
            return None, None
        target = getattr(obj, "resolved_def", None)
        if not isinstance(target, cy.HirVarDecl) or not getattr(target, "_synthetic_call_unpack_temp", False):
            return None, None
        index = node.index
        if not isinstance(index, cy.HirLiteral) or not isinstance(index.value, int):
            return None, None
        return obj.name, int(index.value)

    def _adapt_call_kwargs(self, kwargs: dict[str, object]) -> tuple[tuple[str, Expr], ...]:
        adapted: list[tuple[str, Expr]] = []
        seen: set[str] = set()
        for name, value in kwargs.items():
            if name in seen:
                raise UnsupportedHIRNode(value)
            seen.add(name)
            adapted.append((name, self.adapt_expr(value)))
        return tuple(adapted)

    def _adapt_kwarg_unpacks(self, kw_unpack_args: list[object]) -> tuple[KwStarArg, ...]:
        adapted: list[KwStarArg] = []
        for kw_unpack in kw_unpack_args:
            value = kw_unpack.value if isinstance(kw_unpack, cy.HirKwStarArg) else kw_unpack
            adapted.append(KwStarArg(self.adapt_expr(value)))
        return tuple(adapted)

    def _generic_class_name(self, name: str, type_args: list[object]) -> str:
        if not type_args:
            return name
        return f"{name}[{', '.join(self._adapt_type_name(arg) for arg in type_args)}]"

    def _adapt_binop_name(self, op: str) -> str:
        if op == "notin":
            return "not in"
        return op

    def _array_size(self, size: object) -> int | str | None:
        if size is None or size == "...":
            return size
        if isinstance(size, int):
            return size
        if isinstance(size, cy.HirLiteral) and isinstance(size.value, int):
            return int(size.value)
        if isinstance(size, cy.HirNameRef):
            resolved = getattr(size, "resolved_def", None)
            initializer = getattr(resolved, "initializer", None)
            if isinstance(initializer, cy.HirLiteral) and isinstance(initializer.value, int):
                return int(initializer.value)
            return size.name
        raise UnsupportedHIRNode(size)


def _primitive_name(kind: object) -> str:
    if kind is cy.PrimitiveKind.NONETYPE or kind is cy.PrimitiveKind.VOID:
        return "NoneType"
    return kind.name.lower()
