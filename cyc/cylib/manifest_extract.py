"""Extract authoritative `.cylib` manifest descriptors from a semantic HIR module."""

from __future__ import annotations

from dataclasses import dataclass, replace

from cyc.cylib.manifest import (
    ClassSignature,
    ExceptionEffect,
    FieldLayout,
    FunctionSignature,
    GlobalSignature,
    LineSpan,
    ParamSignature,
)
from cyc.cylib.source_template import (
    find_declaration_header,
    parse_class_header,
    parse_field_declaration,
    parse_function_header,
)
from cyc.grounding.grounding_space import GroundingSpace, grounding_for_module
from cyc.hir.class_layout import ordered_class_field_names
from cyc.hir.exception_effect_analysis import HirExceptionEffectAnalyzer
from cyc.hir.exception_effects import CatchExitEffect, ExceptionEffectSummary
from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirClass,
    HirExpression,
    HirExprStmt,
    HirFunction,
    HirLiteral,
    HirModule,
    HirNameRef,
    HirNewExpr,
    HirNode,
    HirRaise,
    HirStatement,
    HirVarDecl,
)
from cyc.hir.source_location import SourceSpan
from cyc.hir.type_identity import format_cy_source_type
from cyc.hir.type_nodes import HirType

__all__: list[str] = ["ExtractedInterface", "ManifestExtractor"]


@dataclass(frozen=True, slots=True)
class ExtractedInterface:
    """Interface descriptors plus the template-sealing plan of one module.

    Attributes:
        sealed_keyword_lines: 0-based ``def`` lines whose bodies the provider
            sealed with ``@interface`` and which must be hidden in the template.
        non_template_keyword_lines: 0-based ``def`` lines of compiled non-template
            functions/methods whose bodies may be sealed when converging internal
            dependencies into an outer `.cylib`.
    """

    classes: tuple[ClassSignature, ...]
    functions: tuple[FunctionSignature, ...]
    globals: tuple[GlobalSignature, ...]
    sealed_keyword_lines: tuple[int, ...]
    non_template_keyword_lines: tuple[int, ...] = ()


class ManifestExtractor:
    """Build manifest descriptors for the declarations a module itself defines.

    Args:
        module: Semantic HIR of the provider module.
        source: Exact source text the HIR was built from.
        exported_symbols: Symbols defined with external linkage by the
            prepared provider IR; descriptors only claim symbols found here.
    """

    _module: HirModule
    _lines: list[str]
    _exported: frozenset[str]
    _effects: HirExceptionEffectAnalyzer
    _sealed: list[int]
    _non_template_defs: list[int]

    def __init__(self, module: HirModule, source: str, exported_symbols: frozenset[str]) -> None:
        self._module = module
        self._lines = source.splitlines()
        self._exported = exported_symbols
        self._effects = HirExceptionEffectAnalyzer(_ModuleExceptionEffectResolver(module))
        self._sealed = []
        self._non_template_defs = []

    def extract(self) -> ExtractedInterface:
        """Return descriptors in source order."""

        self._sealed = []
        self._non_template_defs = []
        classes_by_name = {
            decl.name: decl for decl in self._module.declarations if isinstance(decl, HirClass)
        }
        classes: list[ClassSignature] = []
        functions: list[FunctionSignature] = []
        global_vars: list[GlobalSignature] = []
        for decl in self._own_declarations():
            if isinstance(decl, HirClass) and not decl.name.startswith("_"):
                classes.append(self._class(decl, classes_by_name))
            elif isinstance(decl, HirFunction) and _is_public_function(decl):
                functions.append(self._function(decl, owner=None))
            elif isinstance(decl, HirVarDecl) and not decl.name.startswith("_"):
                global_vars.append(self._global(decl))
        return ExtractedInterface(
            classes=tuple(classes),
            functions=tuple(functions),
            globals=tuple(global_vars),
            sealed_keyword_lines=tuple(sorted(set(self._sealed))),
            non_template_keyword_lines=tuple(sorted(set(self._non_template_defs))),
        )

    def _own_declarations(self) -> list[HirNode]:
        """Return declarations written in this module's own source, in source order."""

        own = [
            decl
            for decl in self._module.declarations
            if decl.provenance.builtin_module is None
            and decl.provenance.origin_module_name in (None, self._module.name)
            and _real_span(decl.span) is not None
        ]
        return sorted(own, key=lambda decl: _span_start(decl.span))

    def _function(self, decl: HirFunction, *, owner: HirClass | None) -> FunctionSignature:
        span = _real_span(decl.span)
        if span is None:
            raise ValueError(f"function {decl.name} has no source span")
        header = find_declaration_header(self._lines, span.start.line - 1, "def")
        parsed = parse_function_header(header.text)
        if decl.is_interface_abi and not decl.is_ellipsis_body:
            self._sealed.append(header.keyword_line)
        symbol_name = (
            f"{self._module.name}__{owner.name}__{decl.name}"
            if owner is not None
            else f"{self._module.name}__{decl.name}"
        )
        is_template = bool(parsed.generic_params or (owner and owner.generic_params)) or any(
            decl.specialization.is_template(kind) for kind in FunctionSpecializationKind
        )
        exported_symbol = symbol_name if symbol_name in self._exported else None
        if not is_template and exported_symbol is not None and not decl.is_ellipsis_body:
            self._non_template_defs.append(header.keyword_line)
        hir_literal_list_params = {
            param.name for param in decl.params if param.literal_list_only
        }
        params: tuple[ParamSignature, ...] = tuple(
            replace(param, literal_list_only=True)
            if param.name in hir_literal_list_params and not param.literal_list_only
            else param
            for param in parsed.params
        )
        return FunctionSignature(
            name=parsed.name,
            qualified_name=f"{owner.name}.{parsed.name}" if owner else parsed.name,
            symbol=exported_symbol,
            params=params,
            return_type=parsed.return_type,
            generic_params=parsed.generic_params,
            decorators=tuple(decl.decorators),
            is_interface=decl.is_interface_abi,
            is_template=is_template,
            exception_effect=self._effect(decl.body),
            doc=_docstring(decl.body),
            source_span=_line_span(span, header.keyword_line),
        )

    def _class(self, decl: HirClass, classes: dict[str, HirClass]) -> ClassSignature:
        span = _real_span(decl.span)
        if span is None:
            raise ValueError(f"class {decl.name} has no source span")
        header = find_declaration_header(self._lines, span.start.line - 1, "class")
        parsed = parse_class_header(header.text)
        fields: list[FieldLayout] = []
        methods: list[FunctionSignature] = []
        for member in decl.members:
            if isinstance(member, HirVarDecl):
                fields.append(self._field(member, owner=decl, index=len(fields)))
            elif isinstance(member, HirFunction) and _real_span(member.span) is not None:
                methods.append(self._function(member, owner=decl))
        members: list[HirStatement] = [m for m in decl.members if isinstance(m, HirStatement)]
        return ClassSignature(
            name=parsed.name,
            generic_params=parsed.generic_params,
            bases=parsed.bases,
            fields=tuple(fields),
            layout=tuple(ordered_class_field_names(decl, classes)),
            methods=tuple(methods),
            doc=_docstring(members),
            source_span=_line_span(span, header.keyword_line),
        )

    def _field(self, member: HirVarDecl, *, owner: HirClass, index: int) -> FieldLayout:
        name, annotation = member.name, None
        span = _real_span(member.span)
        if span is not None and span.start.line == span.end.line:
            line = self._lines[span.start.line - 1]
            name, annotation = parse_field_declaration(line[span.start.column : span.end.column])
        if annotation is None:
            inferred = (
                owner.declared_field_types.get(member.name)
                or owner.direct_field_types.get(member.name)
                or owner.field_types.get(member.name)
                or member.type_annotation
                or member.resolved_type
            )
            annotation = _format_inferred_type(inferred)
        return FieldLayout(name=name, annotation=annotation, index=index)

    def _global(self, decl: HirVarDecl) -> GlobalSignature:
        span = _real_span(decl.span)
        annotation: str | None = None
        if span is not None and span.start.line == span.end.line:
            line = self._lines[span.start.line - 1]
            _name, annotation = parse_field_declaration(line[span.start.column : span.end.column])
        if annotation is None:
            annotation = _format_inferred_type(decl.type_annotation or decl.resolved_type)
        symbol = f"{self._module.name}__{decl.name}"
        return GlobalSignature(
            name=decl.name,
            annotation=annotation,
            symbol=symbol if symbol in self._exported else None,
            source_span=LineSpan(span.start.line, span.end.line + 1) if span else None,
        )

    def _effect(self, body: list[HirStatement]) -> ExceptionEffect:
        summary = self._effects.analyze_body(body)
        return ExceptionEffect(
            may_unwind=summary.may_unwind,
            thrown_types=tuple(sorted(summary.thrown_types.known)),
            includes_unknown=summary.thrown_types.includes_unknown,
            dynamic_call_boundary=summary.dynamic_call_boundary,
        )


def _is_public_function(decl: HirFunction) -> bool:
    """Return whether a module-level function belongs to the public surface."""

    name = decl.source_name or decl.name
    return not name.startswith("_") and name != "main" and not decl.is_lambda_function


def _real_span(span: SourceSpan | None) -> SourceSpan | None:
    """Drop synthetic spans."""

    if span is None or span.is_synthetic or span.start.line <= 0:
        return None
    return span


def _span_start(span: SourceSpan | None) -> tuple[int, int]:
    """Return a sortable start position for an optional span."""

    if span is None:
        return (0, 0)
    return (span.start.line, span.start.column)


def _line_span(span: SourceSpan, keyword_line: int) -> LineSpan:
    """Convert a declaration span to a 1-based line range starting at its keyword."""

    return LineSpan(start=keyword_line + 1, end=max(keyword_line + 2, span.end.line))


def _docstring(body: list[HirStatement]) -> str | None:
    """Return the leading string-literal statement of a body, if any."""

    if not body:
        return None
    first = body[0]
    if (
        isinstance(first, HirExprStmt)
        and isinstance(first.expr, HirLiteral)
        and first.expr.kind == "str"
        and isinstance(first.expr.value, str)
    ):
        return first.expr.value
    return None


def _format_inferred_type(hir_type: HirType | None) -> str | None:
    """Format an inferred HIR type for `.cyi` when surface annotation syntax is absent."""

    if hir_type is None:
        return None
    return format_cy_source_type(hir_type)


_NO_UNWIND_BUILTINS: frozenset[str] = frozenset(
    {
        "alloc",
        "dealloc",
        "realloc",
        "sizeof",
        "alignof",
        "len",
        "int8",
        "int16",
        "int32",
        "int64",
        "uint8",
        "uint16",
        "uint32",
        "uint64",
        "float32",
        "float64",
        "bool",
    }
)
_NO_UNWIND_PTR_METHODS: frozenset[str] = frozenset(
    {
        "null",
        "is_null",
        "as_uref",
        "from_uref",
        "cast",
        "read",
        "write",
        "offset",
    }
)


class _ModuleExceptionEffectResolver:
    """Resolve exception effects for calls bound inside the current provider module."""

    _grounding: GroundingSpace
    _analyzer: HirExceptionEffectAnalyzer
    _visiting: set[int]
    _cache: dict[int, ExceptionEffectSummary]

    def __init__(self, module: HirModule) -> None:
        self._grounding = grounding_for_module(module.name)
        self._visiting = set()
        self._cache = {}
        self._analyzer = HirExceptionEffectAnalyzer(self)

    def expression_leaf_effect(self, expression: HirExpression) -> ExceptionEffectSummary:
        """Analyze direct module-local calls and known non-unwinding primitives."""

        if isinstance(expression, HirCall):
            target = expression.resolved_func or expression.resolved_ctor
            if (
                target is None
                and isinstance(expression.callee, HirNameRef)
                and isinstance(expression.callee.resolved_def, (HirFunction, HirClass))
            ):
                target = expression.callee.resolved_def
            if isinstance(target, HirFunction):
                return self._function_effect(target)
            if isinstance(target, HirClass):
                return ExceptionEffectSummary.no_effect()
            callee = expression.callee
            if isinstance(callee, HirNameRef) and (
                self._grounding.function(callee.name) is not None
                or callee.name in _NO_UNWIND_BUILTINS
            ):
                return ExceptionEffectSummary.no_effect()
            if isinstance(callee, HirAttr) and callee.name in _NO_UNWIND_PTR_METHODS:
                return ExceptionEffectSummary.no_effect()
            return ExceptionEffectSummary.dynamic_call()
        if isinstance(expression, HirNewExpr):
            ctor = expression.resolved_ctor
            if isinstance(ctor, HirFunction):
                return self._function_effect(ctor)
            return ExceptionEffectSummary.dynamic_call()
        return ExceptionEffectSummary.no_effect()

    def statement_leaf_effect(self, statement: object) -> ExceptionEffectSummary:
        """Analyze ``raise`` statements conservatively."""

        if isinstance(statement, HirRaise):
            if statement.expr is None:
                return ExceptionEffectSummary.exit(CatchExitEffect.RETHROW)
            return ExceptionEffectSummary.dynamic_call()
        return ExceptionEffectSummary.no_effect()

    def catches_all(self, exception_name: str) -> bool:
        """Recognize catch-all built-in exception base names."""

        return exception_name in {"BaseException", "Exception"}

    def _function_effect(self, function: HirFunction) -> ExceptionEffectSummary:
        func_id = id(function)
        cached = self._cache.get(func_id)
        if cached is not None:
            return cached
        if func_id in self._visiting:
            return ExceptionEffectSummary.no_effect()
        if function.provenance.provider_sealed_interface:
            if function.provenance.provider_exception_may_unwind is False:
                return ExceptionEffectSummary.no_effect()
            return ExceptionEffectSummary.dynamic_call()
        if function.is_ellipsis_body:
            return ExceptionEffectSummary.dynamic_call()
        self._visiting.add(func_id)
        try:
            summary = self._analyzer.analyze_body(function.body)
        finally:
            self._visiting.discard(func_id)
        self._cache[func_id] = summary
        return summary
