"""Verify the Python source inventory and generated file boundaries."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.python_source_inventory import (
    GeneratedSourceManifest,
    iter_python_sources,
    load_generated_source_manifest,
    module_name_for_path,
)


class PythonSourceInventoryTests(unittest.TestCase):
    """Verify that the generated-source manifest uniformly filters all audit inputs."""

    def test_checked_in_manifest_declares_all_generated_boundaries(self) -> None:
        root = Path(__file__).resolve().parents[2]
        manifest = load_generated_source_manifest(
            root / "tools" / "generated_source_manifest.json"
        )
        paths = {source.path for source in manifest.generated_sources}
        self.assertEqual(
            {
                "cyc/grammar/antlr",
                "cyc/grounding/primitive_types.py",
                "cyc/codegen/unicode_grapheme_data.py",
            },
            paths,
        )
        self.assertTrue(manifest.is_generated("cyc/grammar/antlr/CyParser.py"))
        self.assertTrue(manifest.is_generated("cyc/codegen/unicode_grapheme_data.py"))
        self.assertFalse(manifest.is_generated("cyc/hir/nodes.py"))

    def test_inventory_excludes_generated_files_and_pycache(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for relative in (
                "cyc/hir/handwritten.py",
                "cyc/grammar/antlr/CyParser.py",
                "cyc/codegen/unicode_grapheme_data.py",
                "typeflow/engine.py",
                "tools/__pycache__/ignored.py",
            ):
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("", encoding="utf-8")
            manifest = GeneratedSourceManifest(
                schema_version=1,
                generated_sources=load_generated_source_manifest(
                    Path(__file__).resolve().parents[2]
                    / "tools/generated_source_manifest.json"
                ).generated_sources,
            )

            paths = iter_python_sources(root, manifest=manifest)

        self.assertEqual(
            {"cyc/hir/handwritten.py", "typeflow/engine.py"},
            {path.relative_to(root).as_posix() for path in paths},
        )

    def test_manifest_rejects_duplicate_or_parent_paths(self) -> None:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "generated_sources": [
                            {
                                "path": "../outside.py",
                                "kind": "file",
                                "authority": ["source"],
                                "generator": "generator",
                                "verification": ["test"],
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                _ = load_generated_source_manifest(path)

    def test_module_name_for_path_handles_package_init(self) -> None:
        root = Path("/tmp/project")
        self.assertEqual(
            "cyc.hir",
            module_name_for_path(root, root / "cyc/hir/__init__.py"),
        )


if __name__ == "__main__":
    _ = unittest.main()
