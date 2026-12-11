"""TypeFlow declared effect and return metadata responsibilities."""

from __future__ import annotations

__all__ = ["DeclaredEffects"]

from collections.abc import Iterable
from dataclasses import replace
from typing import Protocol, cast

from typeflow.domain import (
    AbstractValue,
    BindingFact,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef
from typeflow.model import (
    Expr,
    FieldAccess,
    IndexAccess,
    Literal,
    Name,
    Return,
)
from typeflow.types import TypeKey


class _DeclaredEffectsHost(Protocol):
    """Declare the minimal host collaboration contract required to read effect metadata."""

    def _resolve_annotation(self, annotation: str | None) -> str | None: ...

    def _annotation_members(self, annotation: str) -> tuple[TypeKey, ...]: ...

    def _field_storage_type(self, value: AbstractValue, field_name: str) -> str: ...

    def _function_param_index(self, function: FunctionDef, name: str) -> int | None: ...

    def _field_index_param_field_access_path(
        self, expr: Expr | None
    ) -> tuple[Name | None, tuple[str, ...], str | None, tuple[str, ...]]: ...

    def _field_index_field_access_path(
        self, expr: Expr | None
    ) -> tuple[Name | None, tuple[str, ...], object, tuple[str, ...]]: ...

    def _field_access_path(self, expr: Expr) -> tuple[Name | None, tuple[str, ...]]: ...

    def _collect_declared_return_field_writes(
        self, *args: object, **kwargs: object
    ) -> None: ...

    def _declared_field_storage_type(self, *args: object, **kwargs: object) -> str: ...

    def _declared_annotation_value(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _declared_return_field_spec(
        self, *args: object, **kwargs: object
    ) -> tuple[str | None, dict[str, object]]: ...


class DeclaredEffects:
    """Read the field/index/return/global effect metadata declared on a function."""

    def _external_function_return(
        self: _DeclaredEffectsHost, function: FunctionDef
    ) -> AbstractValue:
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        return_annotation = resolve_annotation(function.return_annotation)
        object_ids = (
            ("return",)
            if function.declared_return_field_writes
            or function.declared_maybe_return_field_writes
            else ()
        )
        if return_annotation is None:
            value = AbstractValue.unknown(origin=f"external summary {function.name}")
            return (
                replace(value, object_ids=frozenset(object_ids))
                if object_ids
                else value
            )
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(annotation_members(return_annotation)),
            storage_type=return_annotation,
            object_ids=object_ids,
            origin=f"external summary {function.name}",
        )

    def _declared_param_field_writes(
        self: _DeclaredEffectsHost,
        writes: dict[tuple[int, str], str],
    ) -> dict[tuple[int, str], AbstractValue]:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        return {
            key: AbstractValue.from_type_set(
                TypeSet.from_iterable(annotation_members(annotation)),
                storage_type=resolve_annotation(annotation) or annotation,
                origin=f"declared field write {key[0]}.{key[1]}",
            )
            for key, annotation in writes.items()
        }

    def _declared_param_index_writes(
        self: _DeclaredEffectsHost,
        writes: dict[tuple[int, object], str],
    ) -> dict[tuple[int, object], AbstractValue]:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        return {
            key: AbstractValue.from_type_set(
                TypeSet.from_iterable(annotation_members(annotation)),
                storage_type=resolve_annotation(annotation) or annotation,
                origin=f"declared index write {key[0]}[{key[1]!r}]",
            )
            for key, annotation in writes.items()
        }

    def _declared_param_field_index_writes(
        self: _DeclaredEffectsHost,
        writes: dict[tuple[int, tuple[str, ...], object], str],
    ) -> dict[tuple[int, tuple[str, ...], object], AbstractValue]:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        return {
            key: AbstractValue.from_type_set(
                TypeSet.from_iterable(annotation_members(annotation)),
                storage_type=resolve_annotation(annotation) or annotation,
                origin=f"declared field index write {key[0]}.{'.'.join(key[1])}[{key[2]!r}]",
            )
            for key, annotation in writes.items()
        }

    def _declared_param_index_field_writes(
        self: _DeclaredEffectsHost,
        writes: dict[tuple[int, object, tuple[str, ...]], str],
    ) -> dict[tuple[int, object, tuple[str, ...]], AbstractValue]:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        return {
            key: AbstractValue.from_type_set(
                TypeSet.from_iterable(annotation_members(annotation)),
                storage_type=resolve_annotation(annotation) or annotation,
                origin=f"declared index field write {key[0]}[{key[1]!r}].{'.'.join(key[2])}",
            )
            for key, annotation in writes.items()
        }

    def _declared_param_field_index_field_writes(
        self: _DeclaredEffectsHost,
        writes: dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], str],
    ) -> dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue]:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        return {
            key: AbstractValue.from_type_set(
                TypeSet.from_iterable(annotation_members(annotation)),
                storage_type=resolve_annotation(annotation) or annotation,
                origin=(
                    f"declared field index field write "
                    f"{key[0]}.{'.'.join(key[1])}[{key[2]!r}].{'.'.join(key[3])}"
                ),
            )
            for key, annotation in writes.items()
        }

    def _declared_return_field_writes(
        self: _DeclaredEffectsHost,
        writes: dict[str, object],
        *,
        root_annotation: str | None = None,
    ) -> dict[tuple[str, str], AbstractValue]:
        collect_writes = (
            # Cross-responsibility host contract.
            self._collect_declared_return_field_writes  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        result: dict[tuple[str, str], AbstractValue] = {}
        collect_writes(
            "return",
            resolve_annotation(root_annotation)
            if root_annotation is not None
            else None,
            writes,
            result,
        )
        return result

    def _collect_declared_return_field_writes(
        self: _DeclaredEffectsHost,
        owner_id: str,
        owner_annotation: str | None,
        writes: dict[str, object],
        result: dict[tuple[str, str], AbstractValue],
    ) -> None:
        field_storage = (
            # Cross-responsibility host contract.
            self._declared_field_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        annotation_value = (
            # Cross-responsibility host contract.
            self._declared_annotation_value  # pyright: ignore[reportPrivateUsage]
        )
        collect_writes = (
            # Cross-responsibility host contract.
            self._collect_declared_return_field_writes  # pyright: ignore[reportPrivateUsage]
        )
        field_spec = (
            # Cross-responsibility host contract.
            self._declared_return_field_spec  # pyright: ignore[reportPrivateUsage]
        )
        for raw_field_name, spec in writes.items():
            field_name = str(raw_field_name)
            if "." in field_name:
                head, tail = field_name.split(".", 1)
                child_annotation = field_storage(owner_annotation, head)
                child_id = f"{owner_id}.{head}"
                result[(owner_id, head)] = annotation_value(
                    child_annotation,
                    origin=f"declared return field write {owner_id}.{head}",
                    object_ids=(child_id,),
                )
                collect_writes(
                    child_id,
                    child_annotation,
                    {tail: spec},
                    result,
                )
                continue

            annotation, nested_writes = field_spec(spec)
            if annotation is None:
                annotation = field_storage(owner_annotation, field_name)
            child_id = f"{owner_id}.{field_name}"
            result[(owner_id, field_name)] = annotation_value(
                annotation,
                origin=f"declared return field write {owner_id}.{field_name}",
                object_ids=(child_id,) if nested_writes else (),
            )
            if nested_writes:
                collect_writes(child_id, annotation, nested_writes, result)

    def _declared_return_field_spec(
        self: _DeclaredEffectsHost, spec: object
    ) -> tuple[str | None, dict[str, object]]:
        if isinstance(spec, dict):
            mapping = cast(dict[str, object], spec)
            annotation = mapping.get("annotation", mapping.get("type"))
            nested: object = (
                mapping.get("fields")
                or mapping.get("field_writes")
                or mapping.get("return_field_writes")
                or {}
            )
            if not isinstance(nested, dict):
                raise TypeFlowError(
                    "declared return field nested writes must be a mapping"
                )
            return (str(annotation) if annotation is not None else None), cast(
                dict[str, object], nested
            )
        return str(spec), {}

    def _declared_field_storage_type(
        self: _DeclaredEffectsHost, owner_annotation: str | None, field_name: str
    ) -> str:
        if owner_annotation is None:
            return "unknown"
        annotation_value = (
            # Cross-responsibility host contract.
            self._declared_annotation_value  # pyright: ignore[reportPrivateUsage]
        )
        field_storage = (
            # Cross-responsibility host contract.
            self._field_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        owner_value = annotation_value(
            owner_annotation,
            origin=f"declared return field owner {owner_annotation}",
        )
        try:
            return field_storage(owner_value, field_name)
        except TypeFlowError:
            return "unknown"

    def _declared_annotation_value(
        self: _DeclaredEffectsHost,
        annotation: str | None,
        *,
        origin: str,
        object_ids: Iterable[str] = (),
    ) -> AbstractValue:
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        resolved = resolve_annotation(annotation) if annotation is not None else None
        if resolved is None or resolved == "unknown":
            value = AbstractValue.unknown(origin=origin)
            return (
                replace(value, object_ids=frozenset(object_ids))
                if object_ids
                else value
            )
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(annotation_members(resolved)),
            storage_type=resolved,
            object_ids=object_ids,
            origin=origin,
        )

    def _declared_global_writes(
        self: _DeclaredEffectsHost, writes: dict[str, str]
    ) -> dict[str, BindingFact]:
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        return {
            name: BindingFact(
                name,
                resolve_annotation(annotation),
                resolve_annotation(annotation) or annotation,
                AbstractValue.from_type_set(
                    TypeSet.from_iterable(annotation_members(annotation)),
                    storage_type=resolve_annotation(annotation) or annotation,
                    origin=f"declared global write {name}",
                ),
                scope="global",
            )
            for name, annotation in writes.items()
        }

    def _direct_return_param_field(
        self: _DeclaredEffectsHost, function: FunctionDef
    ) -> tuple[int, str] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return) or not isinstance(stmt.value, FieldAccess):
            return None
        receiver = stmt.value.receiver
        if not isinstance(receiver, Name):
            return None
        for index, param in enumerate(function.params):
            if param.name == receiver.name:
                return index, stmt.value.field_name
        return None

    def _direct_return_param_field_path(
        self: _DeclaredEffectsHost, function: FunctionDef
    ) -> tuple[int, tuple[str, ...]] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return):
            return None
        if stmt.value is None:
            return None
        field_access_path = (
            # Cross-responsibility host contract.
            self._field_access_path  # pyright: ignore[reportPrivateUsage]
        )
        root, path = field_access_path(stmt.value)
        if root is None or len(path) < 2:
            return None
        for index, param in enumerate(function.params):
            if param.name == root.name:
                return index, path
        return None

    def _field_access_path(
        self: _DeclaredEffectsHost, expr: Expr
    ) -> tuple[Name | None, tuple[str, ...]]:
        fields: list[str] = []
        current = expr
        while isinstance(current, FieldAccess):
            fields.append(current.field_name)
            current = current.receiver
        if not isinstance(current, Name):
            return None, ()
        fields.reverse()
        return current, tuple(fields)

    def _direct_return_param_index(
        self: _DeclaredEffectsHost, function: FunctionDef
    ) -> tuple[int, object] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return) or not isinstance(stmt.value, IndexAccess):
            return None
        access = stmt.value
        if not isinstance(access.receiver, Name) or not isinstance(
            access.index, Literal
        ):
            return None
        for index, param in enumerate(function.params):
            if param.name == access.receiver.name:
                return index, access.index.value
        return None

    def _direct_return_param_index_param(
        self: _DeclaredEffectsHost, function: FunctionDef
    ) -> tuple[int, int] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return) or not isinstance(stmt.value, IndexAccess):
            return None
        access = stmt.value
        if not isinstance(access.receiver, Name) or not isinstance(access.index, Name):
            return None
        function_param_index = (
            # Cross-responsibility host contract.
            self._function_param_index  # pyright: ignore[reportPrivateUsage]
        )
        receiver_index = function_param_index(function, access.receiver.name)
        index_param = function_param_index(function, access.index.name)
        if receiver_index is None or index_param is None:
            return None
        return receiver_index, index_param

    def _direct_return_param_field_index(
        self: _DeclaredEffectsHost,
        function: FunctionDef,
    ) -> tuple[int, tuple[str, ...], object] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return) or not isinstance(stmt.value, IndexAccess):
            return None
        access = stmt.value
        if not isinstance(access.index, Literal):
            return None
        field_access_path = (
            # Cross-responsibility host contract.
            self._field_access_path  # pyright: ignore[reportPrivateUsage]
        )
        root, path = field_access_path(access.receiver)
        if root is None or not path:
            return None
        for index, param in enumerate(function.params):
            if param.name == root.name:
                return index, path, access.index.value
        return None

    def _direct_return_param_field_index_param(
        self: _DeclaredEffectsHost,
        function: FunctionDef,
    ) -> tuple[int, tuple[str, ...], int] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return) or not isinstance(stmt.value, IndexAccess):
            return None
        access = stmt.value
        if not isinstance(access.index, Name):
            return None
        field_access_path = (
            # Cross-responsibility host contract.
            self._field_access_path  # pyright: ignore[reportPrivateUsage]
        )
        function_param_index = (
            # Cross-responsibility host contract.
            self._function_param_index  # pyright: ignore[reportPrivateUsage]
        )
        root, path = field_access_path(access.receiver)
        if root is None or not path:
            return None
        receiver_index = function_param_index(function, root.name)
        index_param = function_param_index(function, access.index.name)
        if receiver_index is None or index_param is None:
            return None
        return receiver_index, path, index_param

    def _direct_return_param_field_index_param_field(
        self: _DeclaredEffectsHost,
        function: FunctionDef,
    ) -> tuple[int, tuple[str, ...], int, tuple[str, ...]] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return):
            return None
        field_index_param_path = (
            # Cross-responsibility host contract.
            self._field_index_param_field_access_path  # pyright: ignore[reportPrivateUsage]
        )
        function_param_index = (
            # Cross-responsibility host contract.
            self._function_param_index  # pyright: ignore[reportPrivateUsage]
        )
        root, container_path, index_param_name, field_path = field_index_param_path(
            stmt.value
        )
        if (
            root is None
            or not container_path
            or index_param_name is None
            or not field_path
        ):
            return None
        receiver_index = function_param_index(function, root.name)
        index_param = function_param_index(function, index_param_name)
        if receiver_index is None or index_param is None:
            return None
        return receiver_index, container_path, index_param, field_path

    def _direct_return_param_field_index_field(
        self: _DeclaredEffectsHost,
        function: FunctionDef,
    ) -> tuple[int, tuple[str, ...], object, tuple[str, ...]] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return):
            return None
        field_index_path = (
            # Cross-responsibility host contract.
            self._field_index_field_access_path  # pyright: ignore[reportPrivateUsage]
        )
        root, container_path, index_value, field_path = field_index_path(stmt.value)
        if root is None or not container_path or not field_path:
            return None
        for index, param in enumerate(function.params):
            if param.name == root.name:
                return index, container_path, index_value, field_path
        return None
