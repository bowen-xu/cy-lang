import types
import unittest
from unittest import mock

from cyc import target_info


class TargetInfoTests(unittest.TestCase):
    def test_default_triple_prefers_lljit_backend(self):
        fake_lljit = types.SimpleNamespace(default_triple=mock.Mock(return_value="lljit-triple"))

        with mock.patch("cyc.target_info.load_lljit", return_value=fake_lljit):
            triple = target_info.default_triple()

        self.assertEqual(triple, "lljit-triple")
        fake_lljit.default_triple.assert_called_once_with()

    def test_default_triple_raises_when_native_backend_unavailable(self):
        with mock.patch("cyc.target_info.load_lljit", side_effect=ModuleNotFoundError("no lljit")):
            with self.assertRaises(ModuleNotFoundError):
                target_info.default_triple()


if __name__ == "__main__":
    unittest.main()
