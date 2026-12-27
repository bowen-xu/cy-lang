import tempfile
import unittest
from collections.abc import Container
from dataclasses import replace
from pathlib import Path
from typing import ClassVar

from cyc.hir.exception_effects import ExceptionEffectSummary
from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.metadata import HirTypeObjectConstructorCase
from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirClass,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirCrefType,
    HirDictLiteral,
    HirExpression,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirFuncType,
    HirIf,
    HirListLiteral,
    HirLiteral,
    HirModule,
    HirNameRef,
    HirNewExpr,
    HirNode,
    HirParam,
    HirPrimitiveType,
    HirPtrType,
    HirRaise,
    HirRefExpr,
    HirRefType,
    HirReturn,
    HirSetLiteral,
    HirStatement,
    HirSubscript,
    HirTry,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantConsExpr,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.symbol_identity import set_function_owner
from cyc.hir.type_identity import semantic_type_spelling
from cyc.mir.callable_storage_abi import clean_callable_storage_abi_for_type
from cyc.mir.cleanup_contract import CleanupEntry
from cyc.mir.eh import (
    DEFAULT_EH_PERSONALITY,
    MirBeginCatchInstr,
    MirCatchClause,
    MirCatchDispatchTerminator,
    MirCaughtExceptionField,
    MirCaughtExceptionFieldInstr,
    MirCleanupAction,
    MirCleanupKind,
    MirEHRegion,
    MirEndCatchInstr,
    MirInvokeTerminator,
    MirLandingPad,
    MirResumeTerminator,
    MirRethrowTerminator,
    MirThrowTerminator,
    build_catch_landing_sequence,
    build_try_catch_layout,
)
from cyc.mir.exception_abi import ExceptionLoweringMode
from cyc.mir.exception_abi_reason import (
    ExceptionAbiFallbackCode,
    ExceptionAbiFallbackReason,
)
from cyc.mir.exception_contract import ExceptBindingUseKind
from cyc.mir.exceptions import ExceptionLoweringMixin
from cyc.mir.expr_utils import ExpressionHelperMixin
from cyc.mir.expression_calls import CallExpressionLoweringMixin
from cyc.mir.expression_result_storage import ExpressionResultStorageMixin
from cyc.mir.function_contract import (
    FunctionCaptureParameterModes,
    LegacyCallableStorageTargetCollection,
)
from cyc.mir.function_params import FunctionParamLoweringMixin
from cyc.mir.functions import FunctionLoweringMixin
from cyc.mir.ir import MirFunction, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.lower import MirLowerer
from cyc.mir.type_helpers import MirTypeHelperMixin
from cyc.mir.variants import VariantLoweringMixin


def _type_object_constructor_case(
    constructor: HirFunction | None,
    *,
    class_name: str = "RuntimeCase",
    class_definition: HirClass | None = None,
    type_object_index: int | None = None,
) -> HirTypeObjectConstructorCase:
    """Build strongly typed constructor cases for MIR exception/call-target tests."""

    if class_definition is None:
        class_definition = HirClass(name=class_name)
    result_type = HirUnresolvedType(name=class_name)
    result_variant_type = HirVariantType(members=[result_type])
    return HirTypeObjectConstructorCase(
        class_definition=class_definition,
        constructor=constructor,
        arguments=(),
        keyword_arguments={},
        result_index=0,
        result_variant_type=result_variant_type,
        actual_type=result_type,
        type_object_index=type_object_index,
    )


class MirEHModelTests(unittest.TestCase):
    def _external_varargs_helper(self, name: str, return_type=None) -> HirFunction:
        helper = HirFunction(
            name=name,
            params=[
                HirParam(
                    name="args",
                    type_annotation=HirPrimitiveType(kind=PrimitiveKind.INT64),
                    is_args=True,
                )
            ],
            return_type=return_type,
            body=[],
        )
        helper.provenance.origin_module_name = "dep"
        return helper

    def _zero_cost_throwing_helper(
        self, name: str, exception_name: str = "ValueError"
    ) -> HirFunction:
        return HirFunction(
            name=name,
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            body=[HirRaise(expr=HirNameRef(name=exception_name))],
        )

    def test_module_lifecycle_zero_cost_gate_rejects_unknown_declarations(self):
        lowerer = MirLowerer()
        module = HirModule(name="case", declarations=[HirNode()])

        self.assertFalse(lowerer._module_lifecycle_supports_zero_cost_fast_path(module))

    def test_internal_module_lifecycle_mode_uses_single_zero_cost_gate(self):
        lowerer = MirLowerer()
        lowerer._module_global_decls = []
        lowerer._module_lifecycle_zero_cost_enabled = True

        self.assertTrue(
            lowerer._internal_module_function_supports_zero_cost_lifecycle(
                "__cy_module_init"
            )
        )
        self.assertTrue(
            lowerer._internal_module_function_supports_zero_cost_lifecycle(
                "__cy_module_fini"
            )
        )
        self.assertEqual(
            lowerer._internal_module_function_exception_lowering_mode(
                "__cy_module_init"
            ),
            ExceptionLoweringMode.ZERO_COST,
        )
        self.assertEqual(
            lowerer._internal_module_function_exception_lowering_mode(
                "__cy_module_fini"
            ),
            ExceptionLoweringMode.ZERO_COST,
        )

    def test_internal_module_lifecycle_mode_rejects_non_lifecycle_names(self):
        lowerer = MirLowerer()
        lowerer._module_global_decls = []
        lowerer._module_lifecycle_zero_cost_enabled = True

        self.assertFalse(
            lowerer._internal_module_function_supports_zero_cost_lifecycle(
                "__cy_helper"
            )
        )
        with self.assertRaisesRegex(
            ValueError, "Unsupported internal module lifecycle function"
        ):
            lowerer._internal_module_function_exception_lowering_mode("__cy_helper")
        with self.assertRaisesRegex(
            ValueError, "Unsupported internal module lifecycle function"
        ):
            lowerer._begin_internal_module_function("__cy_helper")

    def test_internal_module_lifecycle_rejects_legacy_fallback_when_gate_is_disabled(
        self,
    ):
        lowerer = MirLowerer()
        lowerer._module_global_decls = []
        lowerer._module_lifecycle_zero_cost_enabled = False

        self.assertFalse(
            lowerer._internal_module_function_supports_zero_cost_lifecycle(
                "__cy_module_init"
            )
        )
        with self.assertRaisesRegex(
            TypeError, "unsupported zero-cost module lifecycle boundary"
        ):
            lowerer._internal_module_function_exception_lowering_mode(
                "__cy_module_init"
            )
        with self.assertRaisesRegex(
            TypeError, "unsupported zero-cost module lifecycle boundary"
        ):
            lowerer._begin_internal_module_function("__cy_module_init")

    def test_function_exception_state_rejects_unknown_lowering_mode(self):
        lowerer = MirLowerer()
        mf = MirFunction(name="bad")
        mf.exception_lowering_mode = object()

        with self.assertRaisesRegex(TypeError, "unsupported exception lowering mode"):
            lowerer._setup_function_exception_state(mf)

    def test_function_exception_state_rejects_removed_legacy_shim(self):
        lowerer = MirLowerer()
        mf = MirFunction(
            name="legacy",
            exception_lowering_mode=ExceptionLoweringMode.LEGACY_STATE,
        )

        with self.assertRaisesRegex(
            TypeError, "legacy exception state shim has been removed"
        ):
            lowerer._setup_function_exception_state(mf)

    def test_assignment_helper_gate_rejects_unbridgeable_explicit_abi_helper(self):
        lowerer = MirLowerer(externalize_imported_dependencies=True)
        lowerer._module_name = "case"
        target = HirNameRef(name="right")
        value = HirNameRef(name="left")
        stmt = HirAssign(target=target, value=value)
        assign_func = HirFunction(
            name="Box____assign__",
            params=[
                HirParam(
                    name="args",
                    type_annotation=HirPrimitiveType(kind=PrimitiveKind.INT64),
                    is_args=True,
                )
            ],
            body=[],
        )
        assign_func.provenance.origin_module_name = "dep"
        stmt.class_assign_function = assign_func

        self.assertTrue(
            lowerer._assign_stmt_calls_unbridgeable_explicit_exception_abi_function(
                stmt
            )
        )

    def test_static_unbridgeable_explicit_abi_predicate_ignores_non_exception_abi_helper(
        self,
    ):
        lowerer = MirLowerer()
        main_func = HirFunction(
            name="main",
            params=[
                HirParam(
                    name="args",
                    type_annotation=HirPrimitiveType(kind=PrimitiveKind.INT64),
                    is_args=True,
                )
            ],
            body=[],
        )

        self.assertFalse(lowerer._is_legacy_callable_storage_target(main_func))
        self.assertFalse(
            lowerer._static_function_uses_unbridgeable_explicit_exception_abi(main_func)
        )

    def test_unsupported_exception_boundary_is_separate_from_legacy_callable_inventory(
        self,
    ):
        lowerer = MirLowerer()
        lowerer._function_supports_zero_cost_fast_path = lambda _: False
        lowerer._legacy_callable_storage_target_names = {"helper"}
        helper = HirFunction(name="helper")
        method = HirFunction(name="Box__run")
        set_function_owner(method, "Box")
        method.source_name = "run"
        destructor = HirFunction(name="Box____del__")
        set_function_owner(destructor, "Box")
        destructor.source_name = "__del__"
        main_func = HirFunction(name="main")

        self.assertTrue(lowerer._function_is_unsupported_exception_abi_boundary(helper))
        self.assertTrue(lowerer._function_is_unsupported_exception_abi_boundary(method))
        self.assertTrue(
            lowerer._function_is_unsupported_exception_abi_boundary(destructor)
        )
        self.assertFalse(
            lowerer._function_is_unsupported_exception_abi_boundary(main_func)
        )
        self.assertTrue(lowerer._is_legacy_callable_storage_target(helper))
        self.assertFalse(lowerer._is_legacy_callable_storage_target(method))
        self.assertFalse(lowerer._is_legacy_callable_storage_target(destructor))
        self.assertFalse(lowerer._is_legacy_callable_storage_target(main_func))

    def test_protocol_method_support_rejects_unsupported_exception_boundary(self):
        lowerer = MirLowerer()
        lowerer._function_supports_zero_cost_fast_path = lambda _: False
        destructor = HirFunction(name="Box____del__")
        set_function_owner(destructor, "Box")
        destructor.source_name = "__del__"

        self.assertFalse(
            lowerer._sequence_protocol_method_supports_zero_cost_fast_path(destructor)
        )
        self.assertFalse(
            lowerer._iterator_iter_method_supports_zero_cost_fast_path(destructor)
        )
        self.assertFalse(
            lowerer._iterator_next_method_supports_zero_cost_fast_path(destructor)
        )

    def test_may_unwind_destructor_cleanup_uses_eh_aware_call(self):
        lowerer = MirLowerer()
        destructor = HirFunction(name="__del__", params=[], return_type=None, body=[])
        destructor.source_name = "__del__"
        set_function_owner(destructor, "Box")
        lowerer._classes = {
            "Box": HirClass(name="Box", members=[destructor]),
        }
        lowerer._function_exception_effect_summary = lambda func, _seen: (
            ExceptionEffectSummary.throwing("TestError")
            if func is destructor
            else ExceptionEffectSummary.no_effect()
        )

        mf = MirFunction(
            name="cleanup_owner",
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
        )
        entry = mf.new_block("entry")
        mf.entry_block = entry
        lowerer._current_func = mf
        lowerer._current_block = entry
        lowerer._cleanup_vars = []
        lowerer._scope_stack = []
        landing = MirLandingPad(label="outer_landing", cleanup=True)
        mf.landing_blocks[landing.label] = landing
        lowerer._zero_cost_eh_region_stack = [
            MirEHRegion(name="outer", landing_pad=landing),
        ]

        alloc = MirVar(name="%item_addr", type=HirUnresolvedType(name="Box"))
        mf.locals.append(alloc)

        lowerer._emit_class_destructor_for_addr(alloc, "Box")

        # Python-style __del__ is strictly non-throwing externally, so call sites emit plain CALL directly.
        self.assertIsNone(entry.terminator)
        calls = [
            instr.lhs.value
            for instr in entry.instructions
            if instr.opcode == Opcode.CALL and instr.lhs is not None
        ]
        self.assertEqual(calls, ["Box____del__"])
        self.assertIs(lowerer._current_block, entry)

    def test_may_unwind_destructor_does_not_recursively_create_cleanup_landing(self):
        lowerer = MirLowerer()
        destructor = HirFunction(name="__del__", params=[], return_type=None, body=[])
        destructor.source_name = "__del__"
        set_function_owner(destructor, "Box")
        lowerer._classes = {
            "Box": HirClass(name="Box", members=[destructor]),
        }
        lowerer._function_exception_effect_summary = lambda func, _seen: (
            ExceptionEffectSummary.throwing("TestError")
            if func is destructor
            else ExceptionEffectSummary.no_effect()
        )

        mf = MirFunction(
            name="cleanup_owner",
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
        )
        entry = mf.new_block("entry")
        mf.entry_block = entry
        lowerer._current_func = mf
        lowerer._current_block = entry
        lowerer._scope_stack = []
        lowerer._zero_cost_eh_region_stack = []
        alloc = MirVar(name="%item_addr", type=HirUnresolvedType(name="Box"))
        mf.locals.append(alloc)
        lowerer._var_map = {"item": alloc}
        lowerer._cleanup_vars = [CleanupEntry("class", "item", "Box")]

        cleanup_label = lowerer._zero_cost_function_cleanup_unwind_label()

        cleanup_blocks = [
            label for label in mf.blocks if label.startswith("function_cleanup_landing")
        ]
        self.assertEqual(cleanup_blocks, [cleanup_label])
        self.assertNotIn("eh_active_unwind_terminate", mf.blocks)
        cleanup_block = mf.blocks[cleanup_label]
        calls = [
            instr.lhs.value
            for instr in cleanup_block.instructions
            if instr.opcode == Opcode.CALL and instr.lhs is not None
        ]
        self.assertEqual(calls, ["Box____del__"])
        self.assertIsInstance(cleanup_block.terminator, MirResumeTerminator)

    def test_may_unwind_destructor_cleanup_landing_cleans_only_remaining_entries(self):
        lowerer = MirLowerer()
        first_destructor = HirFunction(
            name="__del__", params=[], return_type=None, body=[]
        )
        first_destructor.source_name = "__del__"
        set_function_owner(first_destructor, "First")
        second_destructor = HirFunction(
            name="__del__", params=[], return_type=None, body=[]
        )
        second_destructor.source_name = "__del__"
        set_function_owner(second_destructor, "Second")
        lowerer._classes = {
            "First": HirClass(name="First", members=[first_destructor]),
            "Second": HirClass(name="Second", members=[second_destructor]),
        }
        lowerer._function_exception_effect_summary = lambda func, _seen: (
            ExceptionEffectSummary.throwing("TestError")
            if func is second_destructor
            else ExceptionEffectSummary.no_effect()
        )

        mf = MirFunction(
            name="cleanup_owner",
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
        )
        entry = mf.new_block("entry")
        mf.entry_block = entry
        lowerer._current_func = mf
        lowerer._current_block = entry
        lowerer._scope_stack = []
        lowerer._zero_cost_eh_region_stack = []
        first_alloc = MirVar(name="%first_addr", type=HirUnresolvedType(name="First"))
        second_alloc = MirVar(
            name="%second_addr", type=HirUnresolvedType(name="Second")
        )
        mf.locals.extend([first_alloc, second_alloc])
        lowerer._var_map = {"first": first_alloc, "second": second_alloc}
        lowerer._cleanup_vars = [
            CleanupEntry("class", "first", "First"),
            CleanupEntry("class", "second", "Second"),
        ]

        lowerer._emit_cleanup_range(0, 2)

        self.assertIsNone(entry.terminator)
        cleanup_calls = [
            instr.lhs.value
            for instr in entry.instructions
            if instr.opcode == Opcode.CALL and instr.lhs is not None
        ]
        self.assertEqual(cleanup_calls, ["Second____del__", "First____del__"])
        self.assertFalse(
            any(
                label.startswith("remaining_cleanup_landing")
                for label in mf.blocks
            )
        )

    def test_zero_cost_function_signature_does_not_mark_explicit_exception_abi(self):
        lowerer = MirLowerer()
        func = HirFunction(
            name="leaf",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            body=[HirReturn(value=HirLiteral(value=0, kind="int"))],
        )

        mf = lowerer._function_signature(func)

        self.assertEqual(mf.exception_lowering_mode, ExceptionLoweringMode.ZERO_COST)
        self.assertEqual([param.name for param in mf.params], [])

    def test_user_arithmetic_operator_rejects_direct_numeric_opcode_fallback(self):
        lowerer = MirLowerer()
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        left = HirLiteral(value=1, kind="int")
        left.resolved_type = int_type
        right = HirLiteral(value=2, kind="int")
        right.resolved_type = int_type
        expr = HirBinOp(left=left, op="+", right=right)
        expr.resolved_type = int_type
        lowerer._primitive_binop_target = lambda _expr, *_args: None
        mf = MirFunction(
            name="caller", exception_lowering_mode=ExceptionLoweringMode.ZERO_COST
        )
        entry = mf.new_block("entry")
        mf.entry_block = entry
        lowerer._current_func = mf
        lowerer._current_block = entry

        with self.assertRaisesRegex(TypeError, "direct numeric MIR opcode fallback"):
            lowerer._lower_binop_expr(expr)

    def test_string_concat_is_not_rejected_by_numeric_opcode_fallback_guard(self):
        lowerer = MirLowerer()
        str_type = HirUnresolvedType(name="str")
        left = HirLiteral(value="woof ", kind="str")
        left.resolved_type = str_type
        right = HirLiteral(value="cy", kind="str")
        right.resolved_type = str_type
        expr = HirBinOp(left=left, op="+", right=right)
        expr.resolved_type = str_type
        lowerer._primitive_binop_target = lambda _expr, *_args: None
        mf = MirFunction(
            name="caller", exception_lowering_mode=ExceptionLoweringMode.ZERO_COST
        )
        entry = mf.new_block("entry")
        mf.entry_block = entry
        lowerer._current_func = mf
        lowerer._current_block = entry

        result, result_type = lowerer._lower_binop_expr(expr)

        self.assertEqual(result_type, str_type)
        self.assertEqual(result.type, str_type)

    def test_varargs_template_signature_rejects_zero_cost_exception_boundary(self):
        lowerer = MirLowerer()
        func = self._external_varargs_helper("legacy")

        with self.assertRaisesRegex(
            TypeError, "unsupported zero-cost exception boundary"
        ):
            lowerer._function_signature(func)

    def test_plain_unsupported_function_signature_rejects_zero_cost_exception_boundary(
        self,
    ):
        lowerer = MirLowerer()
        func = HirFunction(
            name="unsupported",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            body=[HirReturn(value=HirLiteral(value=0, kind="int"))],
        )
        lowerer._function_supports_zero_cost_fast_path = lambda candidate: False

        with self.assertRaisesRegex(
            TypeError, "unsupported zero-cost exception boundary"
        ):
            lowerer._function_signature(func)

    def test_plain_unsupported_method_rejects_zero_cost_exception_boundary(self):
        lowerer = MirLowerer()
        cls = HirClass(name="Box")
        method = HirFunction(
            name="Box__unsupported",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            body=[HirReturn(value=HirLiteral(value=0, kind="int"))],
        )
        set_function_owner(method, "Box")
        method.source_name = "unsupported"
        lowerer._function_supports_zero_cost_fast_path = lambda candidate: False

        with self.assertRaisesRegex(
            TypeError, "unsupported zero-cost exception boundary"
        ):
            lowerer._lower_method(method, cls)

    def test_fixed_varargs_instance_uses_zero_cost_signature(self):
        lowerer = MirLowerer()
        source_template = self._external_varargs_helper("sum_all")
        instance = HirFunction(
            name="sum_all__va_1_int64",
            params=[
                HirParam(
                    name="_args_0",
                    type_annotation=HirPrimitiveType(kind=PrimitiveKind.INT64),
                )
            ],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            body=[HirReturn(value=HirNameRef(name="_args_0"))],
        )
        instance.specialization.mark_instance(
            FunctionSpecializationKind.VARARGS,
            template=source_template,
        )

        self.assertFalse(lowerer._is_varargs_template(instance))
        mf = lowerer._function_signature(instance)

        self.assertEqual(mf.exception_lowering_mode, ExceptionLoweringMode.ZERO_COST)
        self.assertNotIn("%__cy_legacy_exc_state", [param.name for param in mf.params])
        self.assertTrue(
            lowerer._function_signature_supports_no_unwind_container_fast_path(instance)
        )

    def test_module_global_class_initializer_ignores_non_exception_abi_assign_helper(
        self,
    ):
        lowerer = MirLowerer()
        lowerer._classes = {"Box": HirClass(name="Box")}
        decl = HirVarDecl(name="box", initializer=HirNameRef(name="value"))
        decl.class_assign_function = HirFunction(
            name="main",
            params=[
                HirParam(
                    name="args",
                    type_annotation=HirPrimitiveType(kind=PrimitiveKind.INT64),
                    is_args=True,
                )
            ],
            body=[],
        )

        self.assertTrue(
            lowerer._module_global_class_initializer_is_zero_cost_safe(decl, "Box")
        )

    def test_list_value_matcher_accepts_dict_tuple_container_callable_metadata(self):
        lowerer = MirLowerer()
        i64 = HirPrimitiveType(kind=PrimitiveKind.INT64)
        callable_type = HirFuncType(params=[i64], return_type=i64)

        def register_class(name, field_name, field_type):
            decl = HirVarDecl(name=field_name, type_annotation=field_type)
            decl.resolved_type = field_type
            cls = HirClass(name=name, members=[decl])
            cls.direct_field_types = {field_name: field_type}
            cls.field_types = {field_name: field_type}
            lowerer._classes[name] = cls
            return HirUnresolvedType(name=name)

        list_fn = register_class("ListFn", "__data", HirPtrType(callable_type))
        tuple_list_type = HirTupleType([list_fn])
        dict_tuple_list = register_class(
            "DictTupleList", "__values", HirPtrType(tuple_list_type)
        )
        list_dict_tuple_list_type = register_class(
            "ListDictTupleList", "__data", HirPtrType(dict_tuple_list)
        )
        abi1 = lowerer._callable_storage_abi_for_clean_signature(
            list_dict_tuple_list_type
        )
        self.assertIsNotNone(abi1)
        assert abi1 is not None
        self.assertEqual(
            abi1.describe(),
            "fields(__data=ref(fields(__values=ref(tuple(fields(__data=ref(callable(clean))))))))",
        )

        dict_fn = register_class("DictFn", "__values", HirPtrType(callable_type))
        tuple_dict_type = HirTupleType([dict_fn])
        dict_tuple_dict = register_class(
            "DictTupleDict", "__values", HirPtrType(tuple_dict_type)
        )
        list_dict_tuple_dict_type = register_class(
            "ListDictTupleDict", "__data", HirPtrType(dict_tuple_dict)
        )
        abi2 = lowerer._callable_storage_abi_for_clean_signature(
            list_dict_tuple_dict_type
        )
        self.assertIsNotNone(abi2)
        assert abi2 is not None
        self.assertEqual(
            abi2.describe(),
            "fields(__data=ref(fields(__values=ref(tuple(fields(__values=ref(callable(clean))))))))",
        )

        dict_list_type = register_class("DictList", "__values", HirPtrType(list_fn))
        abi3 = lowerer._callable_storage_abi_for_clean_signature(dict_list_type)
        self.assertIsNotNone(abi3)
        assert abi3 is not None
        self.assertEqual(
            abi3.describe(),
            "fields(__values=ref(fields(__data=ref(callable(clean)))))",
        )

    def test_clean_callable_context_does_not_leak_from_single_if_branch(self):
        lowerer = MirLowerer()
        callable_type = HirFuncType(
            params=[], return_type=HirPrimitiveType(kind=PrimitiveKind.INT64)
        )
        clean_target = HirFunction(
            name="clean",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            body=[],
        )
        local_decl = HirVarDecl(name="g", type_annotation=callable_type)
        assign_target = HirNameRef(name="g")
        assign_target.resolved_type = callable_type
        assign_value = HirNameRef(name="clean")
        assign_value.resolved_def = clean_target
        call_callee = HirNameRef(name="g")
        call_callee.resolved_type = callable_type
        call = HirCall(callee=call_callee, args=[])
        call.resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        func = HirFunction(
            name="caller",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            body=[
                local_decl,
                HirIf(
                    cond=HirLiteral(value=True, kind="bool"),
                    then_body=[HirAssign(target=assign_target, value=assign_value)],
                ),
                HirReturn(value=call),
            ],
        )

        self.assertFalse(lowerer._function_supports_zero_cost_fast_path(func))

    def test_clean_callable_context_is_visible_inside_if_branch(self):
        lowerer = MirLowerer()
        callable_type = HirFuncType(
            params=[], return_type=HirPrimitiveType(kind=PrimitiveKind.INT64)
        )
        clean_target = HirFunction(
            name="clean",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            body=[],
        )
        assign_target = HirNameRef(name="g")
        assign_target.resolved_type = callable_type
        assign_value = HirNameRef(name="clean")
        assign_value.resolved_def = clean_target
        call_callee = HirNameRef(name="g")
        call_callee.resolved_type = callable_type
        call = HirCall(callee=call_callee, args=[])
        call.resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        func = HirFunction(
            name="caller",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            body=[
                HirVarDecl(name="g", type_annotation=callable_type),
                HirIf(
                    cond=HirLiteral(value=True, kind="bool"),
                    then_body=[
                        HirAssign(target=assign_target, value=assign_value),
                        HirReturn(value=call),
                    ],
                    else_body=[HirReturn(value=HirLiteral(value=0, kind="int"))],
                ),
            ],
        )

        self.assertTrue(lowerer._function_supports_zero_cost_fast_path(func))

    def _register_std_container_class(
        self,
        classes: dict[str, HirClass],
        name: str,
        template_name: str,
        type_args: list[object],
        field_name: str,
        field_type,
    ) -> HirUnresolvedType:
        field_decl = HirVarDecl(name=field_name, type_annotation=field_type)
        field_decl.resolved_type = field_type
        cls = HirClass(name=name, members=[field_decl])
        cls.provenance.origin_module_name = "std"
        cls.provenance.is_std_prelude = True
        cls.is_generic_class_instance = True
        cls.generic_class_template = HirClass(name=template_name)
        cls.generic_type_args = list(type_args)
        cls.direct_field_types = {field_name: field_type}
        cls.field_types = {field_name: field_type}
        classes[name] = cls
        return HirUnresolvedType(name=name)

    def test_clean_callable_list_iterator_context_updates_on_assignment(self):
        lowerer = MirLowerer()
        callable_type = HirFuncType(
            params=[HirPrimitiveType(kind=PrimitiveKind.INT64)],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        list_type = self._register_std_container_class(
            lowerer._classes,
            "list__fn",
            "list",
            [callable_type],
            "__data",
            HirPtrType(callable_type),
        )
        iterator_type = self._register_std_container_class(
            lowerer._classes,
            "list_iterator__fn",
            "list_iterator",
            [callable_type],
            "__list",
            HirPtrType(list_type),
        )
        target = HirNameRef(name="it")
        target.resolved_type = iterator_type
        source = HirNameRef(name="values")
        source.resolved_type = list_type
        iter_call = HirCall(callee=HirNameRef(name="iter"), args=[source])
        iter_call.resolved_type = iterator_type
        stmt = HirAssign(target=target, value=iter_call)
        clean_context = {
            "callable": set(),
            "callable_list": {"values"},
            "callable_dict": set(),
            "callable_set": set(),
            "callable_tuple": set(),
            "callable_list_iterator": set(),
            "callable_tuple_iterator": set(),
            "callable_dict_view_iterator": set(),
            "legacy_callable_boundary": set(),
            "vref_list_iterator": set(),
            "vref_dict_view_iterator": set(),
        }

        lowerer._update_zero_cost_support_context_from_assign(stmt, clean_context)

        self.assertIn("it", clean_context["callable_list_iterator"])

    def test_clean_callable_set_iterator_context_updates_on_assignment(self):
        lowerer = MirLowerer()
        callable_type = HirFuncType(
            params=[HirPrimitiveType(kind=PrimitiveKind.INT64)],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        set_type = self._register_std_container_class(
            lowerer._classes,
            "set__fn",
            "set",
            [callable_type],
            "__elems",
            HirPtrType(callable_type),
        )
        iterator_type = self._register_std_container_class(
            lowerer._classes,
            "set_iterator__fn",
            "set_iterator",
            [callable_type],
            "__set",
            HirPtrType(set_type),
        )
        target = HirNameRef(name="it")
        target.resolved_type = iterator_type
        source = HirNameRef(name="values")
        source.resolved_type = set_type
        iter_call = HirCall(callee=HirNameRef(name="iter"), args=[source])
        iter_call.resolved_type = iterator_type
        stmt = HirAssign(target=target, value=iter_call)
        clean_context = {
            "callable": set(),
            "callable_list": set(),
            "callable_dict": set(),
            "callable_set": {"values"},
            "callable_tuple": set(),
            "callable_list_iterator": set(),
            "callable_set_iterator": set(),
            "callable_tuple_iterator": set(),
            "callable_dict_view_iterator": set(),
            "legacy_callable_boundary": set(),
            "vref_list_iterator": set(),
            "vref_dict_view_iterator": set(),
        }

        lowerer._update_zero_cost_support_context_from_assign(stmt, clean_context)

        self.assertIn("it", clean_context["callable_set_iterator"])

    def test_plain_dict_views_and_iterators_support_zero_cost_fast_path(self):
        lowerer = MirLowerer()
        i64 = HirPrimitiveType(kind=PrimitiveKind.INT64)
        dict_type = self._register_std_container_class(
            lowerer._classes,
            "dict__i64_i64",
            "dict",
            [i64, i64],
            "__values",
            HirPtrType(i64),
        )
        values_view = self._register_std_container_class(
            lowerer._classes,
            "dict_values__i64_i64",
            "dict_values",
            [i64, i64],
            "__dict",
            HirPtrType(dict_type),
        )
        items_view = self._register_std_container_class(
            lowerer._classes,
            "dict_items__i64_i64",
            "dict_items",
            [i64, i64],
            "__dict",
            HirPtrType(dict_type),
        )
        dict_iterator = self._register_std_container_class(
            lowerer._classes,
            "dict_key_iterator__i64_i64",
            "dict_key_iterator",
            [i64, i64],
            "__dict",
            HirPtrType(dict_type),
        )
        values_iterator = self._register_std_container_class(
            lowerer._classes,
            "dict_value_iterator__i64_i64",
            "dict_value_iterator",
            [i64, i64],
            "__dict",
            HirPtrType(dict_type),
        )
        items_iterator = self._register_std_container_class(
            lowerer._classes,
            "dict_item_iterator__i64_i64",
            "dict_item_iterator",
            [i64, i64],
            "__dict",
            HirPtrType(dict_type),
        )

        self.assertTrue(lowerer._type_supports_zero_cost_fast_path(dict_type))
        self.assertTrue(lowerer._type_supports_zero_cost_fast_path(values_view))
        self.assertTrue(lowerer._type_supports_zero_cost_fast_path(items_view))
        self.assertTrue(lowerer._type_supports_zero_cost_fast_path(dict_iterator))
        self.assertTrue(lowerer._type_supports_zero_cost_fast_path(values_iterator))
        self.assertTrue(lowerer._type_supports_zero_cost_fast_path(items_iterator))

    def test_clean_callable_set_iterator_loop_target_updates_callable_context(self):
        lowerer = MirLowerer()
        callable_type = HirFuncType(
            params=[HirPrimitiveType(kind=PrimitiveKind.INT64)],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        iterator_type = self._register_std_container_class(
            lowerer._classes,
            "set_iterator__fn",
            "set_iterator",
            [callable_type],
            "__elems",
            HirPtrType(callable_type),
        )
        iterable = HirNameRef(name="it")
        iterable.resolved_type = iterator_type
        target_decl = HirVarDecl(name="f", type_annotation=callable_type)
        target_decl.resolved_type = callable_type
        stmt = HirFor(target="f", iterable=iterable, body=[])
        stmt.target_declarations = [target_decl]
        clean_context = {
            "callable": set(),
            "callable_list": set(),
            "callable_dict": set(),
            "callable_set": set(),
            "callable_tuple": set(),
            "callable_array": set(),
            "callable_list_iterator": set(),
            "callable_set_iterator": {"it"},
            "callable_tuple_iterator": set(),
            "callable_array_iterator": set(),
            "callable_dict_view_iterator": set(),
            "legacy_callable_boundary": set(),
            "vref_list_iterator": set(),
            "vref_dict_view_iterator": set(),
        }

        lowerer._update_zero_cost_support_context_from_for_targets(stmt, clean_context)

        self.assertIn("f", clean_context["callable"])

    def test_clean_callable_set_iterator_context_reaches_thrown_name_scan(self):
        lowerer = MirLowerer()
        i64 = HirPrimitiveType(kind=PrimitiveKind.INT64)
        callable_type = HirFuncType(params=[i64], return_type=i64)
        set_type = self._register_std_container_class(
            lowerer._classes,
            "set__fn",
            "set",
            [callable_type],
            "__elems",
            HirPtrType(callable_type),
        )
        iterator_type = self._register_std_container_class(
            lowerer._classes,
            "set_iterator__fn",
            "set_iterator",
            [callable_type],
            "__set",
            HirPtrType(set_type),
        )
        source = HirNameRef(name="values")
        source.resolved_type = set_type
        iter_call = HirCall(callee=HirNameRef(name="iter"), args=[source])
        iter_call.resolved_type = iterator_type
        iterator_decl = HirVarDecl(
            name="it", type_annotation=iterator_type, initializer=iter_call
        )
        iterator_decl.resolved_type = iterator_type
        iterable = HirNameRef(name="it")
        iterable.resolved_type = iterator_type
        target_decl = HirVarDecl(name="f", type_annotation=callable_type)
        target_decl.resolved_type = callable_type
        callee = HirNameRef(name="f")
        callee.resolved_type = callable_type
        call = HirCall(callee=callee, args=[HirLiteral(value=1, kind="int")])
        call.resolved_type = i64
        loop = HirFor(target="f", iterable=iterable, body=[HirReturn(value=call)])
        loop.target_declarations = [target_decl]
        func = HirFunction(
            name="subject", params=[], return_type=i64, body=[iterator_decl, loop]
        )

        thrown_names = lowerer._body_unwind_exception_names_in_zero_cost_context(
            func.body,
            func,
            set(),
            clean_callable_set_names={"values"},
        )

        self.assertEqual(thrown_names, {"BaseException"})

    def test_finally_return_scan_initializes_context_before_if_branches(self):
        lowerer = MirLowerer()
        i64 = HirPrimitiveType(kind=PrimitiveKind.INT64)
        branch = HirIf(
            cond=HirLiteral(value=True, kind="bool"),
            then_body=[HirReturn(value=HirLiteral(value=1, kind="int"))],
            else_body=[HirReturn(value=HirLiteral(value=2, kind="int"))],
        )
        func = HirFunction(name="subject", params=[], return_type=i64, body=[branch])

        supported, saw_return = lowerer._try_finally_return_body_supports_zero_cost(
            func.body,
            func,
            set(),
        )

        self.assertTrue(supported)
        self.assertTrue(saw_return)

    def test_owned_container_fast_path_does_not_leak_clean_callable_context_from_if_branch(
        self,
    ):
        lowerer = MirLowerer()
        callable_type = HirFuncType(
            params=[], return_type=HirPrimitiveType(kind=PrimitiveKind.INT64)
        )
        list_type = self._register_std_container_class(
            lowerer._classes,
            "list__fn",
            "list",
            [callable_type],
            "__data",
            HirPtrType(callable_type),
        )
        clean_target = HirFunction(
            name="clean",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            body=[],
        )
        assign_target = HirNameRef(name="g")
        assign_target.resolved_type = callable_type
        assign_value = HirNameRef(name="clean")
        assign_value.resolved_def = clean_target
        list_value = HirNameRef(name="g")
        list_value.resolved_type = callable_type
        list_literal = HirListLiteral(elements=[list_value])
        list_literal.resolved_type = list_type
        values_decl = HirVarDecl(
            name="values",
            type_annotation=list_type,
            initializer=list_literal,
        )
        values_decl.resolved_type = list_type
        func = HirFunction(
            name="subject",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            body=[
                HirVarDecl(name="g", type_annotation=callable_type),
                HirIf(
                    cond=HirLiteral(value=True, kind="bool"),
                    then_body=[HirAssign(target=assign_target, value=assign_value)],
                ),
                values_decl,
            ],
        )

        self.assertFalse(
            lowerer._function_allows_owned_runtime_container_fast_path(func)
        )

    def test_setitem_helper_gate_rejects_unbridgeable_explicit_abi_helper(self):
        lowerer = MirLowerer(externalize_imported_dependencies=True)
        lowerer._module_name = "case"
        target = HirSubscript(
            obj=HirNameRef(name="seq"),
            index=HirLiteral(value=0, kind="int"),
        )
        value = HirNameRef(name="value")
        stmt = HirAssign(target=target, value=value)
        setitem_func = HirFunction(
            name="Seq____setitem__",
            params=[
                HirParam(
                    name="args",
                    type_annotation=HirPrimitiveType(kind=PrimitiveKind.INT64),
                    is_args=True,
                )
            ],
            body=[],
        )
        setitem_func.provenance.origin_module_name = "dep"
        target.resolved_setitem = setitem_func

        self.assertTrue(
            lowerer._setitem_stmt_calls_unbridgeable_explicit_exception_abi_function(
                stmt
            )
        )

    def test_destructure_setitem_helper_gate_rejects_unbridgeable_explicit_abi_helper(
        self,
    ):
        lowerer = MirLowerer(externalize_imported_dependencies=True)
        lowerer._module_name = "case"
        subscript_target = HirSubscript(
            obj=HirNameRef(name="seq"),
            index=HirLiteral(value=0, kind="int"),
        )
        stmt = HirAssign(
            target=HirTupleLiteral(
                elements=[HirNameRef(name="head"), subscript_target]
            ),
            value=HirNameRef(name="pair"),
        )
        setitem_func = HirFunction(
            name="Seq____setitem__",
            params=[
                HirParam(
                    name="args",
                    type_annotation=HirPrimitiveType(kind=PrimitiveKind.INT64),
                    is_args=True,
                )
            ],
            body=[],
        )
        setitem_func.provenance.origin_module_name = "dep"
        subscript_target.resolved_setitem = setitem_func

        self.assertTrue(
            lowerer._setitem_stmt_calls_unbridgeable_explicit_exception_abi_function(
                stmt
            )
        )

    def test_sequence_for_helper_gate_rejects_unbridgeable_explicit_abi_helper(self):
        lowerer = MirLowerer(externalize_imported_dependencies=True)
        lowerer._module_name = "case"
        iterable = HirNameRef(name="seq")
        iterable.resolved_type = HirUnresolvedType(name="Seq")
        stmt = HirFor(target="item", iterable=iterable, body=[])
        stmt.loop_dispatch.sequence_len_function = self._external_varargs_helper(
            "Seq____len__",
            HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        stmt.loop_dispatch.sequence_getitem_function = self._external_varargs_helper(
            "Seq____getitem__",
            HirPrimitiveType(kind=PrimitiveKind.INT64),
        )

        self.assertTrue(lowerer._stmt_uses_sequence_protocol_lowering(stmt))
        self.assertFalse(
            lowerer._sequence_protocol_stmt_supports_zero_cost_fast_path(stmt)
        )

    def test_sequence_membership_helper_gate_rejects_unbridgeable_explicit_abi_helper(
        self,
    ):
        lowerer = MirLowerer(externalize_imported_dependencies=True)
        lowerer._module_name = "case"
        left = HirNameRef(name="needle")
        right = HirNameRef(name="seq")
        right.resolved_type = HirUnresolvedType(name="Seq")
        expr = HirBinOp(op="in", left=left, right=right)
        expr.membership_dispatch.sequence_len_function = self._external_varargs_helper(
            "Seq____len__",
            HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        expr.membership_dispatch.sequence_getitem_function = self._external_varargs_helper(
            "Seq____getitem__",
            HirPrimitiveType(kind=PrimitiveKind.INT64),
        )

        self.assertTrue(
            lowerer._sequence_protocol_expr_calls_unbridgeable_explicit_exception_abi_function(
                expr
            )
        )

    def test_vref_sequence_helper_gate_rejects_explicit_abi_helper_without_bridge(self):
        lowerer = MirLowerer()
        iterable = HirNameRef(name="seq")
        iterable.resolved_type = HirVrefType(inner=HirUnresolvedType(name="Seq"))
        stmt = HirFor(target="item", iterable=iterable, body=[])
        stmt.loop_dispatch.sequence_len_function = HirFunction(
            name="Seq____len__",
            params=[
                HirParam(
                    name="args",
                    type_annotation=HirPrimitiveType(kind=PrimitiveKind.INT64),
                    is_args=True,
                )
            ],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            body=[],
        )
        stmt.loop_dispatch.sequence_getitem_function = HirFunction(
            name="Seq____getitem__",
            params=[
                HirParam(
                    name="args",
                    type_annotation=HirPrimitiveType(kind=PrimitiveKind.INT64),
                    is_args=True,
                )
            ],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            body=[],
        )

        self.assertFalse(
            lowerer._sequence_protocol_stmt_supports_zero_cost_fast_path(stmt)
        )

    def test_iterator_iter_helper_rejects_static_legacy_bridge_for_class_receiver(self):
        lowerer = MirLowerer()
        iterable = HirNameRef(name="items")
        iterable.resolved_type = HirUnresolvedType(name="Items")
        stmt = HirFor(target="item", iterable=iterable, body=[])
        stmt.loop_dispatch.iterator_iter_function = HirFunction(
            name="Items____iter__",
            params=[
                HirParam(
                    name="args",
                    type_annotation=HirPrimitiveType(kind=PrimitiveKind.INT64),
                    is_args=True,
                )
            ],
            return_type=HirUnresolvedType(name="ItemsIterator"),
            body=[],
        )
        stmt.loop_dispatch.iterator_next_function = HirFunction(
            name="ItemsIterator____next__",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            body=[],
        )

        self.assertTrue(lowerer._stmt_uses_iterator_protocol_lowering(stmt))
        self.assertFalse(
            lowerer._iterator_protocol_stmt_supports_zero_cost_fast_path(stmt)
        )

    def test_iterator_next_helper_rejects_static_legacy_bridge_for_class_receiver(self):
        lowerer = MirLowerer()
        iterable = HirNameRef(name="items")
        iterable.resolved_type = HirUnresolvedType(name="Items")
        stmt = HirFor(target="item", iterable=iterable, body=[])
        stmt.loop_dispatch.iterator_iter_function = HirFunction(
            name="Items____iter__",
            params=[],
            return_type=HirUnresolvedType(name="ItemsIterator"),
            body=[],
        )
        stmt.loop_dispatch.iterator_next_function = HirFunction(
            name="ItemsIterator____next__",
            params=[
                HirParam(
                    name="args",
                    type_annotation=HirPrimitiveType(kind=PrimitiveKind.INT64),
                    is_args=True,
                )
            ],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            body=[],
        )

        self.assertTrue(lowerer._stmt_uses_iterator_protocol_lowering(stmt))
        self.assertFalse(
            lowerer._iterator_protocol_stmt_supports_zero_cost_fast_path(stmt)
        )

    def test_iterator_lowering_rejects_unsupported_iter_helper_boundary(self):
        lowerer = MirLowerer()
        helper = HirFunction(
            name="Items____iter__",
            params=[],
            return_type=HirUnresolvedType(name="ItemsIterator"),
            body=[],
        )
        helper.source_name = "Items.__iter__"
        lowerer._function_is_unsupported_exception_abi_boundary = lambda func: (
            func is helper
        )

        with self.assertRaisesRegex(
            TypeError,
            r"Items\.__iter__: unsupported zero-cost iterator protocol __iter__ boundary",
        ):
            lowerer._reject_unsupported_iterator_protocol_helper(helper, "__iter__")

    def test_iterator_lowering_rejects_unsupported_next_helper_boundary(self):
        lowerer = MirLowerer()
        helper = HirFunction(
            name="ItemsIterator____next__",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            body=[],
        )
        helper.source_name = "ItemsIterator.__next__"
        lowerer._function_is_unsupported_exception_abi_boundary = lambda func: (
            func is helper
        )

        with self.assertRaisesRegex(
            TypeError,
            r"ItemsIterator\.__next__: unsupported zero-cost iterator protocol __next__ boundary",
        ):
            lowerer._reject_unsupported_iterator_protocol_helper(helper, "__next__")

    def test_vref_iterator_next_helper_rejects_explicit_abi_helper_without_bridge(self):
        lowerer = MirLowerer()
        iterable = HirNameRef(name="items")
        iterable.resolved_type = HirVrefType(inner=HirUnresolvedType(name="Items"))
        stmt = HirFor(target="item", iterable=iterable, body=[])
        stmt.loop_dispatch.iterator_iter_function = HirFunction(
            name="Items____iter__",
            params=[],
            return_type=HirVrefType(inner=HirUnresolvedType(name="ItemsIterator")),
            body=[],
        )
        stmt.loop_dispatch.iterator_next_function = HirFunction(
            name="ItemsIterator____next__",
            params=[
                HirParam(
                    name="args",
                    type_annotation=HirPrimitiveType(kind=PrimitiveKind.INT64),
                    is_args=True,
                )
            ],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            body=[],
        )

        self.assertTrue(lowerer._stmt_uses_iterator_protocol_lowering(stmt))
        self.assertFalse(
            lowerer._iterator_protocol_stmt_supports_zero_cost_fast_path(stmt)
        )

    def test_zero_cost_vref_sequence_legacy_slot_requires_explicit_state(self):
        lowerer = MirLowerer()
        lowerer._current_func = MirFunction(
            name="caller",
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
        )
        lowerer._current_block = lowerer._current_func.new_block("entry")
        lowerer._exc_state = None
        lowerer._sequence_vref_call_uses_clean_abi = lambda _method: False
        obj_var = MirVar(
            name="%seq", type=HirVrefType(inner=HirUnresolvedType(name="Seq"))
        )
        result = MirVar(name="%item", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        method = HirFunction(
            name="Seq____getitem__",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )

        with self.assertRaisesRegex(
            TypeError, "unsupported legacy vref sequence protocol call"
        ):
            lowerer._emit_sequence_protocol_method_call(obj_var, method, [], result)

    def test_legacy_state_vref_sequence_legacy_slot_is_unsupported(self):
        lowerer = MirLowerer()
        lowerer._current_func = MirFunction(
            name="caller",
            exception_lowering_mode=ExceptionLoweringMode.LEGACY_STATE,
        )
        lowerer._current_block = lowerer._current_func.new_block("entry")
        lowerer._exc_state = object()
        lowerer._sequence_vref_call_uses_clean_abi = lambda _method: False
        obj_var = MirVar(
            name="%seq", type=HirVrefType(inner=HirUnresolvedType(name="Seq"))
        )
        result = MirVar(name="%item", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        method = HirFunction(
            name="Seq____getitem__",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )

        with self.assertRaisesRegex(
            TypeError, "unsupported legacy vref sequence protocol call"
        ):
            lowerer._emit_sequence_protocol_method_call(obj_var, method, [], result)

    def test_zero_cost_vref_iterator_legacy_slot_requires_explicit_state(self):
        lowerer = MirLowerer()
        lowerer._current_func = MirFunction(
            name="caller",
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
        )
        lowerer._current_block = lowerer._current_func.new_block("entry")
        lowerer._exc_state = None
        lowerer._iterator_vref_call_uses_clean_abi = lambda _method: False
        obj_var = MirVar(
            name="%iter", type=HirVrefType(inner=HirUnresolvedType(name="Iter"))
        )
        result = MirVar(name="%item", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        method = HirFunction(
            name="Iter____next__",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )

        with self.assertRaisesRegex(
            TypeError, "unsupported legacy vref iterator protocol call"
        ):
            lowerer._emit_iterator_method_call(
                obj_var,
                method,
                [],
                result,
                check_after=True,
            )

    def test_legacy_state_vref_iterator_legacy_slot_is_unsupported(self):
        lowerer = MirLowerer()
        lowerer._current_func = MirFunction(
            name="caller",
            exception_lowering_mode=ExceptionLoweringMode.LEGACY_STATE,
        )
        lowerer._current_block = lowerer._current_func.new_block("entry")
        lowerer._exc_state = object()
        lowerer._iterator_vref_call_uses_clean_abi = lambda _method: False
        obj_var = MirVar(
            name="%iter", type=HirVrefType(inner=HirUnresolvedType(name="Iter"))
        )
        result = MirVar(name="%item", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        method = HirFunction(
            name="Iter____next__",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )

        with self.assertRaisesRegex(
            TypeError, "unsupported legacy vref iterator protocol call"
        ):
            lowerer._emit_iterator_method_call(
                obj_var,
                method,
                [],
                result,
                check_after=True,
            )

    def test_zero_cost_vref_iterator_legacy_slot_rejects_catch_state(self):
        lowerer = MirLowerer()
        lowerer._current_func = MirFunction(
            name="caller",
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
        )
        lowerer._current_block = lowerer._current_func.new_block("entry")
        lowerer._exc_state = object()
        lowerer._iterator_vref_call_uses_clean_abi = lambda _method: False
        obj_var = MirVar(
            name="%iter", type=HirVrefType(inner=HirUnresolvedType(name="Iter"))
        )
        result = MirVar(name="%item", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        method = HirFunction(
            name="Iter____iter__",
            params=[],
            return_type=HirVrefType(inner=HirUnresolvedType(name="Iter")),
        )

        with self.assertRaisesRegex(
            TypeError, "unsupported legacy vref iterator protocol call"
        ):
            lowerer._emit_iterator_method_call(
                obj_var,
                method,
                [],
                result,
                check_after=True,
            )

    def test_zero_cost_iterator_method_call_ignores_temporary_catch_state(self):
        lowerer = MirLowerer()
        lowerer._current_func = MirFunction(
            name="caller",
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
        )
        lowerer._current_block = lowerer._current_func.new_block("entry")
        lowerer._exc_state = object()
        lowerer._function_exception_effect_summary = lambda _method, _visiting: (
            ExceptionEffectSummary.throwing("TestError")
        )
        calls = []
        lowerer._emit_call_or_invoke = lambda **kwargs: calls.append(kwargs)
        obj_var = MirVar(name="%iter", type=HirUnresolvedType(name="Iter"))
        result = MirVar(name="%item", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        method = HirFunction(
            name="Iter____iter__",
            params=[],
            return_type=HirUnresolvedType(name="Iter"),
        )

        lowerer._emit_iterator_method_call(
            obj_var,
            method,
            [],
            result,
            check_after=True,
        )

        self.assertEqual(len(calls), 1)

    def test_zero_cost_iterator_next_ignores_temporary_catch_state(self):
        lowerer = MirLowerer()
        lowerer._current_func = MirFunction(
            name="caller",
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
        )
        lowerer._exc_state = object()
        iter_obj = MirVar(name="%iter", type=HirUnresolvedType(name="Iter"))
        method = HirFunction(
            name="Iter____next__",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )

        self.assertTrue(lowerer._iterator_next_uses_zero_cost(iter_obj, method))

    def test_legacy_iterator_next_does_not_use_zero_cost_helper_predicate(self):
        lowerer = MirLowerer()
        lowerer._current_func = MirFunction(
            name="caller",
            exception_lowering_mode=ExceptionLoweringMode.LEGACY_STATE,
        )
        lowerer._exc_state = object()
        iter_obj = MirVar(name="%iter", type=HirUnresolvedType(name="Iter"))
        method = HirFunction(
            name="Iter____next__",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )

        self.assertFalse(lowerer._iterator_next_uses_zero_cost(iter_obj, method))

    def test_legacy_iterator_loop_state_path_is_unsupported(self):
        lowerer = MirLowerer()
        lowerer._current_func = MirFunction(
            name="caller",
            exception_lowering_mode=ExceptionLoweringMode.LEGACY_STATE,
        )
        lowerer._current_block = lowerer._current_func.new_block("entry")
        lowerer._loop_stack = []
        stmt = HirFor(target="item", iterable=HirNameRef("items"), body=[])
        iter_obj = MirVar(name="%iter", type=HirUnresolvedType(name="Iter"))
        method = HirFunction(
            name="Iter____next__",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )

        with self.assertRaisesRegex(
            TypeError, "unsupported legacy iterator protocol __next__"
        ):
            lowerer._lower_iterator_loop(stmt, iter_obj, method, [])

    def test_zero_cost_vref_method_legacy_slot_rejects_catch_state(self):
        lowerer = MirLowerer()
        lowerer._current_func = MirFunction(
            name="caller",
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
        )
        lowerer._current_block = lowerer._current_func.new_block("entry")
        lowerer._exc_state = object()
        lowerer._vref_dynamic_call_can_use_clean_abi = lambda _expr: False
        obj = HirNameRef(name="item")
        obj.resolved_type = HirVrefType(inner=HirUnresolvedType(name="Item"))
        callee = HirAttr(obj=obj, name="run")
        method = HirFunction(
            name="Item__run",
            params=[
                HirParam("self", HirUnresolvedType("Item")),
            ],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        method.source_name = "run"
        expr = HirCall(callee=callee, args=[])
        expr.resolved_func = method
        expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        obj_var = MirVar(name="%item", type=obj.resolved_type)
        lowerer._lower_expr = lambda node: (obj_var, node.resolved_type)

        with self.assertRaisesRegex(TypeError, "unsupported legacy vref dynamic call"):
            lowerer._lower_attr_call_expr(expr)

    def test_legacy_state_vref_method_legacy_slot_is_unsupported(self):
        lowerer = MirLowerer()
        lowerer._current_func = MirFunction(
            name="caller",
            exception_lowering_mode=ExceptionLoweringMode.LEGACY_STATE,
        )
        lowerer._current_block = lowerer._current_func.new_block("entry")
        lowerer._exc_state = object()
        lowerer._vref_dynamic_call_can_use_clean_abi = lambda _expr: False
        obj = HirNameRef(name="item")
        obj.resolved_type = HirVrefType(inner=HirUnresolvedType(name="Item"))
        callee = HirAttr(obj=obj, name="run")
        method = HirFunction(
            name="Item__run",
            params=[
                HirParam("self", HirUnresolvedType("Item")),
            ],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        method.source_name = "run"
        expr = HirCall(callee=callee, args=[])
        expr.resolved_func = method
        expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        obj_var = MirVar(name="%item", type=obj.resolved_type)
        lowerer._lower_expr = lambda node: (obj_var, node.resolved_type)

        with self.assertRaisesRegex(TypeError, "unsupported legacy vref dynamic call"):
            lowerer._lower_attr_call_expr(expr)

    def test_subscript_getitem_helper_gate_rejects_unbridgeable_explicit_abi_helper(
        self,
    ):
        lowerer = MirLowerer(externalize_imported_dependencies=True)
        lowerer._module_name = "case"
        obj = HirNameRef(name="seq")
        obj.resolved_type = HirUnresolvedType(name="Seq")
        expr = HirSubscript(obj=obj, index=HirLiteral(value=0, kind="int"))
        expr.resolved_getitem_function = self._external_varargs_helper(
            "Seq____getitem__",
            HirPrimitiveType(kind=PrimitiveKind.INT64),
        )

        self.assertTrue(
            lowerer._protocol_method_expr_calls_unbridgeable_explicit_exception_abi_function(
                expr
            )
        )

    def test_vref_len_helper_gate_rejects_explicit_abi_helper_without_bridge(self):
        lowerer = MirLowerer()
        obj = HirNameRef(name="seq")
        obj.resolved_type = HirVrefType(inner=HirUnresolvedType(name="Seq"))
        expr = HirCall(callee=HirNameRef(name="len"), args=[obj])
        expr.resolved_func = HirFunction(
            name="Seq____len__",
            params=[
                HirParam(
                    name="args",
                    type_annotation=HirPrimitiveType(kind=PrimitiveKind.INT64),
                    is_args=True,
                )
            ],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            body=[],
        )

        self.assertTrue(
            lowerer._protocol_method_expr_calls_unbridgeable_explicit_exception_abi_function(
                expr
            )
        )

    def test_operator_helper_gate_rejects_unbridgeable_explicit_abi_helper(self):
        lowerer = MirLowerer(externalize_imported_dependencies=True)
        lowerer._module_name = "case"
        expr = HirBinOp(
            op="+", left=HirNameRef(name="left"), right=HirNameRef(name="right")
        )
        expr.resolved_operator_function = self._external_varargs_helper(
            "Box____add__",
            HirPrimitiveType(kind=PrimitiveKind.INT64),
        )

        self.assertTrue(
            lowerer._operator_expr_calls_unbridgeable_explicit_exception_abi_function(
                expr
            )
        )

    def test_metadata_expr_unwind_analysis_includes_operator_helper(self):
        lowerer = MirLowerer()
        current = HirFunction(name="current", params=[], body=[])
        expr = HirBinOp(
            op="+", left=HirNameRef(name="left"), right=HirNameRef(name="right")
        )
        expr.resolved_operator_function = self._zero_cost_throwing_helper(
            "Box____add__"
        )
        stmt = HirAssign(target=HirNameRef(name="out"), value=expr)

        self.assertTrue(
            lowerer._expr_may_unwind_before_assignment_completes(expr, set())
        )
        self.assertEqual(
            lowerer._metadata_expr_unwind_exception_names(
                expr, set(), current_func=current
            ),
            {"ValueError"},
        )
        self.assertTrue(lowerer._stmt_contains_call_expr(stmt))
        self.assertFalse(
            lowerer._stmt_calls_only_zero_cost_no_unwind_functions(stmt, set())
        )

    def test_metadata_stmt_unwind_analysis_includes_assignment_helper(self):
        lowerer = MirLowerer()
        current = HirFunction(name="current", params=[], body=[])
        stmt = HirAssign(target=HirNameRef(name="right"), value=HirNameRef(name="left"))
        stmt.class_assign_function = self._zero_cost_throwing_helper("Box____assign__")

        self.assertTrue(
            lowerer._metadata_stmt_exception_effect_summary(
                stmt,
                set(),
            ).may_unwind
        )
        self.assertEqual(
            lowerer._metadata_stmt_unwind_exception_names(
                stmt, set(), current_func=current
            ),
            {"ValueError"},
        )

    def test_metadata_stmt_unwind_analysis_includes_iterator_iter_helper(self):
        lowerer = MirLowerer()
        current = HirFunction(name="current", params=[], body=[])
        iterable = HirNameRef(name="items")
        iterable.resolved_type = HirUnresolvedType(name="Items")
        stmt = HirFor(target="item", iterable=iterable, body=[])
        stmt.loop_dispatch.iterator_iter_function = self._zero_cost_throwing_helper(
            "Items____iter__", "ValueError"
        )
        stmt.loop_dispatch.iterator_next_function = self._zero_cost_throwing_helper(
            "Items____next__", "StopIteration"
        )

        self.assertEqual(
            lowerer._metadata_stmt_target_functions(stmt), [stmt.loop_dispatch.iterator_iter_function]
        )
        self.assertTrue(
            lowerer._metadata_stmt_exception_effect_summary(
                stmt,
                set(),
            ).may_unwind
        )
        self.assertEqual(
            lowerer._metadata_stmt_unwind_exception_names(
                stmt, set(), current_func=current
            ),
            {"ValueError"},
        )
        self.assertTrue(lowerer._stmt_contains_call_expr(stmt))

    def test_landing_pad_catch_matching_supports_type_name_type_id_and_catch_all(self):
        pad = MirLandingPad(
            label="landing",
            cleanup=True,
            catches=[
                MirCatchClause(
                    type_name="ValueError", type_id=10, target_label="catch_value"
                ),
                MirCatchClause(type_name=None, type_id=None, target_label="catch_all"),
            ],
        )

        self.assertTrue(pad.cleanup)
        self.assertTrue(pad.catches_type("ValueError"))
        self.assertTrue(pad.catches_type(None, 10))
        self.assertTrue(pad.catches_type("OtherError"))

    def test_eh_region_groups_landing_pad_and_cleanup_actions(self):
        local = MirVar(name="%box", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        cleanup = MirCleanupAction(
            kind=MirCleanupKind.DESTROY_LOCAL, target=local, label="cleanup_box"
        )
        pad = MirLandingPad(label="landing", resume_label="resume")
        region = MirEHRegion(
            name="try0", landing_pad=pad, cleanup_actions=[cleanup], parent="outer"
        )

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
        type_id = MirVar(
            name="%caught_type", type=HirPrimitiveType(kind=PrimitiveKind.INT64)
        )

        instr = MirCaughtExceptionFieldInstr(
            caught_exception=caught,
            field=MirCaughtExceptionField.TYPE_ID,
            dest=type_id,
        )

        self.assertEqual(instr.caught_exception, caught)
        self.assertEqual(instr.field, MirCaughtExceptionField.TYPE_ID)
        self.assertEqual(instr.dest, type_id)

    def test_catch_dispatch_terminator_uses_catch_all_as_default(self):
        type_id = MirVar(
            name="%caught_type", type=HirPrimitiveType(kind=PrimitiveKind.INT64)
        )
        dispatch = MirCatchDispatchTerminator(
            type_id=type_id,
            catches=(
                MirCatchClause(
                    type_name="ValueError", type_id=10, target_label="catch_value"
                ),
                MirCatchClause(type_name=None, type_id=None, target_label="catch_all"),
            ),
            unmatched_label="resume",
        )

        self.assertEqual(dispatch.type_id, type_id)
        self.assertEqual(dispatch.default_label, "catch_all")
        self.assertEqual(dispatch.exact_type_cases(), ((10, "catch_value"),))

    def test_catch_dispatch_terminator_uses_unmatched_when_no_catch_all(self):
        type_id = MirVar(
            name="%caught_type", type=HirPrimitiveType(kind=PrimitiveKind.INT64)
        )
        dispatch = MirCatchDispatchTerminator(
            type_id=type_id,
            catches=(
                MirCatchClause(
                    type_name="ValueError", type_id=10, target_label="catch_value"
                ),
            ),
            unmatched_label="resume",
        )

        self.assertEqual(dispatch.default_label, "resume")

    def test_build_catch_landing_sequence_populates_standard_landing_block(self):
        func = MirFunction(name="caller")
        landing = func.new_block("landing")
        catches = (
            MirCatchClause(
                type_name="ValueError", type_id=10, target_label="catch_value"
            ),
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
            MirCatchClause(
                type_name="Exception", type_id=1, target_label="try0_catch_exception"
            ),
            MirCatchClause(
                type_name="ValueError", type_id=2, target_label="try0_catch_exception"
            ),
            MirCatchClause(
                type_name="StopIteration", type_id=3, target_label="try0_catch_stop"
            ),
        )

        layout = build_try_catch_layout(
            func,
            name_prefix="try0",
            catch_names=("exception", "stop"),
            catches=catches,
        )

        self.assertEqual(layout.region.name, "try0")
        self.assertIs(func.eh_regions[0], layout.region)
        self.assertIs(
            func.landing_blocks[layout.landing_block.label], layout.region.landing_pad
        )
        self.assertEqual(layout.region.landing_label, layout.landing_block.label)
        self.assertEqual(
            layout.region.landing_pad.resume_label, layout.unmatched_block.label
        )
        self.assertEqual(
            [block.label for block in layout.catch_blocks],
            ["try0_catch_exception", "try0_catch_stop"],
        )
        self.assertEqual(layout.after_block.label, "try0_after")
        self.assertIsInstance(
            layout.landing_block.terminator, MirCatchDispatchTerminator
        )
        self.assertEqual(
            layout.landing_block.terminator.unmatched_label,
            layout.unmatched_block.label,
        )
        self.assertEqual(
            layout.landing_block.terminator.exact_type_cases(),
            (
                (1, "try0_catch_exception"),
                (2, "try0_catch_exception"),
                (3, "try0_catch_stop"),
            ),
        )
        self.assertIsInstance(layout.unmatched_block.terminator, MirRethrowTerminator)
        self.assertIs(
            layout.unmatched_block.terminator.caught_exception,
            layout.landing_sequence.caught_exception,
        )
        self.assertEqual(layout.landing_sequence.type_id.name, "%try0_type")
        self.assertEqual(func.personality, DEFAULT_EH_PERSONALITY)

    def test_build_try_catch_layout_rejects_unknown_catch_target(self):
        func = MirFunction(name="caller")

        with self.assertRaises(ValueError):
            build_try_catch_layout(
                func,
                name_prefix="try0",
                catch_names=("value",),
                catches=(
                    MirCatchClause(
                        type_name="ValueError", type_id=2, target_label="missing"
                    ),
                ),
            )

    def test_zero_cost_mode_configures_default_personality(self):
        class Lowerer(FunctionLoweringMixin, ExpressionHelperMixin):
            pass

        lowerer = Lowerer()
        landing = MirLandingPad(label="landing")
        func = MirFunction(
            name="may_throw",
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
            landing_blocks={landing.label: landing},
        )

        lowerer._configure_exception_lowering(func)

        self.assertEqual(func.personality, DEFAULT_EH_PERSONALITY)

    def test_no_legacy_exception_abi_reason_is_allowed_boundary(self):
        class Lowerer(FunctionLoweringMixin, ExpressionHelperMixin):
            pass

        lowerer = Lowerer()

        self.assertFalse(
            lowerer._legacy_exception_abi_reason_is_allowed_boundary(
                ExceptionAbiFallbackReason(
                    ExceptionAbiFallbackCode.LEGACY_CALLABLE_STORAGE_TARGET
                )
            )
        )
        self.assertFalse(
            lowerer._legacy_exception_abi_reason_is_allowed_boundary(
                ExceptionAbiFallbackReason(
                    ExceptionAbiFallbackCode.RUNTIME_VREF_METHOD_BOUNDARY
                )
            )
        )
        self.assertFalse(
            lowerer._legacy_exception_abi_reason_is_allowed_boundary(
                ExceptionAbiFallbackReason(
                    ExceptionAbiFallbackCode.GENERIC_FUNCTION_TEMPLATE
                )
            )
        )
        self.assertFalse(
            lowerer._legacy_exception_abi_reason_is_allowed_boundary(
                ExceptionAbiFallbackReason(
                    ExceptionAbiFallbackCode.MODULE_LIFECYCLE_BOUNDARY
                )
            )
        )

    def test_legacy_callable_storage_target_is_support_boundary_not_lowering_mode_policy(
        self,
    ):
        func = HirFunction(name="legacy_callable")
        lowerer = MirLowerer()
        module_state = lowerer.capture_function_module_state()
        lowerer.apply_function_module_state(
            replace(
                module_state,
                legacy_callable_storage_target_names={"legacy_callable"},
            )
        )

        self.assertFalse(lowerer._function_supports_zero_cost_fast_path(func))
        self.assertFalse(hasattr(lowerer, "_function_exception_lowering_mode"))
        reason = lowerer._function_explicit_exception_abi_reason(func)
        self.assertIsNotNone(reason)
        assert reason is not None
        self.assertEqual(
            ExceptionAbiFallbackCode.LEGACY_CALLABLE_STORAGE_TARGET,
            reason.code,
        )
        self.assertFalse(
            lowerer._legacy_exception_abi_reason_is_allowed_boundary(
                ExceptionAbiFallbackReason(
                    ExceptionAbiFallbackCode.LEGACY_CALLABLE_STORAGE_TARGET
                )
            )
        )

    def test_module_global_initializer_scanner_checks_all_static_call_targets(self):
        clean_target = HirFunction(name="clean")
        legacy_target = HirFunction(name="legacy")
        call = HirCall(callee=HirNameRef("dispatch"), args=[])

        class Lowerer(FunctionLoweringMixin, ExpressionHelperMixin):
            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

            def _expr_uses_dynamic_exception_abi_call(self, expr):
                return False

            def _call_target_functions(self, expr):
                return [clean_target, legacy_target]

            def _function_supports_zero_cost_fast_path(self, func):
                return func is clean_target

        lowerer = Lowerer()

        self.assertFalse(lowerer._module_global_initializer_is_zero_cost_safe(call))

    def test_call_target_functions_includes_type_object_constructor_cases(self):
        interface_ctor = HirFunction(name="Dog__init__")
        variant_ctor = HirFunction(name="Cat__init__")
        call = HirCall(callee=HirNameRef("construct"), args=[])
        call.runtime_dispatch.interface_type_object_constructor_cases = (
            _type_object_constructor_case(interface_ctor),
            _type_object_constructor_case(interface_ctor),
            _type_object_constructor_case(None),
        )
        call.runtime_dispatch.variant_type_object_constructor_cases = (
            _type_object_constructor_case(variant_ctor),
        )

        lowerer = FunctionLoweringMixin()

        self.assertEqual(
            lowerer._call_target_functions(call),
            [interface_ctor, variant_ctor],
        )

    def test_explicit_abi_scanner_rejects_type_object_constructor_legacy_bridge_case(
        self,
    ):
        legacy_ctor = HirFunction(name="Box__init__")
        current = HirFunction(name="caller")
        call = HirCall(callee=HirNameRef("construct"), args=[])
        call.runtime_dispatch.interface_type_object_constructor_cases = (
            _type_object_constructor_case(legacy_ctor),
        )

        class Lowerer(FunctionLoweringMixin, ExpressionHelperMixin):
            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

            def _vref_dynamic_call_can_use_clean_abi(self, expr):
                return False

            def _function_supports_zero_cost_fast_path(self, func):
                return False

            def _lowered_function_name(self, func):
                return func.name

        lowerer = Lowerer()

        self.assertTrue(
            lowerer._expr_calls_explicit_exception_abi_function(call, current)
        )

    def test_explicit_abi_scanner_rejects_unbridgeable_type_object_constructor_case(
        self,
    ):
        legacy_ctor = HirFunction(name="Box__init__")
        current = HirFunction(name="caller")
        call = HirCall(callee=HirNameRef("construct"), args=[])
        call.kw_unpack_args = [HirNameRef("kwargs")]
        call.runtime_dispatch.interface_type_object_constructor_cases = (
            _type_object_constructor_case(legacy_ctor),
        )

        class Lowerer(FunctionLoweringMixin):
            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

            def _vref_dynamic_call_can_use_clean_abi(self, expr):
                return False

            def _function_supports_zero_cost_fast_path(self, func):
                return False

            def _lowered_function_name(self, func):
                return func.name

        lowerer = Lowerer()

        self.assertTrue(
            lowerer._expr_calls_explicit_exception_abi_function(call, current)
        )

    def test_explicit_abi_scanner_rejects_runtime_kwargs_type_object_constructor_case(
        self,
    ):
        legacy_ctor = HirFunction(name="Box__init__")
        current = HirFunction(name="caller")
        call = HirCall(callee=HirNameRef("construct"), args=[])
        call.runtime_kwarg_sources = [HirNameRef("kwargs")]
        call.runtime_dispatch.interface_type_object_constructor_cases = (
            _type_object_constructor_case(legacy_ctor),
        )

        class Lowerer(FunctionLoweringMixin):
            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

            def _vref_dynamic_call_can_use_clean_abi(self, expr):
                return False

            def _function_supports_zero_cost_fast_path(self, func):
                return False

            def _lowered_function_name(self, func):
                return func.name

        lowerer = Lowerer()

        self.assertTrue(
            lowerer._expr_calls_explicit_exception_abi_function(call, current)
        )

    def test_clean_callable_storage_source_checks_all_static_call_targets(self):
        clean_target = HirFunction(name="clean")
        legacy_target = HirFunction(name="legacy")
        call = HirCall(callee=HirNameRef("dispatch"), args=[])

        class Lowerer(FunctionLoweringMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}

            def _canonical_type(self, typ):
                return typ

            def _callable_storage_abi_for_clean_signature(self, typ):
                return None

            def _call_target_functions(self, expr):
                return [clean_target, legacy_target]

            def _function_returns_clean_callable_value(self, func):
                return func is clean_target

            def _function_returns_clean_callable_list_value(self, func):
                return func is clean_target

        lowerer = Lowerer()

        self.assertFalse(lowerer._expr_is_clean_callable_value(call))
        self.assertFalse(lowerer._expr_is_clean_callable_list_value(call))

    def test_clean_callable_storage_source_rejects_runtime_kwargs_call(self):
        clean_target = HirFunction(name="clean")
        call = HirCall(
            callee=HirNameRef("dispatch"),
            args=[],
            resolved_func=clean_target,
        )
        call.kw_unpack_args = [HirNameRef("kwargs")]

        class Lowerer(FunctionLoweringMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}

            def _canonical_type(self, typ):
                return typ

            def _callable_storage_abi_for_clean_signature(self, typ):
                return None

            def _call_target_functions(self, expr):
                return [clean_target]

            def _function_returns_clean_callable_value(self, func):
                return True

            def _function_returns_clean_callable_list_value(self, func):
                return True

            def _function_returns_clean_callable_dict_value(self, func):
                return True

            def _function_returns_clean_callable_set_value(self, func):
                return True

            def _function_returns_clean_callable_tuple_value(self, func):
                return True

        lowerer = Lowerer()

        self.assertFalse(lowerer._expr_is_clean_callable_value(call))
        self.assertFalse(lowerer._expr_is_clean_callable_list_value(call))
        self.assertFalse(lowerer._expr_is_clean_callable_dict_value(call))
        self.assertFalse(lowerer._expr_is_clean_callable_set_value(call))
        self.assertFalse(lowerer._expr_is_clean_callable_tuple_value(call))

    def test_call_result_clean_callable_metadata_checks_all_static_targets(self):
        clean_target = HirFunction(name="clean")
        legacy_target = HirFunction(name="legacy")
        callable_type = HirFuncType(
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        list_tuple_field = HirVarDecl(
            name="__data", type_annotation=HirPtrType(HirTupleType([callable_type]))
        )
        list_tuple_field.resolved_type = HirPtrType(HirTupleType([callable_type]))
        list_tuple_cls = HirClass(name="ListTupleBox", members=[list_tuple_field])
        list_tuple_cls.direct_field_types = {"__data": list_tuple_field.resolved_type}
        list_tuple_cls.field_types = {"__data": list_tuple_field.resolved_type}
        list_tuple_type = HirUnresolvedType("ListTupleBox")

        class Grounding:
            def is_function(self, name):
                return False

        class Lowerer(CallExpressionLoweringMixin, ExpressionHelperMixin):
            def __init__(self):
                self._grounding = Grounding()
                self._classes = {"ListTupleBox": list_tuple_cls}
                self._class_fields = {}
                self._current_func = MirFunction(name="caller")
                self._current_block = self._current_func.new_block("entry")
                self._exc_state = None
                self.targets = [clean_target, legacy_target]

            def _lower_call_unpack_temps(self, expr):
                return None

            def _lower_explicit_deref_call(self, expr):
                return None

            def _lower_interface_type_object_constructor_call(self, expr):
                return None

            def _lower_variant_type_object_constructor_call(self, expr):
                return None

            def _constructor_class_for_call(self, expr):
                return None

            def _canonical_type(self, typ):
                return typ

            def _lowered_function_name(self, func):
                return func.name

            def _call_target_functions(self, expr):
                return self.targets

            def _function_supports_zero_cost_fast_path(self, func):
                return func is clean_target

            def _call_site_uses_clean_value_param_abi(self, func):
                return True

            def _current_function_uses_zero_cost_call_cleanup(self):
                return False

            def _emit_call_or_invoke(self, **kwargs):
                return False

            def _expr_is_legacy_callable_boundary_source(self, expr):
                return False

            def _call_may_unwind_for_function_cleanup(self, resolved_func):
                return False

            def _clean_callable_call_may_unwind_for_function_cleanup(
                self, clean_callable_call
            ):
                return False

            def _function_returns_clean_callable_value(self, func):
                return func is clean_target

            def _function_returns_clean_callable_storage_value(self, func):
                return func is clean_target

            def _tuple_needs_cleanup(self, typ):
                return False

        lowerer = Lowerer()
        callable_call = HirCall(
            callee=HirNameRef("dispatch", resolved_def=clean_target),
            args=[],
            resolved_func=clean_target,
        )
        callable_call.resolved_type = callable_type
        result, _ = lowerer._lower_call_expr(callable_call)

        self.assertIsNone(result.callable_abi)

        list_call = HirCall(
            callee=HirNameRef("dispatch", resolved_def=clean_target),
            args=[],
            resolved_func=clean_target,
        )
        list_call.resolved_type = list_tuple_type
        result, _ = lowerer._lower_call_expr(list_call)

        self.assertIsNone(result.callable_storage_abi)

        lowerer.targets = [clean_target]
        result, _ = lowerer._lower_call_expr(list_call)

        self.assertIsNotNone(result.callable_storage_abi)
        assert result.callable_storage_abi is not None
        self.assertEqual(
            result.callable_storage_abi.describe(),
            "fields(__data=ref(tuple(callable(clean))))",
        )

    def test_explicit_state_runtime_callable_value_without_clean_abi_is_unsupported(
        self,
    ):
        callable_type = HirFuncType(
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        callee_expr = HirNameRef("f")
        callee_expr.resolved_type = callable_type
        call = HirCall(callee=callee_expr, args=[])
        call.resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)

        class Grounding:
            def is_function(self, name):
                return False

        class ExplicitState:
            def as_arg_list(self):
                self.used = True
                return [MirVar(name="%__cy_legacy_exc_state")]

        class Lowerer(CallExpressionLoweringMixin, ExpressionHelperMixin):
            def __init__(self):
                self._grounding = Grounding()
                self._current_func = MirFunction(name="caller")
                self._current_block = self._current_func.new_block("entry")
                self._exc_state = ExplicitState()

            def _lower_call_unpack_temps(self, expr):
                return None

            def _lower_explicit_deref_call(self, expr):
                return None

            def _lower_interface_type_object_constructor_call(self, expr):
                return None

            def _lower_variant_type_object_constructor_call(self, expr):
                return None

            def _constructor_class_for_call(self, expr):
                return None

            def _canonical_type(self, typ):
                return typ

            def _lower_expr(self, expr):
                return MirVar(name="%f", type=callable_type), callable_type

            def _lowered_function_name(self, func):
                return func.name

            def _call_target_functions(self, expr):
                return []

            def _function_supports_zero_cost_fast_path(self, func):
                return True

            def _uses_zero_cost_exceptions(self):
                return True

            def _call_site_uses_clean_value_param_abi(self, func):
                return False

        lowerer = Lowerer()

        with self.assertRaisesRegex(
            TypeError, "unsupported runtime callable value without clean callable ABI"
        ):
            lowerer._lower_call_expr(call)
        self.assertFalse(hasattr(lowerer._exc_state, "used"))
        self.assertEqual(lowerer._current_block.instructions, [])

    def test_call_result_clean_callable_metadata_rejects_runtime_kwargs_call(self):
        clean_target = HirFunction(name="clean")
        callable_type = HirFuncType(
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )

        class Grounding:
            def is_function(self, name):
                return False

        class Lowerer(CallExpressionLoweringMixin, ExpressionHelperMixin):
            def __init__(self):
                self._grounding = Grounding()
                self._current_func = MirFunction(name="caller")
                self._current_block = self._current_func.new_block("entry")
                self._exc_state = None

            def _lower_call_unpack_temps(self, expr):
                return None

            def _lower_explicit_deref_call(self, expr):
                return None

            def _lower_interface_type_object_constructor_call(self, expr):
                return None

            def _lower_variant_type_object_constructor_call(self, expr):
                return None

            def _constructor_class_for_call(self, expr):
                return None

            def _canonical_type(self, typ):
                return typ

            def _lowered_function_name(self, func):
                return func.name

            def _call_target_functions(self, expr):
                return [clean_target]

            def _function_supports_zero_cost_fast_path(self, func):
                return True

            def _call_site_uses_clean_value_param_abi(self, func):
                return True

            def _current_function_uses_zero_cost_call_cleanup(self):
                return False

            def _emit_call_or_invoke(self, **kwargs):
                return False

            def _expr_is_legacy_callable_boundary_source(self, expr):
                return False

            def _call_may_unwind_for_function_cleanup(self, resolved_func):
                return False

            def _clean_callable_call_may_unwind_for_function_cleanup(
                self, clean_callable_call
            ):
                return False

            def _function_returns_clean_callable_value(self, func):
                return True

            def _tuple_needs_cleanup(self, typ):
                return False

        lowerer = Lowerer()
        call = HirCall(
            callee=HirNameRef("dispatch", resolved_def=clean_target),
            args=[],
            resolved_func=clean_target,
        )
        call.kw_unpack_args = [HirNameRef("kwargs")]
        call.resolved_type = callable_type

        result, _ = lowerer._lower_call_expr(call)

        self.assertIsNone(getattr(result, "callable_abi", None))

    def test_owned_runtime_container_fast_path_checks_all_static_call_targets(self):
        clean_target = HirFunction(name="clean")
        legacy_target = HirFunction(name="legacy")
        call = HirCall(callee=HirNameRef("dispatch"), args=[])
        stmt = object()
        subject = HirFunction(name="subject", body=[stmt])

        class Lowerer(FunctionLoweringMixin):
            def _function_signature_supports_no_unwind_container_fast_path(self, func):
                return func is not legacy_target

            def _clean_callable_param_names(self, func):
                return set()

            def _clean_callable_list_param_names(self, func):
                return set()

            def _clean_callable_dict_param_names(self, func):
                return set()

            def _clean_callable_set_param_names(self, func):
                return set()

            def _clean_callable_tuple_param_names(self, func):
                return set()

            def _walk_statements(self, body):
                return body

            def _stmt_expressions(self, node):
                return [call] if node is stmt else []

            def _expr_uses_dynamic_exception_abi_call(self, *args, **kwargs):
                return False

            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

            def _vref_dynamic_call_can_use_clean_abi(self, expr):
                return False

            def _call_target_functions(self, expr):
                return [clean_target, legacy_target]

        lowerer = Lowerer()

        self.assertFalse(
            lowerer._function_allows_owned_runtime_container_fast_path(subject)
        )

    def test_unwind_name_analysis_unions_all_static_call_targets(self):
        left_target = HirFunction(name="left")
        right_target = HirFunction(name="right")
        call = HirCall(callee=HirNameRef("dispatch"), args=[])

        class Lowerer(ExceptionLoweringMixin):
            def _canonical_type(self, typ):
                return typ

            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

            def _call_target_functions(self, expr):
                return [left_target, right_target]

            def _function_supports_zero_cost_fast_path(self, func):
                return True

            def _body_unwind_exception_names_in_zero_cost_context(
                self,
                _body: list[HirStatement],
                function: HirFunction,
                _visiting: set[int],
            ) -> set[str]:
                if function is left_target:
                    return {"ValueError"}
                if function is right_target:
                    return {"RuntimeError"}
                return set()

        lowerer = Lowerer()

        self.assertEqual(
            lowerer._expr_call_unwind_exception_names(call, set()),
            {"ValueError", "RuntimeError"},
        )

    def test_call_target_clean_callable_static_arg_targets_use_resolved_param_type(
        self,
    ):
        callable_type = HirFuncType(
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        callback_param = HirParam("callback")
        callback_param.resolved_type = callable_type
        target = HirFunction(name="takes_callback", params=[callback_param])
        clean_callback = HirFunction(name="clean_callback")
        call = HirCall(
            callee=HirNameRef("takes_callback", resolved_def=target),
            args=[HirNameRef("clean_callback", resolved_def=clean_callback)],
        )

        class Lowerer(ExceptionLoweringMixin):
            def _call_has_runtime_kwargs_unpack(self, expr):
                return False

            def _canonical_type(self, typ):
                return typ

            def _callable_target_can_use_clean_abi(self, func):
                return func is clean_callback

            def _complete_call_args(self, func, args, kwargs, *, skip_self=False):
                return args

        lowerer = Lowerer()

        self.assertEqual(
            lowerer._call_target_clean_callable_static_arg_targets(
                call, target, current_func=target
            ),
            {"callback": clean_callback},
        )

    def test_only_zero_cost_function_analysis_checks_all_static_call_targets(self):
        clean_target = HirFunction(name="clean")
        legacy_target = HirFunction(name="legacy")
        call = HirCall(callee=HirNameRef("dispatch"), args=[])

        class Lowerer(ExceptionLoweringMixin):
            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

            def _call_target_functions(self, expr):
                return [clean_target, legacy_target]

            def _function_supports_zero_cost_fast_path(self, func):
                return func is clean_target

        lowerer = Lowerer()

        self.assertFalse(lowerer._expr_calls_only_zero_cost_functions(call))

    def test_stmt_call_unwind_analysis_unions_all_static_call_targets(self):
        left_target = HirFunction(name="left")
        right_target = HirFunction(name="right")
        call = HirCall(callee=HirNameRef("dispatch"), args=[])
        stmt = object()

        class Lowerer(ExceptionLoweringMixin):
            def _canonical_type(self, typ):
                return typ

            def _stmt_expressions(self, node):
                return [call] if node is stmt else []

            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

            def _call_is_known_no_unwind_runtime_method(self, node):
                return False

            def _call_is_known_no_unwind_clean_callable_iter(self, *args, **kwargs):
                return False

            def _vref_call_unwind_exception_names(self, node, visiting):
                return None

            def _vref_dynamic_call_can_use_clean_abi(self, node):
                return False

            def _call_target_functions(self, expr):
                return [left_target, right_target]

            def _function_supports_zero_cost_fast_path(self, func):
                return True

            def _body_unwind_exception_names_in_zero_cost_context(
                self,
                _body: list[HirStatement],
                function: HirFunction,
                _visiting: set[int],
            ) -> set[str]:
                if function is left_target:
                    return {"ValueError"}
                if function is right_target:
                    return {"RuntimeError"}
                return set()

        lowerer = Lowerer()

        self.assertEqual(
            lowerer._stmt_call_unwind_exception_names(stmt, set()),
            {"ValueError", "RuntimeError"},
        )
        self.assertFalse(
            lowerer._stmt_call_unwinds_are_caught_by_except_clauses(
                stmt,
                [("ValueError", None, None)],
                set(),
            )
        )

    def test_zero_cost_finally_no_unwind_scan_checks_all_static_call_targets(self):
        clean_target = HirFunction(name="clean")
        throwing_target = HirFunction(name="throwing")
        call = HirCall(callee=HirNameRef("dispatch"), args=[])
        nested_stmt = object()
        try_stmt = HirTry(body=[], except_clauses=[], finally_body=[])

        class Lowerer(ExceptionLoweringMixin):
            def _try_finally_supports_zero_cost_return_cleanup(self, *args, **kwargs):
                return True

            def _try_finally_supports_zero_cost_loop_exit_cleanup(
                self, *args, **kwargs
            ):
                return False

            def _walk_statements_skipping_supported_nested_try(self, body, **kwargs):
                return [nested_stmt]

            def _statement_dynamic_call_effect_summary(self, *args, **kwargs):
                return ExceptionEffectSummary.no_effect()

            def _stmt_calls_explicit_exception_abi_function(self, *args, **kwargs):
                return False

            def _stmt_expressions(self, stmt):
                return [call] if stmt is nested_stmt else []

            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

            def _call_target_functions(self, expr):
                return [clean_target, throwing_target]

            def _function_exception_effect_summary(self, func, visiting=None):
                if func is throwing_target:
                    return ExceptionEffectSummary.throwing("TestError")
                return ExceptionEffectSummary.no_effect()

        lowerer = Lowerer()

        self.assertFalse(
            lowerer._try_finally_supports_zero_cost_no_unwind_control_flow(
                try_stmt,
                current_func=HirFunction(name="current"),
                visiting=set(),
            )
        )

    def test_user_exception_ctor_builtin_raise_message_checks_all_static_call_targets(
        self,
    ):
        clean_target = HirFunction(name="clean")
        legacy_target = HirFunction(name="legacy")
        message_call = HirCall(callee=HirNameRef("message"), args=[])
        stmt = HirRaise(HirCall(callee=HirNameRef("ValueError"), args=[message_call]))

        class Lowerer(ExceptionLoweringMixin):
            def _zero_cost_raise_exact_exception_name(self, stmt):
                return "ValueError"

            def _exception_class_matches_builtin_base(self, name):
                return name == "ValueError"

            def _expr_uses_dynamic_exception_abi_call(self, expr, **kwargs):
                return False

            def _expr_calls_explicit_exception_abi_function(
                self, expr, current_func, **kwargs
            ):
                return False

            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

            def _call_target_functions(self, expr):
                return [clean_target, legacy_target]

            def _function_supports_zero_cost_fast_path(self, func):
                return func is clean_target

        lowerer = Lowerer()

        self.assertFalse(
            lowerer._zero_cost_builtin_raise_supported_in_user_exception_ctor(
                stmt,
                ctor=None,
                visiting=set(),
            )
        )

    def test_cleanup_temporary_unwind_scan_checks_all_static_call_targets(self):
        clean_target = HirFunction(name="clean")
        throwing_target = HirFunction(name="throwing")
        cleanup_arg = HirNameRef("owned")
        call = HirCall(callee=HirNameRef("dispatch"), args=[cleanup_arg])
        stmt = object()

        class Lowerer(ExceptionLoweringMixin):
            def _stmt_expressions(self, node):
                return [call] if node is stmt else []

            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

            def _call_target_functions(self, expr):
                return [clean_target, throwing_target]

            def _function_exception_effect_summary(self, func, visiting=None):
                if func is throwing_target:
                    return ExceptionEffectSummary.throwing("TestError")
                return ExceptionEffectSummary.no_effect()

            def _function_is_unsupported_exception_abi_boundary(self, func):
                return False

            def _function_supports_zero_cost_fast_path(self, func):
                return False

            def _expr_creates_cleanup_temporary(self, expr):
                return expr is cleanup_arg

        lowerer = Lowerer()

        self.assertTrue(
            lowerer._stmt_has_unwind_call_with_cleanup_temporary(
                stmt,
                current_func=HirFunction(name="current"),
                visiting=set(),
            )
        )

    def test_exception_record_view_call_checks_all_static_call_targets(self):
        record_type = HirUnresolvedType("ExceptionRecord")
        view_target = HirFunction(
            name="view",
            params=[HirParam("e", type_annotation=record_type)],
            body=[HirExprStmt(HirAttr(HirNameRef("e"), "message"))],
        )
        payload_target = HirFunction(
            name="payload",
            params=[HirParam("e", type_annotation=record_type)],
            body=[HirExprStmt(HirNameRef("e"))],
        )
        call = HirCall(callee=HirNameRef("dispatch"), args=[HirNameRef("err")])

        class Lowerer(ExceptionLoweringMixin):
            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

            def _call_target_functions(self, expr):
                return [view_target, payload_target]

            def _canonical_type(self, typ):
                return typ

            def _walk_statements(self, statements):
                return statements

            def _stmt_expressions(self, statement):
                if isinstance(statement, HirExprStmt):
                    return [statement.expr]
                return []

        lowerer = Lowerer()

        self.assertIs(
            lowerer._expr_exception_record_view_call_use_kind({"err"}, call),
            ExceptBindingUseKind.DYNAMIC_PAYLOAD,
        )

    def test_runtime_callable_collection_checks_all_static_call_targets(self):
        callable_target = HirFunction(name="legacy_callable")
        int_target = HirFunction(
            name="takes_int",
            params=[
                HirParam(
                    "x", type_annotation=HirPrimitiveType(kind=PrimitiveKind.INT64)
                )
            ],
        )
        callable_type = HirFuncType(
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        callable_param_target = HirFunction(
            name="takes_callable",
            params=[HirParam("f", type_annotation=callable_type)],
        )
        arg = HirNameRef("legacy_callable", resolved_def=callable_target)
        call = HirCall(callee=HirNameRef("dispatch"), args=[arg])

        class Lowerer(FunctionLoweringMixin, ExpressionHelperMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}
            _legacy_callable_storage_target_names = frozenset()

            def _collect_legacy_callable_storage_target_names_from_vref_call(
                self, expr: HirCall, collection: LegacyCallableStorageTargetCollection
            ) -> bool:
                return False

            def _call_target_functions(self, expr):
                return [int_target, callable_param_target]

            def _function_supports_zero_cost_fast_path(self, func):
                return False

            def _canonical_type(self, typ):
                return typ

            def _callable_target_can_use_clean_abi(self, target):
                return False

            def _lowered_function_name(self, func):
                return func.name

            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

        lowerer = Lowerer()
        collection = LegacyCallableStorageTargetCollection()
        lowerer._collect_legacy_callable_storage_target_names_from_call(
            call, collection
        )

        self.assertEqual(collection.names, {"legacy_callable"})

    def test_runtime_callable_collection_uses_resolved_param_type_for_positional_call_args(
        self,
    ):
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        callable_type = HirFuncType(params=[], return_type=int_type)
        clean_target = HirFunction(name="clean_target")
        legacy_target = HirFunction(name="legacy_target")
        callback_param = HirParam("f")
        callback_param.resolved_type = callable_type
        call_target = HirFunction(name="takes_callback", params=[callback_param])

        class Lowerer(FunctionLoweringMixin, ExpressionHelperMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}
            _legacy_callable_storage_target_names = frozenset()

            def _collect_legacy_callable_storage_target_names_from_vref_call(
                self, expr: HirCall, collection: LegacyCallableStorageTargetCollection
            ) -> bool:
                return False

            def _call_target_functions(self, expr):
                return [call_target]

            def _canonical_type(self, typ):
                return typ

            def _callable_target_can_use_clean_abi(self, target):
                return target is clean_target

            def _lowered_function_name(self, func):
                return func.name

            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

        lowerer = Lowerer()
        clean = LegacyCallableStorageTargetCollection()
        lowerer._collect_legacy_callable_storage_target_names_from_call(
            HirCall(
                callee=HirNameRef("takes_callback"),
                args=[HirNameRef("clean_target", resolved_def=clean_target)],
            ),
            clean,
        )

        legacy = LegacyCallableStorageTargetCollection()
        lowerer._collect_legacy_callable_storage_target_names_from_call(
            HirCall(
                callee=HirNameRef("takes_callback"),
                args=[HirNameRef("legacy_target", resolved_def=legacy_target)],
            ),
            legacy,
        )

        self.assertEqual(clean.names, set())
        self.assertEqual(legacy.names, {"legacy_target"})

    def test_runtime_callable_collection_uses_resolved_param_type_for_constructor_args(
        self,
    ):
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        callable_type = HirFuncType(params=[], return_type=int_type)
        clean_target = HirFunction(name="clean_target")
        legacy_target = HirFunction(name="legacy_target")
        self_param = HirParam("self", type_annotation=HirUnresolvedType(name="Box"))
        callback_param = HirParam("f")
        callback_param.resolved_type = callable_type
        ctor = HirFunction(name="Box__init__", params=[self_param, callback_param])

        class Lowerer(FunctionLoweringMixin, ExpressionHelperMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}

            def _function_supports_zero_cost_fast_path(self, func):
                return True

            def _canonical_type(self, typ):
                return typ

            def _callable_target_can_use_clean_abi(self, target):
                return target is clean_target

            def _lowered_function_name(self, func):
                return func.name

            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

        lowerer = Lowerer()
        clean = LegacyCallableStorageTargetCollection()
        lowerer._collect_legacy_callable_storage_target_names_from_new(
            HirNewExpr(
                target_type=HirUnresolvedType("Box"),
                args=[HirNameRef("clean_target", resolved_def=clean_target)],
                resolved_ctor=ctor,
            ),
            clean,
        )

        legacy = LegacyCallableStorageTargetCollection()
        lowerer._collect_legacy_callable_storage_target_names_from_new(
            HirNewExpr(
                target_type=HirUnresolvedType("Box"),
                args=[HirNameRef("legacy_target", resolved_def=legacy_target)],
                resolved_ctor=ctor,
            ),
            legacy,
        )

        self.assertEqual(clean.names, set())
        self.assertEqual(legacy.names, {"legacy_target"})

    def test_vref_clean_callable_param_metadata_uses_resolved_param_type(self):
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        callable_type = HirFuncType(params=[], return_type=int_type)
        iface_self = HirParam("self", type_annotation=HirUnresolvedType(name="Runner"))
        iface_callback = HirParam("f")
        iface_callback.resolved_type = callable_type
        actual_self = HirParam(
            "self", type_annotation=HirUnresolvedType(name="RunnerImpl")
        )
        actual_callback = HirParam("f")
        actual_callback.resolved_type = callable_type
        interface_method = HirFunction(name="run", params=[iface_self, iface_callback])
        actual_method = HirFunction(
            name="RunnerImpl_run", params=[actual_self, actual_callback]
        )

        class Lowerer(MirLowerer):
            def _function_supports_zero_cost_fast_path(
                self, func: HirFunction
            ) -> bool:
                return func is actual_method

        lowerer = Lowerer()
        lowerer._update_vref_callable_param_abi_metadata(
            interface_method, [actual_method]
        )

        self.assertEqual(
            lowerer.capture_function_module_state().vref_clean_callable_param_indices[
                id(interface_method)
            ],
            frozenset({1}),
        )

    def test_call_param_type_helper_uses_resolved_param_type(self):
        callable_type = HirFuncType(
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        callback_param = HirParam("f")
        callback_param.resolved_type = callable_type

        class Lowerer(CallExpressionLoweringMixin):
            def _canonical_type(self, typ):
                return typ

        lowerer = Lowerer()

        self.assertIs(lowerer._call_param_type_at([callback_param], 0), callable_type)

    def test_function_param_lowering_uses_resolved_param_type_for_clean_callable(self):
        callable_type = HirFuncType(
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        callback_param = HirParam("f")
        callback_param.resolved_type = callable_type

        class Lowerer(FunctionParamLoweringMixin):
            def __init__(self):
                self._current_func = MirFunction(name="caller")
                self._current_block = self._current_func.new_block("entry")
                self._var_map = {}
                self._by_ref_capture_names = set()
                self._cleanup_vars = []
                self._capture_parameter_modes = FunctionCaptureParameterModes()
                self._current_hir_func = HirFunction(
                    name="caller", params=[callback_param]
                )
                self._class_fields = {}
                self.marked_storage_types = []

            def _current_function_uses_zero_cost_exception_abi(self):
                return True

            def _canonical_type(self, typ):
                return typ

            def _mark_ref_inner_clean_callable_storage_abi(self, result, typ):
                pass

            def _mark_clean_callable_storage_abi(self, result, typ):
                self.marked_storage_types.append(typ)

            def _copy_callable_storage_abi(self, dest, source):
                pass

            def _callable_param_has_later_legacy_redefinition(self, param, func):
                return False

            def _register_owned_callable(self, name, typ):
                self._cleanup_vars.append(CleanupEntry("callable", name, typ))

            def _register_owned_container(self, name, typ):
                pass

            def _register_owned_array(self, name, typ):
                pass

            def _register_owned_tuple(self, name, typ):
                pass

            def _register_owned_variant(self, name, typ):
                pass

        lowerer = Lowerer()
        pending = lowerer._append_user_param_vars([callback_param])
        param_var = lowerer._current_func.params[0]

        self.assertIs(param_var.type, callable_type)
        self.assertEqual(param_var.callable_abi, "clean")
        self.assertEqual(lowerer.marked_storage_types, [callable_type])

        lowerer._materialize_param_slots(pending)

        alloc_var = lowerer._var_map["f"]
        self.assertIs(alloc_var.type, callable_type)
        self.assertEqual(lowerer._cleanup_vars, [("callable", "f", callable_type)])

    def test_vref_method_matching_uses_resolved_param_type(self):
        value_type = HirTupleType(
            elements=[
                HirFuncType(
                    params=[],
                    return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
                )
            ]
        )
        interface_param = HirParam("values")
        interface_param.resolved_type = value_type
        actual_param = HirParam("values")
        actual_param.resolved_type = value_type
        interface_method = HirFunction(
            name="run",
            params=[
                HirParam("self", type_annotation=HirUnresolvedType(name="Runner")),
                interface_param,
            ],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        actual_method = HirFunction(
            name="run",
            params=[
                HirParam("self", type_annotation=HirUnresolvedType(name="RunnerImpl")),
                actual_param,
            ],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )

        class Lowerer(FunctionLoweringMixin):
            pass

        lowerer = Lowerer()

        self.assertTrue(
            lowerer._vref_method_accepts_interface_call(actual_method, interface_method)
        )
        self.assertEqual(
            lowerer._class_vref_surface_key(actual_method),
            (
                "run",
                "ref",
                (semantic_type_spelling(value_type),),
                semantic_type_spelling(HirPrimitiveType(kind=PrimitiveKind.INT64)),
            ),
        )

    def test_runtime_callable_collection_uses_recursive_clean_storage_abi(self):
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        callable_type = HirFuncType(params=[], return_type=int_type)
        tuple_type = HirTupleType(elements=[callable_type])
        classes: dict[str, HirClass] = {}
        dict_type = self._register_std_container_class(
            classes,
            "dict__i64_tup_fn",
            "dict",
            [int_type, tuple_type],
            "__values",
            HirPtrType(tuple_type),
        )
        list_type = self._register_std_container_class(
            classes,
            "list__dict_i64_tup_fn",
            "list",
            [dict_type],
            "__data",
            HirPtrType(dict_type),
        )
        clean_target = HirFunction(name="clean_target")
        callable_ref = HirNameRef("clean_target", resolved_def=clean_target)
        tuple_literal = HirTupleLiteral(elements=[callable_ref])
        dict_literal = HirDictLiteral(
            entries=[(HirLiteral(value=1, kind="int"), tuple_literal)]
        )
        list_literal = HirListLiteral(elements=[dict_literal])

        class Lowerer(FunctionLoweringMixin, ExpressionHelperMixin):
            _classes = classes

            def _canonical_type(self, typ):
                return typ

            def _callable_target_can_use_clean_abi(self, target):
                return True

            def _lowered_function_name(self, func):
                return func.name

            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

        lowerer = Lowerer()
        collection = LegacyCallableStorageTargetCollection()
        lowerer._collect_legacy_callable_storage_target_names_from_expr(
            list_literal,
            collection,
            expected_type=list_type,
            allow_clean_callable=True,
        )

        self.assertEqual(collection.names, set())

    def test_runtime_callable_collection_scans_variant_payload_storage_abi(self):
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        callable_type = HirFuncType(params=[], return_type=int_type)
        variant_type = HirVariantType(members=[int_type, callable_type])
        clean_target = HirFunction(name="clean_target")
        legacy_target = HirFunction(name="legacy_target")

        class Lowerer(FunctionLoweringMixin, ExpressionHelperMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}

            def _canonical_type(self, typ):
                return typ

            def _callable_target_can_use_clean_abi(self, target):
                return target is clean_target

            def _lowered_function_name(self, func):
                return func.name

            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

        lowerer = Lowerer()
        clean = LegacyCallableStorageTargetCollection()
        clean_value = HirNameRef("clean_target", resolved_def=clean_target)
        clean_variant = HirVariantConsExpr(
            variant_type=variant_type,
            value=clean_value,
            selected_index=1,
        )
        lowerer._collect_legacy_callable_storage_target_names_from_expr(
            clean_variant,
            clean,
            expected_type=variant_type,
            allow_clean_callable=True,
        )

        legacy = LegacyCallableStorageTargetCollection()
        legacy_value = HirNameRef("legacy_target", resolved_def=legacy_target)
        legacy_variant = HirVariantConsExpr(
            variant_type=variant_type,
            value=legacy_value,
            selected_index=1,
        )
        lowerer._collect_legacy_callable_storage_target_names_from_expr(
            legacy_variant,
            legacy,
            expected_type=variant_type,
            allow_clean_callable=True,
        )

        self.assertEqual(clean.names, set())
        self.assertEqual(legacy.names, {"legacy_target"})

    def test_runtime_callable_collection_scans_set_callable_storage_abi(self):
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        callable_type = HirFuncType(params=[], return_type=int_type)
        classes: dict[str, HirClass] = {}
        set_type = self._register_std_container_class(
            classes,
            "set__fn",
            "set",
            [callable_type],
            "__elems",
            HirPtrType(callable_type),
        )
        clean_target = HirFunction(name="clean_target")
        legacy_target = HirFunction(name="legacy_target")

        class Lowerer(FunctionLoweringMixin, ExpressionHelperMixin):
            _classes = classes

            def _canonical_type(self, typ):
                return typ

            def _callable_target_can_use_clean_abi(self, target):
                return target is clean_target

            def _lowered_function_name(self, func):
                return func.name

            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

        lowerer = Lowerer()
        clean = LegacyCallableStorageTargetCollection()
        clean_set = HirSetLiteral(
            elements=[HirNameRef("clean_target", resolved_def=clean_target)]
        )
        lowerer._collect_legacy_callable_storage_target_names_from_expr(
            clean_set,
            clean,
            expected_type=set_type,
            allow_clean_callable=True,
        )

        legacy = LegacyCallableStorageTargetCollection()
        legacy_set = HirSetLiteral(
            elements=[HirNameRef("legacy_target", resolved_def=legacy_target)]
        )
        lowerer._collect_legacy_callable_storage_target_names_from_expr(
            legacy_set,
            legacy,
            expected_type=set_type,
            allow_clean_callable=True,
        )

        self.assertEqual(clean.names, set())
        self.assertEqual(legacy.names, {"legacy_target"})

    def test_runtime_vref_target_collection_uses_resolved_class_field_type(self):
        field = HirVarDecl(name="runner")
        field.resolved_type = HirVrefType(inner=HirUnresolvedType(name="Runner"))
        cls = HirClass(name="Box", members=[field])
        module = HirModule(name="main", declarations=[cls])

        class Lowerer(FunctionLoweringMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}

            def _canonical_type(self, typ):
                return typ

            def _protocol_runtime_key(self, _typ: HirType | None) -> str | None:
                return None

        lowerer = Lowerer()

        self.assertEqual(lowerer._collect_runtime_vref_target_names(module), {"Runner"})

    def test_runtime_callable_collection_scans_ref_and_cref_callable_storage_abi(self):
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        callable_type = HirFuncType(params=[], return_type=int_type)
        clean_target = HirFunction(name="clean_target")
        legacy_target = HirFunction(name="legacy_target")

        class Lowerer(FunctionLoweringMixin, ExpressionHelperMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}

            def _canonical_type(self, typ):
                return typ

            def _callable_target_can_use_clean_abi(self, target):
                return target is clean_target

            def _lowered_function_name(self, func):
                return func.name

            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

        lowerer = Lowerer()
        clean_ref_targets = LegacyCallableStorageTargetCollection()
        clean_ref = HirRefExpr(
            target=HirNameRef("clean_target", resolved_def=clean_target)
        )
        lowerer._collect_legacy_callable_storage_target_names_from_expr(
            clean_ref,
            clean_ref_targets,
            expected_type=HirRefType(inner=callable_type),
            allow_clean_callable=True,
        )

        legacy_ref_targets = LegacyCallableStorageTargetCollection()
        legacy_ref = HirRefExpr(
            target=HirNameRef("legacy_target", resolved_def=legacy_target)
        )
        lowerer._collect_legacy_callable_storage_target_names_from_expr(
            legacy_ref,
            legacy_ref_targets,
            expected_type=HirRefType(inner=callable_type),
            allow_clean_callable=True,
        )

        clean_cref_load_targets = LegacyCallableStorageTargetCollection()
        clean_cref = HirCrefExpr(
            target=HirNameRef("clean_target", resolved_def=clean_target)
        )
        clean_cref_load = HirCrefLoadExpr(source=clean_cref)
        lowerer._collect_legacy_callable_storage_target_names_from_expr(
            clean_cref_load,
            clean_cref_load_targets,
            expected_type=callable_type,
            allow_clean_callable=True,
        )

        legacy_cref_load_targets = LegacyCallableStorageTargetCollection()
        legacy_cref = HirCrefExpr(
            target=HirNameRef("legacy_target", resolved_def=legacy_target)
        )
        legacy_cref_load = HirCrefLoadExpr(source=legacy_cref)
        lowerer._collect_legacy_callable_storage_target_names_from_expr(
            legacy_cref_load,
            legacy_cref_load_targets,
            expected_type=callable_type,
            allow_clean_callable=True,
        )

        self.assertEqual(clean_ref_targets.names, set())
        self.assertEqual(legacy_ref_targets.names, {"legacy_target"})
        self.assertEqual(clean_cref_load_targets.names, set())
        self.assertEqual(legacy_cref_load_targets.names, {"legacy_target"})

    def test_clean_callable_storage_matcher_accepts_ref_callable_literals(self):
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        callable_type = HirFuncType(params=[], return_type=int_type)
        ref_callable_type = HirRefType(inner=callable_type)
        classes: dict[str, HirClass] = {}
        list_type = self._register_std_container_class(
            classes,
            "list__ref_fn",
            "list",
            [ref_callable_type],
            "__data",
            HirPtrType(ref_callable_type),
        )
        dict_type = self._register_std_container_class(
            classes,
            "dict__i64_ref_fn",
            "dict",
            [int_type, ref_callable_type],
            "__values",
            HirPtrType(ref_callable_type),
        )
        tuple_type = HirTupleType(elements=[ref_callable_type])
        clean_target = HirFunction(name="clean_target")
        legacy_target = HirFunction(name="legacy_target")

        class Lowerer(FunctionLoweringMixin, ExpressionHelperMixin):
            _classes = classes

            def _canonical_type(self, typ):
                return typ

            def _callable_target_can_use_clean_abi(self, target):
                return target is clean_target

            def _call_target_functions(self, expr):
                return []

            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

        lowerer = Lowerer()
        clean_ref = HirRefExpr(
            target=HirNameRef("clean_target", resolved_def=clean_target)
        )
        legacy_ref = HirRefExpr(
            target=HirNameRef("legacy_target", resolved_def=legacy_target)
        )

        clean_list = HirListLiteral(elements=[clean_ref])
        clean_list.resolved_type = list_type
        legacy_list = HirListLiteral(elements=[legacy_ref])
        legacy_list.resolved_type = list_type

        clean_dict = HirDictLiteral(
            entries=[(HirLiteral(value=1, kind="int"), clean_ref)]
        )
        clean_dict.resolved_type = dict_type
        clean_tuple = HirTupleLiteral(elements=[clean_ref])
        clean_tuple.resolved_type = tuple_type

        self.assertTrue(lowerer._expr_is_clean_callable_list_value(clean_list))
        self.assertFalse(lowerer._expr_is_clean_callable_list_value(legacy_list))
        self.assertTrue(lowerer._expr_is_clean_callable_dict_value(clean_dict))
        self.assertTrue(lowerer._expr_is_clean_callable_tuple_value(clean_tuple))

    def test_ref_callable_storage_projection_includes_inner_tuple_metadata(self):
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        callable_type = HirFuncType(params=[], return_type=int_type)
        list_field = HirVarDecl(name="__data", type_annotation=HirPtrType(callable_type))
        list_field.resolved_type = HirPtrType(callable_type)
        list_cls = HirClass(name="ListFn", members=[list_field])
        list_cls.direct_field_types = {"__data": list_field.resolved_type}
        list_cls.field_types = {"__data": list_field.resolved_type}
        dict_field = HirVarDecl(
            name="__values", type_annotation=HirPtrType(callable_type)
        )
        dict_field.resolved_type = HirPtrType(callable_type)
        dict_cls = HirClass(name="DictFn", members=[dict_field])
        dict_cls.direct_field_types = {"__values": dict_field.resolved_type}
        dict_cls.field_types = {"__values": dict_field.resolved_type}
        classes = {"ListFn": list_cls, "DictFn": dict_cls}
        tuple_type = HirTupleType(
            elements=[
                callable_type,
                HirUnresolvedType("ListFn"),
                HirTupleType(elements=[callable_type]),
                HirUnresolvedType("DictFn"),
            ]
        )
        ref_type = HirRefType(inner=tuple_type)

        storage_abi = clean_callable_storage_abi_for_type(ref_type, classes=classes)
        self.assertIsNotNone(storage_abi)
        assert storage_abi is not None
        inner_tuple_abi = storage_abi.child("ref")
        self.assertIsNotNone(inner_tuple_abi)
        assert inner_tuple_abi is not None
        self.assertEqual(
            inner_tuple_abi.describe(),
            "tuple(callable(clean), fields(__data=ref(callable(clean))), "
            "tuple(callable(clean)), fields(__values=ref(callable(clean))))",
        )

    def test_ref_callable_storage_projection_applies_to_mir_var(self):
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        callable_type = HirFuncType(params=[], return_type=int_type)
        list_field = HirVarDecl(name="__data", type_annotation=HirPtrType(callable_type))
        list_field.resolved_type = HirPtrType(callable_type)
        list_cls = HirClass(name="ListFn", members=[list_field])
        list_cls.direct_field_types = {"__data": list_field.resolved_type}
        list_cls.field_types = {"__data": list_field.resolved_type}
        dict_field = HirVarDecl(
            name="__values", type_annotation=HirPtrType(callable_type)
        )
        dict_field.resolved_type = HirPtrType(callable_type)
        dict_cls = HirClass(name="DictFn", members=[dict_field])
        dict_cls.direct_field_types = {"__values": dict_field.resolved_type}
        dict_cls.field_types = {"__values": dict_field.resolved_type}
        classes = {"ListFn": list_cls, "DictFn": dict_cls}
        tuple_type = HirTupleType(
            elements=[
                callable_type,
                HirUnresolvedType("ListFn"),
                HirTupleType(elements=[callable_type]),
                HirUnresolvedType("DictFn"),
            ]
        )
        ref_type = HirRefType(inner=tuple_type)

        class Lowerer(ExpressionHelperMixin):
            def _canonical_type(self, typ):
                return typ

        lowerer = Lowerer()
        storage_abi = clean_callable_storage_abi_for_type(ref_type, classes=classes)
        self.assertIsNotNone(storage_abi)
        assert storage_abi is not None
        target = MirVar("slot", type=ref_type)
        target.callable_storage_abi = storage_abi

        lowerer._apply_projected_callable_storage_metadata(
            target,
            ref_type,
            {"callable_storage_abi": storage_abi},
        )

        self.assertIs(target.ref_inner_callable_storage_abi, storage_abi.child("ref"))
        assert target.ref_inner_callable_storage_abi is not None
        self.assertEqual(
            target.ref_inner_callable_storage_abi.describe(),
            "tuple(callable(clean), fields(__data=ref(callable(clean))), "
            "tuple(callable(clean)), fields(__values=ref(callable(clean))))",
        )

    def test_cref_load_expression_preserves_clean_callable_storage_context(self):
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        callable_type = HirFuncType(params=[], return_type=int_type)
        tuple_type = HirTupleType(elements=[callable_type])

        class Lowerer(FunctionLoweringMixin, ExpressionHelperMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}

            def _canonical_type(self, typ):
                return typ

            def _call_target_functions(self, expr):
                return []

            def _function_returns_clean_callable_value(self, func):
                return False

            def _function_returns_clean_callable_tuple_value(self, func):
                return False

        lowerer = Lowerer()
        callable_slot = HirNameRef("slot")
        callable_slot.resolved_type = HirCrefType(inner=callable_type)
        callable_load = HirCrefLoadExpr(source=callable_slot)
        callable_load.resolved_type = callable_type

        tuple_slot = HirNameRef("slots")
        tuple_slot.resolved_type = HirCrefType(inner=tuple_type)
        tuple_load = HirCrefLoadExpr(source=tuple_slot)
        tuple_load.resolved_type = tuple_type

        self.assertTrue(lowerer._expr_is_clean_callable_value(callable_load))
        self.assertTrue(lowerer._expr_is_clean_callable_tuple_value(tuple_load))

    def test_clean_value_param_abi_only_rejects_legacy_callable_storage_target(self):
        legacy_callable = HirFunction(name="legacy_callable")
        unsupported_helper = HirFunction(name="unsupported_helper")
        clean_callee = HirFunction(name="clean_callee")

        class Lowerer(FunctionLoweringMixin):
            def _function_supports_zero_cost_fast_path(self, func):
                return func is clean_callee

            def _lowered_function_name(self, func):
                return func.name

        lowerer = Lowerer()
        lowerer._legacy_callable_storage_target_names = {"legacy_callable"}

        self.assertFalse(lowerer._call_site_uses_clean_value_param_abi(legacy_callable))
        self.assertTrue(
            lowerer._call_site_uses_clean_value_param_abi(unsupported_helper)
        )
        self.assertTrue(lowerer._call_site_uses_clean_value_param_abi(clean_callee))

    def test_runtime_callable_legacy_bridge_policy_helper_is_removed(self):
        self.assertFalse(
            hasattr(
                CallExpressionLoweringMixin,
                "_runtime_callable_value_uses_legacy_bridge",
            )
        )

    def test_legacy_callable_storage_target_collection_skips_clean_targets(self):
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        callable_type = HirFuncType(params=[], return_type=int_type)
        clean_target = HirFunction(name="clean_target")
        legacy_target = HirFunction(name="legacy_target")
        clean_decl = HirVarDecl(
            name="clean_func",
            type_annotation=callable_type,
            initializer=HirNameRef("clean_target", resolved_def=clean_target),
        )
        legacy_decl = HirVarDecl(
            name="legacy_func",
            type_annotation=callable_type,
            initializer=HirNameRef("legacy_target", resolved_def=legacy_target),
        )
        holder = HirFunction(name="holder", body=[clean_decl, legacy_decl])
        module = HirModule(
            name="case", declarations=[holder, clean_target, legacy_target]
        )

        class Lowerer(FunctionLoweringMixin, ExpressionHelperMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}

            def _canonical_type(self, typ):
                return typ

            def _callable_target_can_use_clean_abi(self, target):
                return target is clean_target

            def _lowered_function_name(self, func):
                return func.name

            def _walk_expressions(
                self, expr: HirExpression, *, skipped_subtrees: Container[int] = ()
            ) -> list[HirExpression]:
                return [expr]

        lowerer = Lowerer()

        self.assertEqual(
            lowerer._collect_legacy_callable_storage_target_names(module),
            {"legacy_target"},
        )

    def test_clean_callable_return_ignores_unreachable_unknown_return(self):
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        callable_type = HirFuncType(params=[], return_type=int_type)
        unknown_return = HirReturn(HirCall(callee=HirNameRef("unknown"), args=[]))
        always_raise = HirFunction(
            name="always_raise",
            return_type=callable_type,
            body=[
                HirRaise(HirNameRef("ValueError")),
                unknown_return,
            ],
        )
        reachable_unknown = HirFunction(
            name="reachable_unknown",
            return_type=callable_type,
            body=[unknown_return],
        )
        fallthrough = HirFunction(
            name="fallthrough",
            return_type=callable_type,
            body=[],
        )

        class Lowerer(FunctionLoweringMixin, ExpressionHelperMixin):
            def _canonical_type(self, typ):
                return typ

            def _call_target_functions(self, expr):
                return []

        lowerer = Lowerer()

        self.assertTrue(lowerer._function_returns_clean_callable_value(always_raise))
        self.assertFalse(
            lowerer._function_returns_clean_callable_value(reachable_unknown)
        )
        self.assertFalse(lowerer._function_returns_clean_callable_value(fallthrough))

    def test_clean_callable_container_return_ignores_unreachable_unknown_return(self):
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        callable_type = HirFuncType(params=[], return_type=int_type)
        classes: dict[str, HirClass] = {}
        list_type = self._register_std_container_class(
            classes,
            "list__fn",
            "list",
            [callable_type],
            "__data",
            HirPtrType(callable_type),
        )
        dict_type = self._register_std_container_class(
            classes,
            "dict__i64_fn",
            "dict",
            [int_type, callable_type],
            "__values",
            HirPtrType(callable_type),
        )
        set_type = self._register_std_container_class(
            classes,
            "set__fn",
            "set",
            [callable_type],
            "__elems",
            HirPtrType(callable_type),
        )
        tuple_type = HirTupleType(elements=[callable_type])
        ref_type = HirRefType(inner=callable_type)

        def always_raise_with_return_type(return_type):
            return HirFunction(
                name="always_raise",
                return_type=return_type,
                body=[
                    HirRaise(HirNameRef("ValueError")),
                    HirReturn(HirCall(callee=HirNameRef("unknown"), args=[])),
                ],
            )

        def reachable_unknown_with_return_type(return_type):
            return HirFunction(
                name="reachable_unknown",
                return_type=return_type,
                body=[HirReturn(HirCall(callee=HirNameRef("unknown"), args=[]))],
            )

        class Lowerer(FunctionLoweringMixin, ExpressionHelperMixin):
            _classes = classes

            def _canonical_type(self, typ):
                return typ

            def _call_target_functions(self, expr):
                return []

            def _resolved_constructor_for_call(self, expr):
                return None

        lowerer = Lowerer()

        self.assertTrue(
            lowerer._function_returns_clean_callable_list_value(
                always_raise_with_return_type(list_type)
            )
        )
        self.assertFalse(
            lowerer._function_returns_clean_callable_list_value(
                reachable_unknown_with_return_type(list_type)
            )
        )
        self.assertTrue(
            lowerer._function_returns_clean_callable_dict_value(
                always_raise_with_return_type(dict_type)
            )
        )
        self.assertFalse(
            lowerer._function_returns_clean_callable_dict_value(
                reachable_unknown_with_return_type(dict_type)
            )
        )
        self.assertTrue(
            lowerer._function_returns_clean_callable_set_value(
                always_raise_with_return_type(set_type)
            )
        )
        self.assertFalse(
            lowerer._function_returns_clean_callable_set_value(
                reachable_unknown_with_return_type(set_type)
            )
        )
        self.assertTrue(
            lowerer._function_returns_clean_callable_tuple_value(
                always_raise_with_return_type(tuple_type)
            )
        )
        self.assertFalse(
            lowerer._function_returns_clean_callable_tuple_value(
                reachable_unknown_with_return_type(tuple_type)
            )
        )
        self.assertTrue(
            lowerer._function_returns_clean_ref_callable_storage_value(
                always_raise_with_return_type(ref_type)
            )
        )
        self.assertFalse(
            lowerer._function_returns_clean_ref_callable_storage_value(
                reachable_unknown_with_return_type(ref_type)
            )
        )

    def test_clean_vref_receiver_function_call_result_checks_all_static_targets(self):
        clean_target = HirFunction(name="clean_receiver")
        legacy_target = HirFunction(name="legacy_receiver")
        call = HirCall(
            callee=HirNameRef("dispatch"),
            args=[],
            resolved_func=clean_target,
        )

        class Lowerer(FunctionLoweringMixin):
            def _canonical_type(self, typ):
                return typ

            def _call_target_functions(self, expr):
                return [clean_target, legacy_target]

            def _expr_creates_cleanup_temporary(self, expr):
                return False

            def _function_supports_zero_cost_fast_path(self, func):
                return func is clean_target

            def _type_needs_cleanup(self, typ):
                return False

        lowerer = Lowerer()

        self.assertFalse(lowerer._vref_receiver_is_clean_function_call_result(call))

    def test_clean_vref_receiver_function_call_result_rejects_runtime_kwargs(self):
        clean_target = HirFunction(name="clean_receiver")
        call = HirCall(
            callee=HirNameRef("make"),
            args=[],
            resolved_func=clean_target,
        )
        call.kw_unpack_args = [HirNameRef("kwargs")]

        class Lowerer(FunctionLoweringMixin):
            def _call_target_functions(self, expr):
                return [clean_target]

            def _expr_creates_cleanup_temporary(self, expr):
                return False

            def _function_supports_zero_cost_fast_path(self, func):
                return True

        lowerer = Lowerer()

        self.assertFalse(lowerer._vref_receiver_is_clean_function_call_result(call))

    def test_clean_new_ref_receiver_rejects_runtime_kwargs(self):
        ctor = HirFunction(name="Box__init__")
        expr = HirNewExpr(target_type=HirUnresolvedType("Box"), resolved_ctor=ctor)
        expr.kw_unpack_args = [HirNameRef("kwargs")]

        class Lowerer(FunctionLoweringMixin):
            def _canonical_type(self, typ):
                return typ

            def _function_supports_zero_cost_fast_path(self, func):
                return True

            def _expr_creates_cleanup_temporary(self, expr):
                return False

            def _expr_may_unwind_before_assignment_completes(self, expr, visiting):
                return False

        lowerer = Lowerer()

        self.assertFalse(lowerer._vref_receiver_is_clean_new_ref(expr))

    def test_variant_member_method_call_uses_callable_abi_context_for_args(self):
        callable_type = HirFuncType(
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        method = HirFunction(
            name="call_with_callback",
            params=[
                HirParam("self", type_annotation=HirUnresolvedType(name="Box")),
                HirParam("f", type_annotation=callable_type),
            ],
        )
        method.symbol_identity.owner_name = "Box"
        callback = HirNameRef("callback")
        call = HirCall(callee=HirNameRef("dispatch"), args=[callback])
        receiver = MirVar("%receiver", type=HirUnresolvedType(name="Box"))

        class Lowerer(VariantLoweringMixin, ExpressionHelperMixin):
            def __init__(self):
                self._current_func = MirFunction(name="caller")
                self._current_block = self._current_func.new_block("entry")
                self.calls = []

            def _complete_call_args(self, resolved, args, kwargs, skip_self=False):
                return args

            def _lower_attr_call_args_with_callable_abi(
                self, args, resolved_func, *, param_offset=0, **kwargs
            ):
                self.calls.append((list(args), resolved_func, param_offset))
                return [MirVar("%callback")]

            def _emit_call_or_invoke(self, **kwargs):
                return False

            def _uses_zero_cost_exceptions(self):
                return False

            def _call_may_unwind_for_function_cleanup(self, method):
                return False

        lowerer = Lowerer()
        lowerer._emit_variant_member_method_call(
            call, receiver, method, HirPrimitiveType(kind=PrimitiveKind.INT64)
        )

        self.assertEqual(lowerer.calls, [([callback], method, 1)])

    def test_variant_member_staticmethod_call_uses_callable_abi_context_for_args(self):
        callable_type = HirFuncType(
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        method = HirFunction(
            name="call_with_callback",
            params=[HirParam("f", type_annotation=callable_type)],
        )
        callback = HirNameRef("callback")
        call = HirCall(callee=HirNameRef("dispatch"), args=[callback])

        class Lowerer(VariantLoweringMixin, ExpressionHelperMixin):
            def __init__(self):
                self._current_func = MirFunction(name="caller")
                self._current_block = self._current_func.new_block("entry")
                self.calls = []

            def _complete_call_args(self, resolved, args, kwargs):
                return args

            def _lower_attr_call_args_with_callable_abi(
                self, args, resolved_func, *, param_offset=0, **kwargs
            ):
                self.calls.append((list(args), resolved_func, param_offset))
                return [MirVar("%callback")]

            def _emit_call_or_invoke(self, **kwargs):
                return False

            def _uses_zero_cost_exceptions(self):
                return False

            def _call_may_unwind_for_function_cleanup(self, method):
                return False

        lowerer = Lowerer()
        lowerer._emit_variant_member_staticmethod_call(
            call, method, HirPrimitiveType(kind=PrimitiveKind.INT64)
        )

        self.assertEqual(lowerer.calls, [([callback], method, 0)])

    def test_dispatch_callable_result_metadata_checks_all_case_targets(self):
        callable_type = HirFuncType(
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        clean_target = HirFunction(name="clean", return_type=callable_type)
        legacy_target = HirFunction(name="legacy", return_type=callable_type)

        class Lowerer(VariantLoweringMixin, ExpressionHelperMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}

            def _canonical_type(self, typ):
                return typ

            def _function_returns_clean_callable_value(self, func):
                return func is clean_target

            def _function_returns_clean_callable_storage_value(self, func):
                return func is clean_target

            def _tuple_needs_cleanup(self, typ):
                return False

        lowerer = Lowerer()
        clean_result = MirVar("%clean_result", type=callable_type)
        mixed_result = MirVar("%mixed_result", type=callable_type)

        lowerer._mark_dispatch_call_result_abi(
            clean_result, callable_type, [clean_target]
        )
        lowerer._mark_dispatch_call_result_abi(
            mixed_result, callable_type, [clean_target, legacy_target]
        )

        self.assertEqual(getattr(clean_result, "callable_abi", None), "clean")
        self.assertTrue(getattr(clean_result, "_callable_env_owned", False))
        self.assertIsNone(getattr(mixed_result, "callable_abi", None))
        self.assertTrue(getattr(mixed_result, "_callable_env_owned", False))

    def test_dispatch_callable_list_result_metadata_checks_all_case_targets(self):
        callable_type = HirFuncType(
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        list_field = HirVarDecl(name="__data", type_annotation=HirPtrType(callable_type))
        list_field.resolved_type = HirPtrType(callable_type)
        list_cls = HirClass(name="ListFnBox", members=[list_field])
        list_cls.direct_field_types = {"__data": list_field.resolved_type}
        list_cls.field_types = {"__data": list_field.resolved_type}
        list_type = HirUnresolvedType("ListFnBox")
        clean_target = HirFunction(name="clean", return_type=list_type)
        legacy_target = HirFunction(name="legacy", return_type=list_type)

        class Lowerer(VariantLoweringMixin, ExpressionHelperMixin):
            def __init__(self):
                self._classes = {"ListFnBox": list_cls}
                self._class_fields = {}

            def _canonical_type(self, typ):
                return typ

            def _function_returns_clean_callable_storage_value(self, func):
                return func is clean_target

            def _tuple_needs_cleanup(self, typ):
                return False

        lowerer = Lowerer()
        clean_result = MirVar("%clean_result", type=list_type)
        mixed_result = MirVar("%mixed_result", type=list_type)

        lowerer._mark_dispatch_call_result_abi(clean_result, list_type, [clean_target])
        lowerer._mark_dispatch_call_result_abi(
            mixed_result, list_type, [clean_target, legacy_target]
        )

        self.assertIsNotNone(clean_result.callable_storage_abi)
        assert clean_result.callable_storage_abi is not None
        self.assertEqual(clean_result.callable_storage_abi.kind, "fields")
        self.assertEqual(
            clean_result.callable_storage_abi.describe(),
            "fields(__data=ref(callable(clean)))",
        )
        self.assertFalse(clean_result.owns_cleanup_resource("variant"))
        self.assertIsNone(mixed_result.callable_storage_abi)
        self.assertFalse(mixed_result.owns_cleanup_resource("variant"))

    def test_type_object_static_table_call_allows_clean_callable_params(self):
        callable_type = HirFuncType(
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        requirement = HirFunction(
            name="run",
            params=[HirParam("f", type_annotation=callable_type)],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        method = HirFunction(
            name="Impl__run",
            params=[HirParam("f", type_annotation=callable_type)],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        call = HirCall(callee=HirNameRef("dispatch"), args=[])
        call.runtime_dispatch.type_object_static_requirement = requirement

        class Lowerer(ExpressionResultStorageMixin, VariantLoweringMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}
            _current_func = MirFunction(
                name="caller",
                exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
            )

            def _canonical_type(self, typ):
                return typ

            def _complete_call_args(self, func, args, kwargs):
                return list(args)

            def _type_contains_runtime_callable_storage(self, typ):
                return isinstance(typ, HirFuncType)

            def _function_supports_zero_cost_fast_path(self, func):
                return True

            def _function_exception_effect_summary(self, func, visiting):
                return ExceptionEffectSummary.no_effect()

            def _active_zero_cost_unwind_label(self):
                return None

            def _zero_cost_function_cleanup_unwind_label(self):
                return None

        lowerer = Lowerer()

        self.assertTrue(
            lowerer._can_emit_type_object_static_table_call(
                call,
                [("Impl", method)],
                "__cy_table",
            )
        )

    def test_type_object_static_table_call_allows_clean_tuple_callable_params(self):
        callable_type = HirFuncType(
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        tuple_type = HirTupleType(elements=[callable_type])
        requirement = HirFunction(
            name="run",
            params=[HirParam("funcs", type_annotation=tuple_type)],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        method = HirFunction(
            name="Impl__run",
            params=[HirParam("funcs", type_annotation=tuple_type)],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        call = HirCall(callee=HirNameRef("dispatch"), args=[])
        call.runtime_dispatch.type_object_static_requirement = requirement

        class Lowerer(ExpressionResultStorageMixin, VariantLoweringMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}
            _current_func = MirFunction(
                name="caller",
                exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
            )

            def _canonical_type(self, typ):
                return typ

            def _complete_call_args(self, func, args, kwargs):
                return list(args)

            def _tuple_type_callable_abis_for_clean_signature(self, typ):
                if isinstance(typ, HirTupleType):
                    return tuple(
                        "clean" if isinstance(element, HirFuncType) else None
                        for element in typ.elements
                    )
                return None

            def _type_contains_runtime_callable_storage(self, typ):
                if isinstance(typ, HirFuncType):
                    return True
                if isinstance(typ, HirTupleType):
                    return any(
                        self._type_contains_runtime_callable_storage(element)
                        for element in typ.elements
                    )
                return False

            def _function_supports_zero_cost_fast_path(self, func):
                return True

            def _function_exception_effect_summary(self, func, visiting):
                return ExceptionEffectSummary.no_effect()

            def _active_zero_cost_unwind_label(self):
                return None

            def _zero_cost_function_cleanup_unwind_label(self):
                return None

        lowerer = Lowerer()

        self.assertTrue(
            lowerer._can_emit_type_object_static_table_call(
                call,
                [("Impl", method)],
                "__cy_table",
            )
        )

    def test_type_object_static_table_call_uses_resolved_param_type_for_clean_callable_params(
        self,
    ):
        callable_type = HirFuncType(
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        tuple_type = HirTupleType(elements=[callable_type])
        requirement_param = HirParam("funcs")
        requirement_param.resolved_type = tuple_type
        method_param = HirParam("funcs")
        method_param.resolved_type = tuple_type
        requirement = HirFunction(
            name="run",
            params=[requirement_param],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        method = HirFunction(
            name="Impl__run",
            params=[method_param],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        call = HirCall(callee=HirNameRef("dispatch"), args=[])
        call.runtime_dispatch.type_object_static_requirement = requirement

        class Lowerer(ExpressionResultStorageMixin, VariantLoweringMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}
            _current_func = MirFunction(
                name="caller",
                exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
            )

            def _canonical_type(self, typ):
                return typ

            def _complete_call_args(self, func, args, kwargs):
                return list(args)

            def _tuple_type_callable_abis_for_clean_signature(self, typ):
                if isinstance(typ, HirTupleType):
                    return tuple(
                        "clean" if isinstance(element, HirFuncType) else None
                        for element in typ.elements
                    )
                return None

            def _type_contains_runtime_callable_storage(self, typ):
                if isinstance(typ, HirFuncType):
                    return True
                if isinstance(typ, HirTupleType):
                    return any(
                        self._type_contains_runtime_callable_storage(element)
                        for element in typ.elements
                    )
                return False

            def _function_supports_zero_cost_fast_path(self, func):
                return True

            def _function_exception_effect_summary(self, func, visiting):
                return ExceptionEffectSummary.no_effect()

            def _active_zero_cost_unwind_label(self):
                return None

            def _zero_cost_function_cleanup_unwind_label(self):
                return None

        lowerer = Lowerer()

        self.assertEqual(
            lowerer._type_object_static_clean_callable_param_indices(
                requirement, [("Impl", method)]
            ),
            {0},
        )
        self.assertTrue(
            lowerer._can_emit_type_object_static_table_call(
                call,
                [("Impl", method)],
                "__cy_table",
            )
        )

    def test_type_object_static_exact_slot_abi_uses_resolved_param_type(self):
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        requirement_param = HirParam("value")
        requirement_param.resolved_type = int_type
        method_param = HirParam("value")
        method_param.resolved_type = bool_type
        requirement = HirFunction(
            name="run",
            params=[requirement_param],
            return_type=int_type,
        )
        method = HirFunction(
            name="Impl__run",
            params=[method_param],
            return_type=int_type,
        )

        class Lowerer(VariantLoweringMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}
            def _canonical_type(self, typ):
                return typ

        lowerer = Lowerer()

        self.assertFalse(
            lowerer._type_object_static_method_has_exact_slot_abi(method, requirement)
        )

    def test_type_object_static_table_call_allows_zero_cost_cleanup_invoke_boundary(
        self,
    ):
        i64 = HirPrimitiveType(kind=PrimitiveKind.INT64)
        classes: dict[str, HirClass] = {}
        list_type = self._register_std_container_class(
            classes, "list__i64", "list", [i64], "__data", HirPtrType(i64)
        )
        requirement = HirFunction(
            name="run",
            params=[HirParam("values", type_annotation=list_type)],
            return_type=i64,
        )
        method = HirFunction(
            name="Impl__run",
            params=[HirParam("values", type_annotation=list_type)],
            return_type=i64,
        )
        call = HirCall(callee=HirNameRef("dispatch"), args=[])
        call.runtime_dispatch.type_object_static_requirement = requirement

        class Lowerer(ExpressionResultStorageMixin, VariantLoweringMixin):
            _classes: ClassVar[dict[str, HirClass]] = classes
            _current_func = MirFunction(
                name="caller",
                exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
            )

            def _canonical_type(self, typ):
                return typ

            def _type_contains_runtime_callable_storage(self, typ):
                return False

            def _complete_call_args(self, func, args, kwargs):
                return list(args)

            def _list_elem_tuple_callable_abis_for_clean_signature(self, typ):
                return None

            def _dict_value_tuple_callable_abis_for_clean_signature(self, typ):
                return None

            def _active_zero_cost_unwind_label(self):
                return "zero_try_landing"

            def _active_zero_cost_catch_cleanup_label(self):
                return "catch_cleanup"

            def _zero_cost_function_needs_cleanup(self):
                return True

            def _type_object_static_cases_may_unwind(self, cases):
                return True

            def _function_supports_zero_cost_fast_path(self, func):
                return True

        lowerer = Lowerer()

        self.assertTrue(
            lowerer._can_emit_type_object_static_table_call(
                call,
                [("Impl", method)],
                "__cy_table",
            )
        )

    def test_type_object_static_table_call_rejects_legacy_callable_params(self):
        callable_type = HirFuncType(
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        requirement = HirFunction(
            name="run",
            params=[HirParam("f", type_annotation=callable_type)],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        method = HirFunction(
            name="Impl__run",
            params=[HirParam("f", type_annotation=callable_type)],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        call = HirCall(callee=HirNameRef("dispatch"), args=[])
        call.runtime_dispatch.type_object_static_requirement = requirement

        class Lowerer(ExpressionResultStorageMixin, VariantLoweringMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}
            _current_func = MirFunction(
                name="caller",
                exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
            )

            def _canonical_type(self, typ):
                return typ

            def _type_contains_runtime_callable_storage(self, typ):
                return isinstance(typ, HirFuncType)

            def _function_supports_zero_cost_fast_path(self, func):
                return False

        lowerer = Lowerer()

        self.assertFalse(
            lowerer._can_emit_type_object_static_table_call(
                call,
                [("Impl", method)],
                "__cy_table",
            )
        )

    def test_type_object_static_table_call_rejects_may_unwind_case_in_explicit_caller(
        self,
    ):
        requirement = HirFunction(
            name="run",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        method = HirFunction(
            name="Impl__run",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        call = HirCall(callee=HirNameRef("dispatch"), args=[])
        call.runtime_dispatch.type_object_static_requirement = requirement
        current_func = MirFunction(
            name="caller",
            exception_lowering_mode=ExceptionLoweringMode.LEGACY_STATE,
        )

        class Lowerer(VariantLoweringMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}
            _current_func = current_func

            def _canonical_type(self, typ):
                return typ

            def _complete_call_args(self, func, args, kwargs):
                return list(args)

            def _type_contains_runtime_callable_storage(self, typ):
                return False

            def _type_object_static_clean_callable_param_indices(
                self, requirement, cases
            ):
                return set()

            def _active_zero_cost_unwind_label(self):
                return None

            def _type_object_static_cases_may_unwind(self, cases):
                return True

            def _type_object_static_method_has_exact_slot_abi(
                self, method, requirement
            ):
                return True

        lowerer = Lowerer()

        self.assertFalse(
            lowerer._can_emit_type_object_static_table_call(
                call,
                [("Impl", method)],
                "__cy_table",
            )
        )

    def test_type_object_constructor_table_call_allows_clean_callable_args(self):
        callable_type = HirFuncType(
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        ctor = HirFunction(
            name="Box__init__",
            params=[
                HirParam("self", type_annotation=HirUnresolvedType(name="Box")),
                HirParam("f", type_annotation=callable_type),
            ],
            return_type=HirPrimitiveType(kind=PrimitiveKind.VOID),
        )
        class_obj = HirClass(name="Box")
        callback = HirNameRef("callback")
        callback.resolved_type = callable_type
        call = HirCall(callee=HirNameRef("dispatch"), args=[callback])

        class Lowerer(ExpressionResultStorageMixin, VariantLoweringMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}
            _current_func: MirFunction | None = None

            def _canonical_type(self, typ):
                return typ

            def _expr_lowers_to_clean_callable(self, expr):
                return True

            def _interface_type_object_constructor_table_args(self, expr, cases):
                return [callback], (callable_type,)

            def _interface_type_object_constructor_cases_may_unwind(self, cases):
                return False

            def _interface_type_object_constructor_uses_owned_result(
                self, expr, result_type
            ):
                return False

            def _type_contains_runtime_callable_storage(self, typ):
                return isinstance(typ, HirFuncType)

            def _function_supports_zero_cost_fast_path(self, func):
                return True

        lowerer = Lowerer()

        self.assertTrue(
            lowerer._can_emit_interface_type_object_constructor_table_call(
                call,
                (_type_object_constructor_case(ctor, class_definition=class_obj),),
                "__cy_ctor_table",
            )
        )

    def test_type_object_constructor_table_call_allows_clean_tuple_callable_args(self):
        callable_type = HirFuncType(
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        tuple_type = HirTupleType(elements=[callable_type])
        ctor = HirFunction(
            name="Box__init__",
            params=[
                HirParam("self", type_annotation=HirUnresolvedType(name="Box")),
                HirParam("funcs", type_annotation=tuple_type),
            ],
            return_type=HirPrimitiveType(kind=PrimitiveKind.VOID),
        )
        class_obj = HirClass(name="Box")
        funcs = HirTupleLiteral(elements=[])
        funcs.resolved_type = tuple_type
        call = HirCall(callee=HirNameRef("dispatch"), args=[funcs])

        class Lowerer(ExpressionResultStorageMixin, VariantLoweringMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}
            _current_func: MirFunction | None = None

            def _canonical_type(self, typ):
                return typ

            def _interface_type_object_constructor_table_args(self, expr, cases):
                return [funcs], (tuple_type,)

            def _interface_type_object_constructor_cases_may_unwind(self, cases):
                return False

            def _interface_type_object_constructor_uses_owned_result(
                self, expr, result_type
            ):
                return False

            def _tuple_type_callable_abis_for_clean_signature(self, typ):
                if isinstance(typ, HirTupleType):
                    return tuple(
                        "clean" if isinstance(element, HirFuncType) else None
                        for element in typ.elements
                    )
                return None

            def _type_contains_runtime_callable_storage(self, typ):
                if isinstance(typ, HirFuncType):
                    return True
                if isinstance(typ, HirTupleType):
                    return any(
                        self._type_contains_runtime_callable_storage(element)
                        for element in typ.elements
                    )
                return False

            def _function_supports_zero_cost_fast_path(self, func):
                return True

        lowerer = Lowerer()

        self.assertTrue(
            lowerer._can_emit_interface_type_object_constructor_table_call(
                call,
                (_type_object_constructor_case(ctor, class_definition=class_obj),),
                "__cy_ctor_table",
            )
        )

    def test_type_object_constructor_table_call_uses_resolved_param_type_for_clean_callable_args(
        self,
    ):
        callable_type = HirFuncType(
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        tuple_type = HirTupleType(elements=[callable_type])
        self_param = HirParam("self", type_annotation=HirUnresolvedType(name="Box"))
        funcs_param = HirParam("funcs")
        funcs_param.resolved_type = tuple_type
        ctor = HirFunction(
            name="Box__init__",
            params=[self_param, funcs_param],
            return_type=HirPrimitiveType(kind=PrimitiveKind.VOID),
        )
        class_obj = HirClass(name="Box")
        funcs = HirTupleLiteral(elements=[])
        funcs.resolved_type = tuple_type
        call = HirCall(callee=HirNameRef("dispatch"), args=[funcs])

        class Lowerer(ExpressionResultStorageMixin, VariantLoweringMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}
            _current_func: MirFunction | None = None

            def _canonical_type(self, typ):
                return typ

            def _interface_type_object_constructor_table_args(self, expr, cases):
                return [funcs], (tuple_type,)

            def _interface_type_object_constructor_cases_may_unwind(self, cases):
                return False

            def _interface_type_object_constructor_uses_owned_result(
                self, expr, result_type
            ):
                return False

            def _tuple_type_callable_abis_for_clean_signature(self, typ):
                if isinstance(typ, HirTupleType):
                    return tuple(
                        "clean" if isinstance(element, HirFuncType) else None
                        for element in typ.elements
                    )
                return None

            def _type_contains_runtime_callable_storage(self, typ):
                if isinstance(typ, HirFuncType):
                    return True
                if isinstance(typ, HirTupleType):
                    return any(
                        self._type_contains_runtime_callable_storage(element)
                        for element in typ.elements
                    )
                return False

            def _function_supports_zero_cost_fast_path(self, func):
                return True

        lowerer = Lowerer()

        self.assertEqual(
            lowerer._interface_type_object_constructor_clean_callable_arg_indices(
                (_type_object_constructor_case(ctor, class_definition=class_obj),),
                (tuple_type,),
            ),
            {0},
        )
        self.assertTrue(
            lowerer._can_emit_interface_type_object_constructor_table_call(
                call,
                (_type_object_constructor_case(ctor, class_definition=class_obj),),
                "__cy_ctor_table",
            )
        )

    def test_type_object_constructor_table_call_allows_zero_cost_cleanup_invoke_boundary(
        self,
    ):
        i64 = HirPrimitiveType(kind=PrimitiveKind.INT64)
        classes: dict[str, HirClass] = {}
        list_type = self._register_std_container_class(
            classes, "list__i64", "list", [i64], "__data", HirPtrType(i64)
        )
        ctor = HirFunction(
            name="Box__init__",
            params=[
                HirParam("self", type_annotation=HirUnresolvedType(name="Box")),
                HirParam("values", type_annotation=list_type),
            ],
            return_type=HirPrimitiveType(kind=PrimitiveKind.VOID),
        )
        class_obj = HirClass(name="Box")
        values = HirListLiteral(elements=[])
        values.resolved_type = list_type
        call = HirCall(callee=HirNameRef("dispatch"), args=[values])

        class Lowerer(ExpressionResultStorageMixin, VariantLoweringMixin):
            _classes: ClassVar[dict[str, HirClass]] = classes
            _current_func = MirFunction(
                name="caller",
                exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
            )

            def _canonical_type(self, typ):
                return typ

            def _interface_type_object_constructor_table_args(self, expr, cases):
                return [values], (list_type,)

            def _interface_type_object_constructor_cases_may_unwind(self, cases):
                return True

            def _interface_type_object_constructor_uses_owned_result(
                self, expr, result_type
            ):
                return False

            def _type_contains_runtime_callable_storage(self, typ):
                return False

            def _list_elem_tuple_callable_abis_for_clean_signature(self, typ):
                return None

            def _dict_value_tuple_callable_abis_for_clean_signature(self, typ):
                return None

            def _function_supports_zero_cost_fast_path(self, func):
                return True

            def _uses_zero_cost_exceptions(self):
                return True

        lowerer = Lowerer()

        self.assertTrue(
            lowerer._can_emit_interface_type_object_constructor_table_call(
                call,
                (_type_object_constructor_case(ctor, class_definition=class_obj),),
                "__cy_ctor_table",
            )
        )

    def test_type_object_constructor_table_call_rejects_legacy_callable_args(self):
        callable_type = HirFuncType(
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        ctor = HirFunction(
            name="Box__init__",
            params=[
                HirParam("self", type_annotation=HirUnresolvedType(name="Box")),
                HirParam("f", type_annotation=callable_type),
            ],
            return_type=HirPrimitiveType(kind=PrimitiveKind.VOID),
        )
        class_obj = HirClass(name="Box")
        callback = HirNameRef("callback")
        callback.resolved_type = callable_type
        call = HirCall(callee=HirNameRef("dispatch"), args=[callback])

        class Lowerer(ExpressionResultStorageMixin, VariantLoweringMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}
            _current_func: MirFunction | None = None

            def _canonical_type(self, typ):
                return typ

            def _interface_type_object_constructor_table_args(self, expr, cases):
                return [callback], (callable_type,)

            def _interface_type_object_constructor_cases_may_unwind(self, cases):
                return False

            def _interface_type_object_constructor_uses_owned_result(
                self, expr, result_type
            ):
                return False

            def _type_contains_runtime_callable_storage(self, typ):
                return isinstance(typ, HirFuncType)

            def _function_supports_zero_cost_fast_path(self, func):
                return False

        lowerer = Lowerer()

        self.assertFalse(
            lowerer._can_emit_interface_type_object_constructor_table_call(
                call,
                (_type_object_constructor_case(ctor, class_definition=class_obj),),
                "__cy_ctor_table",
            )
        )

    def test_type_object_constructor_table_call_rejects_may_unwind_case_in_explicit_caller(
        self,
    ):
        ctor = HirFunction(
            name="Box__init__",
            params=[HirParam("self", type_annotation=HirUnresolvedType(name="Box"))],
            return_type=HirPrimitiveType(kind=PrimitiveKind.VOID),
        )
        class_obj = HirClass(name="Box")
        call = HirCall(callee=HirNameRef("dispatch"), args=[])
        current_func = MirFunction(
            name="caller",
            exception_lowering_mode=ExceptionLoweringMode.LEGACY_STATE,
        )

        class Lowerer(VariantLoweringMixin):
            _classes: ClassVar[dict[str, HirClass]] = {}
            _current_func = current_func

            def _canonical_type(self, typ):
                return typ

            def _interface_type_object_constructor_table_args(self, expr, cases):
                return [], ()

            def _interface_type_object_constructor_cases_may_unwind(self, cases):
                return True

            def _interface_type_object_constructor_uses_owned_result(
                self, expr, result_type
            ):
                return True

            def _interface_type_object_constructor_clean_callable_arg_indices(
                self, cases, expected_arg_types
            ):
                return set()

            def _type_contains_runtime_callable_storage(self, typ):
                return False

            def _function_supports_zero_cost_fast_path(self, func):
                return True

            def _uses_zero_cost_exceptions(self):
                return True

        lowerer = Lowerer()

        self.assertFalse(
            lowerer._can_emit_interface_type_object_constructor_table_call(
                call,
                (_type_object_constructor_case(ctor, class_definition=class_obj),),
                "__cy_ctor_table",
            )
        )

    def test_zero_cost_invoke_call_helper_terminates_current_block_and_continues_normal_path(
        self,
    ):
        class Lowerer(CallExpressionLoweringMixin):
            def _uses_zero_cost_exceptions(self):
                return True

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
            def _cleanup_range_has_effect(self, start, end):
                return False

            def _uses_zero_cost_exceptions(self):
                return True

        lowerer = Lowerer()
        func = MirFunction(name="caller")
        entry = func.new_block("entry")
        result = MirVar(name="%call", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        lowerer._current_func = func
        lowerer._current_block = entry
        lowerer._scope_stack = []
        lowerer._cleanup_vars = []
        lowerer._zero_cost_eh_region_stack = [
            MirEHRegion(
                name="active_call_region",
                landing_pad=MirLandingPad(label="landing"),
            )
        ]

        emitted_invoke = lowerer._emit_call_or_invoke(
            callee=MirOperand(kind="const", value="may_throw"),
            args=[],
            dest=result,
            return_type=result.type,
        )

        self.assertTrue(emitted_invoke)
        self.assertIsInstance(entry.terminator, MirInvokeTerminator)
        self.assertEqual(entry.terminator.unwind_label, "landing")
        self.assertIs(
            lowerer._current_block, func.blocks[entry.terminator.normal_label]
        )

    def test_call_or_invoke_uses_active_zero_cost_region_object(self):
        class Lowerer(ExceptionLoweringMixin, CallExpressionLoweringMixin):
            def _cleanup_range_has_effect(self, start, end):
                return False

            def _uses_zero_cost_exceptions(self):
                return True

        lowerer = Lowerer()
        func = MirFunction(name="caller")
        entry = func.new_block("entry")
        region = MirEHRegion(name="try0", landing_pad=MirLandingPad(label="landing"))
        result = MirVar(name="%call", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        lowerer._current_func = func
        lowerer._current_block = entry
        lowerer._scope_stack = []
        lowerer._cleanup_vars = []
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
        outer = MirEHRegion(
            name="outer", landing_pad=MirLandingPad(label="outer_landing")
        )
        inner = MirEHRegion(
            name="inner", landing_pad=MirLandingPad(label="inner_landing")
        )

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

        with self.assertRaises(ValueError), lowerer._zero_cost_eh_region(region):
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

    def test_zero_cost_catch_clauses_preserve_source_order_for_overlapping_handlers(
        self,
    ):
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
            "MyError": HirClass(
                name="MyError", base_types=[HirUnresolvedType("Exception")]
            ),
            "ChildError": HirClass(
                name="ChildError", base_types=[HirUnresolvedType("MyError")]
            ),
        }

        catches = lowerer._zero_cost_catch_clauses(
            [("Exception", None, [])],
            ["catch_exception"],
        )
        by_type = {clause.type_name: clause for clause in catches}

        self.assertIn("MyError", by_type)
        self.assertIn("ChildError", by_type)
        self.assertEqual(by_type["ChildError"].target_label, "catch_exception")

    def test_mir_var_cleanup_ownership_tracks_live_kinds_only(self) -> None:
        var = MirVar("%slot")
        for retired_kind in ("list", "dict", "set", "iterator"):
            var.mark_cleanup_resource_owned(retired_kind)
            var.mark_cleanup_ownership_moved(retired_kind)
            self.assertFalse(var.owns_cleanup_resource(retired_kind))
            self.assertFalse(var.cleanup_ownership_was_moved(retired_kind))
        self.assertFalse(var.owns_cleanup_resource("variant"))
        self.assertFalse(var.cleanup_ownership_was_moved("variant"))

        for live_kind in ("array", "class", "variant"):
            var.mark_cleanup_resource_owned(live_kind)
            self.assertTrue(var.owns_cleanup_resource(live_kind))
            var.mark_cleanup_ownership_moved(live_kind)
            self.assertTrue(var.cleanup_ownership_was_moved(live_kind))

        var.reset_cleanup_ownership_transfers()
        for live_kind in ("array", "class", "variant"):
            self.assertTrue(var.owns_cleanup_resource(live_kind))
            self.assertFalse(var.cleanup_ownership_was_moved(live_kind))

    def test_expiring_rvalue_take_hooks_apply_to_non_std_user_classes(self) -> None:
        source = """
class CustomIter:
    value: int64
    def __init__(self, value: int64):
        self.value = value
    def __next__(self) -> int64:
        return self.value

class CustomBox:
    value: int64
    def __init__(self, value: int64):
        self.value = value
    def view(self) -> int64:
        return self.value
    def __view_take__(self) -> int64:
        return self.value + 100
    def __iter__(self) -> CustomIter:
        return CustomIter(self.value)
    def __iter_take__(self) -> CustomIter:
        return CustomIter(self.value + 200)

def make_box(v: int64) -> CustomBox:
    return CustomBox(v)

def use_lvalue_and_rvalue() -> int64:
    box = make_box(1)
    a = box.view()
    b = make_box(2).view()
    it_l = iter(box)
    it_r = iter(make_box(3))
    return a + b + it_l.value + it_r.value
"""
        repo_root = str(Path(__file__).resolve().parents[2])
        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / "custom_take_hooks.cy"
            src_path.write_text(source, encoding="utf-8")
            hir_module = load_semantic_hir(
                str(src_path),
                search_paths=[tmpdir, repo_root],
                compiled={},
                include_entry_declarations=True,
            )
        mir_module = MirLowerer().lower_module(hir_module)
        func = next(f for f in mir_module.functions if f.name == "use_lvalue_and_rvalue")
        callees: list[str] = []
        for block in func.blocks.values():
            for instr in block.instructions:
                if (
                    isinstance(instr, MirInstr)
                    and instr.opcode == Opcode.CALL
                    and instr.lhs is not None
                    and isinstance(instr.lhs.value, str)
                ):
                    callees.append(instr.lhs.value)
            if isinstance(block.terminator, MirInvokeTerminator) and isinstance(
                block.terminator.callee.value, str
            ):
                callees.append(block.terminator.callee.value)
        self.assertIn("CustomBox__view", callees)
        self.assertIn("CustomBox____view_take__", callees)
        self.assertIn("CustomBox____iter__", callees)
        self.assertIn("CustomBox____iter_take__", callees)


if __name__ == "__main__":
    unittest.main()
