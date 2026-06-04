import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.generate_unicode_grapheme_data import (
    collect_grapheme_tables,
    format_python_module,
    main,
    merge_ranges,
    parse_property_ranges,
)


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

    def test_collect_grapheme_tables_maps_ucd_properties_to_codegen_tables(self):
        grapheme_break_property = """
            0300..0301 ; Extend
            0302       ; Extend
            0903       ; SpacingMark
            0600..0601 ; Prepend
        """
        emoji_data = """
            00A9       ; Extended_Pictographic
            1F3FB..1F3FF ; Emoji_Modifier
        """

        tables = collect_grapheme_tables(grapheme_break_property, emoji_data)

        self.assertEqual(tables["GRAPHEME_EXTEND_RANGES"], [(0x0300, 0x0302), (0x0903, 0x0903), (0x1F3FB, 0x1F3FF)])
        self.assertEqual(tables["GRAPHEME_PREPEND_RANGES"], [(0x0600, 0x0601)])
        self.assertEqual(tables["EXTENDED_PICTOGRAPHIC_RANGES"], [(0x00A9, 0x00A9)])

    def test_format_python_module_outputs_named_range_tuples(self):
        module = format_python_module(
            {
                "GRAPHEME_EXTEND_RANGES": [(0x0300, 0x0302)],
                "GRAPHEME_PREPEND_RANGES": [(0x0600, 0x0600)],
                "EXTENDED_PICTOGRAPHIC_RANGES": [(0x1F600, 0x1F64F)],
            }
        )

        self.assertIn("GRAPHEME_EXTEND_RANGES = (", module)
        self.assertIn('(0x0300, 0x0302, "grapheme_extend_0300_0302")', module)
        self.assertIn('(0x0600, 0x0600, "grapheme_prepend_0600")', module)
        self.assertIn('(0x1F600, 0x1F64F, "extended_pictographic_1f600_1f64f")', module)

    def test_cli_writes_and_checks_generated_module(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            grapheme = root / "GraphemeBreakProperty.txt"
            emoji = root / "emoji-data.txt"
            output = root / "unicode_grapheme_data.py"
            grapheme.write_text(
                """
                0300..0301 ; Extend
                0600       ; Prepend
                """
            )
            emoji.write_text(
                """
                00A9 ; Extended_Pictographic
                """
            )

            argv = [
                "--grapheme-break-property",
                str(grapheme),
                "--emoji-data",
                str(emoji),
                "--output",
                str(output),
            ]

            self.assertEqual(main(argv), 0)
            self.assertIn("GRAPHEME_EXTEND_RANGES", output.read_text())
            self.assertEqual(main([*argv, "--check"]), 0)

            output.write_text(output.read_text() + "\n# stale\n")
            with self.assertRaises(SystemExit):
                main([*argv, "--check"])


if __name__ == "__main__":
    unittest.main()
