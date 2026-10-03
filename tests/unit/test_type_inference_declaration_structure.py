"""HIR 类型推断声明分派器的模块边界门禁。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from tools.compiler_dependency_audit import audit_compiler_dependencies

__all__: list[str] = ["TypeInferenceDeclarationStructureTests"]


_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_ROOT_MODULE: Final[str] = "cyc.hir.semantic_analysis.type_inference"
_DECLARATION_MODULE: Final[str] = (
    "cyc.hir.semantic_analysis.type_inference_declarations"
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

    def test_composition_root_installs_declaration_orchestrator(self) -> None:
        """TypeInferrer 只装配分派器并保留兼容入口。"""

        tree = _tree(_ROOT_MODULE)
        imported = {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            for alias in node.names
            if node.module == _DECLARATION_MODULE
        }
        self.assertEqual({"TypeInferenceDeclarationOrchestrator"}, imported)
        init_calls = {
            node.func.id
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "TypeInferenceDeclarationOrchestrator"
        }
        self.assertEqual({"TypeInferenceDeclarationOrchestrator"}, init_calls)


if __name__ == "__main__":
    _ = unittest.main()
