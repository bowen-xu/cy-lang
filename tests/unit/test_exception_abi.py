import unittest

from cyc.hir.nodes import HirPrimitiveType, HirRefType, PrimitiveKind
from cyc.mir.exception_abi import (
    ExceptionStateSlots,
    append_exception_state_args,
    append_hidden_exception_params,
    exception_state_param_from_hidden_params,
    hidden_exception_param_vars,
    is_hidden_exception_param_set,
)
from cyc.mir.ir import MirVar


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
            type_id=MirVar(name="%type", type=ptr_type),
            message=MirVar(name="%message", type=ptr_type),
            payload=MirVar(name="%payload", type=ptr_type),
            abi_arg=MirVar(name="%state", type=ptr_type),
        )
        args = [MirVar(name="%value", type=HirPrimitiveType(kind=PrimitiveKind.INT64))]

        self.assertTrue(append_exception_state_args(args, state))
        self.assertFalse(append_exception_state_args(args, state))

        self.assertEqual([arg.name for arg in args], ["%value", "%state"])
        self.assertEqual([slot.name for slot in state.field_slots()], ["%flag", "%type", "%message", "%payload"])


if __name__ == "__main__":
    unittest.main()
