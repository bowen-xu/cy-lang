"""HIR 语义推断共享 host 的结构门禁。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final

from cyc.hir.semantic_analysis.call_expression_host import (
    CallExpressionInferenceMixinBase,
)
from cyc.hir.semantic_analysis.generic_call_host import GenericCallInferenceMixinBase
from cyc.hir.semantic_analysis.protocol_host import ProtocolInferenceMixinBase
from cyc.hir.semantic_analysis.semantic_inference_host import (
    SemanticInferenceHostBase,
)
from cyc.hir.semantic_analysis.type_check_host import TypeCheckMixinBase

__all__: list[str] = ["SemanticInferenceHostStructureTests"]


_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_PACKAGE_PATH: Final[Path] = _ROOT / "cyc" / "hir" / "semantic_analysis"
_SHARED_METHODS: Final[frozenset[str]] = frozenset(
    {"_check_assignable", "_infer_expr", "_replace_class_bindings", "_resolve_type"}
)
_FEATURE_HOSTS: Final[tuple[str, ...]] = (
    "call_expression_host",
    "generic_call_host",
    "protocol_host",
    "type_check_host",
)


def _host_class(module_name: str) -> ast.ClassDef:
    """读取 host stub 中唯一的公开契约类。"""

    path = _PACKAGE_PATH / f"{module_name}.pyi"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return next(statement for statement in tree.body if isinstance(statement, ast.ClassDef))


def _contract_method_names(host: ast.ClassDef) -> set[str]:
    """返回非 property accessor 的静态 contract 方法名。"""

    names: set[str] = set()
    for statement in host.body:
        if not isinstance(statement, ast.FunctionDef):
            continue
        if any(
            isinstance(decorator, ast.Name)
            and decorator.id == "property"
            or isinstance(decorator, ast.Attribute)
            and decorator.attr in {"getter", "setter", "deleter"}
            for decorator in statement.decorator_list
        ):
            continue
        names.add(statement.name)
    return names


class SemanticInferenceHostStructureTests(unittest.TestCase):
    """验证共享能力不会再次复制到 feature host。"""

    def test_runtime_hosts_share_one_empty_base(self) -> None:
        """运行时 host 只表达共同边界，不提供或遮蔽推断方法。"""

        feature_hosts = (
            CallExpressionInferenceMixinBase,
            GenericCallInferenceMixinBase,
            ProtocolInferenceMixinBase,
            TypeCheckMixinBase,
        )
        self.assertEqual(
            set(),
            _SHARED_METHODS.intersection(SemanticInferenceHostBase.__dict__),
        )
        for host in feature_hosts:
            with self.subTest(host=host.__name__):
                self.assertIn(SemanticInferenceHostBase, host.__bases__)
                self.assertEqual(set(), _SHARED_METHODS.intersection(host.__dict__))

    def test_static_feature_hosts_do_not_redeclare_shared_methods(self) -> None:
        """共享方法只能由中性 semantic host 声明一次。"""

        shared_host = _host_class("semantic_inference_host")
        shared_methods = _contract_method_names(shared_host)
        self.assertEqual(_SHARED_METHODS, shared_methods)

        for module_name in _FEATURE_HOSTS:
            with self.subTest(module=module_name):
                feature_host = _host_class(module_name)
                base_names = {
                    base.id for base in feature_host.bases if isinstance(base, ast.Name)
                }
                method_names = _contract_method_names(feature_host)
                self.assertIn("SemanticInferenceHostBase", base_names)
                self.assertEqual(set(), _SHARED_METHODS.intersection(method_names))


if __name__ == "__main__":
    _ = unittest.main()
