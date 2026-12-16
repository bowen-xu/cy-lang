"""Pure source-text helpers for signature capture and template sealing.

Signatures are captured from the author's surface syntax (located through HIR
source spans) so that the manifest and `.cyi` reproduce exactly what the author
wrote, including defaults and nested generic annotations. All helpers are pure
functions over source text.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from cyc.cylib.errors import CylibBuildError
from cyc.cylib.manifest import ParamSignature

__all__: list[str] = [
    "SEALED_BODY_STATEMENT",
    "ClassHeader",
    "DeclarationHeader",
    "FunctionHeader",
    "find_declaration_header",
    "parse_class_header",
    "parse_field_declaration",
    "parse_function_header",
    "prune_unused_converged_imports",
    "prune_unused_private_top_level_functions",
    "seal_function_bodies",
    "split_top_level",
]

# The sealed template keeps a well-typed body so that the importer's semantic
# analysis still accepts the declaration, while externalized lowering never
# emits it; the real implementation exists only in the binary payload.
SEALED_BODY_STATEMENT: Final[str] = (
    'raise Exception("cy: provider-sealed @interface body; link the .cylib binary")'
)
_OPENERS: Final[str] = "([{"
_CLOSERS: Final[str] = ")]}"
_IDENTIFIER: Final[re.Pattern[str]] = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_FROM_IMPORT_RE: Final[re.Pattern[str]] = re.compile(
    r"^from\s+(?P<module>[A-Za-z_][\w.]*)\s+import\s+(?P<items>.+)$"
)
_IMPORT_RE: Final[re.Pattern[str]] = re.compile(r"^import\s+(?P<items>.+)$")


@dataclass(frozen=True, slots=True)
class DeclarationHeader:
    """Surface header of a ``def`` or ``class`` declaration.

    Attributes:
        text: Header text from the keyword up to (excluding) the colon,
            with line breaks collapsed to single spaces.
        keyword_line: 0-based index of the line holding the keyword.
        colon_line: 0-based index of the line holding the terminating colon.
        indent: Indentation width of the keyword line.
        inline_body: Non-empty statement text following the colon, if any.
    """

    text: str
    keyword_line: int
    colon_line: int
    indent: int
    inline_body: str | None


@dataclass(frozen=True, slots=True)
class FunctionHeader:
    """Parsed ``def`` header."""

    name: str
    generic_params: tuple[str, ...]
    params: tuple[ParamSignature, ...]
    return_type: str | None


@dataclass(frozen=True, slots=True)
class ClassHeader:
    """Parsed ``class`` header."""

    name: str
    generic_params: tuple[str, ...]
    bases: tuple[str, ...]


def find_declaration_header(
    lines: Sequence[str], start_line: int, keyword: str
) -> DeclarationHeader:
    """Locate a declaration header starting at or after a 0-based line index.

    Decorator lines (``@name``) between ``start_line`` and the keyword are
    skipped, matching how HIR spans may begin at the first decorator.

    Raises:
        CylibBuildError: If no matching keyword line or terminating colon exists.
    """

    index = start_line
    while index < len(lines) and not lines[index].lstrip().startswith(f"{keyword} "):
        stripped = lines[index].strip()
        if stripped and not stripped.startswith("@") and not stripped.startswith("#"):
            raise CylibBuildError(f"expected '{keyword}' at source line {start_line + 1}")
        index += 1
    if index >= len(lines):
        raise CylibBuildError(f"missing '{keyword}' declaration after line {start_line + 1}")
    keyword_line = index
    indent = len(lines[index]) - len(lines[index].lstrip())
    collected: list[str] = []
    depth = 0
    quote: str | None = None
    for line_index in range(keyword_line, len(lines)):
        line = lines[line_index]
        column = indent if line_index == keyword_line else 0
        while column < len(line):
            char = line[column]
            if quote is not None:
                if char == "\\":
                    column += 1
                elif char == quote:
                    quote = None
            elif char in "\"'":
                quote = char
            elif char == "#":
                break
            elif char in _OPENERS:
                depth += 1
            elif char in _CLOSERS:
                depth -= 1
            elif char == ":" and depth == 0:
                collected.append(line[indent if line_index == keyword_line else 0 : column])
                inline = line[column + 1 :].split("#", 1)[0].strip()
                return DeclarationHeader(
                    text=" ".join(part.strip() for part in collected if part.strip()),
                    keyword_line=keyword_line,
                    colon_line=line_index,
                    indent=indent,
                    inline_body=inline or None,
                )
            column += 1
        collected.append(line[indent if line_index == keyword_line else 0 :])
    raise CylibBuildError(f"unterminated '{keyword}' header at source line {keyword_line + 1}")


def split_top_level(text: str, separator: str = ",") -> list[str]:
    """Split on ``separator`` outside brackets and string literals, trimming parts."""

    parts: list[str] = []
    depth = 0
    quote: str | None = None
    current: list[str] = []
    escaped = False
    for char in text:
        if quote is not None:
            current.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in "\"'":
            quote = char
        elif char in _OPENERS:
            depth += 1
        elif char in _CLOSERS:
            depth -= 1
        elif char == separator and depth == 0:
            parts.append("".join(current).strip())
            current = []
            continue
        current.append(char)
    tail = "".join(current).strip()
    if tail:
        parts.append(tail)
    return parts


def parse_function_header(header: str) -> FunctionHeader:
    """Parse ``def name[T](a: int64, b: T = 1) -> T``.

    Raises:
        CylibBuildError: If the header is not a well-formed ``def`` header.
    """

    if not header.startswith("def "):
        raise CylibBuildError(f"not a function header: {header!r}")
    rest = header[4:].lstrip()
    match = _IDENTIFIER.match(rest)
    if match is None:
        raise CylibBuildError(f"function header has no name: {header!r}")
    name = match.group(0)
    rest = rest[match.end() :].lstrip()
    generics: tuple[str, ...] = ()
    if rest.startswith("["):
        inner, rest = _take_bracketed(rest, "[", "]")
        generics = tuple(split_top_level(inner))
    if not rest.startswith("("):
        raise CylibBuildError(f"function header has no parameter list: {header!r}")
    inner, rest = _take_bracketed(rest, "(", ")")
    params = tuple(_parse_param(part) for part in split_top_level(inner))
    rest = rest.strip()
    return_type: str | None = None
    if rest.startswith("->"):
        return_type = rest[2:].strip() or None
    elif rest:
        raise CylibBuildError(f"unexpected trailing header text: {rest!r}")
    return FunctionHeader(
        name=name, generic_params=generics, params=params, return_type=return_type
    )


def parse_class_header(header: str) -> ClassHeader:
    """Parse ``class Name[T](Base, Proto)``.

    Raises:
        CylibBuildError: If the header is not a well-formed ``class`` header.
    """

    if not header.startswith("class "):
        raise CylibBuildError(f"not a class header: {header!r}")
    rest = header[6:].lstrip()
    match = _IDENTIFIER.match(rest)
    if match is None:
        raise CylibBuildError(f"class header has no name: {header!r}")
    rest = rest[match.end() :].lstrip()
    generics: tuple[str, ...] = ()
    if rest.startswith("["):
        inner, rest = _take_bracketed(rest, "[", "]")
        generics = tuple(split_top_level(inner))
    bases: tuple[str, ...] = ()
    if rest.startswith("("):
        inner, rest = _take_bracketed(rest, "(", ")")
        bases = tuple(split_top_level(inner))
    return ClassHeader(name=match.group(0), generic_params=generics, bases=bases)


def parse_field_declaration(line: str) -> tuple[str, str | None]:
    """Parse ``name: annotation [= initializer]`` and return the name and annotation."""

    head = split_top_level(line.strip(), "=")[0] if "=" in line else line.strip()
    name, _, annotation = head.partition(":")
    return name.strip(), (annotation.strip() or None)


def seal_function_bodies(source: str, keyword_lines: Sequence[int]) -> str:
    """Replace the bodies of the functions declared at the given 0-based lines.

    The rewritten body raises unconditionally; the line count is preserved by
    padding with blank lines so template diagnostics keep original line numbers.

    Args:
        source: Original module source.
        keyword_lines: 0-based line indices of ``def`` keywords to seal.

    Returns:
        The sealed template source.
    """

    lines = source.splitlines()
    # Process bottom-up so earlier rewrites never shift later indices.
    for start in sorted(set(keyword_lines), reverse=True):
        header = find_declaration_header(lines, start, "def")
        body_indent = " " * (header.indent + 4)
        if header.inline_body is not None:
            # One-line bodies move onto their own line; this is the only case
            # where the sealed template gains a line relative to the source.
            colon_text = lines[header.colon_line]
            colon_at = _header_colon_column(colon_text, header)
            lines[header.colon_line] = colon_text[: colon_at + 1]
            lines.insert(header.colon_line + 1, body_indent + SEALED_BODY_STATEMENT)
            continue
        body_end = _body_end(lines, header.colon_line + 1, header.indent)
        body_length = body_end - (header.colon_line + 1)
        replacement = [body_indent + SEALED_BODY_STATEMENT] + [""] * max(0, body_length - 1)
        lines[header.colon_line + 1 : body_end] = replacement
    return "\n".join(lines) + ("\n" if source.endswith("\n") else "")


def prune_unused_converged_imports(source: str, converged_modules: frozenset[str]) -> str:
    """Blank out top-level imports of converged modules unused by the remaining template.

    Line count is preserved so template line numbers stay aligned with the
    original source.
    """

    if not converged_modules:
        return source
    lines = source.splitlines()
    candidate_indices: list[tuple[int, tuple[str, ...]]] = []
    for index, line in enumerate(lines):
        if line != line.lstrip():
            continue
        stripped = line.split("#", 1)[0].strip()
        bound = _converged_import_bindings(stripped, converged_modules)
        if bound is not None:
            candidate_indices.append((index, bound))
    if not candidate_indices:
        return source
    candidate_set = {index for index, _ in candidate_indices}
    body_text = "\n".join(line for index, line in enumerate(lines) if index not in candidate_set)
    used_identifiers = set(_IDENTIFIER.findall(body_text))
    for index, bound_names in candidate_indices:
        if bound_names and not any(name in used_identifiers for name in bound_names):
            lines[index] = ""
    return "\n".join(lines) + ("\n" if source.endswith("\n") else "")


def prune_unused_private_top_level_functions(source: str) -> str:
    """Drop top-level private helper ``def`` blocks unreferenced by public declarations.

    Used when packaging self-contained standard-library `.cylib` templates whose
    heavy `@interface` methods have already been sealed, so large private lookup
    tables stay inside the compiled binary payload rather than bloating the
    template source loaded into every consumer module.
    """

    lines = source.splitlines()
    private_defs: list[tuple[str, int, int]] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("def "):
            header = find_declaration_header(lines, index, "def")
            parsed = parse_function_header(header.text)
            block_end = (
                header.colon_line + 1
                if header.inline_body is not None
                else _body_end(lines, header.colon_line + 1, header.indent)
            )
            block_start = index
            while block_start > 0 and lines[block_start - 1].startswith("@"):
                block_start -= 1
            if _is_private_helper_name(parsed.name):
                private_defs.append((parsed.name, block_start, block_end))
            index = block_end
            continue
        index += 1

    if not private_defs:
        return source

    private_line_mask = [False] * len(lines)
    for _name, start, end in private_defs:
        for line_idx in range(start, end):
            private_line_mask[line_idx] = True

    public_text = "\n".join(
        line for line_idx, line in enumerate(lines) if not private_line_mask[line_idx]
    )
    referenced: set[str] = set(_IDENTIFIER.findall(public_text))
    kept_names: set[str] = set()
    changed = True
    while changed:
        changed = False
        for name, start, end in private_defs:
            if name in kept_names or name not in referenced:
                continue
            kept_names.add(name)
            block_text = "\n".join(lines[start:end])
            new_ids = set(_IDENTIFIER.findall(block_text)) - referenced
            if new_ids:
                referenced.update(new_ids)
            changed = True

    drop_mask = [False] * len(lines)
    for name, start, end in private_defs:
        if name in kept_names:
            continue
        for line_idx in range(start, end):
            drop_mask[line_idx] = True

    pruned: list[str] = []
    for line_idx, line in enumerate(lines):
        if drop_mask[line_idx]:
            continue
        if not line.strip() and pruned and not pruned[-1].strip():
            continue
        pruned.append(line)
    while pruned and not pruned[0].strip():
        _ = pruned.pop(0)
    return "\n".join(pruned) + ("\n" if source.endswith("\n") and pruned else "")


def _is_private_helper_name(name: str) -> bool:
    """Return whether ``name`` is a single-underscore private helper (not a dunder)."""

    if not name.startswith("_"):
        return False
    return not (len(name) > 4 and name[:2] == "_" * 2 and name[-2:] == "_" * 2)


def _converged_import_bindings(
    statement: str, converged_modules: frozenset[str]
) -> tuple[str, ...] | None:
    from_match = _FROM_IMPORT_RE.match(statement)
    if from_match is not None:
        if from_match.group("module") not in converged_modules:
            return None
        items = from_match.group("items").strip().strip("()")
        names: list[str] = []
        for raw in split_top_level(items, ","):
            if raw == "*":
                return None
            parts = raw.split()
            if len(parts) == 3 and parts[1] == "as":
                names.append(parts[2])
            elif len(parts) == 1:
                names.append(parts[0])
            else:
                return None
        return tuple(names)
    imp_match = _IMPORT_RE.match(statement)
    if imp_match is not None:
        bound: list[str] = []
        for raw in split_top_level(imp_match.group("items"), ","):
            parts = raw.split()
            if len(parts) == 3 and parts[1] == "as":
                if parts[0] not in converged_modules:
                    return None
                bound.append(parts[2])
            elif len(parts) == 1:
                if parts[0] not in converged_modules:
                    return None
                bound.append(parts[0].split(".", 1)[0])
            else:
                return None
        return tuple(bound)
    return None


def _header_colon_column(line: str, header: DeclarationHeader) -> int:
    """Return the column of the header-terminating colon on its line."""

    depth = 0
    quote: str | None = None
    start = header.indent if header.colon_line == header.keyword_line else 0
    for column in range(start, len(line)):
        char = line[column]
        if quote is not None:
            if char == quote:
                quote = None
        elif char in "\"'":
            quote = char
        elif char in _OPENERS:
            depth += 1
        elif char in _CLOSERS:
            depth -= 1
        elif char == ":" and depth == 0:
            return column
    raise CylibBuildError(f"header colon not found on source line {header.colon_line + 1}")


def _body_end(lines: list[str], first_body_line: int, header_indent: int) -> int:
    """Return the exclusive end index of an indented block, excluding trailing blanks."""

    last_content = first_body_line - 1
    index = first_body_line
    while index < len(lines):
        line = lines[index]
        if line.strip():
            indent = len(line) - len(line.lstrip())
            if indent <= header_indent:
                break
            last_content = index
        index += 1
    return last_content + 1


def _take_bracketed(text: str, opener: str, closer: str) -> tuple[str, str]:
    """Split ``text`` (starting with ``opener``) into the bracket contents and the rest."""

    depth = 0
    quote: str | None = None
    for index, char in enumerate(text):
        if quote is not None:
            if char == quote:
                quote = None
            continue
        if char in "\"'":
            quote = char
        elif char in _OPENERS:
            depth += 1
        elif char in _CLOSERS:
            depth -= 1
            if depth == 0:
                if char != closer:
                    break
                return text[1:index], text[index + 1 :]
    raise CylibBuildError(f"unbalanced {opener}{closer} in header text: {text!r}")


def _parse_param(text: str) -> ParamSignature:
    """Parse one parameter declaration."""

    kind = "positional"
    if text.startswith("**"):
        kind, text = "kwargs", text[2:]
    elif text.startswith("*"):
        kind, text = "args", text[1:]
    head, default = text, None
    pieces = split_top_level(text, "=")
    if len(pieces) > 1:
        head, default = pieces[0], "=".join(pieces[1:]).strip()
    name, _, raw_annotation = head.partition(":")
    annotation = raw_annotation.strip() or None
    literal_list_only = (
        annotation is not None
        and annotation.startswith("ilist[")
        and annotation.endswith("]")
    )
    return ParamSignature(
        name=name.strip(),
        annotation=annotation,
        default=default,
        kind=kind,
        literal_list_only=literal_list_only,
    )
