"""Pure overload candidate matching rules, decoupled from scope-binding lifecycle management."""

from __future__ import annotations

from collections.abc import Callable

from .candidate_outcomes import CandidateMismatch
from .declaration_nodes import HirFunction, HirGenericParam
from .expression_nodes import HirExpression, HirListLiteral
from .type_identity import semantic_types_equal
from .type_nodes import (
    HirIListType,
    HirPrimitiveType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
    PrimitiveKind,
)

__all__: list[str] = [
    "bind_generic_type",
    "match_specificity",
    "matches_function",
    "matches_generic_constraint",
    "matches_type_annotation",
    "type_annotation_specificity",
]

TypeResolver = Callable[[HirType], HirType]
AssignableChecker = Callable[[HirType, HirType], None]


def matches_function(
    func: HirFunction,
    arg_types: list[HirType],
    kwargs: dict[str, HirType],
    *,
    resolve_type: TypeResolver,
    check_assignable: AssignableChecker,
    skip_self: bool = False,
    arg_exprs: list[HirExpression] | None = None,
    kwarg_exprs: dict[str, HirExpression] | None = None,
) -> bool:
    """Return whether a function accepts the given call shape and argument types."""
    params = (
        func.params[1:]
        if skip_self and func.params and func.params[0].name == "self"
        else func.params
    )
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

    assigned: dict[str, tuple[HirType, HirExpression | None]] = {}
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
        annotation = param.surface_type_annotation or param.type_annotation
        if annotation is None:
            continue
        if not matches_type_annotation(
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


def match_specificity(
    func: HirFunction,
    arg_exprs: list[HirExpression] | None,
    kwarg_exprs: dict[str, HirExpression] | None,
    *,
    resolve_type: TypeResolver,
    skip_self: bool = False,
    arg_types: list[HirType] | None = None,
    kwarg_types: dict[str, HirType] | None = None,
) -> int:
    """Compute the semantic specificity of a candidate relative to plain assignability."""
    params = (
        func.params[1:]
        if skip_self and func.params and func.params[0].name == "self"
        else func.params
    )
    positional_params = [p for p in params if not p.is_args and not p.is_kwargs]
    score = 0
    if arg_exprs is not None:
        for param, arg_expr in zip(positional_params, arg_exprs):
            annotation = param.surface_type_annotation or param.type_annotation
            score += type_annotation_specificity(
                annotation,
                arg_expr.resolved_type,
                resolve_type=resolve_type,
            )
            if (
                annotation is not None
                and isinstance(resolve_type(annotation), HirIListType)
                and isinstance(arg_expr, HirListLiteral)
            ):
                score += 11
        positional_count = len(arg_exprs)
    elif arg_types is not None:
        for param, arg_type in zip(positional_params, arg_types):
            annotation = param.surface_type_annotation or param.type_annotation
            score += type_annotation_specificity(
                annotation,
                arg_type,
                resolve_type=resolve_type,
            )
        positional_count = len(arg_types)
    else:
        positional_count = 0
    kwarg_exprs = kwarg_exprs or {}
    kwarg_types = kwarg_types or {}
    for param in positional_params[positional_count:]:
        arg_expr = kwarg_exprs.get(param.name)
        arg_type = (
            arg_expr.resolved_type
            if arg_expr is not None
            else kwarg_types.get(param.name)
        )
        annotation = param.surface_type_annotation or param.type_annotation
        score += type_annotation_specificity(
            annotation,
            arg_type,
            resolve_type=resolve_type,
        )
        if (
            annotation is not None
            and isinstance(resolve_type(annotation), HirIListType)
            and isinstance(arg_expr, HirListLiteral)
        ):
            score += 11
    return score


def type_annotation_specificity(
    annotation: HirType | None,
    arg_type: HirType | None,
    *,
    resolve_type: TypeResolver,
) -> int:
    """Compute the match specificity of a declared type against an argument type."""

    if annotation is None or arg_type is None:
        return 0
    try:
        resolved_annotation = resolve_type(annotation)
        resolved_arg = resolve_type(arg_type)
        if semantic_types_equal(resolved_annotation, resolved_arg):
            return 10
    except CandidateMismatch:
        return 0
    return 0


def matches_type_annotation(
    annotation: HirType,
    arg_type: HirType,
    *,
    arg_expr: HirExpression | None = None,
    generic_params: dict[str, HirGenericParam],
    generic_bindings: dict[str, HirType],
    resolve_type: TypeResolver,
    check_assignable: AssignableChecker,
) -> bool:
    """Return whether a declared type accepts the given argument type."""

    if isinstance(annotation, HirUnresolvedType) and annotation.name in generic_params:
        return bind_generic_type(
            annotation.name,
            arg_type,
            generic_params=generic_params,
            generic_bindings=generic_bindings,
            resolve_type=resolve_type,
            check_assignable=check_assignable,
        )
    try:
        annotation = resolve_type(annotation)
        if isinstance(annotation, HirIListType) and not isinstance(
            arg_expr, HirListLiteral
        ):
            return False
        if isinstance(annotation, HirUnionType):
            members = annotation.members
            return any(
                matches_type_annotation(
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
            except CandidateMismatch:
                variant_is_assignable = False
            else:
                variant_is_assignable = True
            if variant_is_assignable:
                return True
            if (
                isinstance(arg_type, HirPrimitiveType)
                and arg_type.kind == PrimitiveKind.NONETYPE
            ):
                for member in annotation.members:
                    resolved_member = resolve_type(member)
                    if (
                        isinstance(resolved_member, HirPrimitiveType)
                        and resolved_member.kind == PrimitiveKind.NONETYPE
                    ):
                        return True
                return False
            return any(
                matches_type_annotation(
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


def bind_generic_type(
    name: str,
    arg_type: HirType,
    *,
    generic_params: dict[str, HirGenericParam],
    generic_bindings: dict[str, HirType],
    resolve_type: TypeResolver,
    check_assignable: AssignableChecker,
) -> bool:
    """Bind a generic parameter and validate duplicate bindings and constraints."""

    resolved_arg = resolve_type(arg_type)
    previous = generic_bindings.get(name)
    if previous is not None and not semantic_types_equal(
        resolve_type(previous),
        resolved_arg,
    ):
        return False

    generic = generic_params[name]
    constraint = generic.constraint
    if constraint is not None and not matches_generic_constraint(
        constraint,
        resolved_arg,
        resolve_type=resolve_type,
        check_assignable=check_assignable,
    ):
        return False

    generic_bindings[name] = resolved_arg
    return True


def matches_generic_constraint(
    constraint: HirType,
    arg_type: HirType,
    *,
    resolve_type: TypeResolver,
    check_assignable: AssignableChecker,
) -> bool:
    """Return whether an argument type satisfies the generic constraints."""

    constraint = resolve_type(constraint)
    if isinstance(constraint, HirUnionType):
        return any(
            matches_generic_constraint(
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
