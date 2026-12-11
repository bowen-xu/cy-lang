"""Regression tests for cross-function global environments during TypeFlow module initialization."""

from __future__ import annotations

import unittest

from typeflow import (
    Assign,
    ClassDef,
    FunctionDef,
    FunctionParam,
    GlobalDecl,
    Literal,
    ModuleDef,
    Name,
    NewObject,
    Return,
    TypeFlowEngine,
    VarDecl,
)


class TypeFlowModuleInitializationTests(unittest.TestCase):
    """Verify that module-init calls inherit only the already-established module global environment."""

    def test_imported_global_constructor_sees_prior_global_declarations(self) -> None:
        box = ClassDef(
            "Box",
            module="dep",
            methods=(
                FunctionDef(
                    "__init__",
                    params=(FunctionParam("self", "Box"),),
                    body=(
                        GlobalDecl(("released",)),
                        Assign("released", Literal(17)),
                    ),
                    return_annotation="NoneType",
                    module="dep",
                ),
            ),
        )
        dependency = ModuleDef(
            name="dep",
            globals=(
                VarDecl("released", Literal(0), annotation="int64"),
                VarDecl("global_box", NewObject("Box"), annotation="Box"),
            ),
        )
        importer = ModuleDef(
            name="case",
            imports=("dep",),
            import_symbols={"released": "dep.released"},
        )

        result = TypeFlowEngine(
            modules=(dependency, importer),
            classes=(box,),
        ).analyze_module("case", [Return(Name("released"))])

        self.assertEqual(result.return_type, "int64")


if __name__ == "__main__":
    unittest.main()
