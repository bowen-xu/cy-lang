"""Authoritative `.cylib` manifest schema.

The manifest is the only interface description an importer trusts: class
layouts, function signatures, exception effects, provider truncation flags,
`.cyi` line mappings, and solidified dynamic interfaces all come from here (and
from the fingerprinted payload sections next to it), never from `.cyi` text.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace

from cyc.cylib.json_codec import JsonObject, dump_canonical_json, load_json_object
from cyc.cylib.manifest_descriptors import (
    CyiSpan,
    DynamicInterface,
    DynamicInterfaceKind,
    InterfaceAbiModuleEntry,
    LineSpan,
    Linkage,
    TypeDescriptor,
)
from cyc.hir.source_location import SourceSpan

__all__: list[str] = [
    "ClassSignature",
    "CyiSpan",
    "CylibManifest",
    "DynamicInterface",
    "DynamicInterfaceKind",
    "ExceptionEffect",
    "FieldLayout",
    "FunctionSignature",
    "GlobalSignature",
    "InterfaceAbiModuleEntry",
    "LineSpan",
    "Linkage",
    "ParamSignature",
    "TypeDescriptor",
]


@dataclass(frozen=True, slots=True)
class ExceptionEffect:
    """Conservative exception effect summary of a callable's body."""

    may_unwind: bool
    thrown_types: tuple[str, ...] = ()
    includes_unknown: bool = False
    dynamic_call_boundary: bool = False

    def to_json(self) -> dict[str, object]:
        """Encode as a JSON-compatible mapping."""

        return {
            "may_unwind": self.may_unwind,
            "thrown_types": list(self.thrown_types),
            "includes_unknown": self.includes_unknown,
            "dynamic_call_boundary": self.dynamic_call_boundary,
        }

    @classmethod
    def from_json(cls, data: JsonObject) -> ExceptionEffect:
        """Decode from a validated JSON object."""

        return cls(
            may_unwind=data.flag("may_unwind"),
            thrown_types=data.texts("thrown_types"),
            includes_unknown=data.flag("includes_unknown"),
            dynamic_call_boundary=data.flag("dynamic_call_boundary"),
        )


@dataclass(frozen=True, slots=True)
class ParamSignature:
    """One declared parameter, using the author's surface type syntax."""

    name: str
    annotation: str | None
    default: str | None = None
    kind: str = "positional"
    literal_list_only: bool = False

    def to_json(self) -> dict[str, object]:
        """Encode as a JSON-compatible mapping."""

        payload: dict[str, object] = {
            "name": self.name,
            "annotation": self.annotation,
            "default": self.default,
            "kind": self.kind,
        }
        if self.literal_list_only:
            payload["literal_list_only"] = True
        return payload

    @classmethod
    def from_json(cls, data: JsonObject) -> ParamSignature:
        """Decode from a validated JSON object."""

        return cls(
            name=data.text("name"),
            annotation=data.optional_text("annotation"),
            default=data.optional_text("default"),
            kind=data.text("kind"),
            literal_list_only=data.optional_flag("literal_list_only", False),
        )

    def render(self) -> str:
        """Render the parameter as it appears in a signature."""

        prefix = "*" if self.kind == "args" else "**" if self.kind == "kwargs" else ""
        text = f"{prefix}{self.name}"
        annotation = self.annotation
        if (
            self.literal_list_only
            and annotation is not None
            and annotation.startswith("list[")
            and annotation.endswith("]")
        ):
            annotation = f"ilist[{annotation[len('list[') :]}"
        if annotation is not None:
            text += f": {annotation}"
        if self.default is not None:
            text += f" = {self.default}"
        return text


@dataclass(frozen=True, slots=True)
class FunctionSignature:
    """Authoritative signature of a module function or class method.

    Attributes:
        name: Source name of the callable.
        qualified_name: ``Class.method`` for methods, the plain name otherwise.
        symbol: Native symbol exported by the binary payload, or ``None`` when
            the callable only exists as a template (generic or specialized).
        is_interface: Whether the provider sealed the body with ``@interface``.
        is_template: Whether importers must instantiate it from the template.
    """

    name: str
    qualified_name: str
    symbol: str | None
    params: tuple[ParamSignature, ...]
    return_type: str | None
    generic_params: tuple[str, ...] = ()
    decorators: tuple[str, ...] = ()
    is_interface: bool = False
    is_template: bool = False
    exception_effect: ExceptionEffect = ExceptionEffect(may_unwind=True, includes_unknown=True)
    doc: str | None = None
    source_span: LineSpan | None = None

    def render_header(self) -> str:
        """Render ``def name[T](params) -> ret`` without the trailing colon."""

        generics = f"[{', '.join(self.generic_params)}]" if self.generic_params else ""
        params = ", ".join(param.render() for param in self.params)
        header = f"def {self.name}{generics}({params})"
        if self.return_type is not None:
            header += f" -> {self.return_type}"
        return header

    def to_json(self) -> dict[str, object]:
        """Encode as a JSON-compatible mapping."""

        return {
            "name": self.name,
            "qualified_name": self.qualified_name,
            "symbol": self.symbol,
            "params": [param.to_json() for param in self.params],
            "return_type": self.return_type,
            "generic_params": list(self.generic_params),
            "decorators": list(self.decorators),
            "is_interface": self.is_interface,
            "is_template": self.is_template,
            "exception_effect": self.exception_effect.to_json(),
            "doc": self.doc,
            "source_span": self.source_span.to_json() if self.source_span else None,
        }

    @classmethod
    def from_json(cls, data: JsonObject) -> FunctionSignature:
        """Decode from a validated JSON object."""

        span = data.optional_child("source_span")
        return cls(
            name=data.text("name"),
            qualified_name=data.text("qualified_name"),
            symbol=data.optional_text("symbol"),
            params=tuple(ParamSignature.from_json(item) for item in data.objects("params")),
            return_type=data.optional_text("return_type"),
            generic_params=data.texts("generic_params"),
            decorators=data.texts("decorators"),
            is_interface=data.flag("is_interface"),
            is_template=data.flag("is_template"),
            exception_effect=ExceptionEffect.from_json(data.child("exception_effect")),
            doc=data.optional_text("doc"),
            source_span=LineSpan.from_json(span) if span else None,
        )


@dataclass(frozen=True, slots=True)
class FieldLayout:
    """One directly declared field and its position in the declaring class."""

    name: str
    annotation: str | None
    index: int

    def to_json(self) -> dict[str, object]:
        """Encode as a JSON-compatible mapping."""

        return {"name": self.name, "annotation": self.annotation, "index": self.index}

    @classmethod
    def from_json(cls, data: JsonObject) -> FieldLayout:
        """Decode from a validated JSON object."""

        return cls(
            name=data.text("name"),
            annotation=data.optional_text("annotation"),
            index=data.integer("index"),
        )


@dataclass(frozen=True, slots=True)
class ClassSignature:
    """Authoritative class surface: fields, full layout order, and methods.

    ``layout`` lists every storage field (inherited first) in the order the
    compiler lays them out; importers compare it against the template layout.
    """

    name: str
    generic_params: tuple[str, ...]
    bases: tuple[str, ...]
    fields: tuple[FieldLayout, ...]
    layout: tuple[str, ...]
    methods: tuple[FunctionSignature, ...]
    doc: str | None = None
    source_span: LineSpan | None = None

    def to_json(self) -> dict[str, object]:
        """Encode as a JSON-compatible mapping."""

        return {
            "name": self.name,
            "generic_params": list(self.generic_params),
            "bases": list(self.bases),
            "fields": [item.to_json() for item in self.fields],
            "layout": list(self.layout),
            "methods": [item.to_json() for item in self.methods],
            "doc": self.doc,
            "source_span": self.source_span.to_json() if self.source_span else None,
        }

    @classmethod
    def from_json(cls, data: JsonObject) -> ClassSignature:
        """Decode from a validated JSON object."""

        span = data.optional_child("source_span")
        return cls(
            name=data.text("name"),
            generic_params=data.texts("generic_params"),
            bases=data.texts("bases"),
            fields=tuple(FieldLayout.from_json(item) for item in data.objects("fields")),
            layout=data.texts("layout"),
            methods=tuple(FunctionSignature.from_json(item) for item in data.objects("methods")),
            doc=data.optional_text("doc"),
            source_span=LineSpan.from_json(span) if span else None,
        )


@dataclass(frozen=True, slots=True)
class GlobalSignature:
    """Public module-level variable."""

    name: str
    annotation: str | None
    symbol: str | None
    source_span: LineSpan | None = None

    def to_json(self) -> dict[str, object]:
        """Encode as a JSON-compatible mapping."""

        return {
            "name": self.name,
            "annotation": self.annotation,
            "symbol": self.symbol,
            "source_span": self.source_span.to_json() if self.source_span else None,
        }

    @classmethod
    def from_json(cls, data: JsonObject) -> GlobalSignature:
        """Decode from a validated JSON object."""

        span = data.optional_child("source_span")
        return cls(
            name=data.text("name"),
            annotation=data.optional_text("annotation"),
            symbol=data.optional_text("symbol"),
            source_span=LineSpan.from_json(span) if span else None,
        )


@dataclass(frozen=True, slots=True)
class CylibManifest:
    """Root manifest of a `.cylib` artifact."""

    module_name: str
    linkage: Linkage
    source_digest: str
    target_triple: str
    opt_level: int
    classes: tuple[ClassSignature, ...] = ()
    functions: tuple[FunctionSignature, ...] = ()
    globals: tuple[GlobalSignature, ...] = ()
    interface_abi: tuple[InterfaceAbiModuleEntry, ...] = ()
    dynamic_interfaces: tuple[DynamicInterface, ...] = ()
    cyi_lines: Mapping[str, int] = field(default_factory=dict[str, int])
    cyi_spans: Mapping[str, CyiSpan] = field(default_factory=dict[str, CyiSpan])

    def exported_symbols(self) -> tuple[str, ...]:
        """Return every native symbol the binary payload promises to export."""

        symbols: set[str] = {f.symbol for f in self.functions if f.symbol}
        for cls in self.classes:
            symbols.update(m.symbol for m in cls.methods if m.symbol)
        symbols.update(g.symbol for g in self.globals if g.symbol)
        symbols.update(entry.symbol for entry in self.dynamic_interfaces)
        return tuple(sorted(symbols))

    def find_class(self, name: str) -> ClassSignature | None:
        """Look up a public class declaration by name."""

        for cls in self.classes:
            if cls.name == name:
                return cls
        return None

    def find_function(self, qualified_name: str) -> FunctionSignature | None:
        """Look up a module function or ``Class.method`` by qualified name."""

        for function in self.functions:
            if function.qualified_name == qualified_name:
                return function
        for cls in self.classes:
            for method in cls.methods:
                if method.qualified_name == qualified_name:
                    return method
        return None

    def with_cyi_lines(
        self,
        lines: Mapping[str, int],
        spans: Mapping[str, CyiSpan] | None = None,
    ) -> CylibManifest:
        """Return a copy recording the `.cyi` line and `SourceSpan` of each declaration."""

        resolved_spans = dict(sorted((spans or self.cyi_spans).items()))
        return replace(
            self,
            cyi_lines=dict(sorted(lines.items())),
            cyi_spans=resolved_spans,
        )

    def cyi_source_span(
        self, qualified_name: str, *, overload_index: int | None = None
    ) -> SourceSpan | None:
        """Return the HIR ``SourceSpan`` in `.cyi` for ``qualified_name``, if recorded."""

        key = f"{qualified_name}#{overload_index}" if overload_index is not None else qualified_name
        span = self.cyi_spans.get(key) or self.cyi_spans.get(qualified_name)
        return span.to_source_span() if span is not None else None

    def cyi_name_span(
        self, qualified_name: str, *, overload_index: int | None = None
    ) -> SourceSpan | None:
        """Return the identifier ``SourceSpan`` in `.cyi` for ``qualified_name``, if recorded."""

        key = f"{qualified_name}#{overload_index}" if overload_index is not None else qualified_name
        span = self.cyi_spans.get(key) or self.cyi_spans.get(qualified_name)
        return span.to_name_span() if span is not None else None

    def with_dynamic_interfaces(self, entries: tuple[DynamicInterface, ...]) -> CylibManifest:
        """Return a copy carrying solidified dynamic interfaces."""

        return replace(self, dynamic_interfaces=tuple(sorted(entries, key=lambda e: e.key)))

    def to_json_bytes(self) -> bytes:
        """Encode as canonical UTF-8 JSON."""

        return dump_canonical_json(
            {
                "module_name": self.module_name,
                "linkage": self.linkage.value,
                "source_digest": self.source_digest,
                "target_triple": self.target_triple,
                "opt_level": self.opt_level,
                "classes": [item.to_json() for item in self.classes],
                "functions": [item.to_json() for item in self.functions],
                "globals": [item.to_json() for item in self.globals],
                "interface_abi": [item.to_json() for item in self.interface_abi],
                "dynamic_interfaces": [item.to_json() for item in self.dynamic_interfaces],
                "cyi_lines": dict(sorted(self.cyi_lines.items())),
                "cyi_spans": {
                    key: value.to_json() for key, value in sorted(self.cyi_spans.items())
                },
            }
        )

    @classmethod
    def from_json_bytes(cls, payload: bytes) -> CylibManifest:
        """Decode and validate canonical manifest JSON."""

        data = load_json_object(payload, context="manifest")
        lines = data.child("cyi_lines")
        spans_obj = data.optional_child("cyi_spans")
        spans = (
            {key: CyiSpan.from_json(spans_obj.child(key)) for key in spans_obj.field_names()}
            if spans_obj is not None
            else {}
        )
        return cls(
            module_name=data.text("module_name"),
            linkage=Linkage(data.text("linkage")),
            source_digest=data.text("source_digest"),
            target_triple=data.text("target_triple"),
            opt_level=data.integer("opt_level"),
            classes=tuple(ClassSignature.from_json(item) for item in data.objects("classes")),
            functions=tuple(
                FunctionSignature.from_json(item) for item in data.objects("functions")
            ),
            globals=tuple(GlobalSignature.from_json(item) for item in data.objects("globals")),
            interface_abi=tuple(
                InterfaceAbiModuleEntry.from_json(item) for item in data.objects("interface_abi")
            ),
            dynamic_interfaces=tuple(
                DynamicInterface.from_json(item) for item in data.objects("dynamic_interfaces")
            ),
            cyi_lines={key: lines.integer(key) for key in lines.field_names()},
            cyi_spans=spans,
        )
