"""Generic call inference 的 variadic_rewrite 职责分片 4。"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING

from cyc.hir._nodes_declarations import HirClass, HirFunction
from cyc.hir._nodes_expressions import (
    HirArrayConsExpr,
    HirAttr,
    HirBinOp,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDictLiteral,
    HirExpression,
    HirKwStarArg,
    HirListLiteral,
    HirNameRef,
    HirNewExpr,
    HirRefExpr,
    HirSetLiteral,
    HirSlice,
    HirStarArg,
    HirSubscript,
    HirTernary,
    HirTupleLiteral,
    HirUnaryOp,
    HirUnsafeCastExpr,
    HirVariantConsExpr,
    HirVrefExpr,
)
from cyc.hir._nodes_statements import HirVarDecl
from cyc.hir._nodes_types import HirType, HirUnionType
from cyc.hir.function_specialization import FunctionSpecializationKind

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.generic_call_contract import GenericCallInferenceContext

__all__: list[str] = ["UnionParameterSpecializationMixin"]


class UnionParameterSpecializationMixin:
    """封装 variadic_rewrite 阶段的特化与替换规则。"""

    def _rebind_varargs_expr(
        self: GenericCallInferenceContext,
        expr: HirExpression,
        env: dict[str, HirVarDecl],
    ) -> None:
        if isinstance(expr, HirNameRef):
            target = env.get(expr.name)
            if target is not None:
                expr.resolved_def = target
                expr.resolved_type = target.resolved_type
            return
        if isinstance(expr, HirCall):
            self._rebind_varargs_expr(expr.callee, env)
            for arg in expr.args:
                self._rebind_varargs_expr(arg, env)
            for arg in expr.kwargs.values():
                self._rebind_varargs_expr(arg, env)
            for arg in expr.kw_unpack_args:
                self._rebind_varargs_expr(arg, env)
            return
        if isinstance(expr, HirStarArg):
            self._rebind_varargs_expr(expr.value, env)
            return
        if isinstance(expr, HirKwStarArg):
            self._rebind_varargs_expr(expr.value, env)
            return
        if isinstance(expr, HirBinOp):
            self._rebind_varargs_expr(expr.left, env)
            self._rebind_varargs_expr(expr.right, env)
            return
        if isinstance(expr, HirUnaryOp):
            self._rebind_varargs_expr(expr.operand, env)
            return
        if isinstance(expr, HirTernary):
            self._rebind_varargs_expr(expr.cond, env)
            self._rebind_varargs_expr(expr.true_val, env)
            self._rebind_varargs_expr(expr.false_val, env)
            return
        if isinstance(expr, HirAttr):
            self._rebind_varargs_expr(expr.obj, env)
            return
        if isinstance(expr, HirSubscript):
            self._rebind_varargs_expr(expr.obj, env)
            self._rebind_varargs_expr(expr.index, env)
            return
        if isinstance(expr, HirSlice):
            for part in (expr.start, expr.stop, expr.step):
                if part is not None:
                    self._rebind_varargs_expr(part, env)
            return
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            self._rebind_varargs_expr(expr.target, env)
            return
        if isinstance(expr, HirCrefLoadExpr):
            self._rebind_varargs_expr(expr.source, env)
            return
        if isinstance(expr, HirVrefExpr):
            self._rebind_varargs_expr(expr.target, env)
            return
        if isinstance(expr, HirUnsafeCastExpr):
            self._rebind_varargs_expr(expr.value, env)
            return
        if isinstance(expr, HirNewExpr):
            if expr.placement is not None:
                self._rebind_varargs_expr(expr.placement, env)
            for arg in expr.args:
                self._rebind_varargs_expr(arg, env)
            for arg in expr.kwargs.values():
                self._rebind_varargs_expr(arg, env)
            return
        if isinstance(expr, HirArrayConsExpr):
            for element in expr.elements:
                self._rebind_varargs_expr(element, env)
            return
        if isinstance(expr, (HirListLiteral, HirTupleLiteral, HirSetLiteral)):
            for element in expr.elements:
                self._rebind_varargs_expr(element, env)
            return
        if isinstance(expr, HirDictLiteral):
            for key, value in expr.entries:
                self._rebind_varargs_expr(key, env)
                self._rebind_varargs_expr(value, env)
            return
        if isinstance(expr, HirVariantConsExpr):
            self._rebind_varargs_expr(expr.value, env)

    def _monomorphize_union_params(
        self: GenericCallInferenceContext,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        kwargs = kwargs or {}
        params = (
            func.params[1:]
            if skip_self and func.params and func.params[0].name == "self"
            else func.params
        )
        params = [param for param in params if not param.is_args and not param.is_kwargs]
        param_args: dict[str, HirExpression] = {}
        for index, arg in enumerate(args):
            if index >= len(params):
                break
            param_args[params[index].name] = arg
        for name, arg in kwargs.items():
            param_args[name] = arg

        concrete_types: dict[str, HirType] = {}
        for param in params:
            if param.type_annotation is None:
                continue
            param_type = self._resolve_type(param.type_annotation)
            if not isinstance(param_type, HirUnionType):
                continue
            arg = param_args.get(param.name)
            if arg is None and param.default is not None:
                arg = param.default
                if arg.resolved_type is None:
                    self._infer_expr(arg)
            if arg is None:
                raise self._type_error_cls(
                    f"Cannot specialize union parameter {param.name} without an argument"
                )
            arg_type = arg.resolved_type
            if arg_type is None:
                raise self._type_error_cls(f"Cannot infer type for union parameter {param.name}")
            concrete = self._resolve_type(arg_type)
            self._check_assignable(param_type, concrete)
            concrete_types[param.name] = concrete
        if not concrete_types:
            return None

        type_key = "_".join(
            f"{name}_{self._type_key(typ)}" for name, typ in sorted(concrete_types.items())
        )
        key = f"{func.name}__union_{type_key}"
        existing = next((item for item in self._mono_instances if item.name == key), None)
        if existing is not None:
            return existing
        if owner_class is not None:
            existing = next(
                (
                    item
                    for item in owner_class.members
                    if isinstance(item, HirFunction) and item.name == key
                ),
                None,
            )
            if existing is not None:
                return existing

        instance = copy.deepcopy(func)
        instance.name = key
        instance.is_template = False
        instance.specialization.mark_instance(
            FunctionSpecializationKind.UNION_PARAMETER,
            template=func,
        )
        for param in instance.params:
            if param.name in concrete_types:
                param.type_annotation = copy.deepcopy(concrete_types[param.name])
                if param.declaration is not None:
                    param.declaration.type_annotation = param.type_annotation
                    param.declaration.resolved_type = param.type_annotation
        self._clear_inferred_function(instance)
        if owner_class is not None:
            owner_class.members.append(instance)
        else:
            self._mono_instances.append(instance)
        return instance
