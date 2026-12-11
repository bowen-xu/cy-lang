"""ANTLR-backed syntax and semantic highlighting data for Cy web editor."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast, override

from antlr4 import CommonTokenStream, InputStream, ParseTreeWalker, Token
from antlr4.error.ErrorListener import ErrorListener
from antlr4.tree.Tree import ParseTree

from cyc.grammar.antlr.CyLexer import CyLexer
from cyc.grammar.antlr.CyListener import CyListener
from cyc.grammar.antlr.CyParser import CyParser
from cyc.grammar.lexer import LexerError, ParseError
from cyc.hir.builtin_symbols import builtin_semantic_type

__all__: list[str] = [
    "BUILTINS_DIR",
    "PROJECT_ROOT",
    "CollectingErrorListener",
    "HighlightError",
    "HighlightToken",
    "Symbol",
    "SymbolDeclarationListener",
    "SymbolUseListener",
    "analyze_source",
    "main",
]

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BUILTINS_DIR = PROJECT_ROOT / "builtins"


@dataclass(frozen=True)
class HighlightError:
    """Store a single syntax error produced during highlight parsing."""

    line: int
    column: int
    message: str


@dataclass(frozen=True)
class Symbol:
    """Store a declared symbol recognized by the parser and its source location."""

    name: str
    kind: str
    line: int
    column: int


@dataclass(frozen=True)
class HighlightToken:
    """Store semantic tokens and modifiers for editor consumption."""

    line: int
    column: int
    length: int
    type: str
    modifiers: list[str]
    text: str


class _ParserNode(Protocol):
    """Declare the minimal ANTLR parser node interface consumed by the highlight adapter."""

    symbol: Token
    children: list[object] | None

    def getSymbol(self) -> Token:
        """Return the token of the terminal node."""

        ...

    def getText(self) -> str:
        """Return the source text of the parser node."""

        ...

    def NAME(self) -> object | list[object]:
        """Return the grammar NAME terminal."""

        ...


SEMANTIC_TYPE_BY_SYMBOL_KIND = {
    "class": "class",
    "protocol": "interface",
    "typeAlias": "type",
    "function": "function",
    "associatedType": "typeParameter",
    "module": "module",
}


class CollectingErrorListener(ErrorListener):
    """Collect lexer/parser errors instead of writing directly to stderr."""

    def __init__(self) -> None:
        super().__init__()
        self.errors: list[HighlightError] = []

    @override
    def syntaxError(
        self,
        recognizer: object,
        offendingSymbol: object,
        line: int,
        column: int,
        msg: object,
        e: object,
    ) -> None:
        """Record a single syntax error reported by ANTLR."""

        self.errors.append(HighlightError(line=line, column=column, message=str(msg)))


def _terminal_token(node: object) -> Token | None:
    if node is None:
        return None
    parser_node = cast(_ParserNode, node)
    try:
        symbol = parser_node.symbol
    except AttributeError:
        symbol = None
    if symbol is not None:
        return symbol
    try:
        get_symbol = parser_node.getSymbol
    except AttributeError:
        get_symbol = None
    if callable(get_symbol):
        return get_symbol()
    return None


def _first_terminal_token(node: object) -> Token | None:
    if node is None:
        return None
    token = _terminal_token(node)
    if token is not None and token.type != Token.EOF and token.text:
        return token
    parser_node = cast(_ParserNode, node)
    try:
        children = parser_node.children or []
    except AttributeError:
        children = []
    for child in children:
        found = _first_terminal_token(child)
        if found is not None:
            return found
    return None


def _first_name_token(node: object) -> Token | None:
    if node is None:
        return None
    if isinstance(node, list | tuple):
        for item in cast(Iterable[object], node):
            found = _first_name_token(item)
            if found is not None:
                return found
        return None
    token = _terminal_token(node)
    if token is not None and token.text and token.text.isidentifier():
        return token
    parser_node = cast(_ParserNode, node)
    try:
        children = parser_node.children or []
    except AttributeError:
        children = []
    for child in children:
        found = _first_name_token(child)
        if found is not None:
            return found
    return None


def _token_payload(
    token: Token, token_type: str, modifiers: list[str] | None = None
) -> HighlightToken:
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
    return Symbol(
        name=token.text or "", kind=kind, line=token.line, column=token.column
    )


def _name_tokens(node: object) -> list[Token]:
    if node is None:
        return []
    parser_node = cast(_ParserNode, node)
    try:
        raw_names = parser_node.NAME()
    except AttributeError:
        return []
    names: list[object] = (
        cast(list[object], raw_names) if isinstance(raw_names, list) else [raw_names]
    )
    return [
        token
        for token in (_terminal_token(name) for name in names)
        if token is not None and token.text
    ]


def _node_text(node: object) -> str:
    """Read parser node text; concrete node types are provided by ANTLR-generated code."""

    return cast(_ParserNode, node).getText()


def _module_names_for_path(path: str) -> set[str]:
    normalized = path.replace("\\", "/").strip("/")
    for prefix in ("web/examples/", "examples/"):
        if normalized.startswith(prefix):
            normalized = normalized.removeprefix(prefix)
            break
    normalized = normalized.removesuffix(".cy")

    parts = [part for part in normalized.split("/") if part]
    names: set[str] = set()
    if not parts:
        return names

    module_parts = parts[:-1] if parts[-1] == "__init__" and len(parts) > 1 else parts
    for index in range(len(module_parts)):
        names.add(".".join(module_parts[index:]))
    return names


def _parse_source(source: str) -> tuple[ParseTree, list[HighlightError]]:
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
    return tree, lexer_errors.errors + parser_errors.errors


def _collect_declarations(source: str) -> SymbolDeclarationListener:
    tree, _errors = _parse_source(source)
    declaration_listener = SymbolDeclarationListener()
    ParseTreeWalker().walk(declaration_listener, tree)
    return declaration_listener


def _builtin_module_files() -> list[dict[str, object]]:
    if not BUILTINS_DIR.is_dir():
        return []

    module_files: list[dict[str, object]] = []
    for path in sorted(BUILTINS_DIR.glob("*.cy")):
        try:
            source = path.read_text(encoding="utf8")
        except OSError:
            continue
        module_files.append(
            {
                "path": path.relative_to(PROJECT_ROOT).as_posix(),
                "source": source,
            }
        )
    return module_files


def _build_module_symbol_index(
    files: Iterable[Mapping[str, object]],
) -> dict[str, dict[str, Symbol]]:
    modules: dict[str, dict[str, Symbol]] = {}
    for file in [*_builtin_module_files(), *files]:
        path = str(file.get("path") or file.get("filename") or "")
        source = str(file.get("source") or "")
        if not path or not source:
            continue
        declarations = _collect_declarations(source)
        for module_name in _module_names_for_path(path):
            modules[module_name] = declarations.symbols
    return modules


class SymbolDeclarationListener(CyListener):
    """Collect current-file declarations from parser contexts."""

    def __init__(self) -> None:
        self.symbols: dict[str, Symbol] = {}
        self.tokens: dict[tuple[int, int, str], HighlightToken] = {}

    def _add_declaration(self, node: object, kind: str, semantic_type: str) -> None:
        names = _name_tokens(node)
        token = names[0] if names else None
        if token is None or not token.text:
            return
        _ = self.symbols.setdefault(token.text, _symbol_payload(token, kind))
        self._add_token(token, semantic_type, ["declaration"])

    def _add_token(
        self, token: Token, token_type: str, modifiers: list[str] | None = None
    ) -> None:
        if token.type == Token.EOF or not token.text:
            return
        payload = _token_payload(token, token_type, modifiers)
        self.tokens[(payload.line, payload.column, payload.text)] = payload

    @override
    def enterClass_def(self, ctx: CyParser.Class_defContext) -> None:
        """Record a class declaration and its name token."""

        self._add_declaration(ctx, "class", "class")

    @override
    def enterFunc_def(self, ctx: CyParser.Func_defContext) -> None:
        """Record a function declaration and its name token."""

        self._add_declaration(ctx, "function", "function")

    @override
    def enterDecorated_top_level_target(
        self, ctx: CyParser.Decorated_top_level_targetContext
    ) -> None:
        """Record a decorated top-level function declaration."""

        if ctx.DEF() is not None:
            self._add_declaration(ctx, "function", "function")

    @override
    def enterTop_level_type_alias_decl(
        self, ctx: CyParser.Top_level_type_alias_declContext
    ) -> None:
        """Record a top-level type alias declaration."""

        self._add_declaration(ctx, "typeAlias", "type")

    @override
    def enterType_alias_decl(self, ctx: CyParser.Type_alias_declContext) -> None:
        """Record a local type alias declaration."""

        self._add_declaration(ctx, "typeAlias", "type")

    @override
    def enterAssociated_type_decl(
        self, ctx: CyParser.Associated_type_declContext
    ) -> None:
        """Record a protocol associated type declaration."""

        self._add_declaration(ctx, "associatedType", "typeParameter")


class SymbolUseListener(CyListener):
    """Mark clear parser-derived symbol uses without doing text scanning."""

    def __init__(
        self,
        symbols: dict[str, Symbol],
        initial_tokens: dict[tuple[int, int, str], HighlightToken],
        module_symbols: dict[str, dict[str, Symbol]] | None = None,
    ) -> None:
        self.symbols: dict[str, Symbol] = dict(symbols)
        self.tokens: dict[tuple[int, int, str], HighlightToken] = dict(initial_tokens)
        self.module_symbols: dict[str, dict[str, Symbol]] = module_symbols or {}

    def _add_symbol_use(self, token: Token | None) -> None:
        if token is None or not token.text:
            return
        symbol = self.symbols.get(token.text)
        if symbol is None:
            return
        token_type = SEMANTIC_TYPE_BY_SYMBOL_KIND.get(symbol.kind, "variable")
        payload = _token_payload(token, token_type)
        _ = self.tokens.setdefault((payload.line, payload.column, payload.text), payload)

    def _add_builtin_use(
        self, token: Token | None, allowed_types: set[str] | None = None
    ) -> None:
        if token is None or not token.text:
            return
        token_type = builtin_semantic_type(token.text)
        if token_type is None:
            return
        if allowed_types is not None and token_type not in allowed_types:
            return
        payload = _token_payload(token, token_type, ["builtin"])
        _ = self.tokens.setdefault((payload.line, payload.column, payload.text), payload)

    def _add_first_name_use(
        self, ctx: object, *, allow_builtin_types: set[str] | None = None
    ) -> None:
        names = _name_tokens(ctx)
        token = names[0] if names else None
        self._add_symbol_use(token)
        if allow_builtin_types is not None:
            self._add_builtin_use(token, allow_builtin_types)

    def _add_import_binding(self, token: Token | None, symbol: Symbol | None) -> None:
        if token is None or not token.text or symbol is None:
            return
        self.symbols[token.text] = Symbol(
            name=token.text,
            kind=symbol.kind,
            line=token.line,
            column=token.column,
        )
        token_type = SEMANTIC_TYPE_BY_SYMBOL_KIND.get(symbol.kind, "variable")
        payload = _token_payload(token, token_type, ["import"])
        _ = self.tokens.setdefault((payload.line, payload.column, payload.text), payload)

    def _add_module_token(self, token: Token | None) -> None:
        if token is None or not token.text:
            return
        payload = _token_payload(token, "module", ["import"])
        _ = self.tokens.setdefault((payload.line, payload.column, payload.text), payload)

    def _add_decorator_token(self, token: Token | None) -> None:
        if token is None or not token.text:
            return
        payload = _token_payload(token, "decorator", ["builtin"])
        _ = self.tokens.setdefault((payload.line, payload.column, payload.text), payload)

    def _resolve_imported_symbol(
        self, module_name: str, imported_name: str
    ) -> Symbol | None:
        module = self.module_symbols.get(module_name)
        if module is None:
            return None
        return module.get(imported_name)

    def _import_item_pairs(
        self, ctx: CyParser.Import_itemsContext | None
    ) -> list[tuple[Token, Token | None]]:
        if ctx is None:
            return []
        pairs: list[tuple[Token, Token | None]] = []
        try:
            children = ctx.children or []
        except AttributeError:
            children = []
        index = 0
        while index < len(children):
            token = _terminal_token(children[index])
            if token is None or token.type != CyParser.NAME:
                index += 1
                continue
            alias: Token | None = None
            next_token = (
                _terminal_token(children[index + 1])
                if index + 1 < len(children)
                else None
            )
            next_next_token = (
                _terminal_token(children[index + 2])
                if index + 2 < len(children)
                else None
            )
            if (
                next_token is not None
                and next_token.type == CyParser.AS
                and next_next_token is not None
            ):
                alias = next_next_token
                index += 3
            else:
                index += 1
            pairs.append((token, alias))
        return pairs

    def _handle_import(
        self,
        dotted_name: object,
        import_items: CyParser.Import_itemsContext | None,
        *,
        is_from_import: bool,
        alias_node: object = None,
    ) -> None:
        module_tokens = _name_tokens(dotted_name)
        if not module_tokens:
            return
        for token in module_tokens:
            self._add_module_token(token)

        module_name = ".".join(token.text or "" for token in module_tokens)
        if is_from_import:
            for imported_token, alias_token in self._import_item_pairs(import_items):
                imported_symbol = self._resolve_imported_symbol(
                    module_name, imported_token.text or ""
                )
                self._add_import_binding(imported_token, imported_symbol)
                self._add_import_binding(alias_token, imported_symbol)
            return

        alias_token = _terminal_token(alias_node)
        local_token = alias_token or module_tokens[0]
        self.symbols[local_token.text or ""] = Symbol(
            name=local_token.text or "",
            kind="module",
            line=local_token.line,
            column=local_token.column,
        )
        if alias_token is not None:
            self._add_module_token(alias_token)

    @override
    def enterImport_stmt(self, ctx: CyParser.Import_stmtContext) -> None:
        """Mark module and alias usages in a regular import statement."""

        self._handle_import(
            ctx.dotted_name(),
            ctx.import_items(),
            is_from_import=ctx.FROM() is not None,
            alias_node=ctx.NAME(),
        )

    @override
    def enterDecorated_top_level_target(
        self, ctx: CyParser.Decorated_top_level_targetContext
    ) -> None:
        """Mark modules and bindings in a decorated import target."""

        if ctx.FROM() is not None or ctx.IMPORT() is not None:
            self._handle_import(
                ctx.dotted_name(),
                ctx.import_items(),
                is_from_import=ctx.FROM() is not None,
                alias_node=ctx.NAME(),
            )

    @override
    def enterType_primary(self, ctx: CyParser.Type_primaryContext) -> None:
        """Mark a symbol or built-in type in a primary type expression."""

        self._add_first_name_use(ctx, allow_builtin_types={"class", "type"})

    @override
    def enterType_alias_type_primary(
        self, ctx: CyParser.Type_alias_type_primaryContext
    ) -> None:
        """Mark a symbol or built-in type in a primary type alias expression."""

        self._add_first_name_use(ctx, allow_builtin_types={"class", "type"})

    @override
    def enterClass_match_pattern(
        self, ctx: CyParser.Class_match_patternContext
    ) -> None:
        """Mark the type name of a class match pattern."""

        try:
            token = ctx.type_name
        except AttributeError:
            token = None
        self._add_symbol_use(token)
        self._add_builtin_use(token, {"class", "type"})

    @override
    def enterDecorator_name(self, ctx: CyParser.Decorator_nameContext) -> None:
        """Mark a decorator name token."""

        token = _first_terminal_token(ctx)
        self._add_decorator_token(token)
        self._add_symbol_use(token)

    @override
    def enterExcept_clause(self, ctx: CyParser.Except_clauseContext) -> None:
        """Mark the exception type in an except clause."""

        names = _name_tokens(ctx)
        self._add_builtin_use(names[0] if names else None, {"class"})

    @override
    def enterSimple_stmt(self, ctx: CyParser.Simple_stmtContext) -> None:
        """Mark the exception type in a simple raise statement."""

        if not ctx.children or _node_text(ctx.children[0]) != "raise":
            return
        try:
            expr = ctx.expr()
        except AttributeError:
            expr = None
        self._add_builtin_use(_first_name_token(expr), {"class"})

    @override
    def enterTop_level_simple_stmt(
        self, ctx: CyParser.Top_level_simple_stmtContext
    ) -> None:
        """Mark the exception type in a top-level raise statement."""

        if not ctx.children or _node_text(ctx.children[0]) != "raise":
            return
        try:
            expr = ctx.expr()
        except AttributeError:
            expr = None
        self._add_builtin_use(_first_name_token(expr), {"class"})

    def enterAtom(self, ctx: CyParser.AtomContext) -> None:
        """Mark a symbol-table-confirmed name usage in an atom."""

        # Constructor calls, generic constructors, and explicit name expressions
        # share NAME terminals.
        # Only names found in the parser-derived symbol table are highlighted.
        self._add_first_name_use(ctx)

    @override
    def enterNameExpr(self, ctx: CyParser.NameExprContext) -> None:
        """Mark a symbol usage in a plain name expression."""

        self._add_first_name_use(ctx)

    @override
    def enterGenericClassConsExpr(
        self, ctx: CyParser.GenericClassConsExprContext
    ) -> None:
        """Mark the type name in a generic class constructor."""

        self._add_first_name_use(ctx, allow_builtin_types={"class", "type"})

    @override
    def enterGenericClassTypeObjectExpr(
        self, ctx: CyParser.GenericClassTypeObjectExprContext
    ) -> None:
        """Mark the type name in a generic type-object expression."""

        self._add_first_name_use(ctx, allow_builtin_types={"class", "type"})

    @override
    def enterPrimary(self, ctx: CyParser.PrimaryContext) -> None:
        """Mark the function, class, or type name in a primary call expression."""

        atom = ctx.atom()
        if atom is None:
            return
        trailers = ctx.trailer()
        if not isinstance(trailers, list):
            trailers = [trailers] if trailers is not None else []
        if not trailers or not isinstance(trailers[0], CyParser.CallTrailerContext):
            return
        names = _name_tokens(atom)
        token = names[0] if names else None
        self._add_builtin_use(token, {"function", "class", "type"})


def analyze_source(
    source: str,
    filename: str = "snippet.cy",
    files: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    """Parse source code and return semantic highlight tokens, declared symbols, and error list."""

    tree, errors = _parse_source(source)
    module_files = files or []
    if not module_files:
        module_files = [{"path": filename, "source": source}]
    module_symbols = _build_module_symbol_index(module_files)

    declaration_listener = SymbolDeclarationListener()
    use_listener = SymbolUseListener({}, {})
    walker = ParseTreeWalker()
    walker.walk(declaration_listener, tree)
    use_listener = SymbolUseListener(
        declaration_listener.symbols,
        declaration_listener.tokens,
        module_symbols,
    )
    walker.walk(use_listener, tree)

    return {
        "status": "partial" if errors else "ok",
        "tokens": [
            {
                "line": token.line,
                "column": token.column,
                "length": token.length,
                "type": token.type,
                "modifiers": token.modifiers,
                "text": token.text,
            }
            for token in sorted(
                use_listener.tokens.values(),
                key=lambda item: (item.line, item.column, item.text),
            )
        ],
        "symbols": [
            {
                "name": symbol.name,
                "kind": symbol.kind,
                "line": symbol.line,
                "column": symbol.column,
            }
            for symbol in sorted(
                declaration_listener.symbols.values(),
                key=lambda item: (item.line, item.column, item.name),
            )
        ],
        "errors": [
            {"line": error.line, "column": error.column, "message": error.message}
            for error in errors
        ],
    }


def main() -> int:
    """Read highlight requests from stdin and output a stable JSON response."""

    try:
        raw_payload = cast(object, json.loads(sys.stdin.read() or "{}"))
        payload: dict[str, object] = (
            cast(dict[str, object], raw_payload)
            if isinstance(raw_payload, dict)
            else {}
        )
        source = str(payload.get("source", ""))
        filename = str(payload.get("filename", "snippet.cy"))
        raw_files = payload.get("files", [])
        if isinstance(raw_files, list):
            raw_items: list[object] = cast(list[object], raw_files)
            files = [
                cast(dict[str, object], item)
                for item in raw_items
                if isinstance(item, dict)
            ]
        else:
            files = []
        result = analyze_source(source, filename, files)
        _ = sys.stdout.write(json.dumps(result, ensure_ascii=False))
        return 0
    # CLI must return a parseable result even if unexpected input or parser errors occur.
    except (
        AttributeError,
        json.JSONDecodeError,
        KeyError,
        LexerError,
        OSError,
        ParseError,
        TypeError,
        ValueError,
    ) as exc:  # pragma: no cover
        _ = sys.stdout.write(
            json.dumps(
                {
                    "status": "partial",
                    "tokens": [],
                    "symbols": [],
                    "errors": [{"line": 1, "column": 0, "message": str(exc)}],
                },
                ensure_ascii=False,
            )
        )
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
