"""CyHIRAdapter 的第 4 个有界职责分片。"""

from __future__ import annotations

__all__: list[str] = ["CyHIRAdapterPart04"]

from typeflow.adapters.hir import UnsupportedHIRNode
from typeflow.functions import EffectSet


def _optional_attribute(node: object, name: str) -> object | None:
    """读取外部 Cy HIR 动态元数据；缺失字段统一映射为 ``None``。"""

    # Cy HIR 元数据由语义阶段按兼容版本动态附加；仅在此 adapter 边界读取。
    try:
        return getattr(node, name)
    except AttributeError:
        return None


class CyHIRAdapterPart04:
    """保留原协作类方法契约的内部实现分片。"""

    def _adapt_declared_effects(self, node: object) -> EffectSet | None:
        raw = (
            _optional_attribute(node, "_typeflow_declared_effects")
            or _optional_attribute(node, "_typeflow_effects")
            or _optional_attribute(node, "declared_effects")
        )
        if raw is None:
            return None
        if isinstance(raw, EffectSet):
            return raw

        def values(name: str) -> frozenset[int]:
            if isinstance(raw, dict):
                source = raw.get(name, ())
            else:
                source = _optional_attribute(raw, name) or ()
            return frozenset(self._adapt_param_index(node, value) for value in source)

        if isinstance(raw, dict):
            raises_stop_iteration = bool(raw.get("raises_stop_iteration", False))
        else:
            raises_stop_iteration = bool(
                _optional_attribute(raw, "raises_stop_iteration")
            )
        return EffectSet(
            mutates_params=values("mutates_params"),
            escapes_params=values("escapes_params"),
            consumes_params=values("consumes_params"),
            deletes_params=values("deletes_params"),
            raises_stop_iteration=raises_stop_iteration,
        )

    def _adapt_generic_bindings(self, node: object) -> dict[str, str]:
        raw = _optional_attribute(node, "_typeflow_generic_bindings")
        if raw is None:
            raw = _optional_attribute(node, "generic_bindings")
        if raw is None:
            return {}
        items_method = _optional_attribute(raw, "items")
        if callable(items_method):
            items = items_method()
        else:
            items = raw
        bindings: dict[str, str] = {}
        for item in items:
            if isinstance(item, dict):
                name = item.get("name", item.get("param", item.get("type_param")))
                annotation = item.get("annotation", item.get("type"))
            else:
                name, annotation = item
            if name is None or annotation is None:
                raise UnsupportedHIRNode(node)
            bindings[str(name)] = self._adapt_type_name(annotation)
        return bindings

    def _adapt_return_param_field(self, node: object) -> tuple[int, str] | None:
        raw = _optional_attribute(
            node, "_typeflow_return_param_field"
        ) or _optional_attribute(node, "return_param_field")
        if raw is None:
            return None
        if isinstance(raw, str):
            param, field = self._delete_param_field(raw)
        elif isinstance(raw, dict):
            param = raw.get("param", raw.get("param_name"))
            field = raw.get("field")
        else:
            param, field = raw
        if param is None or field is None:
            raise UnsupportedHIRNode(node)
        return self._adapt_param_index(node, param), str(field)

    def _adapt_return_param_field_path(
        self, node: object
    ) -> tuple[int, tuple[str, ...]] | None:
        raw = _optional_attribute(node, "_typeflow_return_param_field_path")
        if raw is None:
            raw = _optional_attribute(node, "return_param_field_path")
        if raw is None:
            return None
        if isinstance(raw, str):
            param, path = self._delete_param_field(raw)
        elif isinstance(raw, dict):
            param = raw.get("param", raw.get("param_name"))
            path = raw.get(
                "path", raw.get("fields", raw.get("field_path", raw.get("field")))
            )
        else:
            param, path = raw
        if param is None or path is None:
            raise UnsupportedHIRNode(node)
        return self._adapt_param_index(node, param), self._adapt_field_path(path)

    def _adapt_field_path(self, value: object) -> tuple[str, ...]:
        if isinstance(value, str):
            return tuple(part for part in value.split(".") if part)
        return tuple(str(part) for part in value)

    def _adapt_return_param_field_index(
        self, node: object
    ) -> tuple[int, tuple[str, ...], object] | None:
        raw = _optional_attribute(node, "_typeflow_return_param_field_index")
        if raw is None:
            raw = _optional_attribute(node, "return_param_field_index")
        if raw is None:
            return None
        if isinstance(raw, str):
            param, path, index = self._delete_param_field_index(raw)
        elif isinstance(raw, dict):
            param = raw.get("param", raw.get("param_name"))
            path = raw.get(
                "path", raw.get("fields", raw.get("field_path", raw.get("field")))
            )
            index = raw.get("index")
        else:
            param, path, index = raw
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

    def _adapt_return_param_field_index_param(
        self, node: object
    ) -> tuple[int, tuple[str, ...], int] | None:
        raw = _optional_attribute(node, "_typeflow_return_param_field_index_param")
        if raw is None:
            raw = _optional_attribute(node, "return_param_field_index_param")
        if raw is None:
            return None
        if isinstance(raw, str):
            param, path, index_param = self._delete_param_field_index_param(raw)
        elif isinstance(raw, dict):
            param = raw.get("param", raw.get("param_name"))
            path = raw.get(
                "path", raw.get("fields", raw.get("field_path", raw.get("field")))
            )
            index_param = raw.get(
                "index_param",
                raw.get("index_param_name", raw.get("index_param_index")),
            )
        else:
            param, path, index_param = raw
        if param is None or path is None or index_param is None:
            raise UnsupportedHIRNode(node)
        return (
            self._adapt_param_index(node, param),
            self._adapt_field_path(path),
            self._adapt_param_index(node, index_param),
        )

    def _adapt_return_param_field_index_param_field(
        self,
        node: object,
    ) -> tuple[int, tuple[str, ...], int, tuple[str, ...]] | None:
        raw = _optional_attribute(
            node, "_typeflow_return_param_field_index_param_field"
        )
        if raw is None:
            raw = _optional_attribute(node, "return_param_field_index_param_field")
        if raw is None:
            return None
        if isinstance(raw, str):
            param, path, index_param, field_path = (
                self._delete_param_field_index_param_field(raw)
            )
        elif isinstance(raw, dict):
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
            param, path, index_param, field_path = raw
        if param is None or path is None or index_param is None or field_path is None:
            raise UnsupportedHIRNode(node)
        return (
            self._adapt_param_index(node, param),
            self._adapt_field_path(path),
            self._adapt_param_index(node, index_param),
            self._adapt_field_path(field_path),
        )

    def _adapt_return_param_field_index_field(
        self,
        node: object,
    ) -> tuple[int, tuple[str, ...], object, tuple[str, ...]] | None:
        raw = _optional_attribute(node, "_typeflow_return_param_field_index_field")
        if raw is None:
            raw = _optional_attribute(node, "return_param_field_index_field")
        if raw is None:
            return None
        if isinstance(raw, str):
            param, path, index, field_path = self._delete_param_field_index_field(raw)
        elif isinstance(raw, dict):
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
            param, path, index, field_path = raw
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

    def _adapt_return_param_contained_field(
        self, node: object
    ) -> tuple[int, str] | None:
        raw = _optional_attribute(node, "_typeflow_return_param_contained_field")
        if raw is None:
            raw = _optional_attribute(node, "return_param_contained_field")
        if raw is None:
            return None
        if isinstance(raw, str):
            param, field = self._delete_param_field(raw)
        elif isinstance(raw, dict):
            param = raw.get("param", raw.get("param_name"))
            field = raw.get("field")
        else:
            param, field = raw
        if param is None or field is None:
            raise UnsupportedHIRNode(node)
        return self._adapt_param_index(node, param), str(field)

    def _adapt_return_param(self, node: object) -> int | None:
        raw = _optional_attribute(node, "_typeflow_return_param")
        if raw is None:
            raw = _optional_attribute(node, "return_param")
        if raw is None:
            return None
        return self._adapt_param_index(node, raw)

    def _adapt_return_param_contained(self, node: object) -> int | None:
        raw = _optional_attribute(node, "_typeflow_return_param_contained")
        if raw is None:
            raw = _optional_attribute(node, "return_param_contained")
        if raw is None:
            return None
        return self._adapt_param_index(node, raw)

    def _adapt_return_param_index(self, node: object) -> tuple[int, object] | None:
        raw = _optional_attribute(node, "_typeflow_return_param_index")
        if raw is None:
            raw = _optional_attribute(node, "return_param_index")
        if raw is None:
            return None
        if isinstance(raw, str):
            param, index = self._delete_param_index(raw)
        elif isinstance(raw, dict):
            param = raw.get("param", raw.get("param_name"))
            index = raw.get("index")
        else:
            param, index = raw
        if param is None:
            raise UnsupportedHIRNode(node)
        marker = (
            self._compact_index_marker(index)
            if isinstance(raw, str)
            else self._effect_index_marker(index)
        )
        return self._adapt_param_index(node, param), marker

    def _adapt_return_param_index_param(self, node: object) -> tuple[int, int] | None:
        raw = _optional_attribute(node, "_typeflow_return_param_index_param")
        if raw is None:
            raw = _optional_attribute(node, "return_param_index_param")
        if raw is None:
            return None
        if isinstance(raw, str):
            param, index_param = self._delete_param_index_param(raw)
        elif isinstance(raw, dict):
            param = raw.get("param", raw.get("param_name"))
            index_param = raw.get(
                "index_param",
                raw.get("index_param_name", raw.get("index_param_index")),
            )
        else:
            param, index_param = raw
        if param is None or index_param is None:
            raise UnsupportedHIRNode(node)
        return self._adapt_param_index(node, param), self._adapt_param_index(
            node, index_param
        )
