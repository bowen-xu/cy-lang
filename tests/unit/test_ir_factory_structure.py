"""IR factory 模块依赖方向的静态回归测试。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path


_CODEGEN_ROOT = Path(__file__).resolve().parents[2] / "cyc" / "codegen"
_FACTORY_MODULE = "cyc.codegen.ir_factory"
_TYPE_FACTORY_MODULE = "cyc.codegen._ir_factory_types"
_NUMERIC_BUILDER_MODULE = "cyc.codegen._ir_factory_builder_numeric"
_PROVIDER_ACCESS_MODULE = "cyc.codegen._ir_factory_provider"
_PROVIDER_CONTRACT_MODULE = "cyc.codegen.ir_backend_provider"
_PROVIDER_CAPABILITY_FILES = (
    "_ir_factory_builder_numeric.py",
    "_ir_factory_constants.py",
    "_ir_factory_eh.py",
    "_ir_factory_modules.py",
    "_ir_factory_types.py",
)
_CAPABILITY_FILES = ("_ir_factory_builder.py", *_PROVIDER_CAPABILITY_FILES)


def _imported_modules(path: Path) -> frozenset[str]:
    """返回目标 codegen 模块的绝对导入名称集合。"""

    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            if node.level == 1:
                modules.add(f"cyc.codegen.{node.module}")
            elif node.level == 0:
                modules.add(node.module)
    return frozenset(modules)


class IRFactoryStructureTests(unittest.TestCase):
    """验证 factory facade 与 capability 实现保持单向依赖。"""

    def test_capability_fragments_do_not_import_facade(self) -> None:
        for filename in _CAPABILITY_FILES:
            with self.subTest(filename=filename):
                fragment_imports = _imported_modules(_CODEGEN_ROOT / filename)
                self.assertNotIn(_FACTORY_MODULE, fragment_imports)

    def test_capability_foundations_point_toward_provider_access(self) -> None:
        for filename in _PROVIDER_CAPABILITY_FILES:
            with self.subTest(filename=filename):
                fragment_imports = _imported_modules(_CODEGEN_ROOT / filename)
                self.assertIn(_PROVIDER_ACCESS_MODULE, fragment_imports)

        builder_imports = _imported_modules(_CODEGEN_ROOT / "_ir_factory_builder.py")
        self.assertIn(_NUMERIC_BUILDER_MODULE, builder_imports)

    def test_provider_access_depends_on_backend_contract_without_facade(self) -> None:
        provider_access_imports = _imported_modules(_CODEGEN_ROOT / "_ir_factory_provider.py")

        self.assertIn(_PROVIDER_CONTRACT_MODULE, provider_access_imports)
        self.assertNotIn(_FACTORY_MODULE, provider_access_imports)

    def test_factory_and_type_factory_do_not_form_a_cycle(self) -> None:
        factory_imports = _imported_modules(_CODEGEN_ROOT / "ir_factory.py")
        type_factory_imports = _imported_modules(_CODEGEN_ROOT / "_ir_factory_types.py")

        self.assertIn(_TYPE_FACTORY_MODULE, factory_imports)
        self.assertNotIn(_FACTORY_MODULE, type_factory_imports)


if __name__ == "__main__":
    unittest.main()
