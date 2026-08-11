import types
import unittest
from unittest import mock

from cyc import lljit_loader


class LLJITLoaderTests(unittest.TestCase):
    def test_load_lljit_returns_installed_package_outside_workspace(self) -> None:
        fake_lljit = types.SimpleNamespace(__version__="0.1")
        with mock.patch.object(lljit_loader.Path, "is_dir", return_value=False):
            with mock.patch(
                "cyc.lljit_loader.importlib.import_module",
                return_value=fake_lljit,
            ) as import_module:
                self.assertIs(lljit_loader.load_lljit(), fake_lljit)

        import_module.assert_called_once_with("lljit")

    def test_load_lljit_prefers_workspace_submodule(self) -> None:
        workspace_lljit = types.SimpleNamespace(__version__="workspace")
        path_entries: list[str] = []
        loaded_lljit_modules: dict[str, types.ModuleType] = {
            module_name: module
            for module_name, module in lljit_loader.sys.modules.items()
            if module_name == "lljit" or module_name.startswith("lljit.")
        }
        for module_name in loaded_lljit_modules:
            lljit_loader.sys.modules.pop(module_name, None)

        try:
            with mock.patch(
                "cyc.lljit_loader.importlib.import_module",
                return_value=workspace_lljit,
            ) as import_module:
                with mock.patch.object(lljit_loader.Path, "is_dir", return_value=True):
                    with mock.patch.object(lljit_loader.sys, "path", path_entries):
                        self.assertIs(lljit_loader.load_lljit(), workspace_lljit)
        finally:
            lljit_loader.sys.modules.update(loaded_lljit_modules)

        import_module.assert_called_once_with("lljit")
        self.assertEqual(len(path_entries), 1)
        self.assertTrue(path_entries[0].endswith("/lljit/src"))

    def test_workspace_load_reuses_current_submodule(self) -> None:
        workspace_lljit = types.ModuleType("lljit")
        workspace_lljit.__version__ = "workspace"
        workspace_lljit.__file__ = "/workspace/lljit/src/lljit/__init__.py"

        with mock.patch.object(
            lljit_loader,
            "_workspace_submodule_src",
            return_value=lljit_loader.Path("/workspace/lljit/src"),
        ):
            with mock.patch.object(lljit_loader.Path, "is_dir", return_value=True):
                with mock.patch.dict(lljit_loader.sys.modules, {"lljit": workspace_lljit}):
                    with mock.patch(
                        "cyc.lljit_loader.importlib.import_module",
                    ) as import_module:
                        self.assertIs(lljit_loader.load_lljit(), workspace_lljit)

        import_module.assert_not_called()

    def test_workspace_load_discards_installed_submodules(self) -> None:
        workspace_lljit = types.SimpleNamespace(__version__="workspace")
        installed_lljit = types.SimpleNamespace(__version__="installed")
        installed_loader = types.SimpleNamespace()

        with mock.patch.dict(
            lljit_loader.sys.modules,
            {"lljit": installed_lljit, "lljit._loader": installed_loader},
        ):
            with mock.patch.object(lljit_loader.Path, "is_dir", return_value=True):
                with mock.patch(
                    "cyc.lljit_loader.importlib.import_module",
                    return_value=workspace_lljit,
                ):
                    self.assertIs(lljit_loader.load_lljit(), workspace_lljit)
                    self.assertNotIn("lljit", lljit_loader.sys.modules)
                    self.assertNotIn("lljit._loader", lljit_loader.sys.modules)

    def test_load_lljit_rejects_namespace_package_without_workspace(self) -> None:
        namespace_lljit = types.SimpleNamespace()

        with mock.patch.object(lljit_loader.Path, "is_dir", return_value=False):
            with mock.patch(
                "cyc.lljit_loader.importlib.import_module",
                return_value=namespace_lljit,
            ):
                with self.assertRaises(ModuleNotFoundError):
                    lljit_loader.load_lljit()

    def test_load_lljit_does_not_swallow_nested_module_errors(self) -> None:
        missing_nested = ModuleNotFoundError("No module named 'dependency'", name="dependency")
        with mock.patch.object(lljit_loader.Path, "is_dir", return_value=False):
            with mock.patch(
                "cyc.lljit_loader.importlib.import_module",
                side_effect=missing_nested,
            ):
                with self.assertRaises(ModuleNotFoundError) as caught:
                    lljit_loader.load_lljit()

        self.assertIs(caught.exception, missing_nested)


if __name__ == "__main__":
    unittest.main()
