"""Adapt Cy HIR parameter writes and return-index effects."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast, override

if TYPE_CHECKING:
    from typeflow.adapters.cy_hir_contract import (
        CyHIRAdapterContract as _CyHIRAdapterHost,
    )
else:
    _CyHIRAdapterHost = object
__all__: list[str] = ["CyHIRMutationEffectAdapter"]

from typeflow.adapters.hir import UnsupportedHIRNode
from typeflow.adapters.metadata import (
    metadata_sequence,
    metadata_tuple,
    optional_attribute,
)


# Statically inherit host contract only.
class CyHIRMutationEffectAdapter(  # pyright: ignore[reportImplicitAbstractClass]
    _CyHIRAdapterHost
):
    """Internal implementation slice preserving the original collaborator method contract."""

    @override
    def _adapt_return_param_index_param_field(
        self: _CyHIRAdapterHost, node: object
    ) -> tuple[int, int, tuple[str, ...]] | None:
        raw = optional_attribute(node, "_typeflow_return_param_index_param_field")
        if raw is None:
            raw = optional_attribute(node, "return_param_index_param_field")
        if raw is None:
            return None
        if isinstance(raw, str):
            param, index_param, path = self._delete_param_index_param_field(raw)
        elif isinstance(raw, dict):
            raw = cast(dict[str, object], raw)
            param = raw.get("param", raw.get("param_name"))
            index_param = raw.get(
                "index_param",
                raw.get("index_param_name", raw.get("index_param_index")),
            )
            path = raw.get(
                "path", raw.get("fields", raw.get("field_path", raw.get("field")))
            )
        else:
            param, index_param, path = metadata_tuple(raw, 3, node)
        if param is None or index_param is None or path is None:
            raise UnsupportedHIRNode(node)
        return (
            self._adapt_param_index(node, param),
            self._adapt_param_index(node, index_param),
            self._adapt_field_path(path),
        )

    @override
    def _adapt_return_param_index_field(
        self: _CyHIRAdapterHost, node: object
    ) -> tuple[int, object, tuple[str, ...]] | None:
        raw = optional_attribute(node, "_typeflow_return_param_index_field")
        if raw is None:
            raw = optional_attribute(node, "return_param_index_field")
        if raw is None:
            return None
        if isinstance(raw, str):
            param, index, path = self._delete_param_index_field(raw)
        elif isinstance(raw, dict):
            raw = cast(dict[str, object], raw)
            param = raw.get("param", raw.get("param_name"))
            index = raw.get("index")
            path = raw.get(
                "path", raw.get("fields", raw.get("field_path", raw.get("field")))
            )
        else:
            param, index, path = metadata_tuple(raw, 3, node)
        if param is None or path is None:
            raise UnsupportedHIRNode(node)
        marker = (
            self._compact_index_marker(index)
            if isinstance(raw, str)
            else self._effect_index_marker(index)
        )
        return (
            self._adapt_param_index(node, param),
            marker,
            self._adapt_field_path(path),
        )

    @override
    def _adapt_return_deref_param(self: _CyHIRAdapterHost, node: object) -> int | None:
        raw = optional_attribute(node, "_typeflow_return_deref_param")
        if raw is None:
            raw = optional_attribute(node, "return_deref_param")
        if raw is None:
            return None
        return self._adapt_param_index(node, raw)

    @override
    def _adapt_param_field_writes(
        self: _CyHIRAdapterHost,
        node: object,
        private_name: str,
        public_name: str,
    ) -> dict[tuple[int, str], str]:
        raw = optional_attribute(node, private_name)
        if raw is None:
            raw = optional_attribute(node, public_name)
        if raw is None:
            return {}
        if isinstance(raw, dict):
            raw = cast(dict[object, object], raw)
            items: list[object] = []
            for key, annotation in raw.items():
                if isinstance(key, tuple):
                    param, field = cast(tuple[object, object], key)
                else:
                    param, field = str(key).split(".", 1)
                items.append((param, field, annotation))
        else:
            items = list(metadata_sequence(raw, node))
        writes: dict[tuple[int, str], str] = {}
        for item in items:
            if isinstance(item, dict):
                item = cast(dict[str, object], item)
                param = item.get("param", item.get("param_name"))
                field = item.get("field")
                annotation = item.get("annotation", item.get("type"))
            else:
                param, field, annotation = metadata_tuple(item, 3, node)
            if param is None or field is None or annotation is None:
                raise UnsupportedHIRNode(node)
            writes[(self._adapt_param_index(node, param), str(field))] = str(annotation)
        return writes

    @override
    def _adapt_param_index_writes(
        self: _CyHIRAdapterHost,
        node: object,
        private_name: str,
        public_name: str,
    ) -> dict[tuple[int, object], str]:
        raw = optional_attribute(node, private_name)
        if raw is None:
            raw = optional_attribute(node, public_name)
        if raw is None:
            return {}
        if isinstance(raw, dict):
            raw = cast(dict[object, object], raw)
            items: list[object] = []
            for key, annotation in raw.items():
                if isinstance(key, tuple):
                    param, index = cast(tuple[object, object], key)
                else:
                    param, index = str(key).split("[", 1)
                    index = self._compact_index_marker(index.removesuffix("]"))
                items.append((param, index, annotation))
        else:
            items = list(metadata_sequence(raw, node))
        writes: dict[tuple[int, object], str] = {}
        for item in items:
            if isinstance(item, dict):
                item = cast(dict[str, object], item)
                param = item.get("param", item.get("param_name"))
                index = self._effect_index_marker(item.get("index"))
                annotation = item.get("annotation", item.get("type"))
            else:
                param, index, annotation = metadata_tuple(item, 3, node)
                index = self._effect_index_marker(index)
            if param is None or annotation is None:
                raise UnsupportedHIRNode(node)
            writes[(self._adapt_param_index(node, param), index)] = str(annotation)
        return writes

    @override
    def _adapt_param_field_index_writes(
        self: _CyHIRAdapterHost,
        node: object,
        private_name: str,
        public_name: str,
    ) -> dict[tuple[int, tuple[str, ...], object], str]:
        raw = optional_attribute(node, private_name)
        if raw is None:
            raw = optional_attribute(node, public_name)
        if raw is None:
            return {}
        if isinstance(raw, dict):
            raw = cast(dict[object, object], raw)
            items: list[object] = [
                (*self._delete_param_field_index_for_effect(str(key)), annotation)
                for key, annotation in raw.items()
            ]
        else:
            items = list(metadata_sequence(raw, node))
        writes: dict[tuple[int, tuple[str, ...], object], str] = {}
        for item in items:
            if isinstance(item, dict):
                item = cast(dict[str, object], item)
                param = item.get("param", item.get("param_name"))
                path = item.get(
                    "path",
                    item.get("fields", item.get("field_path", item.get("field"))),
                )
                index = self._effect_index_marker(item.get("index"))
                annotation = item.get("annotation", item.get("type"))
            else:
                param, path, index, annotation = metadata_tuple(item, 4, node)
                index = self._effect_index_marker(index)
            if param is None or path is None or annotation is None:
                raise UnsupportedHIRNode(node)
            writes[
                (
                    self._adapt_param_index(node, param),
                    self._adapt_field_path(path),
                    index,
                )
            ] = str(annotation)
        return writes

    @override
    def _adapt_param_index_field_writes(
        self: _CyHIRAdapterHost,
        node: object,
        private_name: str,
        public_name: str,
    ) -> dict[tuple[int, object, tuple[str, ...]], str]:
        raw = optional_attribute(node, private_name)
        if raw is None:
            raw = optional_attribute(node, public_name)
        if raw is None:
            return {}
        if isinstance(raw, dict):
            raw = cast(dict[object, object], raw)
            items: list[object] = [
                (*self._delete_param_index_field_for_effect(str(key)), annotation)
                for key, annotation in raw.items()
            ]
        else:
            items = list(metadata_sequence(raw, node))
        writes: dict[tuple[int, object, tuple[str, ...]], str] = {}
        for item in items:
            if isinstance(item, dict):
                item = cast(dict[str, object], item)
                param = item.get("param", item.get("param_name"))
                index = self._effect_index_marker(item.get("index"))
                path = item.get(
                    "path",
                    item.get("fields", item.get("field_path", item.get("field"))),
                )
                annotation = item.get("annotation", item.get("type"))
            else:
                param, index, path, annotation = metadata_tuple(item, 4, node)
                index = self._effect_index_marker(index)
            if param is None or path is None or annotation is None:
                raise UnsupportedHIRNode(node)
            writes[
                (
                    self._adapt_param_index(node, param),
                    index,
                    self._adapt_field_path(path),
                )
            ] = str(annotation)
        return writes

    @override
    def _adapt_param_field_index_field_writes(
        self: _CyHIRAdapterHost,
        node: object,
        private_name: str,
        public_name: str,
    ) -> dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], str]:
        raw = optional_attribute(node, private_name)
        if raw is None:
            raw = optional_attribute(node, public_name)
        if raw is None:
            return {}
        if isinstance(raw, dict):
            raw = cast(dict[object, object], raw)
            items: list[object] = [
                (*self._delete_param_field_index_field_for_effect(str(key)), annotation)
                for key, annotation in raw.items()
            ]
        else:
            items = list(metadata_sequence(raw, node))
        writes: dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], str] = {}
        for item in items:
            if isinstance(item, dict):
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
                annotation = item.get("annotation", item.get("type"))
            else:
                param, container_path, index, field_path, annotation = metadata_tuple(
                    item, 5, node
                )
                index = self._effect_index_marker(index)
            if (
                param is None
                or container_path is None
                or field_path is None
                or annotation is None
            ):
                raise UnsupportedHIRNode(node)
            writes[
                (
                    self._adapt_param_index(node, param),
                    self._adapt_field_path(container_path),
                    index,
                    self._adapt_field_path(field_path),
                )
            ] = str(annotation)
        return writes

    @override
    def _adapt_param_deletes(self: _CyHIRAdapterHost, node: object) -> frozenset[int]:
        raw = optional_attribute(node, "_typeflow_maybe_param_deletes")
        if raw is None:
            raw = optional_attribute(node, "maybe_param_deletes")
        if raw is None:
            return frozenset()
        return frozenset(
            self._adapt_param_index(node, item) for item in metadata_sequence(raw, node)
        )

    @override
    def _adapt_param_field_deletes(
        self: _CyHIRAdapterHost,
        node: object,
        *,
        maybe: bool = False,
    ) -> frozenset[tuple[int, tuple[str, ...]]]:
        raw = optional_attribute(
            node,
            "_typeflow_maybe_param_field_deletes"
            if maybe
            else "_typeflow_param_field_deletes",
        )
        if raw is None:
            raw = optional_attribute(
                node,
                "maybe_param_field_deletes" if maybe else "param_field_deletes",
            )
        if raw is None:
            return frozenset()
        deletes: set[tuple[int, tuple[str, ...]]] = set()
        for item in self._delete_items(raw):
            if isinstance(item, str):
                param, path = self._delete_param_field(item)
            elif isinstance(item, dict):
                item = cast(dict[str, object], item)
                param = item.get("param", item.get("param_name"))
                path = item.get(
                    "path",
                    item.get("fields", item.get("field_path", item.get("field"))),
                )
            else:
                param, path = metadata_tuple(item, 2, node)
            if param is None or path is None:
                raise UnsupportedHIRNode(node)
            deletes.add(
                (self._adapt_param_index(node, param), self._adapt_field_path(path))
            )
        return frozenset(deletes)
