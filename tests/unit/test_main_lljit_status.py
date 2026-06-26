import json
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest import mock

from cyc import main as cy_main


def _status(*, complete: bool) -> dict:
    blockers = [] if complete else [
        {
            "gap": "in_process_executable_linker",
            "message": "in-process executable linking is not implemented",
            "diagnostic_hint": "install LLD",
        },
        {
            "gap": "in_process_shared_library_linker",
            "message": "in-process shared-library linking is not implemented",
            "diagnostic_hint": "install LLD",
        },
    ]
    linker_details = {
        "available": complete,
        "missing": [] if complete else ["link_executable", "in_process_lld"],
        "message": "ok" if complete else "missing LLD",
        "diagnostic_hint": "" if complete else "install LLD",
        "planned_args": [
            "ld64.lld",
            "-arch",
            "arm64",
            "-o",
            "program",
            "main.o",
            "/tmp/liblljit_cy_support_runtime.a",
        ],
        "details": {
            "lld_config_found": complete,
            "lld_headers_found": complete,
            "lld_link_libraries_found": complete,
            "macho_lld_linker_found": complete,
            "lld_library_dir": "/lld/lib",
            "darwin_arch": "arm64",
            "macos_sysroot": "/SDK",
            "cxx_standard_library": "c++",
            "clang_rt_osx_library": "/SDK/usr/lib/libclang_rt.osx.a",
            "support_runtime_archive_found": True,
            "support_runtime_archive_path": "/tmp/liblljit_cy_support_runtime.a",
            "support_runtime_archive_count": 1,
        },
    }
    return {
        "source_audit": {"total": 0},
        "external_build_tools": {"total": 0},
        "producer_ir_surface": {"total": 0},
        "support_ir_hot_path": {"total": 0},
        "support_ir_file_references": {"total": 0},
        "support_ir_cache_api": {"total": 0},
        "capabilities": {
            "build_executable_linker": linker_details,
            "build_shared_library_linker": {
                **linker_details,
                "missing": [] if complete else ["link_shared_library", "in_process_lld"],
            },
        },
        "gates": {
            "runtime_backend_ready": True,
            "eh_available": True,
            "executable_linker_available": complete,
            "shared_library_linker_available": complete,
        },
        "completion": {
            "complete": complete,
            "progress": {
                "completed": 10 if complete else 8,
                "total": 10,
                "percent": 100.0 if complete else 80.0,
                "items": {},
            },
            "remaining_major_gaps": [] if complete else [
                "in_process_executable_linker",
                "in_process_shared_library_linker",
            ],
            "blockers": blockers,
        },
    }


class MainLLJITStatusTests(unittest.TestCase):
    def test_show_lljit_status_prints_human_summary(self):
        with mock.patch(
            "tools.audit_cy_lljit_backend.cy_lljit_migration_status_dict",
            return_value=_status(complete=False),
        ):
            stdout = StringIO()
            with redirect_stdout(stdout):
                exit_code = cy_main.show_lljit_status()

        output = stdout.getvalue()
        self.assertEqual(exit_code, 0)
        self.assertIn("Cy LLJIT migration status", output)
        self.assertIn("complete: false", output)
        self.assertIn("verified progress: 8/10 gates (80.0%)", output)
        self.assertIn("runtime_backend_ready: true", output)
        self.assertIn("in_process_executable_linker", output)
        self.assertIn("hint: install LLD", output)

    def test_show_lljit_status_json_output(self):
        with mock.patch(
            "tools.audit_cy_lljit_backend.cy_lljit_migration_status_dict",
            return_value=_status(complete=True),
        ):
            stdout = StringIO()
            with redirect_stdout(stdout):
                exit_code = cy_main.show_lljit_status(json_output=True, enforce_complete=True)

        data = json.loads(stdout.getvalue())
        self.assertEqual(exit_code, 0)
        self.assertTrue(data["completion"]["complete"])
        self.assertEqual(data["completion"]["remaining_major_gaps"], [])

    def test_show_lljit_status_prints_producer_plan_when_requested(self):
        with mock.patch(
            "tools.audit_cy_lljit_backend.cy_lljit_migration_status_dict",
            return_value=_status(complete=False),
        ), mock.patch(
            "tools.audit_cy_lljit_backend.scan_producer_ir_surface",
            return_value=("use",),
        ) as scan, mock.patch(
            "tools.audit_cy_lljit_backend.producer_ir_migration_plan_dict",
            return_value={"total": 1},
        ) as plan, mock.patch(
            "tools.audit_cy_lljit_backend.format_producer_ir_migration_plan",
            return_value="Producer IR shim migration plan:\n  top",
        ) as fmt:
            stdout = StringIO()
            with redirect_stdout(stdout):
                exit_code = cy_main.show_lljit_status(producer_plan=True, producer_plan_top_files=2)

        self.assertEqual(exit_code, 0)
        self.assertIn("Producer IR shim migration plan:", stdout.getvalue())
        scan.assert_called_once()
        plan.assert_called_once()
        fmt.assert_called_once_with({"total": 1}, top_files=2)

    def test_show_lljit_status_prints_linker_details_when_requested(self):
        with mock.patch(
            "tools.audit_cy_lljit_backend.cy_lljit_migration_status_dict",
            return_value=_status(complete=False),
        ):
            stdout = StringIO()
            with redirect_stdout(stdout):
                exit_code = cy_main.show_lljit_status(linker_details=True)

        output = stdout.getvalue()
        self.assertEqual(exit_code, 0)
        self.assertIn("in-process linker details:", output)
        self.assertIn("executable:", output)
        self.assertIn("missing: link_executable, in_process_lld", output)
        self.assertIn("lld_config_found: false", output)
        self.assertIn("lld_library_dir: /lld/lib", output)
        self.assertIn("cxx_standard_library: c++", output)
        self.assertIn("clang_rt_osx_library: /SDK/usr/lib/libclang_rt.osx.a", output)
        self.assertIn("support_runtime_archive_found: true", output)
        self.assertIn("support_runtime_archive_path: /tmp/liblljit_cy_support_runtime.a", output)
        self.assertIn("planned_args: ld64.lld -arch arm64 -o program main.o", output)
        self.assertIn("/tmp/liblljit_cy_support_runtime.a", output)

    def test_show_lljit_status_enforce_complete_fails_when_incomplete(self):
        with mock.patch(
            "tools.audit_cy_lljit_backend.cy_lljit_migration_status_dict",
            return_value=_status(complete=False),
        ):
            stdout = StringIO()
            with redirect_stdout(stdout):
                exit_code = cy_main.show_lljit_status(enforce_complete=True)

        self.assertEqual(exit_code, 1)
        self.assertIn("complete: false", stdout.getvalue())

    def test_main_dispatches_lljit_status(self):
        with mock.patch.object(
            sys,
            "argv",
            ["cy", "lljit-status", "--json", "--enforce-complete", "--producer-plan", "--producer-plan-top-files", "3"],
        ):
            with mock.patch("cyc.main.show_lljit_status", return_value=7) as show:
                with self.assertRaises(SystemExit) as raised:
                    cy_main.main()

        self.assertEqual(raised.exception.code, 7)
        show.assert_called_once_with(
            json_output=True,
            enforce_complete=True,
            producer_plan=True,
            producer_plan_top_files=3,
            linker_details=False,
        )

    def test_main_dispatches_lljit_status_linker_details(self):
        with mock.patch.object(sys, "argv", ["cy", "lljit-status", "--linker-details"]):
            with mock.patch("cyc.main.show_lljit_status", return_value=0) as show:
                with self.assertRaises(SystemExit) as raised:
                    cy_main.main()

        self.assertEqual(raised.exception.code, 0)
        show.assert_called_once_with(
            json_output=False,
            enforce_complete=False,
            producer_plan=False,
            producer_plan_top_files=10,
            linker_details=True,
        )

    def test_main_dispatches_lljit_status_producer_plan_top_files_equals_form(self):
        with mock.patch.object(sys, "argv", ["cy", "lljit-status", "--producer-plan-top-files=4"]):
            with mock.patch("cyc.main.show_lljit_status", return_value=0) as show:
                with self.assertRaises(SystemExit) as raised:
                    cy_main.main()

        self.assertEqual(raised.exception.code, 0)
        show.assert_called_once_with(
            json_output=False,
            enforce_complete=False,
            producer_plan=False,
            producer_plan_top_files=4,
            linker_details=False,
        )

    def test_main_rejects_unknown_lljit_status_arg(self):
        with mock.patch.object(sys, "argv", ["cy", "lljit-status", "--bad"]):
            stderr = StringIO()
            with redirect_stdout(StringIO()):
                with mock.patch("sys.stderr", stderr):
                    with self.assertRaises(SystemExit) as raised:
                        cy_main.main()

        self.assertEqual(raised.exception.code, 1)
        self.assertIn("lljit-status expects only", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
