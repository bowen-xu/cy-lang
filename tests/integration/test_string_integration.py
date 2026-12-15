import unittest
from functools import partial

from cyc.support import jit_execute, link_support_into_module, reset_jit_state
from tests.integration.ref_model_helpers import compile_source as _compile_source
from tests.unit.codegen_ir_helpers import create_test_ir_backend_provider


# String tests include typed-pointer GEP/primitive IR shape assertions.
compile_source = partial(
    _compile_source,
    ir_backend_provider=create_test_ir_backend_provider(),
)


class StringIntegrationTests(unittest.TestCase):
    def setUp(self):
        reset_jit_state()

    @classmethod
    def tearDownClass(cls):
        reset_jit_state()

    def test_str_byte_api_uses_utf8_byte_offsets(self):
        module, ir = compile_source("""
            def main() -> int64:
                s = "AéB"
                view = s.byte_slice(1, 3)
                return len(s) * 10000 + s.byte_at(0) * 100 + view.byte_at(0) + len(view)
        """)

        self.assertIn("str__byte_at", ir)
        self.assertIn("str__byte_slice", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_byte_api"), 46697)

    def test_str_codepoint_api_decodes_utf8_scalar_values(self):
        module, ir = compile_source("""
            def main() -> int64:
                s = "AéB"
                return s.codepoint_len() * 100000 + s.codepoint_at(0) * 1000 + s.codepoint_at(1)
        """)

        self.assertIn("std__str__codepoint_at", ir)
        self.assertIn("std__str__codepoint_len", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_codepoint_api"), 365233)

    def test_str_grapheme_len_merges_common_clusters(self):
        module, ir = compile_source("""
            def main() -> int64:
                composed = "ä"
                flag = "🇦🇧🇨"
                zwj = "😀‍😀"
                return composed.grapheme_len() * 100 + flag.grapheme_len() * 10 + zwj.grapheme_len()
        """)

        self.assertIn("std__str__grapheme_len", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len"), 121)

    def test_cref_str_can_call_readonly_primitive_methods(self):
        module, ir = compile_source("""
            def first_byte(s: cref[str]) -> int64:
                return s.byte_at(0)

            def main() -> int64:
                value = "cy"
                return first_byte(cref(value))
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cref_str_byte_at"), 99)
