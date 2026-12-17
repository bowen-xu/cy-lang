"""Unit tests for `.cyi` stub export, tamper verification, template sealing, and CLI options."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import cast

from cyc.cylib.archive import CylibArchive
from cyc.cylib.cli import run_inspect
from cyc.cylib.cyi_exporter import (
    CyiStatus,
    cyi_path_for,
    layout_cyi_spans,
    read_cyi_fingerprint,
    render_cyi,
    verify_cyi,
)
from cyc.cylib.manifest import (
    ClassSignature,
    CylibManifest,
    FieldLayout,
    FunctionSignature,
    GlobalSignature,
    Linkage,
    ParamSignature,
)
from cyc.cylib.manifest_extract import ManifestExtractor
from cyc.cylib.source_template import (
    SEALED_BODY_STATEMENT,
    find_declaration_header,
    parse_class_header,
    parse_function_header,
    seal_function_bodies,
)
from cyc.hir.modules import load_semantic_hir
from cyc.main_options import parse_common_args


def _build_stub_manifest() -> CylibManifest:
    """Build a manifest covering classes, generics, docstrings, visibility, and decorators."""

    cls = ClassSignature(
        name="Vector",
        generic_params=("T",),
        bases=("Sized",),
        fields=(
            FieldLayout(name="data", annotation="uref", index=0),
            FieldLayout(name="length", annotation="int64", index=1),
        ),
        layout=("data", "length"),
        methods=(
            FunctionSignature(
                name="__init__",
                qualified_name="Vector.__init__",
                symbol=None,
                params=(
                    ParamSignature(name="self", annotation=None),
                    ParamSignature(name="cap", annotation="int64", default="8"),
                ),
                return_type=None,
                is_template=True,
                doc="Create a vector.",
            ),
            FunctionSignature(
                name="size",
                qualified_name="Vector.size",
                symbol=None,
                params=(ParamSignature(name="self", annotation=None),),
                return_type="int64",
                decorators=("const",),
                is_template=True,
            ),
            FunctionSignature(
                name="_grow_helper",
                qualified_name="Vector._grow_helper",
                symbol=None,
                params=(ParamSignature(name="self", annotation=None),),
                return_type="None",
                is_template=True,
            ),
        ),
        doc="Generic growable buffer.",
    )
    sealed = FunctionSignature(
        name="raw_grow",
        qualified_name="raw_grow",
        symbol="vec__raw_grow",
        params=(
            ParamSignature(name="buf", annotation="uref"),
            ParamSignature(name="elem_size", annotation="int64"),
        ),
        return_type="uref",
        decorators=("interface", "internal_tag"),
        is_interface=True,
        doc="Grow buffer.\nPreserves existing bytes.",
    )
    manifest = CylibManifest(
        module_name="vec",
        linkage=Linkage.STATIC,
        source_digest="c" * 64,
        target_triple="arm64-apple-darwin25.0.0",
        opt_level=0,
        classes=(cls,),
        functions=(sealed,),
        globals=(
            GlobalSignature(name="DEFAULT_CAP", annotation="int64", symbol="vec__DEFAULT_CAP"),
        ),
    )
    lines, spans = layout_cyi_spans(manifest)
    return manifest.with_cyi_lines(lines, spans)


class CyiExporterTests(unittest.TestCase):
    """Verify deterministic `.cyi` rendering, SourceSpan accuracy, and tamper detection."""

    def test_renders_deterministic_stub_and_exact_identifier_spans(self) -> None:
        manifest = _build_stub_manifest()
        fingerprint = "d" * 64

        rendered = render_cyi(manifest, fingerprint)
        stub_lines = rendered.text.splitlines()

        self.assertEqual(read_cyi_fingerprint(rendered.text), fingerprint)
        self.assertNotIn("_grow_helper", rendered.text)
        self.assertNotIn("@internal_tag", rendered.text)
        self.assertIn("@const", rendered.text)
        self.assertIn("@interface", rendered.text)

        for key, expected_name in (
            ("Vector", "Vector"),
            ("Vector.data", "data"),
            ("Vector.length", "length"),
            ("Vector.__init__", "__init__"),
            ("Vector.size", "size"),
            ("raw_grow", "raw_grow"),
            ("DEFAULT_CAP", "DEFAULT_CAP"),
        ):
            name_span = manifest.cyi_name_span(key)
            assert name_span is not None
            row = stub_lines[name_span.start.line - 1]
            self.assertEqual(row[name_span.start.column : name_span.end.column], expected_name)

    def test_verify_cyi_distinguishes_current_tampered_stale_and_malformed(self) -> None:
        manifest = _build_stub_manifest()
        fingerprint = "e" * 64
        rendered = render_cyi(manifest, fingerprint)

        current = verify_cyi(rendered.text, manifest, fingerprint)
        self.assertTrue(current.is_current)
        self.assertEqual(current.status, CyiStatus.CURRENT)

        tampered_text = rendered.text.replace("length: int64", "length: float64")
        tampered = verify_cyi(tampered_text, manifest, fingerprint)
        self.assertFalse(tampered.is_current)
        self.assertEqual(tampered.status, CyiStatus.TAMPERED)

        stale = verify_cyi(rendered.text, manifest, "f" * 64)
        self.assertEqual(stale.status, CyiStatus.STALE)

        malformed = verify_cyi("class Vector:\n    ...\n", manifest, fingerprint)
        self.assertEqual(malformed.status, CyiStatus.MALFORMED)

    def test_overload_cyi_spans_track_each_function_and_method_distinctly(self) -> None:
        cls = ClassSignature(
            name="SliceView",
            generic_params=(),
            bases=(),
            fields=(FieldLayout(name="length", annotation="int64", index=0),),
            layout=("length",),
            methods=(
                FunctionSignature(
                    name="__getitem__",
                    qualified_name="SliceView.__getitem__",
                    symbol="mod__SliceView____getitem____0",
                    params=(
                        ParamSignature(name="self", annotation=None),
                        ParamSignature(name="index", annotation="int64"),
                    ),
                    return_type="int64",
                    decorators=("overload",),
                ),
                FunctionSignature(
                    name="__getitem__",
                    qualified_name="SliceView.__getitem__",
                    symbol="mod__SliceView____getitem____1",
                    params=(
                        ParamSignature(name="self", annotation=None),
                        ParamSignature(name="key", annotation="str"),
                    ),
                    return_type="int64",
                    decorators=("overload",),
                ),
            ),
        )
        overloads = (
            FunctionSignature(
                name="parse",
                qualified_name="parse",
                symbol="mod__parse__0",
                params=(ParamSignature(name="x", annotation="int64"),),
                return_type="int64",
                decorators=("overload",),
            ),
            FunctionSignature(
                name="parse",
                qualified_name="parse",
                symbol="mod__parse__1",
                params=(ParamSignature(name="x", annotation="str"),),
                return_type="int64",
                decorators=("overload",),
            ),
        )
        manifest = CylibManifest(
            module_name="mod",
            linkage=Linkage.STATIC,
            source_digest="a" * 64,
            target_triple="arm64-apple-darwin25.0.0",
            opt_level=0,
            classes=(cls,),
            functions=overloads,
        )
        lines, spans = layout_cyi_spans(manifest)
        manifest = manifest.with_cyi_lines(lines, spans)
        stub_lines = render_cyi(manifest, "b" * 64).text.splitlines()

        fn0 = manifest.cyi_source_span("parse", overload_index=0)
        fn1 = manifest.cyi_source_span("parse", overload_index=1)
        assert fn0 is not None and fn1 is not None
        self.assertLess(fn0.start.line, fn1.start.line)
        self.assertIn("x: int64", stub_lines[fn0.end.line - 1])
        self.assertIn("x: str", stub_lines[fn1.end.line - 1])

        m0 = manifest.cyi_source_span("SliceView.__getitem__", overload_index=0)
        m1 = manifest.cyi_source_span("SliceView.__getitem__", overload_index=1)
        assert m0 is not None and m1 is not None
        self.assertLess(m0.start.line, m1.start.line)
        self.assertIn("index: int64", stub_lines[m0.end.line - 1])
        self.assertIn("key: str", stub_lines[m1.end.line - 1])


class SourceTemplateSealingTests(unittest.TestCase):
    """Verify surface header parsing and `@interface` body sealing."""

    def test_parses_nested_generics_and_defaults_in_headers(self) -> None:
        fn = parse_function_header(
            'def fold[T, U: Map[T, int64]](items: Box[T], init: U, tag: str = "a,b") -> U'
        )
        self.assertEqual(fn.name, "fold")
        self.assertEqual(fn.generic_params, ("T", "U: Map[T, int64]"))
        self.assertEqual(len(fn.params), 3)
        self.assertEqual(fn.params[2].default, '"a,b"')
        self.assertEqual(fn.return_type, "U")

        cls = parse_class_header("class Table[K: Hashable, V](Base, Iterable[K])")
        self.assertEqual(cls.name, "Table")
        self.assertEqual(cls.generic_params, ("K: Hashable", "V"))
        self.assertEqual(cls.bases, ("Base", "Iterable[K]"))

    def test_ilist_param_roundtrips_through_manifest_json_extractor_and_cyi(self) -> None:
        parsed = parse_function_header(
            "def take(items: ilist[int64], plain: list[int64]) -> int64"
        )
        self.assertTrue(parsed.params[0].literal_list_only)
        self.assertFalse(parsed.params[1].literal_list_only)
        self.assertEqual(parsed.params[0].render(), "items: ilist[int64]")
        self.assertEqual(parsed.params[1].render(), "plain: list[int64]")

        # Verify ParamSignature renders ilist[...] even when annotation stores list[...].
        from_storage = ParamSignature(
            name="items", annotation="list[int64]", literal_list_only=True
        )
        self.assertEqual(from_storage.render(), "items: ilist[int64]")

        source = (
            "def take(items: ilist[int64]) -> int64:\n"
            "    return len(items)\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            src_path = Path(tmp) / "lit_mod.cy"
            _ = src_path.write_text(source, encoding="utf-8")
            module = load_semantic_hir(str(src_path), search_paths=[tmp])
        extracted = ManifestExtractor(
            module, source, frozenset({"lit_mod__take"})
        ).extract()
        self.assertEqual(len(extracted.functions), 1)
        fn_sig = extracted.functions[0]
        self.assertTrue(fn_sig.params[0].literal_list_only)
        self.assertEqual(fn_sig.params[0].render(), "items: ilist[int64]")

        manifest = CylibManifest(
            module_name="lit_mod",
            linkage=Linkage.STATIC,
            source_digest="a" * 64,
            target_triple="arm64-apple-darwin25.0.0",
            opt_level=0,
            functions=extracted.functions,
        )
        restored = CylibManifest.from_json_bytes(manifest.to_json_bytes())
        self.assertEqual(restored, manifest)
        self.assertTrue(restored.functions[0].params[0].literal_list_only)
        rendered_cyi = render_cyi(restored, fingerprint="0" * 64)
        self.assertIn("def take(items: ilist[int64]) -> int64:", rendered_cyi.text)

    def test_seals_multiline_interface_bodies_while_preserving_subsequent_lines(self) -> None:
        source = """\
@interface
def secret(x: int64) -> int64:
    y = x * 10
    z = y + 2
    return z

def open_inline(x: int64) -> int64:
    return x + 1
"""
        header = find_declaration_header(source.splitlines(), 0, "def")
        sealed = seal_function_bodies(source, [header.keyword_line])

        self.assertIn(SEALED_BODY_STATEMENT, sealed)
        self.assertNotIn("x * 10", sealed)
        self.assertIn("return x + 1", sealed)
        self.assertEqual(
            sealed.splitlines().index("def open_inline(x: int64) -> int64:"),
            source.splitlines().index("def open_inline(x: int64) -> int64:"),
        )


class CylibCliAndInspectTests(unittest.TestCase):
    """Verify CLI flag parsing and `cy inspect` commands against static `.cylib` archives."""

    def test_parse_common_args_collects_cylib_dynamic_flags(self) -> None:
        remaining, options = parse_common_args(
            ["-O2", "--cylib-dynamic", "alpha", "--cylib-dynamic=beta", "main.cy"]
        )

        self.assertEqual(remaining, ["main.cy"])
        self.assertEqual(options.opt_level, 2)
        self.assertEqual(options.link_inputs.forced_dynamic_modules, ("alpha", "beta"))

    def test_inspect_describes_checks_and_regenerates_cyi_stub(self) -> None:
        manifest = _build_stub_manifest()
        archive = CylibArchive.create(
            manifest,
            template_source="DEFAULT_CAP: int64 = 8\n",
            provider_ir="; ir\n",
            native_object=b"obj",
        )
        with tempfile.TemporaryDirectory() as tmp:
            cylib_path = str(Path(tmp) / "vec.cylib")
            _ = archive.write_static(cylib_path)
            stub_path = cyi_path_for(cylib_path)

            out = io.StringIO()
            with redirect_stdout(out):
                rc = run_inspect([cylib_path, "--json"])
            self.assertEqual(rc, 0)
            described = cast(dict[str, object], json.loads(out.getvalue()))
            self.assertEqual(described["module_name"], "vec")
            self.assertEqual(described["fingerprint"], archive.fingerprint)

            with redirect_stdout(io.StringIO()):
                self.assertEqual(run_inspect(["--emit-cyi", cylib_path]), 0)
            self.assertTrue(os.path.isfile(stub_path))
            self.assertFalse(os.access(stub_path, os.W_OK))

            with redirect_stdout(io.StringIO()):
                self.assertEqual(run_inspect(["--check-cyi", stub_path, cylib_path]), 0)

            os.chmod(stub_path, 0o644)
            _ = Path(stub_path).write_text("# tampered\n", encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(run_inspect(["--check-cyi", stub_path, cylib_path]), 3)

            # Regenerating overwrites the tampered stub and restores read-only mode.
            with redirect_stdout(io.StringIO()):
                self.assertEqual(run_inspect(["--emit-cyi", cylib_path]), 0)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(run_inspect(["--check-cyi", stub_path, cylib_path]), 0)
            self.assertFalse(os.access(stub_path, os.W_OK))

            with redirect_stderr(io.StringIO()):
                self.assertEqual(run_inspect(["--unknown-flag"]), 2)

    def test_inactive_link_plan_skips_plain_source_dependency_irs(self) -> None:
        """Pure-source imports without .cylib providers must not duplicate dependency IR."""

        from cyc.cylib.link_plan import CylibLinkPlan, discover_cylib_link_plan

        with tempfile.TemporaryDirectory() as tmp:
            helper = Path(tmp) / "helper.cy"
            entry = Path(tmp) / "entry.cy"
            _ = helper.write_text(
                "def sub(a: int64, b: int64) -> int64:\n    return a - b\n",
                encoding="utf-8",
            )
            _ = entry.write_text(
                "from helper import sub\ndef main() -> int64:\n    return sub(5, 2)\n",
                encoding="utf-8",
            )
            plan = discover_cylib_link_plan(str(entry))
            self.assertFalse(plan.active)
            self.assertEqual(plan.source_import_paths, ())
            self.assertEqual(plan.jit_dependency_irs(opt_level=0), [])

            manual_inactive = CylibLinkPlan(source_import_paths=(str(helper),))
            self.assertFalse(manual_inactive.active)
            self.assertEqual(manual_inactive.jit_dependency_irs(opt_level=0), [])


if __name__ == "__main__":
    _ = unittest.main()
