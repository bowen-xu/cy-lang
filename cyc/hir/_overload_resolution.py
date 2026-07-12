"""Pure overload-candidate matching rules.

This module is intentionally independent from scope mutation.  It answers
whether a candidate matches and how specific that match is; ``overloader``
continues to own binding lifetime and source-order semantics.
"""

from __future__ import annotations

from typing import Callable

from .candidate_outcomes import CandidateMismatch
from .type_identity import semantic_types_equal

from .nodes import (
    HirFunction,
    HirIListType,
    HirListLiteral,
    HirPrimitiveType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
    PrimitiveKind,
)


TypeResolver = Callable[[HirType], HirType]
AssignableChecker = Callable[[HirType, HirType], None]


def _matches_function(
    func: HirFunction,
    arg_types: list[HirType],
    kwargs: dict[str, HirType],
    *,
    resolve_type: TypeResolver,
    check_assignable: AssignableChecker,
    skip_self: bool = False,
    arg_exprs: list | None = None,
    kwarg_exprs: dict | None = None,
) -> bool:
    """Return whether one function can accept the given call shape/types."""
    params = func.params[1:] if skip_self and func.params and func.params[0].name == "self" else func.params
    generic_params = {param.name: param for param in func.generic_params}
    generic_bindings: dict[str, HirType] = {}

    args_index = next((i for i, p in enumerate(params) if p.is_args), None)
    if args_index is None:
        positional_params = [p for p in params if not p.is_args and not p.is_kwargs]
        keyword_params = positional_params
    else:
        positional_params = [p for p in params[:args_index] if not p.is_kwargs]
        keyword_params = [p for p in params if not p.is_args and not p.is_kwargs]
    has_args = any(p.is_args for p in params)
    has_kwargs = any(p.is_kwargs for p in params)

    if len(arg_types) > len(positional_params) and not has_args:
        return False

    assigned: dict[str, tuple[HirType, object | None]] = {}
    arg_exprs = arg_exprs or []
    kwarg_exprs = kwarg_exprs or {}
    for index, (param, arg_type) in enumerate(zip(positional_params, arg_types)):
        arg_expr = arg_exprs[index] if index < len(arg_exprs) else None
        assigned[param.name] = (arg_type, arg_expr)

    for name, kw_type in kwargs.items():
        if name in assigned:
            return False
        param = next((p for p in keyword_params if p.name == name), None)
        if param is None:
            if has_kwargs:
                continue
            return False
        assigned[name] = (kw_type, kwarg_exprs.get(name))

    for param in keyword_params:
        assigned_arg = assigned.get(param.name)
        if assigned_arg is None:
            if param.default is not None:
                continue
            return False
        arg_type, arg_expr = assigned_arg
        annotation = getattr(param, "_surface_type_annotation", None) or param.type_annotation
        if annotation is None:
            continue
        if not _matches_type_annotation(
            annotation,
            arg_type,
            arg_expr=arg_expr,
            generic_params=generic_params,
            generic_bindings=generic_bindings,
            resolve_type=resolve_type,
            check_assignable=check_assignable,
        ):
            return False

    return True


def _match_specificity(
    func: HirFunction,
    arg_exprs: list | None,
    kwarg_exprs: dict | None,
    *,
    resolve_type: TypeResolver,
    skip_self: bool = False,
) -> int:
    """Rank matches that are semantically more specific than ordinary assignability."""
    params = func.params[1:] if skip_self and func.params and func.params[0].name == "self" else func.params
    positional_params = [p for p in params if not p.is_args and not p.is_kwargs]
    score = 0
    for param, arg_expr in zip(positional_params, arg_exprs or []):
        annotation = getattr(param, "_surface_type_annotation", None) or param.type_annotation
        score += _type_annotation_specificity(annotation, getattr(arg_expr, "resolved_type", None), resolve_type=resolve_type)
        if isinstance(resolve_type(annotation), HirIListType) and isinstance(arg_expr, HirListLiteral):
            score += 1
    kwarg_exprs = kwarg_exprs or {}
    for param in positional_params[len(arg_exprs or []):]:
        arg_expr = kwarg_exprs.get(param.name)
        annotation = getattr(param, "_surface_type_annotation", None) or param.type_annotation
        score += _type_annotation_specificity(annotation, getattr(arg_expr, "resolved_type", None), resolve_type=resolve_type)
        if isinstance(resolve_type(annotation), HirIListType) and isinstance(arg_expr, HirListLiteral):
            score += 1
    return score


def _type_annotation_specificity(
    annotation: HirType | None,
    arg_type: HirType | None,
    *,
    resolve_type: TypeResolver,
) -> int:
    if annotation is None or arg_type is None:
        return 0
    try:
        resolved_annotation = resolve_type(annotation)
        resolved_arg = resolve_type(arg_type)
        if (
            isinstance(resolved_annotation, HirPrimitiveType)
            and isinstance(resolved_arg, HirPrimitiveType)
            and resolved_annotation.kind == resolved_arg.kind
        ):
            return 10
    except CandidateMismatch:
        return 0
    return 0


def _matches_type_annotation(
    annotation: HirType,
    arg_type: HirType,
    *,
    arg_expr=None,
    generic_params: dict,
    generic_bindings: dict[str, HirType],
    resolve_type: TypeResolver,
    check_assignable: AssignableChecker,
) -> bool:
    if isinstance(annotation, HirUnresolvedType) and annotation.name in generic_params:
        return _bind_generic_type(
            annotation.name,
            arg_type,
            generic_params=generic_params,
            generic_bindings=generic_bindings,
            resolve_type=resolve_type,
            check_assignable=check_assignable,
        )
    try:
        annotation = resolve_type(annotation)
        if isinstance(annotation, HirIListType) and not isinstance(arg_expr, HirListLiteral):
            return False
        if isinstance(annotation, HirUnionType):
            members = annotation.members
            return any(
                _matches_type_annotation(
                    member,
                    arg_type,
                    arg_expr=arg_expr,
                    generic_params=generic_params,
                    generic_bindings=generic_bindings,
                    resolve_type=resolve_type,
                    check_assignable=check_assignable,
                )
                for member in members
            )
        if isinstance(annotation, HirVariantType):
            try:
                check_assignable(annotation, arg_type)
                return True
            except CandidateMismatch:
                pass
            if isinstance(arg_type, HirPrimitiveType) and arg_type.kind == PrimitiveKind.NONETYPE:
                return any(
                    isinstance(resolve_type(member), HirPrimitiveType)
                    and resolve_type(member).kind == PrimitiveKind.NONETYPE
                    for member in annotation.members
                )
            return any(
                _matches_type_annotation(
                    member,
                    arg_type,
                    arg_expr=arg_expr,
                    generic_params=generic_params,
                    generic_bindings=generic_bindings,
                    resolve_type=resolve_type,
                    check_assignable=check_assignable,
                )
                for member in annotation.members
            )
        check_assignable(annotation, arg_type)
    except CandidateMismatch:
        return False
    return True


def _bind_generic_type(
    name: str,
    arg_type: HirType,
    *,
    generic_params: dict,
    generic_bindings: dict[str, HirType],
    resolve_type: TypeResolver,
    check_assignable: AssignableChecker,
) -> bool:
    resolved_arg = resolve_type(arg_type)
    previous = generic_bindings.get(name)
    if previous is not None and not semantic_types_equal(
        resolve_type(previous),
        resolved_arg,
    ):
        return False

    generic = generic_params[name]
    constraint = getattr(generic, "constraint", None)
    if constraint is not None and not _matches_generic_constraint(
        constraint,
        resolved_arg,
        resolve_type=resolve_type,
        check_assignable=check_assignable,
    ):
        return False

    generic_bindings[name] = resolved_arg
    return True


def _matches_generic_constraint(
    constraint: HirType,
    arg_type: HirType,
    *,
    resolve_type: TypeResolver,
    check_assignable: AssignableChecker,
) -> bool:
    constraint = resolve_type(constraint)
    if isinstance(constraint, HirUnionType):
        return any(
            _matches_generic_constraint(
                member,
                arg_type,
                resolve_type=resolve_type,
                check_assignable=check_assignable,
            )
            for member in constraint.members
        )
    try:
        check_assignable(constraint, arg_type)
    except CandidateMismatch:
        return False
    return True
