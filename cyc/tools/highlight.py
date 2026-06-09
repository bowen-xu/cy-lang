"""ANTLR-backed syntax and semantic highlighting data for Cy web editor."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from typing import Any

from antlr4 import CommonTokenStream, InputStream, ParseTreeWalker, Token
from antlr4.error.ErrorListener import ErrorListener

from cyc.grammar.antlr.CyLexer import CyLexer
from cyc.grammar.antlr.CyListener import CyListener
from cyc.grammar.antlr.CyParser import CyParser


@dataclass(frozen=True)
class HighlightError:
    line: int
    column: int
    message: str


@dataclass(frozen=True)
class Symbol:
    name: str
    kind: str
    line: int
    column: int


@dataclass(frozen=True)
class HighlightToken:
    line: int
    column: int
    length: int
    type: str
    modifiers: list[str]
    text: str


class CollectingErrorListener(ErrorListener):
    def __init__(self) -> None:
        super().__init__()
        self.errors: list[HighlightError] = []

    def syntaxError(self, recognizer, offendingSymbol, line, column, msg, e):  # noqa: N802, ANN001
        self.errors.append(HighlightError(line=line, column=column, message=str(msg)))


def _terminal_token(node: Any) -> Token | None:
    if node is None:
        return None
    symbol = getattr(node, "symbol", None)
    if symbol is not None:
        return symbol
    get_symbol = getattr(node, "getSymbol", None)
    if callable(get_symbol):
        return get_symbol()
    return None


def _token_payload(token: Token, token_type: str, modifiers: list[str] | None = None) -> HighlightToken:
    text = token.text or ""
    return HighlightToken(
        line=token.line,
        column=token.column,
        length=len(text),
        type=token_type,
        modifiers=modifiers or [],
        text=text,
    )


def _symbol_payload(token: Token, kind: str) -> Symbol:
    return Symbol(name=token.text or "", kind=kind, line=token.line, column=token.column)


class SymbolDeclarationListener(CyListener):
    """Collect current-file declarations from parser contexts."""

    def __init__(self) -> None:
        self.symbols: dict[str, Symbol] = {}
        self.tokens: dict[tuple[int, int, str], HighlightToken] = {}

    def _add_declaration(self, node: Any, kind: str, semantic_type: str) -> None:
        token = _terminal_token(node.NAME() if hasattr(node, "NAME") else None)
        if token is None or not token.text:
            return
        self.symbols.setdefault(token.text, _symbol_payload(token, kind))
        self._add_token(token, semantic_type, ["declaration"])

    def _add_token(self, token: Token, token_type: str, modifiers: list[str] | None = None) -> None:
        if token.type == Token.EOF or not token.text:
            return
        payload = _token_payload(token, token_type, modifiers)
        self.tokens[(payload.line, payload.column, payload.text)] = payload

    def enterClass_def(self, ctx: CyParser.Class_defContext) -> None:  # noqa: N802
        self._add_declaration(ctx, "class", "class")

    def enterProtocol_def(self, ctx: CyParser.Protocol_defContext) -> None:  # noqa: N802
        self._add_declaration(ctx, "protocol", "interface")

    def enterFunc_def(self, ctx: CyParser.Func_defContext) -> None:  # noqa: N802
        self._add_declaration(ctx, "function", "function")

    def enterTop_level_type_alias_decl(self, ctx: CyParser.Top_level_type_alias_declContext) -> None:  # noqa: N802
        self._add_declaration(ctx, "typeAlias", "type")

    def enterType_alias_decl(self, ctx: CyParser.Type_alias_declContext) -> None:  # noqa: N802
        self._add_declaration(ctx, "typeAlias", "type")

    def enterAssociated_type_decl(self, ctx: CyParser.Associated_type_declContext) -> None:  # noqa: N802
        self._add_declaration(ctx, "associatedType", "typeParameter")


class SymbolUseListener(CyListener):
    """Mark clear parser-derived symbol uses without doing text scanning."""

    def __init__(self, symbols: dict[str, Symbol], initial_tokens: dict[tuple[int, int, str], HighlightToken]) -> None:
        self.symbols = symbols
        self.tokens = dict(initial_tokens)

    def _add_symbol_use(self, token: Token | None) -> None:
        if token is None or not token.text:
            return
        symbol = self.symbols.get(token.text)
        if symbol is None:
            return
        token_type = {
            "class": "class",
            "protocol": "interface",
            "typeAlias": "type",
            "function": "function",
            "associatedType": "typeParameter",
        }.get(symbol.kind, "variable")
        payload = _token_payload(token, token_type)
        self.tokens.setdefault((payload.line, payload.column, payload.text), payload)

    def _add_first_name_use(self, ctx: Any) -> None:
        names = ctx.NAME() if hasattr(ctx, "NAME") else []
        if not isinstance(names, list):
            names = [names]
        token = _terminal_token(names[0] if names else None)
        self._add_symbol_use(token)

    def enterType_primary(self, ctx: CyParser.Type_primaryContext) -> None:  # noqa: N802
        self._add_first_name_use(ctx)

    def enterType_alias_type_primary(self, ctx: CyParser.Type_alias_type_primaryContext) -> None:  # noqa: N802
        self._add_first_name_use(ctx)

    def enterClass_match_pattern(self, ctx: CyParser.Class_match_patternContext) -> None:  # noqa: N802
        token = getattr(ctx, "type_name", None)
        self._add_symbol_use(token)

    def enterDecorator_name(self, ctx: CyParser.Decorator_nameContext) -> None:  # noqa: N802
        token = _terminal_token(ctx.NAME())
        self._add_symbol_use(token)

    def enterAtom(self, ctx: CyParser.AtomContext) -> None:  # noqa: N802
        # Constructor calls, generic constructors, and explicit name expressions share NAME terminals.
        # Only names found in the parser-derived symbol table are highlighted.
        self._add_first_name_use(ctx)

    def enterNameExpr(self, ctx: CyParser.NameExprContext) -> None:  # noqa: N802
        self._add_first_name_use(ctx)

    def enterGenericClassConsExpr(self, ctx: CyParser.GenericClassConsExprContext) -> None:  # noqa: N802
        self._add_first_name_use(ctx)

    def enterGenericClassTypeObjectExpr(self, ctx: CyParser.GenericClassTypeObjectExprContext) -> None:  # noqa: N802
        self._add_first_name_use(ctx)


def analyze_source(source: str) -> dict[str, Any]:
    input_stream = InputStream(source)
    lexer = CyLexer(input_stream)
    lexer_errors = CollectingErrorListener()
    lexer.removeErrorListeners()
    lexer.addErrorListener(lexer_errors)
    token_stream = CommonTokenStream(lexer)
    parser = CyParser(token_stream)
    parser_errors = CollectingErrorListener()
    parser.removeErrorListeners()
    parser.addErrorListener(parser_errors)

    tree = parser.module()
    errors = lexer_errors.errors + parser_errors.errors

    declaration_listener = SymbolDeclarationListener()
    use_listener = SymbolUseListener({}, {})
    if tree is not None:
        walker = ParseTreeWalker()
        walker.walk(declaration_listener, tree)
        use_listener = SymbolUseListener(declaration_listener.symbols, declaration_listener.tokens)
        walker.walk(use_listener, tree)

    return {
        "status": "partial" if errors else "ok",
        "tokens": [token.__dict__ for token in sorted(use_listener.tokens.values(), key=lambda item: (item.line, item.column, item.text))],
        "symbols": [symbol.__dict__ for symbol in sorted(declaration_listener.symbols.values(), key=lambda item: (item.line, item.column, item.name))],
        "errors": [error.__dict__ for error in errors],
    }


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        source = str(payload.get("source", ""))
        result = analyze_source(source)
        sys.stdout.write(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception as exc:  # pragma: no cover - defensive CLI boundary
        sys.stdout.write(json.dumps({
            "status": "partial",
            "tokens": [],
            "symbols": [],
            "errors": [{"line": 1, "column": 0, "message": str(exc)}],
        }, ensure_ascii=False))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
