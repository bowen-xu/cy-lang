"""Resolve Cy HIR calls, function values, and compile-time aliases."""

from __future__ import annotations

from collections.abc import Sequence
from copy import copy
from typing import TYPE_CHECKING, Protocol, cast, override

from cyc.hir.generic_subscript_fallback import generic_subscript_fallback_index
from cyc.hir.nodes import HirCall, HirNameRef
from cyc.hir.type_identity import std_class_template_name

if TYPE_CHECKING:
    from typeflow.adapters.cy_hir_contract import (
        CyHIRAdapterContract as _CyHIRAdapterHost,
    )
else:
    _CyHIRAdapterHost = object
__all__: list[str] = ["CyHIRCallResolutionAdapter"]

from typeflow.adapters.cy_hir_context import cy
from typeflow.adapters.hir import UnsupportedHIRNode
from typeflow.adapters.metadata import optional_attribute
from typeflow.model import (
    Call,
    Deref,
    Expr,
    FieldAccess,
    IndexAccess,
    Invoke,
    LocalFunctionExpr,
    MethodCall,
    Name,
    NewObject,
    StarArg,
    TypeLiteral,
    TypeOf,
)


class _InnerTypeLike(Protocol):
    inner: object


def _is_bound_value_index_chain(node: object) -> bool:
    if not isinstance(node, cy.HirSubscript):
        return False
    while isinstance(node, cy.HirSubscript):
        node = node.obj
    if isinstance(node, cy.HirGenericClassTypeObjectExpr):
        if node.subscript_fallback is not None:
            return _is_bound_value_index_chain(node.subscript_fallback)
        if (
            node.call_metadata.fallback is not None
            or node.resolved_type is not None
            or len(node.type_args) != 1
            or not isinstance(node.resolved_def, (cy.HirVarDecl, cy.HirParam))
        ):
            return False
        type_arg = node.type_args[0]
        if isinstance(type_arg, cy.HirExpression) and type_arg.scope is None:
            type_arg = copy(type_arg)
        return generic_subscript_fallback_index(type_arg, node.scope) is not None
    return isinstance(node, cy.HirNameRef) and isinstance(
        node.resolved_def, (cy.HirVarDecl, cy.HirParam)
    )


# Statically inherit host contract only
class CyHIRCallResolutionAdapter(  # pyright: ignore[reportImplicitAbstractClass]
    _CyHIRAdapterHost
):
    """Internal implementation slice preserving the original collaborator method contract."""

    @override
    def _adapt_call(self: _CyHIRAdapterHost, node: HirCall) -> Expr:
        args = self._adapt_call_args_for_call(node)
        kwargs = self._adapt_call_kwargs(node.kwargs)
        kwarg_unpacks = self._adapt_kwarg_unpacks(node.kw_unpack_args)
        if (
            isinstance(node.callee, cy.HirNameRef)
            and node.callee.generic_type_object_type is not None
        ):
            type_object_name = self._type_object_name_ref_target(node.callee)
            if type_object_name is None:
                raise UnsupportedHIRNode(node.callee)
            return Invoke(TypeLiteral(type_object_name), args, kwargs, kwarg_unpacks)
        if self._is_ref_like_load_call(node):
            return Deref(self.adapt_expr(node.callee))
        if isinstance(node.callee, cy.HirNameRef):
            resolved_callee = optional_attribute(node.callee, "resolved_def")
            if isinstance(resolved_callee, cy.HirClass):
                callee_provenance = optional_attribute(resolved_callee, "provenance")
                if (
                    bool(optional_attribute(callee_provenance, "is_std_prelude", False))
                    and resolved_callee.name in {"str", "slice", "list", "dict", "set"}
                ):
                    return Call(resolved_callee.name, args, kwargs, kwarg_unpacks)
            class_name = self._class_alias_name(node.callee)
            if class_name is not None:
                return NewObject(class_name, args, kwargs, kwarg_unpacks)
            if (
                node.callee.name == "type"
                and len(args) == 1
                and not kwargs
                and not kwarg_unpacks
            ):
                return TypeOf(args[0])
            type_object_name = self._type_object_name_ref_target(node.callee)
            if type_object_name is not None:
                return Invoke(
                    TypeLiteral(type_object_name), args, kwargs, kwarg_unpacks
                )
            if self._is_captured_function_alias_call(node.callee):
                return Invoke(Name(node.callee.name), args, kwargs, kwarg_unpacks)
            if self._is_local_function_name(node.callee):
                return Invoke(Name(node.callee.name), args, kwargs, kwarg_unpacks)
            resolved_call_name = self._resolved_call_function_name(node)
            if resolved_call_name is not None:
                return Call(resolved_call_name, args, kwargs, kwarg_unpacks)
            if self._is_callable_value_name(node.callee):
                return Invoke(Name(node.callee.name), args, kwargs, kwarg_unpacks)
            return Call(
                self._call_function_name(node.callee), args, kwargs, kwarg_unpacks
            )
        if isinstance(node.callee, cy.HirAttr):
            module_call_name = self._module_attr_call_name(node.callee)
            if module_call_name is not None:
                return Call(module_call_name, args, kwargs, kwarg_unpacks)
            if isinstance(
                optional_attribute(node.callee, "resolved_type"), cy.HirFuncType
            ):
                return Invoke(
                    FieldAccess(self.adapt_expr(node.callee.obj), node.callee.name),
                    args,
                    kwargs,
                    kwarg_unpacks,
                )
            return MethodCall(
                self.adapt_expr(node.callee.obj),
                node.callee.name,
                args,
                kwargs,
                kwarg_unpacks,
            )
        if isinstance(optional_attribute(node.callee, "resolved_type"), cy.HirFuncType):
            return Invoke(self.adapt_expr(node.callee), args, kwargs, kwarg_unpacks)
        if args or kwargs or kwarg_unpacks:
            return Invoke(self.adapt_expr(node.callee), args, kwargs, kwarg_unpacks)
        if (
            _is_bound_value_index_chain(node.callee)
            and optional_attribute(node.callee, "resolved_type") is None
        ):
            indexed_value = self.adapt_expr(node.callee)
            root = indexed_value
            while isinstance(root, IndexAccess):
                root = root.receiver
            if isinstance(root, Name):
                return Invoke(indexed_value, allow_ref_deref=True)
            return Deref(indexed_value)
        if not kwargs and not kwarg_unpacks:
            return Deref(self.adapt_expr(node.callee))
        raise UnsupportedHIRNode(node)

    @override
    def _module_attr_call_name(self: _CyHIRAdapterHost, node: object) -> str | None:
        if not isinstance(node, cy.HirAttr):
            return None
        obj = optional_attribute(node, "obj")
        resolved = optional_attribute(obj, "resolved_def")
        if isinstance(resolved, cy.HirModule):
            return f"{resolved.name}.{node.name}"
        return None

    @override
    def _call_function_name(self: _CyHIRAdapterHost, node: HirNameRef) -> str:
        resolved = optional_attribute(node, "resolved_def")
        if isinstance(resolved, cy.HirFunction):
            imported_name = self._imported_dependency_function_name(resolved)
            if imported_name is not None:
                return imported_name
            return resolved.name
        return node.name

    @override
    def _resolved_call_function_name(
        self: _CyHIRAdapterHost, node: object
    ) -> str | None:
        if not isinstance(node, cy.HirCall) or not isinstance(
            node.callee, cy.HirNameRef
        ):
            return None
        if not isinstance(
            optional_attribute(node.callee, "resolved_def"), cy.HirFunction
        ):
            return None
        resolved = optional_attribute(node, "resolved_func")
        if not isinstance(resolved, cy.HirFunction):
            return None
        imported_name = self._imported_dependency_function_name(resolved)
        if imported_name is not None:
            return imported_name
        return resolved.name

    @override
    def _imported_dependency_function_name(
        self: _CyHIRAdapterHost, function: object
    ) -> str | None:
        if not isinstance(function, cy.HirFunction):
            return None
        if not function.provenance.imported_dependency:
            return None
        module_name = function.provenance.origin_module_name
        source_name = optional_attribute(function, "source_name") or optional_attribute(
            function, "name"
        )
        if module_name is None or source_name is None:
            return None
        actual_name = optional_attribute(function, "name")
        module_prefix = f"{module_name.replace('.', '__')}__"
        if isinstance(actual_name, str) and actual_name.startswith(module_prefix):
            return f"{module_name}.{actual_name[len(module_prefix) :]}"
        return f"{module_name}.{source_name}"

    @override
    def _type_object_name_ref_target(
        self: _CyHIRAdapterHost, node: object
    ) -> str | None:
        if not isinstance(node, cy.HirNameRef):
            return None
        generic_type_object = node.generic_type_object_type
        if generic_type_object is not None:
            return self.adapt_type(generic_type_object)
        resolved = optional_attribute(node, "resolved_def")
        if isinstance(resolved, (cy.HirVarDecl, cy.HirParam)):
            return None
        resolved_type = optional_attribute(node, "resolved_type")
        if isinstance(resolved_type, cy.HirTypeObjectType):
            return self.adapt_type(resolved_type.inner)
        return None

    @override
    def _ref_expr_target_type(
        self: _CyHIRAdapterHost, node: object, ref_type: type[object]
    ) -> str | None:
        resolved_type = optional_attribute(node, "resolved_type")
        if isinstance(resolved_type, ref_type):
            return self.adapt_type(cast(_InnerTypeLike, resolved_type).inner)
        return None

    @override
    def _is_ref_like_load_call(self: _CyHIRAdapterHost, node: object) -> bool:
        if (
            not isinstance(node, cy.HirCall)
            or node.args
            or node.kwargs
            or node.kw_unpack_args
        ):
            return False
        resolved_type = optional_attribute(node.callee, "resolved_type")
        if resolved_type is not None:
            return isinstance(
                resolved_type,
                (
                    cy.HirPtrType,
                    cy.HirRefType,
                    cy.HirCrefType,
                    cy.HirVrefType,
                    cy.HirUrefType,
                ),
            )
        # Bootstrap runs before expression inference; use only explicit types after name binding.
        declaration = optional_attribute(node.callee, "resolved_def")
        if not isinstance(declaration, (cy.HirVarDecl, cy.HirParam)):
            return False
        declaration_type = declaration.resolved_type or declaration.type_annotation
        return isinstance(
            declaration_type, (cy.HirPtrType, cy.HirRefType, cy.HirCrefType)
        )

    @override
    def _is_callable_value_name(self: _CyHIRAdapterHost, node: object) -> bool:
        if not isinstance(node, cy.HirNameRef):
            return False
        if self._is_local_function_name(node):
            return True
        resolved = node.resolved_def
        if isinstance(resolved, cy.HirFunction):
            source_name = optional_attribute(resolved, "source_name") or resolved.name
            return node.name != source_name
        if isinstance(resolved, cy.HirVarDecl):
            resolved_type = resolved.resolved_type or resolved.type_annotation
            return isinstance(resolved_type, cy.HirFuncType)
        if isinstance(resolved, cy.HirParam):
            return isinstance(optional_attribute(node, "resolved_type"), cy.HirFuncType)
        return False

    @override
    def _is_local_function_name(self: _CyHIRAdapterHost, node: object) -> bool:
        return isinstance(node, cy.HirNameRef) and any(
            node.name in scope for scope in self._local_function_scopes
        )

    @override
    def _is_captured_function_alias_call(self: _CyHIRAdapterHost, node: object) -> bool:
        if not isinstance(node, cy.HirNameRef):
            return False
        resolved = optional_attribute(node, "resolved_def")
        return (
            isinstance(resolved, cy.HirFunction)
            and bool(optional_attribute(resolved, "captured_vars") or ())
            and node.name != resolved.name
        )

    @override
    def _function_value_expr(
        self: _CyHIRAdapterHost, node: object
    ) -> LocalFunctionExpr | None:
        if not isinstance(node, cy.HirNameRef):
            return None
        target = node.resolved_def
        if isinstance(target, cy.HirVarDecl):
            target = target.function_alias_target
        if not isinstance(target, cy.HirFunction):
            return None
        return self._adapt_local_function_expr(target)

    @override
    def _class_alias_name(self: _CyHIRAdapterHost, node: object) -> str | None:
        if not isinstance(node, cy.HirNameRef):
            return None
        target = node.resolved_def
        if isinstance(target, cy.HirVarDecl):
            target = target.class_alias_target
        if isinstance(target, cy.HirClass):
            return self._resolve_local_type_name(target.name)
        for scope in reversed(self._class_alias_scopes):
            alias = scope.get(node.name)
            if alias is not None:
                return alias
        return None

    @override
    def _compile_time_alias_kind(self: _CyHIRAdapterHost, node: object) -> str | None:
        if not isinstance(node, cy.HirVarDecl):
            return None
        if node.class_alias_target is not None:
            return "class"
        if node.type_alias_target is not None:
            return "type"
        return None

    @override
    def _is_runtime_metadata_global(self: _CyHIRAdapterHost, node: object) -> bool:
        if not isinstance(node, cy.HirVarDecl):
            return False
        if node.name != "__name__":
            return False
        return (
            isinstance(node.initializer, cy.HirLiteral)
            and node.initializer.kind == "str"
        )

    @override
    def _push_alias_scope(self: _CyHIRAdapterHost, nodes: Sequence[object]) -> None:
        class_aliases: dict[str, str] = {}
        type_aliases: dict[str, str] = {}
        self._class_alias_scopes.append(class_aliases)
        self._type_alias_scopes.append(type_aliases)
        std_container_classes: list[object] = []
        for node in nodes:
            if isinstance(node, cy.HirClass) and node.is_generic_class_instance:
                template_name = std_class_template_name(node)
                if template_name in {
                    "list",
                    "dict",
                    "set",
                    "dict_values",
                    "dict_items",
                    "list_iterator",
                    "dict_key_iterator",
                    "dict_value_iterator",
                    "dict_item_iterator",
                    "set_iterator",
                }:
                    std_container_classes.append(node)
        # Resolve stdlib container class aliases before user aliases; run two passes so nested containers resolve inner types first.
        def _format_std_container(cls_node: object) -> str | None:
            if not isinstance(cls_node, cy.HirClass):
                return None
            template_name = std_class_template_name(cls_node)
            args = cls_node.generic_type_args
            if template_name == "list" and len(args) == 1:
                return f"list[{self._adapt_type_name(args[0])}]"
            if template_name == "dict" and len(args) == 2:
                return (
                    f"dict[{self._adapt_type_name(args[0])}, "
                    f"{self._adapt_type_name(args[1])}]"
                )
            if template_name == "set" and len(args) == 1:
                return f"set[{self._adapt_type_name(args[0])}]"
            if template_name == "dict_values" and len(args) == 2:
                return f"dict_values[{self._adapt_type_name(args[1])}]"
            if template_name == "dict_items" and len(args) == 2:
                return (
                    f"dict_items[{self._adapt_type_name(args[0])}, "
                    f"{self._adapt_type_name(args[1])}]"
                )
            if (
                (template_name in {"list_iterator", "set_iterator"} and len(args) == 1)
                or (template_name == "dict_key_iterator" and len(args) == 2)
            ):
                return f"iter[{self._adapt_type_name(args[0])}]"
            if template_name == "dict_value_iterator" and len(args) == 2:
                return f"iter[{self._adapt_type_name(args[1])}]"
            if template_name == "dict_item_iterator" and len(args) == 2:
                return (
                    f"iter[tuple[{self._adapt_type_name(args[0])}, "
                    f"{self._adapt_type_name(args[1])}]]"
                )
            return None

        for _ in range(max(1, min(4, len(std_container_classes)))):
            changed = False
            for cls_node in std_container_classes:
                if not isinstance(cls_node, cy.HirClass):
                    continue
                mapped = _format_std_container(cls_node)
                if mapped is not None and type_aliases.get(cls_node.name) != mapped:
                    type_aliases[cls_node.name] = mapped
                    changed = True
            if not changed:
                break
        for node in nodes:
            if isinstance(node, cy.HirTypeAlias):
                type_aliases[node.name] = self.adapt_type(node.target_type) or "unknown"
                continue
            if not isinstance(node, cy.HirVarDecl):
                continue
            class_alias = node.class_alias_target
            if isinstance(class_alias, cy.HirClass):
                class_aliases[node.name] = self._resolve_local_type_name(
                    class_alias.name
                )
            type_alias = self._type_alias_target(node)
            if type_alias is not None:
                type_aliases[node.name] = type_alias

    @override
    def _pop_alias_scope(self: _CyHIRAdapterHost) -> None:
        _ = self._type_alias_scopes.pop()
        _ = self._class_alias_scopes.pop()

    @override
    def _type_alias_target(self: _CyHIRAdapterHost, node: object) -> str | None:
        if not isinstance(node, cy.HirVarDecl):
            return None
        alias = node.type_alias_target
        if not isinstance(alias, cy.HirTypeAlias):
            return None
        return self.adapt_type(alias.target_type) or "unknown"

    @override
    def _resolve_local_type_name(self: _CyHIRAdapterHost, name: str) -> str:
        for scope in reversed(self._type_alias_scopes):
            target = scope.get(name)
            if target is not None:
                return target
        for scope in reversed(self._class_alias_scopes):
            target = scope.get(name)
            if target is not None:
                return target
        return name

    @override
    def _adapt_call_args(
        self: _CyHIRAdapterHost, args: Sequence[object]
    ) -> tuple[Expr, ...]:
        adapted: list[Expr] = []
        for arg in args:
            if isinstance(arg, cy.HirStarArg):
                adapted.append(StarArg(self.adapt_expr(arg.value)))
            else:
                adapted.append(self.adapt_expr(arg))
        return tuple(adapted)
