"""Pickling that stores source locations by value and loads them as shared objects."""

from __future__ import annotations

import pickle
import unittest
from typing import Final, cast

from cyc.hir import location_pickle
from cyc.hir.source_location import SYNTHETIC_SOURCE_SPAN, SourcePosition, SourceSpan

__all__: list[str] = ["LocationPickleTests"]

_SPAN: Final[SourceSpan] = SourceSpan(
    start=SourcePosition(line=3, column=1),
    end=SourcePosition(line=3, column=9),
)


class LocationPickleTests(unittest.TestCase):
    def test_what_was_stored_loads_equal(self) -> None:
        value = {"calls": [_SPAN, _SPAN.end, "print"], "name": _SPAN.start}

        self.assertEqual(location_pickle.loads(location_pickle.dumps(value)), value)

    def test_a_location_loads_as_the_object_an_earlier_load_returned(self) -> None:
        first = location_pickle.loads(location_pickle.dumps(_SPAN))
        second = location_pickle.loads(location_pickle.dumps(_SPAN))

        self.assertEqual(first, _SPAN)
        self.assertIsNot(first, _SPAN)
        self.assertIs(first, second)

    def test_a_location_inside_a_value_is_shared_as_well(self) -> None:
        def load_call() -> SourceSpan:
            stored = location_pickle.dumps({"calls": [_SPAN]})
            loaded = cast(dict[str, list[SourceSpan]], location_pickle.loads(stored))
            return loaded["calls"][0]

        self.assertIs(load_call(), load_call())

    def test_the_synthesized_span_loads_as_its_singleton(self) -> None:
        synthesized = SourceSpan(
            start=SourcePosition(line=0, column=0),
            end=SourcePosition(line=0, column=0),
            is_synthetic=True,
        )

        loaded = location_pickle.loads(location_pickle.dumps(synthesized))

        self.assertIs(loaded, SYNTHETIC_SOURCE_SPAN)

    def test_nothing_but_locations_is_shared(self) -> None:
        stored = location_pickle.dumps([_SPAN, ["body"]])

        first = cast(list[object], location_pickle.loads(stored))
        second = cast(list[object], location_pickle.loads(stored))

        self.assertEqual(first, second)
        self.assertIsNot(first, second)
        self.assertIsNot(first[1], second[1])
        self.assertIs(first[0], second[0])

    def test_data_pickled_the_usual_way_loads_as_well(self) -> None:
        loaded = location_pickle.loads(pickle.dumps(_SPAN, protocol=5))

        self.assertEqual(loaded, _SPAN)

    def test_an_identifier_that_names_no_location_is_refused(self) -> None:
        # The last opcode asks for the object before it to be loaded as a shared location.
        for identifier in (
            ("span", 3, 1),
            (),
            "position",
            ("position", 3, 1, 9),
            ("span", 3, 1, 9, "x", False),
            ("span", 3, 1, 9, 2, 0),
            ("elsewhere", 3, 1),
        ):
            with self.subTest(identifier=identifier):
                stored = pickle.dumps(identifier, protocol=5)[:-1] + b"Q."

                with self.assertRaises(pickle.UnpicklingError):
                    _ = location_pickle.loads(stored)


if __name__ == "__main__":
    unittest.main()
