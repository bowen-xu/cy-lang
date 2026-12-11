"""Verify that namespace aliases from plain and decorated imports reach HIR."""

from __future__ import annotations

import unittest

from cyc.grammar.lexer import parse
from cyc.hir.builder import HirBuilder
from cyc.hir.nodes import HirModule


class NamespaceImportAliasBuilderTests(unittest.TestCase):
    """Both CST rules should preserve the same explicit alias."""

    def test_namespace_alias_and_unaliased_imports(self) -> None:
        for decorated in (False, True):
            for module_name, alias in (
                ("dep", None),
                ("dep", "local"),
                ("pkg.math", "math_alias"),
                ("pkg.math", None),
            ):
                with self.subTest(decorated=decorated, module=module_name, alias=alias):
                    source = "@overload\n" if decorated else ""
                    source += f"import {module_name}"
                    if alias is not None:
                        source += f" as {alias}"
                    source += "\n"
                    module = HirBuilder("main").visit(parse(source))
                    self.assertIsInstance(module, HirModule)
                    assert isinstance(module, HirModule)
                    self.assertEqual(len(module.imports), 1)
                    imported = module.imports[0]
                    self.assertTrue(imported.is_namespace_import)
                    self.assertEqual(imported.module, module_name)
                    self.assertEqual(imported.names, [(module_name, alias)])
                    self.assertEqual(
                        imported.decorators, ["overload"] if decorated else []
                    )
