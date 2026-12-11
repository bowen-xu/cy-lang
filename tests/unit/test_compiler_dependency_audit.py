"""Gate tests for compiler phase dependencies and import SCCs."""

from __future__ import annotations

import json
import unittest
from collections.abc import Mapping
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import cast

from tools.audit_compiler_dependencies import main
from tools.compiler_dependency_audit import (
    DependencyPolicy,
    ImportEdge,
    audit_compiler_dependencies,
    dependency_policy_from_json,
)


def _write_module(root: Path, relative_path: str, source: str) -> None:
    path = root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_text(source, encoding="utf-8")


class CompilerDependencyAuditTests(unittest.TestCase):
    """Verifies phase edges, SCC classification, and the exact residual policy."""

    def test_detects_forbidden_stage_edges_and_classifies_json_by_stage(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            _write_module(
                root, "cyc/hir/source.py", "from cyc.mir.model import Value\n"
            )
            _write_module(
                root, "cyc/hir/direct_codegen.py", "from cyc.codegen.emit import emit\n"
            )
            _write_module(root, "cyc/mir/model.py", "class Value: pass\n")
            _write_module(
                root, "cyc/mir/lower.py", "from cyc.codegen.emit import emit\n"
            )
            _write_module(root, "cyc/codegen/emit.py", "def emit() -> None: pass\n")

            result = audit_compiler_dependencies(root)
            report = result.as_json()

        self.assertEqual(
            (
                ImportEdge(source="cyc.hir.direct_codegen", target="cyc.codegen.emit"),
                ImportEdge(source="cyc.hir.source", target="cyc.mir.model"),
                ImportEdge(source="cyc.mir.lower", target="cyc.codegen.emit"),
            ),
            result.forbidden_stage_edges,
        )
        stages = cast(dict[str, dict[str, list[object]]], report["stages"])
        self.assertEqual(2, len(stages["hir"]["forbidden_edges"]))
        self.assertEqual(1, len(stages["mir"]["forbidden_edges"]))
        _ = json.dumps(report)

    def test_exact_stage_edge_policy_rejects_new_residual(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            _write_module(
                root, "cyc/hir/source.py", "from cyc.mir.model import Value\n"
            )
            _write_module(root, "cyc/mir/model.py", "class Value: pass\n")
            baseline = audit_compiler_dependencies(root)
            policy = DependencyPolicy(
                schema_version=1,
                stage_edges=frozenset(baseline.forbidden_stage_edges),
                scc_edges=frozenset(baseline.scc_edges),
                sccs=baseline.sccs,
            )

            accepted = audit_compiler_dependencies(root, policy=policy)
            _write_module(root, "cyc/hir/extra.py", "from cyc.mir.model import Value\n")
            grown = audit_compiler_dependencies(root, policy=policy)

        self.assertTrue(accepted.passed)
        self.assertFalse(grown.passed)
        self.assertIn(
            "new forbidden stage edge: cyc.hir.extra -> cyc.mir.model",
            grown.violations,
        )

    def test_detects_facade_fragment_scc_and_rejects_expansion(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            _write_module(
                root, "cyc/mir/facade.py", "from ._fragment import Fragment\n"
            )
            _write_module(
                root,
                "cyc/mir/_fragment.py",
                "from cyc.mir.facade import Facade\nclass Fragment: pass\n",
            )
            baseline = audit_compiler_dependencies(root)
            policy = DependencyPolicy(
                schema_version=1,
                stage_edges=frozenset(),
                scc_edges=frozenset(baseline.scc_edges),
                sccs=baseline.sccs,
            )

            _write_module(
                root,
                "cyc/mir/facade.py",
                "from ._fragment import Fragment\nfrom ._second import Second\n",
            )
            _write_module(
                root,
                "cyc/mir/_second.py",
                "from cyc.mir.facade import Facade\nclass Second: pass\n",
            )
            grown = audit_compiler_dependencies(root, policy=policy)

        self.assertEqual(1, len(baseline.sccs))
        self.assertEqual("mir", baseline.sccs[0].stage)
        self.assertEqual("facade_fragment", baseline.sccs[0].category)
        self.assertEqual(
            ("cyc.mir._fragment", "cyc.mir.facade"),
            baseline.sccs[0].members,
        )
        self.assertFalse(grown.passed)
        self.assertIn("cyc.mir._second", grown.violations[0])

    def test_exact_scc_edge_policy_rejects_new_internal_edge(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            _write_module(root, "cyc/mir/facade.py", "from ._first import First\n")
            _write_module(root, "cyc/mir/_first.py", "from ._second import Second\n")
            _write_module(root, "cyc/mir/_second.py", "from .facade import Facade\n")
            baseline = audit_compiler_dependencies(root)
            policy = DependencyPolicy(
                schema_version=1,
                stage_edges=frozenset(),
                scc_edges=frozenset(baseline.scc_edges),
                sccs=baseline.sccs,
            )

            _write_module(
                root,
                "cyc/mir/facade.py",
                "from ._first import First\nfrom ._second import Second\n",
            )
            grown = audit_compiler_dependencies(root, policy=policy)

        self.assertFalse(grown.passed)
        self.assertIn(
            "new import edge inside residual SCC: cyc.mir.facade -> cyc.mir._second",
            grown.violations,
        )

    def test_cli_emits_machine_readable_json(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            _write_module(
                root, "cyc/hir/source.py", "from cyc.mir.model import Value\n"
            )
            _write_module(root, "cyc/mir/model.py", "class Value: pass\n")
            output = StringIO()

            with redirect_stdout(output):
                exit_code = main(["--root", str(root), "--no-policy", "--json"])

        raw_report = cast(object, json.loads(output.getvalue()))
        self.assertIsInstance(raw_report, dict)
        report = cast(Mapping[str, object], raw_report)
        summary = cast(Mapping[str, object], report["summary"])
        stages = cast(Mapping[str, object], report["stages"])
        hir_stage = cast(Mapping[str, object], stages["hir"])
        forbidden_edges = cast(list[object], hir_stage["forbidden_edges"])
        first_edge = cast(Mapping[str, object], forbidden_edges[0])
        self.assertEqual(0, exit_code)
        self.assertEqual(1, summary["forbidden_stage_edge_count"])
        self.assertEqual("cyc.hir.source", first_edge["source"])

    def test_policy_parser_rejects_unknown_schema(self) -> None:
        with self.assertRaisesRegex(ValueError, "unsupported.*schema"):
            _ = dependency_policy_from_json(
                {"schema_version": 2, "stage_edges": [], "scc_edges": [], "sccs": []}
            )

    def test_checked_in_policy_matches_current_inventory(self) -> None:
        root = Path(__file__).resolve().parents[2]
        payload = cast(
            object,
            json.loads(
                (root / "tools" / "compiler_dependency_policy.json").read_text(
                    encoding="utf-8"
                )
            ),
        )
        policy = dependency_policy_from_json(payload)

        result = audit_compiler_dependencies(root, policy=policy)

        self.assertTrue(result.passed, result.violations)


if __name__ == "__main__":
    _ = unittest.main()
