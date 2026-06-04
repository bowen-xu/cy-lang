import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from cyc.codegen import unicode_grapheme_data as static_data
from tools.generate_unicode_grapheme_data import (
    collect_grapheme_tables,
    format_python_module,
    grapheme_cluster_count,
    main,
    merge_ranges,
    parse_grapheme_break_tests,
    parse_property_ranges,
    validate_grapheme_break_tests,
)


def _contains_codepoint(ranges, codepoint: int) -> bool:
    return any(low <= codepoint <= high for low, high, _label in ranges)


def _sample_grapheme_tables():
    return {
        "GRAPHEME_CR_RANGES": [(0x000D, 0x000D)],
        "GRAPHEME_LF_RANGES": [(0x000A, 0x000A)],
        "GRAPHEME_CONTROL_RANGES": [(0x0000, 0x0009)],
        "GRAPHEME_EXTEND_RANGES": [(0x0300, 0x0308), (0x094D, 0x094D)],
        "GRAPHEME_PREPEND_RANGES": [(0x0600, 0x0600)],
        "GRAPHEME_REGIONAL_INDICATOR_RANGES": [(0x1F1E6, 0x1F1FF)],
        "GRAPHEME_HANGUL_L_RANGES": [(0x1100, 0x1100)],
        "GRAPHEME_HANGUL_V_RANGES": [(0x1161, 0x1161)],
        "GRAPHEME_HANGUL_T_RANGES": [(0x11A8, 0x11A8)],
        "GRAPHEME_ZWJ_RANGES": [(0x200D, 0x200D)],
        "GRAPHEME_INCB_CONSONANT_RANGES": [(0x0915, 0x0915)],
        "GRAPHEME_INCB_EXTEND_RANGES": [(0x0300, 0x0308)],
        "GRAPHEME_INCB_LINKER_RANGES": [(0x094D, 0x094D)],
        "EXTENDED_PICTOGRAPHIC_RANGES": [(0x1F600, 0x1F600)],
    }


class UnicodeGraphemeDataGeneratorTests(unittest.TestCase):
    def test_parse_property_ranges_ignores_comments_and_unwanted_properties(self):
        ranges = parse_property_ranges(
            """
            0300..0301 ; Extend # Mn [2]
            0600       ; Prepend
            1100       ; L
            """,
            {"Extend", "Prepend"},
        )

        self.assertEqual(ranges["Extend"], [(0x0300, 0x0301)])
        self.assertEqual(ranges["Prepend"], [(0x0600, 0x0600)])

    def test_merge_ranges_merges_adjacent_and_overlapping_ranges(self):
        self.assertEqual(
            merge_ranges([(0x0302, 0x0302), (0x0300, 0x0301), (0x0310, 0x0312), (0x0311, 0x0314)]),
            [(0x0300, 0x0302), (0x0310, 0x0314)],
        )

    def test_parse_grapheme_break_tests_extracts_expected_cluster_counts(self):
        cases = parse_grapheme_break_tests(
            """
            ÷ 0061 × 0308 ÷ 0062 ÷ # a + diaeresis, b
            ÷ 000D × 000A ÷
            """
        )

        self.assertEqual(cases[0].codepoints, (0x0061, 0x0308, 0x0062))
        self.assertEqual(cases[0].expected_cluster_count, 2)
        self.assertEqual(cases[0].line_number, 2)
        self.assertEqual(cases[1].codepoints, (0x000D, 0x000A))
        self.assertEqual(cases[1].expected_cluster_count, 1)

    def test_grapheme_cluster_count_matches_core_uax29_rules(self):
        tables = _sample_grapheme_tables()

        self.assertEqual(grapheme_cluster_count([0x000D, 0x000A], tables), 1)
        self.assertEqual(grapheme_cluster_count([0x000D, 0x0061], tables), 2)
        self.assertEqual(grapheme_cluster_count([0x0061, 0x0308], tables), 1)
        self.assertEqual(grapheme_cluster_count([0x0600, 0x0061], tables), 1)
        self.assertEqual(grapheme_cluster_count([0x1100, 0x1161, 0x11A8], tables), 1)
        self.assertEqual(grapheme_cluster_count([0xAC00, 0x11A8], tables), 1)
        self.assertEqual(grapheme_cluster_count([0x1F1E6, 0x1F1E7, 0x1F1E8], tables), 2)
        self.assertEqual(grapheme_cluster_count([0x1F1E6, 0x0308, 0x1F1E6], tables), 2)
        self.assertEqual(grapheme_cluster_count([0x1F600, 0x200D, 0x1F600], tables), 1)
        self.assertEqual(grapheme_cluster_count([0x1F600, 0x1F600], tables), 2)
        self.assertEqual(grapheme_cluster_count([0x0915, 0x094D, 0x0915], tables), 1)

    def test_validate_grapheme_break_tests_reports_mismatches(self):
        cases = parse_grapheme_break_tests("÷ 0061 ÷ 0308 ÷ # intentionally wrong")

        failures = validate_grapheme_break_tests(_sample_grapheme_tables(), cases)

        self.assertEqual(len(failures), 1)
        self.assertIn("line 1", failures[0])
        self.assertIn("expected 2, got 1", failures[0])

    def test_collect_grapheme_tables_maps_ucd_properties_to_codegen_tables(self):
        grapheme_break_property = """
            000A       ; LF
            000D       ; CR
            00AD       ; Control
            0300..0301 ; Extend
            0302       ; Extend
            0903       ; SpacingMark
            0600..0601 ; Prepend
            1100       ; L
            1161       ; V
            11A8       ; T
            200D       ; ZWJ
            1F1E6..1F1FF ; Regional_Indicator
        """
        emoji_data = """
            00A9       ; Extended_Pictographic
            1F3FB..1F3FF ; Emoji_Modifier
        """
        derived_core_properties = """
            0915..0939 ; InCB; Consonant
            094D       ; InCB; Linker
            200D       ; InCB; Extend
        """

        tables = collect_grapheme_tables(grapheme_break_property, emoji_data, derived_core_properties)

        self.assertEqual(tables["GRAPHEME_CR_RANGES"], [(0x000D, 0x000D)])
        self.assertEqual(tables["GRAPHEME_LF_RANGES"], [(0x000A, 0x000A)])
        self.assertEqual(tables["GRAPHEME_CONTROL_RANGES"], [(0x00AD, 0x00AD)])
        self.assertEqual(tables["GRAPHEME_EXTEND_RANGES"], [(0x0300, 0x0302), (0x0903, 0x0903), (0x1F3FB, 0x1F3FF)])
        self.assertEqual(tables["GRAPHEME_PREPEND_RANGES"], [(0x0600, 0x0601)])
        self.assertEqual(tables["GRAPHEME_REGIONAL_INDICATOR_RANGES"], [(0x1F1E6, 0x1F1FF)])
        self.assertEqual(tables["GRAPHEME_HANGUL_L_RANGES"], [(0x1100, 0x1100)])
        self.assertEqual(tables["GRAPHEME_HANGUL_V_RANGES"], [(0x1161, 0x1161)])
        self.assertEqual(tables["GRAPHEME_HANGUL_T_RANGES"], [(0x11A8, 0x11A8)])
        self.assertEqual(tables["GRAPHEME_ZWJ_RANGES"], [(0x200D, 0x200D)])
        self.assertEqual(tables["GRAPHEME_INCB_CONSONANT_RANGES"], [(0x0915, 0x0939)])
        self.assertEqual(tables["GRAPHEME_INCB_EXTEND_RANGES"], [(0x200D, 0x200D)])
        self.assertEqual(tables["GRAPHEME_INCB_LINKER_RANGES"], [(0x094D, 0x094D)])
        self.assertEqual(tables["EXTENDED_PICTOGRAPHIC_RANGES"], [(0x00A9, 0x00A9)])

    def test_format_python_module_outputs_named_range_tuples(self):
        module = format_python_module(
            {
                "GRAPHEME_CR_RANGES": [(0x000D, 0x000D)],
                "GRAPHEME_LF_RANGES": [(0x000A, 0x000A)],
                "GRAPHEME_CONTROL_RANGES": [(0x00AD, 0x00AD)],
                "GRAPHEME_EXTEND_RANGES": [(0x0300, 0x0302)],
                "GRAPHEME_PREPEND_RANGES": [(0x0600, 0x0600)],
                "GRAPHEME_REGIONAL_INDICATOR_RANGES": [(0x1F1E6, 0x1F1FF)],
                "GRAPHEME_HANGUL_L_RANGES": [(0x1100, 0x115F)],
                "GRAPHEME_HANGUL_V_RANGES": [(0x1160, 0x11A7)],
                "GRAPHEME_HANGUL_T_RANGES": [(0x11A8, 0x11FF)],
                "GRAPHEME_ZWJ_RANGES": [(0x200D, 0x200D)],
                "GRAPHEME_INCB_CONSONANT_RANGES": [(0x0915, 0x0939)],
                "GRAPHEME_INCB_EXTEND_RANGES": [(0x200D, 0x200D)],
                "GRAPHEME_INCB_LINKER_RANGES": [(0x094D, 0x094D)],
                "EXTENDED_PICTOGRAPHIC_RANGES": [(0x1F600, 0x1F64F)],
            }
        )

        self.assertIn("GRAPHEME_CR_RANGES = (", module)
        self.assertIn('(0x000D, 0x000D, "grapheme_cr_000d")', module)
        self.assertIn("GRAPHEME_LF_RANGES = (", module)
        self.assertIn('(0x000A, 0x000A, "grapheme_lf_000a")', module)
        self.assertIn("GRAPHEME_CONTROL_RANGES = (", module)
        self.assertIn('(0x00AD, 0x00AD, "grapheme_control_00ad")', module)
        self.assertIn("GRAPHEME_EXTEND_RANGES = (", module)
        self.assertIn('(0x0300, 0x0302, "grapheme_extend_0300_0302")', module)
        self.assertIn('(0x0600, 0x0600, "grapheme_prepend_0600")', module)
        self.assertIn('(0x1F1E6, 0x1F1FF, "grapheme_regional_indicator_1f1e6_1f1ff")', module)
        self.assertIn('(0x1100, 0x115F, "grapheme_hangul_l_1100_115f")', module)
        self.assertIn('(0x1160, 0x11A7, "grapheme_hangul_v_1160_11a7")', module)
        self.assertIn('(0x11A8, 0x11FF, "grapheme_hangul_t_11a8_11ff")', module)
        self.assertIn('(0x200D, 0x200D, "grapheme_zwj_200d")', module)
        self.assertIn('(0x0915, 0x0939, "grapheme_incb_consonant_0915_0939")', module)
        self.assertIn('(0x200D, 0x200D, "grapheme_incb_extend_200d")', module)
        self.assertIn('(0x094D, 0x094D, "grapheme_incb_linker_094d")', module)
        self.assertIn('(0x1F600, 0x1F64F, "extended_pictographic_1f600_1f64f")', module)

    def test_cli_writes_and_checks_generated_module(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            grapheme = root / "GraphemeBreakProperty.txt"
            emoji = root / "emoji-data.txt"
            derived = root / "DerivedCoreProperties.txt"
            grapheme_test = root / "GraphemeBreakTest.txt"
            output = root / "unicode_grapheme_data.py"
            grapheme.write_text(
                """
                000A       ; LF
                000D       ; CR
                00AD       ; Control
                0300..0301 ; Extend
                0600       ; Prepend
                1100       ; L
                1161       ; V
                11A8       ; T
                200D       ; ZWJ
                1F1E6      ; Regional_Indicator
                """
            )
            emoji.write_text(
                """
                00A9 ; Extended_Pictographic
                """
            )
            derived.write_text(
                """
                0915..0939 ; InCB; Consonant
                094D       ; InCB; Linker
                """
            )
            grapheme_test.write_text(
                """
                ÷ 000D × 000A ÷
                ÷ 0061 × 0300 ÷
                ÷ 0600 × 0061 ÷
                ÷ 1100 × 1161 × 11A8 ÷
                """
            )

            argv = [
                "--grapheme-break-property",
                str(grapheme),
                "--emoji-data",
                str(emoji),
                "--derived-core-properties",
                str(derived),
                "--grapheme-break-test",
                str(grapheme_test),
                "--output",
                str(output),
            ]

            self.assertEqual(main(argv), 0)
            self.assertIn("GRAPHEME_CONTROL_RANGES", output.read_text())
            self.assertIn("GRAPHEME_EXTEND_RANGES", output.read_text())
            self.assertIn("GRAPHEME_REGIONAL_INDICATOR_RANGES", output.read_text())
            self.assertIn("GRAPHEME_HANGUL_L_RANGES", output.read_text())
            self.assertIn("GRAPHEME_ZWJ_RANGES", output.read_text())
            self.assertIn("GRAPHEME_INCB_CONSONANT_RANGES", output.read_text())
            self.assertEqual(main([*argv, "--check"]), 0)

            output.write_text(output.read_text() + "\n# stale\n")
            with self.assertRaises(SystemExit):
                main([*argv, "--check"])

            grapheme_test.write_text("÷ 0061 ÷ 0300 ÷\n")
            with self.assertRaises(SystemExit):
                main(argv)

    def test_static_codegen_tables_cover_key_uax29_sentinel_codepoints(self):
        self.assertTrue(_contains_codepoint(static_data.GRAPHEME_CR_RANGES, 0x000D))
        self.assertTrue(_contains_codepoint(static_data.GRAPHEME_LF_RANGES, 0x000A))
        self.assertTrue(_contains_codepoint(static_data.GRAPHEME_CONTROL_RANGES, 0x00AD))
        self.assertTrue(_contains_codepoint(static_data.GRAPHEME_CONTROL_RANGES, 0x200B))
        self.assertTrue(_contains_codepoint(static_data.GRAPHEME_PREPEND_RANGES, 0x0600))
        self.assertTrue(_contains_codepoint(static_data.GRAPHEME_PREPEND_RANGES, 0x111C2))
        self.assertTrue(_contains_codepoint(static_data.GRAPHEME_REGIONAL_INDICATOR_RANGES, 0x1F1E6))
        self.assertTrue(_contains_codepoint(static_data.GRAPHEME_HANGUL_L_RANGES, 0x1100))
        self.assertTrue(_contains_codepoint(static_data.GRAPHEME_HANGUL_V_RANGES, 0x1161))
        self.assertTrue(_contains_codepoint(static_data.GRAPHEME_HANGUL_T_RANGES, 0x11A8))
        self.assertTrue(_contains_codepoint(static_data.GRAPHEME_ZWJ_RANGES, 0x200D))
        self.assertTrue(_contains_codepoint(static_data.GRAPHEME_INCB_LINKER_RANGES, 0x094D))
        self.assertTrue(_contains_codepoint(static_data.EXTENDED_PICTOGRAPHIC_RANGES, 0x1F600))


if __name__ == "__main__":
    unittest.main()
