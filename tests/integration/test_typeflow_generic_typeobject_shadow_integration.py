"""验证 TypeFlow 优先采用语义阶段解析的泛型类型对象。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_ROOT = Path(__file__).resolve().parents[2]


class GenericTypeObjectShadowTests(unittest.TestCase):
    """具体泛型类型不应被调用者的同名变量遮蔽。"""

    def test_function_and_class_instantiations_use_concrete_type_objects(self) -> None:
        source = """\
def zero[T](seed: T, value: T = T()) -> T:
    return value
class Box[T]:
    value: T
    def __init__(self, value: T = T()):
        self.value = value
def caller(T: str) -> int64:
    a = Box[bool]()
    b = Box[int64]()
    if a.value or zero(True):
        return 1
    return b.value + zero(3) + 42
def main() -> int64:
    return caller("shadow")
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "main.cy"
            _ = path.write_text(source, encoding="utf-8")
            for gate in ("off", "audit"):
                with self.subTest(gate=gate):
                    ir = compile_file(
                        str(path),
                        search_paths=[tmp, str(_ROOT)],
                        compiled={},
                        typeflow_return_gate=gate,
                    )
                    result = run_linked_main_result_isolated(
                        ir, module_name="typeobject_shadow"
                    )
                    self.assertEqual(result.returncode, 42, result.stderr)
                    self.assertFalse(result.stderr)
