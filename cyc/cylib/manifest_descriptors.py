"""Leaf ABI, dynamic-interface, and `.cyi` span descriptors for `.cylib` manifests."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from cyc.cylib.json_codec import JsonObject
from cyc.hir.source_location import SourcePosition, SourceSpan

__all__: list[str] = [
    "CyiSpan",
    "DynamicInterface",
    "DynamicInterfaceKind",
    "InterfaceAbiModuleEntry",
    "LineSpan",
    "Linkage",
    "TypeDescriptor",
]


class Linkage(StrEnum):
    """Machine-code linkage mode of a `.cylib`."""

    STATIC = "static"
    DYNAMIC = "dynamic"


class DynamicInterfaceKind(StrEnum):
    """How a dynamic entrypoint was produced."""

    DIRECT = "direct"
    SPECIALIZED = "specialized"
    WITNESS_GENERIC = "witness_generic"


@dataclass(frozen=True, slots=True)
class CyiSpan:
    """1-based line and 0-based column range of a declaration in `.cyi`."""

    start_line: int
    start_column: int
    end_line: int
    end_column: int
    name_line: int
    name_column: int
    name_end_column: int

    def to_source_span(self) -> SourceSpan:
        """Convert the declaration extent into an HIR ``SourceSpan``."""

        return SourceSpan(
            start=SourcePosition(line=self.start_line, column=self.start_column),
            end=SourcePosition(line=self.end_line, column=self.end_column),
        )

    def to_name_span(self) -> SourceSpan:
        """Convert the declaration identifier extent into an HIR ``SourceSpan``."""

        return SourceSpan(
            start=SourcePosition(line=self.name_line, column=self.name_column),
            end=SourcePosition(line=self.name_line, column=self.name_end_column),
        )

    def to_json(self) -> dict[str, object]:
        """Encode as a JSON-compatible mapping."""

        return {
            "start_line": self.start_line,
            "start_column": self.start_column,
            "end_line": self.end_line,
            "end_column": self.end_column,
            "name_line": self.name_line,
            "name_column": self.name_column,
            "name_end_column": self.name_end_column,
        }

    @classmethod
    def from_json(cls, data: JsonObject) -> CyiSpan:
        """Decode from a validated JSON object."""

        return cls(
            start_line=data.integer("start_line"),
            start_column=data.integer("start_column"),
            end_line=data.integer("end_line"),
            end_column=data.integer("end_column"),
            name_line=data.integer("name_line"),
            name_column=data.integer("name_column"),
            name_end_column=data.integer("name_end_column"),
        )


@dataclass(frozen=True, slots=True)
class LineSpan:
    """1-based half-open line range ``[start, end)`` in the original source."""

    start: int
    end: int

    def to_json(self) -> dict[str, object]:
        """Encode as a JSON-compatible mapping."""

        return {"start": self.start, "end": self.end}

    @classmethod
    def from_json(cls, data: JsonObject) -> LineSpan:
        """Decode from a validated JSON object."""

        return cls(start=data.integer("start"), end=data.integer("end"))


@dataclass(frozen=True, slots=True)
class InterfaceAbiModuleEntry:
    """Summary of one ``InterfaceAbiModuleManifest`` carried by the payload ABI IR."""

    symbol: str
    module_component: str
    abi_version: int
    module_hash: int
    vref_count: int
    static_count: int
    constructor_count: int

    def to_json(self) -> dict[str, object]:
        """Encode as a JSON-compatible mapping."""

        return {
            "symbol": self.symbol,
            "module_component": self.module_component,
            "abi_version": self.abi_version,
            "module_hash": self.module_hash,
            "vref_count": self.vref_count,
            "static_count": self.static_count,
            "constructor_count": self.constructor_count,
        }

    @classmethod
    def from_json(cls, data: JsonObject) -> InterfaceAbiModuleEntry:
        """Decode from a validated JSON object."""

        return cls(
            symbol=data.text("symbol"),
            module_component=data.text("module_component"),
            abi_version=data.integer("abi_version"),
            module_hash=data.integer("module_hash"),
            vref_count=data.integer("vref_count"),
            static_count=data.integer("static_count"),
            constructor_count=data.integer("constructor_count"),
        )


@dataclass(frozen=True, slots=True)
class TypeDescriptor:
    """Runtime type descriptor (value witness) used by dynamic entrypoints.

    The descriptor captures everything a dynamic body needs to handle an
    unknown ``T``: storage size and alignment, the copy/drop witnesses, and the
    protocol witness tables required by constraints.
    """

    name: str
    size: int
    align: int
    copy_fn: str | None = None
    drop_fn: str | None = None
    protocols: tuple[str, ...] = ()

    def key(self) -> str:
        """Return a canonical identity string used in cache keys."""

        protocols = ",".join(sorted(self.protocols))
        return (
            f"{self.name}/s{self.size}/a{self.align}/c{self.copy_fn or '-'}"
            f"/d{self.drop_fn or '-'}/p{protocols}"
        )

    def to_json(self) -> dict[str, object]:
        """Encode as a JSON-compatible mapping."""

        return {
            "name": self.name,
            "size": self.size,
            "align": self.align,
            "copy_fn": self.copy_fn,
            "drop_fn": self.drop_fn,
            "protocols": list(self.protocols),
        }

    @classmethod
    def from_json(cls, data: JsonObject) -> TypeDescriptor:
        """Decode from a validated JSON object."""

        return cls(
            name=data.text("name"),
            size=data.integer("size"),
            align=data.integer("align"),
            copy_fn=data.optional_text("copy_fn"),
            drop_fn=data.optional_text("drop_fn"),
            protocols=data.texts("protocols"),
        )


@dataclass(frozen=True, slots=True)
class DynamicInterface:
    """A dynamic entrypoint produced from a provider `.cylib`.

    Attributes:
        key: Stable cache key (template name plus type descriptor keys).
        template: Qualified name of the provider callable.
        symbol: Exported native symbol implementing the entrypoint.
        provider_module: Provider module name.
        provider_fingerprint: Fingerprint of the provider `.cylib`.
    """

    key: str
    template: str
    symbol: str
    kind: DynamicInterfaceKind
    provider_module: str
    provider_fingerprint: str
    type_arguments: tuple[TypeDescriptor, ...] = ()

    def to_json(self) -> dict[str, object]:
        """Encode as a JSON-compatible mapping."""

        return {
            "key": self.key,
            "template": self.template,
            "symbol": self.symbol,
            "kind": self.kind.value,
            "provider_module": self.provider_module,
            "provider_fingerprint": self.provider_fingerprint,
            "type_arguments": [item.to_json() for item in self.type_arguments],
        }

    @classmethod
    def from_json(cls, data: JsonObject) -> DynamicInterface:
        """Decode from a validated JSON object."""

        return cls(
            key=data.text("key"),
            template=data.text("template"),
            symbol=data.text("symbol"),
            kind=DynamicInterfaceKind(data.text("kind")),
            provider_module=data.text("provider_module"),
            provider_fingerprint=data.text("provider_fingerprint"),
            type_arguments=tuple(
                TypeDescriptor.from_json(item) for item in data.objects("type_arguments")
            ),
        )
