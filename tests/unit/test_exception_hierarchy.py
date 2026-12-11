"""Tests for the shared exception class hierarchy matching algorithm."""

from __future__ import annotations

import unittest
from dataclasses import dataclass

from cyc.exceptions import exception_class_matches


@dataclass(frozen=True)
class _ClassNode:
    """Minimal nominal class node used for testing."""

    bases: tuple[str, ...] = ()


def _direct_base_names(class_node: _ClassNode) -> tuple[str, ...]:
    return class_node.bases


class ExceptionClassHierarchyTests(unittest.TestCase):
    """Verify user exception inheritance semantics shared between HIR and MIR."""

    def test_transitive_user_exception_matches_builtin_base(self) -> None:
        classes = {
            "DomainError": _ClassNode(("RuntimeError",)),
            "DetailedError": _ClassNode(("DomainError",)),
        }

        self.assertTrue(
            exception_class_matches(
                "DetailedError",
                "Exception",
                classes,
                _direct_base_names,
            )
        )
        self.assertFalse(
            exception_class_matches(
                "DetailedError",
                "ValueError",
                classes,
                _direct_base_names,
            )
        )

    def test_cycle_without_builtin_base_does_not_match(self) -> None:
        classes = {
            "LeftError": _ClassNode(("RightError",)),
            "RightError": _ClassNode(("LeftError",)),
        }

        self.assertFalse(
            exception_class_matches(
                "LeftError",
                "BaseException",
                classes,
                _direct_base_names,
            )
        )

    def test_missing_class_does_not_match(self) -> None:
        self.assertFalse(
            exception_class_matches(
                "MissingError",
                "BaseException",
                {},
                _direct_base_names,
            )
        )


if __name__ == "__main__":
    unittest.main()
