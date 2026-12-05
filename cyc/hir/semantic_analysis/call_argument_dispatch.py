"""运行时关键字参数与属性调用分派。"""

from __future__ import annotations

import copy
from typing import override

from cyc.hir.metadata import HirVariantMethodCase
from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirCrefType,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirLiteral,
    HirNameRef,
    HirNode,
    HirPrimitiveType,
    HirRefType,
    HirSubscript,
    HirType,
    HirTypeObjectType,
    HirUnresolvedType,
    HirVarDecl,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.scope_contract import OverloadSetView
from cyc.hir.semantic_analysis.call_expression_host import (
    CallExpressionInferenceMixinBase,
)

__all__: list[str] = ["CallArgumentDispatchMixin"]


class CallArgumentDispatchMixin(CallExpressionInferenceMixinBase):
    """展开运行时关键字参数并分派属性调用。"""

    @override
    def _expand_runtime_kw_star_call_args_for_function(
        self,
        expr: HirCall,
        target: HirFunction,
        *,
        skip_self: bool = False,
    ) -> None:
        if not expr.kw_unpack_args:
            return
        params = (
            target.params[1:]
            if skip_self and target.params and target.params[0].name == "self"
            else target.params
        )
        positional_params = [
            param for param in params if not param.is_args and not param.is_kwargs
        ]
        assigned = {param.name for param in positional_params[: len(expr.args)]}
        kwarg_template = next((param for param in params if param.is_kwargs), None)
        for unpack in expr.kw_unpack_args:
            source = unpack.value
            literal = self._static_keyword_unpack_literal(source)
            if literal is not None:
                for key_expr, value_expr in literal.entries:
                    if not isinstance(key_expr, HirLiteral) or key_expr.kind != "str":
                        raise self._type_error_cls(
                            "call keyword unpacking with ** requires string literal keys"
                        )
                    if not isinstance(key_expr.value, str):
                        raise self._type_error_cls(
                            "call keyword unpacking with ** requires string literal keys"
                        )
                    if key_expr.value in expr.kwargs:
                        raise self._type_error_cls(
                            f"Keyword argument {key_expr.value} passed multiple times"
                        )
                    self._infer_expr(value_expr)
                    expr.kwargs[key_expr.value] = value_expr
                continue
            source_type = self._resolve_type(source.resolved_type)
            key_type = (
                self._resolve_type(source_type.key)
                if isinstance(source_type, HirDictType)
                else None
            )
            if not (
                isinstance(source_type, HirDictType)
                and isinstance(key_type, HirPrimitiveType)
                and key_type.kind == PrimitiveKind.STR
            ):
                raise self._type_error_cls(
                    "call keyword unpacking with ** currently requires a dict literal, "
                    + "a name bound to a dict literal, or a dict[str, T] value for a "
                    + "statically known callee"
                )
            for param in positional_params:
                if param.name in assigned or param.name in expr.kwargs:
                    continue
                if param.default is not None:
                    continue
                item = HirSubscript(
                    obj=copy.deepcopy(source),
                    index=HirLiteral(value=param.name, kind="str"),
                )
                item.scope = source.scope
                self._infer_expr(item)
                expr.kwargs[param.name] = item
            if kwarg_template is not None:
                if kwarg_template.type_annotation is None:
                    raise self._type_error_cls(
                        f"**{kwarg_template.name} requires a value type annotation"
                    )
                value_type = self._resolve_type(kwarg_template.type_annotation)
                self._check_assignable(value_type, source_type.value)
                runtime_sources = expr.runtime_kwarg_sources
                if runtime_sources:
                    raise self._type_error_cls(
                        "runtime **dict unpacking into **kwargs currently supports "
                        + "one runtime dict source"
                    )
                expr.runtime_kwarg_sources = [source]
        expr.kw_unpack_args = []

    @override
    def _runtime_kw_unpack_overload_target(
        self,
        expr: HirCall,
        overloads: OverloadSetView[HirFunction] | OverloadSetView[HirNode] | None,
        display_name: str,
    ) -> HirFunction | None:
        if not expr.kw_unpack_args or overloads is None:
            return None
        funcs = [func for func in overloads.funcs if isinstance(func, HirFunction)]
        if len(funcs) == 1:
            return funcs[0]
        if len(funcs) > 1:
            raise self._type_error_cls(
                f"runtime **dict unpacking for {display_name} requires a single overload candidate"
            )
        return None

    @override
    def _runtime_kw_unpack_name_call_target(
        self, expr: HirCall, fallback: HirFunction
    ) -> HirFunction:
        if not expr.kw_unpack_args or not isinstance(expr.callee, HirNameRef):
            return fallback
        scope = expr.scope or expr.callee.scope
        overloads = (
            scope.lookup_overloads(expr.callee.name) if scope is not None else None
        )
        return (
            self._runtime_kw_unpack_overload_target(expr, overloads, expr.callee.name)
            or fallback
        )

    @override
    def _static_keyword_unpack_literal(
        self, source: HirExpression
    ) -> HirDictLiteral | None:
        if isinstance(source, HirDictLiteral):
            return source
        if isinstance(source, HirNameRef) and isinstance(
            source.resolved_def, HirVarDecl
        ):
            initializer = source.resolved_def.initializer
            if isinstance(initializer, HirDictLiteral):
                return initializer
        return None

    @override
    def _infer_nullary_ref_load(self, expr: HirCall) -> bool:
        if expr.args or expr.kwargs:
            return False
        callee_type = self._resolve_type(expr.callee.resolved_type)
        if not isinstance(callee_type, (HirRefType, HirCrefType)):
            return False
        expr.resolved_type = callee_type.inner
        if isinstance(callee_type, HirCrefType):
            expr.is_readonly = True
        return True

    @override
    def _infer_type_object_zero_call(self, expr: HirCall) -> bool:
        callee_type = self._resolve_type(expr.callee.resolved_type)
        if not isinstance(callee_type, HirTypeObjectType):
            return False
        if expr.args or expr.kwargs:
            raise self._type_error_cls(
                "type object zero/default construction does not accept arguments"
            )
        expr.is_type_object_zero_call = True
        expr.resolved_type = self._resolve_type(callee_type.inner)
        return True

    @override
    def _infer_attr_call_expr(self, expr: HirCall) -> None:
        if not isinstance(expr.callee, HirAttr):
            raise TypeError("attribute call inference requires an attribute callee")
        if self._resolve_module_attr_call(expr):
            return
        if self._infer_builtin_attr_call(expr):
            return
        if self._infer_interface_type_object_staticmethod_call(expr):
            return
        if self._infer_class_staticmethod_call(expr):
            return

        obj_type = expr.callee.obj.resolved_type
        if isinstance(self._resolve_type(obj_type), HirCrefType):
            original_obj = expr.callee.obj
            expr.callee.obj = self._coerce_cref_rvalue(expr.callee.obj)
            expr.runtime_dispatch.cref_method_receiver = original_obj
            obj_type = expr.callee.obj.resolved_type

        variant_method = self._resolve_variant_method_call(expr, obj_type)
        if variant_method:
            expr.runtime_dispatch.variant_method_cases = tuple(
                HirVariantMethodCase(member_index, member_type, method)
                for member_index, member_type, method in variant_method
            )
            first_method = variant_method[0][2]
            expr.resolved_type = (
                self._resolve_type(first_method.return_type)
                if first_method.return_type
                else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
            )
            return

        if isinstance(obj_type, (HirUnresolvedType, HirVrefType, HirRefType)):
            self._infer_class_method_call(expr, obj_type)
            if expr.resolved_type is not None:
                return
            if self._infer_attr_value_call_expr(expr, obj_type):
                return

    def _infer_attr_value_call_expr(
        self, expr: HirCall, obj_type: HirType
    ) -> bool:
        if not isinstance(expr.callee, HirAttr):
            raise TypeError("field call inference requires an attribute callee")
        owner_type = (
            obj_type.inner
            if isinstance(obj_type, (HirRefType, HirCrefType))
            else obj_type
        )
        owner_type = self._resolve_type(owner_type)
        if not isinstance(owner_type, HirUnresolvedType):
            return False
        field_type = self._class_field_types_for_attr_object(owner_type).get(
            expr.callee.name
        )
        field_type = self._resolve_type(field_type)
        if not isinstance(field_type, (HirFuncType, HirRefType, HirCrefType)):
            return False
        self._infer_attr_expr(expr.callee)
        if isinstance(field_type, (HirRefType, HirCrefType)):
            return self._infer_nullary_ref_load(expr)
        self._infer_function_value_call_expr(expr, field_type)
        return True
