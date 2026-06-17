import unittest

from cyc.hir.nodes import HirFunction, HirPrimitiveType, HirRefType, HirUrefType, PrimitiveKind
from cyc.mir.exception_abi import (
    DEFAULT_EXCEPTION_LOWERING_MODE,
    EXCEPTION_OBJECT_FIELDS,
    EXCEPTION_RECORD_FIELDS,
    EXCEPTION_STATE_FIELDS,
    ExceptionLoweringMode,
    ExceptionStateSlots,
    append_exception_state_args,
    append_hidden_exception_params,
    except_binding_object_slots,
    except_binding_state,
    except_binding_state_slot,
    exception_object_field_index,
    exception_object_field_type,
    exception_object_slots,
    exception_object_value_type,
    exception_state_object_slots,
    exception_record_field_index,
    exception_record_field_type,
    exception_state_field_index,
    exception_state_field_type,
    exception_state_param_from_hidden_params,
    exception_state_slot,
    exception_state_value_field,
    exception_state_value_slot,
    exception_state_values,
    exception_state_slots,
    function_exception_lowering_mode,
    hir_function_uses_explicit_exception_abi_for_mode,
    hidden_exception_param_vars,
    set_except_binding_state,
    is_hidden_exception_param_set,
    uses_explicit_exception_state_abi,
)
from cyc.mir.ir import MirFunction, MirInstr, MirOperand, MirVar, Opcode


class ExceptionAbiTests(unittest.TestCase):
    def test_hidden_exception_params_round_trip(self):
        params = [MirVar(name="%value", type=HirPrimitiveType(kind=PrimitiveKind.INT64))]
        state = hidden_exception_param_vars()

        append_hidden_exception_params(params, state)

        self.assertTrue(is_hidden_exception_param_set(params))
        restored = exception_state_param_from_hidden_params(params)
        self.assertEqual(restored.param.name, state.param.name)
        self.assertEqual([slot.name for slot in restored.slots.field_slots()], [slot.name for slot in state.slots.field_slots()])
        self.assertTrue(restored.slots.propagates_to_caller)

    def test_append_exception_state_args_is_idempotent_for_state_tail(self):
        ptr_type = HirRefType(HirPrimitiveType(kind=PrimitiveKind.INT64))
        state = ExceptionStateSlots(
            flag=MirVar(name="%flag", type=ptr_type),
            object=MirVar(name="%object", type=ptr_type),
            type_id=MirVar(name="%type", type=ptr_type),
            message=MirVar(name="%message", type=ptr_type),
            payload=MirVar(name="%payload", type=ptr_type),
            abi_arg=MirVar(name="%state", type=ptr_type),
        )
        args = [MirVar(name="%value", type=HirPrimitiveType(kind=PrimitiveKind.INT64))]

        self.assertTrue(append_exception_state_args(args, state))
        self.assertFalse(append_exception_state_args(args, state))

        self.assertEqual([arg.name for arg in args], ["%value", "%state"])
        self.assertEqual([slot.name for slot in state.field_slots()], ["%flag", "%object"])

    def test_exception_lowering_mode_defaults_to_zero_cost(self):
        func = MirFunction(name="leaf", uses_exception_abi=True)

        self.assertEqual(DEFAULT_EXCEPTION_LOWERING_MODE, ExceptionLoweringMode.ZERO_COST)
        self.assertFalse(uses_explicit_exception_state_abi(func))

        func.exception_lowering_mode = ExceptionLoweringMode.EXPLICIT_STATE
        self.assertTrue(uses_explicit_exception_state_abi(func))

    def test_function_exception_lowering_policy_centralizes_legacy_boundaries(self):
        leaf = HirFunction(name="leaf", params=[], return_type=None, body=[])
        unsupported = HirFunction(name="unsupported", params=[], return_type=None, body=[])
        forced = HirFunction(name="forced", params=[], return_type=None, body=[])

        def supports_zero_cost(func):
            return func is not unsupported

        self.assertEqual(
            function_exception_lowering_mode(leaf, supports_zero_cost, lowered_name="leaf"),
            ExceptionLoweringMode.ZERO_COST,
        )
        self.assertEqual(
            function_exception_lowering_mode(unsupported, supports_zero_cost, lowered_name="unsupported"),
            ExceptionLoweringMode.EXPLICIT_STATE,
        )
        self.assertEqual(
            function_exception_lowering_mode(
                forced,
                supports_zero_cost,
                lowered_name="forced",
                forced_explicit_names={"forced"},
            ),
            ExceptionLoweringMode.EXPLICIT_STATE,
        )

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
                ExceptionLoweringMode.EXPLICIT_STATE,
                is_method=False,
            )
        )

    def test_patch_exception_abi_calls_ignores_zero_cost_mode_functions(self):
        state = hidden_exception_param_vars()
        callee = MirFunction(
            name="callee",
            uses_exception_abi=True,
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
        )
        caller = MirFunction(
            name="caller",
            uses_exception_abi=True,
            exception_lowering_mode=ExceptionLoweringMode.EXPLICIT_STATE,
        )
        append_hidden_exception_params(caller.params, state)
        entry = caller.new_block("entry")
        args = [MirVar(name="%value", type=HirPrimitiveType(kind=PrimitiveKind.INT64))]
        entry.instructions.append(MirInstr(
            opcode=Opcode.CALL,
            lhs=MirOperand(kind="const", value="callee"),
            rhs=MirOperand(kind="const", value=args),
        ))

        from cyc.mir.exception_abi import patch_exception_abi_calls

        patch_exception_abi_calls([caller, callee])

        self.assertEqual([arg.name for arg in args], ["%value"])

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
        slots = exception_state_slots("local_exc", abi_arg=MirVar(name="%state", type=HirRefType(HirPrimitiveType(kind=PrimitiveKind.INT64))))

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
        slots = exception_state_slots("caught")

        self.assertEqual(exception_state_value_slot(slots, "type_id").name, "%caught_type")
        self.assertEqual(exception_state_value_slot(slots, "message").name, "%caught_message")
        self.assertEqual(exception_state_value_slot(slots, "payload").name, "%caught_payload")
        with self.assertRaises(KeyError):
            exception_state_value_slot(slots, "flag")

    def test_exception_state_object_slots_group_nested_object_fields(self):
        slots = exception_state_slots("caught")

        object_slots = exception_state_object_slots(slots)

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

    def test_exception_state_slot_helper_validates_field_name(self):
        slots = {"flag": "flag-slot", "unknown": "ignored"}

        self.assertEqual(exception_state_slot(slots, "flag"), "flag-slot")
        self.assertIsNone(exception_state_slot(slots, "message"))
        self.assertIsNone(exception_state_slot(slots, "unknown"))

    def test_exception_state_values_groups_current_runtime_exception_fields(self):
        type_id = MirVar(name="%exc_type", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        message = MirVar(name="%exc_message", type=HirPrimitiveType(kind=PrimitiveKind.STR))
        payload = MirVar(name="%exc_payload", type=HirUrefType())

        values = exception_state_values(
            type_id=type_id,
            message=message,
            payload=payload,
            payload_class_name="MyError",
        )

        self.assertIs(exception_state_value_field(values, "type_id"), type_id)
        self.assertIs(exception_state_value_field(values, "message"), message)
        self.assertIs(exception_state_value_field(values, "payload"), payload)
        self.assertEqual(exception_state_value_field(values, "payload_class_name"), "MyError")
        with self.assertRaises(KeyError):
            exception_state_value_field(values, "unknown")

    def test_except_binding_state_helpers(self):
        class Decl:
            pass

        decl = Decl()
        slots = exception_state_slots("caught")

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
