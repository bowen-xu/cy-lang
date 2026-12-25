"""The modules a root reaches through imports are collected once per inference pass."""

from __future__ import annotations

import unittest
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Final, cast
from unittest import mock

from cyc.hir.module_nodes import HirModule
from cyc.hir.semantic_analysis import function_context
from cyc.hir.semantic_analysis.type_inference_session import (
    TypeInferenceModuleSession,
)

__all__: list[str] = ["ReachableModulesTests"]

_REACHABLE: Final[str] = "_reachable_modules"
_WALK: Final[str] = "_collect_reachable_hir_modules"


class ReachableModulesTests(unittest.TestCase):
    """Check the per-pass cache of import reachability."""

    def test_a_root_is_walked_once_per_pass(self) -> None:
        session = TypeInferenceModuleSession()
        root, _ = _graph()

        with _counting_walk() as walk:
            first = _reachable(session, root)
            second = _reachable(session, root)

        self.assertEqual(walk.call_count, 1)
        self.assertEqual([module.name for module in first], ["root", "imported"])
        self.assertIs(first, second)

    def test_another_root_and_a_new_pass_are_walked_again(self) -> None:
        session = TypeInferenceModuleSession()
        root, imported = _graph()
        _ = _reachable(session, root)
        _ = _reachable(session, imported)

        with _counting_walk() as walk:
            _ = _reachable(session, root)
            _ = _reachable(session, imported)
            self.assertEqual(walk.call_count, 0)

            session.reset(root)

            _ = _reachable(session, root)
            self.assertEqual(walk.call_count, 1)


def _reachable(session: TypeInferenceModuleSession, root: HirModule) -> list[HirModule]:
    """Return the modules ``root`` reaches, through the cache of ``session``."""

    reachable = cast(
        "Callable[[TypeInferenceModuleSession, HirModule], list[HirModule]]",
        getattr(function_context, _REACHABLE),
    )
    return reachable(session, root)


def _counting_walk() -> AbstractContextManager[mock.MagicMock]:
    """Count the walks of the import graph without changing what they return."""

    return mock.patch.object(
        function_context,
        _WALK,
        autospec=True,
        side_effect=getattr(function_context, _WALK),
    )


def _graph() -> tuple[HirModule, HirModule]:
    """Return a root module that imports one module."""

    imported = HirModule(name="imported")
    root = HirModule(name="root")
    root.module_metadata.resolved_import_modules = (imported,)
    return root, imported


if __name__ == "__main__":
    unittest.main()
