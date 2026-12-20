"""Looking a MIR local up by name returns the first match without rescanning the function."""

from __future__ import annotations

import unittest
from typing import ClassVar, cast

from cyc.mir.ir import MirFunction, MirVar

__all__: list[str] = ["LocalLookupTests"]


class _NameProbe:
    """Stand-in for a MIR variable that counts how often its name is read."""

    _name: str

    name_reads: ClassVar[int] = 0

    def __init__(self, name: str) -> None:
        self._name = name

    @property
    def name(self) -> str:
        """Return the name and count the read."""

        _NameProbe.name_reads += 1
        return self._name


class LocalLookupTests(unittest.TestCase):
    """Check ``MirFunction.local_by_name``."""

    def test_lookup_returns_the_first_local_with_that_name(self) -> None:
        function = MirFunction(name="lookup")
        first = MirVar(name="%slot")
        second = MirVar(name="%slot")
        function.locals.append(first)
        function.locals.append(second)

        self.assertIs(function.local_by_name("%slot"), first)
        self.assertIsNone(function.local_by_name("%absent"))

    def test_lookup_follows_later_changes_to_the_local_list(self) -> None:
        # Landing-pad builders append to ``locals`` directly, so the index may not assume that
        # only ``new_var`` grows the list.
        function = MirFunction(name="lookup")
        created = function.new_var("slot")
        self.assertIs(function.local_by_name(created.name), created)

        appended = MirVar(name="%appended")
        function.locals.append(appended)
        function.locals.extend([MirVar(name="%extended")])
        self.assertIs(function.local_by_name("%appended"), appended)
        self.assertIsNotNone(function.local_by_name("%extended"))

        replacement = MirVar(name=created.name)
        function.locals[0] = replacement
        self.assertIs(function.local_by_name(created.name), replacement)

        _ = function.locals.pop()
        _ = function.locals.pop()
        later = MirVar(name="%appended")
        function.locals.append(later)
        self.assertIs(function.local_by_name("%appended"), later)

    def test_lookups_do_not_read_registered_names_again(self) -> None:
        # Cleanup emission resolves the storage of every guarded value by name, and entry
        # slots such as container literals are not in the variable map. Scanning the list for
        # each of them reads the name of every earlier local once per lookup.
        function = MirFunction(name="lookup")
        # A lookup reads nothing but the name of a local, so stand-ins that count those reads
        # observe it without changing its result.
        function.locals = cast(
            list[MirVar], [_NameProbe(f"%slot{index}") for index in range(300)]
        )
        _NameProbe.name_reads = 0
        first = function.local_by_name("%slot0")
        self.assertIsNotNone(first)
        self.assertLessEqual(_NameProbe.name_reads, 300)

        _NameProbe.name_reads = 0
        for _ in range(200):
            self.assertIs(function.local_by_name("%slot0"), first)
            self.assertIsNone(function.local_by_name("%absent"))
        self.assertEqual(_NameProbe.name_reads, 0)


if __name__ == "__main__":
    unittest.main()
