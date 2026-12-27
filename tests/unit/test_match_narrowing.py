"""Verify the keys that map a narrowed match subject to the expressions that repeat it."""

from __future__ import annotations

import copy
import pickle
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import cast
from unittest import mock

import pytest

from cyc.compiler import compile_file
from cyc.hir import match_narrowing
from cyc.hir.match_narrowing import (
    MatchExprKey,
    match_expr_key,
    match_narrowing_key,
    match_narrowing_value,
)
from cyc.hir.nodes import (
    HirAttr,
    HirBinOp,
    HirCall,
    HirCrefExpr,
    HirExpression,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirLiteral,
    HirNameRef,
    HirPrimitiveType,
    HirRefExpr,
    HirRefType,
    HirSubscript,
    HirTernary,
    HirTupleLiteral,
    HirTypeExpr,
    HirUnaryOp,
    PrimitiveKind,
)

NARROWED_SUBJECT_PROGRAM: str = """\
class A:
    def __init__(self, v: int64):
        self.v = v

    def score(self) -> int64:
        return self.v

class B:
    def __init__(self, v: int64):
        self.v = v

def get() -> variant[A, B]:
    return A(3)

def g(x: int64) -> int64:
    return x + 1

def main() -> int64:
    total: int64 = 0
    match get():
        case A:
            total = __DEEP__
            return total + g(get().score())
    return 0
"""


def _name(name: str) -> HirNameRef:
    return HirNameRef(name=name)


def _call(callee: HirExpression, *args: HirExpression) -> HirCall:
    return HirCall(callee=callee, args=list(args))


def _nested_calls(depth: int) -> HirExpression:
    expression: HirExpression = _name("x")
    for _ in range(depth):
        expression = _call(_name("g"), expression)
    return expression


def _reference_to(callee: HirExpression) -> HirExpression:
    callee.resolved_type = HirRefType(inner=HirPrimitiveType(kind=PrimitiveKind.INT64))
    return callee


def _key(expression: HirExpression) -> str:
    key = match_expr_key(expression)
    assert key is not None
    return key


def _lookup_by_built_key(
    expr: HirExpression, mappings: Sequence[dict[str, int]]
) -> int | None:
    # The lookup as it was before the keys kept their structure.
    key = match_expr_key(expr)
    if key is None:
        return None
    for mapping in reversed(mappings):
        if key in mapping:
            return mapping[key]
    return None


def _pickle_round_trip(key: MatchExprKey) -> MatchExprKey:
    restored = cast("MatchExprKey", pickle.loads(pickle.dumps(key)))
    assert isinstance(restored, MatchExprKey)
    return restored


@pytest.mark.parametrize(
    ("expression", "text"),
    (
        (_name("x"), "name:x"),
        (_call(_name("f"), _name("x"), _name("y")), "call:name:f(name:x,name:y;)"),
        (
            HirCall(
                callee=_name("f"),
                args=[_name("x")],
                kwargs={"b": _name("y"), "a": _name("z")},
            ),
            "call:name:f(name:x;a=name:z,b=name:y)",
        ),
        (
            _call(_name("g"), _call(_name("g"), _name("x"))),
            "call:name:g(call:name:g(name:x;);)",
        ),
        (HirUnaryOp(op="-", operand=_name("x")), "unary:-(name:x)"),
        (
            HirBinOp(op="+", left=_name("x"), right=HirLiteral(value=1, kind="int")),
            "bin:+(name:x,lit:int:1)",
        ),
        (HirAttr(obj=_name("p"), name="x"), "attr:name:p.x"),
        (
            HirAttr(obj=HirAttr(obj=_name("a"), name="b"), name="c"),
            "attr:attr:name:a.b.c",
        ),
        (
            HirSubscript(obj=_name("items"), index=HirLiteral(value=0, kind="int")),
            "sub:name:items[lit:int:0]",
        ),
        (
            HirTernary(cond=_name("c"), true_val=_name("a"), false_val=_name("b")),
            "tern:name:c?name:a:name:b",
        ),
        (HirTupleLiteral(elements=[_name("a"), _name("b")]), "tuple:(name:a,name:b)"),
        (HirRefExpr(target=_name("x")), "ref:name:x"),
        (HirCrefExpr(target=_name("x")), "cref:name:x"),
        (HirTypeExpr(expr=_name("x")), "type:name:x"),
        (HirLiteral(value="s", kind="str"), "lit:str:'s'"),
    ),
)
def test_key_text_names_the_expression_and_its_parts(
    expression: HirExpression, text: str
) -> None:
    assert match_expr_key(expression) == text


def test_stable_key_of_lvalues_and_of_a_dereferencing_call() -> None:
    assert match_narrowing_key(HirAttr(obj=_name("p"), name="x")) == "attr:name:p.x"
    assert match_narrowing_key(_call(_name("f"), _name("x"))) is None
    assert match_narrowing_key(HirAttr(obj=_call(_name("f")), name="x")) is None
    deref = _call(_reference_to(_name("f")))
    assert match_narrowing_key(deref) == "deref:name:f()"
    assert match_expr_key(deref) == "deref:name:f()"


def test_call_through_a_reference_without_a_stable_key_is_a_call() -> None:
    callee = _reference_to(HirBinOp(op="+", left=_name("a"), right=_name("b")))
    expression = _call(callee)
    assert match_expr_key(expression) == "call:bin:+(name:a,name:b)(;)"
    assert match_narrowing_key(expression) is None


def test_call_with_an_argument_through_a_reference_is_a_call() -> None:
    expression = _call(_reference_to(_name("f")), _name("x"))
    assert match_expr_key(expression) == "call:name:f(name:x;)"


def test_key_of_a_generic_constructor_is_the_key_of_its_fallback() -> None:
    fallback = _call(_name("Box"), _name("x"))
    constructor = HirGenericClassConsExpr(class_name="Box", args=[_name("x")])
    assert match_expr_key(constructor) is None
    constructor.call_metadata.fallback = fallback
    assert match_expr_key(constructor) == "call:name:Box(name:x;)"


def test_key_of_a_fallback_expression_is_found_where_that_key_was_built() -> None:
    # The key of a generic class constructor or type object is the key of its fallback
    # expression. A lookup finds it under that key however the key was built: from the
    # fallback expression itself, or from another expression that stands for it.
    call = _call(_name("Box"), _name("x"))
    constructor = HirGenericClassConsExpr(class_name="Box")
    constructor.call_metadata.fallback = _call(_name("Box"), _name("x"))
    assert match_narrowing_value(constructor, [{_key(call): 1}]) == 1
    assert match_narrowing_value(call, [{_key(constructor): 2}]) == 2
    subscript = HirSubscript(obj=_name("items"), index=_name("digit"))
    type_object = HirGenericClassTypeObjectExpr(class_name="list")
    type_object.subscript_fallback = HirSubscript(
        obj=_name("items"), index=_name("digit")
    )
    assert match_narrowing_key(type_object) == "sub:name:items[name:digit]"
    assert match_narrowing_value(type_object, [{_key(subscript): 3}]) == 3
    assert match_narrowing_value(subscript, [{_key(type_object): 4}]) == 4
    attribute = HirAttr(obj=type_object, name="size")
    assert match_narrowing_key(attribute) == "attr:sub:name:items[name:digit].size"
    assert (
        match_narrowing_value(
            attribute, [{_key(HirAttr(obj=subscript, name="size")): 5}]
        )
        == 5
    )


def test_key_compares_and_hashes_as_its_text() -> None:
    key = _key(_name("x"))
    assert isinstance(key, MatchExprKey)
    assert isinstance(key, str)
    assert key == "name:x"
    by_text: dict[str, int] = {"name:x": 7}
    assert by_text[key] == 7
    by_key: dict[str, int] = {key: 7}
    assert "name:x" in by_key


@pytest.mark.parametrize("copy_key", (copy.copy, copy.deepcopy, _pickle_round_trip))
def test_key_keeps_its_structure_when_copied_or_pickled(
    copy_key: Callable[[MatchExprKey], MatchExprKey],
) -> None:
    key = _key(_call(_name("g"), _name("x")))
    assert isinstance(key, MatchExprKey)
    copied = copy_key(key)
    assert copied == key
    assert copied.structure == key.structure


def test_lookup_agrees_with_a_lookup_of_the_built_key() -> None:
    subjects = (
        _name("x"),
        _call(_name("f"), _name("x"), _name("y")),
        _call(_name("g"), _call(_name("g"), _name("x"))),
        HirBinOp(op="+", left=_name("x"), right=HirLiteral(value=1, kind="int")),
        HirAttr(obj=_name("p"), name="x"),
        _call(_reference_to(_name("h"))),
        _call(_reference_to(HirBinOp(op="+", left=_name("a"), right=_name("b")))),
    )
    # Built again: the queries are other objects with the same structure as the subjects.
    queries = (
        _name("x"),
        _call(_name("f"), _name("x"), _name("y")),
        _call(_name("g"), _call(_name("g"), _name("x"))),
        HirBinOp(op="+", left=_name("x"), right=HirLiteral(value=1, kind="int")),
        HirAttr(obj=_name("p"), name="x"),
        _call(_reference_to(_name("h"))),
        _call(_reference_to(HirBinOp(op="+", left=_name("a"), right=_name("b")))),
        _call(_name("f"), _name("x")),
        _call(_name("g"), _call(_name("h"), _name("x"))),
        _call(_name("g"), _call(_name("g"), _call(_name("g"), _name("x")))),
        HirBinOp(op="-", left=_name("x"), right=HirLiteral(value=1, kind="int")),
        HirAttr(obj=_name("q"), name="x"),
        _call(_reference_to(_name("f"))),
        _call(_reference_to(_name("h")), _name("x")),
        _call(_name("f")),
        HirLiteral(value="s", kind="str"),
    )
    # The last two stacks keep the key of ``x`` as a plain string in one mapping and with its
    # structure in the other: the mapping found first decides, whichever kind its key is.
    stacks: tuple[list[dict[str, int]], ...] = (
        [],
        [{"name:x": 1}],
        [{_key(subjects[1]): 2}],
        [
            {"name:x": 1},
            {_key(subjects[2]): 3, _key(subjects[5]): 5},
            {_key(subjects[0]): 4, "call:name:f(name:x;)": 6},
        ],
        [{_key(_call(_name("f"))): 7}, {_key(subjects[6]): 8}],
        [{"name:x": 9}, {_key(subjects[0]): 4}],
        [{_key(subjects[0]): 4}, {"name:x": 9}],
    )
    for stack in stacks:
        for query in queries:
            assert match_narrowing_value(query, stack) == _lookup_by_built_key(
                query, stack
            )
    # The same key in two mappings: the last one is found, as a lookup finds it last pushed first.
    inner, outer = {_key(subjects[0]): 1}, {_key(subjects[0]): 2}
    assert match_narrowing_value(queries[0], [inner, outer]) == 2
    assert match_narrowing_value(queries[0], [outer, inner]) == 1
    assert match_narrowing_value(queries[0], [outer, {"name:y": 3}]) == 2


def test_lookup_selects_the_form_that_the_key_builder_selects() -> None:
    # A call that only dereferences a reference has the deref key, so the key of a call with the
    # same callee and no argument does not name it, although the call form of it is that key.
    deref = _call(_reference_to(_name("f")))
    call_key = _key(_call(_name("f")))
    assert call_key == "call:name:f(;)"
    assert match_narrowing_value(deref, [{call_key: 1}]) is None
    deref_key = _key(deref)
    assert match_narrowing_value(_call(_name("f")), [{deref_key: 1}]) is None
    with_argument = _call(_reference_to(_name("f")), _name("x"))
    assert match_narrowing_value(with_argument, [{deref_key: 1}]) is None
    assert match_narrowing_value(deref, [{call_key: 1, deref_key: 2}]) == 2


def test_lookup_finds_a_key_that_is_a_plain_string() -> None:
    assert match_narrowing_value(_name("x"), [{"name:x": 1}]) == 1
    assert match_narrowing_value(_name("y"), [{"name:x": 1}]) is None
    nested = _call(_name("g"), _name("x"))
    assert match_narrowing_value(nested, [{"call:name:g(name:x;)": 2}]) == 2
    assert match_narrowing_value(nested, [{"call:name:h(name:x;)": 2}]) is None


def test_lookup_of_a_deep_expression_builds_no_key() -> None:
    keys = {
        _key(_name("x")): 1,
        _key(_call(_name("h"), _nested_calls(3))): 2,
        _key(HirBinOp(op="+", left=_name("x"), right=_name("y"))): 3,
    }
    # The test counts how often the module builds the key of an expression.
    build = match_narrowing._full_key  # pyright: ignore[reportPrivateUsage]
    with mock.patch.object(match_narrowing, "_full_key", wraps=build) as counted:
        assert match_narrowing_value(_nested_calls(2000), [keys]) is None
    assert counted.call_count == 0


def _compile(source_text: str, tmp_path: Path) -> str:
    source = tmp_path / "main.cy"
    _ = source.write_text(source_text, encoding="utf-8")
    return compile_file(str(source), search_paths=[str(tmp_path)], compiled={})


def _calls_of(ir_text: str, callee: str) -> list[str]:
    return [
        line
        for line in ir_text.splitlines()
        if f"@{callee}()" in line and ("call " in line or "invoke " in line)
    ]


def test_repeated_call_subject_is_narrowed_in_the_case_body(tmp_path: Path) -> None:
    # ``get().score()`` needs the narrowed type of the subject: without it the variant member B
    # has no method ``score`` and the program is rejected. The subject is evaluated once.
    ir_text = _compile(
        NARROWED_SUBJECT_PROGRAM.replace("__DEEP__", "g(g(get().score()))"), tmp_path
    )
    assert len(_calls_of(ir_text, "get")) == 1


def test_repeated_call_subject_is_narrowed_beside_a_deeply_nested_expression(
    tmp_path: Path,
) -> None:
    deep = "g(" * 400 + "get().score()" + ")" * 400
    ir_text = _compile(NARROWED_SUBJECT_PROGRAM.replace("__DEEP__", deep), tmp_path)
    assert len(_calls_of(ir_text, "get")) == 1


def test_lookup_returns_a_stored_none_like_a_missing_key() -> None:
    # The lowering keeps a variable or ``None`` for a key. A stored ``None`` ends the search
    # like a missing key does, and the last mapping that has the key decides.
    inner: dict[str, str | None] = {_key(_name("x")): None, _key(_name("y")): None}
    outer: dict[str, str | None] = {_key(_name("x")): "later"}
    assert match_narrowing_value(HirNameRef(name="y"), [inner, outer]) is None
    assert match_narrowing_value(HirNameRef(name="z"), [inner, outer]) is None
    assert match_narrowing_value(HirNameRef(name="x"), [inner, outer]) == "later"
    assert match_narrowing_value(HirNameRef(name="x"), [outer, inner]) is None
