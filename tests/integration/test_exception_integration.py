import os
import re
import signal
import subprocess
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path

from cyc.compiler import CompileError
from cyc.hir.modules import ModuleLoadError
from cyc.hir.nodes import HirFunction, HirTry
from cyc.support import jit_execute, link_support_into_module
from tests.integration.lljit_execution_helpers import run_linked_main, run_linked_main_value
from tests.integration.ref_model_helpers import compile_source as _compile_source
from tests.integration.ref_model_helpers import ir_block, ir_function
from tests.unit.codegen_ir_helpers import create_test_ir_backend_provider


# Step 1: This file exercises exception semantics while verifying fine-grained shapes of legacy typed-pointer IR.
# Step 2: Explicitly inject a test-only provider to pin its IR observation layer; the native opaque-pointer
#         producer continues to be covered by its dedicated tests and the remaining integration suites.
compile_source = partial(
    _compile_source,
    ir_backend_provider=create_test_ir_backend_provider(),
)


def execute_linked_main(ir: str) -> int:
    return run_linked_main(ir, module_name="exception_main")


def execute_linked_main_with_stderr(ir: str) -> tuple[int, str]:
    read_fd, write_fd = os.pipe()
    saved_stderr = os.dup(2)
    try:
        os.dup2(write_fd, 2)
        os.close(write_fd)
        write_fd = -1
        value = run_linked_main(ir, module_name="exception_main")
        os.dup2(saved_stderr, 2)
        os.close(saved_stderr)
        saved_stderr = -1
        with os.fdopen(read_fd, "rb") as reader:
            captured = reader.read().decode("utf-8", errors="replace")
            read_fd = -1
        return value, captured
    finally:
        if saved_stderr != -1:
            os.dup2(saved_stderr, 2)
            os.close(saved_stderr)
        for fd in (read_fd, write_fd):
            if fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass


def execute_linked_main_value(ir: str) -> int:
    return run_linked_main_value(ir, module_name="exception_value")


class ExceptionIntegrationTests(unittest.TestCase):
    def _assert_unraisable_destructor_wrapper(
        self,
        ir: str,
        *,
        expected_stderr: str,
        expected_return: int = 1,
        inner_name: str | None = "inner",
        class_name: str = "Box",
        expected_body_call: str | None = None,
        outer_call: tuple[str, str] | None = None,
    ) -> None:
        del_ir = ir_function(ir, f"{class_name}____del__")
        body_ir = ir_function(ir, f"__cy_dtor_body__{class_name}____del__")
        self.assertIn(f'invoke void @"__cy_dtor_body__{class_name}____del__"', del_ir)
        self.assertIn('call void @"__cy_report_unraisable_exception"', del_ir)
        self.assertNotIn("__cy_legacy_exc_state", del_ir + body_ir)
        self.assertNotIn("call_exc_flag", del_ir + body_ir)
        if inner_name is not None:
            inner_ir = ir_function(ir, inner_name)
            self.assertNotIn(f'define i64 @"{inner_name}"() personality', inner_ir)
            self.assertIn(f'call void @"{class_name}____del__"', inner_ir)
            self.assertNotIn(f'invoke void @"{class_name}____del__"', inner_ir)
            self.assertNotIn("__cy_legacy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
        if expected_body_call is not None:
            self.assertIn(expected_body_call, body_ir)
        if outer_call is not None:
            outer_name, expected_outer_call = outer_call
            outer_ir = ir_function(ir, outer_name)
            self.assertIn(expected_outer_call, outer_ir)
            self.assertNotIn("__cy_legacy_exc_state", outer_ir)
            self.assertNotIn("call_exc_flag", outer_ir)
        value, stderr = execute_linked_main_with_stderr(ir)
        self.assertEqual(value, expected_return)
        self.assertEqual(stderr, expected_stderr)
    def test_str_equality_compares_content(self):
        module, ir = compile_source("""
            def main() -> int64:
                if "bad" == "bad":
                    if "bad" != "good":
                        return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_equality_content"), 1)

    def test_len_supports_str_values(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "hello"
                return len(value) + len("")
        """)

        self.assertIn('@"str____len__"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_len"), 5)

    def test_str_add_concatenates_bytes(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "hello" + " world"
                if value == "hello world":
                    return len(value)
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_add_concat"), 11)

    def test_str_add_concatenates_class_field_value(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self, name: str):
                    self.name = name

                def speak(self) -> str:
                    return "woof " + self.name

            def main() -> int64:
                dog = Dog("cy")
                text = dog.speak()
                if text == "woof cy":
                    return len(text)
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_add_class_field"), 7)

    def test_duck_function_can_infer_str_concat_return(self):
        module, ir = compile_source("""
            def twice(x):
                return x + x

            def main() -> int64:
                value = twice("ha")
                if value == "haha":
                    return len(value)
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_duck_twice_concat"), 4)

    def test_str_byte_at_reads_utf8_byte(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "Az"
                return value.byte_at(0) + value.byte_at(1)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_byte_at"), 187)

    def test_str_byte_slice_returns_borrowed_str_view(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "hello"
                part = value.byte_slice(1, 4)
                if part == "ell":
                    return len(part)
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_byte_slice"), 3)

    def test_str_byte_slice_allows_empty_tail_view(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "hello"
                part = value.byte_slice(5, 5)
                return len(part)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_byte_slice_empty"), 0)

    def test_str_byte_methods_require_int64_indices(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value = "hello"
                    return value.byte_at("0")
            """)

    def test_str_byte_at_out_of_range_emits_runtime_trap(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "hello"
                return value.byte_at(-1)
        """)

        self.assertIn('@"str__byte_at"', ir)
        self.assertIn('call void @"cy_panic_null_ref"()', ir)

    def test_str_byte_slice_invalid_range_emits_runtime_trap(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "hello"
                part = value.byte_slice(4, 2)
                return len(part)
        """)

        self.assertIn('@"str__byte_slice"', ir)
        self.assertIn('call void @"cy_panic_null_ref"()', ir)

    def test_str_codepoint_at_reads_utf8_scalar_from_byte_offset(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "Aé€😀"
                return value.codepoint_at(0) + value.codepoint_at(1) + value.codepoint_at(3) + value.codepoint_at(6)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_codepoint_at"), 137174)

    def test_str_codepoint_len_counts_utf8_scalars(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "Aé€😀"
                return value.codepoint_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_codepoint_len"), 4)

    def test_str_codepoint_methods_work_on_borrowed_byte_slice(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "xé€y"
                part = value.byte_slice(1, 6)
                return part.codepoint_len() * 10000 + part.codepoint_at(0) + part.codepoint_at(2)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_codepoint_slice"), 28597)

    def test_str_codepoint_methods_require_int64_index(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value = "hello"
                    return value.codepoint_at("0")
            """)

    def test_str_codepoint_at_mid_scalar_offset_emits_runtime_trap(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "é"
                return value.codepoint_at(1)
        """)

        self.assertIn('declare i64 @"std__str__codepoint_at"', ir)
        self.assertNotIn('define i64 @"std__str__codepoint_at"', ir)
        linked = link_support_into_module(ir)
        self.assertIn("cy_panic_null_ref", linked)

    def test_str_codepoint_len_truncated_view_emits_runtime_trap(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "é"
                part = value.byte_slice(0, 1)
                return part.codepoint_len()
        """)

        self.assertIn('declare i64 @"std__str__codepoint_len"', ir)
        self.assertNotIn('define i64 @"std__str__codepoint_len"', ir)
        linked = link_support_into_module(ir)
        self.assertIn("cy_panic_null_ref", linked)

    def test_str_grapheme_len_counts_ascii_clusters(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "hello"
                return value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_ascii"), 5)

    def test_str_grapheme_len_merges_combining_marks(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "éö"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_combining"), 42)

    def test_str_grapheme_len_merges_supplementary_variation_selector(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "漢󠄀"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_variation_sup"), 21)

    def test_str_grapheme_len_merges_spacing_marks(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "का"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_spacing_mark"), 21)

    def test_str_grapheme_len_merges_devanagari_virama(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "क्"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_devanagari_virama"), 21)

    def test_str_grapheme_len_merges_devanagari_conjunct(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "क्त"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        self.assertIn('declare i64 @"std__str__grapheme_len"', ir)
        self.assertNotIn('define i64 @"std__str__grapheme_len"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_devanagari_conjunct"), 31)

    def test_str_grapheme_len_merges_indic_conjuncts(self):
        cases = [
            ("bengali", "ক্ত"),
            ("telugu", "క్క"),
            ("malayalam", "ക്ക"),
        ]
        for name, text in cases:
            with self.subTest(name=name):
                module, ir = compile_source(f'''
                    def main() -> int64:
                        value = "{text}"
                        return value.codepoint_len() * 10 + value.grapheme_len()
                ''')

                linked = link_support_into_module(ir)
                self.assertEqual(jit_execute(linked, f"str_grapheme_len_{name}_conjunct"), 31)

    def test_str_grapheme_len_uses_official_incb_data_for_conjuncts(self):
        cases = [
            ("tamil", "க்க"),
            ("kannada", "ಕ್ಕ"),
            ("sinhala", "ක්ක"),
        ]
        for name, text in cases:
            with self.subTest(name=name):
                module, ir = compile_source(f'''
                    def main() -> int64:
                        value = "{text}"
                        return value.codepoint_len() * 10 + value.grapheme_len()
                ''')

                linked = link_support_into_module(ir)
                self.assertEqual(jit_execute(linked, f"str_grapheme_len_{name}_conjunct"), 32)

    def test_str_grapheme_len_merges_indic_conjuncts_with_incb_extend(self):
        cases = [
            ("devanagari_nukta", "क़्त"),
            ("gujarati_nukta", "ક઼્ત"),
        ]
        for name, text in cases:
            with self.subTest(name=name):
                module, ir = compile_source(f'''
                    def main() -> int64:
                        value = "{text}"
                        return value.codepoint_len() * 10 + value.grapheme_len()
                ''')

                linked = link_support_into_module(ir)
                self.assertEqual(jit_execute(linked, f"str_grapheme_len_{name}_conjunct"), 41)

    def test_str_grapheme_len_does_not_extend_incb_beyond_ucd_data(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "ಕ಼್ತ"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_kannada_nukta_conjunct"), 42)

    def test_str_grapheme_len_merges_bengali_virama(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "ক্"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_bengali_virama"), 21)

    def test_str_grapheme_len_merges_tamil_virama(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "க்"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_tamil_virama"), 21)

    def test_str_grapheme_len_merges_gujarati_virama(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "ક્"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_gujarati_virama"), 21)

    def test_str_grapheme_len_merges_gurmukhi_virama(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "ਕ੍"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_gurmukhi_virama"), 21)

    def test_str_grapheme_len_merges_odia_virama(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "କ୍"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_odia_virama"), 21)

    def test_str_grapheme_len_merges_malayalam_virama(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "ക്"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_malayalam_virama"), 21)

    def test_str_grapheme_len_merges_telugu_virama(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "క్"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_telugu_virama"), 21)

    def test_str_grapheme_len_merges_kannada_virama(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "ಕ್"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_kannada_virama"), 21)

    def test_str_grapheme_len_merges_sinhala_virama(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "ක්"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_sinhala_virama"), 21)

    def test_str_grapheme_len_merges_tagalog_vowel_sign(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "ᜃᜒ"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_tagalog_vowel"), 21)

    def test_str_grapheme_len_merges_buginese_vowel_sign(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "ᨀᨗ"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_buginese_vowel"), 21)

    def test_str_grapheme_len_merges_tai_tham_mark(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "ᨠᩘ"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_tai_tham_mark"), 21)

    def test_str_grapheme_len_merges_balinese_virama(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "ᬓ᭄"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_balinese_virama"), 21)

    def test_str_grapheme_len_merges_vedic_tone(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "क᳐"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_vedic_tone"), 21)

    def test_str_grapheme_len_merges_javanese_vowel_sign(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "ꦏꦶ"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_javanese_vowel"), 21)

    def test_str_grapheme_len_merges_additional_brahmic_marks(self):
        cases = [
            ("lepcha_mark", [0x1C00, 0x1C27]),
            ("sundanese_mark", [0x1B8A, 0x1BA2]),
            ("batak_mark", [0x1BC0, 0x1BE8]),
            ("brahmi_mark", [0x11005, 0x11038]),
            ("kaithi_mark", [0x11083, 0x110B0]),
            ("sharada_mark", [0x11183, 0x11127]),
        ]
        for name, codepoints in cases:
            with self.subTest(name=name):
                value = "".join(chr(cp) for cp in codepoints)
                module, ir = compile_source(f"""
                    def main() -> int64:
                        value = "{value}"
                        return value.codepoint_len() * 10 + value.grapheme_len()
                """)

                linked = link_support_into_module(ir)
                self.assertEqual(jit_execute(linked, f"str_grapheme_len_{name}"), 21)

    def test_str_grapheme_len_merges_additional_script_marks(self):
        cases = [
            ("samaritan_mark", [0x0800, 0x0816]),
            ("mandaic_mark", [0x0840, 0x0859]),
            ("ethiopic_mark", [0x12A0, 0x135D]),
            ("mongolian_variation", [0x1820, 0x180B]),
            ("limbu_mark", [0x1900, 0x1920]),
            ("bopomofo_tone", [0x3105, 0x302A]),
            ("kana_voicing_mark", [0x304B, 0x3099]),
            ("cyrillic_combining_mark", [0x0430, 0xA66F]),
        ]
        for name, codepoints in cases:
            with self.subTest(name=name):
                value = "".join(chr(cp) for cp in codepoints)
                module, ir = compile_source(f"""
                    def main() -> int64:
                        value = "{value}"
                        return value.codepoint_len() * 10 + value.grapheme_len()
                """)

                linked = link_support_into_module(ir)
                self.assertEqual(jit_execute(linked, f"str_grapheme_len_{name}"), 21)

    def test_str_grapheme_len_does_not_merge_new_tai_lue_vowel_letter(self):
        value = "".join(chr(cp) for cp in [0x1980, 0x19B0])
        module, ir = compile_source(f"""
            def main() -> int64:
                value = "{value}"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_new_tai_lue_vowel"), 22)

    def test_str_grapheme_len_merges_thai_tone_mark(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "ก้"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_thai_tone"), 21)

    def test_str_grapheme_len_merges_myanmar_asat(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "က်"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_myanmar_asat"), 21)

    def test_str_grapheme_len_merges_khmer_sign(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "ក់"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_khmer_sign"), 21)

    def test_str_grapheme_len_merges_tibetan_vowel_sign(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "ཀཱ"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_tibetan_vowel"), 21)

    def test_str_grapheme_len_merges_arabic_sukun(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "نْ"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_arabic_sukun"), 21)

    def test_str_grapheme_len_merges_hebrew_shin_dot(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "שׁ"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_hebrew_shin_dot"), 21)

    def test_str_grapheme_len_merges_syriac_mark(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "ܒ݁"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_syriac_mark"), 21)

    def test_str_grapheme_len_merges_thaana_vowel(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "ހަ"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_thaana_vowel"), 21)

    def test_str_grapheme_len_merges_crlf_boundary(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "a\\r\\nb"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_crlf"), 43)

    def test_str_grapheme_len_merges_zero_width_non_joiner(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "a‌b"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_zwnj"), 32)

    def test_str_grapheme_len_breaks_after_control_before_extend(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "\\ń"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_control_extend"), 22)

    def test_str_grapheme_len_breaks_around_non_ascii_control(self):
        soft_hyphen = "\u00AD"
        module, ir = compile_source(f"""
            def main() -> int64:
                value = "a{soft_hyphen}́b"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_soft_hyphen"), 44)

    def test_str_grapheme_len_breaks_around_format_control(self):
        zero_width_space = "\u200B"
        module, ir = compile_source(f"""
            def main() -> int64:
                value = "a{zero_width_space}́b"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_zero_width_space"), 44)

    def test_str_grapheme_len_keeps_crlf_but_breaks_after_lf(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "\\r\\ń"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_crlf_extend"), 32)

    def test_str_grapheme_len_merges_hangul_jamo_sequence(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "각"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_hangul_jamo"), 31)

    def test_str_grapheme_len_merges_hangul_syllable_and_trailing_jamo(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "각"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_hangul_syllable"), 21)

    def test_str_grapheme_len_merges_prepend_with_following_scalar(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "؀A"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_prepend"), 21)

    def test_str_grapheme_len_merges_supplementary_prepend_with_following_scalar(self):
        sharada_prepend = "\U000111C2"
        module, ir = compile_source(f"""
            def main() -> int64:
                value = "{sharada_prepend}A"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_supplementary_prepend"), 21)

    def test_str_grapheme_len_merges_zwj_emoji_sequence(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "👨‍👩"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        self.assertIn('declare i64 @"std__str__grapheme_len"', ir)
        self.assertNotIn('define i64 @"std__str__grapheme_len"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_zwj"), 31)

    def test_str_grapheme_len_merges_emoji_modifier_before_zwj_sequence(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "👨🏻‍👩"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_emoji_modifier_zwj"), 41)

    def test_str_grapheme_len_does_not_merge_plain_scalar_after_zwj(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "a‍b"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_plain_zwj"), 32)

    def test_str_grapheme_len_pairs_regional_indicator_flags(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "🇨🇳"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_flag"), 21)

    def test_str_grapheme_len_starts_new_cluster_after_regional_indicator_pair(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "🇨🇳🇺"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_odd_flag"), 32)

    def test_str_grapheme_len_breaks_regional_indicator_after_extend(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "🇦̈🇦"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_ri_extend_ri"), 32)

    def test_str_grapheme_len_merges_emoji_tag_sequence(self):
        tag_flag = "".join(chr(cp) for cp in [
            0x1F3F4,
            0xE0067,
            0xE0062,
            0xE0073,
            0xE0063,
            0xE0074,
            0xE007F,
        ])
        module, ir = compile_source(f"""
            def main() -> int64:
                value = "{tag_flag}"
                return value.codepoint_len() * 10 + value.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_tag_flag"), 71)

    def test_str_grapheme_len_works_on_borrowed_byte_slice(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "xéy"
                part = value.byte_slice(1, 4)
                return part.codepoint_len() * 10 + part.grapheme_len()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_grapheme_len_slice"), 21)

    def test_str_grapheme_len_rejects_arguments(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value = "hello"
                    return value.grapheme_len(0)
            """)

    def test_str_subscript_read_is_rejected(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value = "hello"
                    return value[0]
            """)

    def test_str_subscript_assignment_is_rejected(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value = "hello"
                    value[0] = "H"
                    return 0
            """)

    def test_str_slice_read_is_rejected(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value = "hello"
                    part = value[1:3]
                    return len(part)
            """)

    def test_str_slice_assignment_is_rejected(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value = "hello"
                    value[1:3] = "yy"
                    return 0
            """)

    def test_except_message_field_supports_len(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError("bad")
                    return 0
                except ValueError as e:
                    return len(e.message)
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 3)

    def test_len_rejects_exception_record_without_message_field(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    try:
                        raise ValueError("bad")
                    except ValueError as e:
                        return len(e)
                    return 0
            """)

    def test_exception_record_does_not_compare_as_message_string(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    try:
                        raise ValueError("bad")
                    except ValueError as e:
                        if e == "bad":
                            return 1
                    return 0
            """)

    def test_try_requires_except_or_finally_clause(self):
        with self.assertRaisesRegex(ModuleLoadError, "try statement requires at least one except or finally clause"):
            compile_source("""
                def main() -> int64:
                    try:
                        return 1
                    return 0
            """)

    def test_except_binding_message_field_is_readonly(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    try:
                        raise ValueError("bad")
                    except ValueError as e:
                        e.message = "good"
                    return 0
            """)

    def test_except_binding_type_id_field_is_readonly(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    try:
                        raise ValueError("bad")
                    except ValueError as e:
                        e.type_id = 0
                    return 0
            """)

    def test_except_binding_payload_field_is_readonly_in_destructure(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    try:
                        raise ValueError("bad")
                    except ValueError as e:
                        e.payload, other = None, 1
                    return 0
            """)

    def test_exception_record_copy_exposes_state_fields(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError("bad")
                except ValueError as e:
                    copy = e
                    total = len(copy.message)
                    if copy.type_id == type(ValueError):
                        total = total + 10
                    if copy.payload == None:
                        total = total + 100
                    return total
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 113)

    def test_exception_record_copy_type_uses_recorded_exception_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError("bad")
                except Exception as e:
                    copy = e
                    if type(copy) == type(ValueError):
                        return 1
                    return 0
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 1)

    def test_exception_record_parameter_isinstance_uses_recorded_exception_type(self):
        module, ir = compile_source("""
            def check(e: ExceptionRecord) -> int64:
                total = 0
                if isinstance(e, RuntimeError):
                    total = total + 1
                if isinstance(e, Exception):
                    total = total + 10
                if not isinstance(e, ValueError):
                    total = total + 100
                return total

            def main() -> int64:
                try:
                    raise RuntimeError("bad")
                except BaseException as e:
                    copy = e
                    return check(copy)
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 111)

    def test_exception_record_copy_payload_can_recover_user_exception_object(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                try:
                    raise MyError(51)
                except Exception as e:
                    copy = e
                    p = ref[MyError].unsafe_cast(copy.payload)
                    return p().code
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 51)

    def test_exception_record_parameter_payload_can_recover_user_exception_object(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def read_payload(e: ExceptionRecord) -> int64:
                p = ref[MyError].unsafe_cast(e.payload)
                return p().code

            def main() -> int64:
                try:
                    raise MyError(53)
                except BaseException as e:
                    return read_payload(e)
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 53)

    def test_exception_record_copy_message_field_is_readonly(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    try:
                        raise ValueError("bad")
                    except ValueError as e:
                        copy = e
                        copy.message = "good"
                    return 0
            """)

    def test_exception_record_copy_type_id_field_is_readonly_in_destructure(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    try:
                        raise ValueError("bad")
                    except ValueError as e:
                        copy = e
                        copy.type_id, other = 0, 1
                    return 0
            """)

    def test_uncaught_stop_iteration_outside_for_lowers_to_zero_cost_throw(self):
        module, ir = compile_source("""
            def main() -> int64:
                raise StopIteration
                return 0
        """)

        main_ir = ir_function(ir, "main")
        self.assertIn('%"throw_exc_obj" = alloca {i64, {i8*, i64}, i8*}', main_ir)
        self.assertIn('%"throw_exc_obj_type"', main_ir)
        self.assertIn('%"throw_exc_obj_message"', main_ir)
        self.assertIn('%"throw_exc_obj_payload"', main_ir)
        self.assertIn('invoke void @"cy_throw"(i8* %', main_ir)
        self.assertIn('unwind label %"main_uncaught_landing"', main_ir)
        self.assertIn("main_uncaught_landing:", main_ir)
        uncaught_block = ir_block(main_ir, "main_uncaught_trap")
        self.assertIn('invoke void @"cy_rethrow"', uncaught_block)
        self.assertNotIn('call void @"cy_panic_null_ref"()', uncaught_block)
        self.assertNotIn('call void @"cy_throw"(i8* null)', main_ir)
        self.assertIn('unreachable', main_ir)
        self.assertNotIn('ret i64 0', ir)

    def test_uncaught_builtin_exception_lowers_to_zero_cost_throw(self):
        module, ir = compile_source("""
            def main() -> int64:
                raise ValueError()
                return 0
        """)

        main_ir = ir_function(ir, "main")
        self.assertIn('%"throw_exc_obj" = alloca {i64, {i8*, i64}, i8*}', main_ir)
        self.assertIn('%"throw_exc_obj_type"', main_ir)
        self.assertIn('%"throw_exc_obj_message"', main_ir)
        self.assertIn('%"throw_exc_obj_payload"', main_ir)
        self.assertIn('invoke void @"cy_throw"(i8* %', main_ir)
        self.assertIn('unwind label %"main_uncaught_landing"', main_ir)
        self.assertIn("main_uncaught_landing:", main_ir)
        uncaught_block = ir_block(main_ir, "main_uncaught_trap")
        self.assertIn('invoke void @"cy_rethrow"', uncaught_block)
        self.assertNotIn('call void @"cy_panic_null_ref"()', uncaught_block)
        self.assertNotIn('call void @"cy_throw"(i8* null)', main_ir)
        self.assertIn('unreachable', main_ir)
        self.assertNotIn('ret i64 0', ir)

    def test_try_except_runs_except_and_skips_statements_after_raise(self):
        module, ir = compile_source("""
            def main() -> int64:
                total = 1
                try:
                    total = total + 10
                    raise StopIteration
                    total = total + 100
                except StopIteration:
                    total = total + 1000
                return total
        """)

        main_ir = ir_function(ir, "main")
        self.assertIn('invoke void @"cy_throw"', main_ir)
        self.assertIn('zero_try_landing:', main_ir)
        self.assertIn('zero_try_catch_0_StopIteration:', main_ir)
        self.assertNotIn("try_check", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main_value(ir), 1011)

    def test_stop_iteration_outside_for_can_be_caught(self):
        module, ir = compile_source("""
            def main() -> int64:
                total = 0
                try:
                    raise StopIteration()
                except StopIteration:
                    total = 7
                return total
        """)

        self.assertEqual(execute_linked_main_value(ir), 7)

    def test_try_except_matches_later_builtin_exception_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                total = 0
                try:
                    raise ValueError()
                    total = 100
                except StopIteration:
                    total = 1
                except ValueError:
                    total = 2
                return total
        """)

        self.assertEqual(execute_linked_main_value(ir), 2)

    def test_builtin_exception_message_is_type_checked_and_caught_by_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError("bad")
                except ValueError:
                    return 7
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 7)

    def test_builtin_exception_message_must_be_str(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    raise ValueError(1)
                    return 0
            """)

    def test_builtin_exception_constructor_rejects_multiple_messages(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    raise ValueError("a", "b")
                    return 0
            """)

    def test_builtin_exception_constructor_call_is_only_valid_in_raise(self):
        with self.assertRaisesRegex(ModuleLoadError, "only valid in raise statements"):
            compile_source("""
                def main() -> int64:
                    err = ValueError("bad")
                    return 0
            """)

    def test_try_except_exception_handles_regular_builtin_errors(self):
        module, ir = compile_source("""
            def main() -> int64:
                total = 0
                try:
                    raise RuntimeError
                except Exception:
                    total = 9
                return total
        """)

        self.assertEqual(execute_linked_main_value(ir), 9)

    def test_try_except_base_exception_handles_stop_iteration(self):
        module, ir = compile_source("""
            def main() -> int64:
                total = 0
                try:
                    raise StopIteration
                except Exception:
                    total = 1
                except BaseException:
                    total = 5
                return total
        """)

        self.assertEqual(execute_linked_main_value(ir), 5)

    def test_try_except_as_exposes_builtin_exception_message_field(self):
        module, ir = compile_source("""
            def main() -> int64:
                result = 0
                try:
                    raise ValueError("bad")
                except ValueError as e:
                    if e.message == "bad":
                        result = 1
                return result
        """)

        self.assertEqual(execute_linked_main_value(ir), 1)

    def test_except_as_binds_exception_record_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError("bad")
                except ValueError as e:
                    return len(e.message)
                return 0
        """)

        main = next(decl for decl in module.declarations if getattr(decl, "name", None) == "main")
        try_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirTry))
        except_decl = try_stmt.except_decls[0]
        self.assertEqual(repr(except_decl.resolved_type), "Unresolved(ExceptionRecord)")

    def test_except_as_exposes_message_field(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError("bad")
                except ValueError as e:
                    return len(e.message)
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 3)

    def test_except_as_exposes_type_id_field(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise RuntimeError("bad")
                except RuntimeError as e:
                    if e.type_id == type(RuntimeError):
                        return 1
                    return 0
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 1)

    def test_except_binding_type_uses_runtime_exception_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError("bad")
                except Exception as e:
                    if type(e) == type(ValueError):
                        return 1
                    return 0
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 1)

    def test_except_binding_isinstance_uses_runtime_exception_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError("bad")
                except BaseException as e:
                    total = 0
                    if isinstance(e, ValueError):
                        total = total + 1
                    if isinstance(e, Exception):
                        total = total + 10
                    if not isinstance(e, StopIteration):
                        total = total + 100
                    return total
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 111)

    def test_except_as_exposes_null_payload_field_for_builtin_exception(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise RuntimeError("bad")
                except RuntimeError as e:
                    if e.payload == None:
                        return 1
                    return 0
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 1)

    def test_except_keyword_handles_builtin_exception(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError("bad")
                except ValueError as e:
                    return len(e.message)
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 3)

    def test_finally_runs_after_normal_try_body(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = 1
                try:
                    value = value + 2
                finally:
                    value = value + 10
                return value
        """)

        self.assertEqual(execute_linked_main_value(ir), 13)

    def test_finally_runs_after_matching_except(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = 1
                try:
                    raise ValueError
                except ValueError:
                    value = value + 2
                finally:
                    value = value + 10
                return value
        """)

        self.assertEqual(execute_linked_main_value(ir), 13)

    def test_finally_runs_before_return_leaves_try(self):
        module, ir = compile_source("""
            marker: int64 = 0

            def f() -> int64:
                global marker
                try:
                    return 5
                finally:
                    marker = 7

            def main() -> int64:
                value = f()
                return value + marker * 10
        """)

        self.assertEqual(execute_linked_main_value(ir), 75)

    def test_finally_return_overrides_try_return(self):
        module, ir = compile_source("""
            def f() -> int64:
                try:
                    return 1
                finally:
                    return 2

            def main() -> int64:
                return f()
        """)

        self.assertEqual(execute_linked_main_value(ir), 2)

    def test_finally_return_overrides_user_exception_and_cleans_payload(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def f() -> int64:
                global destroyed
                try:
                    raise MyError
                finally:
                    return destroyed
                return 0

            def main() -> int64:
                return f()
        """)

        self.assertEqual(execute_linked_main_value(ir), 1)

    def test_finally_raise_overrides_try_return(self):
        module, ir = compile_source("""
            def f() -> int64:
                try:
                    return 1
                finally:
                    raise RuntimeError
                return 0

            def main() -> int64:
                try:
                    return f()
                except RuntimeError:
                    return 8
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 8)

    def test_finally_raise_overrides_user_exception_and_cleans_old_payload(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def f():
                try:
                    raise MyError
                finally:
                    raise RuntimeError

            def main() -> int64:
                global destroyed
                try:
                    f()
                except RuntimeError:
                    return destroyed
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 1)

    def test_finally_call_exception_is_not_caught_by_same_except(self):
        module, ir = compile_source("""
            def fail() -> int64:
                raise RuntimeError
                return 0

            def main() -> int64:
                try:
                    try:
                        return 1
                    except RuntimeError:
                        return 100
                    finally:
                        fail()
                except RuntimeError:
                    return 7
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 7)

    def test_finally_runs_before_break_and_continue(self):
        module, ir = compile_source("""
            def main() -> int64:
                i = 0
                total = 0
                while i < 3:
                    i = i + 1
                    try:
                        if i == 1:
                            continue
                        if i == 2:
                            break
                    finally:
                        total = total + 10
                    total = total + 100
                return total + i
        """)

        self.assertEqual(execute_linked_main_value(ir), 22)

    def test_finally_runs_before_exception_reaches_outer_except(self):
        module, ir = compile_source("""
            marker: int64 = 0

            def main() -> int64:
                global marker
                try:
                    try:
                        raise ValueError
                    finally:
                        marker = 9
                except ValueError:
                    return marker
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 9)

    def test_try_finally_without_except_does_not_swallow_exception(self):
        module, ir = compile_source("""
            marker: int64 = 0

            def main() -> int64:
                global marker
                try:
                    try:
                        raise RuntimeError
                    finally:
                        marker = 6
                except RuntimeError:
                    return marker
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 6)

    def test_except_as_payload_field_type_is_uref(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError("bad")
                except ValueError as e:
                    if e.payload == None:
                        return 1
                return 0
        """)

        main = next(decl for decl in module.declarations if getattr(decl, "name", None) == "main")
        try_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirTry))
        except_body = try_stmt.except_clauses[0][2]
        condition = except_body[0].cond
        self.assertEqual(repr(condition.left.resolved_type), "uref")

    def test_cross_function_exception_preserves_message_payload(self):
        module, ir = compile_source("""
            def fail() -> int64:
                raise RuntimeError("from leaf")
                return 1

            def main() -> int64:
                try:
                    fail()
                except RuntimeError as e:
                    if e.message == "from leaf":
                        return 9
                return 0
        """)

        self.assertNotIn("__cy_legacy_exc_state", ir_function(ir, "fail"))
        self.assertIn('invoke i64 @"fail"', ir_function(ir, "main"))
        self.assertEqual(execute_linked_main_value(ir), 9)

    def test_cross_function_exception_exposes_message_field(self):
        module, ir = compile_source("""
            def fail() -> int64:
                raise RuntimeError("from leaf")
                return 1

            def main() -> int64:
                try:
                    fail()
                except RuntimeError as e:
                    return len(e.message)
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 9)

    def test_user_exception_payload_can_be_recovered_in_except(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                try:
                    raise MyError(42)
                except MyError as e:
                    p = ref[MyError].unsafe_cast(e.payload)
                    return p().code
                return 0
        """)

        main_ir = ir_function(ir, "main")
        self.assertIn('call i8* @"cy_caught_exception_payload"', main_ir)
        self.assertIn('zero_try_payload', main_ir)
        self.assertEqual(execute_linked_main_value(ir), 42)

    def test_user_exception_except_as_binds_typed_ref(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                try:
                    raise MyError(44)
                except MyError as e:
                    return e().code
                return 0
        """)

        main = next(decl for decl in module.declarations if getattr(decl, "name", None) == "main")
        try_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirTry))
        except_decl = try_stmt.except_decls[0]
        self.assertEqual(repr(except_decl.resolved_type), "ref[Unresolved(MyError)]")

        self.assertEqual(execute_linked_main_value(ir), 44)

    def test_user_exception_except_as_reads_field_directly(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                try:
                    raise MyError(45)
                except MyError as e:
                    return e.code
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 45)

    def test_raise_user_exception_constructor_accepts_keyword_args(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                try:
                    raise MyError(code=46)
                except MyError as e:
                    return e.code
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 46)

    def test_raise_user_exception_constructor_accepts_static_keyword_unpack(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                try:
                    raise MyError(**{"code": 47})
                except MyError as e:
                    return e.code
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 47)

    def test_raise_user_exception_constructor_accepts_runtime_keyword_unpack(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def make_kwargs() -> dict[str, int64]:
                return {"code": 48}

            def main() -> int64:
                try:
                    raise MyError(**make_kwargs())
                except MyError as e:
                    return e.code
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 48)

    def test_user_exception_message_field_takes_precedence_over_state_view(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, message: str):
                    self.message = message

            def main() -> int64:
                try:
                    raise MyError("real")
                except MyError as e:
                    return len(e.message)
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 4)

    def test_user_exception_message_field_can_be_assigned_directly(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, message: str):
                    self.message = message

            def main() -> int64:
                try:
                    raise MyError("bad")
                except MyError as e:
                    e.message = "ok"
                    return len(e.message)
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 2)

    def test_user_exception_type_id_field_takes_precedence_over_state_view(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, type_id: int64):
                    self.type_id = type_id

            def main() -> int64:
                try:
                    raise MyError(71)
                except MyError as e:
                    e.type_id = e.type_id + 1
                    return e.type_id
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 72)

    def test_user_exception_payload_field_takes_precedence_over_state_view(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, payload: int64):
                    self.payload = payload

            def main() -> int64:
                try:
                    raise MyError(73)
                except MyError as e:
                    return e.payload
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 73)

    def test_user_exception_payload_ref_can_call_const_read_only_method(self):
        module, ir = compile_source("""
            class MyError(Exception):
                message: str

                def __init__(self, message: str):
                    self.message = message

                @const
                def size(self) -> int64:
                    return len(self.message)

                @const
                def outer(self) -> int64:
                    return self.size()

                @const
                def via_helper(self) -> int64:
                    return read_ref(ref(self))

                @const
                def via_keyword_helper(self) -> int64:
                    return read_ref(x=ref(self))

            def read_ref(x: ref[MyError]) -> int64:
                return x().size()

            def read_list(xs: list[ref[MyError]]) -> int64:
                return xs[0]().size()

            def main() -> int64:
                try:
                    raise MyError("abcd")
                except MyError as e:
                    alias = e
                    xs = [e]
                    return (
                        e.size()
                        + alias.size()
                        + xs[0]().size()
                        + read_list(xs)
                        + e.outer()
                        + e.via_helper()
                        + e.via_keyword_helper()
                    )
                return 0
        """)

        main_ir = ir_function(ir, "main")
        read_ref_ir = ir_function(ir, "read_ref")
        read_ir = ir_function(ir, "read_list")
        size_ir = ir_function(ir, "MyError__size")
        outer_ir = ir_function(ir, "MyError__outer")
        via_helper_ir = ir_function(ir, "MyError__via_helper")
        via_keyword_helper_ir = ir_function(ir, "MyError__via_keyword_helper")
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke i64 @"MyError__size"', main_ir)
        self.assertIn('invoke i64 @"MyError__outer"', main_ir)
        self.assertIn('call i64 @"MyError__size"', read_ir)
        self.assertIn('call i64 @"read_ref"', via_helper_ir)
        self.assertIn('call i64 @"read_ref"', via_keyword_helper_ir)
        self.assertIn('call i64 @"MyError__size"', read_ref_ir)
        self.assertIn('call i64 @"MyError__size"', outer_ir)
        checked_ir = main_ir + read_ref_ir + read_ir + size_ir + outer_ir + via_helper_ir + via_keyword_helper_ir
        self.assertNotIn("__cy_legacy_exc_state", checked_ir)
        self.assertNotIn("call_exc_flag", checked_ir)
        self.assertEqual(execute_linked_main_value(ir), 28)

    def test_user_exception_payload_ref_can_pass_keyword_to_read_only_helper(self):
        module, ir = compile_source("""
            class MyError(Exception):
                code: int64

                def __init__(self, code: int64):
                    self.code = code

            def read_ref(x: ref[MyError]) -> int64:
                return x().code

            def read_list(xs: list[ref[MyError]]) -> int64:
                return xs[0]().code

            def main() -> int64:
                try:
                    raise MyError(21)
                except MyError as e:
                    xs = [e]
                    return read_ref(x=e) + read_list(xs=xs)
                return 0
        """)

        main_ir = ir_function(ir, "main")
        self.assertIn('invoke i64 @"read_ref"', main_ir)
        self.assertIn('invoke i64 @"read_list"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main_value(ir), 42)

    def test_user_exception_payload_ref_keyword_to_escaping_helper_is_rejected(self):
        with self.assertRaisesRegex(
            (CompileError, ModuleLoadError),
            "unsupported user exception payload ref escape",
        ):
            compile_source("""
                class MyError(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                def leak_ref(x: ref[MyError]) -> ref[MyError]:
                    return x

                def main() -> int64:
                    try:
                        raise MyError(31)
                    except MyError as e:
                        return leak_ref(x=e)().code
                    return 0
            """)

    def test_user_exception_payload_ref_rejects_non_const_or_mutating_method(self):
        with self.assertRaises(CompileError):
            compile_source("""
                class MyError(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                    def touch(self) -> int64:
                        self.code = 0
                        return self.code

                def main() -> int64:
                    try:
                        raise MyError(1)
                    except MyError as e:
                        return e.touch()
                    return 0
            """)

        with self.assertRaises(CompileError):
            compile_source("""
                class MyError(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                    def touch(self) -> int64:
                        self.code = 0
                        return self.code

                def main() -> int64:
                    try:
                        raise MyError(1)
                    except MyError as e:
                        xs = [e]
                        return xs[0]().touch()
                    return 0
            """)

        with self.assertRaises((CompileError, ModuleLoadError)):
            compile_source("""
                class MyError(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                    @const
                    def touch(self) -> int64:
                        self.code = 0
                        return self.code

                def main() -> int64:
                    try:
                        raise MyError(1)
                    except MyError as e:
                        return e.touch()
                    return 0
            """)

        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class MyError(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                    def touch(self) -> int64:
                        self.code = 0
                        return self.code

                    @const
                    def outer(self) -> int64:
                        return self.touch()

                def main() -> int64:
                    try:
                        raise MyError(1)
                    except MyError as e:
                        return e.outer()
                    return 0
            """)

    def test_user_exception_payload_ref_const_method_cannot_return_payload_ref(self):
        cases = {
            "return_self_value": """
                class MyError(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                    @const
                    def leak(self) -> MyError:
                        return self

                    def main() -> int64:
                        try:
                            raise MyError(1)
                        except MyError as e:
                            x = e.leak()
                            return x.code
                        return 0
            """,
            "return_ref_self": """
                class MyError(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                    @const
                    def leak(self) -> ref[MyError]:
                        return ref(self)

                    def main() -> int64:
                        try:
                            raise MyError(1)
                        except MyError as e:
                            x = e.leak()
                            return x().code
                        return 0
            """,
            "return_cref_self": """
                class MyError(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                    @const
                    def leak(self) -> cref[MyError]:
                        return cref(self)

                    def main() -> int64:
                        try:
                            raise MyError(1)
                        except MyError as e:
                            x = e.leak()
                            return x().code
                        return 0
            """,
            "return_list_ref_self": """
                class MyError(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                    @const
                    def leak(self) -> list[ref[MyError]]:
                        return [ref(self)]

                    def main() -> int64:
                        try:
                            raise MyError(1)
                        except MyError as e:
                            xs = e.leak()
                            return len(xs)
                        return 0
            """,
            "return_tuple_ref_self": """
                class MyError(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                    @const
                    def leak(self) -> tuple[ref[MyError]]:
                        return (ref(self),)

                    def main() -> int64:
                        try:
                            raise MyError(1)
                        except MyError as e:
                            xs = e.leak()
                            return 1
                        return 0
            """,
            "return_dict_ref_self": """
                class MyError(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                    @const
                    def leak(self) -> dict[int64, ref[MyError]]:
                        return {1: ref(self)}

                    def main() -> int64:
                        try:
                            raise MyError(1)
                        except MyError as e:
                            xs = e.leak()
                            return len(xs)
                        return 0
            """,
        }
        for name, source in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(CompileError):
                    compile_source(source)

    def test_user_exception_payload_ref_const_method_cannot_return_payload_ref_through_helper(self):
        cases = {
            "helper_return_ref_self": """
                class MyError(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                    @const
                    def leak(self) -> ref[MyError]:
                        return leak_ref(ref(self))

                def leak_ref(x: ref[MyError]) -> ref[MyError]:
                    return x

                def main() -> int64:
                    try:
                        raise MyError(1)
                    except MyError as e:
                        x = e.leak()
                        return x().code
                    return 0
            """,
            "helper_return_ref_self_keyword_arg": """
                class MyError(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                    @const
                    def leak(self) -> ref[MyError]:
                        return leak_ref(x=ref(self))

                def leak_ref(x: ref[MyError]) -> ref[MyError]:
                    return x

                def main() -> int64:
                    try:
                        raise MyError(1)
                    except MyError as e:
                        x = e.leak()
                        return x().code
                    return 0
            """,
            "helper_return_ref_self_kwargs_unpack": """
                class MyError(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                    @const
                    def leak(self) -> ref[MyError]:
                        return leak_ref(**make_kwargs(ref(self)))

                def make_kwargs(x: ref[MyError]) -> dict[str, ref[MyError]]:
                    return {"x": x}

                def leak_ref(x: ref[MyError]) -> ref[MyError]:
                    return x

                def main() -> int64:
                    try:
                        raise MyError(1)
                    except MyError as e:
                        x = e.leak()
                        return x().code
                    return 0
            """,
            "helper_return_ref_self_args_unpack": """
                class MyError(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                    @const
                    def leak(self) -> ref[MyError]:
                        return leak_ref(*make_args(ref(self)))

                def make_args(x: ref[MyError]) -> tuple[ref[MyError]]:
                    return (x,)

                def leak_ref(x: ref[MyError]) -> ref[MyError]:
                    return x

                def main() -> int64:
                    try:
                        raise MyError(1)
                    except MyError as e:
                        x = e.leak()
                        return x().code
                    return 0
            """,
            "helper_return_list_ref_self": """
                class MyError(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                    @const
                    def leak(self) -> list[ref[MyError]]:
                        return leak_list(ref(self))

                def leak_list(x: ref[MyError]) -> list[ref[MyError]]:
                    return [x]

                def main() -> int64:
                    try:
                        raise MyError(1)
                    except MyError as e:
                        xs = e.leak()
                        return len(xs)
                    return 0
            """,
            "helper_return_tuple_ref_self": """
                class MyError(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                    @const
                    def leak(self) -> tuple[ref[MyError]]:
                        return leak_tuple(ref(self))

                def leak_tuple(x: ref[MyError]) -> tuple[ref[MyError]]:
                    return (x,)

                def main() -> int64:
                    try:
                        raise MyError(1)
                    except MyError as e:
                        xs = e.leak()
                        return 1
                    return 0
            """,
            "helper_return_dict_ref_self": """
                class MyError(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                    @const
                    def leak(self) -> dict[int64, ref[MyError]]:
                        return leak_dict(ref(self))

                def leak_dict(x: ref[MyError]) -> dict[int64, ref[MyError]]:
                    return {1: x}

                def main() -> int64:
                    try:
                        raise MyError(1)
                    except MyError as e:
                        xs = e.leak()
                        return len(xs)
                    return 0
            """,
        }
        for name, source in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(CompileError):
                    compile_source(source)

    def test_user_exception_can_raise_default_constructible_class_name(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64 = 46):
                    self.code = code

            def main() -> int64:
                try:
                    raise MyError
                except MyError as e:
                    return e.code
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 46)

    def test_user_exception_class_name_requires_default_constructor(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class MyError(Exception):
                    def __init__(self, code: int64):
                        self.code = code

                def main() -> int64:
                    raise MyError
                    return 0
            """)

    def test_user_exception_raise_requires_base_exception_subclass(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class NotError:
                    def __init__(self, code: int64):
                        self.code = code

                def main() -> int64:
                    raise NotError(1)
                    return 0
            """)

    def test_except_type_requires_base_exception_subclass(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class NotError:
                    pass

                def main() -> int64:
                    try:
                        raise ValueError
                    except NotError:
                        return 1
                    return 0
            """)

    def test_builtin_exception_except_matches_user_exception_subclass(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                try:
                    raise MyError(47)
                except Exception:
                    return 47
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 47)

    def test_bare_except_catches_stop_iteration(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise StopIteration
                except:
                    return 9
                return 0
        """)

        main = next(decl for decl in module.declarations if isinstance(decl, HirFunction) and decl.name == "main")
        try_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirTry))
        self.assertEqual(try_stmt.except_clauses[0][0], "BaseException")
        self.assertEqual(execute_linked_main_value(ir), 9)

    def test_bare_except_catches_user_exception_subclass(self):
        module, ir = compile_source("""
            class MyError(Exception):
                pass

            def main() -> int64:
                try:
                    raise MyError
                except:
                    return 12
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 12)

    def test_user_exception_payload_propagates_across_function_call(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def fail() -> int64:
                raise MyError(17)
                return 0

            def main() -> int64:
                try:
                    return fail()
                except MyError as e:
                    p = ref[MyError].unsafe_cast(e.payload)
                    return p().code
                return 0
        """)

        self.assertNotIn("__cy_legacy_exc_state", ir_function(ir, "fail"))
        self.assertIn('invoke i64 @"fail"', ir_function(ir, "main"))
        self.assertEqual(execute_linked_main_value(ir), 17)

    def test_cross_function_user_exception_except_as_typed_ref(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def fail() -> int64:
                raise MyError(19)
                return 0

            def main() -> int64:
                try:
                    return fail()
                except MyError as e:
                    return e().code
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 19)

    def test_user_exception_ref_value_can_be_raised(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                p: ref[MyError] = new MyError(51)
                try:
                    raise p
                except MyError as e:
                    return e.code
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 51)

    def test_user_exception_value_can_be_raised_by_heap_copy(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                err = MyError(52)
                try:
                    raise err
                except MyError as e:
                    return e.code
                return 0
        """)

        self.assertIn("new_obj_copy", ir)
        self.assertEqual(execute_linked_main_value(ir), 52)

    def test_user_exception_cref_value_can_be_raised_by_heap_copy(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                err = MyError(81)
                borrowed: cref[MyError] = err
                try:
                    raise borrowed
                except MyError as e:
                    return e.code
                return 0
        """)

        self.assertIn("new_obj_copy", ir)
        self.assertEqual(execute_linked_main_value(ir), 81)

    def test_destructor_allows_match_pattern_binding_that_shadows_local_constructor_receiver(self):
        module, ir = compile_source("""
            armed: bool = True

            class Helper:
                def fail(self):
                    raise RuntimeError

            class Box:
                def fail(self):
                    raise RuntimeError

                def __del__(self):
                    global armed
                    if not armed:
                        return
                    armed = False
                    h = Helper()
                    match (self,):
                        case (Box as h,):
                            h.fail()

            def main() -> int64:
                b = Box()
                return 0
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_return=0,
            inner_name=None,
            expected_body_call='call void @"Box__fail"',
        )

    def test_destructor_allows_nested_helper_match_pattern_binding_that_shadows_receiver(self):
        module, ir = compile_source("""
            armed: bool = True

            class Helper:
                def fail(self):
                    raise RuntimeError

            class Box:
                def fail(self):
                    raise RuntimeError

                def outer(self):
                    h = Helper()
                    match (self,):
                        case (Box as h,):
                            h.fail()

                def __del__(self):
                    global armed
                    if not armed:
                        return
                    armed = False
                    self.outer()

            def main() -> int64:
                b = Box()
                return 0
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_return=0,
            inner_name=None,
            expected_body_call='call void @"Box__outer"',
            outer_call=("Box__outer", 'call void @"Box__fail"'),
        )

    def test_raise_destructible_exception_cref_heap_copies_without_moving_source(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def run() -> int64:
                global destroyed
                err = MyError(82)
                borrowed: cref[MyError] = err
                try:
                    raise borrowed
                except MyError as e:
                    return e.code + destroyed * 100
                return 0

            def main() -> int64:
                value = run()
                return value + destroyed * 1000
        """)

        self.assertIn("new_obj_copy", ir)
        self.assertEqual(execute_linked_main_value(ir), 2082)

    def test_user_exception_cref_field_can_be_raised_by_heap_copy(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            class Holder:
                def __init__(self, err: cref[MyError]):
                    self.err = err

            def main() -> int64:
                err = MyError(92)
                holder = Holder(err)
                try:
                    raise holder.err
                except MyError as e:
                    return e.code
                return 0
        """)

        self.assertIn("new_obj_copy", ir)
        self.assertEqual(execute_linked_main_value(ir), 92)

    def test_user_exception_cref_subscript_can_be_raised_by_heap_copy(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                err = MyError(93)
                items: list[cref[MyError]] = [err]
                try:
                    raise items[0]
                except MyError as e:
                    return e.code
                return 0
        """)

        self.assertIn("new_obj_copy", ir)
        self.assertEqual(execute_linked_main_value(ir), 93)

    def test_raise_destructible_exception_owned_field_heap_copies_without_moving_source(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Holder:
                def __init__(self):
                    self.err = MyError(60)

            def run() -> int64:
                holder = Holder()
                try:
                    raise holder.err
                except MyError as e:
                    return e.code + destroyed * 100
                return 0

            def main() -> int64:
                value = run()
                return value + destroyed * 1000
        """)

        self.assertIn("new_obj_copy", ir)
        holder_init_ir = ir_function(ir, "Holder____init__")
        run_ir = ir_function(ir, "run")
        self.assertNotIn('call void @"MyError____del__"', holder_init_ir)
        self.assertIn('call void @"MyError____del__"', run_ir)
        self.assertEqual(execute_linked_main_value(ir), 2060)

    def test_raise_destructible_exception_owned_list_element_heap_copies_without_moving_source(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def run() -> int64:
                items: list[MyError] = [MyError(61)]
                try:
                    raise items[0]
                except MyError as e:
                    return e.code + destroyed * 100
                return 0

            def main() -> int64:
                value = run()
                return value + destroyed * 1000
        """)

        self.assertIn("new_obj_copy", ir)
        self.assertEqual(execute_linked_main_value(ir), 3061)

    def test_raise_ref_requires_base_exception_subclass(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class NotError:
                    def __init__(self, code: int64):
                        self.code = code

                def main() -> int64:
                    p: ref[NotError] = new NotError(1)
                    raise p
                    return 0
            """)

    def test_raise_exception_ref_transfers_payload_ownership(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class MyError(Exception):
                    def __init__(self, code: int64):
                        self.code = code

                def main() -> int64:
                    p: ref[MyError] = new MyError(53)
                    try:
                        raise p
                    except MyError:
                        pass
                    del p
                    return 0
            """)

    def test_raise_destructible_exception_value_moves_payload_ownership(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def run() -> int64:
                global destroyed
                err = MyError(54)
                try:
                    raise err
                except MyError as e:
                    return e.code + destroyed * 100
                return 0

            def main() -> int64:
                value = run()
                return value + destroyed * 1000
        """)

        self.assertEqual(execute_linked_main_value(ir), 1054)

    def test_raise_destructible_exception_return_value_heap_copies_payload(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def make_error() -> MyError:
                return MyError(55)

            def run() -> int64:
                global destroyed
                try:
                    raise make_error()
                except MyError as e:
                    return e.code + destroyed * 100
                return 0

            def main() -> int64:
                value = run()
                return value + destroyed * 1000
        """)

        make_error_ir = ir[ir.index('define {i64} @"make_error"'):]
        make_error_ir = make_error_ir[:make_error_ir.index('\ndefine ', 1)]
        run_ir = ir[ir.index('define i64 @"run"'):]
        run_ir = run_ir[:run_ir.index('\ndefine ', 1)]
        self.assertIn('call void @"MyError____del__"', make_error_ir)
        self.assertIn('call void @"MyError____del__"', run_ir)

        self.assertEqual(execute_linked_main_value(ir), 2155)

    def test_bare_reraise_preserves_user_exception_payload(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                try:
                    try:
                        raise MyError(23)
                    except MyError:
                        raise
                except MyError as e:
                    p = ref[MyError].unsafe_cast(e.payload)
                    return p().code
                return 0
        """)

        self.assertEqual(execute_linked_main(ir), 23)

    def test_builtin_except_binding_reraise_preserves_type_and_message(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    try:
                        raise ValueError("bad")
                    except ValueError as e:
                        raise e
                except RuntimeError:
                    return 1
                except ValueError as e:
                    return len(e.message)
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 3)

    def test_exception_record_copy_can_be_raised(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    try:
                        raise ValueError("bad")
                    except ValueError as e:
                        copy = e
                        raise copy
                except RuntimeError:
                    return 1
                except ValueError as e:
                    return len(e.message)
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 3)

    def test_exception_record_parameter_can_be_raised(self):
        module, ir = compile_source("""
            def bounce(e: ExceptionRecord):
                raise e

            def main() -> int64:
                try:
                    try:
                        raise RuntimeError("boom")
                    except RuntimeError as e:
                        bounce(e)
                except ValueError:
                    return 1
                except RuntimeError as e:
                    return len(e.message)
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 4)

    def test_user_payload_catch_new_builtin_raise_evaluates_message_before_cleanup(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                label: str

                def __init__(self, label: str):
                    self.label = label

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
                    self.label = "gone"

            def main() -> int64:
                try:
                    try:
                        raise MyError("bad")
                    except MyError as e:
                        raise RuntimeError(e.label)
                except RuntimeError as err:
                    return destroyed * 100 + len(err.message)
                return 0
        """)

        main_ir = ir_function(ir, "main")
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"cy_throw"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main_value(ir), 103)

    def test_user_payload_catch_new_user_exception_evaluates_args_before_cleanup(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                label: str

                def __init__(self, label: str):
                    self.label = label

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
                    self.label = "gone"

            class Replacement(Exception):
                label: str

                def __init__(self, label: str):
                    self.label = label

            def main() -> int64:
                try:
                    try:
                        raise MyError("bad")
                    except MyError as e:
                        raise Replacement(e.label)
                except Replacement as err:
                    return destroyed * 100 + len(err.label)
                return 0
        """)

        main_ir = ir_function(ir, "main")
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"Replacement____init__"', main_ir)
        self.assertIn('invoke void @"cy_throw"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main_value(ir), 103)

    def test_user_payload_catch_new_user_exception_keyword_arg_evaluates_before_cleanup(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                label: str

                def __init__(self, label: str):
                    self.label = label

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
                    self.label = "gone"

            class Replacement(Exception):
                label: str

                def __init__(self, label: str):
                    self.label = label

            def main() -> int64:
                try:
                    try:
                        raise MyError("bad")
                    except MyError as e:
                        raise Replacement(label=e.label)
                except Replacement as err:
                    return destroyed * 100 + len(err.label)
                return 0
        """)

        main_ir = ir_function(ir, "main")
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"Replacement____init__"', main_ir)
        self.assertIn('invoke void @"cy_throw"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main_value(ir), 103)

    def test_user_payload_catch_new_user_exception_static_unpack_evaluates_before_cleanup(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                label: str

                def __init__(self, label: str):
                    self.label = label

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
                    self.label = "gone"

            class Replacement(Exception):
                label: str

                def __init__(self, label: str):
                    self.label = label

            def main() -> int64:
                try:
                    try:
                        raise MyError("bad")
                    except MyError as e:
                        raise Replacement(**{"label": e.label})
                except Replacement as err:
                    return destroyed * 100 + len(err.label)
                return 0
        """)

        main_ir = ir_function(ir, "main")
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"Replacement____init__"', main_ir)
        self.assertIn('invoke void @"cy_throw"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main_value(ir), 103)

    def test_user_payload_catch_new_user_exception_helper_arg_does_not_read_after_cleanup(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                label: str

                def __init__(self, label: str):
                    self.label = label

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
                    self.label = "gone"

            class Replacement(Exception):
                label: str

                def __init__(self, label: str):
                    self.label = label

            def keep(label: str) -> str:
                return label

            def main() -> int64:
                try:
                    try:
                        raise MyError("bad")
                    except MyError as e:
                        raise Replacement(keep(e.label))
                except Replacement as err:
                    return destroyed * 100 + len(err.label)
                return 0
        """)

        main_ir = ir_function(ir, "main")
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke {i8*, i64} @"keep"', main_ir)
        self.assertIn('invoke void @"Replacement____init__"', main_ir)
        self.assertIn('invoke void @"cy_throw"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main_value(ir), 103)

    def test_exception_record_copy_reraise_preserves_user_payload(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def main() -> int64:
                try:
                    try:
                        raise MyError(41)
                    except Exception as e:
                        copy = e
                        raise copy
                except MyError as e:
                    return e.code + destroyed * 100
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 41)

    def test_exception_record_parameter_reraise_preserves_user_payload(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def bounce(e: ExceptionRecord):
                raise e

            def main() -> int64:
                try:
                    try:
                        raise MyError(43)
                    except Exception as e:
                        bounce(e)
                except MyError as e:
                    return e.code + destroyed * 100
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 43)

    def test_user_exception_except_binding_reraise_preserves_payload(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def main() -> int64:
                try:
                    try:
                        raise MyError(29)
                    except MyError as e:
                        raise e
                except MyError as e:
                    return e.code + destroyed * 100
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 29)

    def test_uncaught_user_exception_except_binding_reraise_cleans_payload_before_rethrow(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    pass

            def main() -> int64:
                try:
                    raise MyError(30)
                except MyError as e:
                    raise e
                return 0
        """)

        main_ir = ir_function(ir, "main")
        uncaught_block = ir_block(main_ir, "main_uncaught_trap")
        done_block = ir_block(main_ir, "payload_cleanup_done")
        self.assertIn('label %"payload_cleanup_MyError"', uncaught_block)
        self.assertIn('invoke void @"cy_rethrow"', done_block)
        self.assertIn('call void @"MyError____del__"', main_ir)
        self.assertIn('call void @"cy_dealloc"', main_ir)

    def test_user_exception_payload_is_destroyed_after_except_body(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    pass

            def main() -> int64:
                result = 0
                try:
                    raise MyError(31)
                except MyError as e:
                    p = ref[MyError].unsafe_cast(e.payload)
                    result = p().code
                return result
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('payload_cleanup_MyError:', main_ir)
        self.assertIn('call void @"MyError____del__"', main_ir)
        self.assertIn('call void @"cy_dealloc"', main_ir)
        self.assertEqual(execute_linked_main_value(ir), 31)

    def test_user_exception_payload_is_destroyed_after_builtin_parent_except(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def main() -> int64:
                global destroyed
                try:
                    raise MyError(32)
                except Exception:
                    pass
                return destroyed
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('payload_cleanup_MyError:', main_ir)
        self.assertIn('call void @"MyError____del__"', main_ir)
        self.assertEqual(execute_linked_main_value(ir), 1)

    def test_parent_except_binding_type_uses_user_exception_runtime_type(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                try:
                    raise MyError(32)
                except Exception as e:
                    if type(e) == type(MyError):
                        return 1
                    return 0
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 1)

    def test_user_exception_class_type_expr_returns_class_type_id(self):
        module, ir = compile_source("""
            class MyError(Exception):
                pass

            def main() -> int64:
                if type(MyError) == type(MyError):
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "user_exception_class_type_expr"), 1)

    def test_parent_except_binding_isinstance_uses_user_exception_runtime_type(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                try:
                    raise MyError(32)
                except BaseException as e:
                    total = 0
                    if isinstance(e, MyError):
                        total = total + 1
                    if isinstance(e, Exception):
                        total = total + 10
                    if isinstance(e, BaseException):
                        total = total + 100
                    return total
                return 0
        """)

        self.assertEqual(execute_linked_main_value(ir), 111)

    def test_user_exception_payload_is_destroyed_before_except_return(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    pass

            def main() -> int64:
                try:
                    raise MyError(37)
                except MyError as e:
                    p = ref[MyError].unsafe_cast(e.payload)
                    value = p().code
                    return value
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('payload_cleanup_MyError:', main_ir)
        self.assertIn('call void @"MyError____del__"', main_ir)
        self.assertIn('call void @"cy_dealloc"', main_ir)
        self.assertEqual(execute_linked_main_value(ir), 37)

    def test_user_exception_payload_is_destroyed_before_replaced_by_new_raise(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def main() -> int64:
                global destroyed
                try:
                    try:
                        raise MyError(41)
                    except MyError:
                        raise RuntimeError
                except RuntimeError:
                    return destroyed
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('payload_cleanup_MyError:', main_ir)
        self.assertIn('call void @"MyError____del__"', main_ir)
        self.assertIn('call void @"cy_dealloc"', main_ir)
        self.assertEqual(execute_linked_main_value(ir), 1)

    def test_uncaught_user_exception_payload_is_destroyed_before_rethrow(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    pass

            def main() -> int64:
                raise MyError(43)
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        uncaught_block = ir_block(main_ir, "main_uncaught_trap")
        done_block = ir_block(main_ir, "payload_cleanup_done")
        self.assertIn('label %"payload_cleanup_MyError"', uncaught_block)
        self.assertIn('invoke void @"cy_rethrow"', done_block)
        self.assertIn('call void @"MyError____del__"', main_ir)
        self.assertIn('call void @"cy_dealloc"', main_ir)

    def test_try_except_as_name_is_scoped_to_except_body(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    try:
                        raise ValueError
                    except ValueError as e:
                        pass
                    return e
            """)

    def test_try_except_handles_builtin_exception_from_called_function(self):
        module, ir = compile_source("""
            def fail() -> int64:
                raise ValueError
                return 1

            def main() -> int64:
                try:
                    value = fail()
                    return value
                except ValueError:
                    return 7
                return 0
        """)

        self.assertIn('define i64 @"fail"()', ir)
        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke i64 @"fail"()', main_ir)
        self.assertIn('landingpad {i8*, i32}', main_ir)
        self.assertIn('call i8* @"cy_begin_catch"', main_ir)
        self.assertIn('call void @"cy_end_catch"()', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main(ir), 7)

    def test_uncaught_cross_function_exception_in_main_uses_zero_cost_clean_call_path(self):
        module, ir = compile_source("""
            def fail() -> int64:
                raise ValueError
                return 1

            def main() -> int64:
                fail()
                return 9
        """)

        self.assertIn('define i64 @"fail"()', ir)
        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertNotIn("call_exception_cleanup", main_ir)
        self.assertIn('invoke i64 @"fail"()', main_ir)
        self.assertIn('unwind label %"main_uncaught_landing"', main_ir)
        self.assertIn("main_uncaught_landing:", main_ir)
        uncaught_block = ir_block(main_ir, "main_uncaught_trap")
        self.assertIn('invoke void @"cy_rethrow"', uncaught_block)
        self.assertNotIn('call void @"cy_panic_null_ref"()', uncaught_block)

    def test_try_except_handles_builtin_exception_through_call_chain(self):
        module, ir = compile_source("""
            def leaf() -> int64:
                raise RuntimeError
                return 1

            def middle() -> int64:
                return leaf()

            def main() -> int64:
                try:
                    return middle()
                except RuntimeError:
                    return 11
                return 0
        """)

        self.assertIn('define i64 @"leaf"()', ir)
        self.assertIn('define i64 @"middle"()', ir)
        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke i64 @"middle"()', main_ir)
        self.assertIn('landingpad {i8*, i32}', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main(ir), 11)

    def test_cross_function_exception_skips_caller_statements_during_propagation(self):
        module, ir = compile_source("""
            def leaf() -> int64:
                raise RuntimeError
                return 1

            def mark() -> int64:
                raise ValueError
                return 2

            def middle() -> int64:
                leaf()
                mark()
                return 99

            def main() -> int64:
                try:
                    return middle()
                except RuntimeError:
                    return 11
                except ValueError:
                    return 22
                return 0
        """)

        self.assertNotIn("__cy_legacy_exc_state", ir_function(ir, "middle"))
        self.assertIn('invoke i64 @"middle"', ir_function(ir, "main"))
        self.assertEqual(execute_linked_main_value(ir), 11)

    def test_cross_function_exception_keeps_try_body_local_until_function_exit(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def fail() -> int64:
                raise ValueError
                return 1

            def run() -> int64:
                try:
                    value = Tracked()
                    fail()
                except ValueError:
                    return 3 + destroyed * 10
                return 0

            def main() -> int64:
                result = run()
                return result + destroyed * 100
        """)

        run_ir = ir_function(ir, "run")
        self.assertIn('invoke i64 @"fail"', run_ir)
        self.assertIn('unwind label %"zero_try_landing"', run_ir)
        self.assertIn('@"Tracked____del__"', run_ir)
        self.assertIn('call void @"cy_cleanup_stack_drain_and_destroy"', run_ir)
        self.assertEqual(execute_linked_main(ir), 103)

    def test_try_except_handles_builtin_exception_from_method(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    pass

                def fail(self) -> int64:
                    raise ValueError
                    return 1

            def main() -> int64:
                b = Box()
                try:
                    return b.fail()
                except ValueError:
                    return 7
                return 0
        """)

        fail_ir = ir[ir.index('define i64 @"Box__fail"'):ir.index('define i64 @"main"')]
        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('define i64 @"Box__fail"({i64}* %"self")', fail_ir)
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke i64 @"Box__fail"({i64}* %"b_addr")', main_ir)
        self.assertIn('landingpad {i8*, i32}', main_ir)
        self.assertIn('call i8* @"cy_begin_catch"', main_ir)
        self.assertIn('call void @"cy_end_catch"()', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", fail_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main(ir), 7)

    def test_try_except_handles_builtin_exception_from_assign_method(self):
        module, ir = compile_source("""
            class Box:
                def __assign__(self, other: cref[Box]):
                    raise ValueError("bad")

            def main() -> int64:
                a = Box()
                b = Box()
                try:
                    b = a
                    return 1
                except ValueError:
                    return 7
                return 0
        """)

        assign_ir = ir[ir.index('define void @"Box____assign__"'):ir.index('define i64 @"main"')]
        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('define void @"Box____assign__"', assign_ir)
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"Box____assign__"', main_ir)
        self.assertIn('%"b_addr"', main_ir)
        self.assertIn('landingpad {i8*, i32}', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", assign_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main(ir), 7)

    def test_assign_method_exception_cleans_function_scope_before_propagating(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Box:
                def __init__(self):
                    pass

                def __assign__(self, other: cref[Box]):
                    raise ValueError("assign")

            def run() -> int64:
                guard = Tracked()
                left = Box()
                right = Box()
                right = left
                return 0

            def main() -> int64:
                try:
                    return run()
                except ValueError:
                    return destroyed
                return 0
        """)

        run_ir = ir_function(ir, "run")
        self.assertIn('invoke void @"Box____assign__"', run_ir)
        self.assertIn("function_cleanup_landing", run_ir)
        self.assertIn('call void @"Tracked____del__"', run_ir)
        self.assertNotIn("__cy_legacy_exc_state", run_ir)
        self.assertNotIn("call_exc_flag", run_ir)
        self.assertEqual(execute_linked_main(ir), 1)

    def test_assign_method_without_effective_cleanup_does_not_emit_empty_landingpad(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    pass

                def __assign__(self, other: cref[Box]):
                    raise ValueError("assign")

            def run() -> int64:
                left = Box()
                right = Box()
                right = left
                return 0

            def main() -> int64:
                try:
                    return run()
                except ValueError:
                    return 1
                return 0
        """)

        run_ir = ir_function(ir, "run")
        main_ir = ir_function(ir, "main")
        self.assertIn('call void @"Box____assign__"', run_ir)
        self.assertNotIn('invoke void @"Box____assign__"', run_ir)
        self.assertNotIn("function_cleanup_landing", run_ir)
        self.assertNotIn("personality", run_ir)
        self.assertIn('invoke i64 @"run"()', main_ir)
        self.assertEqual(execute_linked_main(ir), 1)

    def test_try_except_handles_builtin_exception_from_operator_overload(self):
        module, ir = compile_source("""
            class Box:
                def __add__(self, other: cref[Box]) -> int64:
                    raise ValueError("bad")
                    return 1

            def main() -> int64:
                a = Box()
                b = Box()
                try:
                    return a + b
                except ValueError:
                    return 7
                return 0
        """)

        add_ir = ir[ir.index('define i64 @"Box____add__"'):ir.index('define i64 @"main"')]
        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('define i64 @"Box____add__"', add_ir)
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke i64 @"Box____add__"', main_ir)
        self.assertIn('landingpad {i8*, i32}', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", add_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main(ir), 7)

    def test_operator_overload_exception_cleans_function_scope_before_propagating(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Box:
                def __init__(self):
                    pass

                def __add__(self, other: cref[Box]) -> int64:
                    raise ValueError("operator")
                    return 1

            def run() -> int64:
                guard = Tracked()
                left = Box()
                right = Box()
                return left + right

            def main() -> int64:
                try:
                    return run()
                except ValueError:
                    return destroyed
                return 0
        """)

        run_ir = ir_function(ir, "run")
        self.assertIn('invoke i64 @"Box____add__"', run_ir)
        self.assertIn("function_cleanup_landing", run_ir)
        self.assertIn('call void @"Tracked____del__"', run_ir)
        self.assertNotIn("__cy_legacy_exc_state", run_ir)
        self.assertNotIn("call_exc_flag", run_ir)
        self.assertEqual(execute_linked_main(ir), 1)

    def test_operator_overload_without_effective_cleanup_does_not_emit_empty_landingpad(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    pass

                def __add__(self, other: cref[Box]) -> int64:
                    raise ValueError("operator")
                    return 1

            def run() -> int64:
                left = Box()
                right = Box()
                return left + right

            def main() -> int64:
                try:
                    return run()
                except ValueError:
                    return 1
                return 0
        """)

        run_ir = ir_function(ir, "run")
        main_ir = ir_function(ir, "main")
        self.assertIn('call i64 @"Box____add__"', run_ir)
        self.assertNotIn('invoke i64 @"Box____add__"', run_ir)
        self.assertNotIn("function_cleanup_landing", run_ir)
        self.assertNotIn("personality", run_ir)
        self.assertIn('invoke i64 @"run"()', main_ir)
        self.assertEqual(execute_linked_main(ir), 1)

    def test_try_except_handles_builtin_exception_from_variant_method(self):
        module, ir = compile_source("""
            class A:
                def fail(self) -> int64:
                    return 1

            class B:
                def fail(self) -> int64:
                    raise ValueError("bad")
                    return 2

            def main() -> int64:
                value: variant[A, B] = B()
                try:
                    return value.fail()
                except ValueError:
                    return 7
                return 0
        """)

        b_fail_ir = ir[ir.index('define i64 @"B__fail"'):ir.index('define i64 @"main"')]
        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('define i64 @"B__fail"', b_fail_ir)
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn("variant_method_case1:", main_ir)
        self.assertIn('invoke i64 @"B__fail"', main_ir)
        self.assertIn('landingpad {i8*, i32}', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", b_fail_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main(ir), 7)

    def test_try_except_handles_builtin_exception_from_value_constructor(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    raise ValueError("bad")

            def main() -> int64:
                try:
                    b = Box()
                    return 1
                except ValueError:
                    return 7
                return 0
        """)

        ctor_ir = ir[ir.index('define void @"Box____init__"'):ir.index('define i64 @"main"')]
        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('define void @"Box____init__"({i64}* %"self")', ctor_ir)
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"Box____init__"({i64}* %"b_addr")', main_ir)
        self.assertIn('landingpad {i8*, i32}', main_ir)
        self.assertIn('call i8* @"cy_begin_catch"', main_ir)
        self.assertIn('call void @"cy_end_catch"()', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", ctor_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main(ir), 7)

    def test_value_constructor_exception_cleans_function_scope_before_propagating(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Box:
                def __init__(self):
                    raise ValueError("constructor")

            def run() -> int64:
                guard = Tracked()
                value = Box()
                return 0

            def main() -> int64:
                try:
                    return run()
                except ValueError:
                    return destroyed
                return 0
        """)

        run_ir = ir_function(ir, "run")
        self.assertIn('invoke void @"Box____init__"', run_ir)
        self.assertIn("function_cleanup_landing", run_ir)
        self.assertIn('call void @"Tracked____del__"', run_ir)
        self.assertNotIn("__cy_legacy_exc_state", run_ir)
        self.assertNotIn("call_exc_flag", run_ir)
        self.assertEqual(execute_linked_main(ir), 1)

    def test_try_except_handles_builtin_exception_from_new_constructor(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    raise ValueError("bad")

            def main() -> int64:
                try:
                    p: ref[Box] = new Box()
                    return 1
                except ValueError:
                    return 7
                return 0
        """)

        ctor_ir = ir[ir.index('define void @"Box____init__"'):ir.index('define i64 @"main"')]
        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('define void @"Box____init__"({i64}* %"self")', ctor_ir)
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"Box____init__"({i64}* %"newobj', main_ir)
        self.assertIn('unwind label %"payload_ctor_cleanup_landing"', main_ir)
        self.assertIn('payload_ctor_cleanup_landing:', main_ir)
        self.assertIn('call void @"cy_dealloc"', main_ir)
        self.assertIn('invoke void @"cy_throw"', main_ir)
        self.assertIn('landingpad {i8*, i32}', main_ir)
        self.assertIn('call void @"cy_end_catch"()', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", ctor_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main(ir), 7)

    def test_try_except_handles_builtin_exception_from_new_array_constructor(self):
        module, ir = compile_source("""
            class Counter:
                def __init__(self):
                    raise ValueError("bad")

            def main() -> int64:
                try:
                    values: ref[array[Counter, 2]] = new array[Counter, 2]()
                    del values
                    return 100
                except ValueError as e:
                    return len(e.message) + 4
                return 0
        """)

        ctor_ir = ir[ir.index('define void @"Counter____init__"'):ir.index('define i64 @"main"')]
        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('define void @"Counter____init__"({i64}* %"self")', ctor_ir)
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"Counter____init__"', main_ir)
        self.assertIn('unwind label %"array_ctor_cleanup_landing"', main_ir)
        self.assertIn('array_ctor_cleanup_landing:', main_ir)
        self.assertIn("new_array_ctor_failed_ptr", main_ir)
        self.assertIn('invoke void @"cy_throw"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", ctor_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main(ir), 7)

    def test_new_constructor_exception_cleanup_resumes_to_outer_handler(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    raise ValueError("bad")

            def make() -> int64:
                p: ref[Box] = new Box()
                del p
                return 100

            def main() -> int64:
                try:
                    return make()
                except ValueError:
                    return 7
                return 0
        """)

        make_ir = ir[ir.index('define i64 @"make"'):ir.index('define i64 @"main"')]
        main_ir = ir[ir.index('define i64 @"main"'):]
        cleanup_ir = make_ir[make_ir.index("payload_ctor_cleanup_landing:"):]
        self.assertIn('define i64 @"make"() personality', make_ir)
        self.assertIn('invoke void @"Box____init__"', make_ir)
        self.assertIn('unwind label %"payload_ctor_cleanup_landing"', make_ir)
        self.assertIn('landingpad {i8*, i32} cleanup', cleanup_ir)
        self.assertIn('call void @"cy_dealloc"', cleanup_ir)
        self.assertIn('resume {i8*, i32}', cleanup_ir)
        self.assertNotIn('call i8* @"cy_begin_catch"', cleanup_ir)
        self.assertNotIn('invoke void @"cy_throw"', cleanup_ir)
        self.assertIn('invoke i64 @"make"()', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", make_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main(ir), 7)

    def test_user_exception_payload_constructor_failure_cleans_initialized_field(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def fail() -> int64:
                raise ValueError("bad")
                return 0

            class MyError(Exception):
                value: Tracked

                def __init__(self):
                    self.value = Tracked()
                    fail()

            def main() -> int64:
                try:
                    raise MyError
                except ValueError:
                    return destroyed
                except MyError:
                    return 20
                return 30
        """)

        main_ir = ir_function(ir, "main")
        ctor_ir = ir_function(ir, "MyError____init__")
        cleanup_ir = main_ir[main_ir.index("payload_ctor_cleanup_landing:"):]
        self.assertIn('invoke void @"MyError____init__"', main_ir)
        self.assertIn('unwind label %"payload_ctor_cleanup_landing"', main_ir)
        self.assertIn('payload_ctor_cleanup_landing:', cleanup_ir)
        self.assertNotIn('call void @"Tracked____del__"', cleanup_ir)
        self.assertIn('function_cleanup_landing:', ctor_ir)
        self.assertIn('call void @"Tracked____del__"', ctor_ir)
        self.assertIn('call void @"cy_dealloc"', cleanup_ir)
        self.assertIn('invoke void @"cy_throw"', cleanup_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertEqual(execute_linked_main(ir), 1)

    def test_user_exception_payload_constructor_no_unwind_call_keeps_later_field_cleanup(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def mark() -> int64:
                return 1

            def fail() -> int64:
                raise ValueError("bad")
                return 0

            class MyError(Exception):
                value: Tracked

                def __init__(self):
                    mark()
                    self.value = Tracked()
                    fail()

            def main() -> int64:
                try:
                    raise MyError
                except ValueError:
                    return destroyed
                except MyError:
                    return 20
                return 30
        """)

        main_ir = ir_function(ir, "main")
        ctor_ir = ir_function(ir, "MyError____init__")
        cleanup_ir = main_ir[main_ir.index("payload_ctor_cleanup_landing:"):]
        self.assertIn('invoke void @"MyError____init__"', main_ir)
        self.assertIn('unwind label %"payload_ctor_cleanup_landing"', main_ir)
        self.assertIn('payload_ctor_cleanup_landing:', cleanup_ir)
        self.assertNotIn('call void @"Tracked____del__"', cleanup_ir)
        self.assertIn('function_cleanup_landing:', ctor_ir)
        self.assertIn('call void @"Tracked____del__"', ctor_ir)
        self.assertIn('call void @"cy_dealloc"', cleanup_ir)
        self.assertIn('invoke void @"cy_throw"', cleanup_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertEqual(execute_linked_main(ir), 1)

    def test_user_exception_payload_constructor_normal_only_finally_keeps_later_field_cleanup(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def mark() -> int64:
                return 1

            def fail() -> int64:
                raise ValueError("bad")
                return 0

            class MyError(Exception):
                value: Tracked

                def __init__(self):
                    temp: int64 = 0
                    try:
                        temp = mark()
                    finally:
                        temp = temp + 0
                    self.value = Tracked()
                    fail()

            def main() -> int64:
                try:
                    raise MyError
                except ValueError:
                    return destroyed
                except MyError:
                    return 20
                return 30
        """)

        main_ir = ir_function(ir, "main")
        ctor_ir = ir_function(ir, "MyError____init__")
        cleanup_ir = main_ir[main_ir.index("payload_ctor_cleanup_landing:"):]
        self.assertIn('invoke void @"MyError____init__"', main_ir)
        self.assertIn('unwind label %"payload_ctor_cleanup_landing"', main_ir)
        self.assertIn('payload_ctor_cleanup_landing:', cleanup_ir)
        self.assertNotIn('call void @"Tracked____del__"', cleanup_ir)
        self.assertIn('function_cleanup_landing:', ctor_ir)
        self.assertIn('call void @"Tracked____del__"', ctor_ir)
        self.assertIn('call void @"cy_dealloc"', cleanup_ir)
        self.assertIn('invoke void @"cy_throw"', cleanup_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertEqual(execute_linked_main(ir), 1)

    def test_user_exception_payload_constructor_if_else_definite_fields_are_cleaned(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                amount: int64

                def __init__(self, amount: int64):
                    self.amount = amount

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + self.amount

            def fail() -> int64:
                raise ValueError("bad")
                return 0

            class MyError(Exception):
                first: Tracked
                second: Tracked

                def __init__(self, flag: bool):
                    if flag:
                        self.first = Tracked(1)
                    else:
                        self.first = Tracked(1)
                    self.second = Tracked(10)
                    fail()

            def main() -> int64:
                try:
                    raise MyError(True)
                except ValueError:
                    return destroyed
                except MyError:
                    return 20
                return 30
        """)

        main_ir = ir_function(ir, "main")
        ctor_ir = ir_function(ir, "MyError____init__")
        cleanup_ir = main_ir[main_ir.index("payload_ctor_cleanup_landing:"):]
        self.assertIn('invoke void @"MyError____init__"', main_ir)
        self.assertIn('unwind label %"payload_ctor_cleanup_landing"', main_ir)
        self.assertIn('payload_ctor_cleanup_landing:', cleanup_ir)
        self.assertNotIn('call void @"Tracked____del__"', cleanup_ir)
        self.assertIn('function_cleanup_landing:', ctor_ir)
        self.assertGreaterEqual(ctor_ir.count('call void @"Tracked____del__"'), 2)
        self.assertIn('call void @"cy_dealloc"', cleanup_ir)
        self.assertIn('invoke void @"cy_throw"', cleanup_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertEqual(execute_linked_main(ir), 11)

    def test_user_exception_payload_constructor_match_wildcard_definite_fields_are_cleaned(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                amount: int64

                def __init__(self, amount: int64):
                    self.amount = amount

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + self.amount

            def fail() -> int64:
                raise ValueError("bad")
                return 0

            class MyError(Exception):
                first: Tracked
                second: Tracked

                def __init__(self, code: int64):
                    match code:
                        case 1:
                            self.first = Tracked(1)
                        case _:
                            self.first = Tracked(1)
                    self.second = Tracked(10)
                    fail()

            def main() -> int64:
                try:
                    raise MyError(1)
                except ValueError:
                    return destroyed
                except MyError:
                    return 20
                return 30
        """)

        main_ir = ir_function(ir, "main")
        ctor_ir = ir_function(ir, "MyError____init__")
        cleanup_ir = main_ir[main_ir.index("payload_ctor_cleanup_landing:"):]
        self.assertIn('invoke void @"MyError____init__"', main_ir)
        self.assertIn('unwind label %"payload_ctor_cleanup_landing"', main_ir)
        self.assertIn('payload_ctor_cleanup_landing:', cleanup_ir)
        self.assertNotIn('call void @"Tracked____del__"', cleanup_ir)
        self.assertIn('function_cleanup_landing:', ctor_ir)
        self.assertGreaterEqual(ctor_ir.count('call void @"Tracked____del__"'), 2)
        self.assertIn('call void @"cy_dealloc"', cleanup_ir)
        self.assertIn('invoke void @"cy_throw"', cleanup_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertEqual(execute_linked_main(ir), 11)

    def test_user_exception_payload_constructor_match_bool_literals_definite_fields_are_cleaned(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                amount: int64

                def __init__(self, amount: int64):
                    self.amount = amount

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + self.amount

            def fail() -> int64:
                raise ValueError("bad")
                return 0

            class MyError(Exception):
                first: Tracked
                second: Tracked

                def __init__(self, flag: bool):
                    match flag:
                        case True:
                            self.first = Tracked(1)
                        case False:
                            self.first = Tracked(1)
                    self.second = Tracked(10)
                    fail()

            def main() -> int64:
                try:
                    raise MyError(False)
                except ValueError:
                    return destroyed
                except MyError:
                    return 20
                return 30
        """)

        main_ir = ir_function(ir, "main")
        ctor_ir = ir_function(ir, "MyError____init__")
        cleanup_ir = main_ir[main_ir.index("payload_ctor_cleanup_landing:"):]
        self.assertIn('invoke void @"MyError____init__"', main_ir)
        self.assertIn('unwind label %"payload_ctor_cleanup_landing"', main_ir)
        self.assertIn('payload_ctor_cleanup_landing:', cleanup_ir)
        self.assertNotIn('call void @"Tracked____del__"', cleanup_ir)
        self.assertIn('function_cleanup_landing:', ctor_ir)
        self.assertGreaterEqual(ctor_ir.count('call void @"Tracked____del__"'), 2)
        self.assertIn('call void @"cy_dealloc"', cleanup_ir)
        self.assertIn('invoke void @"cy_throw"', cleanup_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertEqual(execute_linked_main(ir), 11)

    def test_user_exception_payload_constructor_partial_if_fields_are_cleaned_by_runtime_flags(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                amount: int64

                def __init__(self, amount: int64):
                    self.amount = amount

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + self.amount

            def fail() -> int64:
                raise ValueError("bad")
                return 0

            class MyError(Exception):
                first: Tracked
                second: Tracked

                def __init__(self, flag: bool):
                    if flag:
                        self.first = Tracked(1)
                    self.second = Tracked(10)
                    fail()

            def run_case(flag: bool) -> int64:
                global destroyed
                destroyed = 0
                try:
                    raise MyError(flag)
                except ValueError:
                    return destroyed
                except MyError:
                    return 20
                return 30

            def main() -> int64:
                return run_case(True) * 100 + run_case(False)
        """)

        run_case_ir = ir_function(ir, "run_case")
        ctor_ir = ir[ir.index('define void @"MyError____init__"'):]
        ctor_ir = ctor_ir[:ctor_ir.index('define ', 1)] if 'define ' in ctor_ir[1:] else ctor_ir
        self.assertIn('function_cleanup_landing:', ctor_ir)
        self.assertIn('br i1', ctor_ir)
        self.assertIn('call void @"Tracked____del__"', ctor_ir)
        self.assertIn('payload_ctor_cleanup_landing:', run_case_ir)
        cleanup_ir = run_case_ir[run_case_ir.index("payload_ctor_cleanup_landing:"):]
        self.assertNotIn('call void @"Tracked____del__"', cleanup_ir)
        self.assertNotIn("__cy_legacy_exc_state", run_case_ir)
        self.assertEqual(execute_linked_main_value(ir), 1110)

    def test_user_exception_payload_constructor_direct_raise_cleans_initialized_fields_by_runtime_flags(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                amount: int64

                def __init__(self, amount: int64):
                    self.amount = amount

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + self.amount

            class MyError(Exception):
                first: Tracked
                second: Tracked

                def __init__(self, flag: bool):
                    if flag:
                        self.first = Tracked(1)
                    self.second = Tracked(10)
                    raise ValueError("bad")

            def run_case(flag: bool) -> int64:
                global destroyed
                destroyed = 0
                try:
                    raise MyError(flag)
                except ValueError:
                    return destroyed
                except MyError:
                    return 20
                return 30

            def main() -> int64:
                return run_case(True) * 100 + run_case(False)
        """)

        run_case_ir = ir_function(ir, "run_case")
        ctor_ir = ir_function(ir, "MyError____init__")
        cleanup_ir = run_case_ir[run_case_ir.index("payload_ctor_cleanup_landing:"):]
        self.assertIn('payload_ctor_cleanup_landing:', run_case_ir)
        self.assertNotIn('call void @"Tracked____del__"', cleanup_ir)
        self.assertIn('br i1', ctor_ir)
        self.assertIn('call void @"Tracked____del__"', ctor_ir)
        self.assertNotIn("__cy_legacy_exc_state", run_case_ir)
        self.assertNotIn("__cy_legacy_exc_state", ctor_ir)
        self.assertEqual(execute_linked_main_value(ir), 1110)

    def test_user_exception_payload_constructor_direct_raise_cleanup_resumes_from_helper(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                amount: int64

                def __init__(self, amount: int64):
                    self.amount = amount

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + self.amount

            class MyError(Exception):
                first: Tracked
                second: Tracked

                def __init__(self, flag: bool):
                    if flag:
                        self.first = Tracked(1)
                    self.second = Tracked(10)
                    raise ValueError("bad")

            def make(flag: bool) -> int64:
                raise MyError(flag)
                return 0

            def run_case(flag: bool) -> int64:
                global destroyed
                destroyed = 0
                try:
                    return make(flag)
                except ValueError:
                    return destroyed
                except MyError:
                    return 20
                return 30

            def main() -> int64:
                return run_case(True) * 100 + run_case(False)
        """)

        make_ir = ir_function(ir, "make")
        ctor_ir = ir_function(ir, "MyError____init__")
        cleanup_ir = make_ir[make_ir.index("payload_ctor_cleanup_landing:"):]
        self.assertIn('invoke void @"MyError____init__"', make_ir)
        self.assertIn('unwind label %"payload_ctor_cleanup_landing"', make_ir)
        self.assertIn('landingpad {i8*, i32} cleanup', cleanup_ir)
        self.assertIn('call void @"cy_dealloc"', cleanup_ir)
        self.assertIn('resume {i8*, i32}', cleanup_ir)
        self.assertNotIn('call i8* @"cy_begin_catch"', cleanup_ir)
        self.assertNotIn('call void @"Tracked____del__"', cleanup_ir)
        self.assertIn('call void @"Tracked____del__"', ctor_ir)
        self.assertNotIn("__cy_legacy_exc_state", make_ir)
        self.assertNotIn("__cy_legacy_exc_state", ctor_ir)
        self.assertEqual(execute_linked_main_value(ir), 1110)

    def test_user_exception_payload_constructor_direct_raise_allows_local_message(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                amount: int64

                def __init__(self, amount: int64):
                    self.amount = amount

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + self.amount

            class MyError(Exception):
                first: Tracked
                second: Tracked

                def __init__(self, flag: bool):
                    msg: str = "bad"
                    if flag:
                        self.first = Tracked(1)
                    self.second = Tracked(10)
                    raise ValueError(msg)

            def run_case(flag: bool) -> int64:
                global destroyed
                destroyed = 0
                try:
                    raise MyError(flag)
                except ValueError as err:
                    return destroyed * 100 + len(err.message)
                except MyError:
                    return 20
                return 30

            def main() -> int64:
                return run_case(True) * 10000 + run_case(False)
        """)

        run_case_ir = ir_function(ir, "run_case")
        ctor_ir = ir_function(ir, "MyError____init__")
        cleanup_ir = run_case_ir[run_case_ir.index("payload_ctor_cleanup_landing:"):]
        self.assertIn('payload_ctor_cleanup_landing:', run_case_ir)
        self.assertNotIn('call void @"Tracked____del__"', cleanup_ir)
        self.assertIn('call void @"Tracked____del__"', ctor_ir)
        self.assertNotIn("__cy_legacy_exc_state", run_case_ir)
        self.assertNotIn("__cy_legacy_exc_state", ctor_ir)
        self.assertEqual(execute_linked_main_value(ir), 11031003)

    def test_user_exception_payload_constructor_direct_raise_evaluates_self_message_before_cleanup(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                label: str

                def __init__(self, label: str):
                    self.label = label

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 10
                    self.label = "gone"

            class MyError(Exception):
                second: Tracked

                def __init__(self):
                    self.second = Tracked("bad")
                    raise ValueError(self.second.label)

            def main() -> int64:
                try:
                    raise MyError
                except ValueError as err:
                    return destroyed * 100 + len(err.message)
                except MyError:
                    return 20
                return 30
        """)

        main_ir = ir_function(ir, "main")
        ctor_ir = ir_function(ir, "MyError____init__")
        cleanup_ir = main_ir[main_ir.index("payload_ctor_cleanup_landing:"):]
        self.assertIn('payload_ctor_cleanup_landing:', main_ir)
        self.assertNotIn('call void @"Tracked____del__"', cleanup_ir)
        self.assertIn('call void @"Tracked____del__"', ctor_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("__cy_legacy_exc_state", ctor_ir)
        self.assertEqual(execute_linked_main_value(ir), 1003)

    def test_user_exception_payload_constructor_direct_raise_allows_message_helper(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            def echo(value: str) -> str:
                return value

            class Tracked:
                label: str

                def __init__(self, label: str):
                    self.label = label

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 10
                    self.label = "gone"

            class MyError(Exception):
                second: Tracked

                def __init__(self):
                    self.second = Tracked("bad")
                    raise ValueError(echo(self.second.label))

            def main() -> int64:
                try:
                    raise MyError
                except ValueError as err:
                    return destroyed * 100 + len(err.message)
                except MyError:
                    return 20
                return 30
        """)

        main_ir = ir_function(ir, "main")
        ctor_ir = ir_function(ir, "MyError____init__")
        cleanup_ir = main_ir[main_ir.index("payload_ctor_cleanup_landing:"):]
        self.assertIn('payload_ctor_cleanup_landing:', main_ir)
        self.assertNotIn('call void @"Tracked____del__"', cleanup_ir)
        self.assertIn('call {i8*, i64} @"echo"', ctor_ir)
        self.assertIn('call void @"Tracked____del__"', ctor_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("__cy_legacy_exc_state", ctor_ir)
        self.assertEqual(execute_linked_main_value(ir), 1003)

    def test_user_exception_payload_constructor_direct_raise_message_helper_unwind_cleans_fields(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            def fail_message() -> str:
                raise RuntimeError("boom")
                return "bad"

            class Tracked:
                label: str

                def __init__(self, label: str):
                    self.label = label

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 10

            class MyError(Exception):
                second: Tracked

                def __init__(self):
                    self.second = Tracked("bad")
                    raise ValueError(fail_message())

            def main() -> int64:
                try:
                    raise MyError
                except RuntimeError as err:
                    return destroyed * 100 + len(err.message)
                except MyError:
                    return 20
                return 30
        """)

        main_ir = ir_function(ir, "main")
        ctor_ir = ir_function(ir, "MyError____init__")
        cleanup_ir = main_ir[main_ir.index("payload_ctor_cleanup_landing:"):]
        self.assertIn('payload_ctor_cleanup_landing:', main_ir)
        self.assertNotIn('call void @"Tracked____del__"', cleanup_ir)
        self.assertIn('invoke {i8*, i64} @"fail_message"', ctor_ir)
        self.assertIn('function_cleanup_landing:', ctor_ir)
        self.assertIn('call void @"Tracked____del__"', ctor_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("__cy_legacy_exc_state", ctor_ir)
        self.assertEqual(execute_linked_main_value(ir), 1004)

    def test_user_exception_payload_constructor_failure_skips_uninitialized_field_cleanup(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def fail() -> int64:
                raise ValueError("bad")
                return 0

            class MyError(Exception):
                value: Tracked

                def __init__(self):
                    fail()
                    self.value = Tracked()

            def main() -> int64:
                try:
                    raise MyError
                except ValueError:
                    return destroyed
                except MyError:
                    return 20
                return 30
        """)

        main_ir = ir_function(ir, "main")
        cleanup_ir = main_ir[main_ir.index("payload_ctor_cleanup_landing:"):]
        self.assertIn('invoke void @"MyError____init__"', main_ir)
        self.assertIn('unwind label %"payload_ctor_cleanup_landing"', main_ir)
        self.assertIn('payload_ctor_cleanup_landing:', cleanup_ir)
        self.assertIn('call void @"cy_dealloc"', cleanup_ir)
        self.assertIn('invoke void @"cy_throw"', cleanup_ir)
        self.assertNotIn('call void @"Tracked____del__"', cleanup_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertEqual(execute_linked_main(ir), 0)

    def test_user_exception_payload_constructor_failure_skips_field_when_rhs_call_throws(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self, code: int64 = 0):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def seed() -> int64:
                raise ValueError("bad")
                return 0

            class MyError(Exception):
                value: Tracked

                def __init__(self):
                    self.value = Tracked(seed())

            def main() -> int64:
                try:
                    raise MyError
                except ValueError:
                    return destroyed
                except MyError:
                    return 20
                return 30
        """)

        main_ir = ir_function(ir, "main")
        cleanup_ir = main_ir[main_ir.index("payload_ctor_cleanup_landing:"):]
        self.assertIn('invoke void @"MyError____init__"', main_ir)
        self.assertIn('unwind label %"payload_ctor_cleanup_landing"', main_ir)
        self.assertIn('payload_ctor_cleanup_landing:', cleanup_ir)
        self.assertIn('call void @"cy_dealloc"', cleanup_ir)
        self.assertIn('invoke void @"cy_throw"', cleanup_ir)
        self.assertNotIn('call void @"Tracked____del__"', cleanup_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertEqual(execute_linked_main(ir), 0)

    def test_new_array_constructor_exception_cleanup_resumes_to_outer_handler(self):
        module, ir = compile_source("""
            class Counter:
                def __init__(self):
                    raise ValueError("bad")

            def make() -> int64:
                values: ref[array[Counter, 2]] = new array[Counter, 2]()
                del values
                return 100

            def main() -> int64:
                try:
                    return make()
                except ValueError:
                    return 7
                return 0
        """)

        make_ir = ir[ir.index('define i64 @"make"'):ir.index('define i64 @"main"')]
        main_ir = ir[ir.index('define i64 @"main"'):]
        cleanup_ir = make_ir[make_ir.index("array_ctor_cleanup_landing:"):]
        self.assertIn('define i64 @"make"() personality', make_ir)
        self.assertIn('invoke void @"Counter____init__"', make_ir)
        self.assertIn('unwind label %"array_ctor_cleanup_landing"', make_ir)
        self.assertIn('landingpad {i8*, i32} cleanup', cleanup_ir)
        self.assertIn("new_array_ctor_failed_ptr", make_ir)
        self.assertIn('call void @"cy_dealloc"', cleanup_ir)
        self.assertIn('resume {i8*, i32}', cleanup_ir)
        self.assertNotIn('call i8* @"cy_begin_catch"', cleanup_ir)
        self.assertNotIn('invoke void @"cy_throw"', cleanup_ir)
        self.assertIn('invoke i64 @"make"()', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", make_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main(ir), 7)

    def test_new_array_constructor_failure_cleans_constructed_prefix_only(self):
        module, ir = compile_source("""
            constructed: int64 = 0
            destroyed: int64 = 0

            class Counter:
                def __init__(self):
                    global constructed
                    constructed = constructed + 1
                    if constructed == 2:
                        raise ValueError("bad")

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def make() -> int64:
                values: ref[array[Counter, 3]] = new array[Counter, 3]()
                del values
                return 100

            def main() -> int64:
                try:
                    return make()
                except ValueError:
                    return destroyed
                return 0
        """)

        make_ir = ir_function(ir, "make")
        cleanup_ir = make_ir[make_ir.index("array_ctor_cleanup_landing:"):]
        self.assertIn('invoke void @"Counter____init__"', make_ir)
        self.assertIn('unwind label %"array_ctor_cleanup_landing"', make_ir)
        self.assertIn('landingpad {i8*, i32} cleanup', cleanup_ir)
        self.assertIn('call void @"Counter____del__"', cleanup_ir)
        self.assertIn("new_array_ctor_failed_ptr", cleanup_ir)
        self.assertIn('resume {i8*, i32}', cleanup_ir)
        self.assertNotIn("__cy_legacy_exc_state", make_ir)
        self.assertNotIn("call_exc_flag", make_ir)
        self.assertEqual(execute_linked_main(ir), 1)

    def test_uncaught_constructor_exception_in_main_rethrows_to_safe_entry_after_call(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    raise ValueError("bad")

            def main() -> int64:
                b = Box()
                return 9
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"Box____init__"({i64}* %"b_addr")', main_ir)
        self.assertIn('unwind label %"main_uncaught_landing"', main_ir)
        self.assertIn("main_uncaught_landing:", main_ir)
        uncaught_block = ir_block(main_ir, "main_uncaught_trap")
        self.assertIn('invoke void @"cy_rethrow"', uncaught_block)
        self.assertNotIn('call void @"cy_panic_null_ref"()', uncaught_block)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)

    def test_method_exception_propagates_through_method_chain(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    pass

                def leaf(self) -> int64:
                    raise RuntimeError
                    return 1

                def mark(self) -> int64:
                    raise ValueError
                    return 2

                def middle(self) -> int64:
                    self.leaf()
                    self.mark()
                    return 99

            def main() -> int64:
                b = Box()
                try:
                    return b.middle()
                except RuntimeError:
                    return 11
                except ValueError:
                    return 22
                return 0
        """)

        leaf_ir = ir[ir.index('define i64 @"Box__leaf"'):ir.index('define i64 @"Box__mark"')]
        middle_ir = ir[ir.index('define i64 @"Box__middle"'):ir.index('define i64 @"main"')]
        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('define i64 @"Box__leaf"({i64}* %"self")', leaf_ir)
        self.assertIn('define i64 @"Box__middle"({i64}* %"self")', middle_ir)
        self.assertIn('call i64 @"Box__leaf"({i64}* %"self")', middle_ir)
        self.assertIn('invoke i64 @"Box__middle"({i64}* %"b_addr")', main_ir)
        self.assertIn('landingpad {i8*, i32}', main_ir)
        self.assertIn('call void @"cy_end_catch"()', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", leaf_ir)
        self.assertNotIn("__cy_legacy_exc_state", middle_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main(ir), 11)

    def test_try_body_local_destructor_survives_except_dispatch_on_raise_until_return(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def run() -> int64:
                try:
                    value = Tracked()
                    raise ValueError
                except ValueError:
                    return 1 + destroyed * 10
                return 0

            def main() -> int64:
                result = run()
                return result + destroyed * 100
        """)

        run_ir = ir_function(ir, "run")
        self.assertIn('@"Tracked____del__"', run_ir)
        self.assertIn('call void @"cy_cleanup_stack_drain_and_destroy"', run_ir)
        self.assertEqual(execute_linked_main(ir), 101)

    def test_try_outer_local_is_not_cleaned_before_except_dispatch(self):
        module, ir = compile_source("""
            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    pass

                def value(self) -> int64:
                    return 4

            def main() -> int64:
                outer = Tracked()
                try:
                    raise ValueError
                except ValueError:
                    return outer.value()
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        raise_path_start = main_ir.index('invoke_normal_1:')
        raise_path_ir = main_ir[raise_path_start:main_ir.index('zero_try_landing:', raise_path_start)]
        value_call_index = main_ir.index('invoke i64 @"Tracked__value"')
        dtor_index = main_ir.index('call void @"Tracked____del__"', value_call_index)
        return_index = main_ir.index('ret i64 %"call', dtor_index)
        self.assertNotIn('call void @"Tracked____del__"', raise_path_ir)
        self.assertLess(dtor_index, return_index)
        self.assertEqual(execute_linked_main(ir), 4)

    def test_method_call_exception_cleans_function_scope_before_propagating(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Box:
                def __init__(self):
                    pass

                def fail(self) -> int64:
                    raise RuntimeError("method")
                    return 0

            def run() -> int64:
                guard = Tracked()
                box = Box()
                return box.fail()

            def main() -> int64:
                try:
                    return run()
                except RuntimeError:
                    return destroyed
                return 0
        """)

        run_ir = ir_function(ir, "run")
        self.assertIn('invoke i64 @"Box__fail"', run_ir)
        self.assertIn("function_cleanup_landing", run_ir)
        self.assertIn('call void @"Tracked____del__"', run_ir)
        self.assertNotIn("__cy_legacy_exc_state", run_ir)
        self.assertNotIn("call_exc_flag", run_ir)
        self.assertEqual(execute_linked_main(ir), 1)

    def test_except_body_local_destructor_survives_after_except_until_function_exit(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def run() -> int64:
                result = 0
                try:
                    raise ValueError
                except ValueError:
                    value = Tracked()
                    result = 5
                return result + destroyed * 10

            def main() -> int64:
                result = run()
                return result + destroyed * 100
        """)

        run_ir = ir_function(ir, "run")
        self.assertIn('@"Tracked____del__"', run_ir)
        self.assertIn('call void @"cy_cleanup_stack_drain_and_destroy"', run_ir)
        self.assertEqual(execute_linked_main(ir), 105)

    def test_except_body_local_destructor_runs_before_return(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def run() -> int64:
                try:
                    raise ValueError
                except ValueError:
                    value = Tracked()
                    return 7 + destroyed * 10
                return 0

            def main() -> int64:
                result = run()
                return result + destroyed * 100
        """)

        run_ir = ir_function(ir, "run")
        self.assertIn('@"Tracked____del__"', run_ir)
        self.assertLess(
            run_ir.index('call void @"cy_cleanup_stack_drain_and_destroy"'),
            run_ir.index('ret i64'),
        )
        self.assertEqual(execute_linked_main(ir), 107)

    def test_raise_inside_except_without_outer_try_rethrows_to_safe_entry(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError
                except ValueError:
                    raise RuntimeError
                return 9
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        except_entry_ir = ir_block(main_ir, "zero_try_catch_0_ValueError")
        uncaught_block = ir_block(main_ir, "main_uncaught_trap")
        self.assertIn('invoke void @"cy_rethrow"', uncaught_block)
        self.assertNotIn('call void @"cy_panic_null_ref"()', uncaught_block)
        self.assertIn("unreachable", main_ir)
        self.assertNotIn('br label %"zero_try_after"', except_entry_ir)

    def test_raise_inside_except_can_be_caught_by_outer_try(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    try:
                        raise ValueError
                    except ValueError:
                        raise RuntimeError
                except RuntimeError:
                    return 4
                return 0
        """)

        self.assertEqual(execute_linked_main(ir), 4)

    def test_bare_raise_outside_except_is_rejected(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    raise
                    return 0
            """)

    def test_bare_raise_inside_nested_function_in_except_is_rejected(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    try:
                        raise ValueError
                    except ValueError:
                        def inner() -> int64:
                            raise
                            return 0
                        return inner()
                    return 0
            """)

    def test_bare_raise_inside_except_without_outer_try_rethrows_to_safe_entry(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError
                except ValueError:
                    raise
                return 9
        """)

        main_ir = ir_function(ir, "main")
        catch_ir = ir_block(main_ir, "zero_try_catch_0_ValueError")
        uncaught_block = ir_block(main_ir, "main_uncaught_trap")
        self.assertIn('call void @"cy_end_catch"()', catch_ir)
        self.assertIn('invoke void @"cy_throw"', catch_ir)
        self.assertIn('unwind label %"main_uncaught_landing"', catch_ir)
        self.assertIn('invoke void @"cy_rethrow"', uncaught_block)
        self.assertNotIn('br label %"zero_try_after"', catch_ir)

    def test_bare_raise_inside_except_reraises_original_exception_to_outer_try(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    try:
                        raise ValueError
                    except ValueError:
                        raise
                except RuntimeError:
                    return 1
                except ValueError:
                    return 7
                return 0
        """)

        self.assertEqual(execute_linked_main(ir), 7)

    def test_destructor_can_propagate_direct_raise(self):
        module, ir = compile_source("""
            class Box:
                def __del__(self):
                    raise ValueError

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except ValueError:
                    return 9
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nValueError\n",
        )

    def test_destructor_can_propagate_direct_user_exception_constructor_raise(self):
        module, ir = compile_source("""
            class MyError(Exception):
                code: int64

                def __init__(self, code: int64):
                    self.code = code

            class Box:
                def __del__(self):
                    raise MyError(7)

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except MyError as err:
                    return err.code
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nMyError\n",
        )

    def test_destructor_can_propagate_direct_function_exception(self):
        module, ir = compile_source("""
            def fail():
                raise RuntimeError

            class Box:
                def __del__(self):
                    fail()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_body_call='call void @"fail"',
        )

    def test_destructor_can_propagate_direct_function_user_exception_constructor(self):
        module, ir = compile_source("""
            class MyError(Exception):
                code: int64

                def __init__(self, code: int64):
                    self.code = code

            def fail():
                raise MyError(7)

            class Box:
                def __del__(self):
                    fail()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except MyError as err:
                    return err.code
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nMyError\n",
            expected_body_call='call void @"fail"',
        )

    def test_destructor_can_propagate_staticmethod_exception(self):
        module, ir = compile_source("""
            class Helper:
                @staticmethod
                def fail():
                    raise RuntimeError

            class Box:
                def __del__(self):
                    Helper.fail()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_body_call='call void @"Helper__fail"',
        )

    def test_destructor_can_propagate_nested_staticmethod_exception(self):
        module, ir = compile_source("""
            class Helper:
                @staticmethod
                def fail():
                    raise RuntimeError

            def outer():
                Helper.fail()

            class Box:
                def __del__(self):
                    outer()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_body_call='call void @"outer"',
            outer_call=("outer", 'call void @"Helper__fail"'),
        )

    def test_destructor_can_propagate_nested_staticmethod_local_constructor_method_exception(self):
        module, ir = compile_source("""
            class Helper:
                def fail(self):
                    raise RuntimeError

            class Factory:
                @staticmethod
                def outer():
                    h = Helper()
                    h.fail()

            class Box:
                def __del__(self):
                    Factory.outer()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_body_call='call void @"Factory__outer"',
            outer_call=("Factory__outer", 'call void @"Helper__fail"'),
        )

    def test_destructor_can_propagate_nested_staticmethod_local_constructor_field_method_exception(self):
        module, ir = compile_source("""
            class Leaf:
                def fail(self):
                    raise RuntimeError

            class Helper:
                leaf: Leaf

                def __init__(self):
                    self.leaf = Leaf()

            class Factory:
                @staticmethod
                def outer():
                    h = Helper()
                    h.leaf.fail()

            class Box:
                def __del__(self):
                    Factory.outer()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_body_call='call void @"Factory__outer"',
            outer_call=("Factory__outer", 'call void @"Leaf__fail"'),
        )

    def test_destructor_can_propagate_self_method_exception(self):
        module, ir = compile_source("""
            class Box:
                def fail(self):
                    raise RuntimeError

                def __del__(self):
                    self.fail()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_body_call='call void @"Box__fail"',
        )

    def test_destructor_can_propagate_nested_self_method_exception(self):
        module, ir = compile_source("""
            class Box:
                def fail(self):
                    raise RuntimeError

                def outer(self):
                    self.fail()

                def __del__(self):
                    self.outer()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_body_call='call void @"Box__outer"',
            outer_call=("Box__outer", 'call void @"Box__fail"'),
        )

    def test_destructor_can_propagate_nested_self_method_ref_alias_exception(self):
        module, ir = compile_source("""
            class Box:
                def fail(self):
                    raise RuntimeError

                def outer(self):
                    borrowed: ref[Box] = ref(self)
                    borrowed.fail()

                def __del__(self):
                    self.outer()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_body_call='call void @"Box__outer"',
            outer_call=("Box__outer", 'call void @"Box__fail"'),
        )

    def test_destructor_can_propagate_branch_local_self_ref_alias_method_exception(self):
        module, ir = compile_source("""
            class Box:
                def fail(self):
                    raise RuntimeError

                def outer(self):
                    if 1 == 1:
                        borrowed: ref[Box] = ref(self)
                        borrowed.fail()

                def __del__(self):
                    self.outer()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_body_call='call void @"Box__outer"',
            outer_call=("Box__outer", 'call void @"Box__fail"'),
        )

    def test_destructor_allows_self_ref_alias_reassigned_in_branch(self):
        module, ir = compile_source("""
            armed: bool = True

            class Box:
                def fail(self):
                    raise RuntimeError

                def outer(self):
                    alias: ref[Box] = ref(self)
                    if 1 == 1:
                        other = self
                        alias = ref(other)
                    alias.fail()

                def __del__(self):
                    global armed
                    if not armed:
                        return
                    armed = False
                    self.outer()

            def main() -> int64:
                b = Box()
                return 0
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_return=0,
            inner_name=None,
            expected_body_call='call void @"Box__outer"',
            outer_call=("Box__outer", 'invoke void @"Box__fail"'),
        )

    def test_destructor_rejects_for_target_shadowed_receiver_in_loop_body(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Helper:
                    def fail(self):
                        raise RuntimeError

                class Box:
                    def fail(self):
                        raise RuntimeError

                    def __del__(self):
                        h = Helper()
                        values: list[Box] = []
                        for h in values:
                            h.fail()

                def main() -> int64:
                    b = Box()
                    return 0
            """)

    def test_destructor_rejects_incompatible_function_scoped_for_target_redefinition(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Helper:
                    def fail(self):
                        raise RuntimeError

                class Box:
                    def __del__(self):
                        h = Helper()
                        values: list[int64] = [1]
                        for h in values:
                            pass
                        h.fail()

                def main() -> int64:
                    b = Box()
                    return 0
            """)

    def test_destructor_keeps_outer_receiver_with_distinct_for_target(self):
        module, ir = compile_source("""
            class Helper:
                def fail(self):
                    raise RuntimeError

            class Box:
                def __del__(self):
                    h = Helper()
                    values: list[int64] = [1]
                    for item in values:
                        pass
                    h.fail()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_body_call='invoke void @"Helper__fail"',
        )

    def test_destructor_can_propagate_nested_self_method_local_constructor_method_exception(self):
        module, ir = compile_source("""
            class Helper:
                def fail(self):
                    raise RuntimeError

            class Box:
                def outer(self):
                    h = Helper()
                    h.fail()

                def __del__(self):
                    self.outer()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_body_call='call void @"Box__outer"',
            outer_call=("Box__outer", 'call void @"Helper__fail"'),
        )

    def test_destructor_can_propagate_self_field_method_exception(self):
        module, ir = compile_source("""
            class Helper:
                def fail(self):
                    raise RuntimeError

            class Box:
                helper: Helper

                def __init__(self):
                    self.helper = Helper()

                def __del__(self):
                    self.helper.fail()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_body_call='call void @"Helper__fail"',
        )

    def test_destructor_throw_during_active_unwind_reports_unraisable_and_preserves_outer(self):
        module, ir = compile_source("""
            class Box:
                def __del__(self):
                    raise RuntimeError

            def inner() -> int64:
                b = Box()
                raise ValueError
                return 0

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
                except ValueError:
                    return 9
        """)

        inner_ir = ir_function(ir, "inner")
        del_ir = ir_function(ir, "Box____del__")
        self.assertIn('call void @"Box____del__"', inner_ir)
        self.assertNotIn('invoke void @"Box____del__"', inner_ir)
        self.assertNotIn('cy_terminate', inner_ir)
        self.assertIn('invoke void @"__cy_dtor_body__Box____del__"', del_ir)
        self.assertIn('call void @"__cy_report_unraisable_exception"', del_ir)
        self.assertNotIn("__cy_legacy_exc_state", inner_ir)
        self.assertNotIn("call_exc_flag", inner_ir)
        value, stderr = execute_linked_main_with_stderr(ir)
        self.assertEqual(value, 9)
        self.assertEqual(
            stderr, "Exception ignored in: Box.__del__\nRuntimeError\n"
        )

    def test_destructor_can_call_static_no_unwind_helper(self):
        module, ir = compile_source("""
            def helper() -> int64:
                return 1

            class Box:
                def __del__(self):
                    helper()

            def main() -> int64:
                b = Box()
                return 0
        """)

        del_ir = ir_function(ir, "Box____del__")
        self.assertIn('call i64 @"helper"()', del_ir)
        self.assertNotIn("__cy_legacy_exc_state", del_ir)
        self.assertNotIn("call_exc_flag", del_ir)
        self.assertEqual(execute_linked_main(ir), 0)

    def test_destructor_can_call_static_no_unwind_helper_chain(self):
        module, ir = compile_source("""
            def leaf(x: int64) -> int64:
                return x + 1

            def helper() -> int64:
                return leaf(1) + 2

            class Box:
                def __del__(self):
                    helper()

            def main() -> int64:
                b = Box()
                return 0
        """)

        del_ir = ir_function(ir, "Box____del__")
        helper_ir = ir_function(ir, "helper")
        self.assertIn('call i64 @"helper"()', del_ir)
        self.assertIn('call i64 @"leaf"(i64 1)', helper_ir)
        self.assertNotIn("__cy_legacy_exc_state", del_ir)
        self.assertNotIn("call_exc_flag", del_ir)
        self.assertEqual(execute_linked_main(ir), 0)

    def test_destructor_can_construct_static_no_unwind_value(self):
        module, ir = compile_source("""
            class Helper:
                value: int64

                def __init__(self):
                    self.value = 7

            class Box:
                def __del__(self):
                    h = Helper()

            def main() -> int64:
                b = Box()
                return 0
        """)

        del_ir = ir_function(ir, "Box____del__")
        self.assertIn('call void @"Helper____init__"', del_ir)
        self.assertNotIn("__cy_legacy_exc_state", del_ir)
        self.assertNotIn("call_exc_flag", del_ir)
        self.assertEqual(execute_linked_main(ir), 0)

    def test_destructor_can_construct_nested_static_no_unwind_value(self):
        module, ir = compile_source("""
            class Leaf:
                value: int64

                def __init__(self):
                    self.value = 7

            class Helper:
                leaf: Leaf

                def __init__(self):
                    self.leaf = Leaf()

            class Box:
                def __del__(self):
                    h = Helper()

            def main() -> int64:
                b = Box()
                return 0
        """)

        del_ir = ir_function(ir, "Box____del__")
        self.assertIn('call void @"Helper____init__"', del_ir)
        self.assertNotIn("__cy_legacy_exc_state", del_ir)
        self.assertNotIn("call_exc_flag", del_ir)
        self.assertEqual(execute_linked_main(ir), 0)

    def test_destructor_allows_recursive_helper(self):
        module, ir = compile_source("""
            def helper(n: int64) -> int64:
                if n <= 0:
                    return 0
                return helper(n - 1)

            class Box:
                def __del__(self):
                    helper(2)

            def main() -> int64:
                b = Box()
                return 0
        """)

        del_ir = ir_function(ir, "Box____del__")
        self.assertIn('call i64 @"helper"(i64 2)', del_ir)
        self.assertNotIn("__cy_dtor_body__Box____del__", ir)
        self.assertEqual(execute_linked_main(ir), 0)

    def test_destructor_can_propagate_local_constructor_method_exception(self):
        module, ir = compile_source("""
            class Helper:
                def fail(self):
                    raise RuntimeError

            class Box:
                def __del__(self):
                    h = Helper()
                    h.fail()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_body_call='call void @"Helper__fail"',
        )

    def test_destructor_can_propagate_local_constructor_field_method_exception(self):
        module, ir = compile_source("""
            class Leaf:
                def fail(self):
                    raise RuntimeError

            class Helper:
                leaf: Leaf

                def __init__(self):
                    self.leaf = Leaf()

            class Box:
                def __del__(self):
                    h = Helper()
                    h.leaf.fail()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_body_call='call void @"Leaf__fail"',
        )

    def test_destructor_can_propagate_local_constructor_alias_method_exception(self):
        module, ir = compile_source("""
            class Helper:
                def fail(self):
                    raise RuntimeError

            class Box:
                def __del__(self):
                    h = Helper()
                    first = h
                    second = first
                    second.fail()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_body_call='call void @"Helper__fail"',
        )

    def test_destructor_can_propagate_local_constructor_field_method_through_alias(self):
        module, ir = compile_source("""
            class Leaf:
                def fail(self):
                    raise RuntimeError

            class Helper:
                leaf: Leaf

                def __init__(self):
                    self.leaf = Leaf()

            class Box:
                def __del__(self):
                    h = Helper()
                    leaf = h.leaf
                    leaf.fail()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_body_call='call void @"Leaf__fail"',
        )

    def test_destructor_can_propagate_nested_helper_local_constructor_field_method_through_alias(self):
        module, ir = compile_source("""
            class Leaf:
                def fail(self):
                    raise RuntimeError

            class Helper:
                leaf: Leaf

                def __init__(self):
                    self.leaf = Leaf()

            class Box:
                def outer(self):
                    h = Helper()
                    leaf = h.leaf
                    leaf.fail()

                def __del__(self):
                    self.outer()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_body_call='call void @"Box__outer"',
            outer_call=("Box__outer", 'call void @"Leaf__fail"'),
        )

    def test_destructor_allows_cleanup_owning_local_constructor_field_method_through_alias(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Leaf:
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

                def fail(self):
                    raise RuntimeError

            class Helper:
                leaf: Leaf

                def __init__(self):
                    self.leaf = Leaf()

            class Box:
                def __del__(self):
                    h = Helper()
                    leaf = h.leaf
                    leaf.fail()

            def main() -> int64:
                b = Box()
                return 0
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_return=0,
            inner_name=None,
            expected_body_call='invoke void @"Leaf__fail"',
        )

    def test_destructor_allows_cleanup_owning_nested_helper_local_constructor_field_alias(self):
        module, ir = compile_source("""
            class Leaf:
                def __del__(self):
                    pass

                def fail(self):
                    raise RuntimeError

            class Helper:
                leaf: Leaf

                def __init__(self):
                    self.leaf = Leaf()

            class Box:
                def outer(self):
                    h = Helper()
                    leaf = h.leaf
                    leaf.fail()

                def __del__(self):
                    self.outer()

            def main() -> int64:
                b = Box()
                return 0
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_return=0,
            inner_name=None,
            expected_body_call='call void @"Box__outer"',
            outer_call=("Box__outer", 'invoke void @"Leaf__fail"'),
        )

    def test_destructor_allows_exception_propagating_method_through_self_alias(self):
        module, ir = compile_source("""
            armed: bool = True

            class Box:
                def fail(self):
                    raise RuntimeError

                def __del__(self):
                    global armed
                    if not armed:
                        return
                    armed = False
                    other = self
                    other.fail()

            def main() -> int64:
                b = Box()
                return 0
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_return=0,
            inner_name=None,
            expected_body_call='invoke void @"Box__fail"',
        )

    def test_destructor_can_propagate_self_ref_alias_method_exception(self):
        module, ir = compile_source("""
            class Box:
                def fail(self):
                    raise RuntimeError

                def __del__(self):
                    borrowed: ref[Box] = ref(self)
                    alias = borrowed
                    alias.fail()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_body_call='call void @"Box__fail"',
        )

    def test_destructor_can_propagate_self_cref_alias_const_method_exception(self):
        module, ir = compile_source("""
            class Box:
                @const
                def fail(self):
                    raise RuntimeError

                def __del__(self):
                    borrowed: cref[Box] = cref(self)
                    alias = borrowed
                    alias.fail()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_body_call='call void @"Box__fail"',
        )

    def test_destructor_cannot_use_cref_self_alias_for_mutable_throwing_method(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Box:
                    def fail(self):
                        raise RuntimeError

                    def __del__(self):
                        borrowed: cref[Box] = cref(self)
                        borrowed.fail()

                def main() -> int64:
                    b = Box()
                    return 0
            """)

    def test_destructor_allows_helper_that_constructs_value(self):
        module, ir = compile_source("""
            class Helper:
                def __init__(self):
                    raise RuntimeError

            def make_helper():
                h = Helper()

            class Box:
                def __del__(self):
                    make_helper()

            def main() -> int64:
                b = Box()
                return 0
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_return=0,
            inner_name=None,
            expected_body_call='call void @"make_helper"',
        )

    def test_destructor_allows_helper_that_calls_runtime_function_value(self):
        module, ir = compile_source("""
            def inc(x: int64) -> int64:
                return x + 1

            def call_value():
                f: callable[[int64], int64] = inc
                f(1)

            class Box:
                def __del__(self):
                    call_value()

            def main() -> int64:
                b = Box()
                return 0
        """)

        del_ir = ir_function(ir, "Box____del__")
        self.assertIn('call void @"call_value"', del_ir)
        self.assertNotIn("__cy_dtor_body__Box____del__", ir)
        self.assertNotIn("personality", del_ir)
        self.assertEqual(execute_linked_main(ir), 0)

    def test_destructor_allows_staticmethod_helper_that_constructs_value(self):
        module, ir = compile_source("""
            class Helper:
                def __init__(self):
                    raise RuntimeError

            class Factory:
                @staticmethod
                def make():
                    h = Helper()

            class Box:
                def __del__(self):
                    Factory.make()

            def main() -> int64:
                b = Box()
                return 0
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_return=0,
            inner_name=None,
            expected_body_call='call void @"Factory__make"',
        )

    def test_destructor_allows_nested_staticmethod_helper_that_constructs_value(self):
        module, ir = compile_source("""
            class Helper:
                def __init__(self):
                    raise RuntimeError

            class Factory:
                @staticmethod
                def make():
                    h = Helper()

            def outer():
                Factory.make()

            class Box:
                def __del__(self):
                    outer()

            def main() -> int64:
                b = Box()
                return 0
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_return=0,
            inner_name=None,
            expected_body_call='call void @"outer"',
            outer_call=("outer", 'call void @"Factory__make"'),
        )

    def test_destructor_allows_staticmethod_helper_that_calls_runtime_function_value(self):
        module, ir = compile_source("""
            def inc(x: int64) -> int64:
                return x + 1

            class Factory:
                @staticmethod
                def call_value():
                    f: callable[[int64], int64] = inc
                    f(1)

            class Box:
                def __del__(self):
                    Factory.call_value()

            def main() -> int64:
                b = Box()
                return 0
        """)

        del_ir = ir_function(ir, "Box____del__")
        self.assertIn('call void @"Factory__call_value"', del_ir)
        self.assertNotIn("__cy_dtor_body__Box____del__", ir)
        self.assertNotIn("personality", del_ir)
        self.assertEqual(execute_linked_main(ir), 0)

    def test_destructor_allows_self_method_that_constructs_value(self):
        module, ir = compile_source("""
            class Helper:
                def __init__(self):
                    raise RuntimeError

            class Box:
                def fail(self):
                    h = Helper()

                def __del__(self):
                    self.fail()

            def main() -> int64:
                b = Box()
                return 0
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_return=0,
            inner_name=None,
            expected_body_call='call void @"Box__fail"',
        )

    def test_destructor_allows_nested_self_method_that_constructs_value(self):
        module, ir = compile_source("""
            class Helper:
                def __init__(self):
                    raise RuntimeError

            class Box:
                def outer(self):
                    h = Helper()

                def __del__(self):
                    self.outer()

            def main() -> int64:
                b = Box()
                return 0
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_return=0,
            inner_name=None,
            expected_body_call='call void @"Box__outer"',
        )

    def test_destructor_can_propagate_nested_helper_local_constructor_alias_method_exception(self):
        module, ir = compile_source("""
            class Helper:
                def fail(self):
                    raise RuntimeError

            class Box:
                def outer(self):
                    h = Helper()
                    first = h
                    second = first
                    second.fail()

                def __del__(self):
                    self.outer()

            def inner() -> int64:
                b = Box()
                return 1

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_body_call='call void @"Box__outer"',
            outer_call=("Box__outer", 'call void @"Helper__fail"'),
        )

    def test_destructor_allows_self_method_that_calls_runtime_function_value(self):
        module, ir = compile_source("""
            def inc(x: int64) -> int64:
                return x + 1

            class Box:
                def fail(self):
                    f: callable[[int64], int64] = inc
                    f(1)

                def __del__(self):
                    self.fail()

            def main() -> int64:
                b = Box()
                return 0
        """)

        del_ir = ir_function(ir, "Box____del__")
        self.assertIn('call void @"Box__fail"', del_ir)
        self.assertNotIn("__cy_dtor_body__Box____del__", ir)
        self.assertNotIn("personality", del_ir)
        self.assertEqual(execute_linked_main(ir), 0)

    def test_destructor_allows_self_field_method_that_constructs_value(self):
        module, ir = compile_source("""
            class Hidden:
                def __init__(self):
                    raise RuntimeError

            class Helper:
                def fail(self):
                    h = Hidden()

            class Box:
                helper: Helper

                def __init__(self):
                    self.helper = Helper()

                def __del__(self):
                    self.helper.fail()

            def main() -> int64:
                b = Box()
                return 0
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_return=0,
            inner_name=None,
            expected_body_call='call void @"Helper__fail"',
        )

    def test_destructor_allows_throwing_constructor(self):
        module, ir = compile_source("""
            class Helper:
                def __init__(self):
                    raise RuntimeError

            class Box:
                def __del__(self):
                    h = Helper()

            def main() -> int64:
                b = Box()
                return 0
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_return=0,
            inner_name=None,
            expected_body_call='call void @"Helper____init__"',
        )

    def test_destructor_allows_constructing_cleanup_owning_value(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Helper:
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Box:
                def __del__(self):
                    h = Helper()

            def exercise():
                b = Box()

            def main() -> int64:
                exercise()
                return destroyed
        """)

        del_ir = ir_function(ir, "Box____del__")
        self.assertIn('call void @"Helper____del__"', del_ir)
        self.assertNotIn("__cy_dtor_body__Box____del__", ir)
        self.assertNotIn("personality", del_ir)
        self.assertEqual(execute_linked_main(ir), 1)

    def test_destructor_allows_constructing_recursive_class_value(self):
        module, ir = compile_source("""
            class Node:
                next: ref[Node]

                def __init__(self):
                    pass

            class Box:
                def __del__(self):
                    n = Node()

            def main() -> int64:
                b = Box()
                return 0
        """)

        del_ir = ir_function(ir, "Box____del__")
        self.assertIn('call void @"Node____init__"', del_ir)
        self.assertNotIn("__cy_dtor_body__Box____del__", ir)
        self.assertEqual(execute_linked_main(ir), 0)

    def test_destructor_allows_runtime_function_value(self):
        module, ir = compile_source("""
            def inc(x: int64) -> int64:
                return x + 1

            class Box:
                def __del__(self):
                    f: callable[[int64], int64] = inc
                    f(1)

            def main() -> int64:
                b = Box()
                return 0
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="",
            expected_return=0,
            inner_name=None,
        )

    def test_destructor_cannot_call_exception_propagating_vref_method(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Base:
                    def fail(self):
                        raise RuntimeError

                class Box(Base):
                    def __del__(self):
                        v: vref[Base] = vref[Base](self)
                        v.fail()

                def main() -> int64:
                    b = Box()
                    return 0
            """)

    def test_destructor_allows_exception_propagating_protocol_vref_method(self):
        module, ir = compile_source("""
            class Failable(Protocol):
                @interface
                def fail(self) -> NoneType: ...

            class Box:
                def fail(self):
                    raise RuntimeError

                def __del__(self):
                    v: vref[Failable] = vref[Failable](self)
                    v.fail()

            def main() -> int64:
                b = Box()
                return 0
        """)

        self._assert_unraisable_destructor_wrapper(
            ir,
            expected_stderr="Exception ignored in: Box.__del__\nRuntimeError\n",
            expected_return=0,
            inner_name=None,
        )
