"""TypeFlow conditional and short-circuit boolean responsibilities."""

from __future__ import annotations

__all__ = ["ConditionalBoolOps"]

from typing import Protocol, cast

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_constants import DYNAMIC_KWARGS_NAME
from typeflow.engine_helpers import (
    dynamic_dict_key_type_set,
    is_dynamic_dict_key_marker,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import (
    BinOp,
    ConditionalExpr,
)
from typeflow.types import (
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


class _ConditionalBoolOpsHost(Protocol):
    """Minimal host collaboration contract required for conditional/short-circuit analysis."""

    max_variant_members: int

    def _type_set_assignable_to(self, actual: TypeSet, expected: str) -> bool: ...

    def _refine_condition(
        self, expr: object, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv]: ...

    def infer_expr(self, expr: object, env: TypeEnv) -> AbstractValue:
        """Infer the expression value for conditional and short-circuit analysis."""

        ...

    def _infer_expr_for_statement(
        self, expr: object, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]: ...

    def _check_bool_like(self, value: AbstractValue, context: str) -> None: ...

    def _refine_condition_after_statement(
        self, expr: object, value: AbstractValue, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv]: ...

    def _dynamic_kwstar_value(self, value: AbstractValue) -> AbstractValue: ...

    def _infer_conditional_expr(
        self, expr: ConditionalExpr, env: TypeEnv
    ) -> AbstractValue: ...

    def _infer_conditional_expr_for_statement(
        self, expr: ConditionalExpr, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]: ...

    def _infer_short_circuit_boolop(
        self, expr: BinOp, env: TypeEnv
    ) -> AbstractValue: ...

    def _infer_short_circuit_boolop_for_statement(
        self, expr: BinOp, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]: ...


class ConditionalBoolOps:
    """Infer conditional expression and short-circuit boolean effects."""

    def _expand_kwstar_arg(
        self: _ConditionalBoolOpsHost, value: AbstractValue
    ) -> list[tuple[str, AbstractValue]]:
        # Cross-responsibility host contract.
        dynamic_kwstar_value = self._dynamic_kwstar_value  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        type_set_assignable_to = self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        if value.type_set.is_top:
            raise TypeFlowError(
                "dynamic **kwargs requires dict[str, T] or a statically known string-key "
                + "dict literal"
            )
        if any(member.kind != TypeKind.DICT for member in value.type_set.members):
            raise TypeFlowError(
                f"**kwargs expects dict value, got {value.type_set.to_storage_type()}"
            )
        if value.const_value is UNKNOWN_CONST:
            return [(DYNAMIC_KWARGS_NAME, dynamic_kwstar_value(value))]
        if not isinstance(value.const_value, tuple):
            raise TypeFlowError(
                "dynamic **kwargs requires a statically known string-key dict literal"
            )
        kwargs: list[tuple[str, AbstractValue]] = []
        seen: set[str] = set()
        for raw_item in cast(tuple[object, ...], value.const_value):
            if not isinstance(raw_item, tuple):
                raise TypeFlowError(
                    "dynamic **kwargs requires a statically known string-key dict literal"
                )
            item = cast(tuple[object, ...], raw_item)
            if len(item) != 2 or not isinstance(item[1], AbstractValue):
                raise TypeFlowError(
                    "dynamic **kwargs requires a statically known string-key dict literal"
                )
            name = item[0]
            arg = item[1]
            if is_dynamic_dict_key_marker(name):
                key_set = dynamic_dict_key_type_set(name)
                if not type_set_assignable_to(key_set, "str"):
                    raise TypeFlowError(
                        "dynamic **kwargs requires a statically known string-key dict literal"
                    )
                kwargs.append((DYNAMIC_KWARGS_NAME, arg))
                continue
            if not isinstance(name, str):
                raise TypeFlowError(
                    "dynamic **kwargs requires a statically known string-key dict literal"
                )
            if name in seen:
                raise TypeFlowError(f"duplicate **kwargs key '{name}'")
            seen.add(name)
            kwargs.append((name, arg))
        return kwargs

    def _dynamic_kwstar_value(
        self: _ConditionalBoolOpsHost, value: AbstractValue
    ) -> AbstractValue:
        current_storage = (
            value.type_set.to_storage_type()
            if not value.type_set.is_top and not value.type_set.is_bottom
            else None
        )
        storage_type = value.storage_type
        if (
            storage_type is not None
            and storage_type != "unknown"
            and storage_type != current_storage
        ):
            storage = parse_type(storage_type)
            if (
                storage.kind != TypeKind.DICT
                or len(storage.args) != 2
                or storage.args[0] != parse_type("str")
            ):
                raise TypeFlowError(
                    "dynamic **kwargs requires dict[str, T] or a statically known string-key "
                    + "dict literal"
                )
            return AbstractValue.from_type_set(
                TypeSet.from_iterable(type_members_from_storage_type(storage.args[1])),
                storage_type=str(storage.args[1]),
                object_ids=value.contained_object_ids,
                contained_object_ids=value.contained_object_ids,
                local_ref_targets=value.local_ref_targets,
                origin="dynamic **kwargs",
            )
        result = TypeSet.bottom()
        for member in value.type_set.members:
            if (
                member.kind != TypeKind.DICT
                or len(member.args) != 2
                or member.args[0] != parse_type("str")
            ):
                raise TypeFlowError(
                    "dynamic **kwargs requires dict[str, T] or a statically known string-key "
                    + "dict literal"
                )
            result = result.join(
                TypeSet.from_iterable(type_members_from_storage_type(member.args[1])),
                max_members=self.max_variant_members,
            )
        return AbstractValue.from_type_set(
            result,
            object_ids=value.contained_object_ids,
            contained_object_ids=value.contained_object_ids,
            local_ref_targets=value.local_ref_targets,
            origin="dynamic **kwargs",
        )

    def _infer_conditional_expr(
        self: _ConditionalBoolOpsHost, expr: ConditionalExpr, env: TypeEnv
    ) -> AbstractValue:
        # Cross-responsibility host contract.
        refine_condition = self._refine_condition  # pyright: ignore[reportPrivateUsage]
        true_env, false_env = refine_condition(expr.condition, env)
        true_value = self.infer_expr(expr.true_expr, true_env)
        false_value = self.infer_expr(expr.false_expr, false_env)
        return true_value.join(false_value, max_members=self.max_variant_members)

    def _infer_conditional_expr_for_statement(
        self: _ConditionalBoolOpsHost, expr: ConditionalExpr, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]:
        # Cross-responsibility host contract.
        infer_expr_for_statement = self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        check_bool_like = self._check_bool_like  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        refine_condition_after_statement = self._refine_condition_after_statement  # pyright: ignore[reportPrivateUsage]
        condition_value, condition_env = infer_expr_for_statement(expr.condition, env)
        check_bool_like(condition_value, "conditional expression")
        true_env, false_env = refine_condition_after_statement(
            expr.condition, condition_value, condition_env
        )
        true_value, true_out = infer_expr_for_statement(expr.true_expr, true_env)
        false_value, false_out = infer_expr_for_statement(expr.false_expr, false_env)
        value = true_value.join(false_value, max_members=self.max_variant_members)
        out = true_out.join(false_out, max_members=self.max_variant_members)
        return value, out

    def _infer_short_circuit_boolop(
        self: _ConditionalBoolOpsHost, expr: BinOp, env: TypeEnv
    ) -> AbstractValue:
        # Cross-responsibility host contract.
        check_bool_like = self._check_bool_like  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        refine_condition = self._refine_condition  # pyright: ignore[reportPrivateUsage]
        left = self.infer_expr(expr.left, env)
        check_bool_like(left, f"operator {expr.op}")
        if expr.op == "and":
            right_env, skipped_env = refine_condition(expr.left, env)
        else:
            skipped_env, right_env = refine_condition(expr.left, env)
        right = AbstractValue.bottom()
        if right_env.reachable:
            right = self.infer_expr(expr.right, right_env)
            check_bool_like(right, f"operator {expr.op}")
        const_value = UNKNOWN_CONST
        if expr.op == "and":
            if not right_env.reachable:
                const_value = False
            elif left.const_value is True and right.const_value is not UNKNOWN_CONST:
                const_value = right.const_value
            elif right.const_value is False:
                const_value = False
        else:
            if not right_env.reachable:
                const_value = True
            elif left.const_value is False and right.const_value is not UNKNOWN_CONST:
                const_value = right.const_value
            elif right.const_value is True:
                const_value = True
        if not skipped_env.reachable and right.const_value is not UNKNOWN_CONST:
            const_value = right.const_value
        return AbstractValue.of_type(
            "bool", const_value=const_value, origin=f"short-circuit {expr.op}"
        )

    def _infer_short_circuit_boolop_for_statement(
        self: _ConditionalBoolOpsHost, expr: BinOp, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]:
        # Cross-responsibility host contract.
        infer_expr_for_statement = self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        check_bool_like = self._check_bool_like  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        refine_condition_after_statement = self._refine_condition_after_statement  # pyright: ignore[reportPrivateUsage]
        left, left_out = infer_expr_for_statement(expr.left, env)
        check_bool_like(left, f"operator {expr.op}")
        if expr.op == "and":
            right_env, skipped_env = refine_condition_after_statement(
                expr.left, left, left_out
            )
        else:
            skipped_env, right_env = refine_condition_after_statement(
                expr.left, left, left_out
            )
        right = AbstractValue.bottom()
        right_out = TypeEnv.unreachable()
        if right_env.reachable:
            right, right_out = infer_expr_for_statement(expr.right, right_env)
            check_bool_like(right, f"operator {expr.op}")
        out = skipped_env.join(right_out, max_members=self.max_variant_members)
        const_value = UNKNOWN_CONST
        if expr.op == "and":
            if not right_env.reachable:
                const_value = False
            elif left.const_value is True and right.const_value is not UNKNOWN_CONST:
                const_value = right.const_value
            elif right.const_value is False:
                const_value = False
        else:
            if not right_env.reachable:
                const_value = True
            elif left.const_value is False and right.const_value is not UNKNOWN_CONST:
                const_value = right.const_value
            elif right.const_value is True:
                const_value = True
        if not skipped_env.reachable and right.const_value is not UNKNOWN_CONST:
            const_value = right.const_value
        return AbstractValue.of_type(
            "bool", const_value=const_value, origin=f"short-circuit {expr.op}"
        ), out
