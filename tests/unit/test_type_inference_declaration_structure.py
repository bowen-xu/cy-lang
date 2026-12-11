"""Module boundary gates for the HIR type inference declaration dispatcher."""

from __future__ import annotations

import ast
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Final, cast

from cyc.hir.nodes import HirModule
from cyc.hir.semantic_analysis.cref_analyzer import CrefInferenceAnalyzer
from cyc.hir.semantic_analysis.class_assign_analyzer import (
    ClassAssignInferenceAnalyzer,
)
from cyc.hir.semantic_analysis.constructor_analyzer import (
    ConstructorInferenceAnalyzer,
)
from cyc.hir.semantic_analysis.exception_analyzer import ExceptionInferenceAnalyzer
from cyc.hir.semantic_analysis.module_binding_analyzer import ModuleBindingAnalyzer
from cyc.hir.semantic_analysis.operator_analyzer import OperatorInferenceAnalyzer
from cyc.hir.semantic_analysis.tuple_type_analyzer import (
    TupleTypeInferenceAnalyzer,
)
from cyc.hir.semantic_analysis.type_alias_analyzer import TypeAliasInferenceAnalyzer
from cyc.hir.semantic_analysis.type_inference import TypeInferrer
from cyc.hir.semantic_analysis.type_inference_session import (
    TypeInferenceSemanticSession,
    TypeInferenceSession,
)
from cyc.hir.semantic_analysis.variant_target_analyzer import VariantTargetAnalyzer
from tools.compiler_dependency_audit import audit_compiler_dependencies

__all__: list[str] = ["TypeInferenceDeclarationStructureTests"]


_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_ROOT_MODULE: Final[str] = "cyc.hir.semantic_analysis.type_inference"
_DECLARATION_MODULE: Final[str] = (
    "cyc.hir.semantic_analysis.type_inference_declarations"
)
_SESSION_MODULE: Final[str] = "cyc.hir.semantic_analysis.type_inference_session"
_TYPE_ALIAS_ANALYZER_MODULE: Final[str] = (
    "cyc.hir.semantic_analysis.type_alias_analyzer"
)
_MODULE_BINDING_ANALYZER_MODULE: Final[str] = (
    "cyc.hir.semantic_analysis.module_binding_analyzer"
)
_OPERATOR_ANALYZER_MODULE: Final[str] = (
    "cyc.hir.semantic_analysis.operator_analyzer"
)
_TUPLE_ANALYZER_MODULE: Final[str] = (
    "cyc.hir.semantic_analysis.tuple_type_analyzer"
)
_VARIANT_TARGET_ANALYZER_MODULE: Final[str] = (
    "cyc.hir.semantic_analysis.variant_target_analyzer"
)
_CREF_ANALYZER_MODULE: Final[str] = "cyc.hir.semantic_analysis.cref_analyzer"
_EXCEPTION_ANALYZER_MODULE: Final[str] = (
    "cyc.hir.semantic_analysis.exception_analyzer"
)
_CLASS_ASSIGN_ANALYZER_MODULE: Final[str] = (
    "cyc.hir.semantic_analysis.class_assign_analyzer"
)
_CONSTRUCTOR_ANALYZER_MODULE: Final[str] = (
    "cyc.hir.semantic_analysis.constructor_analyzer"
)


def _tree(module: str) -> ast.Module:
    """Read the abstract syntax tree of the target module."""

    path = _ROOT.joinpath(*module.split(".")).with_suffix(".py")
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _exported_names(tree: ast.Module) -> tuple[str, ...]:
    """Read the public names explicitly declared by the module."""

    for statement in tree.body:
        if not isinstance(statement, ast.AnnAssign):
            continue
        if not isinstance(statement.target, ast.Name):
            continue
        if statement.target.id != "__all__" or statement.value is None:
            continue
        value = cast(ast.List, statement.value)
        return tuple(cast(str, cast(ast.Constant, item).value) for item in value.elts)
    return ()


class TypeInferenceDeclarationStructureTests(unittest.TestCase):
    """Verify that declaration dispatch has an independent, narrow composition boundary without reverse dependencies."""

    def test_declaration_module_is_not_in_an_import_scc(self) -> None:
        """Declaration dispatcher and TypeInferrer must not form an import cycle."""

        result = audit_compiler_dependencies(_ROOT)
        target = {_ROOT_MODULE, _DECLARATION_MODULE}
        offenders = [
            scc.members for scc in result.sccs if target.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_declaration_module_does_not_import_composition_root(self) -> None:
        """Responsibility modules depend only on HIR nodes and do not back-import the composition root."""

        tree = _tree(_DECLARATION_MODULE)
        imports = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }
        self.assertNotIn(_ROOT_MODULE, imports)
        self.assertEqual(
            (
                "TypeInferenceDeclarationHost",
                "TypeInferenceDeclarationOrchestrator",
                "infer_declaration",
            ),
            _exported_names(tree),
        )

    def test_semantic_session_owns_declaration_orchestrator(self) -> None:
        """TypeInferrer only wires the semantic session, which owns the declaration dispatcher."""

        root_tree = _tree(_ROOT_MODULE)
        imported = {
            alias.name
            for node in ast.walk(root_tree)
            if isinstance(node, ast.ImportFrom)
            for alias in node.names
            if node.module == _SESSION_MODULE
        }
        self.assertIn("TypeInferenceSemanticSession", imported)
        init_calls = {
            node.func.id
            for node in ast.walk(root_tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "TypeInferenceSemanticSession"
        }
        self.assertEqual({"TypeInferenceSemanticSession"}, init_calls)

        session_tree = _tree(_SESSION_MODULE)
        session_imports = {
            alias.name
            for node in ast.walk(session_tree)
            if isinstance(node, ast.ImportFrom)
            for alias in node.names
            if node.module == _DECLARATION_MODULE
        }
        self.assertIn("TypeInferenceDeclarationOrchestrator", session_imports)

    def test_type_inferrer_reuses_one_session_owner_across_resets(self) -> None:
        """Cross-module inference resets only the same session owner without replacing its nested state objects."""

        inferrer = TypeInferrer()
        session = cast(
            TypeInferenceSession, object.__getattribute__(inferrer, "_session")
        )
        state = session.state
        module_session = session.module
        reset = cast(
            Callable[[HirModule], None],
            object.__getattribute__(inferrer, "_reset_inference_session"),
        )

        reset(HirModule("first"))
        reset(HirModule("second"))

        self.assertIs(
            cast(
                TypeInferenceSession,
                object.__getattribute__(inferrer, "_session"),
            ),
            session,
        )
        self.assertIs(session.state, state)
        self.assertIs(session.module, module_session)
        module = module_session.module
        if module is None:
            self.fail("reset did not install a module")
        self.assertEqual("second", module.name)

    def test_semantic_session_owns_both_orchestrators(self) -> None:
        """Module and declaration orchestrators share the same semantic host and session owner."""

        inferrer = TypeInferrer()
        semantic = cast(
            TypeInferenceSemanticSession,
            object.__getattribute__(inferrer, "_semantic_session"),
        )
        self.assertIs(semantic.module_orchestrator.host, inferrer)
        self.assertIs(semantic.declaration_orchestrator.host, inferrer)
        self.assertIs(
            semantic.inference,
            cast(TypeInferenceSession, object.__getattribute__(inferrer, "_session")),
        )

    def test_type_alias_analyzer_is_session_owned_and_root_independent(self) -> None:
        """Type alias handling is owned by the session, and feature modules do not back-depend on root."""

        tree = _tree(_TYPE_ALIAS_ANALYZER_MODULE)
        imports = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }
        self.assertNotIn(_ROOT_MODULE, imports)

        inferrer = TypeInferrer()
        semantic = cast(
            TypeInferenceSemanticSession,
            object.__getattribute__(inferrer, "_semantic_session"),
        )
        self.assertIsInstance(
            semantic.type_alias_analyzer,
            TypeAliasInferenceAnalyzer,
        )
        self.assertIs(semantic.type_alias_analyzer.host, inferrer)

    def test_module_binding_analyzer_is_session_owned_and_root_independent(self) -> None:
        """Module binding collection is isolated by a session-owned analyzer."""

        tree = _tree(_MODULE_BINDING_ANALYZER_MODULE)
        imports = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }
        self.assertNotIn(_ROOT_MODULE, imports)

        inferrer = TypeInferrer()
        semantic = cast(
            TypeInferenceSemanticSession,
            object.__getattribute__(inferrer, "_semantic_session"),
        )
        self.assertIsInstance(
            semantic.binding_analyzer,
            ModuleBindingAnalyzer,
        )
        self.assertIs(
            semantic.binding_analyzer,
            semantic.module_orchestrator.binding_analyzer,
        )

    def test_tuple_analyzer_is_session_owned_and_root_independent(self) -> None:
        """tuple type inference is owned by the session, and responsibility modules do not back-depend on root."""

        tree = _tree(_TUPLE_ANALYZER_MODULE)
        imports = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }
        self.assertNotIn(_ROOT_MODULE, imports)

        inferrer = TypeInferrer()
        semantic = cast(
            TypeInferenceSemanticSession,
            object.__getattribute__(inferrer, "_semantic_session"),
        )
        self.assertIsInstance(
            semantic.tuple_type_analyzer,
            TupleTypeInferenceAnalyzer,
        )
        self.assertIs(semantic.tuple_type_analyzer.host, inferrer)

    def test_variant_target_analyzer_is_session_owned_and_root_independent(self) -> None:
        """variant target normalization is owned by the session, and responsibility modules do not back-depend on root."""

        tree = _tree(_VARIANT_TARGET_ANALYZER_MODULE)
        imports = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }
        self.assertNotIn(_ROOT_MODULE, imports)

        inferrer = TypeInferrer()
        semantic = cast(
            TypeInferenceSemanticSession,
            object.__getattribute__(inferrer, "_semantic_session"),
        )
        self.assertIsInstance(
            semantic.variant_target_analyzer,
            VariantTargetAnalyzer,
        )
        self.assertIs(semantic.variant_target_analyzer.host, inferrer)

    def test_operator_analyzer_is_session_owned_and_root_independent(self) -> None:
        """operator overload resolution is owned by the session, and responsibility modules do not back-depend on root."""

        tree = _tree(_OPERATOR_ANALYZER_MODULE)
        imports = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }
        self.assertNotIn(_ROOT_MODULE, imports)

        inferrer = TypeInferrer()
        semantic = cast(
            TypeInferenceSemanticSession,
            object.__getattribute__(inferrer, "_semantic_session"),
        )
        self.assertIsInstance(
            semantic.operator_analyzer,
            OperatorInferenceAnalyzer,
        )
        self.assertIs(semantic.operator_analyzer.host, inferrer)

    def test_cref_analyzer_is_session_owned_and_root_independent(self) -> None:
        """cref binding and lvalue checking are owned by the session, and responsibility modules do not back-depend on root."""

        tree = _tree(_CREF_ANALYZER_MODULE)
        imports = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }
        self.assertNotIn(_ROOT_MODULE, imports)

        inferrer = TypeInferrer()
        semantic = cast(
            TypeInferenceSemanticSession,
            object.__getattribute__(inferrer, "_semantic_session"),
        )
        self.assertIsInstance(semantic.cref_analyzer, CrefInferenceAnalyzer)
        self.assertIs(semantic.cref_analyzer.host, inferrer)

    def test_exception_analyzer_is_session_owned_and_root_independent(self) -> None:
        """raise analysis is owned by the session, and responsibility modules do not back-depend on root."""

        tree = _tree(_EXCEPTION_ANALYZER_MODULE)
        imports = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }
        self.assertNotIn(_ROOT_MODULE, imports)

        inferrer = TypeInferrer()
        semantic = cast(
            TypeInferenceSemanticSession,
            object.__getattribute__(inferrer, "_semantic_session"),
        )
        self.assertIsInstance(
            semantic.exception_analyzer,
            ExceptionInferenceAnalyzer,
        )
        self.assertIs(semantic.exception_analyzer.host, inferrer)

    def test_class_assign_analyzer_is_session_owned_and_root_independent(self) -> None:
        """class-value __assign__ analysis is owned by the session, and responsibility modules do not back-depend on root."""

        tree = _tree(_CLASS_ASSIGN_ANALYZER_MODULE)
        imports = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }
        self.assertNotIn(_ROOT_MODULE, imports)

        inferrer = TypeInferrer()
        semantic = cast(
            TypeInferenceSemanticSession,
            object.__getattribute__(inferrer, "_semantic_session"),
        )
        self.assertIsInstance(
            semantic.class_assign_analyzer,
            ClassAssignInferenceAnalyzer,
        )
        self.assertIs(semantic.class_assign_analyzer.host, inferrer)

    def test_constructor_analyzer_is_session_owned_and_root_independent(self) -> None:
        """new/placement-new analysis is owned by the session, and responsibility modules do not back-depend on root."""

        tree = _tree(_CONSTRUCTOR_ANALYZER_MODULE)
        imports = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }
        self.assertNotIn(_ROOT_MODULE, imports)

        inferrer = TypeInferrer()
        semantic = cast(
            TypeInferenceSemanticSession,
            object.__getattribute__(inferrer, "_semantic_session"),
        )
        self.assertIsInstance(
            semantic.constructor_analyzer,
            ConstructorInferenceAnalyzer,
        )
        self.assertIs(semantic.constructor_analyzer.host, inferrer)


if __name__ == "__main__":
    _ = unittest.main()
