"""LLVM IR 文本匹配工具测试。"""

import unittest

from tests.llvm_ir_assertions import (
    extract_ir_function,
    ir_symbol_pattern,
    normalize_ir_identifiers,
)


class LLVMIRAssertionHelperTests(unittest.TestCase):
    """验证 helper 只消除非语义格式差异。"""

    def test_normalizes_quoted_global_and_local_identifiers(self) -> None:
        ir = 'define i64 @"main"(i64 %"value") { ret i64 %"value" }'

        self.assertEqual(
            normalize_ir_identifiers(ir),
            "define i64 @main(i64 %value) { ret i64 %value }",
        )

    def test_symbol_pattern_accepts_quoted_and_bare_names(self) -> None:
        pattern = ir_symbol_pattern("main")

        self.assertRegex("define i64 @main()", pattern)
        self.assertRegex('define i64 @"main"()', pattern)

    def test_extracts_only_requested_function(self) -> None:
        ir = (
            "define i64 @first() {\n  ret i64 1\n}\n\n"
            'define i64 @"second"() {\n  ret i64 2\n}\n'
        )

        function_ir = extract_ir_function(ir, "first")

        self.assertIn("ret i64 1", function_ir)
        self.assertNotIn("second", function_ir)

    def test_missing_function_has_contextual_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "missing LLVM function definition: absent"):
            extract_ir_function("define void @main() { ret void }", "absent")


if __name__ == "__main__":
    unittest.main()
