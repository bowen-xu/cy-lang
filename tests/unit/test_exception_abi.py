import unittest

from cyc.hir.nodes import HirFunction, HirPrimitiveType, HirRefType, HirUrefType, PrimitiveKind
from cyc.mir.exception_abi import (
    ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS,
    DEFAULT_EXCEPTION_LOWERING_MODE,
    EXCEPTION_OBJECT_FIELDS,
    EXCEPTION_RECORD_FIELDS,
    EXCEPTION_STATE_FIELDS,
    ExceptionLoweringMode,
    LegacyExplicitStateSlots,
    except_binding_object_slots,
    except_binding_state,
    except_binding_state_slot,
    exception_object_field_index,
    exception_object_field_type,
    exception_object_slots,
    exception_object_value_type,
    exception_record_field_index,
    exception_record_field_type,
    exception_state_field_index,
    exception_state_field_type,
    exception_object_value_field,
    exception_object_values,
    hir_function_allows_explicit_exception_state_abi,
    hir_method_allows_explicit_exception_state_abi,
    hir_function_uses_explicit_exception_abi_for_mode,
    set_except_binding_state,
)
from cyc.mir.exception_context import ExceptionAbiContextMixin
from cyc.mir.exception_state_ops import ExplicitExceptionOpsMixin
from cyc.mir.ir import MirFunction, MirInstr, MirOperand, MirVar, Opcode
from cyc.profiler import _snapshot_mir


class ExceptionAbiTests(unittest.TestCase):
    def test_profiler_explicit_exception_state_flag_requires_authorized_legacy_shim(self):
        class Module:
            name = "test"
            global_vars = []
            functions = [
                MirFunction(
                    name="disabled_legacy",
                    exception_lowering_mode=ExceptionLoweringMode.LEGACY_STATE,
                ),
                MirFunction(
                    name="manual_hidden_param",
                    params=[MirVar(name="%__cy_legacy_exc_state")],
                    exception_lowering_mode=ExceptionLoweringMode.LEGACY_STATE,
                ),
            ]

        snapshot = _snapshot_mir("mir.after_lowering", Module(), level="summary")
        functions = {
            node["name"]: node
            for node in snapshot["nodes"]
            if node["kind"] == "function"
        }

        self.assertFalse(functions["disabled_legacy"]["uses_explicit_exception_state_abi"])
        self.assertTrue(functions["manual_hidden_param"]["uses_explicit_exception_state_abi"])

    def test_exception_lowering_mode_defaults_to_zero_cost(self):
        context = ExceptionAbiContextMixin()
        func = MirFunction(name="leaf")

        self.assertEqual(DEFAULT_EXCEPTION_LOWERING_MODE, ExceptionLoweringMode.ZERO_COST)
        self.assertTrue(context._mir_function_uses_zero_cost_exception_abi(func))

        func.exception_lowering_mode = None
        self.assertTrue(context._mir_function_uses_zero_cost_exception_abi(func))

        func.exception_lowering_mode = ExceptionLoweringMode.LEGACY_STATE
        self.assertFalse(context._mir_function_uses_zero_cost_exception_abi(func))

    def test_current_function_zero_cost_context_follows_mode(self):
        context = ExceptionAbiContextMixin()
        self.assertFalse(context._current_function_uses_zero_cost_exception_abi())

        context._current_func = MirFunction(
            name="clean",
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
        )
        self.assertTrue(context._current_function_uses_zero_cost_exception_abi())

        context._current_func = MirFunction(
            name="legacy",
            exception_lowering_mode=ExceptionLoweringMode.LEGACY_STATE,
        )
        self.assertFalse(context._current_function_uses_zero_cost_exception_abi())

    def test_zero_cost_call_cleanup_context_ignores_temporary_state(self):
        context = ExceptionAbiContextMixin()
        context._uses_zero_cost_exceptions = lambda: True
        context._exc_state = object()
        context._current_func = MirFunction(
            name="clean",
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
        )
        self.assertTrue(context._current_function_uses_zero_cost_call_cleanup())

        context._current_func = MirFunction(
            name="legacy",
            exception_lowering_mode=ExceptionLoweringMode.LEGACY_STATE,
        )
        self.assertFalse(context._current_function_uses_zero_cost_call_cleanup())

        context._uses_zero_cost_exceptions = lambda: False
        self.assertFalse(context._current_function_uses_zero_cost_call_cleanup())

    def test_clean_dynamic_dispatch_requires_current_zero_cost_function(self):
        context = ExceptionAbiContextMixin()
        self.assertFalse(context._current_function_can_use_clean_dynamic_dispatch())

        context._current_func = MirFunction(
            name="clean",
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
        )
        self.assertTrue(context._current_function_can_use_clean_dynamic_dispatch())

        context._current_func = MirFunction(
            name="legacy",
            exception_lowering_mode=ExceptionLoweringMode.LEGACY_STATE,
        )
        self.assertFalse(context._current_function_can_use_clean_dynamic_dispatch())

    def test_hir_function_explicit_abi_marker_depends_on_selected_mode(self):
        func = HirFunction(name="helper", params=[], return_type=None, body=[])

        self.assertFalse(
            hir_function_uses_explicit_exception_abi_for_mode(
                func,
                ExceptionLoweringMode.ZERO_COST,
                is_method=False,
            )
        )
        self.assertTrue(
            hir_function_uses_explicit_exception_abi_for_mode(
                func,
                ExceptionLoweringMode.LEGACY_STATE,
                is_method=False,
            )
        )

    def test_hir_explicit_state_abi_policy_names_legacy_boundary(self):
        main = HirFunction(name="main", params=[], return_type=None, body=[])
        helper = HirFunction(name="helper", params=[], return_type=None, body=[])
        normal_method = HirFunction(name="Box__run", params=[], return_type=None, body=[])
        excluded_method = HirFunction(name="Box____del__", params=[], return_type=None, body=[])
        normal_method._owner_class_name = "Box"
        normal_method.source_name = "run"
        excluded_method._owner_class_name = "Box"
        excluded_method.source_name = "__del__"

        self.assertFalse(hir_function_allows_explicit_exception_state_abi(main))
        self.assertTrue(hir_function_allows_explicit_exception_state_abi(helper))
        self.assertTrue(hir_method_allows_explicit_exception_state_abi(normal_method))
        self.assertFalse(hir_method_allows_explicit_exception_state_abi(excluded_method))
        self.assertEqual(
            ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS,
            frozenset(),
        )

    def test_exception_record_descriptor_field_order(self):
        self.assertEqual([field.name for field in EXCEPTION_RECORD_FIELDS], ["message", "type_id", "payload"])
        self.assertEqual(exception_record_field_index("message"), 0)
        self.assertEqual(exception_record_field_index("type_id"), 1)
        self.assertEqual(exception_record_field_index("payload"), 2)
        self.assertIsNone(exception_record_field_index("unknown"))

    def test_exception_object_descriptor_field_order(self):
        self.assertEqual([field.name for field in EXCEPTION_OBJECT_FIELDS], ["type_id", "message", "payload"])
        self.assertEqual(exception_object_field_index("type_id"), 0)
        self.assertEqual(exception_object_field_index("message"), 1)
        self.assertEqual(exception_object_field_index("payload"), 2)
        self.assertIsNone(exception_object_field_index("unknown"))
        self.assertEqual(exception_object_value_type().name, "ExceptionObject")

    def test_exception_object_descriptor_field_types(self):
        type_id_type = exception_object_field_type("type_id")
        message_type = exception_object_field_type("message")
        payload_type = exception_object_field_type("payload")

        self.assertIsInstance(type_id_type, HirPrimitiveType)
        self.assertEqual(type_id_type.kind, PrimitiveKind.INT64)
        self.assertIsInstance(message_type, HirPrimitiveType)
        self.assertEqual(message_type.kind, PrimitiveKind.STR)
        self.assertIsInstance(payload_type, HirUrefType)
        self.assertIsNone(exception_object_field_type("unknown"))

    def test_exception_record_descriptor_field_types(self):
        message_type = exception_record_field_type("message")
        type_id_type = exception_record_field_type("type_id")
        payload_type = exception_record_field_type("payload")

        self.assertIsInstance(message_type, HirPrimitiveType)
        self.assertEqual(message_type.kind, PrimitiveKind.STR)
        self.assertIsInstance(type_id_type, HirPrimitiveType)
        self.assertEqual(type_id_type.kind, PrimitiveKind.INT64)
        self.assertIsInstance(payload_type, HirUrefType)
        self.assertIsNone(exception_record_field_type("unknown"))

    def test_exception_record_descriptor_reuses_object_field_types(self):
        for field_name in ("message", "type_id", "payload"):
            self.assertIs(exception_record_field_type(field_name), exception_object_field_type(field_name))

    def test_exception_state_descriptor_field_order(self):
        self.assertEqual([field.name for field in EXCEPTION_STATE_FIELDS], ["flag", "object"])
        self.assertEqual(exception_state_field_index("flag"), 0)
        self.assertEqual(exception_state_field_index("object"), 1)
        self.assertIsNone(exception_state_field_index("unknown"))

    def test_exception_state_descriptor_field_types(self):
        flag_type = exception_state_field_type("flag")
        object_type = exception_state_field_type("object")

        self.assertIsInstance(flag_type, HirPrimitiveType)
        self.assertEqual(flag_type.kind, PrimitiveKind.INT64)
        self.assertEqual(getattr(object_type, "name", None), "ExceptionObject")
        self.assertIsNone(exception_state_field_type("unknown"))

    def test_exception_state_descriptor_embeds_exception_object(self):
        self.assertEqual(exception_state_field_index("object"), 1)
        self.assertEqual(getattr(exception_state_field_type("object"), "name", None), "ExceptionObject")

    def test_exception_state_slots_follow_descriptor_order_and_types(self):
        slots = LegacyExplicitStateSlots.for_prefix(
            "local_exc",
            abi_arg=MirVar(name="%state", type=HirRefType(HirPrimitiveType(kind=PrimitiveKind.INT64))),
        )

        self.assertEqual([slot.name for slot in slots.field_slots()], ["%local_exc_flag", "%local_exc_object"])
        self.assertIsInstance(slots.flag.type, HirPrimitiveType)
        self.assertEqual(slots.flag.type.kind, PrimitiveKind.INT64)
        self.assertEqual(getattr(slots.object.type, "name", None), "ExceptionObject")
        self.assertIsInstance(slots.type_id.type, HirPrimitiveType)
        self.assertEqual(slots.type_id.type.kind, PrimitiveKind.INT64)
        self.assertIsInstance(slots.message.type, HirPrimitiveType)
        self.assertEqual(slots.message.type.kind, PrimitiveKind.STR)
        self.assertIsInstance(slots.payload.type, HirUrefType)
        self.assertEqual(slots.as_arg_list()[0].name, "%state")

    def test_exception_state_value_slot_helper_uses_object_field_names(self):
        slots = LegacyExplicitStateSlots.for_prefix("caught")
        ops = ExplicitExceptionOpsMixin()

        self.assertEqual(ops._exception_state_value_slot(slots, "type_id").name, "%caught_type")
        self.assertEqual(ops._exception_state_value_slot(slots, "message").name, "%caught_message")
        self.assertEqual(ops._exception_state_value_slot(slots, "payload").name, "%caught_payload")
        with self.assertRaises(KeyError):
            ops._exception_state_value_slot(slots, "flag")

    def test_exception_state_object_slots_group_nested_object_fields(self):
        slots = LegacyExplicitStateSlots.for_prefix("caught")
        ops = ExplicitExceptionOpsMixin()

        object_slots = ops._exception_state_object_slots(slots)

        self.assertEqual(object_slots.object.name, "%caught_object")
        self.assertEqual(object_slots.type_id.name, "%caught_type")
        self.assertEqual(object_slots.message.name, "%caught_message")
        self.assertEqual(object_slots.payload.name, "%caught_payload")

    def test_exception_object_slots_follow_descriptor_order_and_types(self):
        slots = exception_object_slots("throw_exc")

        self.assertEqual(slots.object.name, "%throw_exc")
        self.assertEqual(slots.type_id.name, "%throw_exc_type")
        self.assertEqual(slots.message.name, "%throw_exc_message")
        self.assertEqual(slots.payload.name, "%throw_exc_payload")
        self.assertIsInstance(slots.type_id.type, HirPrimitiveType)
        self.assertEqual(slots.type_id.type.kind, PrimitiveKind.INT64)
        self.assertIsInstance(slots.message.type, HirPrimitiveType)
        self.assertEqual(slots.message.type.kind, PrimitiveKind.STR)
        self.assertIsInstance(slots.payload.type, HirUrefType)
        self.assertEqual(slots.as_meta()["object"].name, "%throw_exc")
        self.assertEqual(slots.as_meta()["type_id"].name, "%throw_exc_type")

    def test_exception_object_values_groups_current_runtime_exception_fields(self):
        type_id = MirVar(name="%exc_type", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        message = MirVar(name="%exc_message", type=HirPrimitiveType(kind=PrimitiveKind.STR))
        payload = MirVar(name="%exc_payload", type=HirUrefType())

        values = exception_object_values(
            type_id=type_id,
            message=message,
            payload=payload,
            payload_class_name="MyError",
        )

        self.assertIs(exception_object_value_field(values, "type_id"), type_id)
        self.assertIs(exception_object_value_field(values, "message"), message)
        self.assertIs(exception_object_value_field(values, "payload"), payload)
        self.assertEqual(exception_object_value_field(values, "payload_class_name"), "MyError")
        with self.assertRaises(KeyError):
            exception_object_value_field(values, "unknown")

    def test_except_binding_state_helpers(self):
        class Decl:
            pass

        decl = Decl()
        slots = LegacyExplicitStateSlots.for_prefix("caught")

        set_except_binding_state(decl, slots, payload_class_name="MyError")
        binding = except_binding_state(decl)

        self.assertIsNotNone(binding)
        self.assertEqual(binding.payload_class_name, "MyError")
        object_slots = except_binding_object_slots(decl)
        self.assertIsNotNone(object_slots)
        self.assertEqual(object_slots.object.name, "%caught_object")
        self.assertEqual(object_slots.type_id.name, "%caught_type")
        self.assertEqual(object_slots.message.name, "%caught_message")
        self.assertEqual(object_slots.payload.name, "%caught_payload")
        self.assertEqual(object_slots.payload_class_name, "MyError")
        self.assertEqual(except_binding_state_slot(decl, "object").name, "%caught_object")
        self.assertEqual(except_binding_state_slot(decl, "message").name, "%caught_message")
        self.assertEqual(except_binding_state_slot(decl, "type_id").name, "%caught_type")
        self.assertEqual(except_binding_state_slot(decl, "payload").name, "%caught_payload")
        self.assertIsNone(except_binding_state_slot(decl, "unknown"))


if __name__ == "__main__":
    unittest.main()
