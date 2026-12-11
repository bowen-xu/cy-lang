"""Adapt Cy HIR declaration effects and return-value origin paths."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast, override

if TYPE_CHECKING:
    from typeflow.adapters.cy_hir_contract import (
        CyHIRAdapterContract as _CyHIRAdapterHost,
    )
else:
    _CyHIRAdapterHost = object
__all__: list[str] = ["CyHIRReturnEffectAdapter"]

from typeflow.adapters.hir import UnsupportedHIRNode
from typeflow.adapters.metadata import (
    metadata_sequence,
    metadata_tuple,
    optional_attribute,
)
from typeflow.functions import EffectSet


# Statically inherit host contract only.
class CyHIRReturnEffectAdapter(  # pyright: ignore[reportImplicitAbstractClass]
    _CyHIRAdapterHost
):
    """Internal implementation slice preserving the original collaborator method contract."""

    @override
    def _adapt_declared_effects(
        self: _CyHIRAdapterHost, node: object
    ) -> EffectSet | None:
        raw = (
            optional_attribute(node, "_typeflow_declared_effects")
            or optional_attribute(node, "_typeflow_effects")
            or optional_attribute(node, "declared_effects")
        )
        if raw is None:
            return None
        if isinstance(raw, EffectSet):
            return raw

        def values(name: str) -> frozenset[int]:
            if isinstance(raw, dict):
                source = cast(dict[str, object], raw).get(name, ())
            else:
                source = optional_attribute(raw, name) or ()
            return frozenset(
                self._adapt_param_index(node, value)
                for value in metadata_sequence(source, node)
            )

        if isinstance(raw, dict):
            raw = cast(dict[str, object], raw)
            raises_stop_iteration = bool(raw.get("raises_stop_iteration", False))
        else:
            raises_stop_iteration = bool(
                optional_attribute(raw, "raises_stop_iteration")
            )
        return EffectSet(
            mutates_params=values("mutates_params"),
            escapes_params=values("escapes_params"),
            consumes_params=values("consumes_params"),
            deletes_params=values("deletes_params"),
            raises_stop_iteration=raises_stop_iteration,
        )

    @override
    def _adapt_generic_bindings(
        self: _CyHIRAdapterHost, node: object
    ) -> dict[str, str]:
        raw = optional_attribute(node, "_typeflow_generic_bindings")
        if raw is None:
            raw = optional_attribute(node, "generic_bindings")
        if raw is None:
            return {}
        items_method = optional_attribute(raw, "items")
        if callable(items_method):
            items = metadata_sequence(items_method(), node)
        else:
            items = metadata_sequence(raw, node)
        bindings: dict[str, str] = {}
        for item in items:
            if isinstance(item, dict):
                item = cast(dict[str, object], item)
                name = item.get("name", item.get("param", item.get("type_param")))
                annotation = item.get("annotation", item.get("type"))
            else:
                name, annotation = metadata_tuple(item, 2, node)
            if name is None or annotation is None:
                raise UnsupportedHIRNode(node)
            bindings[str(name)] = self._adapt_type_name(annotation)
        return bindings

    @override
    def _adapt_return_param_field(
        self: _CyHIRAdapterHost, node: object
    ) -> tuple[int, str] | None:
        raw = optional_attribute(
            node, "_typeflow_return_param_field"
        ) or optional_attribute(node, "return_param_field")
        if raw is None:
            return None
        if isinstance(raw, str):
            param, field = self._delete_param_field(raw)
        elif isinstance(raw, dict):
            raw = cast(dict[str, object], raw)
            param = raw.get("param", raw.get("param_name"))
            field = raw.get("field")
        else:
            param, field = metadata_tuple(raw, 2, node)
        if param is None or field is None:
            raise UnsupportedHIRNode(node)
        return self._adapt_param_index(node, param), str(field)

    @override
    def _adapt_return_param_field_path(
        self: _CyHIRAdapterHost, node: object
    ) -> tuple[int, tuple[str, ...]] | None:
        raw = optional_attribute(node, "_typeflow_return_param_field_path")
        if raw is None:
            raw = optional_attribute(node, "return_param_field_path")
        if raw is None:
            return None
        if isinstance(raw, str):
            param, path = self._delete_param_field(raw)
        elif isinstance(raw, dict):
            raw = cast(dict[str, object], raw)
            param = raw.get("param", raw.get("param_name"))
            path = raw.get(
                "path", raw.get("fields", raw.get("field_path", raw.get("field")))
            )
        else:
            param, path = metadata_tuple(raw, 2, node)
        if param is None or path is None:
            raise UnsupportedHIRNode(node)
        return self._adapt_param_index(node, param), self._adapt_field_path(path)

    @override
    def _adapt_field_path(self: _CyHIRAdapterHost, value: object) -> tuple[str, ...]:
        if isinstance(value, str):
            return tuple(part for part in value.split(".") if part)
        return tuple(str(part) for part in metadata_sequence(value, value))

    @override
    def _adapt_return_param_field_index(
        self: _CyHIRAdapterHost, node: object
    ) -> tuple[int, tuple[str, ...], object] | None:
        raw = optional_attribute(node, "_typeflow_return_param_field_index")
        if raw is None:
            raw = optional_attribute(node, "return_param_field_index")
        if raw is None:
            return None
        if isinstance(raw, str):
            param, path, index = self._delete_param_field_index(raw)
        elif isinstance(raw, dict):
            raw = cast(dict[str, object], raw)
            param = raw.get("param", raw.get("param_name"))
            path = raw.get(
                "path", raw.get("fields", raw.get("field_path", raw.get("field")))
            )
            index = raw.get("index")
        else:
            param, path, index = metadata_tuple(raw, 3, node)
        if param is None or path is None:
            raise UnsupportedHIRNode(node)
        marker = (
            self._compact_index_marker(index)
            if isinstance(raw, str)
            else self._effect_index_marker(index)
        )
        return (
            self._adapt_param_index(node, param),
            self._adapt_field_path(path),
            marker,
        )

    @override
    def _adapt_return_param_field_index_param(
        self: _CyHIRAdapterHost, node: object
    ) -> tuple[int, tuple[str, ...], int] | None:
        raw = optional_attribute(node, "_typeflow_return_param_field_index_param")
        if raw is None:
            raw = optional_attribute(node, "return_param_field_index_param")
        if raw is None:
            return None
        if isinstance(raw, str):
            param, path, index_param = self._delete_param_field_index_param(raw)
        elif isinstance(raw, dict):
            raw = cast(dict[str, object], raw)
            param = raw.get("param", raw.get("param_name"))
            path = raw.get(
                "path", raw.get("fields", raw.get("field_path", raw.get("field")))
            )
            index_param = raw.get(
                "index_param",
                raw.get("index_param_name", raw.get("index_param_index")),
            )
        else:
            param, path, index_param = metadata_tuple(raw, 3, node)
        if param is None or path is None or index_param is None:
            raise UnsupportedHIRNode(node)
        return (
            self._adapt_param_index(node, param),
            self._adapt_field_path(path),
            self._adapt_param_index(node, index_param),
        )

    @override
    def _adapt_return_param_field_index_param_field(
        self: _CyHIRAdapterHost,
        node: object,
    ) -> tuple[int, tuple[str, ...], int, tuple[str, ...]] | None:
        raw = optional_attribute(node, "_typeflow_return_param_field_index_param_field")
        if raw is None:
            raw = optional_attribute(node, "return_param_field_index_param_field")
        if raw is None:
            return None
        if isinstance(raw, str):
            param, path, index_param, field_path = (
                self._delete_param_field_index_param_field(raw)
            )
        elif isinstance(raw, dict):
            raw = cast(dict[str, object], raw)
            param = raw.get("param", raw.get("param_name"))
            path = raw.get(
                "path", raw.get("fields", raw.get("field_path", raw.get("field")))
            )
            index_param = raw.get(
                "index_param",
                raw.get("index_param_name", raw.get("index_param_index")),
            )
            field_path = raw.get(
                "result_path",
                raw.get(
                    "result_fields",
                    raw.get("result_field_path", raw.get("result_field")),
                ),
            )
        else:
            param, path, index_param, field_path = metadata_tuple(raw, 4, node)
        if param is None or path is None or index_param is None or field_path is None:
            raise UnsupportedHIRNode(node)
        return (
            self._adapt_param_index(node, param),
            self._adapt_field_path(path),
            self._adapt_param_index(node, index_param),
            self._adapt_field_path(field_path),
        )

    @override
    def _adapt_return_param_field_index_field(
        self: _CyHIRAdapterHost,
        node: object,
    ) -> tuple[int, tuple[str, ...], object, tuple[str, ...]] | None:
        raw = optional_attribute(node, "_typeflow_return_param_field_index_field")
        if raw is None:
            raw = optional_attribute(node, "return_param_field_index_field")
        if raw is None:
            return None
        if isinstance(raw, str):
            param, path, index, field_path = self._delete_param_field_index_field(raw)
        elif isinstance(raw, dict):
            raw = cast(dict[str, object], raw)
            param = raw.get("param", raw.get("param_name"))
            path = raw.get(
                "path", raw.get("fields", raw.get("field_path", raw.get("field")))
            )
            index = raw.get("index")
            field_path = raw.get(
                "result_path",
                raw.get(
                    "result_fields",
                    raw.get("result_field_path", raw.get("result_field")),
                ),
            )
        else:
            param, path, index, field_path = metadata_tuple(raw, 4, node)
        if param is None or path is None or field_path is None:
            raise UnsupportedHIRNode(node)
        return (
            self._adapt_param_index(node, param),
            self._adapt_field_path(path),
            (
                self._compact_index_marker(index)
                if isinstance(raw, str)
                else self._effect_index_marker(index)
            ),
            self._adapt_field_path(field_path),
        )

    @override
    def _adapt_return_param_contained_field(
        self: _CyHIRAdapterHost, node: object
    ) -> tuple[int, str] | None:
        raw = optional_attribute(node, "_typeflow_return_param_contained_field")
        if raw is None:
            raw = optional_attribute(node, "return_param_contained_field")
        if raw is None:
            return None
        if isinstance(raw, str):
            param, field = self._delete_param_field(raw)
        elif isinstance(raw, dict):
            raw = cast(dict[str, object], raw)
            param = raw.get("param", raw.get("param_name"))
            field = raw.get("field")
        else:
            param, field = metadata_tuple(raw, 2, node)
        if param is None or field is None:
            raise UnsupportedHIRNode(node)
        return self._adapt_param_index(node, param), str(field)

    @override
    def _adapt_return_param(self: _CyHIRAdapterHost, node: object) -> int | None:
        raw = optional_attribute(node, "_typeflow_return_param")
        if raw is None:
            raw = optional_attribute(node, "return_param")
        if raw is None:
            return None
        return self._adapt_param_index(node, raw)

    @override
    def _adapt_return_param_contained(
        self: _CyHIRAdapterHost, node: object
    ) -> int | None:
        raw = optional_attribute(node, "_typeflow_return_param_contained")
        if raw is None:
            raw = optional_attribute(node, "return_param_contained")
        if raw is None:
            return None
        return self._adapt_param_index(node, raw)

    @override
    def _adapt_return_param_index(
        self: _CyHIRAdapterHost, node: object
    ) -> tuple[int, object] | None:
        raw = optional_attribute(node, "_typeflow_return_param_index")
        if raw is None:
            raw = optional_attribute(node, "return_param_index")
        if raw is None:
            return None
        if isinstance(raw, str):
            param, index = self._delete_param_index(raw)
        elif isinstance(raw, dict):
            raw = cast(dict[str, object], raw)
            param = raw.get("param", raw.get("param_name"))
            index = raw.get("index")
        else:
            param, index = metadata_tuple(raw, 2, node)
        if param is None:
            raise UnsupportedHIRNode(node)
        marker = (
            self._compact_index_marker(index)
            if isinstance(raw, str)
            else self._effect_index_marker(index)
        )
        return self._adapt_param_index(node, param), marker

    @override
    def _adapt_return_param_index_param(
        self: _CyHIRAdapterHost, node: object
    ) -> tuple[int, int] | None:
        raw = optional_attribute(node, "_typeflow_return_param_index_param")
        if raw is None:
            raw = optional_attribute(node, "return_param_index_param")
        if raw is None:
            return None
        if isinstance(raw, str):
            param, index_param = self._delete_param_index_param(raw)
        elif isinstance(raw, dict):
            raw = cast(dict[str, object], raw)
            param = raw.get("param", raw.get("param_name"))
            index_param = raw.get(
                "index_param",
                raw.get("index_param_name", raw.get("index_param_index")),
            )
        else:
            param, index_param = metadata_tuple(raw, 2, node)
        if param is None or index_param is None:
            raise UnsupportedHIRNode(node)
        return self._adapt_param_index(node, param), self._adapt_param_index(
            node, index_param
        )
