import os
import tempfile
import unittest
from unittest import mock

from cyc.build_backend import CyBuildLinkCapabilityReport
from cyc import main as cy_main
from cyc import support


def _touch_source(directory: str) -> str:
    """Return an empty input file; the build itself is mocked away."""

    source = os.path.join(directory, "main.cy")
    with open(source, "w"):
        pass
    return source


class BuildEmitModeTests(unittest.TestCase):
    def test_compile_to_object_links_and_emits_native_object(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            output = f"{tmpdir}/main.o"
            with (
                mock.patch("cyc.support.link_support_into_module", return_value="linked-ir") as link,
                mock.patch("cyc.support.emit_object") as emit,
            ):
                result = support.compile_to_object(
                    "main.cy",
                    output,
                    main_ir="main-ir",
                    dependency_ir_modules=("dep-ir",),
                    interface_abi_materialization_ir_modules=("abi-ir",),
                    interface_abi_ir_modules=("decl-ir",),
                    opt_level=2,
                )

        self.assertEqual(result, output)
        link.assert_called_once_with(
            "main-ir",
            dependency_ir_modules=("dep-ir",),
            interface_abi_materialization_ir_modules=["abi-ir"],
            interface_abi_ir_modules=("decl-ir",),
            opt_level=2,
            profiler=mock.ANY,
        )
        emit.assert_called_once_with("linked-ir", output, opt_level=2)

    def test_compile_to_static_archive_archives_main_and_dependency_objects(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            archive = f"{tmpdir}/libmain.a"
            dependency = f"{tmpdir}/dep.o"
            with open(dependency, "wb") as f:
                f.write(b"dep")
            with (
                mock.patch("cyc.support.compile_to_object", return_value=f"{tmpdir}/main.o") as compile_object,
                mock.patch("cyc.support.create_static_archive_in_process", return_value=123) as create_archive,
            ):
                result = support.compile_to_static_archive(
                    "main.cy",
                    archive,
                    main_ir="main-ir",
                    dependency_object_paths=(dependency,),
                    opt_level=1,
                )

        self.assertEqual(result, archive)
        compile_object.assert_called_once()
        self.assertEqual(compile_object.call_args.args[0], "main.cy")
        main_object = compile_object.call_args.args[1]
        self.assertTrue(main_object.startswith(f"{tmpdir}/.build-archive-"))
        self.assertTrue(main_object.endswith("/main.o"))
        create_archive.assert_called_once_with(
            archive,
            (main_object, dependency),
            profiler=mock.ANY,
        )

    def test_build_file_routes_object_emit_mode(self):
        with (
            mock.patch("cyc.compiler.compile_file", return_value="main-ir"),
            mock.patch("cyc.support.compile_to_object", return_value="/tmp/main.o") as compile_object,
            mock.patch("cyc.main._dependency_source_import_artifacts", return_value=cy_main.DependencySourceArtifacts()),
            mock.patch("cyc.main._dependency_source_artifacts", return_value=cy_main.DependencySourceArtifacts()),
            mock.patch("builtins.print"),
        ):
            cy_main.build_file("main.cy", "main.o", emit="object", opt_level=2)

        compile_object.assert_called_once()
        self.assertEqual(compile_object.call_args.args[:2], ("main.cy", "main.o"))
        self.assertEqual(compile_object.call_args.kwargs["main_ir"], "main-ir")
        self.assertEqual(compile_object.call_args.kwargs["opt_level"], 2)

    def test_build_file_routes_static_archive_emit_mode_with_dependency_objects(self):
        link_inputs = cy_main.LinkInputPaths(dependency_object_paths=("dep.o",))
        with (
            mock.patch("cyc.compiler.compile_file", return_value="main-ir"),
            mock.patch("cyc.main._dependency_object_abi_irs", return_value=[]),
            mock.patch("cyc.support.compile_to_static_archive", return_value="/tmp/libmain.a") as compile_archive,
            mock.patch("cyc.main._dependency_source_import_artifacts", return_value=cy_main.DependencySourceArtifacts()),
            mock.patch("cyc.main._dependency_source_artifacts", return_value=cy_main.DependencySourceArtifacts()),
            mock.patch("builtins.print"),
        ):
            cy_main.build_file(
                "main.cy",
                "libmain.a",
                emit="static-archive",
                link_inputs=link_inputs,
            )

        compile_archive.assert_called_once()
        self.assertEqual(compile_archive.call_args.args[:2], ("main.cy", "libmain.a"))
        self.assertEqual(compile_archive.call_args.kwargs["dependency_object_paths"], ("dep.o",))

    def test_build_file_executable_preflights_linker_before_compiling(self):
        with (
            mock.patch("cyc.build_backend.require_in_process_linker", side_effect=RuntimeError("missing linker")),
            mock.patch("cyc.compiler.compile_file") as compile_file,
            mock.patch("cyc.main._dependency_source_import_artifacts") as import_artifacts,
            mock.patch("cyc.main._dependency_source_artifacts") as source_artifacts,
            mock.patch("sys.stderr"),
        ):
            with self.assertRaises(SystemExit):
                cy_main.build_file("main.cy", "main", emit="executable")

        compile_file.assert_not_called()
        import_artifacts.assert_not_called()
        source_artifacts.assert_not_called()

    def test_build_file_shared_library_preflights_linker_before_compiling(self):
        with (
            mock.patch(
                "cyc.build_backend.require_in_process_shared_library_linker",
                side_effect=RuntimeError("missing shared linker"),
            ),
            mock.patch("cyc.compiler.compile_file") as compile_file,
            mock.patch("cyc.main._dependency_source_import_artifacts") as import_artifacts,
            mock.patch("cyc.main._dependency_source_artifacts") as source_artifacts,
            mock.patch("sys.stderr"),
        ):
            with self.assertRaises(SystemExit):
                cy_main.build_file("main.cy", "libmain.dylib", emit="shared-library")

        compile_file.assert_not_called()
        import_artifacts.assert_not_called()
        source_artifacts.assert_not_called()

    def test_build_file_passes_prechecked_linker_to_compile_to_exe(self):
        report = CyBuildLinkCapabilityReport(
            available=True,
            backend="lljit",
            missing=(),
            message="ok",
        )
        with (
            mock.patch("cyc.build_backend.require_in_process_linker", return_value=report) as require_linker,
            mock.patch("cyc.compiler.compile_file", return_value="main-ir"),
            mock.patch("cyc.support.compile_to_exe", return_value="/tmp/main") as compile_exe,
            mock.patch("cyc.main._dependency_source_import_artifacts", return_value=cy_main.DependencySourceArtifacts()),
            mock.patch("cyc.main._dependency_source_artifacts", return_value=cy_main.DependencySourceArtifacts()),
            mock.patch("builtins.print"),
        ):
            cy_main.build_file("main.cy", "main", emit="executable")

        require_linker.assert_called_once()
        compile_exe.assert_called_once()
        self.assertIs(compile_exe.call_args.kwargs["linker_capability"], report)

    def test_build_file_passes_prechecked_shared_linker_to_compile_to_shared_library(self):
        report = CyBuildLinkCapabilityReport(
            available=True,
            backend="lljit",
            missing=(),
            message="ok",
            artifact_kind="shared-library",
        )
        with (
            mock.patch("cyc.build_backend.require_in_process_shared_library_linker", return_value=report) as require_linker,
            mock.patch("cyc.compiler.compile_file", return_value="main-ir"),
            mock.patch("cyc.support.compile_to_shared_library", return_value="/tmp/libmain.dylib") as compile_shared,
            mock.patch("cyc.main._dependency_source_import_artifacts", return_value=cy_main.DependencySourceArtifacts()),
            mock.patch("cyc.main._dependency_source_artifacts", return_value=cy_main.DependencySourceArtifacts()),
            mock.patch("builtins.print"),
        ):
            cy_main.build_file("main.cy", "libmain.dylib", emit="shared-library")

        require_linker.assert_called_once()
        compile_shared.assert_called_once()
        self.assertIs(compile_shared.call_args.kwargs["linker_capability"], report)

    def test_compile_to_exe_rejects_unavailable_preflight_report(self):
        report = CyBuildLinkCapabilityReport(
            available=False,
            backend="lljit",
            missing=("link_executable",),
            message="missing linker",
        )
        with self.assertRaisesRegex(RuntimeError, "missing linker"):
            support.compile_to_exe("main.cy", main_ir="main-ir", linker_capability=report)

    def test_compile_to_shared_library_rejects_unavailable_preflight_report(self):
        report = CyBuildLinkCapabilityReport(
            available=False,
            backend="lljit",
            missing=("link_shared_library",),
            message="missing shared linker",
            artifact_kind="shared-library",
        )
        with self.assertRaisesRegex(RuntimeError, "missing shared linker"):
            support.compile_to_shared_library("main.cy", main_ir="main-ir", linker_capability=report)

    def test_main_parses_emit_flag(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source = _touch_source(tmpdir)
            with (
                mock.patch(
                    "sys.argv",
                    ["cy", "build", "--emit", "object", source, "-o", "main.o"],
                ),
                mock.patch("cyc.main.build_file") as build_file,
            ):
                cy_main.main()

        build_file.assert_called_once()
        self.assertEqual(build_file.call_args.args[:2], (source, "main.o"))
        self.assertEqual(build_file.call_args.kwargs["emit"], "object")

    def test_main_parses_shared_library_emit_flag(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source = _touch_source(tmpdir)
            with (
                mock.patch(
                    "sys.argv",
                    ["cy", "build", "--emit", "shared-library", source, "-o", "libmain.dylib"],
                ),
                mock.patch("cyc.main.build_file") as build_file,
            ):
                cy_main.main()

        build_file.assert_called_once()
        self.assertEqual(build_file.call_args.args[:2], (source, "libmain.dylib"))
        self.assertEqual(build_file.call_args.kwargs["emit"], "shared-library")


if __name__ == "__main__":
    unittest.main()
