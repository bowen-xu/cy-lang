"""Verify the memo that keeps a value read from the class tables of a module lowering."""

from __future__ import annotations

from cyc.hir.nodes import HirClass
from cyc.mir.function_contract import ClassTableMemo


def test_a_value_is_used_again_while_both_tables_are_unchanged() -> None:
    """The value is returned for the tables it was read from, as long as neither grew."""

    classes = {"Base": HirClass(name="Base")}
    fields = {"Base": {"value": 0}}
    memo: ClassTableMemo[str] = ClassTableMemo()

    assert memo.value_for(classes, fields) is None
    memo.read(classes, fields, "names")
    assert memo.value_for(classes, fields) == "names"


def test_a_value_is_dropped_when_a_table_is_replaced_or_grows() -> None:
    """Another module's tables, or a class or field added to these, make the value stale."""

    classes = {"Base": HirClass(name="Base")}
    fields = {"Base": {"value": 0}}
    memo: ClassTableMemo[str] = ClassTableMemo()
    memo.read(classes, fields, "names")

    # The tables of another module, with the same sizes.
    assert memo.value_for(dict(classes), fields) is None
    assert memo.value_for(classes, dict(fields)) is None

    classes["Derived"] = HirClass(name="Derived")
    assert memo.value_for(classes, fields) is None

    memo.read(classes, fields, "names")
    fields["Derived"] = {"value": 1}
    assert memo.value_for(classes, fields) is None
