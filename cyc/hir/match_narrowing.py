"""Provide conservative narrowing keys for match/case subjects."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Self, override

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirAttr,
    HirBinOp,
    HirCall,
    HirCrefExpr,
    HirCrefType,
    HirExpression,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirHasattr,
    HirIsinstance,
    HirLiteral,
    HirNameRef,
    HirRefExpr,
    HirRefType,
    HirSubscript,
    HirTernary,
    HirTupleLiteral,
    HirType,
    HirTypeExpr,
    HirUnaryOp,
    HirUnsafeCastExpr,
    HirVariantConsExpr,
    HirVrefExpr,
)
from cyc.hir.type_identity import semantic_type_key

__all__: list[str] = [
    "MatchExprKey",
    "match_expr_key",
    "match_narrowing_key",
    "match_narrowing_value",
]

# The structure of a key next to its parts: an atomic text, or the structure of the key of a part.
type _KeyStructure = tuple[str | _KeyStructure, ...]
# A part of a key: an atomic text, or the key of the expression of a slot.
type _KeyPart = str | _StableSlot | _FullSlot
# The parts of one key of an expression, in the order they are joined.
type _KeyForm = tuple[_KeyPart, ...]


@dataclass(frozen=True, slots=True)
class _StableSlot:
    """A part of a key that is the stable key of ``expr``."""

    expr: HirExpression


@dataclass(frozen=True, slots=True)
class _FullSlot:
    """A part of a key that is the full key of ``expr``."""

    expr: HirExpression


class MatchExprKey(str):
    """A key of an expression that also keeps the structure it was built from.

    It compares and hashes as its text. The structure lets ``match_narrowing_value`` compare
    an expression with the key part by part, down to the first part where they differ, without
    building the key of the expression.
    """

    __slots__: tuple[str, ...] = ("structure",)

    structure: _KeyStructure

    def __new__(cls, text: str, structure: _KeyStructure) -> Self:
        key = super().__new__(cls, text)
        key.structure = structure
        return key

    @override
    def __reduce__(self) -> tuple[type[MatchExprKey], tuple[str, _KeyStructure]]:
        # Copying and pickling a str would keep its text only and lose the structure.
        return MatchExprKey, (str(self), self.structure)


def match_narrowing_key(expr: HirExpression) -> str | None:
    """Return a stable key for a subject expression that can be safely narrowed."""

    return _stable_key(expr)


def match_expr_key(expr: HirExpression) -> str | None:
    """Return a structural key for repeated match subject expressions.

    Unlike ``match_narrowing_key``, this accepts non-lvalues such as calls and
    arithmetic expressions. The key is used only within a case body to map
    exact repeats of the evaluated subject back to the subject slot.
    """

    return _full_key(expr)


def match_narrowing_value[ValueT](
    expr: HirExpression, mappings: Sequence[Mapping[str, ValueT]]
) -> ValueT | None:
    """Return the value the first mapping that has the key of ``expr`` stores for it.

    The mappings are searched last first and in key order, as a lookup of ``match_expr_key(expr)``
    would search them. The key of ``expr`` is not built to find it: every key that keeps its
    structure is compared with ``expr`` as far as the two agree. A deeply nested expression
    therefore costs no more than a short one, where building its key at every node of it made
    the cost grow with the square of its depth.

    Args:
        expr: Expression whose key is looked up.
        mappings: Mappings from keys of ``match_expr_key`` to values, innermost last.

    Returns:
        The value stored under the key of ``expr``, or ``None`` when no mapping has that key.
    """

    if not any(mappings):
        return None
    forms = _full_forms(expr)
    if not forms:
        return None
    tags = _leading_texts(forms)
    # A key that keeps no structure, such as one written out by hand, is compared with the text
    # of the key of the expression. That text is built once, when the first such key that can
    # be the key of the expression is met.
    text: str | None = None
    text_is_built = False
    for mapping in reversed(mappings):
        for key in mapping:
            if isinstance(key, MatchExprKey):
                if _matches_forms(forms, key.structure):
                    return mapping[key]
            elif tags is None or key.startswith(tags):
                if not text_is_built:
                    text, text_is_built = _full_key(expr), True
                if key == text:
                    return mapping[key]
    return None


def _stable_key(expr: HirExpression) -> MatchExprKey | None:
    """Return the stable key of ``expr``: the key of its first form that has one."""

    for form in _stable_forms(expr):
        key = _build_key(form)
        if key is not None:
            return key
    return None


def _full_key(expr: HirExpression) -> MatchExprKey | None:
    """Return the full key of ``expr``: the key of its first form that has one."""

    for form in _full_forms(expr):
        key = _build_key(form)
        if key is not None:
            return key
    return None


def _full_forms(expr: HirExpression) -> tuple[_KeyForm, ...]:
    """Return the forms of the full key of ``expr``, the one tried first at the front.

    A generic class constructor or type object stands for its fallback expression: its key is
    the full key of that expression, and it has none when the fallback has none.
    """

    if isinstance(expr, HirGenericClassConsExpr):
        fallback = expr.call_metadata.fallback
        return () if fallback is None else ((_FullSlot(fallback),),)
    if isinstance(expr, HirGenericClassTypeObjectExpr):
        fallback = expr.subscript_fallback
        return () if fallback is None else ((_FullSlot(fallback),),)
    return _stable_forms(expr) + _full_only_forms(expr)


def _build_key(form: _KeyForm) -> MatchExprKey | None:
    """Join the parts of a form into a key, or ``None`` when a part has no key."""

    if len(form) == 1 and not isinstance(form[0], str):
        # A form of one slot, a fallback expression, has the key of that slot as it is. Its
        # structure is not nested again, so that it is the structure of that key wherever the
        # key was built from.
        return _slot_key(form[0])
    texts: list[str] = []
    structure: list[str | _KeyStructure] = []
    for part in form:
        if isinstance(part, str):
            texts.append(part)
            structure.append(part)
            continue
        key = _slot_key(part)
        if key is None:
            return None
        texts.append(key)
        structure.append(key.structure)
    return MatchExprKey("".join(texts), tuple(structure))


def _slot_key(slot: _StableSlot | _FullSlot) -> MatchExprKey | None:
    """Return the key of the expression of a slot: its stable or its full key."""

    return (
        _stable_key(slot.expr)
        if isinstance(slot, _StableSlot)
        else _full_key(slot.expr)
    )


def _stable_forms(expr: HirExpression) -> tuple[_KeyForm, ...]:
    """Return the form of the stable key of ``expr``, or none when it has no stable key."""

    if isinstance(expr, HirGenericClassTypeObjectExpr):
        fallback = expr.subscript_fallback
        if fallback is not None:
            return ((_StableSlot(fallback),),)
    if isinstance(expr, HirNameRef):
        return (("name:", expr.name),)
    if isinstance(expr, HirCall):
        deref = _stable_ref_deref_call_key(expr)
        return () if deref is None else (deref,)
    if isinstance(expr, HirAttr):
        return (("attr:", _StableSlot(expr.obj), ".", expr.name),)
    if isinstance(expr, HirSubscript):
        return (("sub:", _StableSlot(expr.obj), "[", _StableSlot(expr.index), "]"),)
    if isinstance(expr, HirLiteral):
        literal = _literal_key(expr)
        return () if literal is None else (literal,)
    return ()


def _full_only_forms(expr: HirExpression) -> tuple[_KeyForm, ...]:
    """Return the forms of the full key of ``expr`` that are not stable keys."""

    if isinstance(expr, HirUnaryOp):
        return (("unary:", expr.op, "(", _FullSlot(expr.operand), ")"),)
    if isinstance(expr, HirBinOp):
        return (
            (
                "bin:",
                expr.op,
                "(",
                _FullSlot(expr.left),
                ",",
                _FullSlot(expr.right),
                ")",
            ),
        )
    if isinstance(expr, HirCall):
        return (_call_key_form(expr),)
    if isinstance(expr, HirTernary):
        return (
            (
                "tern:",
                _FullSlot(expr.cond),
                "?",
                _FullSlot(expr.true_val),
                ":",
                _FullSlot(expr.false_val),
            ),
        )
    if isinstance(expr, HirTupleLiteral):
        return (_joined_key_form("tuple:(", expr.elements, ")"),)
    if isinstance(expr, HirRefExpr):
        return (
            (
                "ref:",
                _FullSlot(expr.target),
            ),
        )
    if isinstance(expr, HirCrefExpr):
        return (
            (
                "cref:",
                _FullSlot(expr.target),
            ),
        )
    if isinstance(expr, HirVrefExpr):
        return (
            (
                "vref:",
                _type_identity_text(expr.target_type),
                "(",
                _FullSlot(expr.target),
                ")",
            ),
        )
    if isinstance(expr, HirUnsafeCastExpr):
        return (
            (
                "unsafe_cast:",
                _type_identity_text(expr.target_type),
                "(",
                _FullSlot(expr.value),
                ")",
            ),
        )
    if isinstance(expr, HirIsinstance):
        return (
            ("isinstance:", _FullSlot(expr.expr), ",", _type_identity_text(expr.type)),
        )
    if isinstance(expr, HirHasattr):
        return (("hasattr:", _FullSlot(expr.obj), ",", repr(expr.name)),)
    if isinstance(expr, HirTypeExpr):
        return (
            (
                "type:",
                _FullSlot(expr.expr),
            ),
        )
    if isinstance(expr, HirVariantConsExpr):
        return (
            (
                "variant:",
                _type_identity_text(expr.variant_type),
                "(",
                _FullSlot(expr.value),
                ")",
            ),
        )
    if isinstance(expr, HirArrayConsExpr):
        array = _array_key_form(expr)
        return () if array is None else (array,)
    return ()


def _stable_ref_deref_call_key(expr: HirCall) -> _KeyForm | None:
    """Return the form of the stable key of a call that only dereferences a callable."""

    if expr.args or expr.kwargs:
        return None
    callee_type = expr.callee.resolved_type
    if not isinstance(callee_type, (HirRefType, HirCrefType)):
        return None
    return ("deref:", _StableSlot(expr.callee), "()")


def _call_key_form(expr: HirCall) -> _KeyForm:
    """Return the form of the key of a call: its callee, its arguments, its keywords."""

    parts: list[_KeyPart] = ["call:", _FullSlot(expr.callee), "("]
    for index, arg in enumerate(expr.args):
        if index:
            parts.append(",")
        parts.append(_FullSlot(arg))
    parts.append(";")
    for index, name in enumerate(sorted(expr.kwargs)):
        if index:
            parts.append(",")
        parts.extend((f"{name}=", _FullSlot(expr.kwargs[name])))
    parts.append(")")
    return tuple(parts)


def _joined_key_form(
    prefix: str, exprs: Sequence[HirExpression], suffix: str
) -> _KeyForm:
    """Return the form of a key that joins the keys of ``exprs`` with commas."""

    parts: list[_KeyPart] = [prefix]
    for index, item in enumerate(exprs):
        if index:
            parts.append(",")
        parts.append(_FullSlot(item))
    parts.append(suffix)
    return tuple(parts)


def _array_key_form(expr: HirArrayConsExpr) -> _KeyForm | None:
    """Return the form of the key of an array constructor, or ``None`` for an unknown size."""

    size = expr.size
    if isinstance(size, HirExpression):
        size_part: _KeyPart = _FullSlot(size)
    elif isinstance(size, int | str):
        size_part = str(size)
    else:
        return None
    parts: list[_KeyPart] = [
        "array:",
        _type_identity_text(expr.element_type),
        "[",
        size_part,
        "](",
    ]
    for index, element in enumerate(expr.elements):
        if index:
            parts.append(",")
        parts.append(_FullSlot(element))
    parts.append(")")
    return tuple(parts)


def _literal_key(expr: HirLiteral) -> _KeyForm | None:
    """Return the form of the key of a literal of a primitive kind."""

    if expr.kind in {"int", "float", "str", "bool", "none"}:
        return ("lit:", expr.kind, ":", repr(expr.value))
    return None


def _type_identity_text(typ: HirType) -> str:
    return semantic_type_key(typ).stable_text()


def _leading_texts(forms: Sequence[_KeyForm]) -> tuple[str, ...] | None:
    """Return the first text of every form, or ``None`` when one starts with a slot.

    A key of an expression starts with the first text of one of its forms, unless the key is
    the key of a fallback expression, which can start with anything.
    """

    texts: set[str] = set()
    for form in forms:
        first = form[0]
        if not isinstance(first, str):
            return None
        texts.add(first)
    return tuple(sorted(texts))


def _matches_forms(forms: Sequence[_KeyForm], structure: _KeyStructure) -> bool:
    """Return whether the key that ``forms`` give an expression is the key of ``structure``.

    The forms are tried in order, and the first one that has a key gives the key of the
    expression. A later form therefore matches only when every form before it has no key.
    Those keys are then built, which costs time in a deep expression. It happens only for a
    call that dereferences a callable and whose call form matches, so the cost is that of the
    key of its callee.
    """

    for index, form in enumerate(forms):
        if _matches_form(form, structure) and all(
            _build_key(earlier) is None for earlier in forms[:index]
        ):
            return True
    return False


def _matches_form(form: _KeyForm, structure: _KeyStructure) -> bool:
    """Return whether ``form`` filled in part by part gives the key of ``structure``."""

    if len(form) == 1 and not isinstance(form[0], str):
        # A form of one slot has the key of that slot as it is (see ``_build_key``).
        return _matches_slot(form[0], structure)
    if len(form) != len(structure):
        return False
    for part, item in zip(form, structure, strict=True):
        if isinstance(part, str):
            if part != item:
                return False
        elif not isinstance(item, tuple) or not _matches_slot(part, item):
            return False
    return True


def _matches_slot(slot: _StableSlot | _FullSlot, structure: _KeyStructure) -> bool:
    """Return whether the key of the expression of a slot has ``structure``."""

    if isinstance(slot, _StableSlot):
        forms = _stable_forms(slot.expr)
    else:
        forms = _full_forms(slot.expr)
    return bool(forms) and _matches_forms(forms, structure)
