"""TypeFlow operator inference responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

__all__ = ["Operators"]

from dataclasses import replace

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import EffectContext, TypeFlowError
from typeflow.functions import FunctionDef
from typeflow.model import (
    Expr,
    FieldAccess,
    IndexAccess,
    Literal,
    Name,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
)


class _OperatorsHost(Protocol):
    """Minimal host contract required for operator inference and ownership effects."""

    max_variant_members: int
    _next_container_site: int
    _effect_stack: list[EffectContext]
    _lambda_defs: dict[str, tuple[FunctionDef, TypeEnv]]
    _lambda_captures: dict[str, frozenset[str]]

    _field_index_param_field_access_path: Callable[
        [Expr], tuple[Name | None, tuple[str, ...], str | None, tuple[str, ...]]
    ]
    _param_child_delete_index_marker: Callable[[str], Name | None]
    _field_index_field_access_path: Callable[
        [Expr], tuple[Name | None, tuple[str, ...], object, tuple[str, ...]]
    ]
    _index_param_field_access_path: Callable[
        [Expr], tuple[Name | None, str | None, tuple[str, ...]]
    ]
    _index_field_access_path: Callable[
        [Expr], tuple[Name | None, object, tuple[str, ...]]
    ]
    _field_access_path: Callable[[Expr], tuple[Name | None, tuple[str, ...]]]
    _infer_membership_op: Callable[..., AbstractValue]
    _binop_result_type: Callable[[str, TypeKey, TypeKey], str | None]
    _static_binop_const: Callable[..., object]
    _infer_class_binop_overload: Callable[..., AbstractValue | None]
    _infer_class_reflected_binop_overload: Callable[..., AbstractValue | None]
    _static_equality_result: Callable[..., object]
    _is_ref_like_type: Callable[[TypeKey], bool]
    _static_list_entries: Callable[[AbstractValue], tuple[AbstractValue, ...] | None]
    _values_local_ref_targets: Callable[[tuple[AbstractValue, ...]], frozenset[str]]
    _values_contained_object_ids: Callable[[tuple[AbstractValue, ...]], frozenset[str]]
    _static_tuple_search_entries: Callable[
        [AbstractValue, TypeKey], tuple[AbstractValue, ...] | None
    ]
    _tuple_const_from_values: Callable[..., object]

    def _param_child_delete_path(self, expr: Expr) -> tuple[object, ...] | None: ...

    def _record_stop_iteration_raise(self) -> None: ...

    def _escape_value(self, *args: object, **kwargs: object) -> TypeEnv: ...

    def _infer_binop(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _ref_pointer_arithmetic_value(
        self, *args: object, **kwargs: object
    ) -> AbstractValue | None: ...

    def _infer_identity_op(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _static_identity_result(self, *args: object, **kwargs: object) -> object: ...

    def _static_reference_identity(
        self, *args: object, **kwargs: object
    ) -> tuple[str, object] | None: ...

    def _infer_list_concat_op(
        self, *args: object, **kwargs: object
    ) -> AbstractValue | None: ...

    def _infer_tuple_concat_op(
        self, *args: object, **kwargs: object
    ) -> AbstractValue | None: ...

    def _static_tuple_search_entries_for_value(
        self, value: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _binop_candidate_types(self, typ: TypeKey) -> tuple[TypeKey, ...]: ...


class Operators:
    """Infer identity, reference, list/tuple concat, and binary operators."""

    _next_container_site: int = 0

    def _param_child_delete_path(
        self: _OperatorsHost, expr: Expr
    ) -> tuple[object, ...] | None:
        field_index_param_field_access_path = (
            # Cross-responsibility host contract.
            self._field_index_param_field_access_path  # pyright: ignore[reportPrivateUsage]
        )
        param_child_delete_index_marker = (
            # Cross-responsibility host contract.
            self._param_child_delete_index_marker  # pyright: ignore[reportPrivateUsage]
        )
        field_index_field_access_path = (
            # Cross-responsibility host contract.
            self._field_index_field_access_path  # pyright: ignore[reportPrivateUsage]
        )
        index_param_field_access_path = (
            # Cross-responsibility host contract.
            self._index_param_field_access_path  # pyright: ignore[reportPrivateUsage]
        )
        index_field_access_path = (
            # Cross-responsibility host contract.
            self._index_field_access_path  # pyright: ignore[reportPrivateUsage]
        )
        field_access_path = (
            # Cross-responsibility host contract.
            self._field_access_path  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, FieldAccess):
            root, container_path, index_param_name, field_path = (
                field_index_param_field_access_path(expr)
            )
            if (
                root is not None
                and container_path
                and index_param_name is not None
                and field_path
            ):
                index_marker = param_child_delete_index_marker(index_param_name)
                if index_marker is not None:
                    return (
                        "field_index_field",
                        root.name,
                        container_path,
                        index_marker,
                        field_path,
                    )
            root, container_path, index_value, field_path = (
                field_index_field_access_path(expr)
            )
            if root is not None and container_path and field_path:
                return (
                    "field_index_field",
                    root.name,
                    container_path,
                    index_value,
                    field_path,
                )
            root, index_param_name, field_path = index_param_field_access_path(expr)
            if root is not None and index_param_name is not None and field_path:
                index_marker = param_child_delete_index_marker(index_param_name)
                if index_marker is not None:
                    return ("index_field", root.name, index_marker, field_path)
            root, index_value, field_path = index_field_access_path(expr)
            if root is not None and field_path:
                return ("index_field", root.name, index_value, field_path)
            root, field_path = field_access_path(expr)
            if root is not None and field_path:
                return ("field", root.name, field_path)
            return None
        if isinstance(expr, IndexAccess):
            if isinstance(expr.receiver, Name) and isinstance(expr.index, Name):
                index_marker = param_child_delete_index_marker(expr.index.name)
                if index_marker is not None:
                    return ("index", expr.receiver.name, index_marker)
            if isinstance(expr.receiver, Name) and isinstance(expr.index, Literal):
                return ("index", expr.receiver.name, expr.index.value)
            if isinstance(expr.index, Name):
                root, field_path = field_access_path(expr.receiver)
                index_marker = param_child_delete_index_marker(expr.index.name)
                if root is not None and field_path and index_marker is not None:
                    return ("field_index", root.name, field_path, index_marker)
            if isinstance(expr.index, Literal):
                root, field_path = field_access_path(expr.receiver)
                if root is not None and field_path:
                    return ("field_index", root.name, field_path, expr.index.value)
        return None

    def _record_stop_iteration_raise(self: _OperatorsHost) -> None:
        effect_stack = (
            # Cross-responsibility host contract.
            self._effect_stack  # pyright: ignore[reportPrivateUsage]
        )
        if effect_stack:
            effect_stack[-1].record_stop_iteration()

    def _escape_value(
        self: _OperatorsHost,
        value: AbstractValue,
        env: TypeEnv,
        *,
        visited_callables: frozenset[str] | None = None,
        visited_values: frozenset[int] | None = None,
    ) -> TypeEnv:
        escape_value = (
            # Cross-responsibility host contract.
            self._escape_value  # pyright: ignore[reportPrivateUsage]
        )
        lambda_defs = (
            # Cross-responsibility host contract.
            self._lambda_defs  # pyright: ignore[reportPrivateUsage]
        )
        lambda_captures = (
            # Cross-responsibility host contract.
            self._lambda_captures  # pyright: ignore[reportPrivateUsage]
        )
        visited_callables = (
            frozenset() if visited_callables is None else visited_callables
        )
        visited_values = frozenset() if visited_values is None else visited_values
        value_id = id(value)
        if value_id in visited_values:
            return env
        next_values = frozenset((*visited_values, value_id))
        current = env.escape_value(value)
        for _, child_value in env.static_child_values(value):
            current = escape_value(
                child_value,
                current,
                visited_callables=visited_callables,
                visited_values=next_values,
            )
        for target in sorted(value.ref_targets):
            binding = current.lookup(target)
            if binding is None or not binding.initialized or binding.deleted:
                continue
            current = escape_value(
                binding.value,
                current,
                visited_callables=visited_callables,
                visited_values=next_values,
            )
        for callable_id in sorted(value.callable_ids - visited_callables):
            lambda_def = lambda_defs.get(callable_id)
            if lambda_def is None:
                continue
            _, captured_env = lambda_def
            next_visited = frozenset((*visited_callables, callable_id))
            for capture_name in sorted(lambda_captures.get(callable_id, frozenset())):
                binding = captured_env.lookup(capture_name)
                if binding is None:
                    continue
                if not binding.initialized or binding.deleted:
                    continue
                current = escape_value(
                    binding.value,
                    current,
                    visited_callables=next_visited,
                    visited_values=next_values,
                )
        return current

    def _infer_binop(
        self: _OperatorsHost,
        op: str,
        left: AbstractValue,
        right: AbstractValue,
        *,
        site_key: str | None = None,
    ) -> AbstractValue:
        infer_identity_op = (
            # Cross-responsibility host contract.
            self._infer_identity_op  # pyright: ignore[reportPrivateUsage]
        )
        infer_membership_op = (
            # Cross-responsibility host contract.
            self._infer_membership_op  # pyright: ignore[reportPrivateUsage]
        )
        infer_tuple_concat_op = (
            # Cross-responsibility host contract.
            self._infer_tuple_concat_op  # pyright: ignore[reportPrivateUsage]
        )
        infer_list_concat_op = (
            # Cross-responsibility host contract.
            self._infer_list_concat_op  # pyright: ignore[reportPrivateUsage]
        )
        binop_candidate_types = (
            # Cross-responsibility host contract.
            self._binop_candidate_types  # pyright: ignore[reportPrivateUsage]
        )
        binop_result_type = (
            # Cross-responsibility host contract.
            self._binop_result_type  # pyright: ignore[reportPrivateUsage]
        )
        static_binop_const = (
            # Cross-responsibility host contract.
            self._static_binop_const  # pyright: ignore[reportPrivateUsage]
        )
        ref_pointer_arithmetic_value = (
            # Cross-responsibility host contract.
            self._ref_pointer_arithmetic_value  # pyright: ignore[reportPrivateUsage]
        )
        infer_class_binop_overload = (
            # Cross-responsibility host contract.
            self._infer_class_binop_overload  # pyright: ignore[reportPrivateUsage]
        )
        infer_class_reflected_binop_overload = (
            # Cross-responsibility host contract.
            self._infer_class_reflected_binop_overload  # pyright: ignore[reportPrivateUsage]
        )
        static_equality_result = (
            # Cross-responsibility host contract.
            self._static_equality_result  # pyright: ignore[reportPrivateUsage]
        )
        if op in {"is", "is not"}:
            return infer_identity_op(op, left, right)
        if op in {"in", "not in"}:
            return infer_membership_op(op, left, right)
        if op == "+":
            tuple_concat = infer_tuple_concat_op(left, right)
            if tuple_concat is not None:
                return tuple_concat
            list_concat = infer_list_concat_op(left, right, site_key=site_key)
            if list_concat is not None:
                return list_concat
        if left.type_set.is_top or right.type_set.is_top:
            return AbstractValue.unknown(origin=f"binop {op}")
        result = AbstractValue.bottom()
        invalid: list[tuple[TypeKey, TypeKey]] = []
        for left_type in left.type_set.members:
            for expanded_left_type in binop_candidate_types(left_type):
                for right_type in right.type_set.members:
                    for expanded_right_type in binop_candidate_types(right_type):
                        resolved = binop_result_type(
                            op, expanded_left_type, expanded_right_type
                        )
                        if resolved is not None:
                            const_value = static_binop_const(
                                op,
                                left,
                                expanded_left_type,
                                right,
                                expanded_right_type,
                                resolved,
                            )
                            pointer_arithmetic = ref_pointer_arithmetic_value(
                                op,
                                left,
                                expanded_left_type,
                                right,
                                expanded_right_type,
                                resolved,
                            )
                            if pointer_arithmetic is not None:
                                result = result.join(
                                    pointer_arithmetic,
                                    max_members=self.max_variant_members,
                                )
                                continue
                            result = result.join(
                                AbstractValue.of_type(
                                    resolved,
                                    const_value=const_value,
                                    origin=f"binop {op}",
                                ),
                                max_members=self.max_variant_members,
                            )
                            continue
                        overloaded = infer_class_binop_overload(
                            op, left, expanded_left_type, right, expanded_right_type
                        )
                        if overloaded is None:
                            overloaded = infer_class_reflected_binop_overload(
                                op,
                                left,
                                expanded_left_type,
                                right,
                                expanded_right_type,
                            )
                        if overloaded is None:
                            invalid.append((expanded_left_type, expanded_right_type))
                        else:
                            result = result.join(
                                overloaded, max_members=self.max_variant_members
                            )
        if invalid:
            pairs = ", ".join(f"{l} {op} {r}" for l, r in invalid)
            raise TypeFlowError(
                f"operator '{op}' is not valid for possible type pair(s): {pairs}"
            )
        if op in {"==", "!="}:
            compared = static_equality_result(left, None, right, None)
            if compared is not UNKNOWN_CONST:
                return AbstractValue.of_type(
                    "bool",
                    const_value=compared if op == "==" else not compared,
                    origin=f"binop {op}",
                )
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _ref_pointer_arithmetic_value(
        self: _OperatorsHost,
        op: str,
        left: AbstractValue,
        left_type: TypeKey,
        _right: AbstractValue,
        right_type: TypeKey,
        resolved: str,
    ) -> AbstractValue | None:
        resolved_type = parse_type(resolved)
        if (
            op not in {"+", "-"}
            or resolved_type.kind != TypeKind.REF
            or left_type.kind != TypeKind.REF
            or right_type != parse_type("int64")
        ):
            return None
        return AbstractValue.of_type(
            resolved,
            object_ids=left.object_ids,
            contained_object_ids=left.contained_object_ids,
            borrow_targets=left.borrow_targets,
            local_ref_targets=left.local_ref_targets,
            param_ref_targets=left.param_ref_targets,
            origin=f"ref pointer {op}",
        )

    def _infer_identity_op(
        self: _OperatorsHost, op: str, left: AbstractValue, right: AbstractValue
    ) -> AbstractValue:
        static_identity_result = (
            # Cross-responsibility host contract.
            self._static_identity_result  # pyright: ignore[reportPrivateUsage]
        )
        const_value = static_identity_result(left, right)
        if const_value is not UNKNOWN_CONST and op == "is not":
            const_value = not const_value
        return AbstractValue.of_type(
            "bool", const_value=const_value, origin=f"identity {op}"
        )

    def _static_identity_result(
        self: _OperatorsHost, left: AbstractValue, right: AbstractValue
    ) -> object:
        static_reference_identity = (
            # Cross-responsibility host contract.
            self._static_reference_identity  # pyright: ignore[reportPrivateUsage]
        )
        if left.type_set.is_top or right.type_set.is_top:
            return UNKNOWN_CONST
        if left.type_set.is_bottom or right.type_set.is_bottom:
            return UNKNOWN_CONST
        none_type = parse_type("NoneType")
        if left.type_set.is_singleton and right.type_set.is_singleton:
            left_type = left.type_set.singleton
            right_type = right.type_set.singleton
            if left_type == none_type or right_type == none_type:
                return left_type == right_type
            if (
                left_type is not None
                and right_type is not None
                and left_type.kind == TypeKind.TYPE_OBJECT
                and right_type.kind == TypeKind.TYPE_OBJECT
            ):
                return left_type == right_type
        left_identity = static_reference_identity(left)
        right_identity = static_reference_identity(right)
        if left_identity is not None and right_identity is not None:
            return left_identity == right_identity
        if (
            left.object_ids
            and right.object_ids
            and left.object_ids.isdisjoint(right.object_ids)
        ):
            return False
        return UNKNOWN_CONST

    def _static_reference_identity(
        self: _OperatorsHost, value: AbstractValue
    ) -> tuple[str, object] | None:
        is_ref_like_type = (
            # Cross-responsibility host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        if value.type_set.is_top or value.type_set.is_bottom:
            return None
        if not all(is_ref_like_type(member) for member in value.type_set.members):
            return None
        identities: set[tuple[str, object]] = set()
        identities.update(("ref", target) for target in value.ref_targets)
        identities.update(("param", target) for target in value.param_ref_targets)
        identities.update(("lvalue", target) for target in value.lvalue_targets)
        return next(iter(identities)) if len(identities) == 1 else None

    def _infer_list_concat_op(
        self: _OperatorsHost,
        left: AbstractValue,
        right: AbstractValue,
        *,
        site_key: str | None = None,
    ) -> AbstractValue | None:
        binop_candidate_types = (
            # Cross-responsibility host contract.
            self._binop_candidate_types  # pyright: ignore[reportPrivateUsage]
        )
        static_list_entries = (
            # Cross-responsibility host contract.
            self._static_list_entries  # pyright: ignore[reportPrivateUsage]
        )
        values_local_ref_targets = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        if left.type_set.is_top or right.type_set.is_top:
            return None
        if left.type_set.is_bottom or right.type_set.is_bottom:
            return None
        element_set = TypeSet.bottom()
        saw_pair = False
        for left_type in left.type_set.members:
            for expanded_left_type in binop_candidate_types(left_type):
                for right_type in right.type_set.members:
                    for expanded_right_type in binop_candidate_types(right_type):
                        if (
                            expanded_left_type.kind != TypeKind.LIST
                            or expanded_right_type.kind != TypeKind.LIST
                        ):
                            return None
                        if not expanded_left_type.args or not expanded_right_type.args:
                            return None
                        saw_pair = True
                        element_set = element_set.join(
                            TypeSet.of(expanded_left_type.args[0]),
                            max_members=self.max_variant_members,
                        )
                        element_set = element_set.join(
                            TypeSet.of(expanded_right_type.args[0]),
                            max_members=self.max_variant_members,
                        )
        if not saw_pair:
            return None
        element_storage = (
            "unknown"
            if element_set.is_bottom or element_set.is_top
            else element_set.to_storage_type()
        )
        left_entries = static_list_entries(left)
        right_entries = static_list_entries(right)
        entries = (
            None
            if left_entries is None or right_entries is None
            else (*left_entries, *right_entries)
        )
        if site_key is None:
            next_container_site = (
                # Cross-responsibility host contract.
                self._next_container_site  # pyright: ignore[reportPrivateUsage]
            )
            object_id = f"list_concat{next_container_site}"
            # Cross-responsibility host contract.
            self._next_container_site = next_container_site + 1  # pyright: ignore[reportPrivateUsage]
        else:
            object_id = f"list_concat:{site_key}"
        return AbstractValue.of_type(
            f"list[{element_storage}]",
            object_ids=(object_id,),
            local_ref_targets=values_local_ref_targets(
                entries if entries is not None else (left, right)
            ),
            contained_object_ids=values_contained_object_ids(
                entries if entries is not None else (left, right)
            ),
            const_value=entries if entries is not None else UNKNOWN_CONST,
            origin="list concat",
        )

    def _infer_tuple_concat_op(
        self: _OperatorsHost, left: AbstractValue, right: AbstractValue
    ) -> AbstractValue | None:
        binop_candidate_types = (
            # Cross-responsibility host contract.
            self._binop_candidate_types  # pyright: ignore[reportPrivateUsage]
        )
        static_tuple_search_entries_for_value = (
            # Cross-responsibility host contract.
            self._static_tuple_search_entries_for_value  # pyright: ignore[reportPrivateUsage]
        )
        values_local_ref_targets = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        tuple_const_from_values = (
            # Cross-responsibility host contract.
            self._tuple_const_from_values  # pyright: ignore[reportPrivateUsage]
        )
        if left.type_set.is_top or right.type_set.is_top:
            return None
        if left.type_set.is_bottom or right.type_set.is_bottom:
            return None
        result_set = TypeSet.bottom()
        saw_pair = False
        for left_type in left.type_set.members:
            for expanded_left_type in binop_candidate_types(left_type):
                for right_type in right.type_set.members:
                    for expanded_right_type in binop_candidate_types(right_type):
                        if (
                            expanded_left_type.kind != TypeKind.TUPLE
                            or expanded_right_type.kind != TypeKind.TUPLE
                        ):
                            return None
                        saw_pair = True
                        result_set = result_set.join(
                            TypeSet.of(
                                TypeKey(
                                    TypeKind.TUPLE,
                                    args=(
                                        *expanded_left_type.args,
                                        *expanded_right_type.args,
                                    ),
                                )
                            ),
                            max_members=self.max_variant_members,
                        )
        if not saw_pair:
            return None
        left_entries = static_tuple_search_entries_for_value(left)
        right_entries = static_tuple_search_entries_for_value(right)
        entries = (
            None
            if left_entries is None or right_entries is None
            else (*left_entries, *right_entries)
        )
        value = AbstractValue.from_type_set(
            result_set,
            local_ref_targets=values_local_ref_targets(
                entries if entries is not None else (left, right)
            ),
            contained_object_ids=values_contained_object_ids(
                entries if entries is not None else (left, right)
            ),
            origin="tuple concat",
        )
        return replace(
            value,
            const_value=tuple_const_from_values(entries)
            if entries is not None
            else UNKNOWN_CONST,
        )

    def _static_tuple_search_entries_for_value(
        self: _OperatorsHost, value: AbstractValue
    ) -> tuple[AbstractValue, ...] | None:
        static_tuple_search_entries = (
            # Cross-responsibility host contract.
            self._static_tuple_search_entries  # pyright: ignore[reportPrivateUsage]
        )
        if not value.type_set.is_singleton:
            return None
        typ = value.type_set.singleton
        if typ is None or typ.kind != TypeKind.TUPLE:
            return None
        return static_tuple_search_entries(value, typ)

    def _binop_candidate_types(
        self: _OperatorsHost, typ: TypeKey
    ) -> tuple[TypeKey, ...]:
        if typ.kind == TypeKind.VARIANT:
            return typ.args
        return (typ,)
