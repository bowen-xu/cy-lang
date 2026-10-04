"""HIR 类型推断声明分派器的模块边界门禁。"""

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
    """读取目标模块的抽象语法树。"""

    path = _ROOT.joinpath(*module.split(".")).with_suffix(".py")
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _exported_names(tree: ast.Module) -> tuple[str, ...]:
    """读取模块显式声明的公共名称。"""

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
    """验证声明分派拥有独立、窄小且无反向依赖的组合边界。"""

    def test_declaration_module_is_not_in_an_import_scc(self) -> None:
        """声明分派器与 TypeInferrer 不得形成导入环。"""

        result = audit_compiler_dependencies(_ROOT)
        target = {_ROOT_MODULE, _DECLARATION_MODULE}
        offenders = [
            scc.members for scc in result.sccs if target.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_declaration_module_does_not_import_composition_root(self) -> None:
        """职责模块只依赖 HIR 节点，不反向导入 composition root。"""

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
        """TypeInferrer 只装配 semantic session，由 session 持有声明分派器。"""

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
        """跨模块推断只重置同一 session owner，不替换其嵌套状态对象。"""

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
        """模块与声明编排器共享同一 semantic host 与 session owner。"""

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
        """类型别名职责由 session 持有，feature 模块不反向依赖 root。"""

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
        """模块 binding 收集由 session-owned analyzer 隔离。"""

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
        """tuple 类型推断由 session 持有，职责模块不反向依赖 root。"""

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
        """variant target 归一化由 session 持有，职责模块不反向依赖 root。"""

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
        """operator overload 解析由 session 持有，职责模块不反向依赖 root。"""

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
        """cref 绑定与 lvalue 判断由 session 持有，职责模块不反向依赖 root。"""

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
        """raise 分析由 session 持有，职责模块不反向依赖 root。"""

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
        """class-value __assign__ 分析由 session 持有，职责模块不反向依赖 root。"""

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
        """new/placement-new 分析由 session 持有，职责模块不反向依赖 root。"""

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
