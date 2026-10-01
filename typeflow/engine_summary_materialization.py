"""TypeFlow summary return and effect materialization responsibilities."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Protocol

__all__ = ["SummaryMaterialization"]

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
)
from typeflow.functions import (
    FunctionDef,
    FunctionKey,
    FunctionSummary,
)
from typeflow.model import (
    Deref,
    Expr,
    FieldAccess,
    IndexAccess,
    Literal,
    Name,
    Return,
)


class _SummaryMaterializationHost(Protocol):
    """summary return/effect materialization 所需的最小宿主契约。"""

    max_variant_members: int
    _field_access_path: Callable[[Expr], tuple[Name | None, tuple[str, ...]]]
    _lookup_value_field_path: Callable[..., AbstractValue | None]
    _index_access_with_values: Callable[..., AbstractValue]
    _field_storage_type: Callable[..., str]
    _lookup_value_field: Callable[..., AbstractValue | None]
    _contained_field_storage_type: Callable[..., str]
    _lookup_contained_value_field: Callable[..., AbstractValue | None]
    _contained_object_owner_value: Callable[..., AbstractValue | None]
    _read_ref_like_value: Callable[..., AbstractValue]
    _materialize_summary_return: Callable[..., AbstractValue]
    _materialize_summary_structured_return: Callable[..., AbstractValue | None]
    _materialize_summary_direct_return: Callable[..., AbstractValue | None]
    _possible_static_index_values: Callable[[AbstractValue], Iterable[AbstractValue]]
    _static_list_entries: Callable[[AbstractValue], tuple[AbstractValue, ...] | None]
    _static_list_prefix_entries: Callable[
        [AbstractValue], tuple[AbstractValue, ...] | None
    ]
    _replace_static_container_facts: Callable[..., TypeEnv]
    _list_prefix_const_preserving_tail: Callable[..., object]
    _static_tuple_entries: Callable[[AbstractValue], tuple[AbstractValue, ...] | None]
    _tuple_const_from_values: Callable[..., object]
    _static_dict_entries: Callable[
        [AbstractValue], tuple[tuple[object, AbstractValue], ...] | None
    ]

    def _field_index_field_access_path(
        self, expr: Expr
    ) -> tuple[Name | None, tuple[str, ...], object, tuple[str, ...]]: ...

    def _field_index_param_field_access_path(
        self, expr: Expr
    ) -> tuple[Name | None, tuple[str, ...], str | None, tuple[str, ...]]: ...

    def _direct_return_param_index_field(
        self, function: FunctionDef
    ) -> tuple[int, object, tuple[str, ...]] | None: ...

    def _index_field_access_path(
        self, expr: Expr
    ) -> tuple[Name | None, object, tuple[str, ...]]: ...

    def _direct_return_param_index_param_field(
        self, function: FunctionDef
    ) -> tuple[int, int, tuple[str, ...]] | None: ...

    def _index_param_field_access_path(
        self, expr: Expr
    ) -> tuple[Name | None, str | None, tuple[str, ...]]: ...

    def _function_param_index(self, function: FunctionDef, name: str) -> int | None: ...

    def _direct_return_deref_param(self, function: FunctionDef) -> int | None: ...

    def _materialize_summary_return_for_call(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _summary_static_index_value(self, value: object) -> AbstractValue: ...

    def _summary_effect_index_value(
        self, summary: FunctionSummary, value: object, args: list[AbstractValue]
    ) -> AbstractValue: ...

    def _summary_effect_index_is_unknown(self, value: AbstractValue) -> bool: ...

    def _mark_possible_index_values_maybe_deleted(
        self, receiver: AbstractValue, env: TypeEnv
    ) -> TypeEnv: ...

    def _maybe_update_unknown_index_static_facts(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...


class SummaryMaterialization:
    """将 summary return、index 和 field effects 物化到调用环境。"""

    def _field_index_field_access_path(
        self: _SummaryMaterializationHost,
        expr: Expr,
    ) -> tuple[Name | None, tuple[str, ...], object, tuple[str, ...]]:
        fields: list[str] = []
        current = expr
        while isinstance(current, FieldAccess):
            fields.append(current.field_name)
            current = current.receiver
        if not isinstance(current, IndexAccess) or not isinstance(
            current.index, Literal
        ):
            return None, (), None, ()
        root, container_path = self._field_access_path(current.receiver)
        if root is None or not container_path:
            return None, (), None, ()
        fields.reverse()
        return root, container_path, current.index.value, tuple(fields)

    def _field_index_param_field_access_path(
        self: _SummaryMaterializationHost,
        expr: Expr,
    ) -> tuple[Name | None, tuple[str, ...], str | None, tuple[str, ...]]:
        fields: list[str] = []
        current = expr
        while isinstance(current, FieldAccess):
            fields.append(current.field_name)
            current = current.receiver
        if not isinstance(current, IndexAccess) or not isinstance(current.index, Name):
            return None, (), None, ()
        root, container_path = self._field_access_path(current.receiver)
        if root is None or not container_path:
            return None, (), None, ()
        fields.reverse()
        return root, container_path, current.index.name, tuple(fields)

    def _direct_return_param_index_field(
        self: _SummaryMaterializationHost,
        function: FunctionDef,
    ) -> tuple[int, object, tuple[str, ...]] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return) or stmt.value is None:
            return None
        root, index_value, path = self._index_field_access_path(stmt.value)
        if root is None or not path:
            return None
        for index, param in enumerate(function.params):
            if param.name == root.name:
                return index, index_value, path
        return None

    def _index_field_access_path(
        self: _SummaryMaterializationHost, expr: Expr
    ) -> tuple[Name | None, object, tuple[str, ...]]:
        fields: list[str] = []
        current = expr
        while isinstance(current, FieldAccess):
            fields.append(current.field_name)
            current = current.receiver
        if (
            not isinstance(current, IndexAccess)
            or not isinstance(current.receiver, Name)
            or not isinstance(current.index, Literal)
        ):
            return None, None, ()
        fields.reverse()
        return current.receiver, current.index.value, tuple(fields)

    def _direct_return_param_index_param_field(
        self: _SummaryMaterializationHost,
        function: FunctionDef,
    ) -> tuple[int, int, tuple[str, ...]] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return) or stmt.value is None:
            return None
        root, index_param_name, path = self._index_param_field_access_path(stmt.value)
        if root is None or index_param_name is None or not path:
            return None
        receiver_index = self._function_param_index(function, root.name)
        index_param = self._function_param_index(function, index_param_name)
        if receiver_index is None or index_param is None:
            return None
        return receiver_index, index_param, path

    def _index_param_field_access_path(
        self: _SummaryMaterializationHost, expr: Expr
    ) -> tuple[Name | None, str | None, tuple[str, ...]]:
        fields: list[str] = []
        current = expr
        while isinstance(current, FieldAccess):
            fields.append(current.field_name)
            current = current.receiver
        if (
            not isinstance(current, IndexAccess)
            or not isinstance(current.receiver, Name)
            or not isinstance(current.index, Name)
        ):
            return None, None, ()
        fields.reverse()
        return current.receiver, current.index.name, tuple(fields)

    def _function_param_index(
        self: _SummaryMaterializationHost, function: FunctionDef, name: str
    ) -> int | None:
        for index, param in enumerate(function.params):
            if param.name == name:
                return index
        return None

    def _direct_return_deref_param(
        self: _SummaryMaterializationHost, function: FunctionDef
    ) -> int | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return) or not isinstance(stmt.value, Deref):
            return None
        expr = stmt.value.ref
        if not isinstance(expr, Name):
            return None
        for index, param in enumerate(function.params):
            if param.name == expr.name:
                return index
        return None

    def _materialize_summary_return_for_call(
        self: _SummaryMaterializationHost,
        summary: FunctionSummary,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
        fallback_value: AbstractValue | None = None,
    ) -> AbstractValue:
        if env is not None:
            structured = self._materialize_summary_structured_return(summary, args, env)
            if structured is not None:
                return structured
            direct = self._materialize_summary_direct_return(summary, args, env)
            if direct is not None:
                return direct
        return self._materialize_summary_return(
            fallback_value if fallback_value is not None else summary.return_value,
            key,
            args,
            env=env,
            materialization_site=materialization_site,
        )

    def _materialize_summary_structured_return(
        self: _SummaryMaterializationHost,
        summary: FunctionSummary,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> AbstractValue | None:
        if summary.return_param_field_index_field is not None:
            index, container_path, index_value, field_path = summary.return_param_field_index_field
            if index < len(args):
                container_value = self._lookup_value_field_path(args[index], container_path, env)
                if container_value is not None:
                    owner_value = self._index_access_with_values(
                        IndexAccess(Literal(None), Literal(index_value)),
                        container_value,
                        self._summary_effect_index_value(summary, index_value, args),
                        env,
                    )
                    field_value = self._lookup_value_field_path(owner_value, field_path, env)
                    if field_value is not None:
                        return field_value
        if summary.return_param_field_index_param_field is not None:
            (
                index,
                container_path,
                index_param,
                field_path,
            ) = summary.return_param_field_index_param_field
            if index < len(args) and index_param < len(args):
                container_value = self._lookup_value_field_path(args[index], container_path, env)
                if container_value is not None:
                    owner_value = self._index_access_with_values(
                        IndexAccess(Literal(None), Literal(None)),
                        container_value,
                        args[index_param],
                        env,
                    )
                    field_value = self._lookup_value_field_path(owner_value, field_path, env)
                    if field_value is not None:
                        return field_value
        if summary.return_param_field_index_param is not None:
            index, field_path, index_param = summary.return_param_field_index_param
            if index < len(args) and index_param < len(args):
                owner_value = self._lookup_value_field_path(args[index], field_path, env)
                if owner_value is not None:
                    return self._index_access_with_values(
                        IndexAccess(Literal(None), Literal(None)),
                        owner_value,
                        args[index_param],
                        env,
                    )
        if summary.return_param_index_field is not None:
            index, index_value, field_path = summary.return_param_index_field
            if index < len(args):
                owner_value = self._index_access_with_values(
                    IndexAccess(Literal(None), Literal(index_value)),
                    args[index],
                    self._summary_effect_index_value(summary, index_value, args),
                    env,
                )
                field_value = self._lookup_value_field_path(owner_value, field_path, env)
                if field_value is not None:
                    return field_value
        if summary.return_param_index_param_field is not None:
            index, index_param, field_path = summary.return_param_index_param_field
            if index < len(args) and index_param < len(args):
                owner_value = self._index_access_with_values(
                    IndexAccess(Literal(None), Literal(None)),
                    args[index],
                    args[index_param],
                    env,
                )
                field_value = self._lookup_value_field_path(owner_value, field_path, env)
                if field_value is not None:
                    return field_value
        if summary.return_param_field_index is not None:
            index, field_path, index_value = summary.return_param_field_index
            if index < len(args):
                owner_value = self._lookup_value_field_path(args[index], field_path, env)
                if owner_value is not None:
                    return self._index_access_with_values(
                        IndexAccess(Literal(None), Literal(index_value)),
                        owner_value,
                        self._summary_effect_index_value(summary, index_value, args),
                        env,
                    )
        return None

    def _materialize_summary_direct_return(
        self: _SummaryMaterializationHost,
        summary: FunctionSummary,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> AbstractValue | None:
        if summary.return_param_field_path is not None:
            index, field_path = summary.return_param_field_path
            if index < len(args):
                field_value = self._lookup_value_field_path(args[index], field_path, env)
                if field_value is not None:
                    return field_value
        if summary.return_param_field is not None:
            index, field_name = summary.return_param_field
            if index < len(args):
                storage_type = self._field_storage_type(args[index], field_name)
                field_value = self._lookup_value_field(args[index], field_name, env, storage_type)
                if field_value is not None:
                    return field_value
        if summary.return_param_contained_field is not None:
            index, field_name = summary.return_param_contained_field
            if index < len(args):
                storage_type = self._contained_field_storage_type(
                    args[index], field_name, fallback_storage=summary.return_value.storage_type
                )
                field_value = self._lookup_contained_value_field(
                    args[index], field_name, env, storage_type
                )
                if field_value is not None:
                    return field_value
        if summary.return_param_contained is not None:
            index = summary.return_param_contained
            if index < len(args):
                contained_value = self._contained_object_owner_value(args[index])
                if contained_value is not None:
                    return contained_value
        if summary.return_param_index is not None:
            index, index_value = summary.return_param_index
            if index < len(args):
                return self._index_access_with_values(
                    IndexAccess(Literal(None), Literal(index_value)),
                    args[index],
                    self._summary_effect_index_value(summary, index_value, args),
                    env,
                )
        if summary.return_param_index_param is not None:
            index, index_param = summary.return_param_index_param
            if index < len(args) and index_param < len(args):
                return self._index_access_with_values(
                    IndexAccess(Literal(None), Literal(None)),
                    args[index],
                    args[index_param],
                    env,
                )
        if summary.return_deref_param is not None:
            index = summary.return_deref_param
            if index < len(args):
                return self._read_ref_like_value(args[index], env)
        if summary.return_param is not None:
            index = summary.return_param
            if index < len(args):
                return args[index]
        return None

    def _summary_static_index_value(
        self: _SummaryMaterializationHost, value: object
    ) -> AbstractValue:
        if isinstance(value, bool):
            return AbstractValue.of_type(
                "bool", const_value=value, origin="summary return index"
            )
        if isinstance(value, int):
            return AbstractValue.of_type(
                "int64", const_value=value, origin="summary return index"
            )
        if isinstance(value, str):
            return AbstractValue.of_type(
                "str", const_value=value, origin="summary return index"
            )
        if value is None:
            return AbstractValue.of_type(
                "NoneType", const_value=None, origin="summary return index"
            )
        return AbstractValue.unknown(origin="summary return index")

    def _summary_effect_index_value(
        self: _SummaryMaterializationHost,
        summary: FunctionSummary,
        value: object,
        args: list[AbstractValue],
    ) -> AbstractValue:
        if isinstance(value, Name):
            try:
                param_index = summary.param_names.index(value.name)
            except ValueError:
                return AbstractValue.unknown(origin="summary effect index")
            if param_index < len(args):
                return args[param_index]
            return AbstractValue.unknown(origin="summary effect index")
        return self._summary_static_index_value(value)

    def _summary_effect_index_is_unknown(
        self: _SummaryMaterializationHost, value: AbstractValue
    ) -> bool:
        return value.const_value is UNKNOWN_CONST

    def _mark_possible_index_values_maybe_deleted(
        self: _SummaryMaterializationHost,
        receiver: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        current = env
        for value in self._possible_static_index_values(receiver):
            current = current.mark_object_ids_maybe_deleted(value.object_ids)
        return current

    def _maybe_update_unknown_index_static_facts(
        self: _SummaryMaterializationHost,
        receiver_expr: Expr,
        receiver: AbstractValue,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        entries = self._static_list_entries(receiver)
        if entries is not None:
            updated = tuple(
                entry.join(value, max_members=self.max_variant_members)
                for entry in entries
            )
            return self._replace_static_container_facts(
                receiver_expr, receiver, updated, env, extra_values=(value,)
            )
        prefix_entries = self._static_list_prefix_entries(receiver)
        if prefix_entries is not None:
            updated = tuple(
                entry.join(value, max_members=self.max_variant_members)
                for entry in prefix_entries
            )
            return self._replace_static_container_facts(
                receiver_expr,
                receiver,
                self._list_prefix_const_preserving_tail(receiver, updated),
                env,
                extra_values=(value,),
            )
        tuple_entries = self._static_tuple_entries(receiver)
        if tuple_entries is not None:
            updated = tuple(
                entry.join(value, max_members=self.max_variant_members)
                for entry in tuple_entries
            )
            return self._replace_static_container_facts(
                receiver_expr,
                receiver,
                self._tuple_const_from_values(updated),
                env,
                extra_values=(value,),
            )
        dict_entries = self._static_dict_entries(receiver)
        if dict_entries is not None:
            updated = tuple(
                (key, item.join(value, max_members=self.max_variant_members))
                for key, item in dict_entries
            )
            return self._replace_static_container_facts(
                receiver_expr, receiver, updated, env, extra_values=(value,)
            )
        return env
