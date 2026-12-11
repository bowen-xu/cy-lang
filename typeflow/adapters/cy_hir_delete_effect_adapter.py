"""Adapt Cy HIR deletion, index markers, and return-field write effects."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast, override

if TYPE_CHECKING:
    from typeflow.adapters.cy_hir_contract import (
        CyHIRAdapterContract as _CyHIRAdapterHost,
    )
else:
    _CyHIRAdapterHost = object
__all__: list[str] = ["CyHIRDeleteEffectAdapter"]

from typeflow.adapters.hir import UnsupportedHIRNode
from typeflow.adapters.metadata import (
    metadata_sequence,
    metadata_tuple,
    optional_attribute,
)
from typeflow.model import Name


# Statically inherit host contract only
class CyHIRDeleteEffectAdapter(  # pyright: ignore[reportImplicitAbstractClass]
    _CyHIRAdapterHost
):
    """Internal implementation slice preserving the original collaborator method contract."""

    @override
    def _adapt_param_index_deletes(
        self: _CyHIRAdapterHost, node: object, *, maybe: bool = False
    ) -> frozenset[tuple[int, object]]:
        raw = optional_attribute(
            node,
            "_typeflow_maybe_param_index_deletes"
            if maybe
            else "_typeflow_param_index_deletes",
            None,
        )
        if raw is None:
            raw = optional_attribute(
                node,
                "maybe_param_index_deletes" if maybe else "param_index_deletes",
                None,
            )
        if raw is None:
            return frozenset()
        deletes: set[tuple[int, object]] = set()
        for item in self._delete_items(raw):
            if isinstance(item, str):
                param, index = self._delete_param_index_for_effect(item)
            elif isinstance(item, dict):
                item = cast(dict[str, object], item)
                param = item.get("param", item.get("param_name"))
                index = self._effect_index_marker(item.get("index"))
            else:
                param, index = metadata_tuple(item, 2, node)
                index = self._effect_index_marker(index)
            if param is None:
                raise UnsupportedHIRNode(node)
            deletes.add((self._adapt_param_index(node, param), index))
        return frozenset(deletes)

    @override
    def _adapt_param_field_index_deletes(
        self: _CyHIRAdapterHost,
        node: object,
        *,
        maybe: bool = False,
    ) -> frozenset[tuple[int, tuple[str, ...], object]]:
        raw = optional_attribute(
            node,
            "_typeflow_maybe_param_field_index_deletes"
            if maybe
            else "_typeflow_param_field_index_deletes",
            None,
        )
        if raw is None:
            raw = optional_attribute(
                node,
                "maybe_param_field_index_deletes"
                if maybe
                else "param_field_index_deletes",
                None,
            )
        if raw is None:
            return frozenset()
        deletes: set[tuple[int, tuple[str, ...], object]] = set()
        for item in self._delete_items(raw):
            if isinstance(item, str):
                param, path, index = self._delete_param_field_index_for_effect(item)
            elif isinstance(item, dict):
                item = cast(dict[str, object], item)
                param = item.get("param", item.get("param_name"))
                path = item.get(
                    "path",
                    item.get("fields", item.get("field_path", item.get("field"))),
                )
                index = self._effect_index_marker(item.get("index"))
            else:
                param, path, index = metadata_tuple(item, 3, node)
                index = self._effect_index_marker(index)
            if param is None or path is None:
                raise UnsupportedHIRNode(node)
            deletes.add(
                (
                    self._adapt_param_index(node, param),
                    self._adapt_field_path(path),
                    index,
                )
            )
        return frozenset(deletes)

    @override
    def _adapt_param_index_field_deletes(
        self: _CyHIRAdapterHost,
        node: object,
        *,
        maybe: bool = False,
    ) -> frozenset[tuple[int, object, tuple[str, ...]]]:
        raw = optional_attribute(
            node,
            "_typeflow_maybe_param_index_field_deletes"
            if maybe
            else "_typeflow_param_index_field_deletes",
            None,
        )
        if raw is None:
            raw = optional_attribute(
                node,
                "maybe_param_index_field_deletes"
                if maybe
                else "param_index_field_deletes",
                None,
            )
        if raw is None:
            return frozenset()
        deletes: set[tuple[int, object, tuple[str, ...]]] = set()
        for item in self._delete_items(raw):
            if isinstance(item, str):
                param, index, path = self._delete_param_index_field_for_effect(item)
            elif isinstance(item, dict):
                item = cast(dict[str, object], item)
                param = item.get("param", item.get("param_name"))
                index = self._effect_index_marker(item.get("index"))
                path = item.get(
                    "path",
                    item.get("fields", item.get("field_path", item.get("field"))),
                )
            else:
                param, index, path = metadata_tuple(item, 3, node)
                index = self._effect_index_marker(index)
            if param is None or path is None:
                raise UnsupportedHIRNode(node)
            deletes.add(
                (
                    self._adapt_param_index(node, param),
                    index,
                    self._adapt_field_path(path),
                )
            )
        return frozenset(deletes)

    @override
    def _adapt_param_field_index_field_deletes(
        self: _CyHIRAdapterHost,
        node: object,
        *,
        maybe: bool = False,
    ) -> frozenset[tuple[int, tuple[str, ...], object, tuple[str, ...]]]:
        raw = optional_attribute(
            node,
            "_typeflow_maybe_param_field_index_field_deletes"
            if maybe
            else "_typeflow_param_field_index_field_deletes",
            None,
        )
        if raw is None:
            raw = optional_attribute(
                node,
                "maybe_param_field_index_field_deletes"
                if maybe
                else "param_field_index_field_deletes",
                None,
            )
        if raw is None:
            return frozenset()
        deletes: set[tuple[int, tuple[str, ...], object, tuple[str, ...]]] = set()
        for item in self._delete_items(raw):
            if isinstance(item, str):
                param, container_path, index, field_path = (
                    self._delete_param_field_index_field_for_effect(item)
                )
            elif isinstance(item, dict):
                item = cast(dict[str, object], item)
                param = item.get("param", item.get("param_name"))
                container_path = item.get(
                    "path",
                    item.get("fields", item.get("field_path", item.get("field"))),
                )
                index = self._effect_index_marker(item.get("index"))
                field_path = item.get(
                    "result_path",
                    item.get(
                        "result_fields",
                        item.get("result_field_path", item.get("result_field")),
                    ),
                )
            else:
                param, container_path, index, field_path = metadata_tuple(item, 4, node)
                index = self._effect_index_marker(index)
            if param is None or container_path is None or field_path is None:
                raise UnsupportedHIRNode(node)
            deletes.add(
                (
                    self._adapt_param_index(node, param),
                    self._adapt_field_path(container_path),
                    index,
                    self._adapt_field_path(field_path),
                )
            )
        return frozenset(deletes)

    @override
    def _delete_items(self: _CyHIRAdapterHost, raw: object) -> tuple[object, ...]:
        if isinstance(raw, dict):
            raw = cast(dict[str, object], raw)
            return tuple(raw.keys())
        if isinstance(raw, str):
            return (raw,)
        return metadata_sequence(raw, raw)

    @override
    def _delete_param_field(self: _CyHIRAdapterHost, item: str) -> tuple[str, str]:
        param, path = item.split(".", 1)
        return param, path

    @override
    def _delete_param_index(self: _CyHIRAdapterHost, item: str) -> tuple[str, str]:
        param, index = item.split("[", 1)
        return param, index.removesuffix("]")

    @override
    def _delete_param_index_for_effect(
        self: _CyHIRAdapterHost, item: str
    ) -> tuple[str, object]:
        param, index = self._delete_param_index(item)
        return param, self._compact_index_marker(index)

    @override
    def _delete_param_field_index(
        self: _CyHIRAdapterHost, item: str
    ) -> tuple[str, str, str]:
        owner, index = item.rsplit("[", 1)
        param, path = owner.split(".", 1)
        return param, path, index.removesuffix("]")

    @override
    def _delete_param_field_index_for_effect(
        self: _CyHIRAdapterHost, item: str
    ) -> tuple[str, str, object]:
        param, path, index = self._delete_param_field_index(item)
        return param, path, self._compact_index_marker(index)

    @override
    def _delete_param_field_index_param(
        self: _CyHIRAdapterHost, item: str
    ) -> tuple[str, str, str]:
        param, path, index_param = self._delete_param_field_index(item)
        return param, path, self._dynamic_index_param(index_param)

    @override
    def _delete_param_index_field(
        self: _CyHIRAdapterHost, item: str
    ) -> tuple[str, str, str]:
        param, rest = item.split("[", 1)
        index, path = rest.split("].", 1)
        return param, index, path

    @override
    def _delete_param_index_field_for_effect(
        self: _CyHIRAdapterHost, item: str
    ) -> tuple[str, object, str]:
        param, index, path = self._delete_param_index_field(item)
        return param, self._compact_index_marker(index), path

    @override
    def _delete_param_index_param(
        self: _CyHIRAdapterHost, item: str
    ) -> tuple[str, str]:
        param, index_param = self._delete_param_index(item)
        return param, self._dynamic_index_param(index_param)

    @override
    def _delete_param_index_param_field(
        self: _CyHIRAdapterHost, item: str
    ) -> tuple[str, str, str]:
        param, index_param, path = self._delete_param_index_field(item)
        return param, self._dynamic_index_param(index_param), path

    @override
    def _delete_param_field_index_field(
        self: _CyHIRAdapterHost, item: str
    ) -> tuple[str, str, str, str]:
        owner, rest = item.rsplit("[", 1)
        param, container_path = owner.split(".", 1)
        index, field_path = rest.split("].", 1)
        return param, container_path, index, field_path

    @override
    def _delete_param_field_index_field_for_effect(
        self: _CyHIRAdapterHost, item: str
    ) -> tuple[str, str, object, str]:
        param, container_path, index, field_path = self._delete_param_field_index_field(
            item
        )
        return param, container_path, self._compact_index_marker(index), field_path

    @override
    def _delete_param_field_index_param_field(
        self: _CyHIRAdapterHost, item: str
    ) -> tuple[str, str, str, str]:
        param, container_path, index_param, field_path = (
            self._delete_param_field_index_field(item)
        )
        return param, container_path, self._dynamic_index_param(index_param), field_path

    @override
    def _effect_index_marker(self: _CyHIRAdapterHost, index: object) -> object:
        if not isinstance(index, str):
            return index
        prefix = "param:"
        if index.startswith(prefix):
            if len(index) == len(prefix):
                raise ValueError(
                    "dynamic index-param shorthand must use [param:<name>]"
                )
            return Name(index[len(prefix) :])
        return index

    @override
    def _compact_index_marker(self: _CyHIRAdapterHost, index: object) -> object:
        marker = self._effect_index_marker(index)
        if not isinstance(marker, str):
            return marker
        text = marker.strip()
        if text and (text.isdecimal() or (text[0] == "-" and text[1:].isdecimal())):
            return int(text)
        return marker

    @override
    def _dynamic_index_param(self: _CyHIRAdapterHost, index: str) -> str:
        prefix = "param:"
        if not index.startswith(prefix) or len(index) == len(prefix):
            raise ValueError("dynamic index-param shorthand must use [param:<name>]")
        return index[len(prefix) :]

    @override
    def _adapt_return_field_writes(
        self: _CyHIRAdapterHost, node: object, private_name: str, public_name: str
    ) -> dict[str, object]:
        raw = optional_attribute(node, private_name, None)
        if raw is None:
            raw = optional_attribute(node, public_name, None)
        if raw is None:
            return {}
        if isinstance(raw, dict):
            raw = cast(dict[str, object], raw)
            return {
                str(field): self._adapt_return_field_spec(annotation)
                for field, annotation in raw.items()
            }
        writes: dict[str, object] = {}
        for item in metadata_sequence(raw, node):
            if isinstance(item, dict):
                item = cast(dict[str, object], item)
                field = item.get("field")
                annotation = item.get("annotation", item.get("type"))
                nested = (
                    item.get("fields")
                    or item.get("field_writes")
                    or item.get("return_field_writes")
                )
                if field is None:
                    raise UnsupportedHIRNode(node)
                if nested is not None:
                    spec: dict[str, object] = {
                        "fields": self._adapt_return_field_writes_from_raw(nested)
                    }
                    if annotation is not None:
                        spec["annotation"] = str(annotation)
                    writes[str(field)] = spec
                    continue
            else:
                field, annotation = metadata_tuple(item, 2, node)
            if field is None or annotation is None:
                raise UnsupportedHIRNode(node)
            writes[str(field)] = str(annotation)
        return writes

    @override
    def _adapt_return_field_writes_from_raw(
        self: _CyHIRAdapterHost, raw: object
    ) -> dict[str, object]:
        if isinstance(raw, dict):
            raw = cast(dict[str, object], raw)
            return {
                str(field): self._adapt_return_field_spec(annotation)
                for field, annotation in raw.items()
            }
        writes: dict[str, object] = {}
        for item in metadata_sequence(raw, raw):
            if isinstance(item, dict):
                item = cast(dict[str, object], item)
                field = item.get("field")
                annotation = item.get("annotation", item.get("type"))
                nested = (
                    item.get("fields")
                    or item.get("field_writes")
                    or item.get("return_field_writes")
                )
                if field is None:
                    raise UnsupportedHIRNode(item)
                if nested is not None:
                    spec: dict[str, object] = {
                        "fields": self._adapt_return_field_writes_from_raw(nested)
                    }
                    if annotation is not None:
                        spec["annotation"] = str(annotation)
                    writes[str(field)] = spec
                    continue
                if annotation is None:
                    raise UnsupportedHIRNode(item)
                writes[str(field)] = str(annotation)
                continue
            field, annotation = metadata_tuple(item, 2, item)
            writes[str(field)] = str(annotation)
        return writes
