import unittest

from cyc.hir.nodes import HirClass, HirPrimitiveType, HirUnresolvedType, PrimitiveKind
from cyc.mir.eh import (
    DEFAULT_EH_PERSONALITY,
    MirBeginCatchInstr,
    MirCatchDispatchTerminator,
    MirCaughtExceptionField,
    MirCaughtExceptionFieldInstr,
    MirCatchClause,
    MirCleanupAction,
    MirCleanupKind,
    MirEHRegion,
    MirEndCatchInstr,
    MirInvokeTerminator,
    MirLandingPad,
    MirRethrowTerminator,
    MirResumeTerminator,
    MirThrowTerminator,
    build_catch_landing_sequence,
    build_try_catch_layout,
)
from cyc.mir.exception_abi import ExceptionLoweringMode
from cyc.mir.exceptions import ExceptionLoweringMixin
from cyc.mir.expression_calls import CallExpressionLoweringMixin
from cyc.mir.functions import FunctionLoweringMixin
from cyc.mir.type_helpers import MirTypeHelperMixin
from cyc.mir.ir import MirFunction, MirOperand, MirVar


class MirEHModelTests(unittest.TestCase):
    def test_landing_pad_catch_matching_supports_type_name_type_id_and_catch_all(self):
        pad = MirLandingPad(
            label="landing",
            cleanup=True,
            catches=[
                MirCatchClause(type_name="ValueError", type_id=10, target_label="catch_value"),
                MirCatchClause(type_name=None, type_id=None, target_label="catch_all"),
            ],
        )

        self.assertTrue(pad.cleanup)
        self.assertTrue(pad.catches_type("ValueError"))
        self.assertTrue(pad.catches_type(None, 10))
        self.assertTrue(pad.catches_type("OtherError"))

    def test_eh_region_groups_landing_pad_and_cleanup_actions(self):
        local = MirVar(name="%box", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        cleanup = MirCleanupAction(kind=MirCleanupKind.DESTROY_LOCAL, target=local, label="cleanup_box")
        pad = MirLandingPad(label="landing", resume_label="resume")
        region = MirEHRegion(name="try0", landing_pad=pad, cleanup_actions=[cleanup], parent="outer")

        self.assertEqual(region.landing_label, "landing")
        self.assertEqual(region.cleanup_actions[0].target, local)
        self.assertEqual(region.parent, "outer")

    def test_invoke_terminator_records_normal_and_unwind_edges(self):
        result = MirVar(name="%call", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        arg = MirVar(name="%x", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        invoke = MirInvokeTerminator(
            callee=MirOperand(kind="const", value="may_throw"),
            args=(arg,),
            normal_label="after_call",
            unwind_label="landing",
            dest=result,
            return_type=result.type,
        )

        self.assertEqual(invoke.normal_label, "after_call")
        self.assertEqual(invoke.unwind_label, "landing")
        self.assertEqual(invoke.dest, result)
        self.assertEqual([arg.name for arg in invoke.args], ["%x"])

    def test_throw_terminator_records_exception_object_and_unwind_edge(self):
        obj = MirVar(name="%exception_object")
        term = MirThrowTerminator(exception_object=obj, unwind_label="landing")

        self.assertEqual(term.exception_object, obj)
        self.assertEqual(term.unwind_label, "landing")
        self.assertIsNone(term.normal_label)

    def test_begin_and_end_catch_instrs_record_landing_pad_value(self):
        lp = MirVar(name="%lp")
        caught = MirVar(name="%caught")

        begin = MirBeginCatchInstr(landing_pad=lp, dest=caught)
        end = MirEndCatchInstr()

        self.assertEqual(begin.landing_pad, lp)
        self.assertEqual(begin.dest, caught)
        self.assertIsInstance(end, MirEndCatchInstr)

    def test_caught_exception_field_instr_records_field_and_destination(self):
        caught = MirVar(name="%caught")
        type_id = MirVar(name="%caught_type", type=HirPrimitiveType(kind=PrimitiveKind.INT64))

        instr = MirCaughtExceptionFieldInstr(
            caught_exception=caught,
            field=MirCaughtExceptionField.TYPE_ID,
            dest=type_id,
        )

        self.assertEqual(instr.caught_exception, caught)
        self.assertEqual(instr.field, MirCaughtExceptionField.TYPE_ID)
        self.assertEqual(instr.dest, type_id)

    def test_catch_dispatch_terminator_uses_catch_all_as_default(self):
        type_id = MirVar(name="%caught_type", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        dispatch = MirCatchDispatchTerminator(
            type_id=type_id,
            catches=(
                MirCatchClause(type_name="ValueError", type_id=10, target_label="catch_value"),
                MirCatchClause(type_name=None, type_id=None, target_label="catch_all"),
            ),
            unmatched_label="resume",
        )

        self.assertEqual(dispatch.type_id, type_id)
        self.assertEqual(dispatch.default_label, "catch_all")
        self.assertEqual(dispatch.exact_type_cases(), ((10, "catch_value"),))

    def test_catch_dispatch_terminator_uses_unmatched_when_no_catch_all(self):
        type_id = MirVar(name="%caught_type", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        dispatch = MirCatchDispatchTerminator(
            type_id=type_id,
            catches=(MirCatchClause(type_name="ValueError", type_id=10, target_label="catch_value"),),
            unmatched_label="resume",
        )

        self.assertEqual(dispatch.default_label, "resume")

    def test_build_catch_landing_sequence_populates_standard_landing_block(self):
        func = MirFunction(name="caller")
        landing = func.new_block("landing")
        catches = (
            MirCatchClause(type_name="ValueError", type_id=10, target_label="catch_value"),
            MirCatchClause(type_name=None, type_id=None, target_label="catch_all"),
        )
        pad = MirLandingPad(label=landing.label)

        sequence = build_catch_landing_sequence(
            func,
            landing,
            landing_pad=pad,
            catches=catches,
            unmatched_label="resume",
            name_prefix="try0",
        )

        self.assertIs(func.landing_blocks[landing.label], pad)
        self.assertEqual(sequence.landing_pad.result.name, "%try0_lp")
        self.assertEqual(sequence.type_id.name, "%try0_type")
        self.assertEqual(sequence.payload.name, "%try0_payload")
        self.assertIsInstance(landing.instructions[0], MirBeginCatchInstr)
        self.assertEqual(
            [instr.field for instr in landing.instructions[1:]],
            [
                MirCaughtExceptionField.TYPE_ID,
                MirCaughtExceptionField.MESSAGE_PTR,
                MirCaughtExceptionField.MESSAGE_LEN,
                MirCaughtExceptionField.PAYLOAD,
            ],
        )
        self.assertIsInstance(landing.terminator, MirCatchDispatchTerminator)
        self.assertEqual(landing.terminator.default_label, "catch_all")
        self.assertIn(sequence.type_id, func.locals)
        self.assertEqual(func.personality, DEFAULT_EH_PERSONALITY)

    def test_build_catch_landing_sequence_rejects_label_mismatch(self):
        func = MirFunction(name="caller")
        landing = func.new_block("landing")

        with self.assertRaises(ValueError):
            build_catch_landing_sequence(
                func,
                landing,
                landing_pad=MirLandingPad(label="other"),
                catches=(),
                unmatched_label="resume",
            )

    def test_build_try_catch_layout_creates_region_blocks_and_landing_dispatch(self):
        func = MirFunction(name="caller")
        catches = (
            MirCatchClause(type_name="Exception", type_id=1, target_label="try0_catch_exception"),
            MirCatchClause(type_name="ValueError", type_id=2, target_label="try0_catch_exception"),
            MirCatchClause(type_name="StopIteration", type_id=3, target_label="try0_catch_stop"),
        )

        layout = build_try_catch_layout(
            func,
            name_prefix="try0",
            catch_names=("exception", "stop"),
            catches=catches,
        )

        self.assertEqual(layout.region.name, "try0")
        self.assertIs(func.eh_regions[0], layout.region)
        self.assertIs(func.landing_blocks[layout.landing_block.label], layout.region.landing_pad)
        self.assertEqual(layout.region.landing_label, layout.landing_block.label)
        self.assertEqual(layout.region.landing_pad.resume_label, layout.unmatched_block.label)
        self.assertEqual([block.label for block in layout.catch_blocks], ["try0_catch_exception", "try0_catch_stop"])
        self.assertEqual(layout.after_block.label, "try0_after")
        self.assertIsInstance(layout.landing_block.terminator, MirCatchDispatchTerminator)
        self.assertEqual(layout.landing_block.terminator.unmatched_label, layout.unmatched_block.label)
        self.assertEqual(layout.landing_block.terminator.exact_type_cases(), (
            (1, "try0_catch_exception"),
            (2, "try0_catch_exception"),
            (3, "try0_catch_stop"),
        ))
        self.assertIsInstance(layout.unmatched_block.terminator, MirRethrowTerminator)
        self.assertIs(layout.unmatched_block.terminator.caught_exception, layout.landing_sequence.caught_exception)
        self.assertEqual(layout.landing_sequence.type_id.name, "%try0_type")
        self.assertEqual(func.personality, DEFAULT_EH_PERSONALITY)

    def test_build_try_catch_layout_rejects_unknown_catch_target(self):
        func = MirFunction(name="caller")

        with self.assertRaises(ValueError):
            build_try_catch_layout(
                func,
                name_prefix="try0",
                catch_names=("value",),
                catches=(MirCatchClause(type_name="ValueError", type_id=2, target_label="missing"),),
            )

    def test_zero_cost_mode_configures_default_personality(self):
        class Lowerer(FunctionLoweringMixin):
            pass

        lowerer = Lowerer()
        landing = MirLandingPad(label="landing")
        func = MirFunction(
            name="may_throw",
            uses_exception_abi=True,
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
            landing_blocks={landing.label: landing},
        )

        lowerer._configure_exception_lowering(func)

        self.assertEqual(func.personality, DEFAULT_EH_PERSONALITY)

    def test_zero_cost_invoke_call_helper_terminates_current_block_and_continues_normal_path(self):
        class Lowerer(CallExpressionLoweringMixin):
            def _uses_zero_cost_exceptions(self):
                return True

            pass

        lowerer = Lowerer()
        func = MirFunction(name="caller")
        entry = func.new_block("entry")
        result = MirVar(name="%call", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        arg = MirVar(name="%arg", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        lowerer._current_func = func
        lowerer._current_block = entry

        normal = lowerer._emit_zero_cost_invoke_call(
            callee=MirOperand(kind="const", value="may_throw"),
            args=[arg],
            dest=result,
            return_type=result.type,
            unwind_label="landing",
            normal_label_prefix="after_call",
        )

        self.assertIs(entry.terminator.dest, result)
        self.assertIsInstance(entry.terminator, MirInvokeTerminator)
        self.assertEqual(entry.terminator.normal_label, normal.label)
        self.assertEqual(entry.terminator.unwind_label, "landing")
        self.assertEqual(entry.terminator.args, (arg,))
        self.assertIs(lowerer._current_block, normal)

    def test_call_or_invoke_emits_plain_call_without_active_zero_cost_region(self):
        class Lowerer(ExceptionLoweringMixin, CallExpressionLoweringMixin):
            def _uses_zero_cost_exceptions(self):
                return True

        lowerer = Lowerer()
        func = MirFunction(name="caller")
        entry = func.new_block("entry")
        result = MirVar(name="%call", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        lowerer._current_func = func
        lowerer._current_block = entry
        lowerer._zero_cost_eh_region_stack = []

        emitted_invoke = lowerer._emit_call_or_invoke(
            callee=MirOperand(kind="const", value="plain_call"),
            args=[],
            dest=result,
            return_type=result.type,
        )

        self.assertFalse(emitted_invoke)
        self.assertEqual(len(entry.instructions), 1)
        self.assertIsNone(entry.terminator)

    def test_call_or_invoke_uses_active_zero_cost_unwind_label(self):
        class Lowerer(ExceptionLoweringMixin, CallExpressionLoweringMixin):
            def _uses_zero_cost_exceptions(self):
                return True

        lowerer = Lowerer()
        func = MirFunction(name="caller")
        entry = func.new_block("entry")
        result = MirVar(name="%call", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        lowerer._current_func = func
        lowerer._current_block = entry
        lowerer._zero_cost_eh_region_stack = [{"landing_label": "landing"}]

        emitted_invoke = lowerer._emit_call_or_invoke(
            callee=MirOperand(kind="const", value="may_throw"),
            args=[],
            dest=result,
            return_type=result.type,
        )

        self.assertTrue(emitted_invoke)
        self.assertIsInstance(entry.terminator, MirInvokeTerminator)
        self.assertEqual(entry.terminator.unwind_label, "landing")
        self.assertIs(lowerer._current_block, func.blocks[entry.terminator.normal_label])

    def test_call_or_invoke_uses_active_zero_cost_region_object(self):
        class Lowerer(ExceptionLoweringMixin, CallExpressionLoweringMixin):
            def _uses_zero_cost_exceptions(self):
                return True

        lowerer = Lowerer()
        func = MirFunction(name="caller")
        entry = func.new_block("entry")
        region = MirEHRegion(name="try0", landing_pad=MirLandingPad(label="landing"))
        result = MirVar(name="%call", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        lowerer._current_func = func
        lowerer._current_block = entry
        lowerer._zero_cost_eh_region_stack = [region]

        emitted_invoke = lowerer._emit_call_or_invoke(
            callee=MirOperand(kind="const", value="may_throw"),
            args=[],
            dest=result,
            return_type=result.type,
        )

        self.assertTrue(emitted_invoke)
        self.assertEqual(entry.terminator.unwind_label, "landing")

    def test_zero_cost_eh_region_context_manager_restores_stack(self):
        class Lowerer(ExceptionLoweringMixin):
            pass

        lowerer = Lowerer()
        lowerer._init_exception_lowering_state()
        outer = MirEHRegion(name="outer", landing_pad=MirLandingPad(label="outer_landing"))
        inner = MirEHRegion(name="inner", landing_pad=MirLandingPad(label="inner_landing"))

        self.assertEqual(lowerer._zero_cost_eh_region_stack, [])
        with lowerer._zero_cost_eh_region(outer):
            self.assertEqual(lowerer._zero_cost_eh_region_stack, [outer])
            with lowerer._zero_cost_eh_region(inner):
                self.assertEqual(lowerer._zero_cost_eh_region_stack, [outer, inner])
            self.assertEqual(lowerer._zero_cost_eh_region_stack, [outer])
        self.assertEqual(lowerer._zero_cost_eh_region_stack, [])

    def test_zero_cost_eh_region_context_manager_restores_stack_after_exception(self):
        class Lowerer(ExceptionLoweringMixin):
            pass

        lowerer = Lowerer()
        lowerer._init_exception_lowering_state()
        region = MirEHRegion(name="try0", landing_pad=MirLandingPad(label="landing"))

        with self.assertRaises(ValueError):
            with lowerer._zero_cost_eh_region(region):
                raise ValueError("boom")

        self.assertEqual(lowerer._zero_cost_eh_region_stack, [])

    def test_zero_cost_catch_clauses_expand_builtin_exception_hierarchy(self):
        class Lowerer(ExceptionLoweringMixin, MirTypeHelperMixin):
            pass

        lowerer = Lowerer()
        lowerer._class_fields = {}
        catches = lowerer._zero_cost_catch_clauses(
            [("Exception", "err", [])],
            ["catch_exception"],
        )

        by_type = {clause.type_name: clause for clause in catches}
        self.assertIn("Exception", by_type)
        self.assertIn("TypeError", by_type)
        self.assertIn("ValueError", by_type)
        self.assertIn("RuntimeError", by_type)
        self.assertNotIn("StopIteration", by_type)
        self.assertEqual(by_type["ValueError"].target_label, "catch_exception")
        self.assertEqual(by_type["ValueError"].binding_name, "err")

    def test_zero_cost_catch_clauses_preserve_source_order_for_overlapping_handlers(self):
        class Lowerer(ExceptionLoweringMixin, MirTypeHelperMixin):
            pass

        lowerer = Lowerer()
        lowerer._class_fields = {}
        catches = lowerer._zero_cost_catch_clauses(
            [
                ("Exception", None, []),
                ("ValueError", None, []),
            ],
            ["catch_exception", "catch_value"],
        )

        value_cases = [clause for clause in catches if clause.type_name == "ValueError"]
        self.assertEqual(len(value_cases), 1)
        self.assertEqual(value_cases[0].target_label, "catch_exception")

    def test_zero_cost_catch_clauses_turn_base_exception_into_catch_all_and_stop(self):
        class Lowerer(ExceptionLoweringMixin, MirTypeHelperMixin):
            pass

        lowerer = Lowerer()
        lowerer._class_fields = {}
        catches = lowerer._zero_cost_catch_clauses(
            [
                ("BaseException", None, []),
                ("ValueError", None, []),
            ],
            ["catch_all", "catch_value"],
        )

        self.assertEqual(len(catches), 1)
        self.assertTrue(catches[0].catches_all)
        self.assertEqual(catches[0].target_label, "catch_all")

    def test_zero_cost_catch_clauses_include_user_exception_subclasses(self):
        class Lowerer(ExceptionLoweringMixin, MirTypeHelperMixin):
            pass

        lowerer = Lowerer()
        lowerer._class_fields = {"MyError": {}, "ChildError": {}}
        lowerer._classes = {
            "MyError": HirClass(name="MyError", base_types=[HirUnresolvedType("Exception")]),
            "ChildError": HirClass(name="ChildError", base_types=[HirUnresolvedType("MyError")]),
        }

        catches = lowerer._zero_cost_catch_clauses(
            [("Exception", None, [])],
            ["catch_exception"],
        )
        by_type = {clause.type_name: clause for clause in catches}

        self.assertIn("MyError", by_type)
        self.assertIn("ChildError", by_type)
        self.assertEqual(by_type["ChildError"].target_label, "catch_exception")


if __name__ == "__main__":
    unittest.main()
