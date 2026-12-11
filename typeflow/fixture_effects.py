"""Third function-responsibility shard for fixtures."""

from __future__ import annotations

from collections.abc import Iterable
from typing import cast

__all__ = [
    "compact_index_marker",
    "delete_param_field_index",
    "delete_param_field_index_field",
    "delete_param_field_index_param",
    "delete_param_field_index_param_field",
    "delete_param_index",
    "delete_param_index_field",
    "delete_param_index_param",
    "delete_param_index_param_field",
    "effect_index_marker",
    "param_field_writes",
    "param_index_writes",
    "return_param_field_index",
    "return_param_field_index_field",
    "return_param_field_index_param",
    "return_param_field_index_param_field",
    "return_param_field_path",
    "return_param_index",
    "return_param_index_field",
    "return_param_index_param",
    "return_param_index_param_field",
]


from typeflow.model import Name

from .fixture_nodes import (
    delete_param_field as _delete_param_field,
)
from .fixture_nodes import (
    field_path as _field_path,
)
from .fixture_nodes import (
    param_index as _param_index,
)


def _return_param_field_path(
    item: object, param_names: tuple[str, ...]
) -> tuple[int, tuple[str, ...]] | None:
    if item is None:
        return None
    if isinstance(item, str):
        param, path = _delete_param_field(item)
        return _param_index(param, param_names), _field_path(path)
    if isinstance(item, dict):
        item = cast(dict[str, object], item)
        param = item.get("param", item.get("param_name"))
        path = item.get(
            "path", item.get("fields", item.get("field_path", item.get("field")))
        )
        return _param_index(param, param_names), _field_path(path)
    param, path = cast(tuple[object, object], item)
    return _param_index(param, param_names), _field_path(path)


def _return_param_field_index(
    item: object, param_names: tuple[str, ...]
) -> tuple[int, tuple[str, ...], object] | None:
    if item is None:
        return None
    if isinstance(item, str):
        param, path, index = _delete_param_field_index(item)
        return (
            _param_index(param, param_names),
            _field_path(path),
            _compact_index_marker(index),
        )
    if isinstance(item, dict):
        item = cast(dict[str, object], item)
        param = item.get("param", item.get("param_name"))
        path = item.get(
            "path", item.get("fields", item.get("field_path", item.get("field")))
        )
        return (
            _param_index(param, param_names),
            _field_path(path),
            _effect_index_marker(item["index"]),
        )
    param, path, index = cast(tuple[object, object, object], item)
    return (
        _param_index(param, param_names),
        _field_path(path),
        _effect_index_marker(index),
    )


def _return_param_field_index_param(
    item: object, param_names: tuple[str, ...]
) -> tuple[int, tuple[str, ...], int] | None:
    if item is None:
        return None
    if isinstance(item, str):
        param, path, index_param = _delete_param_field_index_param(item)
        return (
            _param_index(param, param_names),
            _field_path(path),
            _param_index(index_param, param_names),
        )
    if isinstance(item, dict):
        item = cast(dict[str, object], item)
        param = item.get("param", item.get("param_name"))
        path = item.get(
            "path", item.get("fields", item.get("field_path", item.get("field")))
        )
        index_param = item.get(
            "index_param", item.get("index_param_name", item.get("index_param_index"))
        )
        return (
            _param_index(param, param_names),
            _field_path(path),
            _param_index(index_param, param_names),
        )
    param, path, index_param = cast(tuple[object, object, object], item)
    return (
        _param_index(param, param_names),
        _field_path(path),
        _param_index(index_param, param_names),
    )


def _return_param_field_index_param_field(
    item: object,
    param_names: tuple[str, ...],
) -> tuple[int, tuple[str, ...], int, tuple[str, ...]] | None:
    if item is None:
        return None
    if isinstance(item, str):
        param, container_path, index_param, field_path = (
            _delete_param_field_index_param_field(item)
        )
        return (
            _param_index(param, param_names),
            _field_path(container_path),
            _param_index(index_param, param_names),
            _field_path(field_path),
        )
    if isinstance(item, dict):
        item = cast(dict[str, object], item)
        param = item.get("param", item.get("param_name"))
        container_path = item.get(
            "path", item.get("fields", item.get("field_path", item.get("field")))
        )
        index_param = item.get(
            "index_param", item.get("index_param_name", item.get("index_param_index"))
        )
        field_path = item.get(
            "result_path",
            item.get(
                "result_fields", item.get("result_field_path", item.get("result_field"))
            ),
        )
        return (
            _param_index(param, param_names),
            _field_path(container_path),
            _param_index(index_param, param_names),
            _field_path(field_path),
        )
    param, container_path, index_param, field_path = cast(
        tuple[object, object, object, object], item
    )
    return (
        _param_index(param, param_names),
        _field_path(container_path),
        _param_index(index_param, param_names),
        _field_path(field_path),
    )


def _return_param_field_index_field(
    item: object,
    param_names: tuple[str, ...],
) -> tuple[int, tuple[str, ...], object, tuple[str, ...]] | None:
    if item is None:
        return None
    if isinstance(item, str):
        param, container_path, index, field_path = _delete_param_field_index_field(item)
        return (
            _param_index(param, param_names),
            _field_path(container_path),
            _compact_index_marker(index),
            _field_path(field_path),
        )
    if isinstance(item, dict):
        item = cast(dict[str, object], item)
        param = item.get("param", item.get("param_name"))
        container_path = item.get(
            "path", item.get("fields", item.get("field_path", item.get("field")))
        )
        field_path = item.get(
            "result_path",
            item.get(
                "result_fields", item.get("result_field_path", item.get("result_field"))
            ),
        )
        return (
            _param_index(param, param_names),
            _field_path(container_path),
            _effect_index_marker(item["index"]),
            _field_path(field_path),
        )
    param, container_path, index, field_path = cast(
        tuple[object, object, object, object], item
    )
    return (
        _param_index(param, param_names),
        _field_path(container_path),
        _effect_index_marker(index),
        _field_path(field_path),
    )


def _return_param_index(
    item: object, param_names: tuple[str, ...]
) -> tuple[int, object] | None:
    if item is None:
        return None
    if isinstance(item, str):
        param, index = _delete_param_index(item)
        return _param_index(param, param_names), _compact_index_marker(index)
    if isinstance(item, dict):
        item = cast(dict[str, object], item)
        param = item.get("param", item.get("param_name"))
        return _param_index(param, param_names), _effect_index_marker(item["index"])
    param, index = cast(tuple[object, object], item)
    return _param_index(param, param_names), _effect_index_marker(index)


def _return_param_index_param(
    item: object, param_names: tuple[str, ...]
) -> tuple[int, int] | None:
    if item is None:
        return None
    if isinstance(item, str):
        param, index_param = _delete_param_index_param(item)
        return _param_index(param, param_names), _param_index(index_param, param_names)
    if isinstance(item, dict):
        item = cast(dict[str, object], item)
        param = item.get("param", item.get("param_name"))
        index_param = item.get(
            "index_param", item.get("index_param_name", item.get("index_param_index"))
        )
        return _param_index(param, param_names), _param_index(index_param, param_names)
    param, index_param = cast(tuple[object, object], item)
    return _param_index(param, param_names), _param_index(index_param, param_names)


def _return_param_index_param_field(
    item: object, param_names: tuple[str, ...]
) -> tuple[int, int, tuple[str, ...]] | None:
    if item is None:
        return None
    if isinstance(item, str):
        param, index_param, path = _delete_param_index_param_field(item)
        return (
            _param_index(param, param_names),
            _param_index(index_param, param_names),
            _field_path(path),
        )
    if isinstance(item, dict):
        item = cast(dict[str, object], item)
        param = item.get("param", item.get("param_name"))
        index_param = item.get(
            "index_param", item.get("index_param_name", item.get("index_param_index"))
        )
        path = item.get(
            "path", item.get("fields", item.get("field_path", item.get("field")))
        )
        return (
            _param_index(param, param_names),
            _param_index(index_param, param_names),
            _field_path(path),
        )
    param, index_param, path = cast(tuple[object, object, object], item)
    return (
        _param_index(param, param_names),
        _param_index(index_param, param_names),
        _field_path(path),
    )


def _return_param_index_field(
    item: object, param_names: tuple[str, ...]
) -> tuple[int, object, tuple[str, ...]] | None:
    if item is None:
        return None
    if isinstance(item, str):
        param, index, path = _delete_param_index_field(item)
        return (
            _param_index(param, param_names),
            _compact_index_marker(index),
            _field_path(path),
        )
    if isinstance(item, dict):
        item = cast(dict[str, object], item)
        param = item.get("param", item.get("param_name"))
        path = item.get(
            "path", item.get("fields", item.get("field_path", item.get("field")))
        )
        return (
            _param_index(param, param_names),
            _effect_index_marker(item["index"]),
            _field_path(path),
        )
    param, index, path = cast(tuple[object, object, object], item)
    return (
        _param_index(param, param_names),
        _effect_index_marker(index),
        _field_path(path),
    )


def _param_field_writes(
    items: object, param_names: tuple[str, ...]
) -> dict[tuple[int, str], str]:
    writes: dict[tuple[int, str], str] = {}
    iterable: Iterable[object]
    if isinstance(items, dict):
        mapping = cast(dict[str, object], items)
        iterable = [
            {
                "param": param_field.split(".", 1)[0],
                "field": param_field.split(".", 1)[1],
                "annotation": annotation,
            }
            for param_field, annotation in mapping.items()
        ]
    else:
        iterable = cast(Iterable[object], items)
    for item in iterable:
        if isinstance(item, dict):
            record = cast(dict[str, object], item)
            param = record.get("param", record.get("param_name"))
            annotation = record.get("annotation", record.get("type"))
            key = (_param_index(param, param_names), str(record["field"]))
            annotation = str(annotation)
        else:
            param, field, annotation = cast(tuple[object, object, object], item)
            key = (_param_index(param, param_names), str(field))
            annotation = str(annotation)
        writes[key] = annotation
    return writes


def _param_index_writes(
    items: object, param_names: tuple[str, ...]
) -> dict[tuple[int, object], str]:
    writes: dict[tuple[int, object], str] = {}
    iterable: Iterable[object]
    if isinstance(items, dict):
        mapping = cast(dict[str, object], items)
        iterable = [
            {
                "param": param_index.split("[", 1)[0],
                "index": _compact_index_marker(
                    param_index.split("[", 1)[1].removesuffix("]")
                ),
                "annotation": annotation,
            }
            for param_index, annotation in mapping.items()
        ]
    else:
        iterable = cast(Iterable[object], items)
    for item in iterable:
        if isinstance(item, dict):
            record = cast(dict[str, object], item)
            param = record.get("param", record.get("param_name"))
            annotation = record.get("annotation", record.get("type"))
            key = (
                _param_index(param, param_names),
                _effect_index_marker(record["index"]),
            )
            annotation = str(annotation)
        else:
            param, index, annotation = cast(tuple[object, object, object], item)
            key = (_param_index(param, param_names), _effect_index_marker(index))
            annotation = str(annotation)
        writes[key] = annotation
    return writes


def _delete_param_index(item: str) -> tuple[str, str]:
    param, index = item.split("[", 1)
    return param, index.removesuffix("]")


def _delete_param_field_index(item: str) -> tuple[str, str, str]:
    owner, index = item.rsplit("[", 1)
    param, path = owner.split(".", 1)
    return param, path, index.removesuffix("]")


def _delete_param_field_index_param(item: str) -> tuple[str, str, str]:
    param, path, index_param = _delete_param_field_index(item)
    return param, path, _dynamic_index_param(index_param)


def _delete_param_index_field(item: str) -> tuple[str, str, str]:
    param, rest = item.split("[", 1)
    index, path = rest.split("].", 1)
    return param, index, path


def _delete_param_index_param(item: str) -> tuple[str, str]:
    param, index_param = _delete_param_index(item)
    return param, _dynamic_index_param(index_param)


def _delete_param_index_param_field(item: str) -> tuple[str, str, str]:
    param, index_param, path = _delete_param_index_field(item)
    return param, _dynamic_index_param(index_param), path


def _delete_param_field_index_field(item: str) -> tuple[str, str, str, str]:
    owner, rest = item.rsplit("[", 1)
    param, container_path = owner.split(".", 1)
    index, field_path = rest.split("].", 1)
    return param, container_path, index, field_path


def _delete_param_field_index_param_field(item: str) -> tuple[str, str, str, str]:
    param, container_path, index_param, field_path = _delete_param_field_index_field(
        item
    )
    return param, container_path, _dynamic_index_param(index_param), field_path


def _effect_index_marker(index: object) -> object:
    if not isinstance(index, str):
        return index
    prefix = "param:"
    if index.startswith(prefix):
        if len(index) == len(prefix):
            raise ValueError("dynamic index-param shorthand must use [param:<name>]")
        return Name(index[len(prefix) :])
    return index


def _compact_index_marker(index: object) -> object:
    marker = _effect_index_marker(index)
    if not isinstance(marker, str):
        return marker
    text = marker.strip()
    if text and (text.isdecimal() or (text[0] == "-" and text[1:].isdecimal())):
        return int(text)
    return marker


def _dynamic_index_param(index: str) -> str:
    prefix = "param:"
    if not index.startswith(prefix) or len(index) == len(prefix):
        raise ValueError("dynamic index-param shorthand must use [param:<name>]")
    return index[len(prefix) :]


compact_index_marker = _compact_index_marker
delete_param_field_index = _delete_param_field_index
delete_param_field_index_field = _delete_param_field_index_field
delete_param_field_index_param = _delete_param_field_index_param
delete_param_field_index_param_field = _delete_param_field_index_param_field
delete_param_index = _delete_param_index
delete_param_index_field = _delete_param_index_field
delete_param_index_param = _delete_param_index_param
delete_param_index_param_field = _delete_param_index_param_field
effect_index_marker = _effect_index_marker
param_field_writes = _param_field_writes
param_index_writes = _param_index_writes
return_param_field_index = _return_param_field_index
return_param_field_index_field = _return_param_field_index_field
return_param_field_index_param = _return_param_field_index_param
return_param_field_index_param_field = _return_param_field_index_param_field
return_param_field_path = _return_param_field_path
return_param_index = _return_param_index
return_param_index_field = _return_param_index_field
return_param_index_param = _return_param_index_param
return_param_index_param_field = _return_param_index_param_field
