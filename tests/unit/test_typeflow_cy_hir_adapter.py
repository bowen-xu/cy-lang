import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

from cyc.hir import nodes as hir
from cyc.hir.modules import load_semantic_hir
from cyc.exceptions import BUILTIN_EXCEPTIONS, exception_matches

from typeflow import (
    AbstractValue,
    Assign,
    ArrayLiteral,
    BinOp,
    BoolLiteral,
    Call,
    ClassDef,
    DifferentialCategory,
    EffectSet,
    FieldAssign,
    FieldAccess,
    FieldDef,
    FunctionDef,
    FunctionParam,
    If,
    IndexAccess,
    InterfaceDef,
    IsInstance,
    Literal,
    ListLiteral,
    MethodCall,
    ModuleDef,
    Name,
    NewObject,
    NonlocalDecl,
    Pass,
    PlacementArray,
    PlacementNew,
    RefOf,
    Return,
    TypeEnv,
    TypeFlowEngine,
    TypeFlowError,
    TypeLiteral,
    TypeFlowPolicy,
    TypeSet,
    TupleLiteral,
    UnaryOp,
    VarDecl,
    analyze_semantic_hir_function_with_typeflow,
    classify_hir_resolved_type_differences,
    semantic_hir_function_return_batch_report,
    semantic_hir_function_return_report,
    semantic_hir_function_return_reports,
    semantic_hir_module_functions,
    semantic_hir_module_return_batch_report,
    semantic_hir_report_functions,
    semantic_hir_report_modules,
    semantic_hir_report_return_batch_report,
    semantic_hir_typeflow_incremental_session,
)
from typeflow.adapters import CyHIRAdapter, UnsupportedHIRNode, cy_hir_node_coverage
from tools import typeflow_report_semantic_hir as typeflow_report_cli


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _builtin_exception_classes() -> tuple[ClassDef, ...]:
    result = []
    for name in sorted(BUILTIN_EXCEPTIONS):
        if name == "BaseException":
            bases = ()
        elif name in {"Exception", "StopIteration"}:
            bases = ("BaseException",)
        elif exception_matches(name, "Exception"):
            bases = ("Exception",)
        else:
            bases = ("BaseException",)
        result.append(ClassDef(name, bases=bases))
    return tuple(result)


class CyHIRAdapterTests(unittest.TestCase):
    def test_adapter_runtime_mro_keeps_static_host_protocols_out(self):
        """Sharded static host contracts must not enter the runtime composition root MRO."""

        self.assertTrue(all(base.__module__ != "typing" for base in CyHIRAdapter.__mro__))

    def test_adapter_declares_coverage_for_all_current_cy_hir_node_classes(self):
        coverage = cy_hir_node_coverage()

        self.assertEqual(coverage["unclassified"], ())
        self.assertEqual(coverage["stale"], ())
        self.assertIn("HirCall", coverage["direct_expression"])
        self.assertIn("HirTry", coverage["direct_statement"])
        self.assertIn("HirVariantType", coverage["direct_type"])
        self.assertIn("HirProtocolMethod", coverage["module_surface"])

    def _load_semantic_hir_source(self, source: str) -> object:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent(source).lstrip())
            compiled: dict[str, object] = {}
            module = load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled=compiled, include_entry_declarations=True)
            module.module_metadata.typeflow_report_modules = tuple(
                value
                for value in compiled.values()
                if isinstance(value, hir.HirModule)
            )
            return module

    def _load_semantic_hir_sources(self, files: dict[str, str]) -> object:
        with tempfile.TemporaryDirectory() as tmpdir:
            for filename, source in files.items():
                path = os.path.join(tmpdir, filename)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w") as f:
                    f.write(textwrap.dedent(source).lstrip())
            compiled: dict[str, object] = {}
            module = load_semantic_hir(
                os.path.join(tmpdir, "case.cy"),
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

    def _function(self, module: object, name: str) -> object:
        return next(decl for decl in module.declarations if isinstance(decl, hir.HirFunction) and decl.name == name)

    def _typeflow_result_for_function(self, module: object, function: object):
        adapter = CyHIRAdapter()
        return analyze_semantic_hir_function_with_typeflow(
            module,
            function,
            adapter=adapter,
            builtin_classes=_builtin_exception_classes(),
        )

    def _return_report(self, label: str, module: object, function: object):
        return semantic_hir_function_return_report(
            module,
            function,
            adapter=CyHIRAdapter(),
            label=label,
            builtin_classes=_builtin_exception_classes(),
        )

    def _return_batch_report(self, functions: dict[str, tuple[object, object]]):
        return semantic_hir_function_return_batch_report(
            functions,
            adapter=CyHIRAdapter(),
            builtin_classes=_builtin_exception_classes(),
        )

    def test_report_mode_compares_real_semantic_hir_return_with_typeflow(self):
        source = """
            def main() -> int64:
                x = 1
                if x == 1:
                    return x + 1
                return 0
        """
        module = self._load_semantic_hir_source(source)
        main = self._function(module, "main")
        first_return = next(stmt for stmt in main.body[1].then_body if isinstance(stmt, hir.HirReturn))
        typeflow_result = self._typeflow_result_for_function(module, main)
        report = classify_hir_resolved_type_differences(
            {"main.if_return": first_return.value},
            {"main.if_return": typeflow_result.return_type},
        )

        self.assertEqual(report.counts()[DifferentialCategory.SAME], 1)

    def test_report_mode_compares_last_return_with_matching_typeflow_return_site_precision(self):
        module = self._load_semantic_hir_source(
            """
            def main(flag: bool) -> int64 | str:
                if flag:
                    return 1
                return "done"
            """
        )
        main = self._function(module, "main")

        report = self._return_report("case.main", module, main)

        self.assertEqual(report.typeflow_result.return_type, "variant[int64, str]")
        self.assertEqual(str(report.entry.result.current_type), "variant[int64, str]")
        self.assertEqual(str(report.entry.result.typeflow_type), "str")
        self.assertEqual(report.entry.result.category, DifferentialCategory.TYPEFLOW_MORE_PRECISE)

    def test_report_mode_can_cover_all_matching_typeflow_return_sites(self):
        module = self._load_semantic_hir_source(
            """
            def main(flag: bool) -> int64 | str:
                if flag:
                    return 1
                return "done"
            """
        )
        main = self._function(module, "main")

        reports = semantic_hir_function_return_reports(
            module,
            main,
            adapter=CyHIRAdapter(),
            label="case.main",
            builtin_classes=_builtin_exception_classes(),
        )

        self.assertEqual([item.label for item in reports], ["case.main#return1", "case.main#return2"])
        self.assertEqual([str(item.entry.result.typeflow_type) for item in reports], ["int64", "str"])
        self.assertEqual(
            [item.entry.result.category for item in reports],
            [DifferentialCategory.TYPEFLOW_MORE_PRECISE, DifferentialCategory.TYPEFLOW_MORE_PRECISE],
        )

    def test_report_mode_compares_real_semantic_hir_batch_with_typeflow(self):
        cases = {
            "container_return": """
                def main() -> int64:
                    values = [1, 2, 3]
                    return len(values) + values[0]
            """,
            "explicit_variant_return": """
                def main() -> variant[int64, str]:
                    value: variant[int64, str] = variant[int64, str](1)
                    return value
            """,
            "class_field_return": """
                class Box:
                    value: int64 = 42

                def main() -> int64:
                    box = Box()
                    return box.value
            """,
        }

        functions = {}
        for label, source in cases.items():
            module = self._load_semantic_hir_source(source)
            main = self._function(module, "main")
            functions[label] = (module, main)

        report = self._return_batch_report(functions)
        counts = report.counts()

        self.assertEqual(counts[DifferentialCategory.SAME], 2)
        self.assertEqual(counts[DifferentialCategory.TYPEFLOW_MORE_PRECISE], 1)
        self.assertEqual(counts[DifferentialCategory.BUG], 0)
        self.assertEqual(
            [item.label for item in report.by_category(DifferentialCategory.TYPEFLOW_MORE_PRECISE)],
            ["explicit_variant_return"],
        )

    def test_report_mode_compares_real_semantic_hir_control_and_call_batch(self):
        cases = {
            "function_call": """
                def add(x: int64, y: int64) -> int64:
                    return x + y

                def main() -> int64:
                    return add(2, 5)
            """,
            "tuple_subscript": """
                def main() -> int64:
                    values: tuple[int64, int64] = (2, 5)
                    return values[0] + values[1]
            """,
            "for_range_sum": """
                def main() -> int64:
                    total = 0
                    for item in range(3):
                        total = total + item
                    return total
            """,
            "match_literal": """
                def main() -> int64:
                    value = 1
                    match value:
                        case 1:
                            return 10
                        case _:
                            return 0
            """,
        }

        functions = {}
        for label, source in cases.items():
            module = self._load_semantic_hir_source(source)
            main = self._function(module, "main")
            functions[label] = (module, main)

        report = self._return_batch_report(functions)
        counts = report.counts()

        self.assertEqual(counts[DifferentialCategory.SAME], len(cases))
        self.assertEqual(counts[DifferentialCategory.BUG], 0)

    def test_report_mode_compares_real_semantic_hir_refs_and_imports_batch(self):
        cases = {
            "ref_load": {
                "case.cy": """
                    def main() -> int64:
                        value = 3
                        r: ref[int64] = ref(value)
                        return r()
                """,
            },
            "cref_param": {
                "case.cy": """
                    def read(value: cref[int64]) -> int64:
                        return value()

                    def main() -> int64:
                        x = 8
                        return read(x)
                """,
            },
            "type_object_constructor": {
                "case.cy": """
                    class Box:
                        value: int64 = 42

                    def main() -> int64:
                        factory: type[Box] = Box
                        box = factory()
                        return box.value
                """,
            },
            "from_import_call": {
                "lib.cy": """
                    def add(x: int64, y: int64) -> int64:
                        return x + y
                """,
                "case.cy": """
                    from lib import add

                    def main() -> int64:
                        return add(3, 4)
                """,
            },
            "from_import_class": {
                "lib.cy": """
                    class Box:
                        value: int64 = 42
                """,
                "case.cy": """
                    from lib import Box

                    def main() -> int64:
                        box = Box()
                        return box.value
                """,
            },
        }

        functions = {}
        for label, sources in cases.items():
            module = self._load_semantic_hir_sources(sources)
            main = self._function(module, "main")
            functions[label] = (module, main)

        report = self._return_batch_report(functions)
        counts = report.counts()

        self.assertEqual(counts[DifferentialCategory.SAME], len(cases))
        self.assertEqual(counts[DifferentialCategory.BUG], 0)

    def test_report_mode_compares_real_semantic_hir_exception_batch(self):
        cases = {
            "builtin_exception": """
                def main() -> int64:
                    try:
                        raise ValueError()
                    except ValueError:
                        return 7
                    return 0
            """,
            "user_exception": """
                class MyError(Exception):
                    pass

                def main() -> int64:
                    try:
                        raise MyError()
                    except MyError:
                        return 7
                    return 0
            """,
            "first_matching_handler": """
                class MyError(Exception):
                    pass

                def main() -> int64:
                    try:
                        raise MyError()
                    except ValueError:
                        return 0
                    except MyError:
                        return 9
                    return 1
            """,
        }

        functions = {}
        for label, source in cases.items():
            module = self._load_semantic_hir_source(source)
            main = self._function(module, "main")
            functions[label] = (module, main)

        report = self._return_batch_report(functions)
        counts = report.counts()

        self.assertEqual(counts[DifferentialCategory.SAME], len(cases))
        self.assertEqual(counts[DifferentialCategory.BUG], 0)

    def test_report_mode_batch_can_collect_failures_without_aborting(self):
        valid_module = self._load_semantic_hir_source(
            """
            def main() -> int64:
                return 1
            """
        )
        valid_main = self._function(valid_module, "main")
        invalid_module = hir.HirModule(name="bad")
        invalid_function = hir.HirFunction(name="missing_return", body=[])

        with self.assertRaisesRegex(ValueError, "missing_return has no resolved return expressions"):
            semantic_hir_function_return_batch_report(
                {
                    "valid": (valid_module, valid_main),
                    "invalid": (invalid_module, invalid_function),
                },
                adapter=CyHIRAdapter(),
                builtin_classes=_builtin_exception_classes(),
            )

        report = semantic_hir_function_return_batch_report(
            {
                "valid": (valid_module, valid_main),
                "invalid": (invalid_module, invalid_function),
            },
            adapter=CyHIRAdapter(),
            builtin_classes=_builtin_exception_classes(),
            continue_on_error=True,
        )

        self.assertEqual(report.ok_count, 1)
        self.assertEqual(report.failure_count, 1)
        self.assertEqual(report.counts()[DifferentialCategory.SAME], 1)
        self.assertEqual(report.failures[0].label, "invalid")
        self.assertEqual(report.failures[0].error_type, "ValueError")

    def test_report_mode_can_build_batch_from_semantic_hir_module_functions(self):
        module = self._load_semantic_hir_source(
            """
            def helper(x: int64) -> int64:
                return x + 1

            def main() -> int64:
                return helper(4)
            """
        )

        selected = semantic_hir_module_functions(module, names=("helper", "main"))
        self.assertEqual(sorted(selected), ["case.helper", "case.main"])

        report = semantic_hir_module_return_batch_report(
            module,
            adapter=CyHIRAdapter(),
            function_names=("helper", "main"),
            builtin_classes=_builtin_exception_classes(),
        )

        self.assertEqual(report.ok_count, 2)
        self.assertEqual(report.counts()[DifferentialCategory.SAME], 2)
        with self.assertRaisesRegex(ValueError, "missing function\\(s\\): missing"):
            semantic_hir_module_functions(module, names=("missing",))

    def test_report_mode_can_build_batch_from_imported_semantic_hir_modules(self):
        module = self._load_semantic_hir_sources(
            {
                "lib.cy": """
                    def helper(x: int64) -> int64:
                        return x + 1
                """,
                "case.cy": """
                    from lib import helper

                    def main() -> int64:
                        return helper(4)
                """,
            }
        )

        selected = semantic_hir_report_functions(module)
        self.assertEqual(sorted(selected), ["case.main", "lib.helper"])

        report = semantic_hir_report_return_batch_report(
            module,
            adapter=CyHIRAdapter(),
            builtin_classes=_builtin_exception_classes(),
        )

        self.assertEqual(report.ok_count, 2)
        self.assertEqual(report.counts()[DifferentialCategory.SAME], 2)
        self.assertEqual(semantic_hir_report_functions(module, include_imported=False).keys(), {"case.main"})
        with self.assertRaisesRegex(ValueError, "missing function\\(s\\): missing"):
            semantic_hir_report_functions(module, names=("missing",))

    def test_report_mode_incremental_session_reanalyzes_import_dependents_after_module_update(self):
        module = self._load_semantic_hir_sources(
            {
                "lib.cy": """
                    def helper():
                        return 1
                """,
                "case.cy": """
                    from lib import helper

                    def main():
                        return helper()
                """,
            }
        )
        updated = self._load_semantic_hir_sources(
            {
                "lib.cy": """
                    def helper():
                        return "ready"
                """,
                "case.cy": """
                    from lib import helper

                    def main():
                        return helper()
                """,
            }
        )
        adapter = CyHIRAdapter()
        session = semantic_hir_typeflow_incremental_session(
            module,
            adapter=adapter,
            builtin_classes=_builtin_exception_classes(),
        )
        main = self._function(module, "main")
        first = analyze_semantic_hir_function_with_typeflow(
            module,
            main,
            adapter=adapter,
            builtin_classes=_builtin_exception_classes(),
            incremental_session=session,
        )

        updated_lib = next(item for item in semantic_hir_report_modules(updated) if item.name == "lib")
        session.update_module(adapter.adapt_module(updated_lib))
        second = analyze_semantic_hir_function_with_typeflow(
            module,
            main,
            adapter=adapter,
            builtin_classes=_builtin_exception_classes(),
            incremental_session=session,
        )

        self.assertEqual(first.return_type, "int64")
        self.assertEqual(second.return_type, "str")
        self.assertEqual(session.dirty_modules, ())

    def test_report_mode_handles_same_name_namespace_import_calls(self):
        module = self._load_semantic_hir_sources(
            {
                "math.cy": """
                    def add(a: int64, b: int64) -> int64:
                        return a + b
                """,
                "case.cy": """
                    import math

                    def main() -> int64:
                        return math.add(20, 22)
                """,
            }
        )

        report = semantic_hir_report_return_batch_report(
            module,
            adapter=CyHIRAdapter(),
            function_names=("case.main",),
            builtin_classes=_builtin_exception_classes(),
        )

        self.assertEqual(report.ok_count, 1)
        self.assertEqual(report.failure_count, 0)
        self.assertEqual(report.counts()[DifferentialCategory.SAME], 1)

    def test_report_cli_reads_path_lists_and_emits_json(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            files = {
                "lib.cy": """
                    def helper(x: int64) -> int64:
                        return x + 1
                """,
                "app.cy": """
                    from lib import helper

                    def main() -> int64:
                        return helper(4)
                """,
                "second.cy": """
                    def main() -> int64:
                        print("ok")
                        return 1
                """,
            }
            for filename, source in files.items():
                with open(os.path.join(tmpdir, filename), "w") as f:
                    f.write(textwrap.dedent(source).lstrip())
            path_list = os.path.join(tmpdir, "paths.txt")
            with open(path_list, "w") as f:
                f.write("# report roots\n")
                f.write(os.path.join(tmpdir, "app.cy") + "\n")
                f.write(os.path.join(tmpdir, "second.cy") + "\n")

            proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--paths-from",
                    path_list,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(len(payload), 2)
        labels = {entry["label"] for report in payload for entry in report["entries"]}
        self.assertEqual(labels, {"app.main", "lib.helper", "second.main"})
        self.assertTrue(all(report["failure_count"] == 0 for report in payload))

    def test_report_cli_extracts_positive_embedded_python_test_corpus(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            test_path = os.path.join(tmpdir, "test_embedded.py")
            with open(test_path, "w") as f:
                f.write(
                    textwrap.dedent(
                        """
                        import unittest

                        class EmbeddedTests(unittest.TestCase):
                            def test_positive(self):
                                compile_source(\"\"\"
                                    def main() -> int64:
                                        return 40 + 2
                                \"\"\")

                            def test_negative(self):
                                with self.assertRaises(Exception):
                                    compile_source(\"\"\"
                                        def broken(
                                    \"\"\")
                        """
                    ).lstrip()
                )

            proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--python-test-corpus",
                    test_path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["failure_count"], 0)
        self.assertEqual(payload[0]["entries"][0]["category"], "same")
        self.assertTrue(payload[0]["entries"][0]["label"].endswith(".main"))

    def test_report_cli_can_skip_unsafe_embedded_python_tests(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            test_path = os.path.join(tmpdir, "test_embedded.py")
            with open(test_path, "w") as f:
                f.write(
                    textwrap.dedent(
                        """
                        def test_positive():
                            compile_source(\"\"\"
                                def safe_value() -> int64:
                                    return 1
                            \"\"\")

                        def test_returned_callable_unsafe():
                            compile_source(\"\"\"
                                def unsafe_value() -> int64:
                                    return 2
                            \"\"\")
                        """
                    ).lstrip()
                )

            proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--python-test-corpus",
                    test_path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            skipped_proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--python-test-corpus",
                    test_path,
                    "--skip-unsafe-python-tests",
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(skipped_proc.returncode, 0, skipped_proc.stderr)
        payload = json.loads(proc.stdout)
        skipped_payload = json.loads(skipped_proc.stdout)
        labels = {entry["label"] for report in payload for entry in report["entries"]}
        skipped_labels = {entry["label"] for report in skipped_payload for entry in report["entries"]}
        self.assertTrue(any(label.endswith(".unsafe_value") for label in labels))
        self.assertTrue(any(label.endswith(".safe_value") for label in skipped_labels))
        self.assertFalse(any(label.endswith(".unsafe_value") for label in skipped_labels))

    def test_report_cli_extracts_embedded_python_test_corpus_directory(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            corpus_dir = os.path.join(tmpdir, "integration")
            nested_dir = os.path.join(corpus_dir, "nested")
            os.makedirs(nested_dir)
            with open(os.path.join(corpus_dir, "test_first.py"), "w") as f:
                f.write(
                    textwrap.dedent(
                        """
                        def test_first():
                            compile_source(\"\"\"
                                def first() -> int64:
                                    return 1
                            \"\"\")
                        """
                    ).lstrip()
                )
            with open(os.path.join(nested_dir, "test_second.py"), "w") as f:
                f.write(
                    textwrap.dedent(
                        """
                        def test_second():
                            compile_source(\"\"\"
                                def second() -> int64:
                                    return 2
                            \"\"\")
                        """
                    ).lstrip()
                )
            with open(os.path.join(nested_dir, "notes.txt"), "w") as f:
                f.write("not a python corpus file")

            proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--python-test-corpus",
                    corpus_dir,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(len(payload), 2)
        labels = {entry["label"].split(".")[-1] for report in payload for entry in report["entries"]}
        self.assertEqual(labels, {"first", "second"})
        self.assertTrue(all(report["failure_count"] == 0 for report in payload))

    def test_report_cli_accepts_multiple_python_test_corpus_paths_after_one_flag(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            first_path = os.path.join(tmpdir, "test_first.py")
            second_path = os.path.join(tmpdir, "test_second.py")
            with open(first_path, "w") as f:
                f.write(
                    textwrap.dedent(
                        """
                        def test_first():
                            compile_source(\"\"\"
                                def first() -> int64:
                                    return 1
                            \"\"\")
                        """
                    ).lstrip()
                )
            with open(second_path, "w") as f:
                f.write(
                    textwrap.dedent(
                        """
                        def test_second():
                            compile_source(\"\"\"
                                def second() -> int64:
                                    return 2
                            \"\"\")
                        """
                    ).lstrip()
                )

            proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--python-test-corpus",
                    first_path,
                    second_path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(len(payload), 2)
        labels = {entry["label"].split(".")[-1] for report in payload for entry in report["entries"]}
        self.assertEqual(labels, {"first", "second"})
        self.assertTrue(all(report["failure_count"] == 0 for report in payload))

    def test_report_cli_offsets_expanded_python_test_corpus_before_limit(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            corpus_dir = os.path.join(tmpdir, "integration")
            os.makedirs(corpus_dir)
            for name, value in (("first", 1), ("second", 2), ("third", 3)):
                with open(os.path.join(corpus_dir, f"test_{name}.py"), "w") as f:
                    f.write(
                        textwrap.dedent(
                            f"""
                            def test_{name}():
                                compile_source(\"\"\"
                                    def {name}() -> int64:
                                        return {value}
                                \"\"\")
                            """
                        ).lstrip()
                    )

            proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--python-test-corpus",
                    corpus_dir,
                    "--offset",
                    "1",
                    "--limit",
                    "1",
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(len(payload), 1)
        labels = [entry["label"].split(".")[-1] for report in payload for entry in report["entries"]]
        self.assertEqual(labels, ["second"])
        self.assertEqual(payload[0]["failure_count"], 0)

    def test_report_cli_ignores_non_cy_tempfile_writes_in_python_corpus(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            test_path = os.path.join(tmpdir, "test_embedded_with_helpers.py")
            with open(test_path, "w") as f:
                f.write(
                    textwrap.dedent(
                        """
                        import os
                        import tempfile

                        def test_helper_file_write():
                            with tempfile.TemporaryDirectory() as tmpdir:
                                runner_path = os.path.join(tmpdir, "runner.cpp")
                                with open(runner_path, "w") as f:
                                    f.write(
                                        '#include <cstdint>\\n'
                                        'int main() { return 0; }\\n'
                                    )
                            compile_source(\"\"\"
                                def main() -> int64:
                                    return 42
                            \"\"\")
                        """
                    ).lstrip()
                )

            proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--python-test-corpus",
                    test_path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["failure_count"], 0)
        self.assertEqual(payload[0]["entries"][0]["category"], "same")
        self.assertTrue(payload[0]["entries"][0]["label"].endswith(".main"))

    def test_report_cli_extracts_tempfile_compile_file_python_corpus(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            test_path = os.path.join(tmpdir, "test_embedded_file.py")
            with open(test_path, "w") as f:
                f.write(
                    textwrap.dedent(
                        """
                        import os
                        import tempfile
                        import textwrap

                        class EmbeddedFileTests:
                            def test_positive(self):
                                with tempfile.TemporaryDirectory() as tmpdir:
                                    path = os.path.join(tmpdir, "case.cy")
                                    with open(path, "w") as f:
                                        f.write(textwrap.dedent(\"\"\"
                                            from time import time

                                            def main() -> int64:
                                                start: float64 = time()
                                                end: float64 = time()
                                                if end < start:
                                                    return 1
                                                return 0
                                        \"\"\").lstrip())
                                    compile_file(path, search_paths=[tmpdir])
                        """
                    ).lstrip()
                )

            proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--python-test-corpus",
                    test_path,
                    "--function",
                    "main",
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["failure_count"], 0)
        self.assertEqual(payload[0]["entries"][0]["category"], "same")
        self.assertTrue(payload[0]["entries"][0]["label"].endswith(".main"))

    def test_report_cli_materializes_tempfile_companion_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            test_path = os.path.join(tmpdir, "test_embedded_multifile.py")
            with open(test_path, "w") as f:
                f.write(
                    textwrap.dedent(
                        """
                        import os
                        import tempfile
                        import textwrap

                        class EmbeddedMultiFileTests:
                            def test_positive(self):
                                base_source = textwrap.dedent(\"\"\"
                                    def helper(x: int64) -> int64:
                                        return x + 1
                                \"\"\")
                                user_source = textwrap.dedent(\"\"\"
                                    from base import helper

                                    def main() -> int64:
                                        return helper(41)
                                \"\"\")
                                with tempfile.TemporaryDirectory() as tmpdir:
                                    base_path = os.path.join(tmpdir, "base.cy")
                                    user_path = os.path.join(tmpdir, "user.cy")
                                    with open(base_path, "w") as f:
                                        f.write(base_source)
                                    with open(user_path, "w") as f:
                                        f.write(user_source)
                                    load_semantic_hir(user_path, search_paths=[tmpdir], compiled={})
                        """
                    ).lstrip()
                )

            proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--python-test-corpus",
                    test_path,
                    "--function",
                    "main",
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["failure_count"], 0)
        self.assertEqual(payload[0]["entries"][0]["category"], "same")
        self.assertTrue(payload[0]["entries"][0]["label"].endswith(".main"))

    def test_report_cli_does_not_reuse_stale_unresolved_companion_source(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            test_path = os.path.join(tmpdir, "test_embedded_multifile_stale.py")
            with open(test_path, "w") as f:
                f.write(
                    textwrap.dedent(
                        """
                        import os
                        import tempfile
                        import textwrap

                        class EmbeddedMultiFileTests:
                            def test_static_companion(self):
                                dependency_source = textwrap.dedent(\"\"\"
                                    def helper() -> int64:
                                        return 41
                                \"\"\")
                                source = textwrap.dedent(\"\"\"
                                    from dep import helper

                                    def main() -> int64:
                                        return helper() + 1
                                \"\"\")
                                with tempfile.TemporaryDirectory() as tmpdir:
                                    dep_path = os.path.join(tmpdir, "dep.cy")
                                    path = os.path.join(tmpdir, "case.cy")
                                    with open(dep_path, "w") as f:
                                        f.write(dependency_source)
                                    with open(path, "w") as f:
                                        f.write(source)
                                    load_semantic_hir(path, search_paths=[tmpdir], compiled={})

                            def test_unresolved_companion(self):
                                name = "missing"
                                dependency_source = textwrap.dedent(f\"\"\"
                                    def {name}() -> int64:
                                        return 1
                                \"\"\")
                                source = textwrap.dedent(\"\"\"
                                    from dep import missing

                                    def main() -> int64:
                                        return missing()
                                \"\"\")
                                with tempfile.TemporaryDirectory() as tmpdir:
                                    dep_path = os.path.join(tmpdir, "dep.cy")
                                    path = os.path.join(tmpdir, "case.cy")
                                    with open(dep_path, "w") as f:
                                        f.write(dependency_source)
                                    with open(path, "w") as f:
                                        f.write(source)
                                    load_semantic_hir(path, search_paths=[tmpdir], compiled={})
                        """
                    ).lstrip()
                )

            proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--python-test-corpus",
                    test_path,
                    "--function",
                    "main",
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["failure_count"], 0)
        self.assertEqual(payload[0]["entries"][0]["category"], "same")

    def test_report_cli_materializes_dotted_submodule_companion_from_directory_path_var(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            test_path = os.path.join(tmpdir, "test_embedded_dotted_submodule.py")
            with open(test_path, "w") as f:
                f.write(
                    textwrap.dedent(
                        """
                        import os
                        import tempfile
                        import textwrap

                        class EmbeddedDottedSubmoduleTests:
                            def test_positive(self):
                                sub_source = textwrap.dedent(\"\"\"
                                    def value() -> int64:
                                        if __name__ == "utils.string_utils":
                                            return 21
                                        return 0
                                \"\"\")
                                user_source = textwrap.dedent(\"\"\"
                                    from utils.string_utils import value

                                    def main() -> int64:
                                        return value()
                                \"\"\")
                                with tempfile.TemporaryDirectory() as tmpdir:
                                    utils_dir = os.path.join(tmpdir, "utils")
                                    os.makedirs(utils_dir)
                                    sub_path = os.path.join(utils_dir, "string_utils.cy")
                                    user_path = os.path.join(tmpdir, "user.cy")
                                    with open(sub_path, "w") as f:
                                        f.write(sub_source)
                                    with open(user_path, "w") as f:
                                        f.write(user_source)
                                    compile_file(user_path, search_paths=[tmpdir], compiled={})
                        """
                    ).lstrip()
                )

            proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--python-test-corpus",
                    test_path,
                    "--function",
                    "main",
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["failure_count"], 0)
        self.assertEqual(payload[0]["entries"][0]["category"], "same")
        self.assertTrue(payload[0]["entries"][0]["label"].endswith(".main"))

    def test_report_cli_materializes_package_init_companion_from_directory_path_var(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            test_path = os.path.join(tmpdir, "test_embedded_package_init.py")
            with open(test_path, "w") as f:
                f.write(
                    textwrap.dedent(
                        """
                        import os
                        import tempfile
                        import textwrap

                        class EmbeddedPackageInitTests:
                            def test_positive(self):
                                init_source = textwrap.dedent(\"\"\"
                                    def value() -> int64:
                                        if __name__ == "utils":
                                            return 31
                                        return 0
                                \"\"\")
                                user_source = textwrap.dedent(\"\"\"
                                    import utils

                                    def main() -> int64:
                                        return utils.value()
                                \"\"\")
                                with tempfile.TemporaryDirectory() as tmpdir:
                                    utils_dir = os.path.join(tmpdir, "utils")
                                    os.makedirs(utils_dir)
                                    init_path = os.path.join(utils_dir, "__init__.cy")
                                    user_path = os.path.join(tmpdir, "user.cy")
                                    with open(init_path, "w") as f:
                                        f.write(init_source)
                                    with open(user_path, "w") as f:
                                        f.write(user_source)
                                    compile_file(user_path, search_paths=[tmpdir], compiled={})
                        """
                    ).lstrip()
                )

            proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--python-test-corpus",
                    test_path,
                    "--function",
                    "main",
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["failure_count"], 0)
        self.assertEqual(payload[0]["entries"][0]["category"], "same")
        self.assertTrue(payload[0]["entries"][0]["label"].endswith(".main"))

    def test_report_cli_collects_file_load_failures(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            good_path = os.path.join(tmpdir, "good.cy")
            bad_path = os.path.join(tmpdir, "bad.cy")
            with open(good_path, "w") as f:
                f.write("def main() -> int64:\n    return 1\n")
            with open(bad_path, "w") as f:
                f.write("def broken(\n")

            proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    bad_path,
                    good_path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            fail_proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--fail-on-failure",
                    bad_path,
                    good_path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            allowed_proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--fail-on-failure",
                    "--allow-load-failure",
                    bad_path,
                    bad_path,
                    good_path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual([report["failure_count"] for report in payload], [1, 0])
        self.assertEqual(payload[0]["failures"][0]["label"], "<load>")
        self.assertEqual(payload[1]["entries"][0]["label"], "good.main")
        self.assertEqual(fail_proc.returncode, 1)
        self.assertEqual(allowed_proc.returncode, 0, allowed_proc.stderr)
        allowed_payload = json.loads(allowed_proc.stdout)
        self.assertEqual([report["failure_allowed"] for report in allowed_payload], [True, False])

    def test_report_cli_summary_only_json_aggregates_counts_and_problems(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            good_path = os.path.join(tmpdir, "good.cy")
            bad_path = os.path.join(tmpdir, "bad.cy")
            with open(good_path, "w") as f:
                f.write("def main() -> int64:\n    return 1\n")
            with open(bad_path, "w") as f:
                f.write("def broken(\n")

            proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--summary-only",
                    bad_path,
                    good_path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["path_count"], 2)
        self.assertEqual(payload["ok_count"], 1)
        self.assertEqual(payload["failure_count"], 1)
        self.assertEqual(payload["counts"]["same"], 1)
        self.assertEqual(payload["entries"], [])
        self.assertEqual(len(payload["failures"]), 1)
        self.assertEqual(payload["failures"][0]["label"], "<load>")

    def test_report_cli_emits_annotation_suggestions_without_mutating_hir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(
                    textwrap.dedent(
                        """
                        def main() -> int64 | str:
                            x: int64 | str
                            x = 1
                            return x
                        """
                    ).lstrip()
                )

            proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--suggest-annotations",
                    path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            summary_proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--summary-only",
                    "--suggest-annotations",
                    path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            fail_proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--suggest-annotations",
                    "--fail-on-annotation-suggestion",
                    path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        suggestion = payload[0]["annotation_suggestions"][0]
        self.assertEqual(suggestion["label"], "case.main")
        self.assertEqual(suggestion["action"], "write_typeflow_type")
        self.assertEqual(suggestion["current_type"], "variant[int64, str]")
        self.assertEqual(suggestion["typeflow_type"], "int64")
        self.assertTrue(suggestion["should_apply"])
        self.assertEqual(payload[0]["annotation_suggestion_counts"]["write_typeflow_type"], 1)
        self.assertEqual(payload[0]["annotation_suggestion_counts"]["unchanged"], 0)
        self.assertEqual(payload[0]["entries"][0]["current_type"], "variant[int64, str]")

        self.assertEqual(summary_proc.returncode, 0, summary_proc.stderr)
        summary = json.loads(summary_proc.stdout)
        self.assertEqual(len(summary["annotation_suggestions"]), 1)
        self.assertEqual(summary["annotation_suggestions"][0]["action"], "write_typeflow_type")
        self.assertEqual(summary["annotation_suggestions"][0]["path"], path)
        self.assertEqual(summary["annotation_suggestion_counts"]["write_typeflow_type"], 1)
        self.assertEqual(summary["annotation_suggestion_counts"]["unchanged"], 0)

        self.assertEqual(fail_proc.returncode, 1)
        fail_payload = json.loads(fail_proc.stdout)
        self.assertEqual(fail_payload[0]["annotation_suggestion_counts"]["write_typeflow_type"], 1)

    def test_report_cli_validates_annotation_apply_in_memory(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(
                    textwrap.dedent(
                        """
                        def main(flag: bool) -> int64 | str:
                            if flag:
                                return 1
                            return "done"
                        """
                    ).lstrip()
                )

            proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--summary-only",
                    "--suggest-annotations",
                    "--all-return-sites",
                    "--validate-annotation-apply",
                    "--fail-on-annotation-apply-validation",
                    path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        validation = payload["annotation_apply_validation"]
        self.assertTrue(validation["valid_path_count"])
        self.assertEqual(validation["invalid_path_count"], 0)
        self.assertEqual(validation["applied_write_count"], 2)
        self.assertEqual(validation["iteration_count"], 1)
        self.assertEqual(validation["reached_iteration_limit_count"], 0)
        self.assertEqual(validation["before_pending_write_count"], 2)
        self.assertEqual(validation["violation_count"], 0)
        self.assertEqual(validation["pending_write_count"], 0)
        self.assertEqual(validation["counts"]["accepted"], 2)

    def test_report_cli_enforces_selected_annotations_without_mutating_hir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            precise_path = os.path.join(tmpdir, "precise.cy")
            with open(precise_path, "w") as f:
                f.write(
                    textwrap.dedent(
                        """
                        def main() -> int64 | str:
                            x: int64 | str
                            x = 1
                            return x
                        """
                    ).lstrip()
                )
            same_path = os.path.join(tmpdir, "same.cy")
            with open(same_path, "w") as f:
                f.write("def main() -> int64:\n    return 1\n")

            pending_proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--enforce-annotations",
                    precise_path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            same_proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--enforce-annotations",
                    same_path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            summary_proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--summary-only",
                    "--enforce-annotations",
                    precise_path,
                    same_path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(pending_proc.returncode, 1)
        pending_payload = json.loads(pending_proc.stdout)
        enforcement = pending_payload[0]["enforcement"]
        self.assertEqual(enforcement["violation_count"], 1)
        self.assertEqual(enforcement["pending_write_count"], 1)
        self.assertEqual(enforcement["counts"]["pending_write"], 1)
        decision = enforcement["decisions"][0]
        self.assertEqual(decision["label"], "precise.main")
        self.assertEqual(decision["enforcement_status"], "pending_write")
        self.assertEqual(decision["current_type"], "variant[int64, str]")
        self.assertEqual(decision["typeflow_type"], "int64")
        self.assertTrue(decision["is_violation"])
        self.assertTrue(decision["can_apply"])
        self.assertNotIn("annotation_suggestions", pending_payload[0])

        self.assertEqual(same_proc.returncode, 0, same_proc.stderr)
        same_payload = json.loads(same_proc.stdout)
        self.assertEqual(same_payload[0]["enforcement"]["violation_count"], 0)
        self.assertEqual(same_payload[0]["enforcement"]["counts"]["accepted"], 1)
        self.assertEqual(same_payload[0]["enforcement"]["decisions"][0]["enforcement_status"], "accepted")

        self.assertEqual(summary_proc.returncode, 1)
        summary = json.loads(summary_proc.stdout)
        self.assertEqual(summary["enforcement"]["violation_count"], 1)
        self.assertEqual(summary["enforcement"]["counts"]["accepted"], 1)
        self.assertEqual(summary["enforcement"]["counts"]["pending_write"], 1)
        self.assertEqual(len(summary["enforcement"]["decisions"]), 1)
        self.assertEqual(summary["enforcement"]["decisions"][0]["path"], precise_path)

    def test_report_cli_enforces_all_return_sites_when_requested(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(
                    textwrap.dedent(
                        """
                        def main(flag: bool) -> int64 | str:
                            if flag:
                                return 1
                            return "done"
                        """
                    ).lstrip()
                )

            proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--enforce-annotations",
                    "--all-return-sites",
                    path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 1)
        payload = json.loads(proc.stdout)
        enforcement = payload[0]["enforcement"]
        self.assertEqual(enforcement["pending_write_count"], 2)
        self.assertEqual(
            [decision["label"] for decision in enforcement["decisions"]],
            ["case.main#return1", "case.main#return2"],
        )
        self.assertEqual(
            [decision["typeflow_type"] for decision in enforcement["decisions"]],
            ["int64", "str"],
        )

    def test_report_cli_emits_and_gates_lowering_issues(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(
                    textwrap.dedent(
                        """
                        def main() -> ref[int64]:
                            x: int64 = 1
                            return ref(x)
                        """
                    ).lstrip()
                )

            proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--include-lowering-issues",
                    path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            summary_proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--summary-only",
                    "--include-lowering-issues",
                    path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            fail_proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--fail-on-lowering-issue",
                    path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload[0]["entries"][0]["category"], "same")
        self.assertEqual(payload[0]["lowering_issue_count"], 1)
        issue = payload[0]["entries"][0]["lowering_issues"][0]
        self.assertEqual(issue["subject"], "return")
        self.assertIn("value may outlive local reference/capture target(s): x", issue["message"])

        self.assertEqual(summary_proc.returncode, 0, summary_proc.stderr)
        summary = json.loads(summary_proc.stdout)
        self.assertEqual(summary["lowering_issue_count"], 1)
        self.assertEqual(summary["lowering_issues"][0]["label"], "case.main")
        self.assertEqual(summary["lowering_issues"][0]["subject"], "return")

        self.assertEqual(fail_proc.returncode, 1)
        fail_payload = json.loads(fail_proc.stdout)
        self.assertEqual(fail_payload[0]["lowering_issue_count"], 1)

    def test_report_cli_records_per_file_timeout_failures(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write("def main() -> int64:\n    return 1\n")

            proc = subprocess.run(
                [
                    sys.executable,
                    os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                    "--json",
                    "--per-file-timeout",
                    "0",
                    "--fail-on-failure",
                    path,
                ],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

        self.assertEqual(proc.returncode, 1)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload[0]["failure_count"], 1)
        self.assertEqual(payload[0]["failures"][0]["error_type"], "TimeoutError")

    def test_report_cli_timeout_termination_kills_stubborn_worker(self):
        class StubbornProcess:
            def __init__(self):
                self.terminated = False
                self.killed = False
                self.joins = []

            def is_alive(self):
                return not self.killed

            def terminate(self):
                self.terminated = True

            def kill(self):
                self.killed = True

            def join(self, timeout=None):
                self.joins.append(timeout)

        proc = StubbornProcess()
        typeflow_report_cli._terminate_worker_process(proc, grace_seconds=0.01)

        self.assertTrue(proc.terminated)
        self.assertTrue(proc.killed)
        self.assertEqual(proc.joins, [0.01, 0.01])

    def test_report_cli_covers_real_arithmetic_example(self):
        proc = subprocess.run(
            [
                sys.executable,
                os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                "--json",
                "--per-file-timeout",
                "10",
                os.path.join(ROOT, "examples", "arith.cy"),
            ],
            cwd=ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload[0]["failure_count"], 0)
        self.assertEqual(payload[0]["entries"][0]["label"], "arith.main")
        self.assertEqual(payload[0]["entries"][0]["category"], "same")

    def test_report_cli_covers_real_class_and_placement_examples(self):
        proc = subprocess.run(
            [
                sys.executable,
                os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                "--json",
                "--per-file-timeout",
                "10",
                os.path.join(ROOT, "examples", "class.cy"),
                os.path.join(ROOT, "examples", "placement_new.cy"),
            ],
            cwd=ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual([report["failure_count"] for report in payload], [0, 0])
        labels = [report["entries"][0]["label"] for report in payload]
        self.assertEqual(labels, ["class.main", "placement_new.main"])
        self.assertTrue(all(report["entries"][0]["category"] == "same" for report in payload))

    def test_report_cli_covers_real_ref_examples(self):
        proc = subprocess.run(
            [
                sys.executable,
                os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                "--json",
                "--per-file-timeout",
                "10",
                os.path.join(ROOT, "examples", "ref.cy"),
                os.path.join(ROOT, "examples", "ref_model.cy"),
            ],
            cwd=ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual([report["failure_count"] for report in payload], [0, 0])
        labels = {entry["label"] for report in payload for entry in report["entries"]}
        self.assertIn("ref.main", labels)
        self.assertIn("ref_model.main", labels)
        self.assertTrue(all(entry["category"] == "same" for report in payload for entry in report["entries"]))

    def test_report_cli_covers_real_import_cycle_examples(self):
        proc = subprocess.run(
            [
                sys.executable,
                os.path.join(ROOT, "tools", "typeflow_report_semantic_hir.py"),
                "--json",
                "--per-file-timeout",
                "10",
                os.path.join(ROOT, "examples", "overload_model", "import_cycle_a.cy"),
                os.path.join(ROOT, "examples", "overload_model", "import_cycle_b.cy"),
            ],
            cwd=ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual([report["failure_count"] for report in payload], [0, 0])
        labels = {entry["label"] for report in payload for entry in report["entries"]}
        self.assertIn("import_cycle_a.main", labels)
        self.assertIn("import_cycle_b.fb", labels)
        self.assertTrue(all(entry["category"] == "same" for report in payload for entry in report["entries"]))

    def test_differential_hir_adapter_matches_direct_typeflow_for_small_corpus(self):
        adapter = CyHIRAdapter()

        cases = (
            (
                [
                    VarDecl("x"),
                    If(Name("cond"), [Assign("x", Literal(1))], [Assign("x", Literal("s"))]),
                    Return(Name("x")),
                ],
                [
                    hir.HirVarDecl("x"),
                    hir.HirIf(
                        hir.HirNameRef("cond"),
                        [hir.HirAssign(hir.HirNameRef("x"), hir.HirLiteral(1, "int"))],
                        else_body=[hir.HirAssign(hir.HirNameRef("x"), hir.HirLiteral("s", "str"))],
                    ),
                    hir.HirReturn(hir.HirNameRef("x")),
                ],
                TypeEnv().assign("cond", AbstractValue.of_type("bool")),
                (),
                (),
            ),
            (
                [
                    If(
                        IsInstance(Name("x"), "int64"),
                        [Return(BinOp("+", Name("x"), Literal(1)))],
                        [
                            If(
                                IsInstance(Name("x"), "str"),
                                [Return(Call("len", (Name("x"),)))],
                                [Return(UnaryOp("not", Name("x")))],
                            )
                        ],
                    )
                ],
                [
                    hir.HirIf(
                        hir.HirIsinstance(hir.HirNameRef("x"), hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                        [hir.HirReturn(hir.HirBinOp("+", hir.HirNameRef("x"), hir.HirLiteral(1, "int")))],
                        elif_clauses=[
                            (
                                hir.HirIsinstance(hir.HirNameRef("x"), hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
                                [hir.HirReturn(hir.HirCall(hir.HirNameRef("len"), [hir.HirNameRef("x")]))],
                            )
                        ],
                        else_body=[hir.HirReturn(hir.HirUnaryOp("not", hir.HirNameRef("x")))],
                    )
                ],
                TypeEnv().assign(
                    "x",
                    AbstractValue.from_type_set(
                        TypeSet.of("int64", "str", "bool"),
                        storage_type="variant[bool, int64, str]",
                    ),
                    declared_type="variant[bool, int64, str]",
                    storage_type="variant[bool, int64, str]",
                ),
                (),
                (),
            ),
            (
                [Return(Call("choose", (Name("cond"),)))],
                [hir.HirReturn(hir.HirCall(hir.HirNameRef("choose"), [hir.HirNameRef("cond")]))],
                TypeEnv().assign("cond", AbstractValue.of_type("bool")),
                (
                    FunctionDef(
                        name="choose",
                        params=(FunctionParam("cond", "bool"),),
                        body=(If(Name("cond"), [Return(Literal(1))], [Return(Literal("s"))]),),
                    ),
                ),
                (
                    hir.HirFunction(
                        name="choose",
                        params=[hir.HirParam("cond", hir.HirPrimitiveType(hir.PrimitiveKind.BOOL))],
                        body=[
                            hir.HirIf(
                                hir.HirNameRef("cond"),
                                [hir.HirReturn(hir.HirLiteral(1, "int"))],
                                else_body=[hir.HirReturn(hir.HirLiteral("s", "str"))],
                            )
                        ],
                    ),
                ),
            ),
            (
                [
                    VarDecl("xs", ListLiteral((Literal(1), Literal(2)))),
                    VarDecl("rxs", RefOf(Name("xs"), kind="ref")),
                    VarDecl("text", Literal("a,b")),
                    VarDecl("rtext", RefOf(Name("text"), kind="ref")),
                    Return(
                        TupleLiteral(
                            (
                                Call("len", (MethodCall(Name("rxs"), "copy"),)),
                                MethodCall(Name("rxs"), "count", (Literal(2),)),
                                IndexAccess(MethodCall(Name("rtext"), "split", (Literal(","),)), Literal(1)),
                                MethodCall(Name("rtext"), "startswith", (Literal("a"),)),
                            )
                        )
                    ),
                ],
                [
                    hir.HirVarDecl(
                        "xs",
                        initializer=hir.HirListLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral(2, "int")]),
                    ),
                    hir.HirVarDecl("rxs", initializer=hir.HirRefExpr(hir.HirNameRef("xs"))),
                    hir.HirVarDecl("text", initializer=hir.HirLiteral("a,b", "str")),
                    hir.HirVarDecl("rtext", initializer=hir.HirRefExpr(hir.HirNameRef("text"))),
                    hir.HirReturn(
                        hir.HirTupleLiteral(
                            [
                                hir.HirCall(
                                    hir.HirNameRef("len"),
                                    [hir.HirCall(hir.HirAttr(hir.HirNameRef("rxs"), "copy"), [])],
                                ),
                                hir.HirCall(
                                    hir.HirAttr(hir.HirNameRef("rxs"), "count"),
                                    [hir.HirLiteral(2, "int")],
                                ),
                                hir.HirSubscript(
                                    hir.HirCall(
                                        hir.HirAttr(hir.HirNameRef("rtext"), "split"),
                                        [hir.HirLiteral(",", "str")],
                                    ),
                                    hir.HirLiteral(1, "int"),
                                ),
                                hir.HirCall(
                                    hir.HirAttr(hir.HirNameRef("rtext"), "startswith"),
                                    [hir.HirLiteral("a", "str")],
                                ),
                            ]
                        )
                    ),
                ],
                TypeEnv(),
                (),
                (),
            ),
        )

        for direct_body, hir_body, initial_env, direct_functions, hir_functions in cases:
            direct_result = TypeFlowEngine(functions=direct_functions).analyze_cfg(
                direct_body,
                initial_env=initial_env,
            )
            adapted_result = TypeFlowEngine(
                functions=tuple(adapter.adapt_function(function) for function in hir_functions)
            ).analyze_cfg(
                adapter.adapt_module_body(hir_body),
                initial_env=initial_env,
            )
            self.assertEqual(adapted_result.return_type, direct_result.return_type)

    def test_differential_hir_adapter_matches_direct_typeflow_for_lowering_lifetime_diagnostics(self):
        adapter = CyHIRAdapter()
        direct_body = [
            VarDecl("x", Literal(1)),
            Return(RefOf(Name("x"))),
        ]
        hir_body = [
            hir.HirVarDecl("x", initializer=hir.HirLiteral(1, "int")),
            hir.HirReturn(hir.HirRefExpr(hir.HirNameRef("x"))),
        ]
        policy = TypeFlowPolicy(validate_lowering_ready=False)

        direct_result = TypeFlowEngine(policy=policy).analyze_cfg(direct_body)
        adapted_result = TypeFlowEngine(policy=policy).analyze_cfg(adapter.adapt_module_body(hir_body))

        self.assertEqual(adapted_result.return_type, direct_result.return_type)
        self.assertEqual(
            [(issue.subject, issue.message) for issue in adapted_result.lowering_issues()],
            [(issue.subject, issue.message) for issue in direct_result.lowering_issues()],
        )
        self.assertIn(
            ("return", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in adapted_result.lowering_issues()],
        )

    def test_differential_hir_adapter_matches_direct_typeflow_for_resolved_associated_metadata(self):
        adapter = CyHIRAdapter()
        direct_readable = InterfaceDef(
            name="Readable",
            associated_types={"Item": "int64"},
            methods=(
                FunctionDef(
                    name="get",
                    params=(FunctionParam("self", "Readable"),),
                    body=(),
                    return_annotation="Readable.Item",
                ),
            ),
        )
        direct_int_box = ClassDef(
            name="IntBox",
            implements=("Readable",),
            associated_types={"Item": "int64"},
            methods=(
                FunctionDef(
                    name="get",
                    params=(FunctionParam("self", "IntBox"),),
                    return_annotation="int64",
                    body=(Return(Literal(1)),),
                ),
            ),
        )
        direct_body = [
            VarDecl("box", NewObject("IntBox")),
            VarDecl("reader", RefOf(Name("box"), kind="vref"), annotation="vref[Readable]"),
            Return(MethodCall(Name("reader"), "get")),
        ]
        hir_readable = hir.HirProtocol(name="Readable")
        hir_readable.all_associated_types = [
            hir.HirAssociatedTypeDecl("Item", hir.HirPrimitiveType(hir.PrimitiveKind.INT64))
        ]
        hir_readable.all_methods = [
            hir.HirProtocolMethod(
                name="get",
                params=[hir.HirParam("self", hir.HirUnresolvedType("Readable"))],
                return_type=hir.HirAssociatedTypeRef("Readable", "Item"),
            )
        ]
        hir_int_box = hir.HirClass(
            name="IntBox",
            protocol_impls=[hir.HirUnresolvedType("Readable")],
            members=[
                hir.HirFunction(
                    name="get",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("IntBox"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    body=[hir.HirReturn(hir.HirLiteral(1, "int"))],
                )
            ],
        )
        hir_int_box.associated_type_bindings = {
            "Item": hir.HirPrimitiveType(hir.PrimitiveKind.INT64)
        }
        hir_body = [
            hir.HirVarDecl("box", initializer=hir.HirNewExpr(hir.HirUnresolvedType("IntBox"))),
            hir.HirVarDecl(
                "reader",
                hir.HirVrefType(hir.HirUnresolvedType("Readable")),
                initializer=hir.HirVrefExpr(hir.HirUnresolvedType("Readable"), hir.HirNameRef("box")),
            ),
            hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("reader"), "get"), [])),
        ]

        direct_result = TypeFlowEngine(
            classes=(direct_int_box,),
            interfaces=(direct_readable,),
        ).analyze_cfg(direct_body)
        adapted_result = TypeFlowEngine(
            classes=(adapter.adapt_class(hir_int_box),),
            interfaces=(adapter.adapt_protocol(hir_readable),),
        ).analyze_cfg(adapter.adapt_module_body(hir_body))

        self.assertEqual(adapted_result.return_type, direct_result.return_type)

    def test_differential_hir_adapter_matches_direct_typeflow_for_imported_generic_module(self):
        adapter = CyHIRAdapter()
        direct_lib = ModuleDef(
            name="lib",
            functions=(
                FunctionDef(
                    name="identity",
                    params=(FunctionParam("value", "T"),),
                    body=(Return(Name("value")),),
                    return_annotation="T",
                    type_params=("T",),
                ),
                FunctionDef(
                    name="main",
                    params=(),
                    body=(Return(Call("identity", (Literal("ready"),))),),
                    return_annotation="str",
                ),
            ),
        )
        direct_app = ModuleDef(name="app", imports=("lib",))
        hir_lib = hir.HirModule(
            name="lib",
            body=[
                hir.HirFunction(
                    name="identity",
                    generic_params=[hir.HirGenericParam("T")],
                    params=[hir.HirParam("value", hir.HirUnresolvedType("T"))],
                    return_type=hir.HirUnresolvedType("T"),
                    body=[hir.HirReturn(hir.HirNameRef("value"))],
                ),
                hir.HirFunction(
                    name="main",
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                    body=[
                        hir.HirReturn(
                            hir.HirCall(hir.HirNameRef("identity"), [hir.HirLiteral("ready", "str")])
                        )
                    ],
                ),
            ],
        )
        hir_app = hir.HirModule(name="app", body=[hir.HirImport("lib")])

        direct_result = TypeFlowEngine(modules=(direct_lib, direct_app)).analyze_module(
            "app",
            [Return(Call("lib.main", ()))],
        )
        adapted_result = TypeFlowEngine(
            modules=(adapter.adapt_module(hir_lib), adapter.adapt_module(hir_app)),
        ).analyze_module(
            "app",
            adapter.adapt_module_body(
                [hir.HirReturn(hir.HirCall(hir.HirNameRef("lib.main"), []))]
            ),
        )

        self.assertEqual(adapted_result.return_type, direct_result.return_type)

    def test_differential_hir_adapter_matches_direct_typeflow_for_imported_protocol_vref(self):
        adapter = CyHIRAdapter()
        direct_lib = ModuleDef(name="lib")
        direct_app = ModuleDef(name="app", imports=("lib",))
        direct_readable = InterfaceDef(
            name="Readable",
            module="lib",
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "Readable"),),
                    body=(),
                    return_annotation="str",
                ),
            ),
        )
        direct_file = ClassDef(
            name="File",
            module="lib",
            implements=("Readable",),
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "File"),),
                    body=(Return(Literal("ready")),),
                    return_annotation="str",
                ),
            ),
        )
        hir_lib = hir.HirModule(
            name="lib",
            body=[
                hir.HirProtocol(
                    name="Readable",
                    methods=[
                        hir.HirProtocolMethod(
                            name="read",
                            params=[hir.HirParam("self", hir.HirUnresolvedType("Readable"))],
                            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                        )
                    ],
                ),
                hir.HirClass(
                    name="File",
                    protocol_impls=[hir.HirUnresolvedType("Readable")],
                    members=[
                        hir.HirFunction(
                            name="read",
                            params=[hir.HirParam("self", hir.HirUnresolvedType("File"))],
                            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                            body=[hir.HirReturn(hir.HirLiteral("ready", "str"))],
                        )
                    ],
                ),
            ],
        )
        hir_app = hir.HirModule(name="app", body=[hir.HirImport("lib")])

        direct_result = TypeFlowEngine(
            modules=(direct_lib, direct_app),
            classes=(direct_file,),
            interfaces=(direct_readable,),
        ).analyze_module(
            "app",
            [
                VarDecl("file", NewObject("lib.File")),
                VarDecl("reader", RefOf(Name("file"), kind="vref"), annotation="vref[lib.Readable]"),
                Return(MethodCall(Name("reader"), "read")),
            ],
        )
        adapted_result = TypeFlowEngine(
            modules=(adapter.adapt_module(hir_lib), adapter.adapt_module(hir_app)),
            classes=adapter.adapt_classes(hir_lib),
            interfaces=adapter.adapt_protocols(hir_lib),
        ).analyze_module(
            "app",
            adapter.adapt_module_body(
                [
                    hir.HirVarDecl("file", initializer=hir.HirNewExpr(hir.HirUnresolvedType("lib.File"))),
                    hir.HirVarDecl(
                        "reader",
                        hir.HirVrefType(hir.HirUnresolvedType("lib.Readable")),
                        initializer=hir.HirVrefExpr(hir.HirUnresolvedType("lib.Readable"), hir.HirNameRef("file")),
                    ),
                    hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("reader"), "read"), [])),
                ]
            ),
        )

        self.assertEqual(adapted_result.return_type, direct_result.return_type)

    def test_adapts_core_control_flow_into_typeflow_statements(self):
        adapter = CyHIRAdapter()
        body = [
            hir.HirVarDecl("x"),
            hir.HirIf(
                hir.HirNameRef("cond"),
                [hir.HirAssign(hir.HirNameRef("x"), hir.HirLiteral(1, "int"))],
                else_body=[hir.HirAssign(hir.HirNameRef("x"), hir.HirLiteral("s", "str"))],
            ),
            hir.HirReturn(hir.HirNameRef("x")),
        ]

        result = TypeFlowEngine().analyze_cfg(
            adapter.adapt_module_body(body),
            initial_env=TypeEnv().assign("cond", AbstractValue.of_type("bool")),
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_adapts_generic_function_with_nested_container_annotation(self):
        adapter = CyHIRAdapter()
        function = hir.HirFunction(
            name="first",
            generic_params=[hir.HirGenericParam("T")],
            params=[hir.HirParam("items", hir.HirListType(hir.HirUnresolvedType("T")))],
            return_type=hir.HirUnresolvedType("T"),
            body=[
                hir.HirReturn(
                    hir.HirSubscript(
                        hir.HirNameRef("items"),
                        hir.HirLiteral(0, "int"),
                    )
                )
            ],
        )
        statements = [
            hir.HirReturn(
                hir.HirCall(
                    hir.HirNameRef("first"),
                    [hir.HirListLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral(2, "int")])],
                )
            )
        ]

        result = TypeFlowEngine(functions=(adapter.adapt_function(function),)).analyze_cfg(
            adapter.adapt_module_body(statements)
        )

        self.assertEqual(result.return_type, "int64")

    def test_adapts_generic_method(self):
        adapter = CyHIRAdapter()
        box = hir.HirClass(
            name="Box",
            members=[
                hir.HirFunction(
                    name="identity",
                    generic_params=[hir.HirGenericParam("T")],
                    params=[
                        hir.HirParam("self", hir.HirUnresolvedType("Box")),
                        hir.HirParam("value", hir.HirUnresolvedType("T")),
                    ],
                    return_type=hir.HirUnresolvedType("T"),
                    body=[hir.HirReturn(hir.HirNameRef("value"))],
                )
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirCall(
                        hir.HirAttr(hir.HirNewExpr(hir.HirUnresolvedType("Box")), "identity"),
                        [hir.HirLiteral("item", "str")],
                    )
                )
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(box),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_constructor_written_generic_field(self):
        adapter = CyHIRAdapter()
        box = hir.HirClass(
            name="Box",
            generic_params=[hir.HirGenericParam("T")],
            members=[
                hir.HirFunction(
                    name="__init__",
                    params=[
                        hir.HirParam("self"),
                        hir.HirParam("value", hir.HirUnresolvedType("T")),
                    ],
                    body=[
                        hir.HirAssign(
                            hir.HirAttr(hir.HirNameRef("self"), "value"),
                            hir.HirNameRef("value"),
                        )
                    ],
                )
            ],
        )

        adapted = adapter.adapt_class(box)

        self.assertEqual(adapted.fields, (FieldDef("value", "T"),))

    def test_adapts_keyword_function_call(self):
        adapter = CyHIRAdapter()
        function = hir.HirFunction(
            name="pair",
            params=[
                hir.HirParam("left", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                hir.HirParam("right", hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
            ],
            return_type=hir.HirTupleType([
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            ]),
            body=[hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("left"), hir.HirNameRef("right")]))],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirCall(
                        hir.HirNameRef("pair"),
                        [],
                        kwargs={"right": hir.HirLiteral("r", "str"), "left": hir.HirLiteral(1, "int")},
                    )
                )
            ]
        )

        result = TypeFlowEngine(functions=(adapter.adapt_function(function),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_adapts_non_default_primitive_width_annotations(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("u", hir.HirPrimitiveType(hir.PrimitiveKind.UINT8), initializer=hir.HirLiteral(1, "int")),
                hir.HirVarDecl("v", hir.HirPrimitiveType(hir.PrimitiveKind.UINT8), initializer=hir.HirLiteral(2, "int")),
                hir.HirVarDecl("f", hir.HirPrimitiveType(hir.PrimitiveKind.FLOAT32), initializer=hir.HirLiteral(1.5, "float")),
                hir.HirReturn(
                    hir.HirTupleLiteral([
                        hir.HirBinOp("+", hir.HirNameRef("u"), hir.HirNameRef("v")),
                        hir.HirNameRef("f"),
                    ])
                ),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[uint8, float32]")

    def test_adapts_default_function_argument(self):
        adapter = CyHIRAdapter()
        function = hir.HirFunction(
            name="pair",
            params=[
                hir.HirParam("left", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                hir.HirParam(
                    "right",
                    hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                    default=hir.HirLiteral("default", "str"),
                ),
            ],
            return_type=hir.HirTupleType([
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            ]),
            body=[hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("left"), hir.HirNameRef("right")]))],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirCall(
                        hir.HirNameRef("pair"),
                        [hir.HirLiteral(1, "int")],
                    )
                )
            ]
        )

        result = TypeFlowEngine(functions=(adapter.adapt_function(function),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_adapts_nested_function_statement_as_local_callable(self):
        adapter = CyHIRAdapter()
        outer = hir.HirFunction(
            name="outer",
            params=[],
            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
            body=[
                hir.HirVarDecl("base", initializer=hir.HirLiteral(10, "int")),
                hir.HirFunction(
                    name="add",
                    params=[hir.HirParam("x", hir.HirPrimitiveType(hir.PrimitiveKind.INT64))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    body=[
                        hir.HirReturn(
                            hir.HirBinOp("+", hir.HirNameRef("x"), hir.HirNameRef("base"))
                        )
                    ],
                ),
                hir.HirReturn(
                    hir.HirCall(hir.HirNameRef("add"), [hir.HirLiteral(5, "int")])
                ),
            ],
        )

        result = TypeFlowEngine(functions=(adapter.adapt_function(outer),)).analyze_cfg(
            adapter.adapt_module_body([hir.HirReturn(hir.HirCall(hir.HirNameRef("outer"), []))])
        )

        self.assertEqual(result.return_type, "int64")

    def test_adapts_function_typed_variable_call_as_invoke(self):
        adapter = CyHIRAdapter()
        callable_type = hir.HirFuncType(
            params=[hir.HirPrimitiveType(hir.PrimitiveKind.INT64)],
            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
        )
        f_decl = hir.HirVarDecl("f", callable_type)
        callee = hir.HirNameRef("f", resolved_def=f_decl)
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(hir.HirCall(callee, [hir.HirLiteral(1, "int")])),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(
            statements,
            initial_env=TypeEnv().assign(
                "f",
                AbstractValue.of_type("callable[[int64], str]"),
                declared_type="callable[[int64], str]",
                storage_type="callable[[int64], str]",
            ),
        )

        self.assertEqual(result.return_type, "str")

    def test_adapts_function_typed_field_call_as_invoke(self):
        adapter = CyHIRAdapter()
        callable_type = hir.HirFuncType(
            params=[hir.HirPrimitiveType(hir.PrimitiveKind.INT64)],
            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
        )
        box = hir.HirClass(
            name="Box",
            members=[hir.HirVarDecl("cb", callable_type)],
        )
        box_value = hir.HirNewExpr(hir.HirUnresolvedType("Box"))
        callee = hir.HirAttr(box_value, "cb")
        callee.resolved_type = callable_type

        result = TypeFlowEngine(classes=(adapter.adapt_class(box),)).analyze_cfg(
            adapter.adapt_module_body(
                [
                    hir.HirReturn(hir.HirCall(callee, [hir.HirLiteral(1, "int")])),
                ]
            )
        )

        self.assertEqual(result.return_type, "str")

    def test_adapts_nonlocal_declaration(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body([hir.HirNonlocal(["x"])])

        self.assertEqual(statements, [NonlocalDecl(("x",))])

    def test_adapts_ternary_expression(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirTernary(
                        hir.HirNameRef("cond"),
                        hir.HirLiteral(1, "int"),
                        hir.HirLiteral("fallback", "str"),
                    )
                )
            ]
        )

        result = TypeFlowEngine().analyze_cfg(
            statements,
            initial_env=TypeEnv().assign("cond", AbstractValue.of_type("bool")),
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_adapts_tuple_assignment_target(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirAssign(
                    hir.HirTupleLiteral([hir.HirNameRef("left"), hir.HirNameRef("right")]),
                    hir.HirTupleLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral("s", "str")]),
                ),
                hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("left"), hir.HirNameRef("right")])),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_adapts_list_assignment_target_as_destructuring(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirAssign(
                    hir.HirListLiteral([hir.HirNameRef("left"), hir.HirNameRef("right")]),
                    hir.HirTupleLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral("s", "str")]),
                ),
                hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("left"), hir.HirNameRef("right")])),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_adapts_nested_list_and_tuple_assignment_targets(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirAssign(
                    hir.HirListLiteral([
                        hir.HirNameRef("head"),
                        hir.HirTupleLiteral([
                            hir.HirNameRef("middle"),
                            hir.HirListLiteral([hir.HirNameRef("tail"), hir.HirNameRef("flag")]),
                        ]),
                    ]),
                    hir.HirTupleLiteral([
                        hir.HirLiteral(1, "int"),
                        hir.HirTupleLiteral([
                            hir.HirLiteral("s", "str"),
                            hir.HirTupleLiteral([hir.HirLiteral(2, "int"), hir.HirLiteral(True, "bool")]),
                        ]),
                    ]),
                ),
                hir.HirReturn(
                    hir.HirTupleLiteral([
                        hir.HirNameRef("head"),
                        hir.HirNameRef("middle"),
                        hir.HirNameRef("tail"),
                        hir.HirNameRef("flag"),
                    ])
                ),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, str, int64, bool]")

    def test_adapts_call_lvalue_assignment_target_as_ref_assign(self):
        adapter = CyHIRAdapter()
        p_target = hir.HirNameRef("p")
        p_target.resolved_type = hir.HirRefType(
            hir.HirVariantType([
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            ])
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "x",
                    hir.HirVariantType([
                        hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                        hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                    ]),
                    initializer=hir.HirLiteral(1, "int"),
                ),
                hir.HirVarDecl("p", initializer=hir.HirRefExpr(hir.HirNameRef("x"))),
                hir.HirAssign(
                    hir.HirCall(p_target, []),
                    hir.HirLiteral("changed", "str"),
                ),
                hir.HirReturn(hir.HirNameRef("x")),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_call_lvalue_inside_tuple_assignment_target(self):
        adapter = CyHIRAdapter()
        p_target = hir.HirNameRef("p")
        p_target.resolved_type = hir.HirRefType(
            hir.HirVariantType([
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            ])
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "x",
                    hir.HirVariantType([
                        hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                        hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                    ]),
                    initializer=hir.HirLiteral(1, "int"),
                ),
                hir.HirVarDecl("p", initializer=hir.HirRefExpr(hir.HirNameRef("x"))),
                hir.HirAssign(
                    hir.HirTupleLiteral([
                        hir.HirCall(p_target, []),
                        hir.HirNameRef("y"),
                    ]),
                    hir.HirTupleLiteral([
                        hir.HirLiteral("changed", "str"),
                        hir.HirLiteral(2, "int"),
                    ]),
                ),
                hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("x"), hir.HirNameRef("y")])),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[str, int64]")

    def test_adapts_short_circuit_boolop(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirBinOp(
                        "and",
                        hir.HirLiteral(False, "bool"),
                        hir.HirNameRef("missing"),
                    )
                )
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "bool")

    def test_adapts_membership_binop(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirBinOp(
                        "in",
                        hir.HirLiteral(1, "int"),
                        hir.HirListLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral(2, "int")]),
                    )
                )
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "bool")

    def test_adapts_notin_membership_binop(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirBinOp(
                        "notin",
                        hir.HirLiteral(3, "int"),
                        hir.HirTupleLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral(2, "int")]),
                    )
                )
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "bool")
        self.assertIs(result.return_value.const_value, True)

    def test_adapts_static_membership_branch(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirIf(
                    hir.HirBinOp(
                        "in",
                        hir.HirLiteral("b", "str"),
                        hir.HirListLiteral([hir.HirLiteral("a", "str"), hir.HirLiteral("b", "str")]),
                    ),
                    [hir.HirReturn(hir.HirLiteral("known", "str"))],
                    else_body=[hir.HirReturn(hir.HirLiteral(0, "int"))],
                )
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_integer_arithmetic_operator_surface(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "q",
                    initializer=hir.HirBinOp(
                        "//",
                        hir.HirLiteral(17, "int"),
                        hir.HirLiteral(5, "int"),
                    ),
                ),
                hir.HirVarDecl(
                    "r",
                    initializer=hir.HirBinOp(
                        "%",
                        hir.HirLiteral(17, "int"),
                        hir.HirLiteral(5, "int"),
                    ),
                ),
                hir.HirVarDecl(
                    "p",
                    initializer=hir.HirBinOp(
                        "**",
                        hir.HirLiteral(2, "int"),
                        hir.HirLiteral(3, "int"),
                    ),
                ),
                hir.HirReturn(
                    hir.HirTupleLiteral([
                        hir.HirNameRef("q"),
                        hir.HirNameRef("r"),
                        hir.HirNameRef("p"),
                    ])
                ),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, int64, int64]")

    def test_adapts_primitive_operator_dunder_method_calls(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "q",
                    initializer=hir.HirCall(
                        hir.HirAttr(hir.HirLiteral(-17, "int"), "__truncdiv__"),
                        [hir.HirLiteral(5, "int")],
                    ),
                ),
                hir.HirVarDecl(
                    "r",
                    initializer=hir.HirCall(
                        hir.HirAttr(hir.HirLiteral(-17, "int"), "__mod__"),
                        [hir.HirLiteral(5, "int")],
                    ),
                ),
                hir.HirVarDecl(
                    "neg",
                    initializer=hir.HirCall(
                        hir.HirAttr(hir.HirLiteral(5, "int"), "__neg__"),
                        [],
                    ),
                ),
                hir.HirReturn(
                    hir.HirTupleLiteral([
                        hir.HirNameRef("q"),
                        hir.HirNameRef("r"),
                        hir.HirNameRef("neg"),
                    ])
                ),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, int64, int64]")
        self.assertEqual(result.return_value.const_value, (-3, -2, -5))

    def test_adapts_integer_bitwise_operator_surface(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "and_bits",
                    initializer=hir.HirBinOp("&", hir.HirLiteral(6, "int"), hir.HirLiteral(3, "int")),
                ),
                hir.HirVarDecl(
                    "or_bits",
                    initializer=hir.HirBinOp("|", hir.HirLiteral(4, "int"), hir.HirLiteral(1, "int")),
                ),
                hir.HirVarDecl(
                    "xor_bits",
                    initializer=hir.HirBinOp("^", hir.HirLiteral(5, "int"), hir.HirLiteral(2, "int")),
                ),
                hir.HirVarDecl(
                    "left_shift",
                    initializer=hir.HirBinOp("<<", hir.HirLiteral(1, "int"), hir.HirLiteral(3, "int")),
                ),
                hir.HirVarDecl(
                    "right_shift",
                    initializer=hir.HirBinOp(">>", hir.HirLiteral(8, "int"), hir.HirLiteral(1, "int")),
                ),
                hir.HirReturn(
                    hir.HirTupleLiteral([
                        hir.HirNameRef("and_bits"),
                        hir.HirNameRef("or_bits"),
                        hir.HirNameRef("xor_bits"),
                        hir.HirNameRef("left_shift"),
                        hir.HirNameRef("right_shift"),
                    ])
                ),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, int64, int64, int64, int64]")

    def test_adapts_tuple_comparison_operator_surface(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "same",
                    initializer=hir.HirBinOp(
                        "==",
                        hir.HirTupleLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral("a", "str")]),
                        hir.HirTupleLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral("a", "str")]),
                    ),
                ),
                hir.HirVarDecl(
                    "ordered",
                    initializer=hir.HirBinOp(
                        "<",
                        hir.HirTupleLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral("a", "str")]),
                        hir.HirTupleLiteral([hir.HirLiteral(2, "int"), hir.HirLiteral("b", "str")]),
                    ),
                ),
                hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("same"), hir.HirNameRef("ordered")])),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[bool, bool]")

    def test_adapts_class_binary_operator_overload(self):
        adapter = CyHIRAdapter()
        point = hir.HirClass(
            name="Point",
            members=[
                hir.HirFunction(
                    name="__add__",
                    params=[
                        hir.HirParam("self", hir.HirUnresolvedType("Point")),
                        hir.HirParam("other", hir.HirUnresolvedType("Point")),
                    ],
                    return_type=hir.HirUnresolvedType("Point"),
                    body=[hir.HirReturn(hir.HirNewExpr(hir.HirUnresolvedType("Point")))],
                )
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirBinOp(
                        "+",
                        hir.HirNewExpr(hir.HirUnresolvedType("Point")),
                        hir.HirNewExpr(hir.HirUnresolvedType("Point")),
                    )
                )
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(point),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "Point")

    def test_adapts_unary_operator_surface(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "i",
                    initializer=hir.HirUnaryOp("+", hir.HirLiteral(1, "int")),
                ),
                hir.HirVarDecl(
                    "bits",
                    initializer=hir.HirUnaryOp("~", hir.HirLiteral(1, "int")),
                ),
                hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("i"), hir.HirNameRef("bits")])),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, int64]")

    def test_adapts_del_statement(self):
        adapter = CyHIRAdapter()
        box = hir.HirClass(name="Box")
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("box", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Box"))),
                hir.HirVarDecl("p", initializer=hir.HirRefExpr(hir.HirNameRef("box"))),
                hir.HirDel(hir.HirNameRef("p")),
                hir.HirReturn(hir.HirNameRef("p")),
            ]
        )

        with self.assertRaisesRegex(TypeFlowError, "ref variable p has already been deleted"):
            TypeFlowEngine(classes=(adapter.adapt_class(box),)).analyze_cfg(statements)

    def test_adapts_ref_pointer_arithmetic(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("value", initializer=hir.HirLiteral(1, "int")),
                hir.HirVarDecl("p", initializer=hir.HirRefExpr(hir.HirNameRef("value"))),
                hir.HirReturn(hir.HirBinOp("+", hir.HirNameRef("p"), hir.HirLiteral(1, "int"))),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "ref[int64]")

    def test_adapts_ref_to_subscript_lvalue(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "items",
                    initializer=hir.HirListLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral("item", "str")]),
                ),
                hir.HirVarDecl(
                    "p",
                    initializer=hir.HirRefExpr(
                        hir.HirSubscript(hir.HirNameRef("items"), hir.HirLiteral(1, "int"))
                    ),
                ),
                hir.HirReturn(hir.HirCrefLoadExpr(hir.HirNameRef("p"))),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_cref_read_through_arithmetic(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("value", initializer=hir.HirLiteral(1, "int")),
                hir.HirVarDecl("p", initializer=hir.HirCrefExpr(hir.HirNameRef("value"))),
                hir.HirReturn(hir.HirBinOp("+", hir.HirNameRef("p"), hir.HirLiteral(1, "int"))),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_static_tuple_starargs_function_call(self):
        adapter = CyHIRAdapter()
        function = hir.HirFunction(
            name="pair",
            params=[
                hir.HirParam("left", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                hir.HirParam("right", hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
            ],
            return_type=hir.HirTupleType([
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            ]),
            body=[hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("left"), hir.HirNameRef("right")]))],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirCall(
                        hir.HirNameRef("pair"),
                        [hir.HirStarArg(hir.HirTupleLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral("r", "str")]))],
                    )
                )
            ]
        )

        result = TypeFlowEngine(functions=(adapter.adapt_function(function),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_adapts_dynamic_tuple_starargs_function_call(self):
        adapter = CyHIRAdapter()
        function = hir.HirFunction(
            name="pair",
            params=[
                hir.HirParam("left", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                hir.HirParam("right", hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
            ],
            return_type=hir.HirTupleType([
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            ]),
            body=[hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("left"), hir.HirNameRef("right")]))],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "args",
                    initializer=hir.HirTupleLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral("r", "str")]),
                ),
                hir.HirReturn(
                    hir.HirCall(
                        hir.HirNameRef("pair"),
                        [hir.HirStarArg(hir.HirNameRef("args"))],
                    )
                ),
            ]
        )

        result = TypeFlowEngine(functions=(adapter.adapt_function(function),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_adapts_static_dict_kwstar_function_call(self):
        adapter = CyHIRAdapter()
        function = hir.HirFunction(
            name="pair",
            params=[
                hir.HirParam("left", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                hir.HirParam("right", hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
            ],
            return_type=hir.HirTupleType([
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            ]),
            body=[hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("left"), hir.HirNameRef("right")]))],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirCall(
                        hir.HirNameRef("pair"),
                        [],
                        kw_unpack_args=[
                            hir.HirKwStarArg(
                                hir.HirDictLiteral([
                                    (hir.HirLiteral("right", "str"), hir.HirLiteral("r", "str")),
                                    (hir.HirLiteral("left", "str"), hir.HirLiteral(1, "int")),
                                ])
                            )
                        ],
                    )
                )
            ]
        )

        result = TypeFlowEngine(functions=(adapter.adapt_function(function),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_adapts_dynamic_dict_kwstar_function_call(self):
        adapter = CyHIRAdapter()
        function = hir.HirFunction(
            name="pair",
            params=[
                hir.HirParam("left", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                hir.HirParam("right", hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
            ],
            return_type=hir.HirTupleType([
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            ]),
            body=[hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("left"), hir.HirNameRef("right")]))],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "kwargs",
                    initializer=hir.HirDictLiteral([
                        (hir.HirLiteral("right", "str"), hir.HirLiteral("r", "str")),
                        (hir.HirLiteral("left", "str"), hir.HirLiteral(1, "int")),
                    ]),
                ),
                hir.HirReturn(
                    hir.HirCall(
                        hir.HirNameRef("pair"),
                        [],
                        kw_unpack_args=[hir.HirKwStarArg(hir.HirNameRef("kwargs"))],
                    )
                ),
            ]
        )

        result = TypeFlowEngine(functions=(adapter.adapt_function(function),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_adapts_class_fields_methods_and_protocol_surface(self):
        adapter = CyHIRAdapter()
        readable = hir.HirProtocol(
            name="Readable",
            methods=[
                hir.HirProtocolMethod(
                    name="read",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("Readable"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                )
            ],
        )
        file_class = hir.HirClass(
            name="File",
            protocol_impls=[hir.HirUnresolvedType("Readable")],
            members=[
                hir.HirVarDecl("data", hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
                hir.HirFunction(
                    name="read",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("File"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                    body=[hir.HirReturn(hir.HirAttr(hir.HirNameRef("self"), "data"))],
                ),
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("f", initializer=hir.HirNewExpr(hir.HirUnresolvedType("File"))),
                hir.HirAssign(hir.HirAttr(hir.HirNameRef("f"), "data"), hir.HirLiteral("payload", "str")),
                hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("f"), "read"), [])),
            ]
        )

        result = TypeFlowEngine(
            classes=(adapter.adapt_class(file_class),),
            interfaces=(adapter.adapt_protocol(readable),),
        ).analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_new_expr_constructor_arguments(self):
        adapter = CyHIRAdapter()
        box = hir.HirClass(
            name="Box",
            members=[
                hir.HirFunction(
                    name="__init__",
                    params=[
                        hir.HirParam("self", hir.HirUnresolvedType("Box")),
                        hir.HirParam("value", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                    ],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.NONETYPE),
                    body=[hir.HirReturn(hir.HirLiteral(None, "none"))],
                )
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirNewExpr(
                        hir.HirUnresolvedType("Box"),
                        args=[hir.HirLiteral(1, "int")],
                    )
                )
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(box),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "Box")

    def test_adapts_ilist_type_without_collapsing_to_list(self):
        adapter = CyHIRAdapter()

        self.assertEqual(
            adapter.adapt_type(hir.HirIListType(hir.HirPrimitiveType(hir.PrimitiveKind.INT64))),
            "ilist[int64]",
        )

    def test_adapts_nested_type_syntax_with_unknown_child_fallbacks(self):
        adapter = CyHIRAdapter()

        self.assertEqual(adapter.adapt_type(hir.HirListType(None)), "list[unknown]")
        self.assertEqual(adapter.adapt_type(hir.HirDictType(None, hir.HirPrimitiveType(hir.PrimitiveKind.STR))), "dict[unknown, str]")
        self.assertEqual(adapter.adapt_type(hir.HirTupleType([None, hir.HirPrimitiveType(hir.PrimitiveKind.INT64)])), "tuple[unknown, int64]")
        self.assertEqual(adapter.adapt_type(hir.HirVariantType([None, hir.HirPrimitiveType(hir.PrimitiveKind.BOOL)])), "variant[unknown, bool]")
        self.assertEqual(adapter.adapt_type(hir.HirUnionType([None, hir.HirPrimitiveType(hir.PrimitiveKind.STR)])), "unknown | str")

    def test_adapts_callable_type_object_and_generic_type_syntax(self):
        adapter = CyHIRAdapter()

        self.assertEqual(
            adapter.adapt_type(
                hir.HirFuncType(
                    params=[
                        hir.HirConstType(hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
                        None,
                    ],
                    return_type=None,
                )
            ),
            "callable[[str, unknown], NoneType]",
        )
        self.assertEqual(
            adapter.adapt_type(hir.HirTypeObjectType(hir.HirGenericClassType("Box", [None]))),
            "type[Box[unknown]]",
        )
        self.assertEqual(
            adapter.adapt_type(
                hir.HirConstrainedProtocolType(
                    "Readable",
                    associated_types={
                        "Key": None,
                        "Item": hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    },
                )
            ),
            "Readable[Item=int64, Key=unknown]",
        )

    def test_adapts_constrained_protocol_associated_type_binding(self):
        adapter = CyHIRAdapter()
        readable = hir.HirProtocol(
            name="Readable",
            associated_types=[hir.HirAssociatedTypeDecl("Item")],
            methods=[
                hir.HirProtocolMethod(
                    name="get",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("Readable"))],
                    return_type=hir.HirAssociatedTypeRef("Readable", "Item"),
                )
            ],
        )
        int_box = hir.HirClass(
            name="IntBox",
            protocol_impls=[hir.HirUnresolvedType("Readable")],
            members=[
                hir.HirAssociatedTypeDecl("Item", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                hir.HirFunction(
                    name="get",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("IntBox"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    body=[hir.HirReturn(hir.HirLiteral(1, "int"))],
                ),
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "reader",
                    hir.HirConstrainedProtocolType(
                        "Readable",
                        associated_types={"Item": hir.HirPrimitiveType(hir.PrimitiveKind.INT64)},
                    ),
                    initializer=hir.HirNewExpr(hir.HirUnresolvedType("IntBox")),
                ),
                hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("reader"), "get"), [])),
            ]
        )

        result = TypeFlowEngine(
            classes=(adapter.adapt_class(int_box),),
            interfaces=(adapter.adapt_protocol(readable),),
        ).analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapter_qualifies_bare_protocol_associated_type_return(self):
        adapter = CyHIRAdapter()
        readable = hir.HirProtocol(
            name="Readable",
            associated_types=[hir.HirAssociatedTypeDecl("Item")],
            methods=[
                hir.HirProtocolMethod(
                    name="get",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("Readable"))],
                    return_type=hir.HirUnresolvedType("Item"),
                )
            ],
        )
        int_box = hir.HirClass(
            name="IntBox",
            protocol_impls=[
                hir.HirConstrainedProtocolType(
                    "Readable",
                    associated_types={"Item": hir.HirPrimitiveType(hir.PrimitiveKind.INT64)},
                )
            ],
            members=[
                hir.HirFunction(
                    name="get",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("IntBox"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    body=[hir.HirReturn(hir.HirLiteral(1, "int"))],
                )
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("box", initializer=hir.HirNewExpr(hir.HirUnresolvedType("IntBox"))),
                hir.HirVarDecl(
                    "reader",
                    hir.HirVrefType(
                        hir.HirConstrainedProtocolType(
                            "Readable",
                            associated_types={"Item": hir.HirPrimitiveType(hir.PrimitiveKind.INT64)},
                        )
                    ),
                    initializer=hir.HirVrefExpr(
                        hir.HirConstrainedProtocolType(
                            "Readable",
                            associated_types={"Item": hir.HirPrimitiveType(hir.PrimitiveKind.INT64)},
                        ),
                        hir.HirNameRef("box"),
                    ),
                ),
                hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("reader"), "get"), [])),
            ]
        )

        result = TypeFlowEngine(
            classes=(adapter.adapt_class(int_box),),
            interfaces=(adapter.adapt_protocol(readable),),
        ).analyze_cfg(statements)

        self.assertEqual(adapter.adapt_protocol(readable).methods[0].return_annotation, "Readable.Item")
        self.assertEqual(result.return_type, "int64")

    def test_adapter_qualifies_bare_soft_interface_associated_type_return(self):
        adapter = CyHIRAdapter()
        get = hir.HirFunction(
            name="get",
            params=[hir.HirParam("self", hir.HirUnresolvedType("Readable"))],
            return_type=hir.HirUnresolvedType("Item"),
            body=[],
            is_interface_abi=True,
            is_ellipsis_body=True,
        )
        readable = hir.HirClass(
            name="Readable",
            members=[hir.HirAssociatedTypeDecl("Item"), get],
        )
        int_box = hir.HirClass(
            name="IntBox",
            base_types=[
                hir.HirConstrainedProtocolType(
                    "Readable",
                    associated_types={"Item": hir.HirPrimitiveType(hir.PrimitiveKind.INT64)},
                )
            ],
            members=[
                hir.HirFunction(
                    name="get",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("IntBox"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    body=[hir.HirReturn(hir.HirLiteral(1, "int"))],
                )
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("box", initializer=hir.HirNewExpr(hir.HirUnresolvedType("IntBox"))),
                hir.HirVarDecl(
                    "reader",
                    hir.HirVrefType(
                        hir.HirConstrainedProtocolType(
                            "Readable",
                            associated_types={"Item": hir.HirPrimitiveType(hir.PrimitiveKind.INT64)},
                        )
                    ),
                    initializer=hir.HirVrefExpr(
                        hir.HirConstrainedProtocolType(
                            "Readable",
                            associated_types={"Item": hir.HirPrimitiveType(hir.PrimitiveKind.INT64)},
                        ),
                        hir.HirNameRef("box"),
                    ),
                ),
                hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("reader"), "get"), [])),
            ]
        )

        adapted_readable = adapter.adapt_class(readable)
        result = TypeFlowEngine(
            classes=(adapted_readable, adapter.adapt_class(int_box)),
        ).analyze_cfg(statements)

        self.assertEqual(adapted_readable.associated_types, {"Item": None})
        self.assertEqual(adapted_readable.methods[0].return_annotation, "Item")
        self.assertEqual(result.return_type, "int64")

    def test_adapter_uses_resolved_protocol_associated_surface_metadata(self):
        adapter = CyHIRAdapter()
        readable = hir.HirProtocol(name="Readable")
        readable.all_associated_types = [
            hir.HirAssociatedTypeDecl("Item", hir.HirPrimitiveType(hir.PrimitiveKind.INT64))
        ]
        readable.all_methods = [
            hir.HirProtocolMethod(
                name="get",
                params=[hir.HirParam("self", hir.HirUnresolvedType("Readable"))],
                return_type=hir.HirAssociatedTypeRef("Readable", "Item"),
            )
        ]
        int_box = hir.HirClass(
            name="IntBox",
            protocol_impls=[hir.HirUnresolvedType("Readable")],
            members=[
                hir.HirFunction(
                    name="get",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("IntBox"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    body=[hir.HirReturn(hir.HirLiteral(1, "int"))],
                ),
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("box", initializer=hir.HirNewExpr(hir.HirUnresolvedType("IntBox"))),
                hir.HirVarDecl(
                    "reader",
                    hir.HirVrefType(hir.HirUnresolvedType("Readable")),
                    initializer=hir.HirVrefExpr(hir.HirUnresolvedType("Readable"), hir.HirNameRef("box")),
                ),
                hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("reader"), "get"), [])),
            ]
        )

        result = TypeFlowEngine(
            classes=(adapter.adapt_class(int_box),),
            interfaces=(adapter.adapt_protocol(readable),),
        ).analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapter_uses_resolved_class_associated_type_bindings_metadata(self):
        adapter = CyHIRAdapter()
        readable = hir.HirProtocol(
            name="Readable",
            associated_types=[hir.HirAssociatedTypeDecl("Item")],
            methods=[
                hir.HirProtocolMethod(
                    name="get",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("Readable"))],
                    return_type=hir.HirAssociatedTypeRef("Readable", "Item"),
                )
            ],
        )
        int_box = hir.HirClass(
            name="IntBox",
            protocol_impls=[hir.HirUnresolvedType("Readable")],
            members=[
                hir.HirFunction(
                    name="get",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("IntBox"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    body=[hir.HirReturn(hir.HirLiteral(1, "int"))],
                ),
            ],
        )
        int_box.associated_type_bindings = {
            "Item": hir.HirPrimitiveType(hir.PrimitiveKind.INT64)
        }
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "reader",
                    hir.HirConstrainedProtocolType(
                        "Readable",
                        associated_types={"Item": hir.HirPrimitiveType(hir.PrimitiveKind.INT64)},
                    ),
                    initializer=hir.HirNewExpr(hir.HirUnresolvedType("IntBox")),
                ),
                hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("reader"), "get"), [])),
            ]
        )

        result = TypeFlowEngine(
            classes=(adapter.adapt_class(int_box),),
            interfaces=(adapter.adapt_protocol(readable),),
        ).analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_module_functions_imports_and_globals(self):
        adapter = CyHIRAdapter()
        module = hir.HirModule(
            name="app",
            body=[
                hir.HirImport("lib"),
                hir.HirFunction(
                    name="answer",
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    body=[hir.HirReturn(hir.HirLiteral(42, "int"))],
                ),
                hir.HirVarDecl("global_value", initializer=hir.HirLiteral(1, "int")),
            ],
        )

        adapted = adapter.adapt_module(module)

        self.assertEqual(adapted.name, "app")
        self.assertEqual(adapted.imports, ("lib",))
        self.assertEqual(adapted.functions[0].name, "answer")
        self.assertEqual(adapted.functions[0].module, "app")
        self.assertEqual(adapted.globals[0].name, "global_value")

    def test_adapts_ellipsis_function_body_as_external_summary(self):
        adapter = CyHIRAdapter()
        external = hir.HirFunction(
            name="describe",
            params=[hir.HirParam("value", hir.HirPrimitiveType(hir.PrimitiveKind.INT64))],
            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            body=[],
            is_ellipsis_body=True,
        )
        adapted = adapter.adapt_function(external)

        self.assertTrue(adapted.external)

        result = TypeFlowEngine(functions=(adapted,)).analyze_cfg(
            adapter.adapt_module_body(
                [hir.HirReturn(hir.HirCall(hir.HirNameRef("describe"), [hir.HirLiteral(1, "int")]))]
            )
        )

        self.assertEqual(result.return_type, "str")

    def test_adapts_resolved_import_symbols_from_semantic_hir(self):
        adapter = CyHIRAdapter()
        lib_module = hir.HirModule(
            name="lib",
            body=[
                hir.HirClass(
                    name="Box",
                    members=[
                        hir.HirFunction(
                            name="read",
                            params=[hir.HirParam("self", hir.HirUnresolvedType("Box"))],
                            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                            body=[hir.HirReturn(hir.HirLiteral("ready", "str"))],
                        )
                    ],
                )
            ],
        )
        app_module = hir.HirModule(
            name="app",
            body=[hir.HirResolvedImport("B", lib_module, "Box")],
        )
        adapted_app = adapter.adapt_module(app_module)

        self.assertEqual(adapted_app.imports, ("lib",))
        self.assertEqual(adapted_app.import_symbols, {"B": "lib.Box"})

        result = TypeFlowEngine(
            modules=(adapter.adapt_module(lib_module), adapted_app),
            classes=adapter.adapt_classes(lib_module),
        ).analyze_module(
            "app",
            adapter.adapt_module_body(
                [
                    hir.HirVarDecl("box", initializer=hir.HirNewExpr(hir.HirUnresolvedType("B"))),
                    hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("box"), "read"), [])),
                ]
            ),
        )

        self.assertEqual(result.return_type, "str")

    def test_adapted_module_class_methods_use_module_global_environment(self):
        adapter = CyHIRAdapter()
        module = hir.HirModule(
            name="app",
            body=[
                hir.HirVarDecl("seed", hir.HirPrimitiveType(hir.PrimitiveKind.STR), initializer=hir.HirLiteral("ready", "str")),
                hir.HirClass(
                    name="Reader",
                    members=[
                        hir.HirFunction(
                            name="read",
                            params=[hir.HirParam("self", hir.HirUnresolvedType("Reader"))],
                            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                            body=[hir.HirReturn(hir.HirNameRef("seed"))],
                        )
                    ],
                ),
            ],
        )

        adapted_module = adapter.adapt_module(module)
        adapted_classes = adapter.adapt_classes(module)

        self.assertEqual(adapted_classes[0].module, "app")
        self.assertEqual(adapted_classes[0].methods[0].module, "app")

        result = TypeFlowEngine(modules=(adapted_module,), classes=adapted_classes).analyze_module(
            "app",
            adapter.adapt_module_body(
                [
                    hir.HirVarDecl("reader", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Reader"))),
                    hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("reader"), "read"), [])),
                ]
            ),
        )

        self.assertEqual(result.return_type, "str")

    def test_adapted_imported_module_class_can_be_constructed_by_qualified_name(self):
        adapter = CyHIRAdapter()
        lib_module = hir.HirModule(
            name="lib",
            body=[
                hir.HirClass(
                    name="Box",
                    members=[
                        hir.HirFunction(
                            name="read",
                            params=[hir.HirParam("self", hir.HirUnresolvedType("Box"))],
                            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                            body=[hir.HirReturn(hir.HirLiteral("ready", "str"))],
                        )
                    ],
                )
            ],
        )
        app_module = hir.HirModule(name="app", body=[hir.HirImport("lib")])

        result = TypeFlowEngine(
            modules=(adapter.adapt_module(lib_module), adapter.adapt_module(app_module)),
            classes=adapter.adapt_classes(lib_module),
        ).analyze_module(
            "app",
            adapter.adapt_module_body(
                [
                    hir.HirVarDecl("box", initializer=hir.HirNewExpr(hir.HirUnresolvedType("lib.Box"))),
                    hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("box"), "read"), [])),
                ]
            ),
        )

        self.assertEqual(result.return_type, "str")

    def test_adapted_namespace_import_alias_qualifies_module_members(self):
        adapter = CyHIRAdapter()
        lib_module = hir.HirModule(
            name="lib",
            body=[
                hir.HirClass(
                    name="Box",
                    members=[
                        hir.HirFunction(
                            name="read",
                            params=[hir.HirParam("self", hir.HirUnresolvedType("Box"))],
                            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                            body=[hir.HirReturn(hir.HirLiteral("ready", "str"))],
                        )
                    ],
                )
            ],
        )
        app_module = hir.HirModule(
            name="app",
            body=[hir.HirImport("lib", names=[("lib", "L")], is_namespace_import=True)],
        )

        result = TypeFlowEngine(
            modules=(adapter.adapt_module(lib_module), adapter.adapt_module(app_module)),
            classes=adapter.adapt_classes(lib_module),
        ).analyze_module(
            "app",
            adapter.adapt_module_body(
                [
                    hir.HirVarDecl("box", initializer=hir.HirNewExpr(hir.HirUnresolvedType("L.Box"))),
                    hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("box"), "read"), [])),
                ]
            ),
        )

        self.assertEqual(result.return_type, "str")

    def test_adapted_from_import_alias_qualifies_imported_symbol(self):
        adapter = CyHIRAdapter()
        lib_module = hir.HirModule(
            name="lib",
            body=[
                hir.HirClass(
                    name="Box",
                    members=[
                        hir.HirFunction(
                            name="read",
                            params=[hir.HirParam("self", hir.HirUnresolvedType("Box"))],
                            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                            body=[hir.HirReturn(hir.HirLiteral("ready", "str"))],
                        )
                    ],
                )
            ],
        )
        app_module = hir.HirModule(
            name="app",
            body=[hir.HirImport("lib", names=[("Box", "B")])],
        )

        result = TypeFlowEngine(
            modules=(adapter.adapt_module(lib_module), adapter.adapt_module(app_module)),
            classes=adapter.adapt_classes(lib_module),
        ).analyze_module(
            "app",
            adapter.adapt_module_body(
                [
                    hir.HirVarDecl("box", initializer=hir.HirNewExpr(hir.HirUnresolvedType("B"))),
                    hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("box"), "read"), [])),
                ]
            ),
        )

        self.assertEqual(result.return_type, "str")

    def test_adapted_wildcard_import_qualifies_imported_symbol(self):
        adapter = CyHIRAdapter()
        lib_module = hir.HirModule(
            name="lib",
            body=[
                hir.HirClass(
                    name="Box",
                    members=[
                        hir.HirFunction(
                            name="read",
                            params=[hir.HirParam("self", hir.HirUnresolvedType("Box"))],
                            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                            body=[hir.HirReturn(hir.HirLiteral("ready", "str"))],
                        )
                    ],
                )
            ],
        )
        app_module = hir.HirModule(
            name="app",
            body=[hir.HirImport("lib", is_wildcard=True)],
        )

        result = TypeFlowEngine(
            modules=(adapter.adapt_module(lib_module), adapter.adapt_module(app_module)),
            classes=adapter.adapt_classes(lib_module),
        ).analyze_module(
            "app",
            adapter.adapt_module_body(
                [
                    hir.HirVarDecl("box", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Box"))),
                    hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("box"), "read"), [])),
                ]
            ),
        )

        self.assertEqual(result.return_type, "str")

    def test_adapted_imported_module_function_body_resolves_sibling_generic_call(self):
        adapter = CyHIRAdapter()
        lib_module = hir.HirModule(
            name="lib",
            body=[
                hir.HirFunction(
                    name="identity",
                    generic_params=[hir.HirGenericParam("T")],
                    params=[hir.HirParam("value", hir.HirUnresolvedType("T"))],
                    return_type=hir.HirUnresolvedType("T"),
                    body=[hir.HirReturn(hir.HirNameRef("value"))],
                ),
                hir.HirFunction(
                    name="main",
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                    body=[
                        hir.HirReturn(
                            hir.HirCall(hir.HirNameRef("identity"), [hir.HirLiteral("ready", "str")])
                        )
                    ],
                ),
            ],
        )
        app_module = hir.HirModule(name="app", body=[hir.HirImport("lib")])

        result = TypeFlowEngine(
            modules=(adapter.adapt_module(lib_module), adapter.adapt_module(app_module)),
        ).analyze_module(
            "app",
            adapter.adapt_module_body(
                [hir.HirReturn(hir.HirCall(hir.HirNameRef("lib.main"), []))]
            ),
        )

        self.assertEqual(result.return_type, "str")

    def test_adapted_imported_module_type_alias_is_available_to_function_body(self):
        adapter = CyHIRAdapter()
        lib_module = hir.HirModule(
            name="lib",
            body=[
                hir.HirTypeAlias("Text", hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
                hir.HirFunction(
                    name="make",
                    return_type=hir.HirUnresolvedType("Text"),
                    body=[
                        hir.HirVarDecl(
                            "value",
                            hir.HirUnresolvedType("Text"),
                            initializer=hir.HirLiteral("ready", "str"),
                        ),
                        hir.HirReturn(hir.HirNameRef("value")),
                    ],
                ),
            ],
        )
        app_module = hir.HirModule(name="app", body=[hir.HirImport("lib")])

        result = TypeFlowEngine(
            modules=(adapter.adapt_module(lib_module), adapter.adapt_module(app_module)),
        ).analyze_module(
            "app",
            adapter.adapt_module_body(
                [hir.HirReturn(hir.HirCall(hir.HirNameRef("lib.make"), []))]
            ),
        )

        self.assertEqual(result.return_type, "str")

    def test_adapted_imported_module_protocol_can_be_used_by_qualified_vref(self):
        adapter = CyHIRAdapter()
        lib_module = hir.HirModule(
            name="lib",
            body=[
                hir.HirProtocol(
                    name="Readable",
                    methods=[
                        hir.HirProtocolMethod(
                            name="read",
                            params=[hir.HirParam("self", hir.HirUnresolvedType("Readable"))],
                            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                        )
                    ],
                ),
                hir.HirClass(
                    name="File",
                    protocol_impls=[hir.HirUnresolvedType("Readable")],
                    members=[
                        hir.HirFunction(
                            name="read",
                            params=[hir.HirParam("self", hir.HirUnresolvedType("File"))],
                            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                            body=[hir.HirReturn(hir.HirLiteral("ready", "str"))],
                        )
                    ],
                ),
            ],
        )
        app_module = hir.HirModule(name="app", body=[hir.HirImport("lib")])

        result = TypeFlowEngine(
            modules=(adapter.adapt_module(lib_module), adapter.adapt_module(app_module)),
            classes=adapter.adapt_classes(lib_module),
            interfaces=adapter.adapt_protocols(lib_module),
        ).analyze_module(
            "app",
            adapter.adapt_module_body(
                [
                    hir.HirVarDecl("file", initializer=hir.HirNewExpr(hir.HirUnresolvedType("lib.File"))),
                    hir.HirVarDecl(
                        "reader",
                        hir.HirVrefType(hir.HirUnresolvedType("lib.Readable")),
                        initializer=hir.HirVrefExpr(hir.HirUnresolvedType("lib.Readable"), hir.HirNameRef("file")),
                    ),
                    hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("reader"), "read"), [])),
                ]
            ),
        )

        self.assertEqual(result.return_type, "str")

    def test_adapted_imported_module_protocol_substitutes_qualified_associated_type_ref(self):
        adapter = CyHIRAdapter()
        lib_module = hir.HirModule(
            name="lib",
            body=[
                hir.HirProtocol(
                    name="Readable",
                    associated_types=[hir.HirAssociatedTypeDecl("Item")],
                    methods=[
                        hir.HirProtocolMethod(
                            name="get",
                            params=[hir.HirParam("self", hir.HirUnresolvedType("lib.Readable"))],
                            return_type=hir.HirAssociatedTypeRef("lib.Readable", "Item"),
                        )
                    ],
                ),
                hir.HirClass(
                    name="IntBox",
                    protocol_impls=[
                        hir.HirConstrainedProtocolType(
                            "Readable",
                            associated_types={"Item": hir.HirPrimitiveType(hir.PrimitiveKind.INT64)},
                        )
                    ],
                    members=[
                        hir.HirFunction(
                            name="get",
                            params=[hir.HirParam("self", hir.HirUnresolvedType("IntBox"))],
                            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                            body=[hir.HirReturn(hir.HirLiteral(1, "int"))],
                        )
                    ],
                ),
            ],
        )
        app_module = hir.HirModule(name="app", body=[hir.HirImport("lib")])

        result = TypeFlowEngine(
            modules=(adapter.adapt_module(lib_module), adapter.adapt_module(app_module)),
            classes=adapter.adapt_classes(lib_module),
            interfaces=adapter.adapt_protocols(lib_module),
        ).analyze_module(
            "app",
            adapter.adapt_module_body(
                [
                    hir.HirVarDecl("box", initializer=hir.HirNewExpr(hir.HirUnresolvedType("lib.IntBox"))),
                    hir.HirVarDecl(
                        "reader",
                        hir.HirVrefType(
                            hir.HirConstrainedProtocolType(
                                "lib.Readable",
                                associated_types={"Item": hir.HirPrimitiveType(hir.PrimitiveKind.INT64)},
                            )
                        ),
                        initializer=hir.HirVrefExpr(
                            hir.HirConstrainedProtocolType(
                                "lib.Readable",
                                associated_types={"Item": hir.HirPrimitiveType(hir.PrimitiveKind.INT64)},
                            ),
                            hir.HirNameRef("box"),
                        ),
                    ),
                    hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("reader"), "get"), [])),
                ]
            ),
        )

        self.assertEqual(result.return_type, "int64")

    def test_adapted_imported_module_protocol_inherits_default_associated_type(self):
        adapter = CyHIRAdapter()
        lib_module = hir.HirModule(
            name="lib",
            body=[
                hir.HirProtocol(
                    name="BaseReadable",
                    associated_types=[
                        hir.HirAssociatedTypeDecl("Item", hir.HirPrimitiveType(hir.PrimitiveKind.INT64))
                    ],
                    methods=[
                        hir.HirProtocolMethod(
                            name="get",
                            params=[hir.HirParam("self", hir.HirUnresolvedType("lib.BaseReadable"))],
                            return_type=hir.HirAssociatedTypeRef("lib.BaseReadable", "Item"),
                        )
                    ],
                ),
                hir.HirProtocol(
                    name="Readable",
                    base_types=[hir.HirUnresolvedType("BaseReadable")],
                ),
                hir.HirClass(
                    name="IntBox",
                    protocol_impls=[hir.HirUnresolvedType("Readable")],
                    members=[
                        hir.HirFunction(
                            name="get",
                            params=[hir.HirParam("self", hir.HirUnresolvedType("IntBox"))],
                            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                            body=[hir.HirReturn(hir.HirLiteral(1, "int"))],
                        )
                    ],
                ),
            ],
        )
        app_module = hir.HirModule(name="app", body=[hir.HirImport("lib")])

        result = TypeFlowEngine(
            modules=(adapter.adapt_module(lib_module), adapter.adapt_module(app_module)),
            classes=adapter.adapt_classes(lib_module),
            interfaces=adapter.adapt_protocols(lib_module),
        ).analyze_module(
            "app",
            adapter.adapt_module_body(
                [
                    hir.HirVarDecl("box", initializer=hir.HirNewExpr(hir.HirUnresolvedType("lib.IntBox"))),
                    hir.HirVarDecl(
                        "reader",
                        hir.HirVrefType(hir.HirUnresolvedType("lib.Readable")),
                        initializer=hir.HirVrefExpr(hir.HirUnresolvedType("lib.Readable"), hir.HirNameRef("box")),
                    ),
                    hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("reader"), "get"), [])),
                ]
            ),
        )

        self.assertEqual(result.return_type, "int64")

    def test_adapts_global_declaration(self):
        adapter = CyHIRAdapter()
        module = hir.HirModule(
            name="app",
            body=[
                hir.HirVarDecl(
                    "counter",
                    hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    initializer=hir.HirLiteral(0, "int"),
                ),
                hir.HirFunction(
                    name="bump",
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    body=[
                        hir.HirGlobal(["counter"]),
                        hir.HirAssign(hir.HirNameRef("counter"), hir.HirLiteral(1, "int")),
                        hir.HirReturn(hir.HirNameRef("counter")),
                    ],
                ),
            ],
        )
        adapted = adapter.adapt_module(module)

        result = TypeFlowEngine(modules=(adapted,)).analyze_module(
            "app",
            adapter.adapt_module_body([hir.HirReturn(hir.HirCall(hir.HirNameRef("app.bump"), []))]),
        )

        self.assertEqual(result.return_type, "int64")

    def test_adapts_protocol_inheritance_with_associated_default(self):
        adapter = CyHIRAdapter()
        base = hir.HirProtocol(
            name="BaseReadable",
            associated_types=[hir.HirAssociatedTypeDecl("Item", hir.HirPrimitiveType(hir.PrimitiveKind.INT64))],
            methods=[
                hir.HirProtocolMethod(
                    name="get",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("BaseReadable"))],
                    return_type=hir.HirAssociatedTypeRef("BaseReadable", "Item"),
                )
            ],
        )
        readable = hir.HirProtocol(
            name="Readable",
            base_types=[hir.HirUnresolvedType("BaseReadable")],
        )
        int_box = hir.HirClass(
            name="IntBox",
            protocol_impls=[hir.HirUnresolvedType("Readable")],
            members=[
                hir.HirFunction(
                    name="get",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("IntBox"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    body=[hir.HirReturn(hir.HirLiteral(1, "int"))],
                ),
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "reader",
                    hir.HirConstrainedProtocolType(
                        "BaseReadable",
                        associated_types={"Item": hir.HirPrimitiveType(hir.PrimitiveKind.INT64)},
                    ),
                    initializer=hir.HirNewExpr(hir.HirUnresolvedType("IntBox")),
                ),
                hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("reader"), "get"), [])),
            ]
        )

        result = TypeFlowEngine(
            classes=(adapter.adapt_class(int_box),),
            interfaces=(adapter.adapt_protocol(base), adapter.adapt_protocol(readable)),
        ).analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_subscript_assignment(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("xs", initializer=hir.HirListLiteral([hir.HirLiteral(1, "int")])),
                hir.HirAssign(
                    hir.HirSubscript(hir.HirNameRef("xs"), hir.HirLiteral(0, "int")),
                    hir.HirLiteral(2, "int"),
                ),
                hir.HirReturn(hir.HirSubscript(hir.HirNameRef("xs"), hir.HirLiteral(0, "int"))),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_slice_subscript(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("xs", initializer=hir.HirListLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral(2, "int")])),
                hir.HirReturn(
                    hir.HirSubscript(
                        hir.HirNameRef("xs"),
                        hir.HirSlice(hir.HirLiteral(0, "int"), hir.HirLiteral(1, "int")),
                    )
                ),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "list[int64]")

    def test_adapts_slice_assignment_updates_position_facts(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "xs",
                    initializer=hir.HirListLiteral([
                        hir.HirLiteral(1, "int"),
                        hir.HirLiteral("old", "str"),
                        hir.HirLiteral(False, "bool"),
                        hir.HirLiteral(2, "int"),
                    ]),
                ),
                hir.HirAssign(
                    hir.HirSubscript(
                        hir.HirNameRef("xs"),
                        hir.HirSlice(hir.HirLiteral(1, "int"), hir.HirLiteral(2, "int")),
                    ),
                    hir.HirListLiteral([hir.HirLiteral("new", "str"), hir.HirLiteral(False, "bool")]),
                ),
                hir.HirReturn(
                    hir.HirTupleLiteral([
                        hir.HirSubscript(hir.HirNameRef("xs"), hir.HirLiteral(1, "int")),
                        hir.HirSubscript(hir.HirNameRef("xs"), hir.HirLiteral(2, "int")),
                    ])
                ),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[str, bool]")

    def test_adapts_array_constructor_type_and_iteration(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "arr",
                    hir.HirArrayType(hir.HirPrimitiveType(hir.PrimitiveKind.INT64), 3),
                    initializer=hir.HirArrayConsExpr(
                        hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                        3,
                        [hir.HirLiteral(1, "int"), hir.HirLiteral(2, "int"), hir.HirLiteral(3, "int")],
                    ),
                ),
                hir.HirVarDecl("out", initializer=hir.HirLiteral(0, "int")),
                hir.HirFor(
                    target="item",
                    iterable=hir.HirNameRef("arr"),
                    body=[hir.HirAssign(hir.HirNameRef("out"), hir.HirNameRef("item"))],
                ),
                hir.HirReturn(
                    hir.HirTupleLiteral([
                        hir.HirCall(hir.HirNameRef("len"), [hir.HirNameRef("arr")]),
                        hir.HirSubscript(hir.HirNameRef("arr"), hir.HirLiteral(1, "int")),
                        hir.HirNameRef("out"),
                    ])
                ),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, int64, int64]")

    def test_report_mode_refines_cref_array_index_isinstance_branches(self):
        module = self._load_semantic_hir_source(
            """
            def read(values: cref[array[variant[int64, float64], 2]]) -> int64:
                total = 0
                if isinstance(values()[0], int64):
                    total = total + values()[0]
                if isinstance(values()[1], float64):
                    total = total + 41
                return total

            def main() -> int64:
                values: array[int64 | float64, 2] = array[int64 | float64, 2]([1, 2.5])
                return read(values)
            """
        )
        read = self._function(module, "read")

        report = self._return_report("read", module, read)

        self.assertEqual(report.entry.result.category, DifferentialCategory.SAME)
        self.assertEqual(report.typeflow_result.return_type, "int64")

    def test_adapts_explicit_variant_constructor(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "value",
                    initializer=hir.HirVariantConsExpr(
                        hir.HirVariantType([
                            hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                            hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                        ]),
                        hir.HirLiteral(1, "int"),
                        selected_index=0,
                    ),
                ),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)
        value = result.env.lookup("value")

        self.assertIsNotNone(value)
        self.assertEqual(value.storage_type, "variant[int64, str]")
        self.assertEqual(value.value.type_set.member_names(), frozenset({"int64"}))
        self.assertEqual(value.value.variant.tag_state, "known")

        returned = TypeFlowEngine().analyze_cfg(
            adapter.adapt_module_body(
                [
                    hir.HirReturn(
                        hir.HirVariantConsExpr(
                            hir.HirVariantType([
                                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                            ]),
                            hir.HirLiteral(1, "int"),
                            selected_index=0,
                        )
                    )
                ]
            )
        )
        self.assertEqual(returned.return_value.storage_type, "variant[int64, str]")

    def test_adapts_uref_annotation_and_unsafe_cast_expression(self):
        adapter = CyHIRAdapter()
        box = hir.HirClass(name="Box")
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("box", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Box"))),
                hir.HirVarDecl(
                    "raw",
                    hir.HirUrefType(),
                    initializer=hir.HirRefExpr(hir.HirNameRef("box")),
                ),
                hir.HirVarDecl(
                    "typed",
                    hir.HirRefType(hir.HirUnresolvedType("Box")),
                    initializer=hir.HirUnsafeCastExpr(
                        hir.HirRefType(hir.HirUnresolvedType("Box")),
                        hir.HirNameRef("raw"),
                    ),
                ),
                hir.HirReturn(hir.HirCrefLoadExpr(hir.HirNameRef("typed"))),
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(box),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "Box")

    def test_adapts_new_expr_with_ref_resolved_type_as_rvalue_ref(self):
        adapter = CyHIRAdapter()
        new_expr = hir.HirNewExpr(hir.HirUnresolvedType("Box"), args=[hir.HirLiteral(7, "int")])
        new_expr.resolved_type = hir.HirRefType(hir.HirUnresolvedType("Box"))

        result = adapter.adapt_expr(new_expr)

        self.assertEqual(
            result,
            RefOf(NewObject("Box", (Literal(7),)), kind="ref", target_type="Box"),
        )

    def test_adapts_placement_new_expr(self):
        adapter = CyHIRAdapter()
        new_expr = hir.HirNewExpr(
            hir.HirUnresolvedType("Box"),
            args=[hir.HirLiteral(7, "int")],
            placement=hir.HirNameRef("slot"),
        )

        result = adapter.adapt_expr(new_expr)

        self.assertEqual(
            result,
            PlacementNew(Name("slot"), "Box", (Literal(7),)),
        )

    def test_adapts_placement_array_new_expr(self):
        adapter = CyHIRAdapter()
        new_expr = hir.HirNewExpr(
            hir.HirArrayType(hir.HirPrimitiveType(hir.PrimitiveKind.INT64), 3),
            args=[hir.HirListLiteral([hir.HirLiteral(4, "int"), hir.HirLiteral(5, "int"), hir.HirLiteral(6, "int")])],
            placement=hir.HirNameRef("values"),
        )

        result = adapter.adapt_expr(new_expr)

        self.assertEqual(
            result,
            PlacementArray(
                Name("values"),
                ArrayLiteral("int64", (Literal(4), Literal(5), Literal(6)), 3),
            ),
        )

    def test_adapts_type_expr_over_vref_runtime_target(self):
        adapter = CyHIRAdapter()
        animal = hir.HirClass(name="Animal")
        dog = hir.HirClass(name="Dog", base_types=[hir.HirUnresolvedType("Animal")])
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("dog", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Dog"))),
                hir.HirVarDecl(
                    "animal",
                    hir.HirVrefType(hir.HirUnresolvedType("Animal")),
                    initializer=hir.HirVrefExpr(
                        hir.HirUnresolvedType("Animal"),
                        hir.HirNameRef("dog"),
                    ),
                ),
                hir.HirReturn(hir.HirTypeExpr(hir.HirNameRef("animal"))),
            ]
        )

        result = TypeFlowEngine(
            classes=(adapter.adapt_class(animal), adapter.adapt_class(dog)),
        ).analyze_cfg(statements)

        self.assertEqual(result.return_type, "type[Dog]")

    def test_adapts_type_object_variable_call_to_constructor(self):
        adapter = CyHIRAdapter()
        animal = hir.HirClass(name="Animal")
        dog = hir.HirClass(name="Dog", base_types=[hir.HirUnresolvedType("Animal")])
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "ctor",
                    hir.HirTypeObjectType(hir.HirUnresolvedType("Animal")),
                    initializer=hir.HirGenericClassTypeObjectExpr("Dog"),
                ),
                hir.HirReturn(hir.HirCall(hir.HirNameRef("ctor"), [])),
            ]
        )

        result = TypeFlowEngine(
            classes=(adapter.adapt_class(animal), adapter.adapt_class(dog)),
        ).analyze_cfg(statements)

        self.assertEqual(result.return_type, "Dog")

    def test_adapts_type_object_name_ref_with_generic_default_target_before_class_alias(self):
        adapter = CyHIRAdapter()
        box = hir.HirClass(
            name="Box",
            generic_params=[
                hir.HirGenericParam(
                    "T",
                    constraint=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    default=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                )
            ],
        )
        ref = hir.HirNameRef("Box")
        ref.resolved_def = box
        ref.generic_type_object_type = hir.HirUnresolvedType("Box__int64")

        expr = adapter.adapt_expr(ref)

        self.assertEqual(expr, TypeLiteral("Box__int64"))

    def test_adapts_class_generic_default_type_parameter(self):
        adapter = CyHIRAdapter()
        box = hir.HirClass(
            name="Box",
            generic_params=[
                hir.HirGenericParam(
                    "T",
                    constraint=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    default=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                )
            ],
            members=[
                hir.HirVarDecl("value", hir.HirUnresolvedType("T")),
            ],
        )

        adapted = adapter.adapt_class(box)
        result = TypeFlowEngine(classes=(adapted,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                Return(FieldAccess(Name("box"), "value")),
            ]
        )

        self.assertEqual(adapted.type_param_bounds, {"T": "int64"})
        self.assertEqual(adapted.type_param_defaults, {"T": "int64"})
        self.assertEqual(result.return_type, "int64")

    def test_adapts_function_generic_default_type_parameter(self):
        adapter = CyHIRAdapter()
        function = hir.HirFunction(
            name="make",
            generic_params=[
                hir.HirGenericParam(
                    "T",
                    default=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                )
            ],
            return_type=hir.HirUnresolvedType("T"),
            body=[hir.HirReturn(hir.HirLiteral(1, "int"))],
        )

        adapted = adapter.adapt_function(function)
        result = TypeFlowEngine(functions=(adapted,)).analyze_cfg([Return(Call("make"))])

        self.assertEqual(adapted.type_param_defaults, {"T": "int64"})
        self.assertEqual(result.return_type, "int64")

    def test_adapts_function_generic_binding_sidecar_metadata(self):
        adapter = CyHIRAdapter()
        function = hir.HirFunction(
            name="make",
            generic_params=[
                hir.HirGenericParam("T"),
                hir.HirGenericParam("U"),
            ],
            return_type=hir.HirUnresolvedType("T"),
            body=[hir.HirReturn(hir.HirLiteral(1, "int"))],
        )
        function._typeflow_generic_bindings = {
            "T": hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
            "U": "str",
        }

        adapted = adapter.adapt_function(function)

        self.assertEqual(adapted.generic_bindings, {"T": "int64", "U": "str"})

    def test_adapts_protocol_method_generic_binding_sidecar_metadata(self):
        adapter = CyHIRAdapter()
        method = hir.HirProtocolMethod(
            name="get",
            params=[hir.HirParam("self", hir.HirUnresolvedType("Readable"))],
            return_type=hir.HirUnresolvedType("T"),
            generic_params=[hir.HirGenericParam("T")],
        )
        method.generic_bindings = [
            {"name": "T", "type": hir.HirPrimitiveType(hir.PrimitiveKind.STR)}
        ]
        protocol = hir.HirProtocol(name="Readable", methods=[method])

        adapted = adapter.adapt_protocol(protocol)

        self.assertEqual(adapted.methods[0].generic_bindings, {"T": "str"})

    def test_adapts_generic_class_type_object_expr_resolved_target(self):
        adapter = CyHIRAdapter()
        expr = hir.HirGenericClassTypeObjectExpr(
            "Box",
            [hir.HirPrimitiveType(hir.PrimitiveKind.INT64)],
        )
        expr.resolved_type = hir.HirTypeObjectType(hir.HirUnresolvedType("Box__int64"))

        self.assertEqual(adapter.adapt_expr(expr), TypeLiteral("Box__int64"))

    def test_adapts_isinstance_over_vref_runtime_target(self):
        adapter = CyHIRAdapter()
        animal = hir.HirClass(name="Animal")
        dog = hir.HirClass(name="Dog", base_types=[hir.HirUnresolvedType("Animal")])
        cat = hir.HirClass(name="Cat", base_types=[hir.HirUnresolvedType("Animal")])
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("dog", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Dog"))),
                hir.HirVarDecl(
                    "animal",
                    hir.HirVrefType(hir.HirUnresolvedType("Animal")),
                    initializer=hir.HirVrefExpr(
                        hir.HirUnresolvedType("Animal"),
                        hir.HirNameRef("dog"),
                    ),
                ),
                hir.HirIf(
                    hir.HirIsinstance(hir.HirNameRef("animal"), hir.HirUnresolvedType("Dog")),
                    [hir.HirReturn(hir.HirLiteral("dog", "str"))],
                    else_body=[hir.HirReturn(hir.HirLiteral(0, "int"))],
                ),
            ]
        )

        result = TypeFlowEngine(
            classes=(adapter.adapt_class(animal), adapter.adapt_class(dog), adapter.adapt_class(cat)),
        ).analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_hasattr_over_vref_declared_surface(self):
        adapter = CyHIRAdapter()
        animal = hir.HirClass(name="Animal")
        dog = hir.HirClass(
            name="Dog",
            base_types=[hir.HirUnresolvedType("Animal")],
            members=[
                hir.HirFunction(
                    name="bark",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("Dog"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                    body=[hir.HirReturn(hir.HirLiteral("woof", "str"))],
                )
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("dog", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Dog"))),
                hir.HirVarDecl(
                    "animal",
                    hir.HirVrefType(hir.HirUnresolvedType("Animal")),
                    initializer=hir.HirVrefExpr(
                        hir.HirUnresolvedType("Animal"),
                        hir.HirNameRef("dog"),
                    ),
                ),
                hir.HirIf(
                    hir.HirHasattr(hir.HirNameRef("animal"), "bark"),
                    [hir.HirReturn(hir.HirLiteral("bad", "str"))],
                    else_body=[hir.HirReturn(hir.HirLiteral(0, "int"))],
                ),
            ]
        )

        result = TypeFlowEngine(
            classes=(adapter.adapt_class(animal), adapter.adapt_class(dog)),
        ).analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_vref_expr_target_type_without_declared_annotation(self):
        adapter = CyHIRAdapter()
        readable = hir.HirProtocol(
            name="Readable",
            methods=[
                hir.HirProtocolMethod(
                    name="read",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("Readable"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                )
            ],
        )
        file_class = hir.HirClass(
            name="File",
            protocol_impls=[hir.HirUnresolvedType("Readable")],
            members=[
                hir.HirFunction(
                    name="read",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("File"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                    body=[hir.HirReturn(hir.HirLiteral("data", "str"))],
                ),
                hir.HirFunction(
                    name="secret",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("File"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    body=[hir.HirReturn(hir.HirLiteral(1, "int"))],
                ),
            ],
        )
        result = TypeFlowEngine(
            classes=(adapter.adapt_class(file_class),),
            interfaces=(adapter.adapt_protocol(readable),),
        ).analyze_cfg(
            adapter.adapt_module_body(
                [
                    hir.HirVarDecl("file", initializer=hir.HirNewExpr(hir.HirUnresolvedType("File"))),
                    hir.HirVarDecl(
                        "reader",
                        initializer=hir.HirVrefExpr(
                            hir.HirUnresolvedType("Readable"),
                            hir.HirNameRef("file"),
                        ),
                    ),
                    hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("reader"), "read"), [])),
                ]
            )
        )

        self.assertEqual(result.return_type, "str")

        with self.assertRaisesRegex(TypeFlowError, "method 'secret' is not available"):
            TypeFlowEngine(
                classes=(adapter.adapt_class(file_class),),
                interfaces=(adapter.adapt_protocol(readable),),
            ).analyze_cfg(
                adapter.adapt_module_body(
                    [
                        hir.HirVarDecl("file", initializer=hir.HirNewExpr(hir.HirUnresolvedType("File"))),
                        hir.HirVarDecl(
                            "reader",
                            initializer=hir.HirVrefExpr(
                                hir.HirUnresolvedType("Readable"),
                                hir.HirNameRef("file"),
                            ),
                        ),
                        hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("reader"), "secret"), [])),
                    ]
                )
            )

    def test_adapts_sequence_protocol_len_and_subscript(self):
        adapter = CyHIRAdapter()
        seq = hir.HirClass(
            name="Seq",
            members=[
                hir.HirFunction(
                    name="__len__",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("Seq"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    body=[hir.HirReturn(hir.HirLiteral(3, "int"))],
                ),
                hir.HirFunction(
                    name="__getitem__",
                    params=[
                        hir.HirParam("self", hir.HirUnresolvedType("Seq")),
                        hir.HirParam("index", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                    ],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                    body=[hir.HirReturn(hir.HirLiteral("item", "str"))],
                ),
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("seq", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Seq"))),
                hir.HirVarDecl("n", initializer=hir.HirCall(hir.HirNameRef("len"), [hir.HirNameRef("seq")])),
                hir.HirVarDecl(
                    "item",
                    initializer=hir.HirSubscript(hir.HirNameRef("seq"), hir.HirLiteral(0, "int")),
                ),
                hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("n"), hir.HirNameRef("item")])),
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(seq),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_adapts_sequence_protocol_for_loop(self):
        adapter = CyHIRAdapter()
        seq = hir.HirClass(
            name="Seq",
            members=[
                hir.HirFunction(
                    name="__len__",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("Seq"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    body=[hir.HirReturn(hir.HirLiteral(2, "int"))],
                ),
                hir.HirFunction(
                    name="__getitem__",
                    params=[
                        hir.HirParam("self", hir.HirUnresolvedType("Seq")),
                        hir.HirParam("index", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                    ],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                    body=[hir.HirReturn(hir.HirLiteral("item", "str"))],
                ),
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("out", initializer=hir.HirLiteral("", "str")),
                hir.HirFor(
                    target="item",
                    iterable=hir.HirNewExpr(hir.HirUnresolvedType("Seq")),
                    body=[hir.HirAssign(hir.HirNameRef("out"), hir.HirNameRef("item"))],
                ),
                hir.HirReturn(hir.HirNameRef("out")),
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(seq),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_sequence_protocol_subscript_assignment(self):
        adapter = CyHIRAdapter()
        seq = hir.HirClass(
            name="Seq",
            members=[
                hir.HirFunction(
                    name="__setitem__",
                    params=[
                        hir.HirParam("self", hir.HirUnresolvedType("Seq")),
                        hir.HirParam("index", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                        hir.HirParam("value", hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
                    ],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.NONETYPE),
                    body=[hir.HirReturn(hir.HirLiteral(None, "none"))],
                )
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("seq", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Seq"))),
                hir.HirAssign(
                    hir.HirSubscript(hir.HirNameRef("seq"), hir.HirLiteral(0, "int")),
                    hir.HirLiteral("item", "str"),
                ),
                hir.HirReturn(hir.HirLiteral(None, "none")),
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(seq),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "NoneType")

    def test_adapts_iterator_protocol_for_loop(self):
        adapter = CyHIRAdapter()
        source = hir.HirClass(
            name="Source",
            members=[
                hir.HirFunction(
                    name="__iter__",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("Source"))],
                    return_type=hir.HirUnresolvedType("SourceIter"),
                    body=[hir.HirReturn(hir.HirNewExpr(hir.HirUnresolvedType("SourceIter")))],
                )
            ],
        )
        iterator = hir.HirClass(
            name="SourceIter",
            members=[
                hir.HirFunction(
                    name="__next__",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("SourceIter"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                    body=[hir.HirReturn(hir.HirLiteral("item", "str"))],
                )
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("out", initializer=hir.HirLiteral("", "str")),
                hir.HirFor(
                    target="item",
                    iterable=hir.HirNewExpr(hir.HirUnresolvedType("Source")),
                    body=[hir.HirAssign(hir.HirNameRef("out"), hir.HirNameRef("item"))],
                ),
                hir.HirReturn(hir.HirNameRef("out")),
            ]
        )

        result = TypeFlowEngine(
            classes=(adapter.adapt_class(source), adapter.adapt_class(iterator)),
        ).analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_tuple_target_for_loop(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("out", initializer=hir.HirLiteral(0, "int")),
                hir.HirFor(
                    target="left",
                    targets=["left", "right"],
                    iterable=hir.HirListLiteral([
                        hir.HirTupleLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral("a", "str")]),
                        hir.HirTupleLiteral([hir.HirLiteral(2, "int"), hir.HirLiteral("b", "str")]),
                    ]),
                    body=[
                        hir.HirAssign(
                            hir.HirNameRef("out"),
                            hir.HirTupleLiteral([hir.HirNameRef("left"), hir.HirNameRef("right")]),
                        )
                    ],
                ),
                hir.HirReturn(hir.HirNameRef("out")),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_adapts_nested_list_and_tuple_target_for_loop(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "out",
                    initializer=hir.HirTupleLiteral([
                        hir.HirLiteral(0, "int"),
                        hir.HirLiteral("", "str"),
                        hir.HirLiteral(0, "int"),
                        hir.HirLiteral(False, "bool"),
                    ]),
                ),
                hir.HirFor(
                    target="head",
                    targets=[
                        hir.HirListLiteral([
                            hir.HirNameRef("head"),
                            hir.HirTupleLiteral([
                                hir.HirNameRef("middle"),
                                hir.HirListLiteral([hir.HirNameRef("tail"), hir.HirNameRef("flag")]),
                            ]),
                        ])
                    ],
                    iterable=hir.HirListLiteral([
                        hir.HirTupleLiteral([
                            hir.HirLiteral(1, "int"),
                            hir.HirTupleLiteral([
                                hir.HirLiteral("s", "str"),
                                hir.HirTupleLiteral([hir.HirLiteral(2, "int"), hir.HirLiteral(True, "bool")]),
                            ]),
                        ])
                    ]),
                    body=[
                        hir.HirAssign(
                            hir.HirNameRef("out"),
                            hir.HirTupleLiteral([
                                hir.HirNameRef("head"),
                                hir.HirNameRef("middle"),
                                hir.HirNameRef("tail"),
                                hir.HirNameRef("flag"),
                            ]),
                        )
                    ],
                ),
                hir.HirReturn(hir.HirNameRef("out")),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, str, int64, bool]")

    def test_adapts_lvalue_targets_for_loop(self):
        adapter = CyHIRAdapter()
        variant_type = hir.HirVariantType([
            hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
            hir.HirPrimitiveType(hir.PrimitiveKind.STR),
        ])
        p_target = hir.HirNameRef("p")
        p_target.resolved_type = hir.HirRefType(variant_type)
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("box", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Box"))),
                hir.HirAssign(hir.HirAttr(hir.HirNameRef("box"), "value"), hir.HirLiteral(0, "int")),
                hir.HirVarDecl(
                    "xs",
                    hir.HirListType(variant_type),
                    initializer=hir.HirListLiteral([hir.HirLiteral(0, "int"), hir.HirLiteral(1, "int")]),
                ),
                hir.HirVarDecl("x", variant_type, initializer=hir.HirLiteral(0, "int")),
                hir.HirVarDecl("p", initializer=hir.HirRefExpr(hir.HirNameRef("x"))),
                hir.HirFor(
                    target="unused",
                    targets=[
                        hir.HirAttr(hir.HirNameRef("box"), "value"),
                        hir.HirSubscript(hir.HirNameRef("xs"), hir.HirLiteral(1, "int")),
                        hir.HirCall(p_target, []),
                    ],
                    iterable=hir.HirListLiteral([
                        hir.HirTupleLiteral([
                            hir.HirLiteral("field", "str"),
                            hir.HirLiteral("index", "str"),
                            hir.HirLiteral("ref", "str"),
                        ])
                    ]),
                    body=[],
                ),
                hir.HirReturn(
                    hir.HirTupleLiteral([
                        hir.HirAttr(hir.HirNameRef("box"), "value"),
                        hir.HirSubscript(hir.HirNameRef("xs"), hir.HirLiteral(1, "int")),
                        hir.HirNameRef("x"),
                    ])
                ),
            ]
        )

        result = TypeFlowEngine(classes=(ClassDef(name="Box", fields=(FieldDef("value", "variant[int64, str]"),)),)).analyze_cfg(statements)

        self.assertEqual(
            result.return_type,
            "variant[tuple[str, str, str], tuple[str, variant[int64, str], str]]",
        )

    def test_adapts_range_for_loop(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("out", initializer=hir.HirLiteral(0, "int")),
                hir.HirFor(
                    target="i",
                    iterable=hir.HirCall(hir.HirNameRef("range"), [hir.HirLiteral(3, "int")]),
                    body=[hir.HirAssign(hir.HirNameRef("out"), hir.HirNameRef("i"))],
                ),
                hir.HirReturn(hir.HirNameRef("out")),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_enumerate_for_loop(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("out", initializer=hir.HirLiteral(0, "int")),
                hir.HirFor(
                    target="index",
                    targets=["index", "item"],
                    iterable=hir.HirCall(
                        hir.HirNameRef("enumerate"),
                        [hir.HirListLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral(2, "int")])],
                    ),
                    body=[
                        hir.HirAssign(
                            hir.HirNameRef("out"),
                            hir.HirTupleLiteral([hir.HirNameRef("index"), hir.HirNameRef("item")]),
                        )
                    ],
                ),
                hir.HirReturn(hir.HirNameRef("out")),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, int64]")

    def test_adapts_dict_items_for_loop(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("out", initializer=hir.HirLiteral(0, "int")),
                hir.HirVarDecl(
                    "d",
                    initializer=hir.HirDictLiteral([
                        (hir.HirLiteral("a", "str"), hir.HirLiteral(1, "int")),
                        (hir.HirLiteral("b", "str"), hir.HirLiteral(2, "int")),
                    ]),
                ),
                hir.HirFor(
                    target="key",
                    targets=["key", "value"],
                    iterable=hir.HirCall(hir.HirAttr(hir.HirNameRef("d"), "items"), []),
                    body=[
                        hir.HirAssign(
                            hir.HirNameRef("out"),
                            hir.HirTupleLiteral([hir.HirNameRef("key"), hir.HirNameRef("value")]),
                        )
                    ],
                ),
                hir.HirReturn(hir.HirNameRef("out")),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[str, int64]")

    def test_adapts_dict_key_for_loop(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("out", initializer=hir.HirLiteral("", "str")),
                hir.HirVarDecl(
                    "d",
                    initializer=hir.HirDictLiteral([
                        (hir.HirLiteral("a", "str"), hir.HirLiteral(1, "int")),
                        (hir.HirLiteral("b", "str"), hir.HirLiteral(2, "int")),
                    ]),
                ),
                hir.HirFor(
                    target="key",
                    iterable=hir.HirNameRef("d"),
                    body=[hir.HirAssign(hir.HirNameRef("out"), hir.HirNameRef("key"))],
                ),
                hir.HirReturn(hir.HirNameRef("out")),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_dict_keys_view_for_loop(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("out", initializer=hir.HirLiteral("", "str")),
                hir.HirVarDecl(
                    "d",
                    initializer=hir.HirDictLiteral([
                        (hir.HirLiteral("a", "str"), hir.HirLiteral(1, "int")),
                        (hir.HirLiteral("b", "str"), hir.HirLiteral(2, "int")),
                    ]),
                ),
                hir.HirFor(
                    target="key",
                    iterable=hir.HirCall(hir.HirAttr(hir.HirNameRef("d"), "keys"), []),
                    body=[hir.HirAssign(hir.HirNameRef("out"), hir.HirNameRef("key"))],
                ),
                hir.HirReturn(hir.HirNameRef("out")),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_saved_dict_values_view_len_membership_and_iter(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "d",
                    initializer=hir.HirDictLiteral([
                        (hir.HirLiteral("a", "str"), hir.HirLiteral(1, "int")),
                        (hir.HirLiteral("b", "str"), hir.HirLiteral(2, "int")),
                    ]),
                ),
                hir.HirVarDecl("view", initializer=hir.HirCall(hir.HirAttr(hir.HirNameRef("d"), "values"), [])),
                hir.HirVarDecl("it", initializer=hir.HirCall(hir.HirNameRef("iter"), [hir.HirNameRef("view")])),
                hir.HirReturn(
                    hir.HirTupleLiteral([
                        hir.HirCall(hir.HirNameRef("len"), [hir.HirNameRef("view")]),
                        hir.HirBinOp("in", hir.HirLiteral(1, "int"), hir.HirNameRef("view")),
                        hir.HirNameRef("it"),
                    ])
                ),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, bool, iter[int64]]")

    def test_adapts_saved_dict_view_static_len_branch(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "d",
                    initializer=hir.HirDictLiteral([
                        (hir.HirLiteral("a", "str"), hir.HirLiteral(1, "int")),
                        (hir.HirLiteral("b", "str"), hir.HirLiteral(2, "int")),
                    ]),
                ),
                hir.HirVarDecl("view", initializer=hir.HirCall(hir.HirAttr(hir.HirNameRef("d"), "values"), [])),
                hir.HirIf(
                    hir.HirBinOp("==", hir.HirCall(hir.HirNameRef("len"), [hir.HirNameRef("view")]), hir.HirLiteral(2, "int")),
                    [hir.HirReturn(hir.HirLiteral("known", "str"))],
                    else_body=[hir.HirReturn(hir.HirLiteral(0, "int"))],
                ),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_literal_match_case(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirMatch(
                    hir.HirLiteral(1, "int"),
                    [
                        hir.HirMatchCase(
                            kind="literal",
                            pattern_expr=hir.HirLiteral(1, "int"),
                            body=[hir.HirReturn(hir.HirLiteral("one", "str"))],
                        ),
                        hir.HirMatchCase(
                            kind="wildcard",
                            body=[hir.HirReturn(hir.HirLiteral(0, "int"))],
                        ),
                    ],
                )
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_tuple_match_case(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirMatch(
                    hir.HirTupleLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral("s", "str")]),
                    [
                        hir.HirMatchCase(
                            kind="tuple",
                            pattern_elements=[
                                hir.HirMatchCase(kind="literal", pattern_expr=hir.HirLiteral(1, "int"), body=[]),
                                hir.HirMatchCase(kind="type", pattern_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR), body=[]),
                            ],
                            body=[hir.HirReturn(hir.HirLiteral("matched", "str"))],
                        ),
                        hir.HirMatchCase(
                            kind="wildcard",
                            body=[hir.HirReturn(hir.HirLiteral(0, "int"))],
                        ),
                    ],
                )
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_tuple_rest_match_case(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirMatch(
                    hir.HirTupleLiteral([
                        hir.HirLiteral(1, "int"),
                        hir.HirLiteral("s", "str"),
                        hir.HirLiteral(True, "bool"),
                    ]),
                    [
                        hir.HirMatchCase(
                            kind="tuple",
                            pattern_elements=[
                                hir.HirMatchCase(kind="type", pattern_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64), body=[]),
                                hir.HirMatchCase(kind="wildcard", bind_name="middle", is_rest=True, body=[]),
                                hir.HirMatchCase(kind="type", pattern_type=hir.HirPrimitiveType(hir.PrimitiveKind.BOOL), body=[]),
                            ],
                            body=[hir.HirReturn(hir.HirNameRef("middle"))],
                        ),
                        hir.HirMatchCase(
                            kind="wildcard",
                            body=[hir.HirReturn(hir.HirTupleLiteral([]))],
                        ),
                    ],
                )
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[str]")

    def test_adapts_guarded_match_case(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirMatch(
                    hir.HirLiteral(1, "int"),
                    [
                        hir.HirMatchCase(
                            kind="literal",
                            pattern_expr=hir.HirLiteral(1, "int"),
                            guard=hir.HirLiteral(False, "bool"),
                            body=[hir.HirReturn(hir.HirLiteral("guarded", "str"))],
                        ),
                        hir.HirMatchCase(
                            kind="literal",
                            pattern_expr=hir.HirLiteral(1, "int"),
                            body=[hir.HirReturn(hir.HirLiteral(2, "int"))],
                        ),
                    ],
                )
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_match_pattern_binding(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirMatch(
                    hir.HirLiteral(1, "int"),
                    [
                        hir.HirMatchCase(
                            kind="literal",
                            pattern_expr=hir.HirLiteral(1, "int"),
                            bind_name="n",
                            guard=hir.HirBinOp("==", hir.HirNameRef("n"), hir.HirLiteral(1, "int")),
                            body=[hir.HirReturn(hir.HirNameRef("n"))],
                        ),
                        hir.HirMatchCase(
                            kind="wildcard",
                            body=[hir.HirReturn(hir.HirLiteral("miss", "str"))],
                        ),
                    ],
                )
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_class_match_case(self):
        adapter = CyHIRAdapter()
        box = hir.HirClass(
            name="Box",
            members=[
                hir.HirVarDecl("tag", hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
                hir.HirVarDecl("value", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("box", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Box"))),
                hir.HirAssign(hir.HirAttr(hir.HirNameRef("box"), "tag"), hir.HirLiteral("ok", "str")),
                hir.HirMatch(
                    hir.HirNameRef("box"),
                    [
                        hir.HirMatchCase(
                            kind="class",
                            pattern_type=hir.HirUnresolvedType("Box"),
                            pattern_fields=[
                                hir.HirMatchCase(
                                    kind="literal",
                                    pattern_expr=hir.HirLiteral("ok", "str"),
                                    field_name="tag",
                                    body=[],
                                )
                            ],
                            body=[hir.HirReturn(hir.HirAttr(hir.HirNameRef("box"), "value"))],
                        ),
                        hir.HirMatchCase(
                            kind="wildcard",
                            body=[hir.HirReturn(hir.HirLiteral("miss", "str"))],
                        ),
                    ],
                ),
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(box),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_typed_try_except_handler_routing(self):
        adapter = CyHIRAdapter()
        error = hir.HirClass(name="Error")
        other = hir.HirClass(name="OtherError")
        statements = adapter.adapt_module_body(
            [
                hir.HirTry(
                    body=[hir.HirRaise(hir.HirNewExpr(hir.HirUnresolvedType("OtherError")))],
                    except_clauses=[
                        ("Error", None, [hir.HirReturn(hir.HirLiteral("wrong", "str"))]),
                        ("OtherError", None, [hir.HirReturn(hir.HirLiteral(1, "int"))]),
                    ],
                )
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(error), adapter.adapt_class(other))).analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_raise_constructor_call_arguments_for_typed_except_routing(self):
        adapter = CyHIRAdapter()
        error = ClassDef(
            name="Error",
            methods=(
                FunctionDef(
                    name="__init__",
                    params=(FunctionParam("self", "Error"), FunctionParam("message", "str")),
                    body=(),
                    return_annotation="NoneType",
                ),
            ),
        )
        other = ClassDef(name="OtherError")
        statements = adapter.adapt_module_body(
            [
                hir.HirTry(
                    body=[hir.HirRaise(hir.HirCall(hir.HirNameRef("Error"), [hir.HirLiteral("boom", "str")]))],
                    except_clauses=[
                        ("Error", None, [hir.HirReturn(hir.HirLiteral(1, "int"))]),
                        ("OtherError", None, [hir.HirReturn(hir.HirLiteral("wrong", "str"))]),
                    ],
                )
            ]
        )

        result = TypeFlowEngine(classes=(error, other)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_import_alias_raise_constructor_call_for_typed_except_routing(self):
        adapter = CyHIRAdapter()
        lib_module = hir.HirModule(
            name="lib",
            body=[
                hir.HirClass(
                    name="Error",
                    members=[
                        hir.HirFunction(
                            name="__init__",
                            params=[
                                hir.HirParam("self", hir.HirUnresolvedType("Error")),
                                hir.HirParam("message", hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
                            ],
                            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.NONETYPE),
                            body=[],
                        )
                    ],
                ),
                hir.HirClass(name="OtherError"),
            ],
        )
        app_module = hir.HirModule(
            name="app",
            body=[hir.HirImport("lib", names=[("lib", "L")], is_namespace_import=True)],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirTry(
                    body=[hir.HirRaise(hir.HirCall(hir.HirNameRef("L.Error"), [hir.HirLiteral("boom", "str")]))],
                    except_clauses=[
                        ("L.Error", None, [hir.HirReturn(hir.HirLiteral(1, "int"))]),
                        ("L.OtherError", None, [hir.HirReturn(hir.HirLiteral("wrong", "str"))]),
                    ],
                )
            ]
        )

        result = TypeFlowEngine(
            modules=(adapter.adapt_module(lib_module), adapter.adapt_module(app_module)),
            classes=adapter.adapt_classes(lib_module),
        ).analyze_module("app", statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_raise_variable_for_environment_sensitive_typed_except_routing(self):
        adapter = CyHIRAdapter()
        error = hir.HirClass(name="Error")
        other = hir.HirClass(name="OtherError")
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("e", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Error"))),
                hir.HirTry(
                    body=[hir.HirRaise(hir.HirNameRef("e"))],
                    except_clauses=[
                        ("Error", None, [hir.HirReturn(hir.HirLiteral(1, "int"))]),
                        ("OtherError", None, [hir.HirReturn(hir.HirLiteral("wrong", "str"))]),
                    ],
                ),
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(error), adapter.adapt_class(other))).analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_raise_variable_refinement_inside_typed_except_handler(self):
        adapter = CyHIRAdapter()
        error = hir.HirClass(name="Error")
        other = hir.HirClass(name="OtherError")
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "e",
                    hir.HirVariantType([hir.HirUnresolvedType("Error"), hir.HirUnresolvedType("OtherError")]),
                ),
                hir.HirAssign(hir.HirNameRef("e"), hir.HirNewExpr(hir.HirUnresolvedType("Error"))),
                hir.HirTry(
                    body=[hir.HirRaise(hir.HirNameRef("e"))],
                    except_clauses=[
                        ("Error", None, [hir.HirReturn(hir.HirNameRef("e"))]),
                        ("OtherError", None, [hir.HirReturn(hir.HirLiteral("wrong", "str"))]),
                    ],
                ),
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(error), adapter.adapt_class(other))).analyze_cfg(statements)

        self.assertEqual(result.return_type, "Error")

    def test_adapts_bare_except_binding_from_raise_variable_environment_type(self):
        adapter = CyHIRAdapter()
        error = hir.HirClass(name="Error")
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("e", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Error"))),
                hir.HirTry(
                    body=[hir.HirRaise(hir.HirNameRef("e"))],
                    except_clauses=[
                        (None, "exc", [hir.HirReturn(hir.HirNameRef("exc"))]),
                    ],
                ),
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(error),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "Error")

    def test_adapts_environment_sensitive_except_first_matching_handler_order(self):
        adapter = CyHIRAdapter()
        base = hir.HirClass(name="BaseError")
        child = hir.HirClass(name="ChildError", base_types=[hir.HirUnresolvedType("BaseError")])
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("e", initializer=hir.HirNewExpr(hir.HirUnresolvedType("ChildError"))),
                hir.HirTry(
                    body=[hir.HirRaise(hir.HirNameRef("e"))],
                    except_clauses=[
                        ("BaseError", None, [hir.HirReturn(hir.HirLiteral("base", "str"))]),
                        ("ChildError", None, [hir.HirReturn(hir.HirLiteral(1, "int"))]),
                    ],
                ),
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(base), adapter.adapt_class(child))).analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_raise_payload_expression_effects_before_handler(self):
        adapter = CyHIRAdapter()
        box = hir.HirClass(
            name="Box",
            members=[
                hir.HirVarDecl(
                    "value",
                    hir.HirVariantType([hir.HirPrimitiveType(hir.PrimitiveKind.INT64), hir.HirPrimitiveType(hir.PrimitiveKind.STR)]),
                )
            ],
        )
        error = hir.HirClass(
            name="Error",
            members=[
                hir.HirFunction(
                    name="__init__",
                    params=[
                        hir.HirParam("self", hir.HirUnresolvedType("Error")),
                        hir.HirParam("box", hir.HirUnresolvedType("Box")),
                    ],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.NONETYPE),
                    body=[
                        hir.HirAssign(
                            hir.HirAttr(hir.HirNameRef("box"), "value"),
                            hir.HirLiteral("mutated", "str"),
                        )
                    ],
                )
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("box", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Box"))),
                hir.HirAssign(hir.HirAttr(hir.HirNameRef("box"), "value"), hir.HirLiteral(1, "int")),
                hir.HirTry(
                    body=[hir.HirRaise(hir.HirNewExpr(hir.HirUnresolvedType("Error"), args=[hir.HirNameRef("box")]))],
                    except_clauses=[
                        ("Error", None, [hir.HirReturn(hir.HirAttr(hir.HirNameRef("box"), "value"))]),
                    ],
                ),
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(box), adapter.adapt_class(error))).analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_unhandled_exception_edge_refines_raise_variable_to_remaining_type(self):
        adapter = CyHIRAdapter()
        error = hir.HirClass(name="Error")
        other = hir.HirClass(name="OtherError")
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "e",
                    hir.HirVariantType([hir.HirUnresolvedType("Error"), hir.HirUnresolvedType("OtherError")]),
                ),
                hir.HirIf(
                    hir.HirNameRef("cond"),
                    [hir.HirAssign(hir.HirNameRef("e"), hir.HirNewExpr(hir.HirUnresolvedType("Error")))],
                    else_body=[hir.HirAssign(hir.HirNameRef("e"), hir.HirNewExpr(hir.HirUnresolvedType("OtherError")))],
                ),
                hir.HirTry(
                    body=[
                        hir.HirTry(
                            body=[hir.HirRaise(hir.HirNameRef("e"))],
                            except_clauses=[
                                ("Error", None, [hir.HirReturn(hir.HirLiteral("handled", "str"))]),
                            ],
                        )
                    ],
                    except_clauses=[
                        ("OtherError", None, [hir.HirReturn(hir.HirNameRef("e"))]),
                    ],
                ),
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(error), adapter.adapt_class(other))).analyze_cfg(
            statements,
            initial_env=TypeEnv().assign("cond", AbstractValue.of_type("bool")),
        )

        self.assertEqual(result.return_type, "variant[OtherError, str]")

    def test_adapts_typed_try_except_binding(self):
        adapter = CyHIRAdapter()
        error = hir.HirClass(name="Error")
        statements = adapter.adapt_module_body(
            [
                hir.HirTry(
                    body=[hir.HirRaise(hir.HirNewExpr(hir.HirUnresolvedType("Error")))],
                    except_clauses=[
                        (
                            hir.HirUnresolvedType("Error"),
                            "exc",
                            [hir.HirReturn(hir.HirNameRef("exc"))],
                        ),
                    ],
                )
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(error),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "Error")

    def test_adapts_function_alias_sidecar_for_direct_call(self):
        adapter = CyHIRAdapter()
        target = hir.HirFunction(
            name="inc",
            params=[hir.HirParam("x", hir.HirPrimitiveType(hir.PrimitiveKind.INT64))],
            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
            body=[hir.HirReturn(hir.HirBinOp("+", hir.HirNameRef("x"), hir.HirLiteral(1, "int")))],
        )
        alias_decl = hir.HirVarDecl(
            "f",
            initializer=hir.HirNameRef("inc", resolved_def=target),
        )
        alias_decl.function_alias_target = target
        alias_decl.resolved_type = hir.HirFuncType(
            params=[hir.HirPrimitiveType(hir.PrimitiveKind.INT64)],
            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
        )

        result = TypeFlowEngine(functions=(adapter.adapt_function(target),)).analyze_cfg(
            adapter.adapt_module_body(
                [
                    alias_decl,
                    hir.HirReturn(
                        hir.HirCall(
                            hir.HirNameRef("f", resolved_def=alias_decl),
                            [hir.HirLiteral(6, "int")],
                        )
                    ),
                ]
            )
        )

        self.assertEqual(result.return_type, "int64")

    def test_adapts_declared_effect_sidecar_for_external_function_summary(self):
        adapter = CyHIRAdapter()
        mutate = hir.HirFunction(
            name="mutate",
            params=[hir.HirParam("box", hir.HirUnresolvedType("Box"))],
            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.NONETYPE),
            is_ellipsis_body=True,
        )
        mutate._typeflow_declared_effects = {
            "mutates_params": [0],
            "raises_stop_iteration": True,
        }

        adapted = adapter.adapt_function(mutate)

        self.assertTrue(adapted.external)
        self.assertEqual(
            adapted.declared_effects,
            EffectSet(mutates_params=frozenset({0}), raises_stop_iteration=True),
        )

        box = ClassDef("Box", fields=(FieldDef("value", "variant[int64, str]"),))
        result = TypeFlowEngine(classes=(box,), functions=(adapted,)).analyze_cfg(
            adapter.adapt_module_body(
                [
                    hir.HirVarDecl(
                        "box",
                        initializer=hir.HirNewExpr(hir.HirUnresolvedType("Box")),
                    ),
                    hir.HirAssign(
                        hir.HirAttr(hir.HirNameRef("box"), "value"),
                        hir.HirLiteral(1, "int"),
                    ),
                    hir.HirExprStmt(
                        hir.HirCall(hir.HirNameRef("mutate"), [hir.HirNameRef("box")])
                    ),
                    hir.HirReturn(hir.HirAttr(hir.HirNameRef("box"), "value")),
                ]
            )
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_adapts_declared_effect_sidecar_from_object_metadata(self):
        class RawEffects:
            mutates_params = ()
            escapes_params = (1,)
            consumes_params = ()
            deletes_params = (0,)
            raises_stop_iteration = False

        adapter = CyHIRAdapter()
        function = hir.HirFunction(
            name="effectful",
            params=[
                hir.HirParam("ptr", hir.HirRefType(hir.HirPrimitiveType(hir.PrimitiveKind.INT64))),
                hir.HirParam("box", hir.HirUnresolvedType("Box")),
            ],
            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.NONETYPE),
        )
        function.declared_effects = RawEffects()

        adapted = adapter.adapt_function(function)

        self.assertEqual(
            adapted.declared_effects,
            EffectSet(escapes_params=frozenset({1}), deletes_params=frozenset({0})),
        )

    def test_adapts_external_return_summary_sidecar_metadata(self):
        adapter = CyHIRAdapter()
        read_field = hir.HirFunction(
            name="read_field",
            params=[
                hir.HirParam("box", hir.HirUnresolvedType("Box")),
                hir.HirParam("idx", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
            ],
            return_type=hir.HirUnionType(
                [
                    hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                ]
            ),
            is_ellipsis_body=True,
        )
        read_field._typeflow_return_param = "box"
        read_field._typeflow_return_param_contained = "box"
        read_field._typeflow_return_param_field = {"param_name": "box", "field": "value"}
        read_field._typeflow_return_param_field_path = {"param_name": "box", "path": ["inner", "value"]}
        read_field._typeflow_return_param_field_index = {"param_name": "box", "field": "items", "index": 0}
        read_field._typeflow_return_param_field_index_param = {
            "param_name": "box",
            "field": "items",
            "index_param_name": "idx",
        }
        read_field._typeflow_return_param_field_index_param_field = {
            "param_name": "box",
            "field": "items",
            "index_param_name": "idx",
            "result_field": "value",
        }
        read_field._typeflow_return_param_field_index_field = {
            "param_name": "box",
            "field": "items",
            "index": 1,
            "result_field": "value",
        }
        read_field._typeflow_return_param_contained_field = {"param_name": "box", "field": "item_value"}
        read_ref = hir.HirFunction(
            name="read_ref",
            params=[hir.HirParam("value", hir.HirCrefType(hir.HirPrimitiveType(hir.PrimitiveKind.STR)))],
            return_type=hir.HirUnionType(
                [
                    hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                ]
            ),
            is_ellipsis_body=True,
        )
        read_ref._typeflow_return_deref_param = "value"
        read_index = hir.HirFunction(
            name="read_index",
            params=[
                hir.HirParam(
                    "items",
                    hir.HirListType(hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
                ),
                hir.HirParam("idx", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
            ],
            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            is_ellipsis_body=True,
        )
        read_index._typeflow_return_param_index = {"param_name": "items", "index": "param:idx"}
        read_index._typeflow_return_param_index_param = {"param_name": "items", "index_param_name": "idx"}
        read_index._typeflow_return_param_index_param_field = {
            "param_name": "items",
            "index_param_name": "idx",
            "field": "value",
        }
        read_index._typeflow_return_param_index_field = {"param_name": "items", "index": 1, "field": "value"}
        read_static_index = hir.HirFunction(
            name="read_static_index",
            params=[
                hir.HirParam(
                    "items",
                    hir.HirListType(hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
                ),
            ],
            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            is_ellipsis_body=True,
        )
        read_static_index._typeflow_return_param_index = "items[1]"
        write_field = hir.HirFunction(
            name="write_field",
            params=[
                hir.HirParam("box", hir.HirUnresolvedType("Box")),
                hir.HirParam("idx", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
            ],
            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.NONETYPE),
            is_ellipsis_body=True,
        )
        write_field._typeflow_declared_effects = {
            "mutates_params": ["box"],
            "escapes_params": ["box"],
            "consumes_params": [],
            "deletes_params": [],
        }
        write_field._typeflow_param_field_writes = [
            {"param_name": "box", "field": "value", "annotation": "str"}
        ]
        write_field._typeflow_maybe_param_field_writes = {"box.fallback": "int64"}
        write_field._typeflow_param_index_writes = [
            {"param_name": "box", "index": 0, "annotation": "str"},
            {"param_name": "box", "index": "param:idx", "annotation": "bool"},
        ]
        write_field._typeflow_maybe_param_index_writes = {"box[1]": "int64", "box[param:idx]": "bool"}
        write_field._typeflow_param_field_index_writes = {"box.refs[param:idx]": "str"}
        write_field._typeflow_maybe_param_field_index_writes = [
            {"param_name": "box", "field": "maybe_refs", "index": 1, "annotation": "int64"}
        ]
        write_field._typeflow_param_index_field_writes = {"box[param:idx].slot": "str"}
        write_field._typeflow_maybe_param_index_field_writes = [
            {"param_name": "box", "index": 1, "field": "maybe_slot", "annotation": "int64"}
        ]
        write_field._typeflow_param_field_index_field_writes = {"box.holders[param:idx].slot": "str"}
        write_field._typeflow_maybe_param_field_index_field_writes = [
            {
                "param_name": "box",
                "field": "maybe_holders",
                "index": 1,
                "result_field": "maybe_slot",
                "annotation": "int64",
            }
        ]
        write_field._typeflow_param_contained_field_writes = {"box.item_value": "str"}
        write_field._typeflow_maybe_param_contained_field_writes = {"box.item_value": "str"}
        write_field._typeflow_param_field_deletes = [
            {"param_name": "box", "field": "value"}
        ]
        write_field._typeflow_param_index_deletes = [
            {"param_name": "box", "index": 0},
            {"param_name": "box", "index": "param:idx"},
        ]
        write_field._typeflow_param_field_index_deletes = [
            {"param_name": "box", "field": "refs", "index": 0}
        ]
        write_field._typeflow_param_index_field_deletes = [
            {"param_name": "box", "index": 0, "field": "slot"}
        ]
        write_field._typeflow_param_field_index_field_deletes = [
            {"param_name": "box", "field": "holders", "index": 0, "result_field": "slot"}
        ]
        write_field._typeflow_maybe_param_deletes = ["box"]
        write_field._typeflow_maybe_param_field_deletes = [
            {"param_name": "box", "field": "maybe_value"}
        ]
        write_field._typeflow_maybe_param_index_deletes = [
            {"param_name": "box", "index": 1}
        ]
        write_field._typeflow_maybe_param_field_index_deletes = [
            {"param_name": "box", "field": "maybe_refs", "index": 1}
        ]
        write_field._typeflow_maybe_param_index_field_deletes = [
            {"param_name": "box", "index": 1, "field": "maybe_slot"}
        ]
        write_field._typeflow_maybe_param_field_index_field_deletes = [
            {"param_name": "box", "field": "maybe_holders", "index": 1, "result_field": "maybe_slot"}
        ]
        write_field._typeflow_return_field_writes = {
            "value": "str",
            "inner": {"annotation": "Inner", "fields": {"value": "str"}},
        }
        write_field._typeflow_maybe_return_field_writes = [
            {"field": "fallback", "type": "int64"}
        ]
        write_field._typeflow_global_writes = {"state": "str"}
        write_field._typeflow_maybe_global_writes = {"maybe_state": "int64"}

        adapted_field = adapter.adapt_function(read_field)
        adapted_ref = adapter.adapt_function(read_ref)
        adapted_index = adapter.adapt_function(read_index)
        adapted_static_index = adapter.adapt_function(read_static_index)
        adapted_write = adapter.adapt_function(write_field)

        self.assertEqual(adapted_field.declared_return_param, 0)
        self.assertEqual(adapted_field.declared_return_param_contained, 0)
        self.assertEqual(adapted_field.declared_return_param_field, (0, "value"))
        self.assertEqual(adapted_field.declared_return_param_field_path, (0, ("inner", "value")))
        self.assertEqual(adapted_field.declared_return_param_field_index, (0, ("items",), 0))
        self.assertEqual(adapted_field.declared_return_param_field_index_param, (0, ("items",), 1))
        self.assertEqual(adapted_field.declared_return_param_field_index_param_field, (0, ("items",), 1, ("value",)))
        self.assertEqual(adapted_field.declared_return_param_field_index_field, (0, ("items",), 1, ("value",)))
        self.assertEqual(adapted_field.declared_return_param_contained_field, (0, "item_value"))
        self.assertEqual(adapted_ref.declared_return_deref_param, 0)
        self.assertEqual(adapted_index.declared_return_param_index, (0, Name("idx")))
        self.assertEqual(adapted_static_index.declared_return_param_index, (0, 1))
        self.assertEqual(adapted_index.declared_return_param_index_param, (0, 1))
        self.assertEqual(adapted_index.declared_return_param_index_param_field, (0, 1, ("value",)))
        self.assertEqual(adapted_index.declared_return_param_index_field, (0, 1, ("value",)))
        self.assertIsNotNone(adapted_write.declared_effects)
        self.assertEqual(adapted_write.declared_effects.mutates_params, frozenset({0}))
        self.assertEqual(adapted_write.declared_effects.escapes_params, frozenset({0}))
        self.assertEqual(adapted_write.declared_param_field_writes, {(0, "value"): "str"})
        self.assertEqual(adapted_write.declared_maybe_param_field_writes, {(0, "fallback"): "int64"})
        self.assertEqual(adapted_write.declared_param_index_writes, {(0, 0): "str", (0, Name("idx")): "bool"})
        self.assertEqual(adapted_write.declared_maybe_param_index_writes, {(0, 1): "int64", (0, Name("idx")): "bool"})
        self.assertEqual(adapted_write.declared_param_field_index_writes, {(0, ("refs",), Name("idx")): "str"})
        self.assertEqual(
            adapted_write.declared_maybe_param_field_index_writes,
            {(0, ("maybe_refs",), 1): "int64"},
        )
        self.assertEqual(adapted_write.declared_param_index_field_writes, {(0, Name("idx"), ("slot",)): "str"})
        self.assertEqual(
            adapted_write.declared_maybe_param_index_field_writes,
            {(0, 1, ("maybe_slot",)): "int64"},
        )
        self.assertEqual(
            adapted_write.declared_param_field_index_field_writes,
            {(0, ("holders",), Name("idx"), ("slot",)): "str"},
        )
        self.assertEqual(
            adapted_write.declared_maybe_param_field_index_field_writes,
            {(0, ("maybe_holders",), 1, ("maybe_slot",)): "int64"},
        )
        self.assertEqual(adapted_write.declared_param_contained_field_writes, {(0, "item_value"): "str"})
        self.assertEqual(adapted_write.declared_maybe_param_contained_field_writes, {(0, "item_value"): "str"})
        self.assertEqual(adapted_write.declared_param_field_deletes, frozenset({(0, ("value",))}))
        self.assertEqual(adapted_write.declared_param_index_deletes, frozenset({(0, 0), (0, Name("idx"))}))
        self.assertEqual(adapted_write.declared_param_field_index_deletes, frozenset({(0, ("refs",), 0)}))
        self.assertEqual(adapted_write.declared_param_index_field_deletes, frozenset({(0, 0, ("slot",))}))
        self.assertEqual(
            adapted_write.declared_param_field_index_field_deletes,
            frozenset({(0, ("holders",), 0, ("slot",))}),
        )
        self.assertEqual(adapted_write.declared_maybe_param_deletes, frozenset({0}))
        self.assertEqual(adapted_write.declared_maybe_param_field_deletes, frozenset({(0, ("maybe_value",))}))
        self.assertEqual(adapted_write.declared_maybe_param_index_deletes, frozenset({(0, 1)}))
        self.assertEqual(
            adapted_write.declared_maybe_param_field_index_deletes,
            frozenset({(0, ("maybe_refs",), 1)}),
        )
        self.assertEqual(
            adapted_write.declared_maybe_param_index_field_deletes,
            frozenset({(0, 1, ("maybe_slot",))}),
        )
        self.assertEqual(
            adapted_write.declared_maybe_param_field_index_field_deletes,
            frozenset({(0, ("maybe_holders",), 1, ("maybe_slot",))}),
        )
        self.assertEqual(
            adapted_write.declared_return_field_writes,
            {
                "value": "str",
                "inner": {"annotation": "Inner", "fields": {"value": "str"}},
            },
        )
        self.assertEqual(adapted_write.declared_maybe_return_field_writes, {"fallback": "int64"})
        self.assertEqual(adapted_write.declared_global_writes, {"state": "str"})
        self.assertEqual(adapted_write.declared_maybe_global_writes, {"maybe_state": "int64"})

    def test_adapts_param_child_delete_sidecar_string_shorthand(self):
        adapter = CyHIRAdapter()
        function = hir.HirFunction(
            name="delete_children",
            params=[
                hir.HirParam("box", hir.HirUnresolvedType("Box")),
                hir.HirParam("idx", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
            ],
            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.NONETYPE),
            is_ellipsis_body=True,
        )
        function._typeflow_param_field_deletes = ["box.value"]
        function._typeflow_param_index_deletes = ["box[0]"]
        function._typeflow_param_field_index_deletes = ["box.refs[1]"]
        function._typeflow_param_index_field_deletes = ["box[2].slot"]
        function._typeflow_param_field_index_field_deletes = ["box.holders[3].slot"]
        function._typeflow_maybe_param_index_deletes = ["box[param:idx]"]
        function._typeflow_maybe_param_field_index_deletes = ["box.maybe_refs[param:idx]"]
        function._typeflow_maybe_param_index_field_deletes = ["box[param:idx].maybe_slot"]
        function._typeflow_maybe_param_field_index_field_deletes = ["box.maybe_holders[param:idx].maybe_slot"]
        function._typeflow_maybe_param_field_deletes = {"box.maybe_value": True}

        adapted = adapter.adapt_function(function)

        self.assertEqual(adapted.declared_param_field_deletes, frozenset({(0, ("value",))}))
        self.assertEqual(adapted.declared_param_index_deletes, frozenset({(0, 0)}))
        self.assertEqual(adapted.declared_param_field_index_deletes, frozenset({(0, ("refs",), 1)}))
        self.assertEqual(adapted.declared_param_index_field_deletes, frozenset({(0, 2, ("slot",))}))
        self.assertEqual(
            adapted.declared_param_field_index_field_deletes,
            frozenset({(0, ("holders",), 3, ("slot",))}),
        )
        self.assertEqual(adapted.declared_maybe_param_field_deletes, frozenset({(0, ("maybe_value",))}))
        self.assertEqual(adapted.declared_maybe_param_index_deletes, frozenset({(0, Name("idx"))}))
        self.assertEqual(
            adapted.declared_maybe_param_field_index_deletes,
            frozenset({(0, ("maybe_refs",), Name("idx"))}),
        )
        self.assertEqual(
            adapted.declared_maybe_param_index_field_deletes,
            frozenset({(0, Name("idx"), ("maybe_slot",))}),
        )
        self.assertEqual(
            adapted.declared_maybe_param_field_index_field_deletes,
            frozenset({(0, ("maybe_holders",), Name("idx"), ("maybe_slot",))}),
        )

    def test_adapts_return_summary_sidecar_string_shorthand(self):
        adapter = CyHIRAdapter()
        read_field = hir.HirFunction(
            name="read_field",
            params=[
                hir.HirParam("box", hir.HirUnresolvedType("Box")),
                hir.HirParam("idx", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
            ],
            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
            is_ellipsis_body=True,
        )
        read_field._typeflow_return_param_field = "box.value"
        read_field._typeflow_return_param_field_path = "box.inner.value"
        read_field._typeflow_return_param_field_index = "box.items[0]"
        read_field._typeflow_return_param_field_index_param = "box.items[param:idx]"
        read_field._typeflow_return_param_field_index_param_field = "box.items[param:idx].value"
        read_field._typeflow_return_param_field_index_field = "box.items[1].value"
        read_field._typeflow_return_param_contained_field = "box.item_value"

        read_index = hir.HirFunction(
            name="read_index",
            params=[
                hir.HirParam("items", hir.HirListType(hir.HirUnresolvedType("Box"))),
                hir.HirParam("idx", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
            ],
            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
            is_ellipsis_body=True,
        )
        read_index._typeflow_return_param_index = "items[0]"
        read_index._typeflow_return_param_index_param = "items[param:idx]"
        read_index._typeflow_return_param_index_param_field = "items[param:idx].value"
        read_index._typeflow_return_param_index_field = "items[1].value"

        adapted_field = adapter.adapt_function(read_field)
        adapted_index = adapter.adapt_function(read_index)

        self.assertEqual(adapted_field.declared_return_param_field, (0, "value"))
        self.assertEqual(adapted_field.declared_return_param_field_path, (0, ("inner", "value")))
        self.assertEqual(adapted_field.declared_return_param_field_index, (0, ("items",), 0))
        self.assertEqual(adapted_field.declared_return_param_field_index_param, (0, ("items",), 1))
        self.assertEqual(adapted_field.declared_return_param_field_index_param_field, (0, ("items",), 1, ("value",)))
        self.assertEqual(adapted_field.declared_return_param_field_index_field, (0, ("items",), 1, ("value",)))
        self.assertEqual(adapted_field.declared_return_param_contained_field, (0, "item_value"))
        self.assertEqual(adapted_index.declared_return_param_index, (0, 0))
        self.assertEqual(adapted_index.declared_return_param_index_param, (0, 1))
        self.assertEqual(adapted_index.declared_return_param_index_param_field, (0, 1, ("value",)))
        self.assertEqual(adapted_index.declared_return_param_index_field, (0, 1, ("value",)))

    def test_adapts_resolved_import_overload_alias_call_as_static_call(self):
        adapter = CyHIRAdapter()
        target = hir.HirFunction(
            name="lib__foo",
            params=[hir.HirParam("x", hir.HirPrimitiveType(hir.PrimitiveKind.STR))],
            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
            body=[hir.HirReturn(hir.HirLiteral(10, "int"))],
        )
        target.source_name = "foo"
        callee = hir.HirNameRef("aliased_foo", resolved_def=target)
        callee.resolved_type = hir.HirFuncType(
            params=[hir.HirPrimitiveType(hir.PrimitiveKind.STR)],
            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
        )
        call = hir.HirCall(callee, [hir.HirLiteral("x", "str")])
        call.resolved_func = target

        result = TypeFlowEngine(functions=(adapter.adapt_function(target),)).analyze_cfg(
            adapter.adapt_module_body([hir.HirReturn(call)])
        )

        self.assertEqual(result.return_type, "int64")

    def test_adapts_imported_dependency_function_call_as_qualified_static_call(self):
        adapter = CyHIRAdapter()
        target = hir.HirFunction(
            name="inc",
            params=[hir.HirParam("x", hir.HirPrimitiveType(hir.PrimitiveKind.INT64))],
            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
            body=[hir.HirReturn(hir.HirBinOp("+", hir.HirNameRef("x"), hir.HirLiteral(1, "int")))],
        )
        target.provenance.origin_module_name = "dep"
        target.provenance.imported_dependency = True
        callee = hir.HirNameRef("inc", resolved_def=target)
        callee.resolved_type = hir.HirFuncType(
            params=[hir.HirPrimitiveType(hir.PrimitiveKind.INT64)],
            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
        )
        call = hir.HirCall(callee, [hir.HirLiteral(41, "int")])
        call.resolved_func = target

        result = TypeFlowEngine(
            modules=(ModuleDef(name="dep", functions=(adapter.adapt_function(target),)), ModuleDef(name="app", imports=("dep",))),
        ).analyze_module(
            "app",
            adapter.adapt_module_body([hir.HirReturn(call)]),
        )

        self.assertEqual(result.return_type, "int64")

    def test_adapts_resolved_local_function_call_as_callable_value(self):
        adapter = CyHIRAdapter()
        target = hir.HirFunction(
            name="add",
            params=[
                hir.HirParam("a", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                hir.HirParam("b", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
            ],
            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
            body=[hir.HirReturn(hir.HirBinOp("+", hir.HirNameRef("a"), hir.HirNameRef("b")))],
        )
        callee = hir.HirNameRef("add", resolved_def=target)
        callee.resolved_type = hir.HirFuncType(
            params=[
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
            ],
            return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
        )
        call = hir.HirCall(callee, [hir.HirLiteral(10, "int"), hir.HirLiteral(32, "int")])
        call.resolved_func = target

        result = TypeFlowEngine().analyze_cfg(
            adapter.adapt_stmts([target, hir.HirReturn(call)])
        )

        self.assertEqual(result.return_type, "int64")

    def test_adapts_class_alias_sidecar_for_constructor_and_annotation(self):
        adapter = CyHIRAdapter()
        dog = hir.HirClass(
            name="Dog",
            members=[hir.HirVarDecl("score", hir.HirPrimitiveType(hir.PrimitiveKind.INT64))],
        )
        alias_decl = hir.HirVarDecl("DogAlias", initializer=hir.HirNameRef("Dog", resolved_def=dog))
        alias_decl.class_alias_target = dog

        result = TypeFlowEngine(classes=(adapter.adapt_class(dog),)).analyze_cfg(
            adapter.adapt_module_body(
                [
                    alias_decl,
                    hir.HirVarDecl(
                        "first",
                        initializer=hir.HirCall(
                            hir.HirNameRef("DogAlias", resolved_def=alias_decl),
                            [],
                        ),
                    ),
                    hir.HirVarDecl(
                        "second",
                        hir.HirUnresolvedType("DogAlias"),
                        initializer=hir.HirNewExpr(hir.HirUnresolvedType("Dog")),
                    ),
                    hir.HirAssign(
                        hir.HirAttr(hir.HirNameRef("first"), "score"),
                        hir.HirLiteral(6, "int"),
                    ),
                    hir.HirAssign(
                        hir.HirAttr(hir.HirNameRef("second"), "score"),
                        hir.HirLiteral(7, "int"),
                    ),
                    hir.HirReturn(
                        hir.HirBinOp(
                            "+",
                            hir.HirAttr(hir.HirNameRef("first"), "score"),
                            hir.HirAttr(hir.HirNameRef("second"), "score"),
                        )
                    ),
                ]
            )
        )

        self.assertEqual(result.return_type, "int64")

    def test_adapts_local_type_alias_statement_for_annotation(self):
        adapter = CyHIRAdapter()

        result = TypeFlowEngine().analyze_cfg(
            adapter.adapt_module_body(
                [
                    hir.HirTypeAlias("Text", hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
                    hir.HirVarDecl(
                        "value",
                        hir.HirUnresolvedType("Text"),
                        initializer=hir.HirLiteral("ready", "str"),
                    ),
                    hir.HirReturn(hir.HirNameRef("value")),
                ]
            )
        )

        self.assertEqual(result.return_type, "str")

    def test_rejects_unsupported_assignment_target(self):
        adapter = CyHIRAdapter()

        with self.assertRaises(UnsupportedHIRNode):
            adapter.adapt_stmt(
                hir.HirAssign(
                    hir.HirCall(hir.HirNameRef("make_ref"), []),
                    hir.HirLiteral(1, "int"),
                )
            )

    def test_adapts_hir_pass_to_typeflow_pass(self):
        self.assertEqual(CyHIRAdapter().adapt_stmt(hir.HirPass()), Pass())


if __name__ == "__main__":
    unittest.main()
