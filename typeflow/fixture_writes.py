"""Function responsibility shard 4 for fixtures."""

from __future__ import annotations

from collections.abc import Iterable
from typing import cast

__all__ = [
    "effects",
    "param_field_deletes",
    "param_field_index_deletes",
    "param_field_index_field_deletes",
    "param_field_index_field_writes",
    "param_field_index_writes",
    "param_index_deletes",
    "param_index_field_deletes",
    "param_index_field_writes",
    "return_field_writes",
]


from typeflow.functions import EffectSet

from .fixture_effects import (
    compact_index_marker as _compact_index_marker,
)
from .fixture_effects import (
    delete_param_field_index as _delete_param_field_index,
)
from .fixture_effects import (
    delete_param_field_index_field as _delete_param_field_index_field,
)
from .fixture_effects import (
    delete_param_index as _delete_param_index,
)
from .fixture_effects import (
    delete_param_index_field as _delete_param_index_field,
)
from .fixture_effects import (
    effect_index_marker as _effect_index_marker,
)
from .fixture_nodes import (
    delete_param_field as _delete_param_field,
)
from .fixture_nodes import (
    field_path as _field_path,
)
from .fixture_nodes import (
    param_index as _param_index,
)


def _param_field_index_writes(
    items: object,
    param_names: tuple[str, ...],
) -> dict[tuple[int, tuple[str, ...], object], str]:
    writes: dict[tuple[int, tuple[str, ...], object], str] = {}
    if isinstance(items, dict):
        items = cast(dict[str, object], items)
        iterable = [
            (*_delete_param_field_index_for_effect(str(param_field_index)), annotation)
            for param_field_index, annotation in items.items()
        ]
    else:
        iterable = cast(Iterable[object], items)
    for item in iterable:
        if isinstance(item, dict):
            item = cast(dict[str, object], item)
            param = item.get("param", item.get("param_name"))
            path = item.get(
                "path", item.get("fields", item.get("field_path", item.get("field")))
            )
            index = _effect_index_marker(item["index"])
            annotation = str(item.get("annotation", item.get("type")))
        else:
            param, path, index, annotation = cast(
                tuple[object, object, object, object], item
            )
            index = _effect_index_marker(index)
            annotation = str(annotation)
        writes[(_param_index(param, param_names), _field_path(path), index)] = (
            annotation
        )
    return writes


def _param_index_field_writes(
    items: object,
    param_names: tuple[str, ...],
) -> dict[tuple[int, object, tuple[str, ...]], str]:
    writes: dict[tuple[int, object, tuple[str, ...]], str] = {}
    if isinstance(items, dict):
        items = cast(dict[str, object], items)
        iterable = [
            (*_delete_param_index_field_for_effect(str(param_index_field)), annotation)
            for param_index_field, annotation in items.items()
        ]
    else:
        iterable = cast(Iterable[object], items)
    for item in iterable:
        if isinstance(item, dict):
            item = cast(dict[str, object], item)
            param = item.get("param", item.get("param_name"))
            index = _effect_index_marker(item["index"])
            path = item.get(
                "path", item.get("fields", item.get("field_path", item.get("field")))
            )
            annotation = str(item.get("annotation", item.get("type")))
        else:
            param, index, path, annotation = cast(
                tuple[object, object, object, object], item
            )
            index = _effect_index_marker(index)
            annotation = str(annotation)
        writes[(_param_index(param, param_names), index, _field_path(path))] = (
            annotation
        )
    return writes


def _param_field_index_field_writes(
    items: object,
    param_names: tuple[str, ...],
) -> dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], str]:
    writes: dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], str] = {}
    if isinstance(items, dict):
        items = cast(dict[str, object], items)
        iterable = [
            (
                *_delete_param_field_index_field_for_effect(
                    str(param_field_index_field)
                ),
                annotation,
            )
            for param_field_index_field, annotation in items.items()
        ]
    else:
        iterable = cast(Iterable[object], items)
    for item in iterable:
        if isinstance(item, dict):
            item = cast(dict[str, object], item)
            param = item.get("param", item.get("param_name"))
            container_path = item.get(
                "path", item.get("fields", item.get("field_path", item.get("field")))
            )
            index = _effect_index_marker(item["index"])
            field_path = item.get(
                "result_path",
                item.get(
                    "result_fields",
                    item.get("result_field_path", item.get("result_field")),
                ),
            )
            annotation = str(item.get("annotation", item.get("type")))
        else:
            param, container_path, index, field_path, annotation = cast(
                tuple[object, object, object, object, object], item
            )
            index = _effect_index_marker(index)
            annotation = str(annotation)
        writes[
            (
                _param_index(param, param_names),
                _field_path(container_path),
                index,
                _field_path(field_path),
            )
        ] = annotation
    return writes


def _param_field_deletes(
    items: object, param_names: tuple[str, ...]
) -> frozenset[tuple[int, tuple[str, ...]]]:
    deletes: set[tuple[int, tuple[str, ...]]] = set()
    for item in _delete_items(items):
        if isinstance(item, str):
            param, path = _delete_param_field(item)
        elif isinstance(item, dict):
            item = cast(dict[str, object], item)
            param = item.get("param", item.get("param_name"))
            path = item.get(
                "path", item.get("fields", item.get("field_path", item.get("field")))
            )
        else:
            param, path = cast(tuple[object, object], item)
        deletes.add((_param_index(param, param_names), _field_path(path)))
    return frozenset(deletes)


def _param_index_deletes(
    items: object, param_names: tuple[str, ...]
) -> frozenset[tuple[int, object]]:
    deletes: set[tuple[int, object]] = set()
    for item in _delete_items(items):
        if isinstance(item, str):
            param, index = _delete_param_index_for_effect(item)
        elif isinstance(item, dict):
            item = cast(dict[str, object], item)
            param = item.get("param", item.get("param_name"))
            index = _effect_index_marker(item["index"])
        else:
            param, index = cast(tuple[object, object], item)
            index = _effect_index_marker(index)
        deletes.add((_param_index(param, param_names), index))
    return frozenset(deletes)


def _param_field_index_deletes(
    items: object,
    param_names: tuple[str, ...],
) -> frozenset[tuple[int, tuple[str, ...], object]]:
    deletes: set[tuple[int, tuple[str, ...], object]] = set()
    for item in _delete_items(items):
        if isinstance(item, str):
            param, path, index = _delete_param_field_index_for_effect(item)
        elif isinstance(item, dict):
            item = cast(dict[str, object], item)
            param = item.get("param", item.get("param_name"))
            path = item.get(
                "path", item.get("fields", item.get("field_path", item.get("field")))
            )
            index = _effect_index_marker(item["index"])
        else:
            param, path, index = cast(tuple[object, object, object], item)
            index = _effect_index_marker(index)
        deletes.add((_param_index(param, param_names), _field_path(path), index))
    return frozenset(deletes)


def _param_index_field_deletes(
    items: object,
    param_names: tuple[str, ...],
) -> frozenset[tuple[int, object, tuple[str, ...]]]:
    deletes: set[tuple[int, object, tuple[str, ...]]] = set()
    for item in _delete_items(items):
        if isinstance(item, str):
            param, index, path = _delete_param_index_field_for_effect(item)
        elif isinstance(item, dict):
            item = cast(dict[str, object], item)
            param = item.get("param", item.get("param_name"))
            index = _effect_index_marker(item["index"])
            path = item.get(
                "path", item.get("fields", item.get("field_path", item.get("field")))
            )
        else:
            param, index, path = cast(tuple[object, object, object], item)
            index = _effect_index_marker(index)
        deletes.add((_param_index(param, param_names), index, _field_path(path)))
    return frozenset(deletes)


def _param_field_index_field_deletes(
    items: object,
    param_names: tuple[str, ...],
) -> frozenset[tuple[int, tuple[str, ...], object, tuple[str, ...]]]:
    deletes: set[tuple[int, tuple[str, ...], object, tuple[str, ...]]] = set()
    for item in _delete_items(items):
        if isinstance(item, str):
            param, container_path, index, field_path = (
                _delete_param_field_index_field_for_effect(item)
            )
        elif isinstance(item, dict):
            item = cast(dict[str, object], item)
            param = item.get("param", item.get("param_name"))
            container_path = item.get(
                "path", item.get("fields", item.get("field_path", item.get("field")))
            )
            index = _effect_index_marker(item["index"])
            field_path = item.get(
                "result_path",
                item.get(
                    "result_fields",
                    item.get("result_field_path", item.get("result_field")),
                ),
            )
        else:
            param, container_path, index, field_path = cast(
                tuple[object, object, object, object], item
            )
            index = _effect_index_marker(index)
        deletes.add(
            (
                _param_index(param, param_names),
                _field_path(container_path),
                index,
                _field_path(field_path),
            )
        )
    return frozenset(deletes)


def _delete_items(items: object) -> Iterable[object]:
    if isinstance(items, dict):
        items = cast(dict[object, object], items)
        return items.keys()
    if isinstance(items, str):
        return (items,)
    return cast(Iterable[object], items)


def _delete_param_index_for_effect(item: str) -> tuple[str, object]:
    param, index = _delete_param_index(item)
    return param, _compact_index_marker(index)


def _delete_param_field_index_for_effect(item: str) -> tuple[str, str, object]:
    param, path, index = _delete_param_field_index(item)
    return param, path, _compact_index_marker(index)


def _delete_param_index_field_for_effect(item: str) -> tuple[str, object, str]:
    param, index, path = _delete_param_index_field(item)
    return param, _compact_index_marker(index), path


def _delete_param_field_index_field_for_effect(
    item: str,
) -> tuple[str, str, object, str]:
    param, container_path, index, field_path = _delete_param_field_index_field(item)
    return param, container_path, _compact_index_marker(index), field_path


def _return_field_writes(items: object) -> dict[str, object]:
    if isinstance(items, dict):
        items = cast(dict[str, object], items)
        return {
            str(field): _return_field_spec(annotation)
            for field, annotation in items.items()
        }
    writes: dict[str, object] = {}
    for item in cast(Iterable[object], items):
        if isinstance(item, dict):
            item = cast(dict[str, object], item)
            field = item["field"]
            annotation = item.get("annotation", item.get("type"))
            nested = (
                item.get("fields")
                or item.get("field_writes")
                or item.get("return_field_writes")
            )
            if nested is not None:
                spec: dict[str, object] = {"fields": _return_field_writes(nested)}
                if annotation is not None:
                    spec["annotation"] = str(annotation)
                writes[str(field)] = spec
                continue
            if annotation is None:
                raise ValueError("return field write item requires annotation or type")
        else:
            field, annotation = cast(tuple[object, object], item)
        writes[str(field)] = str(annotation)
    return writes


def _return_field_spec(item: object) -> object:
    if isinstance(item, dict):
        item = cast(dict[str, object], item)
        result = dict(item)
        for key in ("fields", "field_writes", "return_field_writes"):
            if key in result:
                result[key] = _return_field_writes(result[key])
        if "annotation" in result and result["annotation"] is not None:
            result["annotation"] = str(result["annotation"])
        if "type" in result and result["type"] is not None:
            result["type"] = str(result["type"])
        return result
    return str(item)


def _effects(
    item: dict[str, object] | None, param_names: tuple[str, ...]
) -> EffectSet | None:
    if item is None:
        return None

    def values(name: str) -> frozenset[int]:
        values = cast(Iterable[object], item.get(name, ()))
        return frozenset(_param_index(value, param_names) for value in values)

    return EffectSet(
        mutates_params=values("mutates_params"),
        escapes_params=values("escapes_params"),
        consumes_params=values("consumes_params"),
        deletes_params=values("deletes_params"),
        raises_stop_iteration=bool(item.get("raises_stop_iteration", False)),
    )


effects = _effects
param_field_deletes = _param_field_deletes
param_field_index_deletes = _param_field_index_deletes
param_field_index_field_deletes = _param_field_index_field_deletes
param_field_index_field_writes = _param_field_index_field_writes
param_field_index_writes = _param_field_index_writes
param_index_deletes = _param_index_deletes
param_index_field_deletes = _param_index_field_deletes
param_index_field_writes = _param_index_field_writes
return_field_writes = _return_field_writes
