import types
import unittest
from unittest import mock

from cyc import lljit_loader


class LLJITLoaderTests(unittest.TestCase):
    def test_load_lljit_returns_installed_package_when_available(self):
        fake_lljit = types.SimpleNamespace(__version__="0.1")
        with mock.patch("cyc.lljit_loader.importlib.import_module", return_value=fake_lljit) as import_module:
            self.assertIs(lljit_loader.load_lljit(), fake_lljit)

        import_module.assert_called_once_with("lljit")

    def test_load_lljit_falls_back_to_workspace_submodule(self):
        fake_lljit = types.SimpleNamespace(__version__="0.1")
        missing = ModuleNotFoundError("No module named 'lljit'", name="lljit")
        import_module = mock.Mock(side_effect=[missing, fake_lljit])
        path_entries: list[str] = []

        with mock.patch("cyc.lljit_loader.importlib.import_module", import_module):
            with mock.patch.object(lljit_loader.Path, "is_dir", return_value=True):
                with mock.patch.object(lljit_loader.sys, "path", path_entries):
                    self.assertIs(lljit_loader.load_lljit(), fake_lljit)

        self.assertEqual(import_module.call_args_list, [mock.call("lljit"), mock.call("lljit")])
        self.assertEqual(len(path_entries), 1)
        self.assertTrue(path_entries[0].endswith("/lljit/src"))

    def test_load_lljit_falls_back_from_namespace_package(self):
        namespace_lljit = types.SimpleNamespace()
        real_lljit = types.SimpleNamespace(__version__="0.1")
        import_module = mock.Mock(side_effect=[namespace_lljit, real_lljit])
        path_entries: list[str] = []

        with mock.patch("cyc.lljit_loader.importlib.import_module", import_module):
            with mock.patch.object(lljit_loader.Path, "is_dir", return_value=True):
                with mock.patch.object(lljit_loader.sys, "path", path_entries):
                    with mock.patch.dict(lljit_loader.sys.modules, {"lljit": namespace_lljit}):
                        self.assertIs(lljit_loader.load_lljit(), real_lljit)

        self.assertEqual(import_module.call_args_list, [mock.call("lljit"), mock.call("lljit")])

    def test_load_lljit_does_not_swallow_nested_module_errors(self):
        missing_nested = ModuleNotFoundError("No module named 'dependency'", name="dependency")
        with mock.patch("cyc.lljit_loader.importlib.import_module", side_effect=missing_nested):
            with self.assertRaises(ModuleNotFoundError) as caught:
                lljit_loader.load_lljit()

        self.assertIs(caught.exception, missing_nested)


if __name__ == "__main__":
    unittest.main()
