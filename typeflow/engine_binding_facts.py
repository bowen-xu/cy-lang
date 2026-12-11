"""TypeFlow binding refinement and parameter-effect responsibilities."""

from __future__ import annotations

__all__ = ["BindingFacts"]

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    BindingFact,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import EffectContext
from typeflow.model import (
    Expr,
    FieldAccess,
    IndexAccess,
    Literal,
    Name,
)


class _BindingFactsHost(Protocol):
    """Minimal host contract for binding refinement and parameter effect recording."""

    max_variant_members: int
    _effect_stack: list[EffectContext]
    infer_expr: Callable[[Expr, TypeEnv], AbstractValue]
    _type_has_attr_state: Callable[[TypeKey, str], bool | None]
    _vref_runtime_target_type_set: Callable[..., TypeSet | None]
    _field_access_path: Callable[[Expr], tuple[Name | None, tuple[str, ...]]]
    _field_index_param_field_access_path: Callable[
        [Expr], tuple[Name | None, tuple[str, ...], str | None, tuple[str, ...]]
    ]
    _field_index_field_access_path: Callable[
        [Expr], tuple[Name | None, tuple[str, ...], object, tuple[str, ...]]
    ]
    _index_param_field_access_path: Callable[
        [Expr], tuple[Name | None, str | None, tuple[str, ...]]
    ]
    _index_field_access_path: Callable[
        [Expr], tuple[Name | None, object, tuple[str, ...]]
    ]
    _param_child_delete_path: Callable[[Expr], tuple[object, ...] | None]
    _typeof_equality_refined_type_sets: Callable[..., tuple[TypeSet, TypeSet]]
    _type_is_refined_type_sets: Callable[..., tuple[TypeSet, TypeSet]]
    _hasattr_refined_type_sets: Callable[..., tuple[TypeSet, TypeSet]]
    _runtime_storage_candidate_members: Callable[[TypeSet], tuple[TypeKey, ...]]
    _type_of_storage_member_reflection_type_set: Callable[..., TypeSet]
    _is_singleton_literal_type_set: Callable[[TypeSet], bool]
    _refine_binding: Callable[..., TypeEnv]
    _record_param_mutation: Callable[[str], None]
    _record_param_index_write_fact: Callable[..., TypeEnv]
    _record_param_field_index_write_fact: Callable[..., TypeEnv]
    _record_param_index_field_write_fact: Callable[..., TypeEnv]
    _param_index_write_marker: Callable[..., object | None]
    _record_param_escape: Callable[[str], None]
    _record_param_consume: Callable[[str], None]
    _record_param_delete: Callable[[str], None]
    _record_param_child_delete: Callable[..., None]
    _param_child_delete_index_marker: Callable[[str], Name | None]
    _mark_param_child_delete_fact: Callable[..., TypeEnv]


from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


class BindingFacts:
    """Narrow binding and record parameter mutation/escape/delete facts."""

    def _typeof_equality_refined_type_sets(
        self: _BindingFactsHost,
        value: AbstractValue,
        target: TypeSet,
        env: TypeEnv | None,
        *,
        exact_target_set: bool = False,
    ) -> tuple[TypeSet, TypeSet]:
        if value.type_set.is_top:
            return value.type_set, value.type_set
        if value.type_set.is_bottom:
            return TypeSet.bottom(), TypeSet.bottom()
        if target.is_top:
            return value.type_set, value.type_set
        if target.is_bottom:
            return TypeSet.bottom(), value.type_set
        equal_set = TypeSet.bottom()
        not_equal_set = TypeSet.bottom()
        runtime_storage_candidate_members = (
            # Cross-concern host contract.
            self._runtime_storage_candidate_members  # pyright: ignore[reportPrivateUsage]
        )
        type_of_storage_member_reflection_type_set = (
            # Cross-concern host contract.
            self._type_of_storage_member_reflection_type_set  # pyright: ignore[reportPrivateUsage]
        )
        candidates = runtime_storage_candidate_members(value.type_set)
        for member in candidates:
            reflected = type_of_storage_member_reflection_type_set(value, member, env)
            if reflected.is_top:
                equal_set = equal_set.join(
                    TypeSet.of(member), max_members=self.max_variant_members
                )
                not_equal_set = not_equal_set.join(
                    TypeSet.of(member), max_members=self.max_variant_members
                )
                continue
            if not reflected.meet(target).is_bottom:
                equal_set = equal_set.join(
                    TypeSet.of(member), max_members=self.max_variant_members
                )
            if (
                not exact_target_set and not target.is_singleton
            ) or not reflected.subtract(target).is_bottom:
                not_equal_set = not_equal_set.join(
                    TypeSet.of(member), max_members=self.max_variant_members
                )
        return equal_set, not_equal_set

    def _type_is_refined_type_sets(
        self: _BindingFactsHost,
        value: AbstractValue,
        target: TypeSet,
        env: TypeEnv | None,
    ) -> tuple[TypeSet, TypeSet]:
        if value.type_set.is_top:
            return value.type_set, value.type_set
        if value.type_set.is_bottom:
            return TypeSet.bottom(), TypeSet.bottom()
        if target.is_top:
            return value.type_set, value.type_set
        if target.is_bottom:
            return TypeSet.bottom(), value.type_set
        true_set = TypeSet.bottom()
        false_set = TypeSet.bottom()
        runtime_storage_candidate_members = (
            # Cross-concern host contract.
            self._runtime_storage_candidate_members  # pyright: ignore[reportPrivateUsage]
        )
        type_of_storage_member_reflection_type_set = (
            # Cross-concern host contract.
            self._type_of_storage_member_reflection_type_set  # pyright: ignore[reportPrivateUsage]
        )
        candidates = runtime_storage_candidate_members(value.type_set)
        for member in candidates:
            reflected = type_of_storage_member_reflection_type_set(value, member, env)
            if reflected.is_top:
                true_set = true_set.join(
                    TypeSet.of(member), max_members=self.max_variant_members
                )
                false_set = false_set.join(
                    TypeSet.of(member), max_members=self.max_variant_members
                )
                continue
            if not reflected.meet(target).is_bottom:
                true_set = true_set.join(
                    TypeSet.of(member), max_members=self.max_variant_members
                )
            if not reflected.subtract(target).is_bottom:
                false_set = false_set.join(
                    TypeSet.of(member), max_members=self.max_variant_members
                )
        return true_set, false_set

    def _hasattr_refined_type_sets(
        self: _BindingFactsHost, value: AbstractValue, attr_name: str
    ) -> tuple[TypeSet, TypeSet]:
        if value.type_set.is_top:
            return value.type_set, value.type_set
        if value.type_set.is_bottom:
            return TypeSet.bottom(), TypeSet.bottom()
        true_set = TypeSet.bottom()
        false_set = TypeSet.bottom()
        runtime_storage_candidate_members = (
            # Cross-concern host contract.
            self._runtime_storage_candidate_members  # pyright: ignore[reportPrivateUsage]
        )
        type_has_attr_state = (
            # Cross-concern host contract.
            self._type_has_attr_state  # pyright: ignore[reportPrivateUsage]
        )
        for member in runtime_storage_candidate_members(value.type_set):
            state = type_has_attr_state(member, attr_name)
            if state in {True, None}:
                true_set = true_set.join(
                    TypeSet.of(member), max_members=self.max_variant_members
                )
            if state in {False, None}:
                false_set = false_set.join(
                    TypeSet.of(member), max_members=self.max_variant_members
                )
        return true_set, false_set

    def _runtime_storage_candidate_members(
        self: _BindingFactsHost, type_set: TypeSet
    ) -> tuple[TypeKey, ...]:
        if type_set.is_top or type_set.is_bottom:
            return ()
        candidates: list[TypeKey] = []
        for storage_member in type_set.members:
            if storage_member.kind == TypeKind.VARIANT and storage_member.args:
                candidates.extend(type_members_from_storage_type(storage_member))
            else:
                candidates.append(storage_member)
        return tuple(dict.fromkeys(candidates))

    def _type_of_storage_member_reflection_type_set(
        self: _BindingFactsHost,
        value: AbstractValue,
        member: TypeKey,
        env: TypeEnv | None,
    ) -> TypeSet:
        if member.kind == TypeKind.TYPE_OBJECT:
            return TypeSet.of(member)
        if member.kind in {TypeKind.REF, TypeKind.CREF} and member.args:
            return TypeSet.of(member.args[0])
        if member.kind == TypeKind.VREF and member.args:
            vref_runtime_target_type_set = (
                # Cross-concern host contract.
                self._vref_runtime_target_type_set  # pyright: ignore[reportPrivateUsage]
            )
            return vref_runtime_target_type_set(value, env) or TypeSet.of(
                member.args[0]
            )
        return TypeSet.of(member)

    def _is_singleton_literal_type_set(
        self: _BindingFactsHost, type_set: TypeSet
    ) -> bool:
        return type_set.is_singleton and type_set.singleton == parse_type("NoneType")

    def _refine_binding(
        self: _BindingFactsHost,
        env: TypeEnv,
        binding: BindingFact,
        type_set: TypeSet,
        origin: str,
        *,
        const_value: object = UNKNOWN_CONST,
    ) -> TypeEnv:
        if type_set.is_bottom:
            return TypeEnv.unreachable()
        value = binding.value.with_type_set(type_set, origin=origin)
        if const_value is not UNKNOWN_CONST:
            value = replace(value, const_value=const_value)
        refined = BindingFact(
            name=binding.name,
            declared_type=binding.declared_type,
            storage_type=binding.storage_type,
            value=value,
            initialized=binding.initialized,
            escaped=binding.escaped,
            value_escaped=binding.value_escaped,
            escaped_local_ref_targets=binding.escaped_local_ref_targets,
            deleted=binding.deleted,
            moved=binding.moved,
            version=binding.version,
            scope=binding.scope,
        )
        return env.with_binding(refined)

    def _record_param_mutation(self: _BindingFactsHost, name: str) -> None:
        effect_stack = (
            # Cross-concern host contract.
            self._effect_stack  # pyright: ignore[reportPrivateUsage]
        )
        if effect_stack:
            effect_stack[-1].record_mutation(name)

    def _record_param_index_write_fact(
        self: _BindingFactsHost,
        receiver_expr: Expr,
        index_expr: Expr,
        index_value: AbstractValue,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        effect_stack = (
            # Cross-concern host contract.
            self._effect_stack  # pyright: ignore[reportPrivateUsage]
        )
        record_param_field_index_write_fact = (
            # Cross-concern host contract.
            self._record_param_field_index_write_fact  # pyright: ignore[reportPrivateUsage]
        )
        param_index_write_marker = (
            # Cross-concern host contract.
            self._param_index_write_marker  # pyright: ignore[reportPrivateUsage]
        )
        if not effect_stack or not isinstance(receiver_expr, Name):
            return record_param_field_index_write_fact(
                receiver_expr, index_expr, index_value, value, env
            )
        if receiver_expr.name not in effect_stack[-1].param_indices:
            return env
        marker = param_index_write_marker(index_expr, index_value)
        if marker is None:
            return env
        return env.with_param_index_write(receiver_expr.name, marker, value)

    def _record_param_field_index_write_fact(
        self: _BindingFactsHost,
        receiver_expr: Expr,
        index_expr: Expr,
        index_value: AbstractValue,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        effect_stack = (
            # Cross-concern host contract.
            self._effect_stack  # pyright: ignore[reportPrivateUsage]
        )
        field_access_path = (
            # Cross-concern host contract.
            self._field_access_path  # pyright: ignore[reportPrivateUsage]
        )
        param_index_write_marker = (
            # Cross-concern host contract.
            self._param_index_write_marker  # pyright: ignore[reportPrivateUsage]
        )
        if not effect_stack:
            return env
        root, field_path = field_access_path(receiver_expr)
        if (
            root is None
            or not field_path
            or root.name not in effect_stack[-1].param_indices
        ):
            return env
        marker = param_index_write_marker(index_expr, index_value)
        if marker is None:
            return env
        return env.with_param_field_index_write(root.name, field_path, marker, value)

    def _record_param_index_field_write_fact(
        self: _BindingFactsHost,
        receiver_expr: Expr,
        field_name: str,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        effect_stack = (
            # Cross-concern host contract.
            self._effect_stack  # pyright: ignore[reportPrivateUsage]
        )
        field_index_param_field_access_path = (
            # Cross-concern host contract.
            self._field_index_param_field_access_path  # pyright: ignore[reportPrivateUsage]
        )
        field_index_field_access_path = (
            # Cross-concern host contract.
            self._field_index_field_access_path  # pyright: ignore[reportPrivateUsage]
        )
        index_param_field_access_path = (
            # Cross-concern host contract.
            self._index_param_field_access_path  # pyright: ignore[reportPrivateUsage]
        )
        index_field_access_path = (
            # Cross-concern host contract.
            self._index_field_access_path  # pyright: ignore[reportPrivateUsage]
        )
        field_access_path = (
            # Cross-concern host contract.
            self._field_access_path  # pyright: ignore[reportPrivateUsage]
        )
        param_child_delete_index_marker = (
            # Cross-concern host contract.
            self._param_child_delete_index_marker  # pyright: ignore[reportPrivateUsage]
        )
        param_index_write_marker = (
            # Cross-concern host contract.
            self._param_index_write_marker  # pyright: ignore[reportPrivateUsage]
        )
        if not effect_stack:
            return env
        root, container_path, index_param_name, field_path = (
            field_index_param_field_access_path(receiver_expr)
        )
        if (
            root is not None
            and container_path
            and index_param_name is not None
            and field_path
        ):
            if root.name in effect_stack[-1].param_indices:
                marker = param_child_delete_index_marker(index_param_name)
                if marker is not None:
                    return env.with_param_field_index_field_write(
                        root.name,
                        container_path,
                        marker,
                        (*field_path, field_name),
                        value,
                    )
            return env
        root, container_path, index_value, field_path = field_index_field_access_path(
            receiver_expr
        )
        if root is not None and container_path and field_path:
            if root.name in effect_stack[-1].param_indices:
                return env.with_param_field_index_field_write(
                    root.name,
                    container_path,
                    index_value,
                    (*field_path, field_name),
                    value,
                )
            return env
        root, index_param_name, field_path = index_param_field_access_path(
            receiver_expr
        )
        if root is not None and index_param_name is not None and field_path:
            if root.name in effect_stack[-1].param_indices:
                marker = param_child_delete_index_marker(index_param_name)
                if marker is not None:
                    return env.with_param_index_field_write(
                        root.name, marker, (*field_path, field_name), value
                    )
            return env
        root, index_value, field_path = index_field_access_path(receiver_expr)
        if root is not None and field_path:
            if root.name in effect_stack[-1].param_indices:
                return env.with_param_index_field_write(
                    root.name, index_value, (*field_path, field_name), value
                )
            return env
        if not isinstance(receiver_expr, IndexAccess):
            return env
        field_root, container_path = field_access_path(receiver_expr.receiver)
        if (
            field_root is not None
            and container_path
            and field_root.name in effect_stack[-1].param_indices
        ):
            index_value = self.infer_expr(receiver_expr.index, env)
            marker = param_index_write_marker(receiver_expr.index, index_value)
            if marker is None:
                return env
            return env.with_param_field_index_field_write(
                field_root.name,
                container_path,
                marker,
                (field_name,),
                value,
            )
        if not isinstance(receiver_expr.receiver, Name):
            return env
        if receiver_expr.receiver.name not in effect_stack[-1].param_indices:
            return env
        index_value = self.infer_expr(receiver_expr.index, env)
        marker = param_index_write_marker(receiver_expr.index, index_value)
        if marker is None:
            return env
        return env.with_param_index_field_write(
            receiver_expr.receiver.name, marker, (field_name,), value
        )

    def _param_index_write_marker(
        self: _BindingFactsHost, index_expr: Expr, index_value: AbstractValue
    ) -> object | None:
        effect_stack = (
            # Cross-concern host contract.
            self._effect_stack  # pyright: ignore[reportPrivateUsage]
        )
        if (
            isinstance(index_expr, Name)
            and effect_stack
            and index_expr.name in effect_stack[-1].param_indices
        ):
            return Name(index_expr.name)
        if isinstance(index_expr, Literal):
            return index_expr.value
        if index_value.const_value is UNKNOWN_CONST:
            return None
        try:
            _ = hash(index_value.const_value)
        except TypeError:
            return None
        return index_value.const_value

    def _record_param_escape(self: _BindingFactsHost, name: str) -> None:
        effect_stack = (
            # Cross-concern host contract.
            self._effect_stack  # pyright: ignore[reportPrivateUsage]
        )
        if effect_stack:
            effect_stack[-1].record_escape(name)

    def _record_param_consume(self: _BindingFactsHost, name: str) -> None:
        effect_stack = (
            # Cross-concern host contract.
            self._effect_stack  # pyright: ignore[reportPrivateUsage]
        )
        if effect_stack:
            effect_stack[-1].record_consume(name)

    def _record_param_delete(self: _BindingFactsHost, name: str) -> None:
        effect_stack = (
            # Cross-concern host contract.
            self._effect_stack  # pyright: ignore[reportPrivateUsage]
        )
        if effect_stack:
            effect_stack[-1].record_delete(name)

    def _record_param_child_delete(self: _BindingFactsHost, expr: Expr) -> None:
        effect_stack = (
            # Cross-concern host contract.
            self._effect_stack  # pyright: ignore[reportPrivateUsage]
        )
        field_index_param_field_access_path = (
            # Cross-concern host contract.
            self._field_index_param_field_access_path  # pyright: ignore[reportPrivateUsage]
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
        param_child_delete_index_marker = (
            # Cross-responsibility host contract.
            self._param_child_delete_index_marker  # pyright: ignore[reportPrivateUsage]
        )
        if not effect_stack:
            return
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
                    effect_stack[-1].record_field_index_field_delete(
                        root.name,
                        container_path,
                        index_marker,
                        field_path,
                    )
                    return
            root, container_path, index_value, field_path = (
                field_index_field_access_path(expr)
            )
            if root is not None and container_path and field_path:
                effect_stack[-1].record_field_index_field_delete(
                    root.name,
                    container_path,
                    index_value,
                    field_path,
                )
                return
            root, index_param_name, field_path = index_param_field_access_path(expr)
            if root is not None and index_param_name is not None and field_path:
                index_marker = param_child_delete_index_marker(index_param_name)
                if index_marker is not None:
                    effect_stack[-1].record_index_field_delete(
                        root.name, index_marker, field_path
                    )
                    return
            root, index_value, field_path = index_field_access_path(expr)
            if root is not None and field_path:
                effect_stack[-1].record_index_field_delete(
                    root.name, index_value, field_path
                )
                return
            root, field_path = field_access_path(expr)
            if root is not None and field_path:
                effect_stack[-1].record_field_delete(root.name, field_path)
            return
        if (
            isinstance(expr, IndexAccess)
            and isinstance(expr.receiver, Name)
            and isinstance(expr.index, Name)
        ):
            index_marker = param_child_delete_index_marker(expr.index.name)
            if index_marker is not None:
                effect_stack[-1].record_index_delete(expr.receiver.name, index_marker)
            return
        if (
            isinstance(expr, IndexAccess)
            and isinstance(expr.receiver, Name)
            and isinstance(expr.index, Literal)
        ):
            effect_stack[-1].record_index_delete(expr.receiver.name, expr.index.value)
            return
        if isinstance(expr, IndexAccess) and isinstance(expr.index, Name):
            root, field_path = field_access_path(expr.receiver)
            index_marker = param_child_delete_index_marker(expr.index.name)
            if root is not None and field_path and index_marker is not None:
                effect_stack[-1].record_field_index_delete(
                    root.name, field_path, index_marker
                )
            return
        if isinstance(expr, IndexAccess) and isinstance(expr.index, Literal):
            root, field_path = field_access_path(expr.receiver)
            if root is not None and field_path:
                effect_stack[-1].record_field_index_delete(
                    root.name, field_path, expr.index.value
                )

    def _param_child_delete_index_marker(
        self: _BindingFactsHost, name: str
    ) -> Name | None:
        effect_stack = (
            # Cross-responsibility host contract.
            self._effect_stack  # pyright: ignore[reportPrivateUsage]
        )
        if not effect_stack:
            return None
        if name not in effect_stack[-1].param_indices:
            return None
        return Name(name)

    def _mark_param_child_delete_fact(
        self: _BindingFactsHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv:
        effect_stack = (
            # Cross-responsibility host contract.
            self._effect_stack  # pyright: ignore[reportPrivateUsage]
        )
        param_child_delete_path = (
            # Cross-responsibility host contract.
            self._param_child_delete_path  # pyright: ignore[reportPrivateUsage]
        )
        if not effect_stack:
            return env
        path = param_child_delete_path(expr)
        if path is None:
            return env
        return env.mark_param_child_path_deleted(path)
