import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

from cyc.compiler import CompileError, compile_file
from cyc.hir import nodes as hir
from cyc.hir.modules import ModuleLoadError, load_semantic_hir
from cyc import main as cy_main
from cyc import support as cy_support
from typeflow.cy_bridge import (
    CyTypeFlowBridgeError,
    CyTypeFlowEnforcementError,
    CyTypeFlowReturnBootstrapDecision,
    CyTypeFlowReturnBootstrapResult,
    apply_cy_typeflow_return_gate_writes,
    audit_cy_semantic_hir_returns,
    cy_hir_type_from_typeflow_type,
    normalize_cy_typeflow_return_gate_mode,
    run_cy_typeflow_return_gate,
)


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _collect_hir_var_decls(statements, name: str):
    result = []
    for stmt in statements:
        if isinstance(stmt, hir.HirVarDecl) and stmt.name == name:
            result.append(stmt)
        elif isinstance(stmt, hir.HirIf):
            result.extend(_collect_hir_var_decls(stmt.then_body, name))
            for _cond, body in stmt.elif_clauses:
                result.extend(_collect_hir_var_decls(body, name))
            result.extend(_collect_hir_var_decls(stmt.else_body or [], name))
        elif isinstance(stmt, (hir.HirWhile, hir.HirFor)):
            result.extend(_collect_hir_var_decls(stmt.body, name))
        elif isinstance(stmt, hir.HirMatch):
            for case in stmt.cases:
                result.extend(_collect_hir_var_decls(case.body, name))
        elif isinstance(stmt, hir.HirTry):
            result.extend(_collect_hir_var_decls(stmt.body, name))
            for _exc_type, _as_name, body in stmt.except_clauses:
                result.extend(_collect_hir_var_decls(body, name))
            result.extend(_collect_hir_var_decls(stmt.finally_body, name))
    return result


class CyTypeFlowBridgeTests(unittest.TestCase):
    def _write_source(self, tmpdir: str, source: str, *, filename: str = "case.cy") -> str:
        path = os.path.join(tmpdir, filename)
        with open(path, "w") as f:
            f.write(textwrap.dedent(source).lstrip())
        return path

    def _load_source(self, source: str) -> object:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write_source(tmpdir, source)
            compiled: dict[str, object] = {}
            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled=compiled,
                include_entry_declarations=True,
            )
            module.module_metadata.typeflow_report_modules = tuple(
                value
                for value in compiled.values()
                if isinstance(value, hir.HirModule)
            )
            return module

    def _int_str_variant_type(self):
        return hir.HirVariantType(
            [
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            ]
        )

    def test_normalizes_cy_typeflow_return_gate_modes(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(normalize_cy_typeflow_return_gate_mode(None), "off")
            self.assertEqual(normalize_cy_typeflow_return_gate_mode(" ENFORCE "), "enforce")
            self.assertEqual(normalize_cy_typeflow_return_gate_mode(" apply "), "apply")
            with self.assertRaisesRegex(CyTypeFlowBridgeError, "unknown Cy TypeFlow return gate mode"):
                normalize_cy_typeflow_return_gate_mode("write")

    def test_normalizes_cy_typeflow_return_gate_from_environment(self):
        with mock.patch.dict(os.environ, {"CY_TYPEFLOW_RETURN_GATE": " audit "}):
            self.assertEqual(normalize_cy_typeflow_return_gate_mode(None), "audit")
            self.assertEqual(normalize_cy_typeflow_return_gate_mode("off"), "off")

    def test_cli_common_args_include_typeflow_return_gate(self):
        args, options = cy_main._parse_common_args(
            ["--typeflow-return-gate", "ENFORCE", "-O1", "case.cy"]
        )

        self.assertEqual(args, ["case.cy"])
        self.assertEqual(options.opt_level, 1)
        self.assertEqual(options.typeflow_return_gate, "enforce")

    def test_cli_common_args_use_typeflow_return_gate_environment_default(self):
        with mock.patch.dict(os.environ, {"CY_TYPEFLOW_RETURN_GATE": "apply"}):
            args, options = cy_main._parse_common_args(["case.cy"])

        self.assertEqual(args, ["case.cy"])
        self.assertEqual(options.typeflow_return_gate, "apply")

    def test_cy_hir_type_factory_converts_supported_typeflow_types(self):
        self.assertEqual(
            cy_hir_type_from_typeflow_type("int64"),
            hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
        )
        self.assertEqual(
            cy_hir_type_from_typeflow_type("variant[int64, str]"),
            hir.HirVariantType(
                [
                    hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                ]
            ),
        )
        self.assertEqual(
            cy_hir_type_from_typeflow_type("dict[str, list[Box[int64]]]"),
            hir.HirDictType(
                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                hir.HirListType(
                    hir.HirGenericClassType(
                        "Box",
                        [hir.HirPrimitiveType(hir.PrimitiveKind.INT64)],
                    )
                ),
            ),
        )
        self.assertEqual(
            cy_hir_type_from_typeflow_type("type[cref[Foo]]"),
            hir.HirTypeObjectType(hir.HirCrefType(hir.HirUnresolvedType("Foo"))),
        )
        with self.assertRaisesRegex(CyTypeFlowBridgeError, "cannot convert TypeFlow type"):
            cy_hir_type_from_typeflow_type("never")

    def test_audit_return_gate_reports_selected_semantic_hir_returns(self):
        module = self._load_source(
            """
            def main() -> int64:
                return 1
            """
        )

        self.assertIsNone(run_cy_typeflow_return_gate(module, mode="off"))
        result = audit_cy_semantic_hir_returns(module)

        self.assertEqual(result.mode, "audit")
        self.assertEqual(result.report.failure_count, 0)
        self.assertEqual(result.enforcement_plan.violation_count, 0)
        self.assertEqual(result.enforcement_plan.counts()["accepted"], 1)

    def test_enforce_return_gate_rejects_pending_typeflow_write(self):
        module = self._load_source(
            """
            def main() -> int64 | str:
                x: int64 | str
                x = 1
                return x
            """
        )

        with self.assertRaises(CyTypeFlowEnforcementError) as caught:
            run_cy_typeflow_return_gate(module, mode="enforce")

        result = caught.exception.result
        self.assertEqual(result.mode, "enforce")
        self.assertEqual(result.enforcement_plan.pending_write_count, 1)
        self.assertIn("case.main: pending_write", str(caught.exception))

    def test_apply_cy_typeflow_return_gate_writes_pending_hir_types(self):
        module = self._load_source(
            """
            def main() -> int64 | str:
                x: int64 | str
                x = 1
                return x
            """
        )
        result = audit_cy_semantic_hir_returns(module)
        decision = result.enforcement_plan.decisions[0]

        self.assertEqual(decision.enforcement_status, "pending_write")
        self.assertEqual(repr(getattr(decision.target_node, "resolved_type")), "variant[int64, str]")
        applied = apply_cy_typeflow_return_gate_writes(result)

        self.assertEqual(applied, 1)
        self.assertEqual(
            getattr(decision.target_node, "resolved_type"),
            hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
        )

    def test_run_return_gate_apply_mode_writes_pending_hir_types(self):
        module = self._load_source(
            """
            def main() -> int64 | str:
                x: int64 | str
                x = 1
                return x
            """
        )

        result = run_cy_typeflow_return_gate(module, mode="apply")

        self.assertIsNotNone(result)
        self.assertEqual(result.mode, "apply")
        self.assertEqual(result.applied_write_count, 1)
        self.assertEqual(result.enforcement_plan.pending_write_count, 0)
        self.assertEqual(result.enforcement_plan.violation_count, 0)
        decision = result.enforcement_plan.decisions[0]
        self.assertEqual(decision.enforcement_status, "accepted")
        self.assertEqual(decision.current_type, "int64")
        self.assertEqual(decision.typeflow_type, "int64")
        self.assertEqual(
            getattr(decision.target_node, "resolved_type"),
            hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
        )

    def test_typeflow_return_bootstrap_infers_missing_variant_return_type_before_typeinferrer(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write_source(
                tmpdir,
                """
                def choose(flag: bool):
                    if flag:
                        return 1
                    return "done"

                def main() -> int64:
                    return 0
                """,
            )

            with self.assertRaisesRegex(ModuleLoadError, "Cannot assign str to int64"):
                load_semantic_hir(
                    path,
                    search_paths=[tmpdir, ROOT],
                    compiled={},
                    include_entry_declarations=True,
                )
            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
                typeflow_return_bootstrap=True,
            )

        choose = next(decl for decl in module.declarations if getattr(decl, "name", None) == "choose")
        self.assertEqual(
            choose.return_type,
            hir.HirVariantType(
                [
                    hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                ]
            ),
        )
        self.assertEqual(module.module_metadata.typeflow_return_bootstrap_result.counts()["applied"], 1)

    def test_typeflow_bootstrap_infers_top_level_local_variant_in_explicit_return_function(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write_source(
                tmpdir,
                """
                def main(flag: bool) -> int64:
                    x = 1
                    if flag:
                        x = "done"
                    return 0
                """,
            )

            with self.assertRaisesRegex(CompileError, "Cannot assign str to int64"):
                compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
                typeflow_return_bootstrap=True,
                typeflow_return_bootstrap_strict=True,
            )
            ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                typeflow_return_gate="apply",
            )

        main_func = next(decl for decl in module.declarations if getattr(decl, "name", None) == "main")
        local_x = next(stmt for stmt in main_func.body if getattr(stmt, "name", None) == "x")
        self.assertEqual(local_x.type_annotation, self._int_str_variant_type())
        decisions = {decision.label: decision for decision in module.module_metadata.typeflow_return_bootstrap_result.decisions}
        self.assertEqual(decisions["case.main.x#1"].target_attribute, "type_annotation")
        self.assertEqual(decisions["case.main.x#1"].typeflow_type, "variant[int64, str]")
        self.assertIn("define", ir)

    def test_typeflow_bootstrap_infers_top_level_local_variant_before_missing_return(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write_source(
                tmpdir,
                """
                def choose(flag: bool):
                    x = 1
                    if flag:
                        x = "done"
                    return x

                def main() -> int64:
                    return 0
                """,
            )

            with self.assertRaisesRegex(CompileError, "Cannot assign str to int64"):
                compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
                typeflow_return_bootstrap=True,
                typeflow_return_bootstrap_strict=True,
            )
            ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                typeflow_return_gate="apply",
            )

        choose = next(decl for decl in module.declarations if getattr(decl, "name", None) == "choose")
        local_x = next(stmt for stmt in choose.body if getattr(stmt, "name", None) == "x")
        self.assertEqual(local_x.type_annotation, self._int_str_variant_type())
        self.assertEqual(choose.return_type, self._int_str_variant_type())
        decisions = {decision.label: decision for decision in module.module_metadata.typeflow_return_bootstrap_result.decisions}
        self.assertEqual(decisions["case.choose.x#1"].target_attribute, "type_annotation")
        self.assertEqual(decisions["case.choose"].target_attribute, "return_type")
        self.assertIn("define", ir)

    def test_typeflow_bootstrap_infers_nested_branch_local_variant_declarations(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write_source(
                tmpdir,
                """
                def choose(flag: bool):
                    if flag:
                        x = 1
                    else:
                        x = "done"
                    return x

                def main() -> int64:
                    return 0
                """,
            )

            with self.assertRaisesRegex(CompileError, "Cannot assign str to int64"):
                compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
                typeflow_return_bootstrap=True,
                typeflow_return_bootstrap_strict=True,
            )
            ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                typeflow_return_gate="apply",
            )

        choose = next(decl for decl in module.declarations if getattr(decl, "name", None) == "choose")
        branch = choose.body[0]
        then_x = next(stmt for stmt in branch.then_body if getattr(stmt, "name", None) == "x")
        else_x = next(stmt for stmt in branch.else_body if getattr(stmt, "name", None) == "x")
        self.assertEqual(then_x.type_annotation, self._int_str_variant_type())
        self.assertEqual(else_x.type_annotation, self._int_str_variant_type())
        self.assertEqual(choose.return_type, self._int_str_variant_type())
        decisions = {decision.label: decision for decision in module.module_metadata.typeflow_return_bootstrap_result.decisions}
        self.assertEqual(decisions["case.choose.x#1"].target_attribute, "type_annotation")
        self.assertEqual(decisions["case.choose.x#2"].target_attribute, "type_annotation")
        self.assertEqual(decisions["case.choose"].target_attribute, "return_type")
        self.assertIn("define", ir)

    def test_typeflow_bootstrap_infers_local_variant_in_no_value_return_function(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write_source(
                tmpdir,
                """
                def side(flag: bool) -> None:
                    x = 1
                    if flag:
                        x = "done"
                    return

                def main() -> int64:
                    return 0
                """,
            )

            with self.assertRaisesRegex(CompileError, "Cannot assign str to int64"):
                compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
                typeflow_return_bootstrap=True,
                typeflow_return_bootstrap_strict=True,
            )
            ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                typeflow_return_gate="apply",
            )

        side = next(decl for decl in module.declarations if getattr(decl, "name", None) == "side")
        local_annotations = [
            getattr(stmt, "type_annotation", None)
            for stmt in _collect_hir_var_decls(side.body, "x")
        ]
        self.assertEqual(local_annotations, [self._int_str_variant_type(), self._int_str_variant_type()])
        decisions = {decision.label: decision for decision in module.module_metadata.typeflow_return_bootstrap_result.decisions}
        self.assertEqual(decisions["case.side.x#1"].target_attribute, "type_annotation")
        self.assertEqual(decisions["case.side.x#2"].target_attribute, "type_annotation")
        self.assertEqual(decisions["case.side"].reason, "function has no value return")
        self.assertIn("define", ir)

    def test_typeflow_bootstrap_infers_local_variant_through_while_body(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write_source(
                tmpdir,
                """
                def side(flag: bool) -> None:
                    x = 1
                    while flag:
                        x = "done"
                        break
                    return

                def main() -> int64:
                    return 0
                """,
            )

            with self.assertRaisesRegex(CompileError, "Cannot assign str to int64"):
                compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
                typeflow_return_bootstrap=True,
                typeflow_return_bootstrap_strict=True,
            )
            ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                typeflow_return_gate="apply",
            )

        side = next(decl for decl in module.declarations if getattr(decl, "name", None) == "side")
        local_annotations = [
            getattr(stmt, "type_annotation", None)
            for stmt in _collect_hir_var_decls(side.body, "x")
        ]
        self.assertEqual(local_annotations, [self._int_str_variant_type(), self._int_str_variant_type()])
        decisions = {decision.label: decision for decision in module.module_metadata.typeflow_return_bootstrap_result.decisions}
        self.assertEqual(decisions["case.side.x#1"].target_attribute, "type_annotation")
        self.assertEqual(decisions["case.side.x#2"].target_attribute, "type_annotation")
        self.assertEqual(decisions["case.side"].reason, "function has no value return")
        self.assertIn("define", ir)

    def test_typeflow_bootstrap_infers_local_variant_through_for_body(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write_source(
                tmpdir,
                """
                def side(values: list[int64]) -> None:
                    x = 1
                    for value in values:
                        x = "done"
                        break
                    return

                def main() -> int64:
                    return 0
                """,
            )

            with self.assertRaisesRegex(CompileError, "Cannot assign str to int64"):
                compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
                typeflow_return_bootstrap=True,
                typeflow_return_bootstrap_strict=True,
            )
            ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                typeflow_return_gate="apply",
            )

        side = next(decl for decl in module.declarations if getattr(decl, "name", None) == "side")
        local_annotations = [
            getattr(stmt, "type_annotation", None)
            for stmt in _collect_hir_var_decls(side.body, "x")
        ]
        self.assertEqual(local_annotations, [self._int_str_variant_type(), self._int_str_variant_type()])
        decisions = {decision.label: decision for decision in module.module_metadata.typeflow_return_bootstrap_result.decisions}
        self.assertEqual(decisions["case.side.x#1"].target_attribute, "type_annotation")
        self.assertEqual(decisions["case.side.x#2"].target_attribute, "type_annotation")
        self.assertEqual(decisions["case.side"].reason, "function has no value return")
        self.assertIn("define", ir)

    def test_typeflow_bootstrap_infers_local_variant_through_match_case_body(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write_source(
                tmpdir,
                """
                def side(value: int64, flag: bool) -> None:
                    match value:
                        case 0:
                            x = 1
                            if flag:
                                x = "done"
                        case _:
                            x = 1
                    return

                def main() -> int64:
                    return 0
                """,
            )

            with self.assertRaisesRegex(CompileError, "Cannot assign str to int64"):
                compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
                typeflow_return_bootstrap=True,
                typeflow_return_bootstrap_strict=True,
            )
            ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                typeflow_return_gate="apply",
            )

        side = next(decl for decl in module.declarations if getattr(decl, "name", None) == "side")
        local_annotations = [
            getattr(stmt, "type_annotation", None)
            for stmt in _collect_hir_var_decls(side.body, "x")
        ]
        self.assertEqual(
            local_annotations,
            [self._int_str_variant_type(), self._int_str_variant_type(), self._int_str_variant_type()],
        )
        decisions = {decision.label: decision for decision in module.module_metadata.typeflow_return_bootstrap_result.decisions}
        self.assertEqual(decisions["case.side.x#1"].target_attribute, "type_annotation")
        self.assertEqual(decisions["case.side.x#2"].target_attribute, "type_annotation")
        self.assertEqual(decisions["case.side.x#3"].target_attribute, "type_annotation")
        self.assertEqual(decisions["case.side"].reason, "function has no value return")
        self.assertIn("define", ir)

    def test_typeflow_bootstrap_infers_match_case_joined_local_variant_read(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write_source(
                tmpdir,
                """
                def choose(value: int64):
                    match value:
                        case 0:
                            x = 1
                        case _:
                            x = "done"
                    return x

                def main() -> int64:
                    return 0
                """,
            )

            with self.assertRaisesRegex(CompileError, "Cannot return a value from a function without an explicit return type"):
                compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
                typeflow_return_bootstrap=True,
                typeflow_return_bootstrap_strict=True,
            )
            ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                typeflow_return_gate="apply",
            )

        choose = next(decl for decl in module.declarations if getattr(decl, "name", None) == "choose")
        match_stmt = next(stmt for stmt in choose.body if isinstance(stmt, hir.HirMatch))
        joined_decl = getattr(match_stmt, "_predeclare_explicit_variant_union_decls")[0]
        local_annotations = [
            getattr(stmt, "type_annotation", None)
            for stmt in _collect_hir_var_decls(choose.body, "x")
        ]
        self.assertEqual(local_annotations, [self._int_str_variant_type(), self._int_str_variant_type()])
        self.assertEqual(joined_decl.type_annotation, self._int_str_variant_type())
        self.assertEqual(choose.return_type, self._int_str_variant_type())
        decisions = {decision.label: decision for decision in module.module_metadata.typeflow_return_bootstrap_result.decisions}
        self.assertEqual(decisions["case.choose.x#1"].target_attribute, "type_annotation")
        self.assertEqual(decisions["case.choose.x#2"].target_attribute, "type_annotation")
        self.assertEqual(decisions["case.choose"].target_attribute, "return_type")
        self.assertIn("define", ir)

    def test_typeflow_bootstrap_infers_local_variant_through_try_except_body(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write_source(
                tmpdir,
                """
                def choose(flag: bool):
                    try:
                        x = 1
                        if flag:
                            raise Exception()
                    except Exception:
                        x = "done"
                    return x

                def main() -> int64:
                    return 0
                """,
            )

            with self.assertRaisesRegex(CompileError, "Cannot assign str to int64"):
                compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
                typeflow_return_bootstrap=True,
                typeflow_return_bootstrap_strict=True,
            )
            ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                typeflow_return_gate="apply",
            )

        choose = next(decl for decl in module.declarations if getattr(decl, "name", None) == "choose")
        try_stmt = next(stmt for stmt in choose.body if isinstance(stmt, hir.HirTry))
        self.assertFalse(getattr(try_stmt, "_predeclare_explicit_variant_union_decls", []))
        local_annotations = [
            getattr(stmt, "type_annotation", None)
            for stmt in _collect_hir_var_decls(choose.body, "x")
        ]
        self.assertEqual(local_annotations, [self._int_str_variant_type(), self._int_str_variant_type()])
        self.assertEqual(choose.return_type, self._int_str_variant_type())
        decisions = {decision.label: decision for decision in module.module_metadata.typeflow_return_bootstrap_result.decisions}
        self.assertEqual(decisions["case.choose.x#1"].target_attribute, "type_annotation")
        self.assertEqual(decisions["case.choose.x#2"].target_attribute, "type_annotation")
        self.assertEqual(decisions["case.choose"].target_attribute, "return_type")
        self.assertIn("define", ir)

    def test_typeflow_bootstrap_infers_try_except_joined_local_declared_after_raise_edge(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write_source(
                tmpdir,
                """
                def choose(flag: bool):
                    try:
                        if flag:
                            raise Exception()
                        x = 1
                    except Exception:
                        x = "done"
                    return x

                def main() -> int64:
                    return 0
                """,
            )

            with self.assertRaisesRegex(CompileError, "Cannot return a value from a function without an explicit return type"):
                compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
                typeflow_return_bootstrap=True,
                typeflow_return_bootstrap_strict=True,
            )
            ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                typeflow_return_gate="apply",
            )

        choose = next(decl for decl in module.declarations if getattr(decl, "name", None) == "choose")
        try_stmt = next(stmt for stmt in choose.body if isinstance(stmt, hir.HirTry))
        joined_decl = getattr(try_stmt, "_predeclare_explicit_variant_union_decls")[0]
        local_annotations = [
            getattr(stmt, "type_annotation", None)
            for stmt in _collect_hir_var_decls(choose.body, "x")
        ]
        self.assertEqual(local_annotations, [self._int_str_variant_type(), self._int_str_variant_type()])
        self.assertEqual(joined_decl.type_annotation, self._int_str_variant_type())
        self.assertEqual(choose.return_type, self._int_str_variant_type())
        decisions = {decision.label: decision for decision in module.module_metadata.typeflow_return_bootstrap_result.decisions}
        self.assertEqual(decisions["case.choose.x#1"].target_attribute, "type_annotation")
        self.assertEqual(decisions["case.choose.x#2"].target_attribute, "type_annotation")
        self.assertEqual(decisions["case.choose"].target_attribute, "return_type")
        self.assertIn("define", ir)

    def test_typeflow_bootstrap_does_not_force_unreachable_try_handler_local_variant(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write_source(
                tmpdir,
                """
                def choose(flag: bool):
                    try:
                        x = 1
                    except Exception:
                        x = "done"
                    return x

                def main() -> int64:
                    return 0
                """,
            )

            with self.assertRaisesRegex(CompileError, "Cannot assign str to int64"):
                compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            with self.assertRaisesRegex(CompileError, "Cannot assign str to int64"):
                compile_file(
                    path,
                    search_paths=[tmpdir, ROOT],
                    compiled={},
                    typeflow_return_gate="apply",
                )
            with mock.patch(
                "cyc.hir.modules.TypeInferrer.infer",
                side_effect=lambda module: module,
            ), mock.patch(
                "cyc.hir.modules.ConstEvaluator.evaluate",
                side_effect=lambda module: module,
            ):
                module = load_semantic_hir(
                    path,
                    search_paths=[tmpdir, ROOT],
                    compiled={},
                    include_entry_declarations=True,
                    typeflow_return_bootstrap=True,
                )

        choose = next(decl for decl in module.declarations if getattr(decl, "name", None) == "choose")
        try_stmt = next(stmt for stmt in choose.body if isinstance(stmt, hir.HirTry))
        self.assertFalse(getattr(try_stmt, "_predeclare_explicit_variant_union_decls", []))
        self.assertEqual(choose.return_type, hir.HirPrimitiveType(hir.PrimitiveKind.INT64))
        local_annotations = [
            getattr(stmt, "type_annotation", None)
            for stmt in _collect_hir_var_decls(choose.body, "x")
        ]
        self.assertEqual(local_annotations, [None, None])
        decisions = {decision.label: decision for decision in module.module_metadata.typeflow_return_bootstrap_result.decisions}
        self.assertEqual(decisions["case.choose"].target_attribute, "return_type")
        self.assertEqual(decisions["case.choose"].typeflow_type, "int64")
        self.assertNotIn("case.choose.x#1", decisions)

    def test_typeflow_return_bootstrap_propagates_missing_return_through_calls(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write_source(
                tmpdir,
                """
                def choose(flag: bool):
                    if flag:
                        return 1
                    return "done"

                def outer(flag: bool):
                    return choose(flag)

                def main() -> int64:
                    return 0
                """,
            )

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
                typeflow_return_bootstrap=True,
            )

        returns = {
            decl.name: decl.return_type
            for decl in module.declarations
            if getattr(decl, "name", None) in {"choose", "outer"}
        }
        expected = hir.HirVariantType(
            [
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            ]
        )
        self.assertEqual(returns, {"choose": expected, "outer": expected})
        self.assertEqual(module.module_metadata.typeflow_return_bootstrap_result.counts()["applied"], 2)

    def test_typeflow_return_bootstrap_handles_methods(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write_source(
                tmpdir,
                """
                class Box:
                    def choose(self, flag: bool):
                        if flag:
                            return 1
                        return "done"

                def main() -> int64:
                    return 0
                """,
            )

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
                typeflow_return_bootstrap=True,
            )

        box = next(decl for decl in module.declarations if getattr(decl, "name", None) == "Box")
        choose = next(member for member in box.members if getattr(member, "name", None) == "choose")
        self.assertEqual(
            choose.return_type,
            hir.HirVariantType(
                [
                    hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                ]
            ),
        )
        self.assertEqual(module.module_metadata.typeflow_return_bootstrap_result.counts()["applied"], 1)

    def test_typeflow_return_bootstrap_handles_direct_recursive_missing_return(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write_source(
                tmpdir,
                """
                def walk(n: int64):
                    if n == 0:
                        return "done"
                    if n == 1:
                        return 1
                    return walk(n - 1)

                def main() -> int64:
                    return 0
                """,
            )

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
                typeflow_return_bootstrap=True,
            )

        walk = next(decl for decl in module.declarations if getattr(decl, "name", None) == "walk")
        self.assertEqual(
            walk.return_type,
            hir.HirVariantType(
                [
                    hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                ]
            ),
        )
        self.assertEqual(module.module_metadata.typeflow_return_bootstrap_result.counts()["applied"], 1)

    def test_typeflow_return_bootstrap_handles_mutual_recursive_missing_returns(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write_source(
                tmpdir,
                """
                def left(n: int64):
                    if n == 0:
                        return "done"
                    return right(n - 1)

                def right(n: int64):
                    if n == 0:
                        return 1
                    return left(n - 1)

                def main() -> int64:
                    return 0
                """,
            )

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
                typeflow_return_bootstrap=True,
            )

        returns = {
            decl.name: decl.return_type
            for decl in module.declarations
            if getattr(decl, "name", None) in {"left", "right"}
        }
        expected = hir.HirVariantType(
            [
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            ]
        )
        self.assertEqual(returns, {"left": expected, "right": expected})
        self.assertEqual(module.module_metadata.typeflow_return_bootstrap_result.counts()["applied"], 2)

    def test_return_gate_apply_mode_writes_all_pending_return_sites(self):
        module = self._load_source(
            """
            def main(flag: bool) -> int64 | str:
                if flag:
                    return 1
                return "done"
            """
        )

        result = run_cy_typeflow_return_gate(module, mode="apply")

        self.assertIsNotNone(result)
        self.assertEqual(result.applied_write_count, 2)
        self.assertEqual(result.enforcement_plan.pending_write_count, 0)
        self.assertEqual(result.enforcement_plan.violation_count, 0)
        self.assertEqual(
            [decision.label for decision in result.enforcement_plan.decisions],
            ["case.main#return1", "case.main#return2"],
        )
        self.assertEqual(
            [decision.enforcement_status for decision in result.enforcement_plan.decisions],
            ["accepted", "accepted"],
        )
        self.assertEqual(
            [getattr(decision.target_node, "resolved_type") for decision in result.enforcement_plan.decisions],
            [
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            ],
        )

    def test_compile_file_default_off_enforce_and_apply_modes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            same_path = self._write_source(
                tmpdir,
                """
                def main() -> int64:
                    return 1
                """,
                filename="same.cy",
            )
            pending_path = self._write_source(
                tmpdir,
                """
                def main() -> int64 | str:
                    x: int64 | str
                    x = 1
                    return x
                """,
                filename="pending.cy",
            )

            ir = compile_file(same_path, search_paths=[tmpdir, ROOT], compiled={})
            audited_ir = compile_file(
                same_path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                typeflow_return_gate="audit",
            )
            enforced_ir = compile_file(
                same_path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                typeflow_return_gate="enforce",
            )

            self.assertIn("define", ir)
            self.assertEqual(audited_ir, enforced_ir)
            with self.assertRaisesRegex(CompileError, "TypeFlow return enforcement failed"):
                compile_file(
                    pending_path,
                    search_paths=[tmpdir, ROOT],
                    compiled={},
                    typeflow_return_gate="enforce",
                )
            applied_ir = compile_file(
                pending_path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                typeflow_return_gate="apply",
            )
            self.assertIn("define", applied_ir)

    def test_compile_file_apply_mode_bootstraps_missing_variant_return_type(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write_source(
                tmpdir,
                """
                def choose(flag: bool):
                    if flag:
                        return 1
                    return "done"

                def main() -> int64:
                    return 0
                """,
            )

            with self.assertRaisesRegex(CompileError, "Cannot assign str to int64"):
                compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            ir = compile_file(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                typeflow_return_gate="apply",
            )

        self.assertIn("define", ir)

    def test_compile_file_uses_typeflow_return_gate_environment_default(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            pending_path = self._write_source(
                tmpdir,
                """
                def main() -> int64 | str:
                    x: int64 | str
                    x = 1
                    return x
                """,
                filename="pending.cy",
            )

            with mock.patch.dict(os.environ, {"CY_TYPEFLOW_RETURN_GATE": "enforce"}):
                with self.assertRaisesRegex(CompileError, "TypeFlow return enforcement failed"):
                    compile_file(
                        pending_path,
                        search_paths=[tmpdir, ROOT],
                        compiled={},
                    )
                ir = compile_file(
                    pending_path,
                    search_paths=[tmpdir, ROOT],
                    compiled={},
                    typeflow_return_gate="off",
                )

        self.assertIn("define", ir)

    def test_compile_file_apply_mode_bootstraps_imported_missing_return_type(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            main_path = self._write_source(
                tmpdir,
                """
                import dep

                def main() -> int64:
                    return 0
                """,
                filename="main.cy",
            )
            self._write_source(
                tmpdir,
                """
                def choose(flag: bool):
                    if flag:
                        return 1
                    return "done"
                """,
                filename="dep.cy",
            )

            with self.assertRaisesRegex(CompileError, "Cannot assign str to int64"):
                compile_file(main_path, search_paths=[tmpdir, ROOT], compiled={})
            ir = compile_file(
                main_path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                typeflow_return_gate="apply",
            )

        self.assertIn("define", ir)

    def test_typeflow_return_bootstrap_resolves_from_imported_missing_return_call(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            main_path = self._write_source(
                tmpdir,
                """
                from dep import choose

                def outer(flag: bool):
                    return choose(flag)

                def main() -> int64:
                    return 0
                """,
                filename="main.cy",
            )
            self._write_source(
                tmpdir,
                """
                def choose(flag: bool):
                    if flag:
                        return 1
                    return "done"
                """,
                filename="dep.cy",
            )

            module = load_semantic_hir(
                main_path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
                typeflow_return_bootstrap=True,
            )

        outer = next(decl for decl in module.declarations if getattr(decl, "name", None) == "outer")
        self.assertEqual(outer.return_type, self._int_str_variant_type())
        self.assertEqual(
            [
                getattr(item, "name", None)
                for item in module.module_metadata.typeflow_report_modules
            ],
            ["main", "dep"],
        )
        decisions = {decision.label: decision for decision in module.module_metadata.typeflow_return_bootstrap_result.decisions}
        self.assertEqual(decisions["main.outer"].status, "applied")
        self.assertEqual(decisions["main.outer"].typeflow_type, "variant[int64, str]")

    def test_typeflow_return_bootstrap_resolves_namespace_imported_missing_return_call(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            main_path = self._write_source(
                tmpdir,
                """
                import dep

                def outer(flag: bool):
                    return dep.choose(flag)

                def main() -> int64:
                    return 0
                """,
                filename="main.cy",
            )
            self._write_source(
                tmpdir,
                """
                def choose(flag: bool):
                    if flag:
                        return 1
                    return "done"
                """,
                filename="dep.cy",
            )

            module = load_semantic_hir(
                main_path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
                typeflow_return_bootstrap=True,
            )

        outer = next(decl for decl in module.declarations if getattr(decl, "name", None) == "outer")
        self.assertEqual(outer.return_type, self._int_str_variant_type())
        decisions = {decision.label: decision for decision in module.module_metadata.typeflow_return_bootstrap_result.decisions}
        self.assertEqual(decisions["main.outer"].status, "applied")
        self.assertEqual(decisions["main.outer"].typeflow_type, "variant[int64, str]")

    def test_typeflow_return_bootstrap_strict_mode_rejects_failed_decisions(self):
        failed_result = CyTypeFlowReturnBootstrapResult(
            (
                CyTypeFlowReturnBootstrapDecision(
                    "case.main",
                    object(),
                    "unknown",
                    "failed",
                    "TypeFlowError: synthetic failure",
                ),
            )
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write_source(
                tmpdir,
                """
                def main() -> int64:
                    return 0
                """,
            )

            with mock.patch(
                "typeflow.cy_bridge.apply_cy_typeflow_missing_return_type_bootstrap",
                return_value=failed_result,
            ):
                module = load_semantic_hir(
                    path,
                    search_paths=[tmpdir, ROOT],
                    compiled={},
                    include_entry_declarations=True,
                    typeflow_return_bootstrap=True,
                )
                with self.assertRaisesRegex(ModuleLoadError, "TypeFlow return bootstrap failed"):
                    load_semantic_hir(
                        path,
                        search_paths=[tmpdir, ROOT],
                        compiled={},
                        include_entry_declarations=True,
                        typeflow_return_bootstrap=True,
                        typeflow_return_bootstrap_strict=True,
                    )

        self.assertEqual(module.module_metadata.typeflow_return_bootstrap_result.failed_count, 1)

    def test_compile_file_typeflow_return_gate_includes_imported_modules(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            main_path = self._write_source(
                tmpdir,
                """
                import dep

                def main() -> int64:
                    return 1
                """,
                filename="main.cy",
            )
            self._write_source(
                tmpdir,
                """
                def choose() -> int64 | str:
                    x: int64 | str
                    x = 1
                    return x
                """,
                filename="dep.cy",
            )

            with self.assertRaisesRegex(CompileError, "dep.choose: pending_write"):
                compile_file(
                    main_path,
                    search_paths=[tmpdir, ROOT],
                    compiled={},
                    typeflow_return_gate="enforce",
                )
            applied_ir = compile_file(
                main_path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                typeflow_return_gate="apply",
            )

        self.assertIn("define", applied_ir)

    def test_compile_file_typeflow_return_gate_uses_incremental_session(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            main_path = self._write_source(
                tmpdir,
                """
                def main() -> int64:
                    return 1
                """,
                filename="main.cy",
            )

            from typeflow.reporting import semantic_hir_typeflow_incremental_session

            with mock.patch(
                "typeflow.cy_bridge.semantic_hir_typeflow_incremental_session",
                wraps=semantic_hir_typeflow_incremental_session,
            ) as session_mock:
                ir = compile_file(
                    main_path,
                    search_paths=[tmpdir, ROOT],
                    compiled={},
                    typeflow_return_gate="audit",
                )

        self.assertIn("define", ir)
        session_mock.assert_called_once()

    def test_cyc_main_ir_typeflow_return_gate_enforces_entry_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            pending_path = self._write_source(
                tmpdir,
                """
                def main() -> int64 | str:
                    x: int64 | str
                    x = 1
                    return x
                """,
                filename="pending.cy",
            )

            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "cyc.main",
                    "ir",
                    "--typeflow-return-gate=enforce",
                    pending_path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 1)
        self.assertIn("TypeFlow return enforcement failed", proc.stderr)
        self.assertIn("pending.main: pending_write", proc.stderr)

    def test_cyc_main_ir_typeflow_return_gate_apply_allows_pending_entry_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            pending_path = self._write_source(
                tmpdir,
                """
                def main() -> int64 | str:
                    x: int64 | str
                    x = 1
                    return x
                """,
                filename="pending.cy",
            )

            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "cyc.main",
                    "ir",
                    "--typeflow-return-gate=apply",
                    pending_path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("define", proc.stdout)

    def test_cyc_main_ir_typeflow_return_gate_enforces_dependency_sources(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            main_path = self._write_source(
                tmpdir,
                """
                def main() -> int64:
                    return 1
                """,
                filename="main.cy",
            )
            dependency_path = self._write_source(
                tmpdir,
                """
                def dep() -> int64 | str:
                    x: int64 | str
                    x = 1
                    return x
                """,
                filename="dep.cy",
            )

            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "cyc.main",
                    "ir",
                    "--typeflow-return-gate=enforce",
                    "--dependency-source",
                    dependency_path,
                    main_path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 1)
        self.assertIn("TypeFlow return enforcement failed", proc.stderr)
        self.assertIn("dep.dep: pending_write", proc.stderr)

    def test_compile_to_object_forwards_typeflow_return_gate_when_compiling_main_ir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source = os.path.join(tmpdir, "case.cy")
            output = os.path.join(tmpdir, "case.o")
            with open(source, "w") as f:
                f.write("def main() -> int64:\n    return 1\n")

            with (
                mock.patch("cyc.support.compile_file", return_value="raw-ir") as compile_mock,
                mock.patch("cyc.support.link_support_into_module", return_value="linked-ir") as link_support,
                mock.patch("cyc.support.emit_object") as emit_object,
            ):
                result = cy_support.compile_to_object(
                    source,
                    output,
                    typeflow_return_gate="apply",
                )

        self.assertEqual(result, os.path.abspath(output))
        compile_mock.assert_called_once()
        self.assertEqual(compile_mock.call_args.kwargs["typeflow_return_gate"], "apply")
        link_support.assert_called_once_with(
            "raw-ir",
            dependency_ir_modules=None,
            interface_abi_materialization_ir_modules=[],
            interface_abi_ir_modules=None,
            opt_level=0,
            profiler=mock.ANY,
        )
        emit_object.assert_called_once_with("linked-ir", os.path.abspath(output), opt_level=0)
