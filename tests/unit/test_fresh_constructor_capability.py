"""Verify version and pairing checks for the fresh-storage construction capability."""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar, override

from cyc.interface_abi_fresh_constructors import (
    bind_fresh_constructor_aliases,
    materialize_fresh_constructor_index,
)
from tests.integration.ref_model_helpers import compile_source

_SOURCE = """
class Speaker:
    @interface
    def speak(self) -> int64: ...
class Dog:
    me: ref[Dog]
    def __init__(self):
        self.me = ref(self)
    def speak(self) -> int64:
        return 42
def main() -> int64:
    t: type[Speaker] = Dog
    return vref[Speaker](t()).speak()
"""


class FreshConstructorCapabilityTests(unittest.TestCase):
    """Detect corrupted capability entries while preserving legacy caller behavior."""

    ir: ClassVar[str]

    @classmethod
    @override
    def setUpClass(cls) -> None:
        _, cls.ir = compile_source(_SOURCE)

    def test_typed_pointer_provider_binds_valid_alias_and_materializes(self) -> None:
        from cyc.compiler import compile_file
        from cyc.support import link_support_into_module
        from tests.unit.codegen_ir_helpers import create_test_ir_backend_provider

        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "case.cy"
            _ = source.write_text(_SOURCE.lstrip(), encoding="utf-8")
            ir = compile_file(
                str(source), ir_backend_provider=create_test_ir_backend_provider()
            )
        self.assertRegex(ir, r"internal alias void \(i64\*, i8\*, i64\)")
        linked = link_support_into_module(
            ir, interface_abi_materialization_ir_modules=[ir]
        )
        script = (
            "import sys; from cyc.lljit_loader import load_lljit; "
            "load_lljit().verify_ir(sys.stdin.read(), module_name='fresh_typed_pointer')"
        )
        result = subprocess.run(
            [sys.executable, "-c", script],
            input=linked,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_alias_binding_is_idempotent(self) -> None:
        self.assertEqual(bind_fresh_constructor_aliases(self.ir), self.ir)

    def test_old_caller_ignores_invalid_new_provider(self) -> None:
        old_main = "define i64 @main() { ret i64 0 }\n"
        invalid = self.ir.replace(
            "_owned_fresh_ctor_v1_count = constant i64 1",
            "_owned_fresh_ctor_v1_count = constant i64 2",
        )
        self.assertNotEqual(invalid, self.ir)
        self.assertEqual(
            materialize_fresh_constructor_index(old_main, [invalid]), old_main
        )

    def test_count_mismatch_is_rejected(self) -> None:
        invalid = self.ir.replace(
            "_owned_fresh_ctor_v1_count = constant i64 1",
            "_owned_fresh_ctor_v1_count = constant i64 2",
        )
        self.assertNotEqual(invalid, self.ir)
        with self.assertRaisesRegex(ValueError, "count mismatch"):
            _ = materialize_fresh_constructor_index(invalid, [])

    def test_wrong_actual_type_is_rejected(self) -> None:
        match = re.search(
            r"(?m)^@__cy_type_object_result_layout_\w+_fresh_v1 = .*$", self.ir
        )
        self.assertIsNotNone(match)
        assert match is not None
        line = match.group(0)
        altered = re.sub(r"(\{ i64 1, i64 )\d+", r"\g<1>123", line, count=1)
        self.assertNotEqual(altered, line)
        with self.assertRaisesRegex(ValueError, "identity mismatch"):
            _ = materialize_fresh_constructor_index(self.ir.replace(line, altered), [])

    def test_foreign_same_named_table_is_not_confused_with_main_table(self) -> None:
        main = re.sub(
            r"(?m)^@__cy_module_case_owned_fresh_ctor_v1 = .*?$",
            "@__cy_module_case_owned_fresh_ctor_v1 = constant [0 x {ptr,ptr,ptr,ptr}] zeroinitializer",
            self.ir,
        ).replace(
            "@__cy_module_case_owned_fresh_ctor_v1_count = constant i64 1",
            "@__cy_module_case_owned_fresh_ctor_v1_count = constant i64 0",
        )
        self.assertNotEqual(main, self.ir)
        self.assertEqual(materialize_fresh_constructor_index(main, [self.ir]), main)

    def test_foreign_private_old_helper_is_not_paired_by_name(self) -> None:
        main = re.sub(
            r"(?m)^@__cy_module_case_owned_fresh_ctor_v1 = .*?$",
            "@__cy_module_case_owned_fresh_ctor_v1 = constant [0 x {ptr,ptr,ptr}] zeroinitializer",
            self.ir,
        ).replace(
            "@__cy_module_case_owned_fresh_ctor_v1_count = constant i64 1",
            "@__cy_module_case_owned_fresh_ctor_v1_count = constant i64 0",
        )
        self.assertNotEqual(main, self.ir)
        provider = self.ir.replace("__cy_module_case_", "__cy_module_provider_")
        fresh = _fresh_symbol(provider)
        old = fresh.removesuffix("_fresh_v1")
        provider = provider.replace(f"@{fresh}", f"@{fresh}__provider_x")
        layout = "__cy_type_object_result_layout_case_Dog_fresh_v1"
        provider = provider.replace(f"@{layout}", f"@{layout}__provider_x")
        provider = provider.replace(
            f"define void @{old}(", f"define internal void @{old}("
        )
        self.assertIn(f"define internal void @{old}(", provider)
        self.assertEqual(materialize_fresh_constructor_index(main, [provider]), main)

    def test_foreign_capability_does_not_bind_main_private_helper(self) -> None:
        main = re.sub(
            r"(?m)^@__cy_module_case_owned_fresh_ctor_v1 = .*?$",
            "@__cy_module_case_owned_fresh_ctor_v1 = constant [0 x {ptr,ptr,ptr}] zeroinitializer",
            self.ir,
        ).replace(
            "@__cy_module_case_owned_fresh_ctor_v1_count = constant i64 1",
            "@__cy_module_case_owned_fresh_ctor_v1_count = constant i64 0",
        )
        provider = self.ir.replace("__cy_module_case_", "__cy_module_provider_")
        fresh = _fresh_symbol(provider)
        old = fresh.removesuffix("_fresh_v1")
        main = main.replace(f"define void @{old}(", f"define internal void @{old}(")
        provider = provider.replace(f"@{fresh}", f"@{fresh}__provider_x")
        layout = "__cy_type_object_result_layout_case_Dog_fresh_v1"
        provider = provider.replace(f"@{layout}", f"@{layout}__provider_x")
        self.assertIn(f"define internal void @{old}(", main)
        self.assertEqual(materialize_fresh_constructor_index(main, [provider]), main)

    def test_local_definition_takes_precedence_over_foreign_provider(self) -> None:
        provider = self.ir.replace("__cy_module_case_", "__cy_module_provider_")
        fresh = _fresh_symbol(provider)
        provider = provider.replace(f"@{fresh}", f"@{fresh}__provider_x")
        layout = "__cy_type_object_result_layout_case_Dog_fresh_v1"
        provider = provider.replace(f"@{layout}", f"@{layout}__provider_x")
        merged = materialize_fresh_constructor_index(self.ir, [provider])
        line = next(
            line for line in merged.splitlines() if "_owned_fresh_lookup_data" in line
        )
        self.assertNotIn("__cy_module_provider", line)

    def test_foreign_declaration_without_own_helper_definition_is_ignored(self) -> None:
        main = re.sub(
            r"(?m)^@__cy_module_case_owned_fresh_ctor_v1 = .*?$",
            "@__cy_module_case_owned_fresh_ctor_v1 = constant [0 x {ptr,ptr,ptr}] zeroinitializer",
            self.ir,
        ).replace(
            "@__cy_module_case_owned_fresh_ctor_v1_count = constant i64 1",
            "@__cy_module_case_owned_fresh_ctor_v1_count = constant i64 0",
        )
        provider = self.ir.replace("__cy_module_case_", "__cy_module_provider_")
        fresh = _fresh_symbol(provider)
        old = fresh.removesuffix("_fresh_v1")
        provider = provider.replace(f"@{fresh}", f"@{fresh}__provider_x")
        layout = "__cy_type_object_result_layout_case_Dog_fresh_v1"
        provider = provider.replace(f"@{layout}", f"@{layout}__provider_x")
        pattern = rf"(?ms)^define void @{re.escape(old)}\([^\n]*\)\s*\{{.*?^\}}\n"
        provider, count = re.subn(
            pattern, f"declare void @{old}(ptr, ptr, i64)\n", provider
        )
        self.assertEqual(count, 1)
        self.assertEqual(materialize_fresh_constructor_index(main, [provider]), main)

    def test_two_strong_providers_for_one_helper_are_rejected(self) -> None:
        main = re.sub(
            r"(?m)^@__cy_module_case_owned_fresh_ctor_v1 = .*?$",
            "@__cy_module_case_owned_fresh_ctor_v1 = constant [0 x {ptr,ptr,ptr}] zeroinitializer",
            self.ir,
        ).replace(
            "@__cy_module_case_owned_fresh_ctor_v1_count = constant i64 1",
            "@__cy_module_case_owned_fresh_ctor_v1_count = constant i64 0",
        )
        providers: list[str] = []
        fresh = _fresh_symbol(self.ir)
        layout = "__cy_type_object_result_layout_case_Dog_fresh_v1"
        for suffix in ("first", "second"):
            provider = self.ir.replace("__cy_module_case_", f"__cy_module_{suffix}_")
            provider = provider.replace(f"@{fresh}", f"@{fresh}__{suffix}")
            provider = provider.replace(f"@{layout}", f"@{layout}__{suffix}")
            providers.append(provider)
        with self.assertRaisesRegex(
            ValueError, "conflicting fresh constructor capability"
        ):
            _ = materialize_fresh_constructor_index(main, providers)

    def test_provider_table_and_layout_must_be_constant(self) -> None:
        layout = "__cy_type_object_result_layout_case_Dog_fresh_v1"
        cases = (
            (
                self.ir.replace(
                    "@__cy_module_case_owned_fresh_ctor_v1 = constant",
                    "@__cy_module_case_owned_fresh_ctor_v1 = global",
                ),
                "index must be constant",
            ),
            (
                self.ir.replace(
                    f"@{layout} = internal constant", f"@{layout} = internal global"
                ),
                "layout must be constant",
            ),
        )
        for invalid, message in cases:
            with self.subTest():
                self.assertNotEqual(invalid, self.ir)
                with self.assertRaisesRegex(ValueError, message):
                    _ = materialize_fresh_constructor_index(invalid, [])

    def test_fresh_implementation_and_layout_must_be_provider_local(self) -> None:
        fresh = _fresh_symbol(self.ir)
        layout = "__cy_type_object_result_layout_case_Dog_fresh_v1"
        cases = (
            self.ir.replace(
                f"define internal void @{fresh}(", f"define void @{fresh}("
            ),
            self.ir.replace(f"@{layout} = internal constant", f"@{layout} = constant"),
        )
        for invalid in cases:
            with self.subTest():
                self.assertNotEqual(invalid, self.ir)
                with self.assertRaisesRegex(ValueError, "must be provider-local"):
                    _ = materialize_fresh_constructor_index(invalid, [])

    def test_wrong_constructor_signature_is_rejected(self) -> None:
        match = re.search(
            r"(?m)^define internal void @__cy_type_object_constructor_box_\w+_fresh_v1\(.*$",
            self.ir,
        )
        self.assertIsNotNone(match)
        assert match is not None
        line = match.group(0)
        altered = line.replace("i64 %2", "i32 %2", 1)
        self.assertNotEqual(altered, line)
        with self.assertRaisesRegex(ValueError, "signature mismatch"):
            _ = materialize_fresh_constructor_index(self.ir.replace(line, altered), [])


def _fresh_symbol(ir: str) -> str:
    match = re.search(
        r"(?m)^define (?:internal )?void "
        + r"@(?P<name>__cy_type_object_constructor_box_\w+_fresh_v1)\(",
        ir,
    )
    if match is None:
        raise ValueError("missing fresh constructor")
    return match.group("name")
