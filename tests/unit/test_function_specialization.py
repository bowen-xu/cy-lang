"""Unit tests for HIR function specialization metadata."""

import unittest
from dataclasses import fields

from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.nodes import HirFunction


class FunctionSpecializationMetadataTests(unittest.TestCase):
    """Verify explicit state constraints for templates, instances, and interface slots."""

    def test_marking_instance_replaces_same_kind_template(self) -> None:
        template = HirFunction(name="collect")
        instance = HirFunction(name="collect__args_int64")
        kind = FunctionSpecializationKind.VARARGS

        instance.specialization.mark_template(kind)
        instance.specialization.mark_instance(kind, template=template)

        self.assertFalse(instance.specialization.is_template(kind))
        self.assertTrue(instance.specialization.is_instance(kind))
        self.assertIs(instance.specialization.template_for(kind), template)

    def test_interface_slot_keeps_template_and_wrapper_requirement_together(self) -> None:
        template = HirFunction(name="render")
        instance = HirFunction(name="render__slot")

        instance.specialization.bind_interface_slot(
            template,
            requires_wrapper=True,
        )

        interface_slot = instance.specialization.interface_slot
        self.assertIsNotNone(interface_slot)
        assert interface_slot is not None
        self.assertIs(interface_slot.template, template)
        self.assertTrue(interface_slot.requires_wrapper)

    def test_source_name_is_declared_and_initialized_from_function_name(self) -> None:
        function = HirFunction(name="overloaded")
        field_names = {definition.name for definition in fields(HirFunction)}

        self.assertIn("source_name", field_names)
        self.assertIn("specialization", field_names)
        self.assertEqual(function.source_name, "overloaded")


if __name__ == "__main__":
    unittest.main()
