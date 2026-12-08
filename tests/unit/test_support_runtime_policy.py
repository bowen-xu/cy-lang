import re
import types
import unittest
from pathlib import Path
from unittest import mock

from cyc import support_runtime_policy as policy
from cyc.grounding.grounding_space import support_sources


ROOT = Path(__file__).resolve().parents[2]
LLJIT_CMAKE = ROOT / "lljit" / "CMakeLists.txt"
CY_SUPPORT_SOURCE_RE = re.compile(r'"(?:\$\{LLJIT_CY_SUPPORT_DIR\}/)?([^"]+\.cpp)"')


class SupportRuntimePolicyTests(unittest.TestCase):
    def test_inline_primitive_symbols_are_derived_from_inline_primitive_functions(self):
        functions = policy.inline_primitive_functions()
        symbols = frozenset(grounded.c_symbol or grounded.name for grounded in functions)

        self.assertGreater(len(functions), 0)
        self.assertEqual(symbols, policy.inline_primitive_symbols())

    def test_classifies_inline_primitive_as_tier_a(self):
        self.assertEqual(
            policy.classify_symbol("_add_int64_int64"),
            policy.SupportSymbolTier.INLINE_PRIMITIVE,
        )

    def test_classifies_native_runtime_symbols_as_tier_c(self):
        for symbol in ("cy_alloc", "__cy_personality_v0", "__cy_typeinfo_ValueError", "_print"):
            with self.subTest(symbol=symbol):
                self.assertEqual(
                    policy.classify_symbol(symbol),
                    policy.SupportSymbolTier.NATIVE_RUNTIME,
                )

    def test_tier_b_bitcode_fragment_registry_is_explicit_and_empty_by_default(self):
        self.assertEqual(policy.bitcode_fragment_symbols(), frozenset())
        self.assertEqual(policy.bitcode_fragment_specs(), ())
        self.assertEqual(policy.bitcode_fragment_specs_by_symbol(), {})
        self.assertEqual(policy.declared_bitcode_fragment_symbols("declare i64 @cy_alloc(i64)\n"), frozenset())

    def test_classifies_registered_bitcode_fragment_as_tier_b(self):
        spec = policy.BitcodeFragmentSpec(
            symbol="cy_small_helper",
            artifact="support/fragments/small_helper.bc",
            reason="must inline into user arithmetic loops",
        )
        with mock.patch.object(policy, "BITCODE_FRAGMENT_REGISTRY", (spec,)):
            self.assertEqual(
                policy.classify_symbol("cy_small_helper"),
                policy.SupportSymbolTier.BITCODE_FRAGMENT,
            )
            self.assertEqual(
                policy.declared_bitcode_fragment_symbols("declare i64 @cy_small_helper(i64)\n"),
                frozenset({"cy_small_helper"}),
            )
            self.assertEqual(
                policy.declared_bitcode_fragment_specs("declare i64 @cy_small_helper(i64)\n"),
                (spec,),
            )

    def test_accepts_built_bitcode_fragment_artifacts(self):
        specs = (
            policy.BitcodeFragmentSpec(
                symbol="cy_small_helper_bc",
                artifact="support/fragments/small_helper.bc",
                reason="must inline into user arithmetic loops",
            ),
            policy.BitcodeFragmentSpec(
                symbol="cy_small_helper_ll",
                artifact="support/fragments/small_helper.ll",
                reason="must inline into user arithmetic loops",
            ),
        )

        with mock.patch.object(policy, "BITCODE_FRAGMENT_REGISTRY", specs):
            self.assertEqual(set(policy.bitcode_fragment_specs_by_symbol()), {"cy_small_helper_bc", "cy_small_helper_ll"})

    def test_rejects_bitcode_fragment_absolute_artifact_path(self):
        spec = policy.BitcodeFragmentSpec(
            symbol="cy_small_helper",
            artifact="/tmp/small_helper.bc",
            reason="must inline into user arithmetic loops",
        )

        with mock.patch.object(policy, "BITCODE_FRAGMENT_REGISTRY", (spec,)):
            with self.assertRaisesRegex(RuntimeError, "package-relative"):
                policy.bitcode_fragment_specs_by_symbol()

    def test_rejects_bitcode_fragment_parent_directory_escape(self):
        spec = policy.BitcodeFragmentSpec(
            symbol="cy_small_helper",
            artifact="../support/fragments/small_helper.bc",
            reason="must inline into user arithmetic loops",
        )

        with mock.patch.object(policy, "BITCODE_FRAGMENT_REGISTRY", (spec,)):
            with self.assertRaisesRegex(RuntimeError, "package-relative"):
                policy.bitcode_fragment_specs_by_symbol()

    def test_rejects_bitcode_fragment_full_support_ll_artifact(self):
        spec = policy.BitcodeFragmentSpec(
            symbol="cy_small_helper",
            artifact="support/support.ll",
            reason="must inline into user arithmetic loops",
        )

        with mock.patch.object(policy, "BITCODE_FRAGMENT_REGISTRY", (spec,)):
            with self.assertRaisesRegex(RuntimeError, "full support/support\\.ll"):
                policy.bitcode_fragment_specs_by_symbol()

    def test_rejects_bitcode_fragment_source_artifact(self):
        spec = policy.BitcodeFragmentSpec(
            symbol="cy_small_helper",
            artifact="support/fragments/small_helper.cpp",
            reason="must inline into user arithmetic loops",
        )

        with mock.patch.object(policy, "BITCODE_FRAGMENT_REGISTRY", (spec,)):
            with self.assertRaisesRegex(RuntimeError, "not source file"):
                policy.bitcode_fragment_specs_by_symbol()

    def test_rejects_bitcode_fragment_unknown_artifact_suffix(self):
        spec = policy.BitcodeFragmentSpec(
            symbol="cy_small_helper",
            artifact="support/fragments/small_helper.o",
            reason="must inline into user arithmetic loops",
        )

        with mock.patch.object(policy, "BITCODE_FRAGMENT_REGISTRY", (spec,)):
            with self.assertRaisesRegex(RuntimeError, "must end with"):
                policy.bitcode_fragment_specs_by_symbol()

    def test_rejects_duplicate_bitcode_fragment_manifest_symbols(self):
        spec_a = policy.BitcodeFragmentSpec(
            symbol="cy_small_helper",
            artifact="support/fragments/a.bc",
            reason="first helper",
        )
        spec_b = policy.BitcodeFragmentSpec(
            symbol="cy_small_helper",
            artifact="support/fragments/b.bc",
            reason="second helper",
        )

        with mock.patch.object(policy, "BITCODE_FRAGMENT_REGISTRY", (spec_a, spec_b)):
            with self.assertRaisesRegex(RuntimeError, "duplicate Tier B"):
                policy.bitcode_fragment_specs_by_symbol()

    def test_rejects_incomplete_bitcode_fragment_manifest_entry(self):
        spec = policy.BitcodeFragmentSpec(
            symbol="cy_small_helper",
            artifact="",
            reason="must inline into user arithmetic loops",
        )

        with mock.patch.object(policy, "BITCODE_FRAGMENT_REGISTRY", (spec,)):
            with self.assertRaisesRegex(RuntimeError, "missing an artifact"):
                policy.bitcode_fragment_specs_by_symbol()

    def test_classifies_compiler_generated_abi_symbols_separately(self):
        for symbol in (
            "__cy_type_object_constructor_box_A",
            "__cy_type_object_result_drop_A",
            "__cy_vref_witness_lookup_A",
            "__cy_interface_abi_manifest_A",
        ):
            with self.subTest(symbol=symbol):
                self.assertEqual(
                    policy.classify_symbol(symbol),
                    policy.SupportSymbolTier.COMPILER_GENERATED_ABI,
                )

    def test_classifies_user_external_symbols_as_external(self):
        self.assertEqual(
            policy.classify_symbol("external_user_function"),
            policy.SupportSymbolTier.EXTERNAL_USER,
        )

    def test_declared_native_runtime_symbols_excludes_inline_and_abi_helpers(self):
        ir = """
declare i64 @_add_int64_int64(i64, i64)
declare ptr @cy_alloc(i64)
declare void @"__cy_type_object_constructor_box_A"(i64*, i8*, i64)
declare i64 @external_user_function(i64)
@__cy_typeinfo_ValueError = external constant i8
"""
        self.assertEqual(
            policy.declared_native_runtime_symbols(ir),
            frozenset({"cy_alloc", "__cy_typeinfo_ValueError"}),
        )

    def test_validate_native_runtime_symbols_reports_missing_exports(self):
        profiler = types.SimpleNamespace(events=[], event=lambda name, **meta: profiler.events.append((name, meta)))
        ir = """
declare ptr @cy_alloc(i64)
declare void @cy_missing_runtime()
"""

        with self.assertRaisesRegex(RuntimeError, "cy_missing_runtime"):
            policy.validate_native_runtime_symbols(ir, {"cy_alloc": 1}, profiler=profiler)

        self.assertEqual(profiler.events[0][0], "support.native_runtime_symbol_check")
        self.assertEqual(profiler.events[0][1]["declared_count"], 2)
        self.assertEqual(profiler.events[0][1]["missing_count"], 1)
        self.assertEqual(profiler.events[0][1]["bitcode_fragment_count"], 0)

    def test_validate_native_runtime_symbol_table_accepts_tier_c_exports(self):
        profiler = types.SimpleNamespace(events=[], event=lambda name, **meta: profiler.events.append((name, meta)))

        policy.validate_native_runtime_symbol_table({"cy_alloc": 1, "_print": 2}, profiler=profiler)

        self.assertEqual(profiler.events[0][0], "support.native_runtime_symbol_table_check")
        self.assertEqual(profiler.events[0][1]["exported_count"], 2)
        self.assertEqual(profiler.events[0][1]["forbidden_inline_primitive_count"], 0)
        self.assertEqual(profiler.events[0][1]["forbidden_bitcode_fragment_count"], 0)

    def test_support_runtime_policy_report_summarizes_tiers_and_clean_state(self):
        ir = """
declare ptr @cy_alloc(i64)
declare i64 @_add_int64_int64(i64, i64)
declare void @"__cy_type_object_constructor_box_A"(i64*, i8*, i64)
declare i64 @external_user_function(i64)
@__cy_typeinfo_ValueError = external constant i8
"""

        report = policy.support_runtime_policy_report(
            ir,
            {
                "cy_alloc": 1,
                "__cy_typeinfo_ValueError": 2,
            },
        )
        data = policy.support_runtime_policy_report_dict(
            ir,
            {
                "cy_alloc": 1,
                "__cy_typeinfo_ValueError": 2,
            },
        )

        self.assertTrue(report.ok)
        self.assertEqual(
            report.declared_by_tier["native_runtime"],
            ("__cy_typeinfo_ValueError", "cy_alloc"),
        )
        self.assertEqual(report.declared_by_tier["inline_primitive"], ("_add_int64_int64",))
        self.assertEqual(report.declared_by_tier["compiler_generated_abi"], ("__cy_type_object_constructor_box_A",))
        self.assertEqual(report.declared_by_tier["external_user"], ("external_user_function",))
        self.assertEqual(data["native_runtime_missing"], [])
        self.assertTrue(data["ok"])

    def test_support_runtime_policy_report_summarizes_violations(self):
        ir = """
declare ptr @cy_alloc(i64)
declare void @cy_missing_runtime()
declare i64 @cy_small_helper(i64)
"""
        spec = policy.BitcodeFragmentSpec(
            symbol="cy_small_helper",
            artifact="support/fragments/small_helper.bc",
            reason="must inline into user arithmetic loops",
        )

        with mock.patch.object(policy, "BITCODE_FRAGMENT_REGISTRY", (spec,)):
            report = policy.support_runtime_policy_report(
                ir,
                {
                    "_add_int64_int64": 1,
                    "cy_alloc": 2,
                    "cy_small_helper": 3,
                },
            )

        self.assertFalse(report.ok)
        self.assertEqual(report.native_runtime_missing, ("cy_missing_runtime",))
        self.assertEqual(report.unsupported_bitcode_fragments, ("cy_small_helper",))
        self.assertEqual(report.forbidden_inline_primitives, ("_add_int64_int64",))
        self.assertEqual(report.forbidden_bitcode_fragments, ("cy_small_helper",))

    def test_validate_native_runtime_symbol_table_rejects_inline_primitives(self):
        profiler = types.SimpleNamespace(events=[], event=lambda name, **meta: profiler.events.append((name, meta)))

        with self.assertRaisesRegex(RuntimeError, "Tier A inline primitive"):
            policy.validate_native_runtime_symbol_table({"_add_int64_int64": 1}, profiler=profiler)

        self.assertEqual(profiler.events[0][0], "support.native_runtime_symbol_table_check")
        self.assertEqual(profiler.events[0][1]["forbidden_inline_primitive_count"], 1)

    def test_validate_native_runtime_symbol_table_rejects_bitcode_fragments(self):
        profiler = types.SimpleNamespace(events=[], event=lambda name, **meta: profiler.events.append((name, meta)))

        spec = policy.BitcodeFragmentSpec(
            symbol="cy_small_helper",
            artifact="support/fragments/small_helper.bc",
            reason="must inline into user arithmetic loops",
        )
        with mock.patch.object(policy, "BITCODE_FRAGMENT_REGISTRY", (spec,)):
            with self.assertRaisesRegex(RuntimeError, "Tier B bitcode fragment"):
                policy.validate_native_runtime_symbol_table({"cy_small_helper": 1}, profiler=profiler)

        self.assertEqual(profiler.events[0][0], "support.native_runtime_symbol_table_check")
        self.assertEqual(profiler.events[0][1]["forbidden_bitcode_fragment_count"], 1)

    def test_validate_native_runtime_symbols_rejects_unmaterialized_tier_b_fragments(self):
        profiler = types.SimpleNamespace(events=[], event=lambda name, **meta: profiler.events.append((name, meta)))
        ir = """
declare i64 @cy_small_helper(i64)
"""

        spec = policy.BitcodeFragmentSpec(
            symbol="cy_small_helper",
            artifact="support/fragments/small_helper.bc",
            reason="must inline into user arithmetic loops",
        )
        with mock.patch.object(policy, "BITCODE_FRAGMENT_REGISTRY", (spec,)):
            with self.assertRaisesRegex(RuntimeError, "support/fragments/small_helper\\.bc"):
                policy.validate_native_runtime_symbols(ir, {}, profiler=profiler)

        self.assertEqual(profiler.events[0][0], "support.native_runtime_symbol_check")
        self.assertEqual(profiler.events[0][1]["declared_count"], 0)
        self.assertEqual(profiler.events[0][1]["missing_count"], 0)
        self.assertEqual(profiler.events[0][1]["bitcode_fragment_count"], 1)

    def test_lljit_native_runtime_build_sources_match_cy_support_sources(self):
        cmake_text = LLJIT_CMAKE.read_text(encoding="utf-8")
        cmake_sources = {
            f"support/{Path(match.group(1)).name}"
            for match in CY_SUPPORT_SOURCE_RE.finditer(cmake_text)
        }
        cy_runtime_sources = {
            source
            for source in support_sources()
            if source.endswith(".cpp")
        }

        self.assertEqual(cy_runtime_sources, cmake_sources)

    def test_validate_native_runtime_symbols_rejects_defined_reserved_eh_symbols(self):
        profiler = types.SimpleNamespace(
            events=[], event=lambda name, **meta: profiler.events.append((name, meta))
        )
        ir = """
define void @cy_terminate(ptr %exc) {
entry:
  ret void
}
"""
        with self.assertRaisesRegex(RuntimeError, "cy_terminate"):
            policy.validate_native_runtime_symbols(ir, {}, profiler=profiler)


if __name__ == "__main__":
    unittest.main()
