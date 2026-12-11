"""Decision-level unit tests for the function inference context."""

import unittest

from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.nodes import HirFunction, HirGenericParam
from cyc.hir.semantic_analysis.function_context import FunctionInferenceMixin


class _TemplateDetectionProbe(FunctionInferenceMixin):
    """Record template detection call order to test short-circuit rules in isolation."""

    def __init__(self, matches: set[str] | None = None) -> None:
        self.matches = matches or set()
        self.calls: list[str] = []
        self._inferred_functions: set[int] = set()

    def _should_skip_self_for_template_detection(self, func: HirFunction) -> bool:
        self.calls.append("skip_self")
        return False

    def _matches(self, kind: str) -> bool:
        self.calls.append(kind)
        return kind in self.matches

    def _function_has_varargs(self, func: HirFunction, *, skip_self: bool) -> bool:
        return self._matches("varargs")

    def _function_has_kwargs(self, func: HirFunction, *, skip_self: bool) -> bool:
        return self._matches("kwargs")

    def _function_has_union_params(self, func: HirFunction) -> bool:
        return self._matches("union")

    def _function_has_class_constraint_params(
        self,
        func: HirFunction,
        *,
        skip_self: bool,
    ) -> bool:
        return self._matches("class_constraint")

    def _function_has_duck_params(self, func: HirFunction, *, skip_self: bool) -> bool:
        return self._matches("duck")

    def _storage_type_context(self, value: object) -> tuple[str, object]:
        self.calls.append("storage")
        return ("storage", value)

    def _resolve_type(self, value: object) -> tuple[str, object]:
        self.calls.append("resolve")
        return ("resolved", value)


class FunctionInferenceContextTests(unittest.TestCase):
    def test_template_detection_stops_at_first_matching_kind(self) -> None:
        probe = _TemplateDetectionProbe({"varargs", "kwargs"})
        func = HirFunction(name="collect")

        self.assertTrue(probe._defer_template_function_body(func))

        self.assertTrue(
            func.specialization.is_template(FunctionSpecializationKind.VARARGS)
        )
        self.assertFalse(
            func.specialization.is_template(FunctionSpecializationKind.KWARGS)
        )
        self.assertEqual(probe.calls, ["skip_self", "varargs"])
        self.assertIn(id(func), probe._inferred_functions)

    def test_ellipsis_signature_resolves_return_without_template_detection(self) -> None:
        probe = _TemplateDetectionProbe({"varargs"})
        func = HirFunction(name="required", return_type="surface", is_ellipsis_body=True)

        self.assertTrue(probe._defer_template_function_body(func))

        self.assertEqual(func.return_type, ("resolved", ("storage", "surface")))
        self.assertEqual(probe.calls, ["storage", "resolve"])

    def test_instantiated_varargs_can_fall_through_to_generic_template(self) -> None:
        probe = _TemplateDetectionProbe()
        func = HirFunction(
            name="convert",
            generic_params=[HirGenericParam(name="T")],
        )
        func.specialization.mark_instance(FunctionSpecializationKind.VARARGS)

        self.assertTrue(probe._defer_template_function_body(func))

        self.assertTrue(
            func.specialization.is_template(FunctionSpecializationKind.GENERIC)
        )
        self.assertEqual(
            probe.calls,
            ["skip_self", "kwargs", "union", "class_constraint", "duck"],
        )


if __name__ == "__main__":
    unittest.main()
