"""Strict JSON helpers used by the `.cylib` manifest schema codecs."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import cast

from cyc.cylib.errors import CylibFormatError

__all__: list[str] = ["JsonObject", "dump_canonical_json", "load_json_object"]


class JsonObject:
    """Typed, fail-closed view over one decoded JSON object.

    Every accessor validates the runtime type so that a corrupted or
    hand-edited manifest is rejected instead of silently producing wrong ABI
    data.
    """

    _values: Mapping[str, object]
    _context: str

    def __init__(self, values: Mapping[str, object], *, context: str) -> None:
        self._values = values
        self._context = context

    def field_names(self) -> tuple[str, ...]:
        """Return the object's keys in sorted order."""

        return tuple(sorted(self._values))

    def _raw(self, key: str) -> object:
        if key not in self._values:
            raise CylibFormatError(f"{self._context}: missing field {key!r}")
        return self._values[key]

    def text(self, key: str) -> str:
        """Return a required string field."""

        value = self._raw(key)
        if not isinstance(value, str):
            raise CylibFormatError(f"{self._context}.{key}: expected string")
        return value

    def optional_text(self, key: str) -> str | None:
        """Return an optional string field (``null`` allowed)."""

        value = self._raw(key)
        if value is None or isinstance(value, str):
            return value
        raise CylibFormatError(f"{self._context}.{key}: expected string or null")

    def integer(self, key: str) -> int:
        """Return a required integer field."""

        value = self._raw(key)
        if isinstance(value, bool) or not isinstance(value, int):
            raise CylibFormatError(f"{self._context}.{key}: expected integer")
        return value

    def flag(self, key: str) -> bool:
        """Return a required boolean field."""

        value = self._raw(key)
        if not isinstance(value, bool):
            raise CylibFormatError(f"{self._context}.{key}: expected boolean")
        return value

    def optional_flag(self, key: str, default: bool = False) -> bool:
        """Return an optional boolean field, defaulting when absent."""

        if key not in self._values:
            return default
        value = self._values[key]
        if not isinstance(value, bool):
            raise CylibFormatError(f"{self._context}.{key}: expected boolean")
        return value

    def texts(self, key: str) -> tuple[str, ...]:
        """Return a required list of strings."""

        items = self._list(key)
        result: list[str] = []
        for item in items:
            if not isinstance(item, str):
                raise CylibFormatError(f"{self._context}.{key}: expected list of strings")
            result.append(item)
        return tuple(result)

    def objects(self, key: str) -> tuple[JsonObject, ...]:
        """Return a required list of JSON objects."""

        result: list[JsonObject] = []
        for index, item in enumerate(self._list(key)):
            result.append(_as_object(item, context=f"{self._context}.{key}[{index}]"))
        return tuple(result)

    def child(self, key: str) -> JsonObject:
        """Return a required nested object."""

        return _as_object(self._raw(key), context=f"{self._context}.{key}")

    def optional_child(self, key: str) -> JsonObject | None:
        """Return an optional nested object (``null`` allowed)."""

        value = self._raw(key)
        if value is None:
            return None
        return _as_object(value, context=f"{self._context}.{key}")

    def _list(self, key: str) -> list[object]:
        value = self._raw(key)
        if not isinstance(value, list):
            raise CylibFormatError(f"{self._context}.{key}: expected list")
        return list(value)  # pyright: ignore[reportUnknownArgumentType]  # Validated per item.


def load_json_object(payload: bytes, *, context: str) -> JsonObject:
    """Decode UTF-8 JSON bytes that must contain a single object."""

    try:
        decoded = cast(object, json.loads(payload.decode("utf-8")))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise CylibFormatError(f"{context}: invalid JSON payload") from error
    return _as_object(decoded, context=context)


def dump_canonical_json(value: Mapping[str, object]) -> bytes:
    """Encode a mapping as canonical UTF-8 JSON (sorted keys, no whitespace)."""

    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def _as_object(value: object, *, context: str) -> JsonObject:
    if not isinstance(value, dict):
        raise CylibFormatError(f"{context}: expected JSON object")
    entries: dict[str, object] = {}
    # JSON boundary: keys and values are validated individually below.
    for key, item in value.items():  # pyright: ignore[reportUnknownVariableType]
        if not isinstance(key, str):
            raise CylibFormatError(f"{context}: object keys must be strings")
        entries[key] = item
    return JsonObject(entries, context=context)
