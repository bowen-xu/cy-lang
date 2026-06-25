import types
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cyc import build_backend


class RecordingProfiler:
    def __init__(self):
        self.events = []

    def event(self, name, **meta):
        self.events.append((name, meta))


class BuildBackendTests(unittest.TestCase):
    def test_in_process_linker_capability_reports_missing_lljit(self):
        profiler = RecordingProfiler()
        with mock.patch("cyc.build_backend.load_lljit", side_effect=ModuleNotFoundError("no lljit")):
            report = build_backend.check_in_process_linker_capabilities(profiler=profiler)

        self.assertFalse(report.available)
        self.assertEqual(report.missing, ("lljit",))
        self.assertIn("ModuleNotFoundError", report.message)
        self.assertEqual(report.artifact_kind, "executable")
        self.assertEqual(profiler.events[0][0], "build.linker.capabilities")
        self.assertFalse(profiler.events[0][1]["available"])
        self.assertEqual(profiler.events[0][1]["artifact_kind"], "executable")
        self.assertTrue(profiler.events[0][1]["strict_no_external_linker"])
        self.assertFalse(profiler.events[0][1]["external_tool_subprocess"])

    def test_in_process_linker_capability_reports_missing_capability_api(self):
        profiler = RecordingProfiler()
        with mock.patch("cyc.build_backend.load_lljit", return_value=types.SimpleNamespace()):
            report = build_backend.check_in_process_linker_capabilities(profiler=profiler)

        self.assertFalse(report.available)
        self.assertEqual(report.missing, ("executable_linker_capabilities",))
        self.assertIn("does not expose executable linker capabilities", report.message)
        self.assertEqual(profiler.events[0][1]["missing"], ["executable_linker_capabilities"])
        self.assertEqual(profiler.events[0][1]["artifact_kind"], "executable")

    def test_shared_library_linker_capability_reports_missing_capability_api(self):
        profiler = RecordingProfiler()
        with mock.patch("cyc.build_backend.load_lljit", return_value=types.SimpleNamespace()):
            report = build_backend.check_in_process_shared_library_linker_capabilities(profiler=profiler)

        self.assertFalse(report.available)
        self.assertEqual(report.artifact_kind, "shared-library")
        self.assertEqual(report.missing, ("shared_library_linker_capabilities",))
        self.assertIn("does not expose shared-library linker capabilities", report.message)
        self.assertEqual(profiler.events[0][1]["missing"], ["shared_library_linker_capabilities"])
        self.assertEqual(profiler.events[0][1]["artifact_kind"], "shared-library")

    def test_in_process_linker_capability_reports_native_unavailable(self):
        native_report = types.SimpleNamespace(
            available=False,
            backend="lljit",
            missing=("link_executable", "in_process_lld"),
            message="missing LLD",
            details={
                "lld_config_found": False,
                "lld_headers_found": False,
                "lld_link_libraries_found": False,
            },
        )
        fake_lljit = types.SimpleNamespace(executable_linker_capabilities=mock.Mock(return_value=native_report))
        profiler = RecordingProfiler()
        with mock.patch("cyc.build_backend.load_lljit", return_value=fake_lljit):
            report = build_backend.check_in_process_linker_capabilities(profiler=profiler)

        self.assertFalse(report.available)
        self.assertEqual(report.missing, ("link_executable", "in_process_lld"))
        self.assertEqual(report.message, "missing LLD")
        self.assertEqual(report.artifact_kind, "executable")
        self.assertEqual(report.details["lld_config_found"], False)
        self.assertEqual(report.details["lld_headers_found"], False)
        self.assertIn("LLJIT_LLD_ROOT", report.diagnostic_hint)
        self.assertTrue(report.strict_no_external_linker)
        self.assertEqual(profiler.events[0][1]["missing"], ["link_executable", "in_process_lld"])
        self.assertEqual(profiler.events[0][1]["details"]["lld_link_libraries_found"], False)
        self.assertIn("LLJIT_LLD_ROOT", profiler.events[0][1]["diagnostic_hint"])
        self.assertTrue(profiler.events[0][1]["strict_no_external_linker"])
        self.assertFalse(profiler.events[0][1]["external_tool_subprocess"])

    def test_shared_library_linker_capability_reports_native_unavailable(self):
        native_report = types.SimpleNamespace(
            available=False,
            backend="lljit",
            missing=("link_shared_library", "in_process_lld"),
            message="missing LLD",
            details={
                "lld_config_found": False,
                "lld_headers_found": False,
                "lld_link_libraries_found": False,
            },
        )
        fake_lljit = types.SimpleNamespace(shared_library_linker_capabilities=mock.Mock(return_value=native_report))
        profiler = RecordingProfiler()
        with mock.patch("cyc.build_backend.load_lljit", return_value=fake_lljit):
            report = build_backend.check_in_process_shared_library_linker_capabilities(profiler=profiler)

        self.assertFalse(report.available)
        self.assertEqual(report.artifact_kind, "shared-library")
        self.assertEqual(report.missing, ("link_shared_library", "in_process_lld"))
        self.assertEqual(report.message, "missing LLD")
        self.assertEqual(report.details["lld_config_found"], False)
        self.assertIn("LLJIT_LLD_ROOT", report.diagnostic_hint)
        self.assertEqual(profiler.events[0][1]["missing"], ["link_shared_library", "in_process_lld"])
        self.assertEqual(profiler.events[0][1]["details"]["lld_headers_found"], False)
        self.assertIn("LLJIT_LLD_ROOT", profiler.events[0][1]["diagnostic_hint"])
        self.assertEqual(profiler.events[0][1]["artifact_kind"], "shared-library")

    def test_in_process_linker_capability_accepts_future_linker_api(self):
        native_report = types.SimpleNamespace(
            available=True,
            backend="lljit",
            missing=(),
            message="ok",
            details={"lld_config_found": True},
        )
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "liblljit_cy_support_runtime.a"
            archive.write_bytes(b"!<arch>\n")
            fake_lljit = types.SimpleNamespace(
                executable_linker_capabilities=mock.Mock(return_value=native_report),
                cy_support_runtime_link_artifacts=mock.Mock(return_value=(str(archive),)),
            )
            with mock.patch("cyc.build_backend.load_lljit", return_value=fake_lljit):
                report = build_backend.check_in_process_linker_capabilities()

        self.assertTrue(report.available)
        self.assertEqual(report.missing, ())
        self.assertEqual(report.message, "ok")
        self.assertEqual(report.details["lld_config_found"], True)
        self.assertEqual(report.details["support_runtime_archive_found"], True)
        self.assertEqual(report.details["support_runtime_archive_path"], str(archive))
        self.assertEqual(report.diagnostic_hint, "")
        self.assertEqual(report.artifact_kind, "executable")
        self.assertTrue(report.strict_no_external_linker)

    def test_in_process_linker_capability_requires_support_runtime_archive(self):
        native_report = types.SimpleNamespace(
            available=True,
            backend="lljit",
            missing=(),
            message="ok",
            details={"lld_config_found": True},
        )
        fake_lljit = types.SimpleNamespace(
            executable_linker_capabilities=mock.Mock(return_value=native_report),
            cy_support_runtime_link_artifacts=mock.Mock(return_value=()),
        )
        with mock.patch("cyc.build_backend.load_lljit", return_value=fake_lljit):
            report = build_backend.check_in_process_linker_capabilities()

        self.assertFalse(report.available)
        self.assertEqual(report.missing, ("cy_support_runtime_archive",))
        self.assertEqual(report.details["support_runtime_archive_found"], False)
        self.assertIn("liblljit_cy_support_runtime.a", report.diagnostic_hint)

    def test_shared_library_linker_capability_accepts_future_linker_api(self):
        native_report = types.SimpleNamespace(
            available=True,
            backend="lljit",
            missing=(),
            message="ok",
        )
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "liblljit_cy_support_runtime.a"
            archive.write_bytes(b"!<arch>\n")
            fake_lljit = types.SimpleNamespace(
                shared_library_linker_capabilities=mock.Mock(return_value=native_report),
                cy_support_runtime_archive_path=mock.Mock(return_value=str(archive)),
            )
            with mock.patch("cyc.build_backend.load_lljit", return_value=fake_lljit):
                report = build_backend.check_in_process_shared_library_linker_capabilities()

        self.assertTrue(report.available)
        self.assertEqual(report.artifact_kind, "shared-library")
        self.assertEqual(report.missing, ())
        self.assertEqual(report.message, "ok")
        self.assertEqual(report.details["support_runtime_archive_found"], True)

    def test_require_in_process_linker_raises_contextual_error(self):
        native_report = types.SimpleNamespace(
            available=False,
            backend="lljit",
            missing=("link_executable",),
            message="missing linker",
            details={
                "lld_config_found": False,
                "lld_headers_found": False,
                "lld_link_libraries_found": False,
            },
        )
        fake_lljit = types.SimpleNamespace(executable_linker_capabilities=mock.Mock(return_value=native_report))
        with mock.patch("cyc.build_backend.load_lljit", return_value=fake_lljit):
            with self.assertRaisesRegex(RuntimeError, "LLJIT_LLD_ROOT"):
                build_backend.require_in_process_linker(context="cy build")

    def test_require_in_process_shared_library_linker_raises_contextual_error(self):
        native_report = types.SimpleNamespace(
            available=False,
            backend="lljit",
            missing=("link_shared_library",),
            message="missing linker",
            details={
                "lld_config_found": False,
                "lld_headers_found": False,
                "lld_link_libraries_found": False,
            },
        )
        fake_lljit = types.SimpleNamespace(shared_library_linker_capabilities=mock.Mock(return_value=native_report))
        with mock.patch("cyc.build_backend.load_lljit", return_value=fake_lljit):
            with self.assertRaisesRegex(RuntimeError, "LLJIT_LLD_ROOT"):
                build_backend.require_in_process_shared_library_linker(context="cy build")

    def test_link_executable_in_process_rejects_source_inputs(self):
        profiler = RecordingProfiler()
        with self.assertRaisesRegex(RuntimeError, "cannot compile C\\+\\+ source inputs"):
            build_backend.link_executable_in_process(
                "main.o",
                "program",
                extra_sources=["runner.cpp"],
                profiler=profiler,
            )

        self.assertEqual(profiler.events[0][0], "build.linker.capabilities")
        self.assertEqual(profiler.events[0][1]["missing"], ["source_compilation"])
        self.assertEqual(profiler.events[0][1]["artifact_kind"], "executable")
        self.assertTrue(profiler.events[0][1]["strict_no_external_linker"])

    def test_link_shared_library_in_process_rejects_source_inputs(self):
        profiler = RecordingProfiler()
        with self.assertRaisesRegex(RuntimeError, "cannot compile C\\+\\+ source inputs"):
            build_backend.link_shared_library_in_process(
                "main.o",
                "libmain.dylib",
                extra_sources=["runtime.cpp"],
                profiler=profiler,
            )

        self.assertEqual(profiler.events[0][0], "build.linker.capabilities")
        self.assertEqual(profiler.events[0][1]["missing"], ["source_compilation"])
        self.assertEqual(profiler.events[0][1]["artifact_kind"], "shared-library")
        self.assertTrue(profiler.events[0][1]["strict_no_external_linker"])
        self.assertFalse(profiler.events[0][1]["external_tool_subprocess"])

    def test_link_executable_in_process_calls_future_lljit_api(self):
        native_report = types.SimpleNamespace(
            available=True,
            backend="lljit",
            missing=(),
            message="ok",
        )
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "liblljit_cy_support_runtime.a"
            archive.write_bytes(b"!<arch>\n")
            fake_lljit = types.SimpleNamespace(
                executable_linker_capabilities=mock.Mock(return_value=native_report),
                cy_support_runtime_link_artifacts=mock.Mock(return_value=(str(archive),)),
                link_executable=mock.Mock(),
            )
            with mock.patch("cyc.build_backend.load_lljit", return_value=fake_lljit):
                build_backend.link_executable_in_process(
                    "main.o",
                    "program",
                    extra_objects=["dep.o"],
                )

        fake_lljit.link_executable.assert_called_once_with(
            "main.o",
            "program",
            extra_objects=["dep.o", str(archive)],
        )

    def test_link_shared_library_in_process_calls_future_lljit_api(self):
        native_report = types.SimpleNamespace(
            available=True,
            backend="lljit",
            missing=(),
            message="ok",
        )
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "liblljit_cy_support_runtime.a"
            archive.write_bytes(b"!<arch>\n")
            fake_lljit = types.SimpleNamespace(
                shared_library_linker_capabilities=mock.Mock(return_value=native_report),
                cy_support_runtime_link_artifacts=mock.Mock(return_value=(str(archive),)),
                link_shared_library=mock.Mock(),
            )
            with mock.patch("cyc.build_backend.load_lljit", return_value=fake_lljit):
                build_backend.link_shared_library_in_process(
                    "main.o",
                    "libmain.dylib",
                    extra_objects=["dep.o"],
                )

        fake_lljit.link_shared_library.assert_called_once_with(
            "main.o",
            "libmain.dylib",
            extra_objects=["dep.o", str(archive)],
        )

    def test_create_static_archive_in_process_rejects_empty_inputs(self):
        profiler = RecordingProfiler()
        with self.assertRaisesRegex(RuntimeError, "at least one object"):
            build_backend.create_static_archive_in_process("libempty.a", [], profiler=profiler)

        self.assertEqual(profiler.events[0][0], "build.archive.capabilities")
        self.assertEqual(profiler.events[0][1]["missing"], ["object_inputs"])
        self.assertFalse(profiler.events[0][1]["external_tool_subprocess"])

    def test_create_static_archive_in_process_reports_missing_lljit_api(self):
        profiler = RecordingProfiler()
        with mock.patch("cyc.build_backend.load_lljit", return_value=types.SimpleNamespace()):
            with self.assertRaisesRegex(RuntimeError, "does not expose static archive creation"):
                build_backend.create_static_archive_in_process("libmain.a", ["main.o"], profiler=profiler)

        self.assertEqual(profiler.events[0][0], "build.archive.capabilities")
        self.assertEqual(profiler.events[0][1]["missing"], ["create_static_archive"])
        self.assertFalse(profiler.events[0][1]["external_tool_subprocess"])

    def test_create_static_archive_in_process_calls_lljit_api(self):
        fake_lljit = types.SimpleNamespace(create_static_archive=mock.Mock(return_value=123))
        profiler = RecordingProfiler()
        with mock.patch("cyc.build_backend.load_lljit", return_value=fake_lljit):
            size = build_backend.create_static_archive_in_process(
                "libmain.a",
                ["main.o", "dep.o"],
                profiler=profiler,
            )

        self.assertEqual(size, 123)
        fake_lljit.create_static_archive.assert_called_once_with("libmain.a", ["main.o", "dep.o"])
        self.assertEqual(profiler.events[0][0], "build.archive.capabilities")
        self.assertTrue(profiler.events[0][1]["available"])
        self.assertFalse(profiler.events[0][1]["external_tool_subprocess"])


if __name__ == "__main__":
    unittest.main()
