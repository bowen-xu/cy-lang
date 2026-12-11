import unittest

from cyc.hir.metadata import HirTypeObjectConstructorCase
from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirNameRef,
    HirPrimitiveType,
    HirUnresolvedType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.mir.cleanup import CleanupLoweringMixin
from cyc.mir.cleanup_contract import CleanupEntry
from cyc.mir.ir import MirFunction, MirVar, Opcode
from cyc.mir.variants import VariantLoweringMixin


def _owned_constructor_case() -> HirTypeObjectConstructorCase:
    """Build strongly typed constructor cases for owned-result tests."""

    class_definition = HirClass(name="OwnedCase")
    result_type = HirUnresolvedType(name=class_definition.name)
    return HirTypeObjectConstructorCase(
        class_definition=class_definition,
        constructor=None,
        arguments=(),
        keyword_arguments={},
        result_index=0,
        result_variant_type=HirVariantType(members=[result_type]),
        actual_type=result_type,
    )


class OwnedResultCleanupLowerer(CleanupLoweringMixin):
    def __init__(self):
        self._current_func = MirFunction(
            name="cleanup_owned_result",
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        self._current_block = self._current_func.new_block("entry")
        owned_type = HirUnresolvedType("__cy_type_object_owned_result")
        self.owned_addr = MirVar(name="%owned_addr", type=owned_type)
        self._current_func.locals.append(self.owned_addr)
        self._var_map = {"owned": self.owned_addr}
        self._class_fields = {}
        self._external_dependency_value_type_names = set()
        self._cleanup_vars = []
        self._scope_stack = []
        self._active_cleanup_range_context = None

    def _canonical_type(self, typ):
        return typ

    def _uses_zero_cost_exceptions(self) -> bool:
        """This isolated fixture verifies normal cleanup instructions when no EH successor is present."""
        return False


class OwnedResultVariantLowerer(VariantLoweringMixin):
    def _uses_zero_cost_exceptions(self):
        return False

    def __init__(self):
        self._current_func = MirFunction(
            name="owned_constructor_table_call",
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        self._current_block = self._current_func.new_block("entry")
        self.enabled_helper_requests = []
        self._cleanup_vars = []

    def _canonical_type(self, typ):
        return typ

    def _register_owned_type_object_result(self, name, value_type):
        self._cleanup_vars.append(CleanupEntry("type_object_owned_result", name, None))

    def _enable_type_object_constructor_table_helpers(
        self,
        *,
        table_symbol,
        cases,
        arg_types,
        arg_callable_abis,
        arg_callable_storage_abis,
    ):
        self.enabled_helper_requests.append(
            (
                table_symbol,
                tuple(cases),
                tuple(arg_types),
                tuple(arg_callable_abis),
                tuple(arg_callable_storage_abis),
            )
        )


class MirOwnedResultTests(unittest.TestCase):
    def test_owned_result_marker_is_scope_cleanup_type(self):
        lowerer = OwnedResultCleanupLowerer()
        owned_type = HirUnresolvedType("__cy_type_object_owned_result")

        self.assertTrue(lowerer._type_needs_cleanup(owned_type))
        lowerer._register_owned_type_object_result("owned", owned_type)
        lowerer._emit_pending_destructors()

        self.assertEqual(len(lowerer._cleanup_vars), 1)
        self.assertEqual(lowerer._current_block.cleanup_emitted_start, 0)
        self.assertEqual(
            [instr.opcode for instr in lowerer._current_block.instructions],
            [Opcode.TYPE_OBJECT_OWNED_RESULT_DESTROY],
        )
        self.assertIs(
            lowerer._current_block.instructions[0].lhs.value, lowerer.owned_addr
        )

    def test_interface_constructor_table_call_can_lower_owned_result_metadata(self):
        lowerer = OwnedResultVariantLowerer()
        expr = HirCall(callee=HirNameRef(name="maker"), args=[], kwargs={})
        expr.runtime_dispatch.type_object_constructor_result_kind = "owned"
        type_object_value = MirVar(
            name="%runtime_type",
            type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        cases = (_owned_constructor_case(),)

        result, result_type = (
            lowerer._emit_interface_type_object_constructor_table_call(
                expr,
                type_object_value,
                cases,
                "owned_ctor_table",
                HirUnresolvedType("visible_variant_placeholder"),
            )
        )

        self.assertEqual(result_type.name, "__cy_type_object_owned_result")
        self.assertEqual(result.type.name, "__cy_type_object_owned_result")
        instr = lowerer._current_block.instructions[0]
        self.assertEqual(instr.opcode, Opcode.TYPE_OBJECT_CONSTRUCTOR_CALL)
        self.assertEqual(instr.rhs.value["result_kind"], "owned")
        self.assertEqual(
            instr.rhs.value["variant_type"].name, "__cy_type_object_owned_result"
        )
        self.assertEqual(
            lowerer.enabled_helper_requests,
            [("owned_ctor_table", tuple(cases), (), (), ())],
        )

    def test_owned_constructor_table_call_can_be_stored_in_cleanup_local(self):
        lowerer = OwnedResultVariantLowerer()
        expr = HirCall(callee=HirNameRef(name="maker"), args=[], kwargs={})
        type_object_value = MirVar(
            name="%runtime_type",
            type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        cases = (_owned_constructor_case(),)

        slot, result_type = lowerer._emit_interface_type_object_owned_constructor_local(
            expr,
            type_object_value,
            cases,
            "owned_ctor_table",
            HirUnresolvedType("visible_variant_placeholder"),
        )

        self.assertEqual(result_type.name, "__cy_type_object_owned_result")
        self.assertEqual(slot.type.name, "__cy_type_object_owned_result")
        self.assertIn(slot, lowerer._current_func.locals)
        self.assertEqual(
            [instr.opcode for instr in lowerer._current_block.instructions],
            [Opcode.ALLOCA, Opcode.TYPE_OBJECT_CONSTRUCTOR_CALL],
        )
        call_instr = lowerer._current_block.instructions[1]
        self.assertEqual(call_instr.rhs.value["result_kind"], "owned")
        self.assertEqual(
            call_instr.rhs.value["variant_type"].name, "__cy_type_object_owned_result"
        )
        self.assertIs(call_instr.rhs.value["result_address"], slot)
        self.assertEqual(
            lowerer._cleanup_vars, [("type_object_owned_result", slot.name, None)]
        )
        self.assertIsNone(expr.runtime_dispatch.type_object_constructor_result_kind)


if __name__ == "__main__":
    unittest.main()
