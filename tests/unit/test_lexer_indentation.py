"""Indentation stack matching, error dispatch, and line-continuation boundaries."""

from collections.abc import Callable
from typing import TypedDict, cast

import pytest
from antlr4 import CommonTokenStream, InputStream, Token

from cyc.grammar.antlr.CyLexer import CyLexer
from cyc.grammar.lexer import ParseError, lex, parse
from cyc.tools.highlight import CollectingErrorListener, analyze_source


class _HighlightError(TypedDict):
    line: int
    column: int
    message: str


@pytest.mark.parametrize("operation", [lex, parse])
@pytest.mark.parametrize(
    ("source", "line", "column"),
    [
        ("def f() -> int64:\n    x = 1\n  return x\n", 3, 2),
        ("def f() -> int64:\n    if True:\n        x = 1\n      return x\n", 4, 6),
        ("def f() -> int64:\n\tif True:\n\t\treturn 42\n      return 0\n", 4, 6),
        ("def f() -> int64:\n\tif True:\n\t\tx = 1\n \t return x\n", 4, 3),
    ],
)
def test_unindent_must_match_an_existing_level(
    operation: Callable[[str], object], source: str, line: int, column: int
) -> None:
    with pytest.raises(ParseError, match="unindent does not match") as caught:
        _ = operation(source)
    assert (caught.value.line, caught.value.col) == (line, column)


@pytest.mark.parametrize(
    "source",
    [
        "def f() -> int64:\n  if True:\n       x = 1\n  return 42\n",
        "def f() -> int64:\n\tif True:\n\t\treturn 42\n        return 0\n",
        "def f() -> int64:\n    x = 1\n  # comment\n \n    return 42\n",
        "def f() -> int64:\n    x = (\n  42\n      )\n    return x\n",
        "def f() -> int64:\n    x = 40 + \\\n  2\n    return x\n",
        "def f() -> int64:\n    return 42",
    ],
)
def test_valid_indent_levels_and_continuations_are_accepted(source: str) -> None:
    _ = lex(source)
    _ = parse(source)


@pytest.mark.parametrize(
    "suffix", ["\n  ", "\n  \n", "\n  \r", "\n  \f", "\n  #", "\n  # comment"]
)
def test_trailing_blank_or_comment_lines_do_not_create_indent_levels(
    suffix: str,
) -> None:
    source = "def f() -> int64:\n    return 42" + suffix
    _ = lex(source)
    _ = parse(source)


def test_collecting_listener_reports_error_and_lexer_reset_repeats_it() -> None:
    source = "def f() -> int64:\n    x = 1\n  return x\n"
    lexer = CyLexer(InputStream(source))
    listener = CollectingErrorListener()
    lexer.removeErrorListeners()
    lexer.addErrorListener(listener)

    CommonTokenStream(lexer).fill()
    first = [(error.line, error.column, error.message) for error in listener.errors]
    assert first == [(3, 2, "unindent does not match any outer indentation level")]

    lexer.reset()
    listener.errors.clear()
    CommonTokenStream(lexer).fill()
    second = [(error.line, error.column, error.message) for error in listener.errors]
    assert second == first


def test_highlighter_collects_indent_error_without_raising() -> None:
    source = "def f() -> int64:\n    x = 1\n  return x\n"
    result = analyze_source(source, filename="case.cy", files=[])
    errors = cast(list[_HighlightError], result["errors"])
    assert any(
        error["line"] == 3
        and error["column"] == 2
        and "unindent does not match" in error["message"]
        for error in errors
    )


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r", "\f"])
def test_indent_error_uses_physical_source_position_for_each_newline(
    newline: str,
) -> None:
    source = newline.join(("def f() -> int64:", "    x = 1", "  return x", ""))
    with pytest.raises(ParseError, match="unindent does not match") as caught:
        _ = lex(source)
    assert (caught.value.line, caught.value.col) == (3, 2)


def test_collecting_listener_recovers_to_previous_valid_level() -> None:
    source = (
        "def f() -> int64:\n"
        "    if True:\n"
        "        x = 1\n"
        "      y = 2\n"
        "      z = 3\n"
        "    return 42"
    )
    result = analyze_source(source, filename="case.cy", files=[])
    errors = cast(list[_HighlightError], result["errors"])
    assert [(error["line"], error["column"]) for error in errors] == [
        (4, 6),
        (5, 6),
    ]
    assert all("unindent does not match" in error["message"] for error in errors)


def test_lexer_rebuilds_source_positions_when_input_changes() -> None:
    lexer = CyLexer(InputStream("def f():\r    x = 1\r  y = 2\r"))
    listener = CollectingErrorListener()
    lexer.removeErrorListeners()
    lexer.addErrorListener(listener)
    CommonTokenStream(lexer).fill()
    assert [(error.line, error.column) for error in listener.errors] == [(3, 2)]

    listener.errors.clear()
    lexer.inputStream = InputStream("def g():\n    x = 1\n    y = 2\n  z = 3\n")
    CommonTokenStream(lexer).fill()
    assert [(error.line, error.column) for error in listener.errors] == [(4, 2)]


def _indent_texts(stream: CommonTokenStream) -> list[str]:
    return [token.text for token in stream.tokens if token.type == CyLexer.INDENT]


def _dedent_count(stream: CommonTokenStream) -> int:
    return sum(token.type == CyLexer.DEDENT for token in stream.tokens)


@pytest.mark.parametrize(
    ("source", "indents"),
    [
        ("    def f() -> int64:\n        return 1\n", ["    ", "        "]),
        ("\tdef f() -> int64:\n\t\treturn 1\n", ["\t", "\t\t"]),
        ("  \r\n  def main() -> int64:\r\n      return 0\r\n", ["  ", "      "]),
        (" def main() -> int64:\n  return 0\n", [" ", "  "]),
        ("  \ndef main() -> int64:\n    return 0\n", ["    "]),
    ],
)
def test_blank_run_at_file_start_opens_the_first_indent_level(
    source: str, indents: list[str]
) -> None:
    # The input's first blank run is the indentation in front of its first statement, so it opens
    # the same levels as the indentation after a newline and every level is closed at EOF.
    stream = lex(source)
    assert stream.tokens[0].type == CyLexer.NEWLINE
    assert _indent_texts(stream) == indents
    assert _dedent_count(stream) == len(indents)
    assert stream.tokens[-1].type == Token.EOF


def test_blank_run_inside_the_file_stays_skipped() -> None:
    source = "def main() -> int64:\n    x = 1   \n    return x\n"
    stream = lex(source)
    assert stream.tokens[0].type == CyLexer.DEF
    assert _indent_texts(stream) == ["    "]
    assert _dedent_count(stream) == 1


def test_file_start_detection_follows_a_replaced_input() -> None:
    lexer = CyLexer(InputStream("    x = 1\n"))
    lexer.removeErrorListeners()
    first = CommonTokenStream(lexer)
    first.fill()
    assert _indent_texts(first) == ["    "]

    lexer.inputStream = InputStream("    y = 2\n")
    second = CommonTokenStream(lexer)
    second.fill()
    assert _indent_texts(second) == ["    "]


def test_start_of_input_predicate_keeps_the_dfa_start_state_cacheable() -> None:
    # A lexer rule that begins with a predicate makes the runtime recompute the closure of every
    # lexer rule for every single token instead of caching the DFA start state, which costs far
    # more than lexing itself. The NEWLINE rule therefore tests the predicate one blank
    # character in, and the cache must exist once anything has been lexed.
    _ = lex("def f() -> int64:\n    return 1\n")
    assert CyLexer.decisionsToDFA[CyLexer.DEFAULT_MODE].s0 is not None
