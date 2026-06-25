import types
import unittest
from unittest import mock

from cyc.optimization import optimize_ir


class OptimizationNativeBackendTests(unittest.TestCase):
    def test_optimize_ir_can_route_to_lljit_backend(self):
        calls = []

        def fake_optimize_ir(ir, *, opt_level, module_name):
            calls.append((ir, opt_level, module_name))
            return "optimized"

        fake_lljit = types.SimpleNamespace(optimize_ir=fake_optimize_ir)
        with mock.patch("cyc.optimization.load_lljit", return_value=fake_lljit):
            result = optimize_ir("define i64 @main() { ret i64 0 }", 2)

        self.assertEqual(result, "optimized")
        self.assertEqual(
            calls,
            [("define i64 @main() { ret i64 0 }", 2, "<cy-optimize>")],
        )

    def test_optimize_ir_routes_to_lljit_when_backend_flag_is_set(self):
        fake_lljit = types.SimpleNamespace(optimize_ir=mock.Mock(return_value="optimized"))
        with mock.patch.dict("os.environ", {"CY_LLJIT_BACKEND": "1"}, clear=False):
            with mock.patch("cyc.optimization.load_lljit", return_value=fake_lljit):
                result = optimize_ir("define i64 @main() { ret i64 0 }", 2)

        self.assertEqual(result, "optimized")
        fake_lljit.optimize_ir.assert_called_once_with(
            "define i64 @main() { ret i64 0 }",
            opt_level=2,
            module_name="<cy-optimize>",
        )

    def test_optimize_ir_o0_does_not_import_lljit(self):
        fake_lljit = types.SimpleNamespace(
            optimize_ir=mock.Mock(side_effect=AssertionError("unexpected native optimize"))
        )
        with mock.patch("cyc.optimization.load_lljit", return_value=fake_lljit):
            result = optimize_ir("raw ir", 0)

        self.assertEqual(result, "raw ir")
        fake_lljit.optimize_ir.assert_not_called()

    def test_optimize_ir_ignores_legacy_backend_selector(self):
        fake_lljit = types.SimpleNamespace(optimize_ir=mock.Mock(return_value="optimized"))
        with mock.patch.dict("os.environ", {"CY_JIT_BACKEND": "legacy"}, clear=True):
            with mock.patch("cyc.optimization.load_lljit", return_value=fake_lljit):
                result = optimize_ir("define i64 @main() { ret i64 0 }", 2)

        self.assertEqual(result, "optimized")
        fake_lljit.optimize_ir.assert_called_once_with(
            "define i64 @main() { ret i64 0 }",
            opt_level=2,
            module_name="<cy-optimize>",
        )


if __name__ == "__main__":
    unittest.main()
