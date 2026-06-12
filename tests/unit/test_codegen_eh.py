import unittest
import os
import re
import tempfile
import textwrap
import subprocess

import llvmlite.binding as llvm
import llvmlite.ir as ll

from cyc.codegen.llvm_gen import LLVMCodeGen
from cyc.compiler import compile_file
from cyc.eh_abi import (
    EH_BEGIN_CATCH_SYMBOL,
    EH_CAUGHT_EXCEPTION_MESSAGE_LEN_SYMBOL,
    EH_CAUGHT_EXCEPTION_MESSAGE_PTR_SYMBOL,
    EH_CAUGHT_EXCEPTION_PAYLOAD_SYMBOL,
    EH_CAUGHT_EXCEPTION_TYPE_ID_SYMBOL,
    EH_END_CATCH_SYMBOL,
    EH_RETHROW_SYMBOL,
    EH_THROW_SYMBOL,
)
from cyc.grounding.grounding_space import support_sources
from cyc.support import emit_object, link_exe, link_support_into_module
from cyc.hir.nodes import HirPrimitiveType, HirUrefType, PrimitiveKind
from cyc.mir.eh import (
    DEFAULT_EH_PERSONALITY,
    MirBeginCatchInstr,
    MirCatchDispatchTerminator,
    MirCaughtExceptionField,
    MirCaughtExceptionFieldInstr,
    MirCatchClause,
    MirEndCatchInstr,
    MirInvokeTerminator,
    MirLandingPad,
    MirResumeTerminator,
    MirThrowTerminator,
    build_catch_landing_sequence,
    build_try_catch_layout,
)
from cyc.mir.exception_abi import ExceptionLoweringMode
from cyc.mir.ir import MirFunction, MirInstr, MirModule, MirOperand, MirVar, Opcode


def ir_function(ir: str, name: str) -> str:
    start = ir.index("define ")
    while True:
        define_start = ir.index("define ", start)
        line_end = ir.index("\n", define_start)
        header = ir[define_start:line_end]
        if f'@"{name}"' in header or f"@{name}" in header:
            next_define = ir.find("\ndefine ", line_end)
            if next_define == -1:
                return ir[define_start:]
            return ir[define_start:next_define]
        start = line_end + 1


class CodegenEHTests(unittest.TestCase):
    def test_minimal_invoke_landingpad_resume_ir_verifies(self):
        may_throw = MirFunction(name="may_throw", return_type=None)

        caller = MirFunction(
            name="caller",
            return_type=None,
            uses_exception_abi=True,
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
            personality=DEFAULT_EH_PERSONALITY,
        )
        entry = caller.new_block("entry")
        normal = caller.new_block("normal")
        landing = caller.new_block("landing")
        lp = MirVar(name="%lp")
        caller.landing_blocks[landing.label] = MirLandingPad(
            label=landing.label,
            result=lp,
            cleanup=True,
        )
        entry.terminator = MirInvokeTerminator(
            callee=MirOperand(kind="const", value="may_throw"),
            args=(),
            normal_label=normal.label,
            unwind_label=landing.label,
        )
        normal.terminator = MirInstr(opcode=Opcode.RET_VOID)
        landing.terminator = MirResumeTerminator(landing_pad=lp)

        module = MirModule(name="eh_codegen", functions=[may_throw, caller])
        ir = LLVMCodeGen("eh_codegen").generate_ir(module)

        self.assertIn('invoke void @"may_throw"', ir)
        self.assertIn('landingpad {i8*, i32} cleanup', ir)
        self.assertIn('resume {i8*, i32}', ir)
        self.assertIn('personality i32 (i32, i32, i64, i8*, i8*)* @"__cy_personality_v0"', ir)

        parsed = llvm.parse_assembly(ir)
        parsed.verify()

    def test_indirect_invoke_function_pointer_ir_verifies(self):
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        callee = MirFunction(name="callee", return_type=int64_type)
        callee_entry = callee.new_block("entry")
        callee_entry.terminator = MirInstr(
            opcode=Opcode.RET,
            lhs=MirOperand(kind="const", value=7, type=int64_type),
        )

        caller = MirFunction(
            name="caller",
            return_type=int64_type,
            uses_exception_abi=True,
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
            personality=DEFAULT_EH_PERSONALITY,
        )
        fn_ptr_type = ll.PointerType(ll.FunctionType(ll.IntType(64), []))
        fn_param = MirVar(name="%fn", type=fn_ptr_type)
        result = MirVar(name="%result", type=int64_type)
        lp = MirVar(name="%lp")
        caller.params.append(fn_param)
        entry = caller.new_block("entry")
        normal = caller.new_block("normal")
        landing = caller.new_block("landing")
        caller.landing_blocks[landing.label] = MirLandingPad(
            label=landing.label,
            result=lp,
            cleanup=True,
        )
        entry.terminator = MirInvokeTerminator(
            callee=MirOperand(kind="var", value=fn_param),
            args=(),
            normal_label=normal.label,
            unwind_label=landing.label,
            dest=result,
            return_type=int64_type,
        )
        normal.terminator = MirInstr(opcode=Opcode.RET, lhs=MirOperand(kind="var", value=result))
        landing.terminator = MirResumeTerminator(landing_pad=lp)

        module = MirModule(name="eh_indirect_codegen", functions=[callee, caller])
        ir = LLVMCodeGen("eh_indirect_codegen").generate_ir(module)

        self.assertIn('define i64 @"caller"(i64 ()* %"fn") personality', ir)
        self.assertIn('invoke i64 %"fn"()', ir)
        llvm.parse_assembly(ir).verify()

    def test_landingpad_catch_clause_emits_typeinfo_symbol(self):
        may_throw = MirFunction(name="may_throw", return_type=None)
        caller = MirFunction(
            name="caller",
            return_type=None,
            uses_exception_abi=True,
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
            personality=DEFAULT_EH_PERSONALITY,
        )
        entry = caller.new_block("entry")
        normal = caller.new_block("normal")
        landing = caller.new_block("landing")
        lp = MirVar(name="%lp")
        caller.landing_blocks[landing.label] = MirLandingPad(
            label=landing.label,
            result=lp,
            cleanup=False,
            catches=[MirCatchClause(type_name="ValueError", type_id=None, target_label="catch_value")],
        )
        entry.terminator = MirInvokeTerminator(
            callee=MirOperand(kind="const", value="may_throw"),
            args=(),
            normal_label=normal.label,
            unwind_label=landing.label,
        )
        normal.terminator = MirInstr(opcode=Opcode.RET_VOID)
        landing.terminator = MirResumeTerminator(landing_pad=lp)

        ir = LLVMCodeGen("eh_codegen").generate_ir(MirModule(name="eh_codegen", functions=[may_throw, caller]))

        self.assertIn('@"__cy_typeinfo_ValueError" = external global i8', ir)
        self.assertIn('catch i8* @"__cy_typeinfo_ValueError"', ir)
        llvm.parse_assembly(ir).verify()

    def test_throw_terminator_emits_throw_invoke_to_landingpad(self):
        caller = MirFunction(
            name="caller",
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            uses_exception_abi=True,
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
            personality=DEFAULT_EH_PERSONALITY,
        )
        entry = caller.new_block("entry")
        landing = caller.new_block("landing")
        lp = MirVar(name="%lp")
        caller.landing_blocks[landing.label] = MirLandingPad(
            label=landing.label,
            result=lp,
            cleanup=False,
            catches=[MirCatchClause(type_name=None, type_id=None, target_label="catch_all")],
        )
        entry.terminator = MirThrowTerminator(
            exception_object=None,
            unwind_label=landing.label,
        )
        landing.terminator = MirInstr(opcode=Opcode.RET, lhs=MirOperand(kind="const", value=42))

        ir = LLVMCodeGen("eh_throw_term").generate_ir(MirModule(name="eh_throw_term", functions=[caller]))

        self.assertIn(f'invoke void @"{EH_THROW_SYMBOL}"', ir)
        self.assertIn('landingpad {i8*, i32}', ir)
        llvm.parse_assembly(ir).verify()

    def test_explicit_state_mir_does_not_add_personality(self):
        main = MirFunction(
            name="main",
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            uses_exception_abi=False,
            exception_lowering_mode=ExceptionLoweringMode.EXPLICIT_STATE,
        )
        entry = main.new_block("entry")
        entry.terminator = MirInstr(
            opcode=Opcode.RET,
            lhs=MirOperand(kind="const", value=0),
        )

        ir = LLVMCodeGen("case").generate_ir(MirModule(name="case", functions=[main]))
        self.assertIn('define i64 @"main"', ir)
        self.assertNotIn(" personality ", ir)

    def test_no_try_compile_path_uses_zero_cost_function_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def leaf() -> int64:
                        return 1

                    def main() -> int64:
                        return leaf()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        self.assertIn('define i64 @"leaf"()', ir)
        self.assertNotIn('__cy_exc_state', ir)
        self.assertNotIn("call_exc_flag", ir)

    def test_module_overload_functions_keep_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    @overload
                    def pick(x: int64) -> int64:
                        return x + 1

                    @overload
                    def pick(x: bool) -> int64:
                        return 10

                    def main() -> int64:
                        return pick(41)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        pick_int_ir = ir_function(ir, "pick__ov1")
        pick_bool_ir = ir_function(ir, "pick__ov2")
        main_ir = ir_function(ir, "main")
        self.assertIn('define i64 @"pick__ov1"(i64 %"x")', pick_int_ir)
        self.assertIn('define i64 @"pick__ov2"(i1 %"x")', pick_bool_ir)
        self.assertNotIn("__cy_exc_state", pick_int_ir)
        self.assertNotIn("__cy_exc_state", pick_bool_ir)
        self.assertNotIn("call_exc_flag", pick_int_ir)
        self.assertNotIn("call_exc_flag", pick_bool_ir)
        self.assertIn('invoke i64 @"pick__ov1"(i64 41)', main_ir)

    def test_plain_field_class_methods_use_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = value

                        def get(self) -> int64:
                            return self.value

                    def main() -> int64:
                        box = Box(41)
                        return box.get() + 1
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        ctor_ir = ir_function(ir, "Box____init__")
        get_ir = ir_function(ir, "Box__get")
        main_ir = ir_function(ir, "main")
        self.assertIn('define void @"Box____init__"({i64}* %"self", i64 %"value")', ctor_ir)
        self.assertIn('define i64 @"Box__get"({i64}* %"self")', get_ir)
        self.assertNotIn("__cy_exc_state", ctor_ir)
        self.assertNotIn("__cy_exc_state", get_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertIn('invoke void @"Box____init__"({i64}* %"box_addr", i64 41)', main_ir)
        self.assertIn('invoke i64 @"Box__get"({i64}* %"box_addr")', main_ir)

    def test_constructor_call_to_container_leaf_helper_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def normalize(value: int64) -> int64:
                        values: list[int64] = [value]
                        return value + len(values)

                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = normalize(value)

                    def make() -> int64:
                        box = Box(41)
                        return box.value

                    def main() -> int64:
                        return make()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        normalize_ir = ir_function(ir, "normalize")
        ctor_ir = ir_function(ir, "Box____init__")
        make_ir = ir_function(ir, "make")
        self.assertIn('define i64 @"normalize"(i64 %"value")', normalize_ir)
        self.assertIn('define void @"Box____init__"({i64}* %"self", i64 %"value")', ctor_ir)
        self.assertIn('define i64 @"make"()', make_ir)
        self.assertNotIn("__cy_exc_state", normalize_ir)
        self.assertNotIn("__cy_exc_state", ctor_ir)
        self.assertNotIn("__cy_exc_state", make_ir)
        self.assertNotIn("call_exc_flag", normalize_ir)
        self.assertNotIn("call_exc_flag", ctor_ir)
        self.assertNotIn("call_exc_flag", make_ir)
        self.assertIn('call void @"Box____init__"', make_ir)
        self.assertNotIn('define i64 @"make"() personality', make_ir)

    def test_container_leaf_helper_calling_clean_helper_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def inc(value: int64) -> int64:
                        return value + 1

                    def normalize(value: int64) -> int64:
                        values: list[int64] = [value]
                        return inc(value) + len(values)

                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = normalize(value)

                    def make() -> int64:
                        box = Box(41)
                        return box.value

                    def main() -> int64:
                        return make()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        inc_ir = ir_function(ir, "inc")
        normalize_ir = ir_function(ir, "normalize")
        ctor_ir = ir_function(ir, "Box____init__")
        make_ir = ir_function(ir, "make")
        self.assertIn('define i64 @"inc"(i64 %"value")', inc_ir)
        self.assertIn('define i64 @"normalize"(i64 %"value")', normalize_ir)
        self.assertIn('define void @"Box____init__"({i64}* %"self", i64 %"value")', ctor_ir)
        self.assertIn('define i64 @"make"()', make_ir)
        self.assertIn('call i64 @"inc"', normalize_ir)
        self.assertNotIn("__cy_exc_state", inc_ir)
        self.assertNotIn("__cy_exc_state", normalize_ir)
        self.assertNotIn("__cy_exc_state", ctor_ir)
        self.assertNotIn("__cy_exc_state", make_ir)
        self.assertNotIn("call_exc_flag", normalize_ir)
        self.assertNotIn("call_exc_flag", ctor_ir)
        self.assertNotIn("call_exc_flag", make_ir)

    def test_constructor_call_to_container_helper_that_raises_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def normalize(value: int64) -> int64:
                        values: list[int64] = [value]
                        raise ValueError
                        return len(values)

                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = normalize(value)

                    def make() -> int64:
                        box = Box(41)
                        return box.value

                    def main() -> int64:
                        return make()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        normalize_ir = ir_function(ir, "normalize")
        ctor_ir = ir_function(ir, "Box____init__")
        make_ir = ir_function(ir, "make")
        self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', normalize_ir)
        self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', ctor_ir)
        self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', make_ir)
        self.assertIn('call i64 @"normalize"', ctor_ir)
        self.assertIn('call void @"Box____init__"', make_ir)
        self.assertIn("call_exc_flag", ctor_ir)
        self.assertIn("call_exc_flag", make_ir)

    def test_container_helper_calling_throwing_helper_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(value: int64) -> int64:
                        raise ValueError
                        return value

                    def normalize(value: int64) -> int64:
                        values: list[int64] = [value]
                        return fail(value) + len(values)

                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = normalize(value)

                    def make() -> int64:
                        box = Box(41)
                        return box.value

                    def main() -> int64:
                        return make()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        fail_ir = ir_function(ir, "fail")
        normalize_ir = ir_function(ir, "normalize")
        ctor_ir = ir_function(ir, "Box____init__")
        make_ir = ir_function(ir, "make")
        self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', fail_ir)
        self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', normalize_ir)
        self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', ctor_ir)
        self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', make_ir)
        self.assertIn('call i64 @"fail"', normalize_ir)
        self.assertIn("call_exc_flag", normalize_ir)
        self.assertIn("call_exc_flag", ctor_ir)
        self.assertIn("call_exc_flag", make_ir)

    def test_primitive_variant_local_allows_zero_cost_try(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def main() -> int64:
                        item: variant[int64, bool] = 41
                        try:
                            raise ValueError
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        main_ir = ir_function(ir, "main")
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"cy_throw"', main_ir)
        self.assertNotIn("__cy_exc_state", main_ir)
        self.assertNotIn("entry_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)

    def test_primitive_union_local_allows_zero_cost_try(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def main() -> int64:
                        item: int64 | bool = 41
                        try:
                            raise ValueError
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        main_ir = ir_function(ir, "main")
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"cy_throw"', main_ir)
        self.assertNotIn("__cy_exc_state", main_ir)
        self.assertNotIn("entry_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)

    def test_primitive_tuple_local_allows_zero_cost_try(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def main() -> int64:
                        item: tuple[int64, bool] = (41, True)
                        try:
                            raise ValueError
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        main_ir = ir_function(ir, "main")
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"cy_throw"', main_ir)
        self.assertNotIn("__cy_exc_state", main_ir)
        self.assertNotIn("entry_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)

    def test_plain_class_value_local_allows_zero_cost_try(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = value

                    def main() -> int64:
                        item: Box = Box(41)
                        try:
                            raise ValueError
                        except ValueError:
                            return item.value + 1
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        main_ir = ir_function(ir, "main")
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"Box____init__"({i64}* %"item_addr", i64 41)', main_ir)
        self.assertIn('invoke void @"cy_throw"', main_ir)
        self.assertNotIn("__cy_exc_state", main_ir)
        self.assertNotIn("entry_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)

    def test_try_function_does_not_disable_zero_cost_for_independent_leaf_function(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def leaf() -> int64:
                        return 1

                    def handled() -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return 2
                        return 3

                    def main() -> int64:
                        return leaf()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        self.assertIn('define i64 @"leaf"()', ir)
        self.assertIn('define i64 @"handled"() personality', ir)
        leaf_ir = ir[ir.index('define i64 @"leaf"()'):ir.index('define i64 @"handled"')]
        self.assertNotIn("__cy_exc_state", leaf_ir)
        handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
        self.assertIn('call void @"cy_end_catch"()', handled_ir)
        self.assertNotIn("__cy_exc_state", handled_ir)

    def test_main_local_try_without_module_lifecycle_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def main() -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return 42
                        return 1
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            start = ir.index('define i64 @"main"()')
            end = ir.find("\ndefine ", start + 1)
            if end == -1:
                end = len(ir)
            main_ir = ir[start:end]
            self.assertIn('define i64 @"main"() personality', main_ir)
            self.assertIn('invoke void @"cy_throw"', main_ir)
            self.assertIn('call void @"cy_end_catch"()', main_ir)
            self.assertNotIn("__cy_exc_state", main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_main_local_try_with_primitive_module_global_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    value: int64 = 1

                    def main() -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return 42
                        return 1
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        start = ir.index('define i64 @"main"()')
        end = ir.find("\ndefine ", start + 1)
        if end == -1:
            end = len(ir)
        main_ir = ir[start:end]
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"cy_throw"', main_ir)
        self.assertIn('call void @"cy_end_catch"()', main_ir)
        self.assertIn('invoke void @"__cy_module_init"()', main_ir)
        self.assertIn('invoke void @"__cy_module_fini"()', main_ir)
        self.assertNotIn('call void @"__cy_module_init"()', main_ir)
        self.assertNotIn('call void @"__cy_module_fini"()', main_ir)
        self.assertNotIn("__cy_exc_state", main_ir)

    def test_main_local_try_with_destructible_class_module_global_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Box:
                        value: int64

                        def __init__(self):
                            self.value = 1

                        def __del__(self):
                            pass

                    box: Box = Box()

                    def main() -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return 42
                        return 1
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        start = ir.index('define i64 @"main"()')
        end = ir.find("\ndefine ", start + 1)
        if end == -1:
            end = len(ir)
        main_ir = ir[start:end]
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"__cy_module_init"()', main_ir)
        self.assertIn('invoke void @"__cy_module_fini"()', main_ir)
        self.assertIn('invoke void @"cy_throw"', main_ir)
        self.assertIn('call void @"cy_end_catch"()', main_ir)
        self.assertNotIn("__cy_exc_state", main_ir)
        self.assertNotIn("entry_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)

        init_ir = ir_function(ir, "__cy_module_init")
        self.assertIn('define void @"__cy_module_init"() personality', init_ir)
        self.assertIn('invoke void @"Box____init__"', init_ir)
        self.assertIn("module_global_ctor_cleanup_landing", init_ir)
        self.assertIn("resume {i8*, i32}", init_ir)
        self.assertNotIn("__cy_exc_state", init_ir)
        self.assertNotIn("entry_exc_state", init_ir)
        self.assertNotIn("call_exc_flag", init_ir)

        fini_ir = ir_function(ir, "__cy_module_fini")
        self.assertIn('define void @"__cy_module_fini"()', fini_ir)
        self.assertIn('call void @"Box____del__"', fini_ir)
        self.assertNotIn("__cy_exc_state", fini_ir)
        self.assertNotIn("entry_exc_state", fini_ir)

    def test_main_local_try_with_plain_class_module_global_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Box:
                        def __init__(self):
                            pass

                    box: Box = Box()

                    def main() -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return 42
                        return 1
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        start = ir.index('define i64 @"main"()')
        end = ir.find("\ndefine ", start + 1)
        if end == -1:
            end = len(ir)
        main_ir = ir[start:end]
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"__cy_module_init"()', main_ir)
        self.assertIn('invoke void @"cy_throw"', main_ir)
        self.assertIn('call void @"cy_end_catch"()', main_ir)
        self.assertNotIn("__cy_exc_state", main_ir)

        init_start = ir.index('define void @"__cy_module_init"()')
        init_end = ir.find("\ndefine ", init_start + 1)
        if init_end == -1:
            init_end = len(ir)
        init_ir = ir[init_start:init_end]
        self.assertNotIn("entry_exc_state", init_ir)
        self.assertNotIn("__cy_exc_state", init_ir)
        self.assertRegex(init_ir, r'invoke void @"Box____init__"\([^,\n]+\)')
        self.assertIn("module_global_ctor_cleanup_landing", init_ir)
        self.assertIn("resume {i8*, i32}", init_ir)
        self.assertNotRegex(init_ir, r'invoke void @"Box____init__"\([^)\n]*,')

    def test_main_local_try_with_container_leaf_constructor_arg_module_global_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def seed() -> int64:
                        values: list[int64] = [41]
                        return len(values)

                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = value

                    box: Box = Box(seed())

                    def main() -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        main_ir = ir_function(ir, "main")
        init_ir = ir_function(ir, "__cy_module_init")
        self.assertIn('define i64 @"main"()', main_ir)
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('call i64 @"seed"()', init_ir)
        self.assertIn('invoke void @"Box____init__"({i64}* @"case__box"', init_ir)
        self.assertIn('module_global_ctor_cleanup_landing:', init_ir)
        self.assertIn('resume {i8*, i32}', init_ir)
        self.assertIn('define void @"__cy_module_init"() personality', init_ir)
        self.assertNotIn('%"entry_exc_state" = alloca {i64, {i64, {i8*, i64}, i8*}}', init_ir)
        self.assertNotIn("__cy_exc_state", init_ir)
        self.assertNotIn("call_exc_flag", init_ir)

    def test_main_local_try_with_clean_function_module_global_initializer_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def seed() -> int64:
                        return 41

                    value: int64 = seed()

                    def main() -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return value + 1
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        main_ir = ir_function(ir, "main")
        init_ir = ir_function(ir, "__cy_module_init")
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"__cy_module_init"()', main_ir)
        self.assertNotIn("__cy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertIn('define void @"__cy_module_init"()', init_ir)
        self.assertIn('call i64 @"seed"()', init_ir)
        self.assertNotIn("__cy_exc_state", init_ir)
        self.assertNotIn("call_exc_flag", init_ir)

    def test_main_local_try_with_class_global_before_call_initializer_uses_zero_cost_cleanup(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Box:
                        def __init__(self):
                            pass

                        def __del__(self):
                            pass

                    def fail() -> int64:
                        raise RuntimeError
                        return 0

                    box: Box = Box()
                    value: int64 = fail()

                    def main() -> int64:
                        try:
                            return value
                        except RuntimeError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            main_ir = ir_function(ir, "main")
            init_ir = ir_function(ir, "__cy_module_init")
            fail_invoke = re.search(
                r'invoke i64 @"fail"\(\)[\s\S]*?unwind label %"([^"]+)"',
                init_ir,
            )
            self.assertIsNotNone(fail_invoke)
            cleanup_label = fail_invoke.group(1)
            cleanup_start = init_ir.index(f"{cleanup_label}:")
            cleanup_end = init_ir.index("\ninvoke_normal", cleanup_start)
            cleanup_ir = init_ir[cleanup_start:cleanup_end]
            self.assertIn('define i64 @"main"() personality', main_ir)
            self.assertIn('invoke void @"__cy_module_init"()', main_ir)
            self.assertNotIn("__cy_exc_state", main_ir)
            self.assertIn('define void @"__cy_module_init"() personality', init_ir)
            self.assertIn('invoke void @"Box____init__"', init_ir)
            self.assertIn('invoke i64 @"fail"()', init_ir)
            self.assertIn('call void @"Box____del__"', cleanup_ir)
            self.assertIn("resume {i8*, i32}", cleanup_ir)
            self.assertNotIn("__cy_exc_state", init_ir)
            self.assertNotIn("call_exc_flag", init_ir)
            llvm.parse_assembly(ir).verify()

    def test_main_local_try_with_class_global_constructor_arg_exception_rolls_back_prior_global(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class First:
                        def __init__(self):
                            pass

                        def __del__(self):
                            pass

                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = value

                    def fail() -> int64:
                        raise RuntimeError
                        return 0

                    first: First = First()
                    box: Box = Box(fail())

                    def main() -> int64:
                        try:
                            return box.value
                        except RuntimeError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            main_ir = ir_function(ir, "main")
            init_ir = ir_function(ir, "__cy_module_init")
            fail_invoke = re.search(
                r'invoke i64 @"fail"\(\)[\s\S]*?unwind label %"([^"]+)"',
                init_ir,
            )
            self.assertIsNotNone(fail_invoke)
            cleanup_label = fail_invoke.group(1)
            cleanup_start = init_ir.index(f"{cleanup_label}:")
            cleanup_end = init_ir.index("\ninvoke_normal", cleanup_start)
            cleanup_ir = init_ir[cleanup_start:cleanup_end]
            self.assertIn('define i64 @"main"() personality', main_ir)
            self.assertIn('invoke void @"__cy_module_init"()', main_ir)
            self.assertIn('define void @"__cy_module_init"() personality', init_ir)
            self.assertIn('invoke void @"First____init__"', init_ir)
            self.assertIn('invoke i64 @"fail"()', init_ir)
            self.assertIn('call void @"First____del__"', cleanup_ir)
            self.assertIn("resume {i8*, i32}", cleanup_ir)
            self.assertNotIn("__cy_exc_state", init_ir)
            self.assertNotIn("call_exc_flag", init_ir)
            llvm.parse_assembly(ir).verify()

    def test_main_local_try_with_clean_class_global_assign_initializer_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = value

                        def __assign__(self, other: cref[Box]):
                            self.value = other.value + 10

                    a: Box = Box(1)
                    b: Box = a

                    def main() -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return b.value
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            main_ir = ir_function(ir, "main")
            init_ir = ir_function(ir, "__cy_module_init")
            self.assertIn('define i64 @"main"() personality', main_ir)
            self.assertIn('invoke void @"__cy_module_init"()', main_ir)
            self.assertNotIn("__cy_exc_state", main_ir)
            self.assertNotIn("call_exc_flag", main_ir)
            self.assertIn('define void @"__cy_module_init"() personality', init_ir)
            self.assertIn('invoke void @"Box____init__"', init_ir)
            self.assertIn('invoke void @"Box____assign__"', init_ir)
            self.assertNotIn("__cy_exc_state", init_ir)
            self.assertNotIn("call_exc_flag", init_ir)
            llvm.parse_assembly(ir).verify()

    def test_main_local_try_with_class_global_assign_arg_exception_rolls_back_prior_global(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class First:
                        def __init__(self):
                            pass

                        def __del__(self):
                            pass

                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = value

                        def __assign__(self, other: cref[Box]):
                            self.value = other.value + fail()

                        def __del__(self):
                            pass

                    def fail() -> int64:
                        raise RuntimeError
                        return 0

                    first: First = First()
                    a: Box = Box(1)
                    b: Box = a

                    def main() -> int64:
                        try:
                            return b.value
                        except RuntimeError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            main_ir = ir_function(ir, "main")
            init_ir = ir_function(ir, "__cy_module_init")
            assign_invoke = re.search(
                r'invoke void @"Box____assign__"[\s\S]*?unwind label %"([^"]+)"',
                init_ir,
            )
            self.assertIsNotNone(assign_invoke)
            cleanup_label = assign_invoke.group(1)
            cleanup_start = init_ir.index(f"{cleanup_label}:")
            cleanup_end = init_ir.index("\ninvoke_normal", cleanup_start)
            cleanup_ir = init_ir[cleanup_start:cleanup_end]
            self.assertIn('define i64 @"main"() personality', main_ir)
            self.assertIn('invoke void @"__cy_module_init"()', main_ir)
            self.assertIn('define void @"__cy_module_init"() personality', init_ir)
            self.assertIn('invoke void @"First____init__"', init_ir)
            self.assertIn('invoke void @"Box____assign__"', init_ir)
            self.assertIn('call void @"First____del__"', cleanup_ir)
            self.assertIn('call void @"Box____del__"({i64}* @"case__a")', cleanup_ir)
            self.assertNotIn('call void @"Box____del__"({i64}* @"case__b")', cleanup_ir)
            self.assertIn("resume {i8*, i32}", cleanup_ir)
            self.assertNotIn("__cy_exc_state", init_ir)
            self.assertNotIn("call_exc_flag", init_ir)
            llvm.parse_assembly(ir).verify()

    def test_main_local_try_with_container_leaf_class_global_assign_initializer_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def normalize(value: int64) -> int64:
                        values: list[int64] = [value]
                        return len(values)

                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = value

                        def __assign__(self, other: cref[Box]):
                            self.value = other.value + normalize(41)

                    a: Box = Box(1)
                    b: Box = a

                    def main() -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return b.value
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            main_ir = ir_function(ir, "main")
            init_ir = ir_function(ir, "__cy_module_init")
            assign_ir = ir_function(ir, "Box____assign__")
            self.assertIn('define i64 @"main"()', main_ir)
            self.assertIn('define i64 @"main"() personality', main_ir)
            self.assertIn('invoke void @"Box____assign__"', init_ir)
            self.assertRegex(
                init_ir,
                r'invoke void @"Box____assign__"\([^\n]+\)\n\s+to label %"invoke_normal_\d+" unwind label %"module_global_.*cleanup_landing',
            )
            self.assertIn("resume {i8*, i32}", init_ir)
            self.assertNotIn('%"entry_exc_state" = alloca {i64, {i64, {i8*, i64}, i8*}}', init_ir)
            self.assertNotIn("call_exc_flag", init_ir)
            self.assertIn('define void @"Box____assign__"({i64}* %"self", {i64}* %"other")', assign_ir)
            self.assertNotIn("__cy_exc_state", assign_ir)
            self.assertIn('define void @"__cy_module_init"() personality', init_ir)

    def test_try_function_with_runtime_callable_param_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def apply(f: callable[[int64], int64]) -> int64:
                        try:
                            return f(1)
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        start = ir.index('define i64 @"apply"')
        end = ir.find("\ndefine ", start + 1)
        if end == -1:
            end = len(ir)
        apply_ir = ir[start:end]
        self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', apply_ir)
        self.assertIn('call i64 %"callable_code"', apply_ir)
        self.assertIn('call_exc_flag', apply_ir)
        self.assertNotIn('define i64 @"apply"({i64 (i8*, i64, {i64, {i64, {i8*, i64}, i8*}}*)*, i8*} %"f") personality', apply_ir)

    def test_try_function_with_vref_param_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @const
                        def fail(self) -> int64:
                            return 1

                    def dyn(x: vref[Base]) -> int64:
                        try:
                            return x.fail()
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        start = ir.index('define i64 @"dyn"')
        end = ir.find("\ndefine ", start + 1)
        if end == -1:
            end = len(ir)
        dyn_ir = ir[start:end]
        self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertIn('call i64 %"vref_fn"', dyn_ir)
        self.assertIn('call_exc_flag', dyn_ir)
        self.assertNotIn('define i64 @"dyn"({i8*, {i8**, i64, i64}*} %"x") personality', dyn_ir)

    def test_try_function_with_ref_vref_param_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        def fail(self) -> int64:
                            return 1

                    def dyn_slot(x: ref[vref[Base]]) -> int64:
                        try:
                            return x().fail()
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        start = ir.index('define i64 @"dyn_slot"')
        end = ir.find("\ndefine ", start + 1)
        if end == -1:
            end = len(ir)
        dyn_ir = ir[start:end]
        self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertIn('call i64 %"vref_fn"', dyn_ir)
        self.assertIn('call_exc_flag', dyn_ir)
        self.assertNotIn('define i64 @"dyn_slot"({i8*, {i8**, i64, i64}*}* %"x") personality', dyn_ir)

    def test_try_function_with_nested_ref_vref_param_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        def fail(self) -> int64:
                            return 1

                    def dyn_slot(x: ref[tuple[vref[Base]]]) -> int64:
                        try:
                            return x()[0].fail()
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        start = ir.index('define i64 @"dyn_slot"')
        end = ir.find("\ndefine ", start + 1)
        if end == -1:
            end = len(ir)
        dyn_ir = ir[start:end]
        self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertIn('call i64 %"vref_fn"', dyn_ir)
        self.assertIn('call_exc_flag', dyn_ir)
        self.assertNotIn('personality i32 (i32, i32, i64, i8*, i8*)* @"__cy_personality_v0"', dyn_ir)

    def test_try_function_with_nested_cref_vref_param_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        def fail(self) -> int64:
                            return 1

                    def dyn_slot(x: cref[tuple[vref[Base]]]) -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertIn('%"exc_state_flag"', dyn_ir)
        self.assertIn('try_check:', dyn_ir)
        self.assertNotIn('personality i32 (i32, i32, i64, i8*, i8*)* @"__cy_personality_v0"', dyn_ir)

    def test_try_function_with_owned_runtime_containers_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        cases = {
            "list_case": """
                def list_case() -> int64:
                    values: list[int64] = [1, 2]
                    try:
                        raise ValueError
                    except ValueError:
                        return len(values)
                    return 0
            """,
            "dict_case": """
                def dict_case() -> int64:
                    values: dict[int64, int64] = {1: 2}
                    try:
                        raise ValueError
                    except ValueError:
                        return len(values)
                    return 0
            """,
            "set_case": """
                def set_case() -> int64:
                    values: set[int64] = {1, 2}
                    try:
                        raise ValueError
                    except ValueError:
                        return len(values)
                    return 0
            """,
        }

        for name, source in cases.items():
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmpdir:
                path = os.path.join(tmpdir, "case.cy")
                with open(path, "w") as f:
                    f.write(textwrap.dedent(source).lstrip())

                ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            func_ir = ir_function(ir, name)
            self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', func_ir)
            self.assertIn('%"exc_state_flag"', func_ir)
            self.assertNotIn('personality i32 (i32, i32, i64, i8*, i8*)* @"__cy_personality_v0"', func_ir)

    def test_try_function_with_ref_to_destructible_class_uses_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = value

                        def __del__(self):
                            pass

                        def get(self) -> int64:
                            return self.value

                    def read(x: ref[Box]) -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        start = ir.index('define i64 @"read"')
        end = ir.find("\ndefine ", start + 1)
        if end == -1:
            end = len(ir)
        read_ir = ir[start:end]
        self.assertIn('define i64 @"read"({i64}* %"x") personality', read_ir)
        self.assertIn('invoke void @"cy_throw"', read_ir)
        self.assertNotIn("__cy_exc_state", read_ir)
        self.assertNotIn("call_exc_flag", read_ir)

    def test_try_function_with_cref_to_destructible_class_uses_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = value

                        def __del__(self):
                            pass

                        @const
                        def get(self) -> int64:
                            return self.value

                    def read(x: cref[Box]) -> int64:
                        try:
                            return x.get()
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        read_ir = ir_function(ir, "read")
        self.assertIn('define i64 @"read"({i64}* %"x") personality', read_ir)
        self.assertIn('invoke i64 @"Box__get"', read_ir)
        self.assertNotIn("__cy_exc_state", read_ir)
        self.assertNotIn("call_exc_flag", read_ir)
        get_ir = ir_function(ir, "Box__get")
        self.assertIn('define i64 @"Box__get"({i64}* %"self")', get_ir)
        self.assertNotIn("__cy_exc_state", get_ir)
        self.assertNotIn("call_exc_flag", get_ir)

    def test_try_function_with_staticmethod_call_uses_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Math:
                        @staticmethod
                        def inc(value: int64) -> int64:
                            return value + 1

                    def read(value: int64) -> int64:
                        try:
                            return Math.inc(value)
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        read_ir = ir_function(ir, "read")
        self.assertIn('define i64 @"read"(i64 %"value") personality', read_ir)
        self.assertIn('invoke i64 @"Math__inc"', read_ir)
        self.assertNotIn("__cy_exc_state", read_ir)
        self.assertNotIn("call_exc_flag", read_ir)
        inc_ir = ir_function(ir, "Math__inc")
        self.assertIn('define i64 @"Math__inc"(i64 %"value")', inc_ir)
        self.assertNotIn("__cy_exc_state", inc_ir)
        self.assertNotIn("call_exc_flag", inc_ir)

    def test_try_function_with_inherited_class_staticmethod_uses_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        base: int64

                        def __init__(self):
                            self.base = 1

                    class Child(Base):
                        @staticmethod
                        def inc(value: int64) -> int64:
                            return value + 1

                    def read(value: int64) -> int64:
                        try:
                            return Child.inc(value)
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        read_ir = ir_function(ir, "read")
        self.assertIn('define i64 @"read"(i64 %"value") personality', read_ir)
        self.assertIn('invoke i64 @"Child__inc"', read_ir)
        self.assertNotIn("__cy_exc_state", read_ir)
        self.assertNotIn("call_exc_flag", read_ir)
        inc_ir = ir_function(ir, "Child__inc")
        self.assertIn('define i64 @"Child__inc"(i64 %"value")', inc_ir)
        self.assertNotIn("__cy_exc_state", inc_ir)
        self.assertNotIn("call_exc_flag", inc_ir)

    def test_try_function_with_inherited_class_receiver_method_uses_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        base: int64

                        def __init__(self):
                            self.base = 1

                    class Child(Base):
                        def read(self) -> int64:
                            return self.base + 1

                    def run(child: ref[Child]) -> int64:
                        try:
                            return child.read()
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        run_ir = ir_function(ir, "run")
        self.assertIn('define i64 @"run"({i64}* %"child") personality', run_ir)
        self.assertIn('invoke i64 @"Child__read"', run_ir)
        self.assertNotIn("__cy_exc_state", run_ir)
        self.assertNotIn("call_exc_flag", run_ir)
        read_ir = ir_function(ir, "Child__read")
        self.assertIn('define i64 @"Child__read"({i64}* %"self")', read_ir)
        self.assertNotIn("__cy_exc_state", read_ir)
        self.assertNotIn("call_exc_flag", read_ir)

    def test_try_function_with_protocol_impl_staticmethod_uses_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    protocol Sized:
                        def size(self) -> int64

                    class Box(Sized):
                        def __init__(self):
                            pass

                        def size(self) -> int64:
                            return 1

                        @staticmethod
                        def inc(value: int64) -> int64:
                            return value + 1

                    def read(value: int64) -> int64:
                        try:
                            return Box.inc(value)
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        read_ir = ir_function(ir, "read")
        self.assertIn('define i64 @"read"(i64 %"value") personality', read_ir)
        self.assertIn('invoke i64 @"Box__inc"', read_ir)
        self.assertNotIn("__cy_exc_state", read_ir)
        self.assertNotIn("call_exc_flag", read_ir)
        inc_ir = ir_function(ir, "Box__inc")
        self.assertIn('define i64 @"Box__inc"(i64 %"value")', inc_ir)
        self.assertNotIn("__cy_exc_state", inc_ir)
        self.assertNotIn("call_exc_flag", inc_ir)

    def test_try_function_with_protocol_impl_receiver_method_uses_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    protocol Sized:
                        def size(self) -> int64

                    class Box(Sized):
                        def __init__(self):
                            pass

                        def size(self) -> int64:
                            return 1

                    def run(box: ref[Box]) -> int64:
                        try:
                            return box.size()
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        run_ir = ir_function(ir, "run")
        self.assertIn('define i64 @"run"({i64}* %"box") personality', run_ir)
        self.assertIn('invoke i64 @"Box__size"', run_ir)
        self.assertNotIn("__cy_exc_state", run_ir)
        self.assertNotIn("call_exc_flag", run_ir)
        size_ir = ir_function(ir, "Box__size")
        self.assertIn('define i64 @"Box__size"({i64}* %"self")', size_ir)
        self.assertNotIn("__cy_exc_state", size_ir)
        self.assertNotIn("call_exc_flag", size_ir)

    def test_try_function_with_class_method_on_vref_field_class_uses_zero_cost_when_field_unused(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    protocol Runner:
                        def run(self) -> int64

                    class Impl(Runner):
                        def run(self) -> int64:
                            return 1

                    class Box:
                        item: vref[Runner]

                        def read(self) -> int64:
                            return 1

                    def drive(box: ref[Box]) -> int64:
                        try:
                            return box.read()
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        run_ir = ir_function(ir, "drive")
        read_ir = ir_function(ir, "Box__read")
        self.assertIn('define i64 @"drive"(', run_ir)
        self.assertIn("personality", run_ir)
        self.assertIn('invoke i64 @"Box__read"', run_ir)
        self.assertNotIn("__cy_exc_state", run_ir)
        self.assertNotIn("call_exc_flag", run_ir)
        self.assertIn('define i64 @"Box__read"(', read_ir)
        self.assertNotIn("__cy_exc_state", read_ir)

    def test_try_function_with_vref_field_dynamic_call_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    protocol Runner:
                        def run(self) -> int64

                    class Impl(Runner):
                        def run(self) -> int64:
                            return 1

                    class Box:
                        item: vref[Runner]

                        def read(self) -> int64:
                            return self.item.run()

                    def drive(box: ref[Box]) -> int64:
                        try:
                            return box.read()
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        run_ir = ir_function(ir, "drive")
        read_ir = ir_function(ir, "Box__read")
        self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', read_ir)
        self.assertIn('%"vref_fn"', read_ir)
        self.assertIn("call_exc_flag", read_ir)
        self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', run_ir)
        self.assertIn('call i64 @"Box__read"', run_ir)
        self.assertIn("call_exc_flag", run_ir)

    def test_type_object_for_dynamic_class_uses_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    protocol Runner:
                        def run(self) -> int64

                    class Impl(Runner):
                        def run(self) -> int64:
                            return 1

                    class Box:
                        item: vref[Runner]

                        def __del__(self):
                            pass

                    def same(t: type[Box]) -> int64:
                        try:
                            if t == Box:
                                return 1
                            return 0
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        same_ir = ir_function(ir, "same")
        self.assertIn('define i64 @"same"(i64 %"t") personality', same_ir)
        self.assertNotIn("__cy_exc_state", same_ir)
        self.assertNotIn("call_exc_flag", same_ir)

    def test_const_primitive_local_uses_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def read() -> int64:
                        try:
                            value: const[int64] = 41
                            return value + 1
                        except ValueError:
                            return 0
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        read_ir = ir_function(ir, "read")
        self.assertIn('define i64 @"read"() personality', read_ir)
        self.assertNotIn("__cy_exc_state", read_ir)
        self.assertNotIn("call_exc_flag", read_ir)

    def test_uref_parameter_uses_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def read(x: uref) -> int64:
                        try:
                            if x == None:
                                return 1
                            return 2
                        except ValueError:
                            return 0
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        read_ir = ir_function(ir, "read")
        self.assertIn('define i64 @"read"(i8* %"x") personality', read_ir)
        self.assertNotIn("__cy_exc_state", read_ir)
        self.assertNotIn("call_exc_flag", read_ir)

    def test_slice_parameter_uses_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def read(s: slice) -> int64:
                        try:
                            return 1
                        except ValueError:
                            return 0
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        read_ir = ir_function(ir, "read")
        self.assertIn('define i64 @"read"({i64, i64, i64, i1, i1, i1} %"s") personality', read_ir)
        self.assertNotIn("__cy_exc_state", read_ir)
        self.assertNotIn("call_exc_flag", read_ir)

    def test_array_iterator_local_uses_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def read() -> int64:
                        values: array[int64, 3] = array[int64, 3]([1, 2, 3])
                        it = iter(values)
                        try:
                            raise ValueError("x")
                        except ValueError:
                            return 1
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        read_ir = ir_function(ir, "read")
        self.assertIn('define i64 @"read"() personality', read_ir)
        self.assertNotIn("__cy_exc_state", read_ir)
        self.assertNotIn("call_exc_flag", read_ir)

    def test_tuple_iterator_local_uses_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def read() -> int64:
                        values: tuple[int64, int64] = (1, 2)
                        it = iter(values)
                        try:
                            raise ValueError("x")
                        except ValueError:
                            return 1
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        read_ir = ir_function(ir, "read")
        self.assertIn('define i64 @"read"() personality', read_ir)
        self.assertNotIn("__cy_exc_state", read_ir)
        self.assertNotIn("call_exc_flag", read_ir)

    def test_tuple_iterator_with_callable_value_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def inc(x: int64) -> int64:
                        return x + 1

                    def read() -> int64:
                        funcs: tuple[callable[[int64], int64]] = (inc,)
                        it = iter(funcs)
                        try:
                            raise ValueError("x")
                        except ValueError:
                            return 1
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        read_ir = ir_function(ir, "read")
        self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', read_ir)
        self.assertNotIn("personality", read_ir.split("{", 1)[0])

    def test_try_function_with_overloaded_method_call_uses_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = value

                        @overload
                        def read(self, value: bool) -> int64:
                            return 1

                        @overload
                        def read(self, value: int64) -> int64:
                            return self.value + value

                    def run(box: ref[Box]) -> int64:
                        try:
                            return box.read(41)
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        run_ir = ir_function(ir, "run")
        self.assertIn('define i64 @"run"({i64}* %"box") personality', run_ir)
        self.assertIn('invoke i64 @"Box__read', run_ir)
        self.assertNotIn("__cy_exc_state", run_ir)
        self.assertNotIn("call_exc_flag", run_ir)
        read_functions = [
            line.split('@"', 1)[1].split('"', 1)[0]
            for line in ir.splitlines()
            if line.startswith('define i64 @"Box__read')
        ]
        self.assertEqual(len(read_functions), 2)
        for name in read_functions:
            read_ir = ir_function(ir, name)
            self.assertNotIn("__cy_exc_state", read_ir)
            self.assertNotIn("call_exc_flag", read_ir)

    def test_protocol_declaration_does_not_disable_unrelated_zero_cost_function(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    protocol Runnable:
                        def run(self) -> int64

                    def simple() -> int64:
                        return 1

                    def main() -> int64:
                        return simple()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        simple_ir = ir_function(ir, "simple")
        self.assertIn('define i64 @"simple"()', simple_ir)
        self.assertNotIn("__cy_exc_state", simple_ir)
        self.assertNotIn("entry_exc_state", simple_ir)

    def test_protocol_parameter_still_stays_on_explicit_vref_boundary(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    protocol Runnable:
                        def run(self) -> int64

                    def read(x: Runnable) -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        read_ir = ir_function(ir, "read")
        self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', read_ir)
        self.assertNotIn('define i64 @"read"({i8*, {i8**, i64, i64}*} %"x") personality', read_ir)

    def test_zero_cost_normal_only_try_finally_uses_clean_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def finally_normal_only() -> int64:
                        result: int64 = 1
                        try:
                            result = 2
                        finally:
                            result = result + 40
                        return result

                    def main() -> int64:
                        return finally_normal_only()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            start = ir.index('define i64 @"finally_normal_only"()')
            end = ir.index('define i64 @"main"')
            function_ir = ir[start:end]
            self.assertNotIn("__cy_exc_state", function_ir)
            self.assertNotIn("personality", function_ir)
            self.assertNotIn("landingpad", function_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_normal_only_try_finally_can_call_no_unwind_helper(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def mark() -> int64:
                        global flag
                        flag = flag + 2
                        return 40

                    def finally_normal_call() -> int64:
                        global flag
                        result: int64 = 0
                        try:
                            result = mark()
                        finally:
                            flag = flag + 0
                        return result + flag

                    def main() -> int64:
                        return finally_normal_call()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            function_ir = ir[ir.index('define i64 @"finally_normal_call"()'):ir.index('define i64 @"main"')]
            self.assertIn('call i64 @"mark"', function_ir)
            self.assertNotIn("__cy_exc_state", function_ir)
            self.assertNotIn("call_exc_flag", function_ir)
            self.assertNotIn("personality", function_ir)
            self.assertNotIn("landingpad", function_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_normal_finally_allows_nested_non_unwinding_try_except(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def normal() -> int64:
                        global flag
                        try:
                            try:
                                raise RuntimeError
                            except RuntimeError:
                                flag = flag + 11
                        finally:
                            flag = flag + 31
                        return flag

                    def main() -> int64:
                        return normal()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            function_ir = ir_function(ir, "normal")
            self.assertIn('define i64 @"normal"() personality', function_ir)
            self.assertIn('try_landing:', function_ir)
            self.assertNotIn("__cy_exc_state", function_ir)
            self.assertNotIn("call_exc_flag", function_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_normal_finally_nested_try_except_unwinding_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def normal() -> int64:
                        global flag
                        try:
                            try:
                                raise RuntimeError
                            except ValueError:
                                flag = flag + 11
                        finally:
                            flag = flag + 31
                        return flag

                    def main() -> int64:
                        return normal()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            function_ir = ir_function(ir, "normal")
            self.assertIn('define i64 @"normal"({i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state")', function_ir)
            self.assertIn("__cy_exc_state", function_ir)
            llvm.parse_assembly(ir).verify()

    def test_zero_cost_normal_finally_body_allows_nested_non_unwinding_try_except(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def normal() -> int64:
                        global flag
                        try:
                            flag = flag + 1
                        finally:
                            try:
                                raise RuntimeError
                            except RuntimeError:
                                flag = flag + 41
                        return flag

                    def main() -> int64:
                        return normal()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            function_ir = ir_function(ir, "normal")
            self.assertIn('define i64 @"normal"() personality', function_ir)
            self.assertIn('try_landing:', function_ir)
            self.assertNotIn("__cy_exc_state", function_ir)
            self.assertNotIn("call_exc_flag", function_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_normal_only_try_finally_helper_is_no_unwind_for_outer_finally(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def mark() -> int64:
                        global flag
                        flag = flag + 1
                        return 40

                    def helper() -> int64:
                        global flag
                        result: int64 = 0
                        try:
                            result = mark()
                        finally:
                            flag = flag + 1
                        return result

                    def outer() -> int64:
                        global flag
                        result: int64 = 0
                        try:
                            result = helper()
                        finally:
                            flag = flag + 0
                        return result + flag

                    def main() -> int64:
                        return outer()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            helper_ir = ir[ir.index('define i64 @"helper"()'):ir.index('define i64 @"outer"')]
            outer_ir = ir[ir.index('define i64 @"outer"()'):ir.index('define i64 @"main"')]
            self.assertNotIn("__cy_exc_state", helper_ir)
            self.assertNotIn("personality", helper_ir)
            self.assertNotIn("landingpad", helper_ir)
            self.assertIn('call i64 @"helper"', outer_ir)
            self.assertNotIn("__cy_exc_state", outer_ir)
            self.assertNotIn("call_exc_flag", outer_ir)
            self.assertNotIn("personality", outer_ir)
            self.assertNotIn("landingpad", outer_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_return_through_finally_helper_is_no_unwind_for_outer_finally(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def helper() -> int64:
                        global flag
                        try:
                            return 7
                        finally:
                            flag = 35
                        return 0

                    def outer() -> int64:
                        global flag
                        try:
                            raise RuntimeError
                        finally:
                            flag = helper()
                        return 0

                    def handled() -> int64:
                        try:
                            outer()
                        except RuntimeError:
                            return flag
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            helper_ir = ir_function(ir, "helper")
            outer_ir = ir_function(ir, "outer")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"helper"()', helper_ir)
            self.assertIn('define i64 @"outer"() personality', outer_ir)
            self.assertIn('zero_finally_cleanup:', outer_ir)
            self.assertIn('call i64 @"helper"()', outer_ir)
            self.assertIn('invoke i64 @"outer"()', handled_ir)
            self.assertNotIn("__cy_exc_state", helper_ir)
            self.assertNotIn("__cy_exc_state", outer_ir)
            self.assertNotIn("call_exc_flag", outer_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 7)

    def test_zero_cost_loop_exit_through_finally_helper_is_no_unwind_for_outer_finally(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def helper() -> int64:
                        global flag
                        while True:
                            try:
                                break
                            finally:
                                flag = 31
                        return 11

                    def outer() -> int64:
                        global flag
                        try:
                            raise RuntimeError
                        finally:
                            flag = helper()
                        return 0

                    def handled() -> int64:
                        try:
                            outer()
                        except RuntimeError:
                            return flag
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            helper_ir = ir_function(ir, "helper")
            outer_ir = ir_function(ir, "outer")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"helper"()', helper_ir)
            self.assertIn('define i64 @"outer"() personality', outer_ir)
            self.assertIn('zero_finally_cleanup:', outer_ir)
            self.assertIn('call i64 @"helper"()', outer_ir)
            self.assertIn('invoke i64 @"outer"()', handled_ir)
            self.assertNotIn("__cy_exc_state", helper_ir)
            self.assertNotIn("__cy_exc_state", outer_ir)
            self.assertNotIn("call_exc_flag", outer_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 11)

    def test_zero_cost_continue_through_finally_helper_is_no_unwind_for_outer_finally(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def helper() -> int64:
                        global flag
                        i: int64 = 0
                        while i < 2:
                            try:
                                i = i + 1
                                if i == 1:
                                    continue
                                break
                            finally:
                                flag = flag + 5
                        return flag + 3

                    def outer() -> int64:
                        global flag
                        try:
                            raise RuntimeError
                        finally:
                            flag = helper()
                        return 0

                    def handled() -> int64:
                        try:
                            outer()
                        except RuntimeError:
                            return flag
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            helper_ir = ir_function(ir, "helper")
            outer_ir = ir_function(ir, "outer")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"helper"()', helper_ir)
            self.assertIn('define i64 @"outer"() personality', outer_ir)
            self.assertIn('zero_finally_cleanup:', outer_ir)
            self.assertIn('call i64 @"helper"()', outer_ir)
            self.assertIn('invoke i64 @"outer"()', handled_ir)
            self.assertNotIn("__cy_exc_state", helper_ir)
            self.assertNotIn("__cy_exc_state", outer_ir)
            self.assertNotIn("call_exc_flag", outer_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 13)

    def test_zero_cost_try_except_sees_loop_exit_finally_helper_as_no_unwind(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def helper() -> int64:
                        global flag
                        i: int64 = 0
                        while i < 2:
                            try:
                                i = i + 1
                                if i == 1:
                                    continue
                                break
                            finally:
                                flag = flag + 5
                        return flag

                    def wrapper() -> int64:
                        global flag
                        flag = helper()
                        raise ValueError
                        return 0

                    def handled() -> int64:
                        try:
                            wrapper()
                        except ValueError:
                            return flag
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            helper_ir = ir_function(ir, "helper")
            wrapper_ir = ir_function(ir, "wrapper")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"helper"()', helper_ir)
            self.assertIn('define i64 @"wrapper"()', wrapper_ir)
            self.assertIn('call i64 @"helper"()', wrapper_ir)
            self.assertIn('call void @"__cy_throw_ValueError_0"()', wrapper_ir)
            self.assertIn('invoke i64 @"wrapper"()', handled_ir)
            self.assertNotIn("__cy_exc_state", helper_ir)
            self.assertNotIn("__cy_exc_state", wrapper_ir)
            self.assertNotIn("personality", wrapper_ir)
            self.assertNotIn("call_exc_flag", wrapper_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 10)

    def test_zero_cost_try_finally_cleanup_runs_before_unwind_to_caller(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def inner() -> int64:
                        global flag
                        try:
                            raise ValueError
                        finally:
                            flag = 42
                        return 0

                    def handled() -> int64:
                        try:
                            inner()
                        except ValueError:
                            return flag
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_start = ir.index('define i64 @"inner"()')
            inner_end = ir.index('define i64 @"handled"')
            inner_ir = ir[inner_start:inner_end]
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('invoke void @"cy_throw"', inner_ir)
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('landingpad {i8*, i32} cleanup', inner_ir)
            self.assertIn('resume {i8*, i32}', inner_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            handled_ir = ir[inner_end:ir.index('define i64 @"main"')]
            self.assertIn('invoke i64 @"inner"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_unwind_finally_allows_nested_normal_only_finally(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def inner() -> int64:
                        global flag
                        try:
                            try:
                                flag = flag + 1
                            finally:
                                flag = flag + 10
                            raise ValueError
                        finally:
                            flag = flag + 31
                        return 0

                    def handled() -> int64:
                        try:
                            inner()
                        except ValueError:
                            return flag
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir_function(ir, "inner")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('invoke void @"cy_throw"', inner_ir)
            self.assertIn('resume {i8*, i32}', inner_ir)
            self.assertIn('invoke i64 @"inner"()', handled_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_unwind_finally_allows_nested_non_unwinding_try_except(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def inner() -> int64:
                        global flag
                        try:
                            try:
                                raise RuntimeError
                            except RuntimeError:
                                flag = flag + 11
                            raise ValueError
                        finally:
                            flag = flag + 31
                        return 0

                    def handled() -> int64:
                        try:
                            inner()
                        except ValueError:
                            return flag
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir_function(ir, "inner")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('try_landing:', inner_ir)
            self.assertIn('invoke void @"cy_throw"', inner_ir)
            self.assertIn('resume {i8*, i32}', inner_ir)
            self.assertIn('invoke i64 @"inner"()', handled_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_unwind_finally_nested_try_except_unwinding_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def inner() -> int64:
                        global flag
                        try:
                            try:
                                raise RuntimeError
                            except ValueError:
                                flag = flag + 11
                        finally:
                            flag = flag + 31
                        return 0

                    def main() -> int64:
                        return inner()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir_function(ir, "inner")
            self.assertIn('define i64 @"inner"({i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state")', inner_ir)
            self.assertIn("__cy_exc_state", inner_ir)
            llvm.parse_assembly(ir).verify()

    def test_zero_cost_try_except_sees_unwind_finally_cleanup_thrown_names(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def inner() -> int64:
                        global flag
                        try:
                            raise ValueError
                        finally:
                            flag = 23
                        return 0

                    def wrapper() -> int64:
                        inner()
                        raise RuntimeError
                        return 0

                    def handled() -> int64:
                        try:
                            wrapper()
                        except ValueError:
                            return flag
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir_function(ir, "inner")
            wrapper_ir = ir_function(ir, "wrapper")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('resume {i8*, i32}', inner_ir)
            self.assertIn('define i64 @"wrapper"()', wrapper_ir)
            self.assertIn('call i64 @"inner"()', wrapper_ir)
            self.assertIn('call void @"__cy_throw_RuntimeError_0"()', wrapper_ir)
            self.assertIn('invoke i64 @"wrapper"()', handled_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("__cy_exc_state", wrapper_ir)
            self.assertNotIn("call_exc_flag", wrapper_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 23)

    def test_zero_cost_try_except_thrown_names_use_callee_try_context(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def inner() -> int64:
                        global flag
                        try:
                            raise RuntimeError
                        except RuntimeError:
                            flag = 11
                        raise ValueError
                        return 0

                    def handled() -> int64:
                        try:
                            inner()
                        except ValueError:
                            return flag + 31
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir_function(ir, "inner")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('zero_try_catch_0_RuntimeError', inner_ir)
            self.assertIn('call void @"__cy_throw_ValueError_0"()', inner_ir)
            self.assertIn('invoke i64 @"inner"()', handled_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_try_except_thrown_names_reuse_callee_visiting_context(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def marker() -> int64:
                        global flag
                        flag = flag + 3
                        return flag

                    def inner() -> int64:
                        global flag
                        try:
                            marker()
                            raise RuntimeError
                        except RuntimeError:
                            flag = flag + 5
                        raise ValueError
                        return 0

                    def handled() -> int64:
                        try:
                            inner()
                        except ValueError:
                            return flag + 34
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            marker_ir = ir_function(ir, "marker")
            inner_ir = ir_function(ir, "inner")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"marker"()', marker_ir)
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('@"marker"()', inner_ir)
            self.assertIn('call void @"__cy_throw_ValueError_0"()', inner_ir)
            self.assertIn('invoke i64 @"inner"()', handled_ir)
            self.assertNotIn("__cy_exc_state", marker_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_try_except_nested_try_uncaught_names_use_outer_catches(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def handled() -> int64:
                        global flag
                        try:
                            try:
                                raise RuntimeError
                            except RuntimeError:
                                flag = 5
                            raise ValueError
                        except ValueError:
                            return flag + 37
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('zero_try_catch_0_RuntimeError', handled_ir)
            self.assertIn('zero_try_catch_0_ValueError', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_nested_try_uncaught_name_not_caught_by_outer_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def handled() -> int64:
                        global flag
                        try:
                            try:
                                raise RuntimeError
                            except ValueError:
                                flag = 5
                        except ValueError:
                            return flag + 37
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', handled_ir)
            self.assertNotIn('define i64 @"handled"() personality', handled_ir)
            llvm.parse_assembly(ir).verify()

    def test_zero_cost_try_except_catch_body_nested_try_must_not_unwind(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def handled() -> int64:
                        global flag
                        try:
                            raise ValueError
                        except ValueError:
                            try:
                                raise RuntimeError
                            except RuntimeError:
                                flag = 9
                            return flag + 33
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('zero_try_catch_0_ValueError', handled_ir)
            self.assertIn('zero_try_catch_0_RuntimeError', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_catch_body_nested_try_unwinding_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def handled() -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            try:
                                raise RuntimeError
                            except TypeError:
                                return 1
                            return 2
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', handled_ir)
            self.assertNotIn('define i64 @"handled"() personality', handled_ir)
            llvm.parse_assembly(ir).verify()

    def test_zero_cost_function_support_uses_callee_try_context(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def helper() -> int64:
                        global flag
                        try:
                            raise RuntimeError
                        except RuntimeError:
                            flag = 5
                        return flag + 37

                    def main() -> int64:
                        return helper()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            helper_ir = ir_function(ir, "helper")
            main_ir = ir_function(ir, "main")
            self.assertIn('define i64 @"helper"() personality', helper_ir)
            self.assertIn('zero_try_catch_0_RuntimeError', helper_ir)
            self.assertIn('invoke void @"cy_throw"', helper_ir)
            self.assertIn('invoke i64 @"helper"()', main_ir)
            self.assertNotIn("__cy_exc_state", helper_ir)
            self.assertNotIn("call_exc_flag", helper_ir)
            self.assertNotIn("__cy_exc_state", main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_try_finally_cleanup_can_call_no_unwind_helper_during_unwind(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def mark() -> int64:
                        return 40

                    def inner() -> int64:
                        result: int64 = 0
                        try:
                            raise ValueError
                        finally:
                            result = mark()
                        return result

                    def handled() -> int64:
                        try:
                            inner()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            mark_ir = ir_function(ir, "mark")
            inner_ir = ir_function(ir, "inner")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"mark"()', mark_ir)
            self.assertNotIn("__cy_exc_state", mark_ir)
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('invoke void @"cy_throw"', inner_ir)
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('landingpad {i8*, i32} cleanup', inner_ir)
            self.assertIn('call i64 @"mark"()', inner_ir)
            self.assertIn('resume {i8*, i32}', inner_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            self.assertIn('invoke i64 @"inner"', handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_finally_cleanup_can_call_helper_with_caught_internal_exception(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def swallow() -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return 5
                        return 0

                    def outer() -> int64:
                        global flag
                        try:
                            raise RuntimeError
                        finally:
                            flag = swallow()
                        return 0

                    def main() -> int64:
                        try:
                            outer()
                        except RuntimeError:
                            return flag
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            outer_ir = ir_function(ir, "outer")
            main_ir = ir_function(ir, "main")
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('define i64 @"outer"() personality', outer_ir)
            self.assertIn('call i64 @"swallow"()', outer_ir)
            self.assertIn('resume {i8*, i32}', outer_ir)
            self.assertIn('invoke i64 @"outer"()', main_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("__cy_exc_state", outer_ir)
            self.assertNotIn("call_exc_flag", outer_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 5)

    def test_zero_cost_finally_cleanup_can_call_helper_that_catches_callee_exception(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def fail_value() -> int64:
                        raise ValueError
                        return 0

                    def swallow_call() -> int64:
                        try:
                            fail_value()
                        except ValueError:
                            return 5
                        return 0

                    def outer() -> int64:
                        global flag
                        try:
                            raise RuntimeError
                        finally:
                            flag = swallow_call()
                        return 0

                    def main() -> int64:
                        try:
                            outer()
                        except RuntimeError:
                            return flag
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail_value")
            swallow_ir = ir_function(ir, "swallow_call")
            outer_ir = ir_function(ir, "outer")
            main_ir = ir_function(ir, "main")
            self.assertIn('define i64 @"fail_value"()', fail_ir)
            self.assertIn('define i64 @"swallow_call"() personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_value"()', swallow_ir)
            self.assertIn('call i64 @"swallow_call"()', outer_ir)
            self.assertIn('resume {i8*, i32}', outer_ir)
            self.assertIn('invoke i64 @"outer"()', main_ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("__cy_exc_state", outer_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            self.assertNotIn("call_exc_flag", outer_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 5)

    def test_zero_cost_finally_cleanup_can_call_helper_that_catches_user_exception_callee(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    class MyError(Exception):
                        pass

                    def fail_my() -> int64:
                        raise MyError
                        return 0

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except MyError:
                            return 5
                        return 0

                    def outer() -> int64:
                        global flag
                        try:
                            raise RuntimeError
                        finally:
                            flag = swallow()
                        return 0

                    def main() -> int64:
                        try:
                            outer()
                        except RuntimeError:
                            return flag
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail_my")
            swallow_ir = ir_function(ir, "swallow")
            outer_ir = ir_function(ir, "outer")
            main_ir = ir_function(ir, "main")
            self.assertIn('define i64 @"fail_my"()', fail_ir)
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_my"()', swallow_ir)
            self.assertIn('call i64 @"swallow"()', outer_ir)
            self.assertIn('resume {i8*, i32}', outer_ir)
            self.assertIn('invoke i64 @"outer"()', main_ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("__cy_exc_state", outer_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            self.assertNotIn("call_exc_flag", outer_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 5)

    def test_zero_cost_finally_cleanup_no_unwind_proof_through_if_branches(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def fail_value() -> int64:
                        raise ValueError
                        return 0

                    def swallow(flag_arg: bool) -> int64:
                        try:
                            if flag_arg:
                                fail_value()
                            else:
                                raise ValueError
                        except ValueError:
                            return 7
                        return 0

                    def outer() -> int64:
                        global flag
                        try:
                            raise RuntimeError
                        finally:
                            flag = swallow(True)
                        return 0

                    def main() -> int64:
                        try:
                            outer()
                        except RuntimeError:
                            return flag
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail_value")
            swallow_ir = ir_function(ir, "swallow")
            outer_ir = ir_function(ir, "outer")
            main_ir = ir_function(ir, "main")
            self.assertIn('define i64 @"fail_value"()', fail_ir)
            self.assertIn('define i64 @"swallow"(i1 %"flag_arg") personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_value"()', swallow_ir)
            self.assertIn('call i64 @"swallow"(i1 1)', outer_ir)
            self.assertIn('resume {i8*, i32}', outer_ir)
            self.assertIn('invoke i64 @"outer"()', main_ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("__cy_exc_state", outer_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            self.assertNotIn("call_exc_flag", outer_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 7)

    def test_base_exception_binding_multi_user_payload_field_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    class MyError(Exception):
                        pass

                    class OtherError(Exception):
                        pass

                    def fail_any(flag: bool) -> int64:
                        if flag:
                            raise MyError
                        raise OtherError
                        return 0

                    def swallow() -> int64:
                        try:
                            fail_any(True)
                        except Exception as e:
                            if e.payload == None:
                                return 1
                            return 2
                        return 0

                    def outer() -> int64:
                        global flag
                        try:
                            raise RuntimeError
                        finally:
                            flag = swallow()
                        return 0

                    def main() -> int64:
                        try:
                            outer()
                        except RuntimeError:
                            return flag
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            outer_ir = ir_function(ir, "outer")
            self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', swallow_ir)
            self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', outer_ir)
            self.assertIn("call_exc_flag", swallow_ir)
            self.assertIn("call_exc_flag", outer_ir)
            self.assertNotIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertNotIn('define i64 @"outer"() personality', outer_ir)
            llvm.parse_assembly(ir).verify()

    def test_base_exception_binding_user_payload_message_only_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def fail_my() -> int64:
                        raise MyError
                        return 0

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            return len(e.message) + 5
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail_my")
            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"fail_my"()', fail_ir)
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_my"()', swallow_ir)
            self.assertIn("payload_cleanup_MyError", swallow_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 5)

    def test_base_exception_binding_reraise_uses_zero_cost_current_exception(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def fail_my() -> int64:
                        raise MyError
                        return 0

                    def inner() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            raise e
                        return 0

                    def handled() -> int64:
                        try:
                            return inner()
                        except MyError:
                            return 17
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir_function(ir, "inner")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('invoke i64 @"fail_my"()', inner_ir)
            self.assertIn('call void @"cy_rethrow"', inner_ir)
            self.assertIn('invoke i64 @"inner"()', handled_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 17)

    def test_base_exception_binding_record_copy_reraise_uses_zero_cost_current_exception(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def fail_my() -> int64:
                        raise MyError
                        return 0

                    def inner() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            copy = e
                            raise copy
                        return 0

                    def handled() -> int64:
                        try:
                            return inner()
                        except MyError:
                            return 19
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir_function(ir, "inner")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('invoke i64 @"fail_my"()', inner_ir)
            self.assertIn('call void @"cy_rethrow"', inner_ir)
            self.assertIn('invoke i64 @"inner"()', handled_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 19)

    def test_base_exception_binding_record_copy_chain_reraise_uses_zero_cost_current_exception(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def fail_my() -> int64:
                        raise MyError
                        return 0

                    def inner() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            copy = e
                            copy2 = copy
                            raise copy2
                        return 0

                    def handled() -> int64:
                        try:
                            return inner()
                        except MyError:
                            return 21
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir_function(ir, "inner")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('invoke i64 @"fail_my"()', inner_ir)
            self.assertIn('call void @"cy_rethrow"', inner_ir)
            self.assertIn('invoke i64 @"inner"()', handled_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 21)

    def test_base_exception_binding_unique_user_payload_field_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def fail_my() -> int64:
                        raise MyError(31)
                        return 0

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            p = ref[MyError].unsafe_cast(e.payload)
                            return p().code
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail_my")
            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"fail_my"()', fail_ir)
            self.assertIn('call void @"cy_throw"', fail_ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_my"()', swallow_ir)
            self.assertIn("payload_cleanup_MyError", swallow_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 31)

    def test_base_exception_catch_all_unique_user_payload_with_builtin_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def fail_any(flag: bool) -> int64:
                        if flag:
                            raise MyError(37)
                        raise ValueError("bad")
                        return 0

                    def swallow(flag: bool) -> int64:
                        try:
                            fail_any(flag)
                        except BaseException as e:
                            if e.payload == None:
                                return len(e.message)
                            p = ref[MyError].unsafe_cast(e.payload)
                            return p().code
                        return 0

                    def main() -> int64:
                        return swallow(True)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail_any")
            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"fail_any"(i1 %"flag")', fail_ir)
            self.assertIn('call void @"cy_throw"', fail_ir)
            self.assertIn('call void @"__cy_throw_ValueError_0"', fail_ir)
            self.assertIn('define i64 @"swallow"(i1 %"flag") personality', swallow_ir)
            self.assertIn('catch i8* null', swallow_ir)
            self.assertIn('invoke i64 @"fail_any"', swallow_ir)
            self.assertIn("payload_cleanup_MyError", swallow_ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 37)

    def test_base_exception_binding_user_payload_message_local_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def fail_my() -> int64:
                        raise MyError
                        return 0

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            message: str = e.message
                            return len(message) + 13
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_my"()', swallow_ir)
            self.assertIn("payload_cleanup_MyError", swallow_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 13)

    def test_base_exception_binding_type_and_isinstance_use_zero_cost_record_view(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def fail_my() -> int64:
                        raise MyError
                        return 0

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            if type(e) == type(MyError) and isinstance(e, MyError) and isinstance(e, Exception):
                                return 29
                            return 1
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_my"()', swallow_ir)
            self.assertIn("payload_cleanup_MyError", swallow_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 29)

    def test_base_exception_catch_all_type_and_isinstance_use_zero_cost_record_view(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def fail_any(flag: bool) -> int64:
                        if flag:
                            raise MyError
                        raise RuntimeError("bad")
                        return 0

                    def swallow(flag: bool) -> int64:
                        try:
                            fail_any(flag)
                        except BaseException as e:
                            if type(e) == type(MyError) and isinstance(e, MyError) and isinstance(e, BaseException):
                                return 33
                            return len(e.message)
                        return 0

                    def main() -> int64:
                        return swallow(True)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail_any")
            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"fail_any"(i1 %"flag")', fail_ir)
            self.assertIn('call void @"cy_throw"', fail_ir)
            self.assertIn('call void @"__cy_throw_RuntimeError_0"', fail_ir)
            self.assertIn('define i64 @"swallow"(i1 %"flag") personality', swallow_ir)
            self.assertIn('catch i8* null', swallow_ir)
            self.assertIn('invoke i64 @"fail_any"', swallow_ir)
            self.assertIn("payload_cleanup_MyError", swallow_ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 33)

    def test_base_exception_catch_all_binding_user_payload_type_id_only_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def fail_my() -> int64:
                        raise MyError
                        return 0

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except BaseException as e:
                            if e.type_id != 0:
                                return 11
                            return 1
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail_my")
            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"fail_my"()', fail_ir)
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_my"()', swallow_ir)
            self.assertIn('catch i8* null', swallow_ir)
            self.assertIn("payload_cleanup_MyError", swallow_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 11)

    def test_base_exception_binding_builtin_only_throw_uses_zero_cost_despite_user_exception_class(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def swallow() -> int64:
                        try:
                            raise ValueError("bad")
                        except Exception as e:
                            return len(e.message)
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke void @"cy_throw"', swallow_ir)
            self.assertIn('%"list_len', swallow_ir)
            self.assertNotIn("payload_cleanup_MyError", swallow_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 3)

    def test_base_exception_binding_builtin_only_payload_field_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def swallow() -> int64:
                        try:
                            raise ValueError("bad")
                        except Exception as e:
                            if e.payload == None:
                                return 19
                            return 1
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke void @"cy_throw"', swallow_ir)
            self.assertNotIn("payload_cleanup_MyError", swallow_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 19)

    def test_base_exception_catch_all_binding_builtin_only_payload_field_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def swallow() -> int64:
                        try:
                            raise RuntimeError("bad")
                        except BaseException as e:
                            if e.payload == None:
                                return 23
                            return 1
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('catch i8* null', swallow_ir)
            self.assertIn('invoke void @"cy_throw"', swallow_ir)
            self.assertNotIn("payload_cleanup_MyError", swallow_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 23)

    def test_base_exception_catch_all_binding_builtin_only_throw_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def swallow() -> int64:
                        try:
                            raise ValueError("bad")
                        except BaseException as e:
                            return len(e.message)
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('catch i8* null', swallow_ir)
            self.assertIn('%"list_len', swallow_ir)
            self.assertNotIn("payload_cleanup_MyError", swallow_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 3)

    def test_unused_base_exception_binding_user_payload_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    class MyError(Exception):
                        pass

                    def fail_my() -> int64:
                        raise MyError
                        return 0

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            return 5
                        return 0

                    def outer() -> int64:
                        global flag
                        try:
                            raise RuntimeError
                        finally:
                            flag = swallow()
                        return 0

                    def main() -> int64:
                        try:
                            outer()
                        except RuntimeError:
                            return flag
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            outer_ir = ir_function(ir, "outer")
            main_ir = ir_function(ir, "main")
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_my"()', swallow_ir)
            self.assertIn('call i64 @"swallow"()', outer_ir)
            self.assertIn('invoke i64 @"outer"()', main_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("__cy_exc_state", outer_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            self.assertNotIn("call_exc_flag", outer_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 5)

    def test_base_exception_binding_record_copy_message_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def fail_my() -> int64:
                        raise MyError
                        return 0

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            copy = e
                            return len(copy.message)
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_my"()', swallow_ir)
            self.assertIn('label %"payload_cleanup_MyError"', swallow_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 0)

    def test_base_exception_binding_record_copy_type_views_use_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def fail_my() -> int64:
                        raise MyError
                        return 0

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            copy = e
                            if type(copy) == type(MyError) and isinstance(copy, MyError) and isinstance(copy, Exception):
                                return 29
                            return 1
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_my"()', swallow_ir)
            self.assertIn('label %"payload_cleanup_MyError"', swallow_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 29)

    def test_base_exception_binding_record_copy_chain_message_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def fail_my() -> int64:
                        raise MyError
                        return 0

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            copy = e
                            copy2 = copy
                            return len(copy2.message)
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_my"()', swallow_ir)
            self.assertIn('label %"payload_cleanup_MyError"', swallow_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 0)

    def test_base_exception_binding_safe_alias_survives_unread_duplicate_alias(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def fail_my() -> int64:
                        raise MyError
                        return 0

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            safe = e
                            other = e
                            other = safe
                            return len(safe.message)
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_my"()', swallow_ir)
            self.assertIn('label %"payload_cleanup_MyError"', swallow_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 0)

    def test_base_exception_binding_safe_alias_ignores_unrelated_duplicate_local(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def fail_my() -> int64:
                        raise MyError
                        return 0

                    def swallow() -> int64:
                        y: int64 = 3
                        try:
                            fail_my()
                        except Exception as e:
                            safe = e
                            x = y
                            x = y
                            if x == 3:
                                return len(safe.message)
                            return 9
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_my"()', swallow_ir)
            self.assertIn('label %"payload_cleanup_MyError"', swallow_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 0)

    def test_base_exception_binding_record_copy_payload_field_uses_zero_cost_for_unique_user_payload(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def fail_my() -> int64:
                        raise MyError
                        return 0

                    def swallow(flag: bool) -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            copy = e
                            if flag:
                                if copy.payload == None:
                                    return 1
                                return 2
                            return 5
                        return 0

                    def main() -> int64:
                        return swallow(False)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"swallow"(i1 %"flag") personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_my"()', swallow_ir)
            self.assertIn('label %"payload_cleanup_MyError"', swallow_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

    def test_base_exception_binding_record_copy_chain_payload_field_uses_zero_cost_for_unique_user_payload(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def fail_my() -> int64:
                        raise MyError
                        return 0

                    def swallow(flag: bool) -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            copy = e
                            copy2 = copy
                            if flag:
                                if copy2.payload == None:
                                    return 1
                                return 2
                            return 5
                        return 0

                    def main() -> int64:
                        return swallow(False)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"swallow"(i1 %"flag") personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_my"()', swallow_ir)
            self.assertIn('label %"payload_cleanup_MyError"', swallow_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

    def test_base_exception_binding_record_copy_payload_cast_uses_zero_cost_for_unique_user_payload(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def fail_my() -> int64:
                        raise MyError(31)
                        return 0

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            copy = e
                            p = ref[MyError].unsafe_cast(copy.payload)
                            return p().code
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_my"()', swallow_ir)
            self.assertIn('label %"payload_cleanup_MyError"', swallow_ir)
            self.assertIn('%"p_addr" = alloca {i64}*', swallow_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 31)

    def test_base_exception_binding_record_copy_chain_payload_cast_uses_zero_cost_for_unique_user_payload(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def fail_my() -> int64:
                        raise MyError(37)
                        return 0

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            copy = e
                            copy2 = copy
                            p = ref[MyError].unsafe_cast(copy2.payload)
                            return p().code
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_my"()', swallow_ir)
            self.assertIn('label %"payload_cleanup_MyError"', swallow_ir)
            self.assertIn('%"p_addr" = alloca {i64}*', swallow_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 37)

    def test_base_exception_binding_record_copy_payload_field_multi_user_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    class OtherError(Exception):
                        pass

                    def fail_any(flag: bool) -> int64:
                        if flag:
                            raise MyError
                        raise OtherError
                        return 0

                    def swallow(flag: bool) -> int64:
                        try:
                            fail_any(flag)
                        except Exception as e:
                            copy = e
                            if copy.payload == None:
                                return 1
                            return 2
                        return 0

                    def main() -> int64:
                        return swallow(True)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', swallow_ir)
            self.assertIn("call_exc_flag", swallow_ir)
            self.assertNotIn('define i64 @"swallow"(i1 %"flag") personality', swallow_ir)
            llvm.parse_assembly(ir).verify()

    def test_base_exception_binding_record_copy_payload_cast_multi_user_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    class OtherError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def fail_any(flag: bool) -> int64:
                        if flag:
                            raise MyError(31)
                        raise OtherError(41)
                        return 0

                    def swallow(flag: bool) -> int64:
                        try:
                            fail_any(flag)
                        except Exception as e:
                            copy = e
                            p = ref[MyError].unsafe_cast(copy.payload)
                            return p().code
                        return 0

                    def main() -> int64:
                        return swallow(True)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', swallow_ir)
            self.assertIn("call_exc_flag", swallow_ir)
            self.assertNotIn('define i64 @"swallow"(i1 %"flag") personality', swallow_ir)
            llvm.parse_assembly(ir).verify()

    def test_base_exception_binding_record_copy_payload_field_builtin_only_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def swallow() -> int64:
                        try:
                            raise ValueError("bad")
                        except Exception as e:
                            copy = e
                            if copy.payload == None:
                                return len(copy.message)
                            return 1
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke void @"cy_throw"', swallow_ir)
            self.assertNotIn("payload_cleanup_MyError", swallow_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 3)

    def test_base_exception_catch_all_record_copy_payload_cast_uses_zero_cost_for_unique_user_payload(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def fail_any(flag: bool) -> int64:
                        if flag:
                            raise MyError(43)
                        raise ValueError("bad")
                        return 0

                    def swallow(flag: bool) -> int64:
                        try:
                            fail_any(flag)
                        except BaseException as e:
                            copy = e
                            if copy.payload == None:
                                return len(copy.message)
                            p = ref[MyError].unsafe_cast(copy.payload)
                            return p().code
                        return 0

                    def main() -> int64:
                        return swallow(True)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail_any")
            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"fail_any"(i1 %"flag")', fail_ir)
            self.assertIn('define i64 @"swallow"(i1 %"flag") personality', swallow_ir)
            self.assertIn('catch i8* null', swallow_ir)
            self.assertIn('invoke i64 @"fail_any"', swallow_ir)
            self.assertIn('label %"payload_cleanup_MyError"', swallow_ir)
            self.assertIn('%"p_addr" = alloca {i64}*', swallow_ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 43)

    def test_base_exception_catch_all_record_copy_chain_payload_cast_uses_zero_cost_for_unique_user_payload(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def fail_any(flag: bool) -> int64:
                        if flag:
                            raise MyError(47)
                        raise ValueError("bad")
                        return 0

                    def swallow(flag: bool) -> int64:
                        try:
                            fail_any(flag)
                        except BaseException as e:
                            copy = e
                            copy2 = copy
                            if copy2.payload == None:
                                return len(copy2.message)
                            p = ref[MyError].unsafe_cast(copy2.payload)
                            return p().code
                        return 0

                    def main() -> int64:
                        return swallow(True)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail_any")
            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"fail_any"(i1 %"flag")', fail_ir)
            self.assertIn('define i64 @"swallow"(i1 %"flag") personality', swallow_ir)
            self.assertIn('catch i8* null', swallow_ir)
            self.assertIn('invoke i64 @"fail_any"', swallow_ir)
            self.assertIn('label %"payload_cleanup_MyError"', swallow_ir)
            self.assertIn('%"p_addr" = alloca {i64}*', swallow_ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 47)

    def test_base_exception_binding_record_copy_call_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def fail_my() -> int64:
                        raise MyError
                        return 0

                    def read(e: ExceptionRecord) -> int64:
                        return len(e.message)

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            copy = e
                            return read(copy)
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', swallow_ir)
            self.assertIn("call_exc_flag", swallow_ir)
            self.assertNotIn('define i64 @"swallow"() personality', swallow_ir)
            llvm.parse_assembly(ir).verify()

    def test_base_exception_binding_duplicate_alias_call_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def fail_my() -> int64:
                        raise MyError
                        return 0

                    def read(e: ExceptionRecord) -> int64:
                        return len(e.message)

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            safe = e
                            other = e
                            other = safe
                            return read(other)
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', swallow_ir)
            self.assertIn("call_exc_flag", swallow_ir)
            self.assertNotIn('define i64 @"swallow"() personality', swallow_ir)
            llvm.parse_assembly(ir).verify()

    def test_base_exception_binding_record_copy_chain_call_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def fail_my() -> int64:
                        raise MyError
                        return 0

                    def read(e: ExceptionRecord) -> int64:
                        return len(e.message)

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            copy = e
                            copy2 = copy
                            return read(copy2)
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', swallow_ir)
            self.assertIn("call_exc_flag", swallow_ir)
            self.assertNotIn('define i64 @"swallow"() personality', swallow_ir)
            llvm.parse_assembly(ir).verify()

    def test_zero_cost_try_finally_cleanup_throwing_call_overrides_builtin_exception(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def mark() -> int64:
                        raise RuntimeError
                        return 40

                    def inner() -> int64:
                        result: int64 = 0
                        try:
                            raise ValueError
                        finally:
                            result = mark()
                        return result

                    def handled() -> int64:
                        try:
                            inner()
                        except RuntimeError:
                            return 42
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            mark_ir = ir_function(ir, "mark")
            inner_ir = ir_function(ir, "inner")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"mark"()', mark_ir)
            self.assertIn('call void @"__cy_throw_RuntimeError_0"()', mark_ir)
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('invoke i64 @"mark"()', inner_ir)
            self.assertIn('resume {i8*, i32}', inner_ir)
            self.assertIn('invoke i64 @"inner"()', handled_ir)
            self.assertNotIn("__cy_exc_state", mark_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_finally_calls_clean_helper_then_throwing_helper_over_builtin_exception(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def helper() -> int64:
                        return 40

                    def fail() -> int64:
                        raise RuntimeError
                        return 0

                    def inner() -> int64:
                        result: int64 = 0
                        try:
                            raise ValueError
                        finally:
                            result = helper()
                            fail()
                        return result

                    def main() -> int64:
                        return inner()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            helper_ir = ir_function(ir, "helper")
            fail_ir = ir_function(ir, "fail")
            inner_ir = ir_function(ir, "inner")
            self.assertIn('define i64 @"helper"()', helper_ir)
            self.assertNotIn("__cy_exc_state", helper_ir)
            self.assertIn('define i64 @"fail"()', fail_ir)
            self.assertIn('call void @"__cy_throw_RuntimeError_0"()', fail_ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('invoke i64 @"helper"()', inner_ir)
            self.assertIn('invoke i64 @"fail"()', inner_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            llvm.parse_assembly(ir).verify()

    def test_zero_cost_try_finally_runs_before_return(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def final_return() -> int64:
                        global flag
                        try:
                            return 2
                        finally:
                            flag = 40
                        return 0

                    def main() -> int64:
                        return final_return() + flag
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            start = ir.index('define i64 @"final_return"()')
            end = ir.index('define i64 @"main"')
            function_ir = ir[start:end]
            self.assertNotIn("__cy_exc_state", function_ir)
            self.assertNotIn("personality", function_ir)
            self.assertNotIn("landingpad", function_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_finally_return_overrides_try_return(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def final_override() -> int64:
                        try:
                            return 2
                        finally:
                            return 42
                        return 0

                    def main() -> int64:
                        return final_override()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            start = ir.index('define i64 @"final_override"()')
            end = ir.index('define i64 @"main"')
            function_ir = ir[start:end]
            self.assertNotIn("__cy_exc_state", function_ir)
            self.assertNotIn("personality", function_ir)
            self.assertNotIn("landingpad", function_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_finally_can_call_clean_helper_before_return(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def mark() -> int64:
                        global flag
                        flag = 40
                        return 0

                    def final_call() -> int64:
                        try:
                            return 2
                        finally:
                            mark()
                        return 0

                    def main() -> int64:
                        return final_call() + flag
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            function_ir = ir[ir.index('define i64 @"final_call"()'):ir.index('define i64 @"main"')]
            self.assertIn('call i64 @"mark"', function_ir)
            self.assertNotIn("__cy_exc_state", function_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_return_finally_allows_nested_non_unwinding_try_except_in_try_body(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def final_return() -> int64:
                        global flag
                        try:
                            try:
                                raise RuntimeError
                            except RuntimeError:
                                flag = flag + 11
                            return 1
                        finally:
                            flag = flag + 30
                        return 0

                    def main() -> int64:
                        return final_return() + flag
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            function_ir = ir_function(ir, "final_return")
            self.assertIn('define i64 @"final_return"() personality', function_ir)
            self.assertIn('try_landing:', function_ir)
            self.assertNotIn("__cy_exc_state", function_ir)
            self.assertNotIn("call_exc_flag", function_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_return_finally_allows_nested_non_unwinding_try_except_in_finally_body(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def final_return() -> int64:
                        global flag
                        try:
                            return 1
                        finally:
                            try:
                                raise RuntimeError
                            except RuntimeError:
                                flag = flag + 41
                        return 0

                    def main() -> int64:
                        return final_return() + flag
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            function_ir = ir_function(ir, "final_return")
            self.assertIn('define i64 @"final_return"() personality', function_ir)
            self.assertIn('try_landing:', function_ir)
            self.assertNotIn("__cy_exc_state", function_ir)
            self.assertNotIn("call_exc_flag", function_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_return_finally_nested_try_with_return_stays_explicit(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def final_return() -> int64:
                        global flag
                        try:
                            try:
                                return 1
                            except RuntimeError:
                                flag = flag + 11
                            return 2
                        finally:
                            flag = flag + 40
                        return 0

                    def main() -> int64:
                        return final_return()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            function_ir = ir_function(ir, "final_return")
            self.assertIn('define i64 @"final_return"({i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state")', function_ir)
            self.assertIn("__cy_exc_state", function_ir)
            llvm.parse_assembly(ir).verify()

    def test_zero_cost_try_finally_return_expr_can_call_clean_helper(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def value() -> int64:
                        global flag
                        flag = flag + 2
                        return 40

                    def final_return_value_call() -> int64:
                        global flag
                        try:
                            return value()
                        finally:
                            flag = flag + 1
                        return 0

                    def main() -> int64:
                        return final_return_value_call() + flag
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            function_ir = ir[ir.index('define i64 @"final_return_value_call"()'):ir.index('define i64 @"main"')]
            self.assertIn('invoke i64 @"value"', function_ir)
            self.assertIn("zero_finally_cleanup", function_ir)
            self.assertIn("landingpad", function_ir)
            self.assertIn("resume", function_ir)
            self.assertNotIn("__cy_exc_state", function_ir)
            self.assertNotIn("call_exc_flag", function_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 43)

    def test_zero_cost_try_finally_return_expr_exception_runs_finally_before_propagating(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def value() -> int64:
                        raise ValueError
                        return 0

                    def final_return_value_exception() -> int64:
                        global flag
                        try:
                            return value()
                        finally:
                            flag = 42
                        return 0

                    def handled() -> int64:
                        try:
                            return final_return_value_exception()
                        except ValueError:
                            return flag
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            function_ir = ir[ir.index('define i64 @"final_return_value_exception"()'):ir.index('define i64 @"handled"')]
            self.assertIn('invoke i64 @"value"', function_ir)
            self.assertIn("zero_finally_cleanup", function_ir)
            self.assertIn("landingpad", function_ir)
            self.assertIn("resume", function_ir)
            self.assertNotIn("__cy_exc_state", function_ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertIn('invoke i64 @"final_return_value_exception"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_try_finally_return_expr_calling_container_leaf_helper_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def value() -> int64:
                        values: list[int64] = [1]
                        return len(values)

                    def final_return_value_explicit() -> int64:
                        try:
                            return value()
                        finally:
                            return 42
                        return 0

                    def main() -> int64:
                        return final_return_value_explicit()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        function_ir = ir[ir.index('define i64 @"final_return_value_explicit"'):ir.index('define i64 @"main"')]
        self.assertIn('define i64 @"final_return_value_explicit"() personality', function_ir)
        self.assertIn('invoke i64 @"value"', function_ir)
        self.assertIn("zero_finally_cleanup", function_ir)
        self.assertIn("landingpad", function_ir)
        self.assertIn("ret i64 42", function_ir)
        self.assertNotIn("__cy_exc_state", function_ir)
        self.assertNotIn("call_exc_flag", function_ir)

    def test_zero_cost_finally_return_can_call_clean_helper(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def mark() -> int64:
                        global flag
                        flag = 5
                        return 37

                    def final_return_call() -> int64:
                        try:
                            return 2
                        finally:
                            return mark()
                        return 0

                    def main() -> int64:
                        return final_return_call() + flag
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            function_ir = ir[ir.index('define i64 @"final_return_call"()'):ir.index('define i64 @"main"')]
            self.assertIn('call i64 @"mark"', function_ir)
            self.assertNotIn("__cy_exc_state", function_ir)
            self.assertNotIn("call_exc_flag", function_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_finally_call_exception_overrides_try_return(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail() -> int64:
                        raise RuntimeError("bad")
                        return 0

                    def final_call() -> int64:
                        try:
                            return 2
                        finally:
                            fail()
                        return 0

                    def handled() -> int64:
                        try:
                            return final_call()
                        except RuntimeError as e:
                            return len(e.message) + 39
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"final_call"()', ir)
            function_ir = ir[ir.index('define i64 @"final_call"()'):ir.index('define i64 @"handled"')]
            self.assertIn('call i64 @"fail"', function_ir)
            self.assertNotIn("__cy_exc_state", function_ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertIn('invoke i64 @"final_call"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_finally_raise_overrides_try_return(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def final_raise() -> int64:
                        try:
                            return 2
                        finally:
                            raise RuntimeError
                        return 0

                    def handled() -> int64:
                        try:
                            return final_raise()
                        except RuntimeError:
                            return 42
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            start = ir.index('define i64 @"final_raise"()')
            end = ir.index('define i64 @"handled"')
            function_ir = ir[start:end]
            self.assertIn('define i64 @"final_raise"()', function_ir)
            self.assertIn('call void @"__cy_throw_RuntimeError_0"', function_ir)
            self.assertNotIn("__cy_exc_state", function_ir)
            self.assertNotIn("personality", function_ir)
            self.assertNotIn("landingpad", function_ir)
            helper_ir = ir[ir.index('define void @"__cy_throw_RuntimeError_0"()'):]
            self.assertIn("cold", helper_ir)
            self.assertIn("noreturn", helper_ir)
            self.assertIn('call void @"cy_throw"', helper_ir)
            handled_ir = ir[end:ir.index('define i64 @"main"')]
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('invoke i64 @"final_raise"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_try_finally_runs_before_break(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def final_break() -> int64:
                        result: int64 = 1
                        while True:
                            try:
                                break
                            finally:
                                result = 42
                        return result

                    def main() -> int64:
                        return final_break()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            start = ir.index('define i64 @"final_break"()')
            end = ir.index('define i64 @"main"')
            function_ir = ir[start:end]
            self.assertNotIn("__cy_exc_state", function_ir)
            self.assertNotIn("personality", function_ir)
            self.assertNotIn("landingpad", function_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_try_finally_can_call_clean_helper_before_break(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def mark() -> int64:
                        global flag
                        flag = 41
                        return 0

                    def final_break_call() -> int64:
                        result: int64 = 1
                        while True:
                            try:
                                break
                            finally:
                                mark()
                        return result + flag

                    def main() -> int64:
                        return final_break_call()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            function_ir = ir[ir.index('define i64 @"final_break_call"()'):ir.index('define i64 @"main"')]
            self.assertIn('call i64 @"mark"', function_ir)
            self.assertNotIn("__cy_exc_state", function_ir)
            self.assertNotIn("call_exc_flag", function_ir)
            self.assertNotIn("personality", function_ir)
            self.assertNotIn("landingpad", function_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_try_finally_try_body_call_before_break_uses_cleanup_landing(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def mark() -> int64:
                        global flag
                        flag = flag + 2
                        return 0

                    def final_break_try_call() -> int64:
                        global flag
                        while True:
                            try:
                                mark()
                                break
                            finally:
                                flag = flag + 40
                        return flag

                    def main() -> int64:
                        return final_break_try_call()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            function_ir = ir[ir.index('define i64 @"final_break_try_call"()'):ir.index('define i64 @"main"')]
            self.assertIn('invoke i64 @"mark"', function_ir)
            self.assertIn("zero_finally_cleanup", function_ir)
            self.assertIn("landingpad", function_ir)
            self.assertIn("resume", function_ir)
            self.assertNotIn("__cy_exc_state", function_ir)
            self.assertNotIn("call_exc_flag", function_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_try_finally_try_body_call_exception_before_break_runs_finally(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def fail() -> int64:
                        raise ValueError
                        return 0

                    def final_break_try_call_exception() -> int64:
                        global flag
                        while True:
                            try:
                                fail()
                                break
                            finally:
                                flag = 42
                        return 0

                    def handled() -> int64:
                        try:
                            return final_break_try_call_exception()
                        except ValueError:
                            return flag
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            function_ir = ir[ir.index('define i64 @"final_break_try_call_exception"()'):ir.index('define i64 @"handled"')]
            self.assertIn('invoke i64 @"fail"', function_ir)
            self.assertIn("zero_finally_cleanup", function_ir)
            self.assertIn("landingpad", function_ir)
            self.assertIn("resume", function_ir)
            self.assertNotIn("__cy_exc_state", function_ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertIn('invoke i64 @"final_break_try_call_exception"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_try_finally_runs_before_continue(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def final_continue() -> int64:
                        result: int64 = 0
                        while result < 1:
                            result = result + 1
                            try:
                                continue
                            finally:
                                result = result + 41
                        return result

                    def main() -> int64:
                        return final_continue()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            start = ir.index('define i64 @"final_continue"()')
            end = ir.index('define i64 @"main"')
            function_ir = ir[start:end]
            self.assertNotIn("__cy_exc_state", function_ir)
            self.assertNotIn("personality", function_ir)
            self.assertNotIn("landingpad", function_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_try_finally_try_body_call_before_continue_uses_cleanup_landing(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def mark() -> int64:
                        global flag
                        flag = flag + 2
                        return 0

                    def final_continue_try_call() -> int64:
                        global flag
                        index: int64 = 0
                        while index < 1:
                            index = index + 1
                            try:
                                mark()
                                continue
                            finally:
                                flag = flag + 40
                        return flag

                    def main() -> int64:
                        return final_continue_try_call()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            function_ir = ir[ir.index('define i64 @"final_continue_try_call"()'):ir.index('define i64 @"main"')]
            self.assertIn('invoke i64 @"mark"', function_ir)
            self.assertIn("zero_finally_cleanup", function_ir)
            self.assertIn("landingpad", function_ir)
            self.assertIn("resume", function_ir)
            self.assertNotIn("__cy_exc_state", function_ir)
            self.assertNotIn("call_exc_flag", function_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_try_finally_can_call_clean_helper_before_continue(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def mark() -> int64:
                        global flag
                        flag = flag + 20
                        return 0

                    def final_continue_call() -> int64:
                        result: int64 = 0
                        while result < 1:
                            result = result + 1
                            try:
                                continue
                            finally:
                                mark()
                                mark()
                        return result + flag + 1

                    def main() -> int64:
                        return final_continue_call()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            function_ir = ir[ir.index('define i64 @"final_continue_call"()'):ir.index('define i64 @"main"')]
            self.assertIn('call i64 @"mark"', function_ir)
            self.assertNotIn("__cy_exc_state", function_ir)
            self.assertNotIn("call_exc_flag", function_ir)
            self.assertNotIn("personality", function_ir)
            self.assertNotIn("landingpad", function_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_try_finally_loop_exit_calling_container_leaf_helper_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def touch() -> int64:
                        values: list[int64] = [1]
                        return len(values)

                    def final_break_explicit() -> int64:
                        while True:
                            try:
                                break
                            finally:
                                touch()
                        return 42

                    def main() -> int64:
                        return final_break_explicit()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        function_ir = ir[ir.index('define i64 @"final_break_explicit"'):ir.index('define i64 @"main"')]
        self.assertIn('call i64 @"touch"', function_ir)
        self.assertIn('define i64 @"final_break_explicit"()', function_ir)
        self.assertNotIn("__cy_exc_state", function_ir)
        self.assertNotIn("call_exc_flag", function_ir)

    def test_zero_cost_try_catches_cross_function_builtin_exception(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail() -> int64:
                        raise ValueError

                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            result = fail()
                        except ValueError:
                            result = 42
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"handled"()', ir)
            self.assertIn('invoke i64 @"fail"', ir)
            self.assertIn('landingpad {i8*, i32}', ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_try_catches_direct_builtin_raise(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            raise ValueError
                            result = 2
                        except ValueError:
                            result = 42
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"handled"()', ir)
            self.assertIn('invoke void @"cy_throw"', ir)
            self.assertIn('landingpad {i8*, i32}', ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_except_as_exposes_builtin_exception_record_fields(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            raise ValueError("bad")
                        except ValueError as e:
                            result = len(e.message)
                            if e.type_id == type(ValueError):
                                nonlocal result
                                result = result + 10
                            if e.payload == None:
                                nonlocal result
                                result = result + 100
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('invoke void @"cy_throw"', ir)
            self.assertIn('define i64 @"handled"()', ir)
            self.assertIn('call i8* @"cy_caught_exception_message_ptr"', ir)
            self.assertIn('call i64 @"cy_caught_exception_message_len"', ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 113)

    def test_zero_cost_bare_raise_in_except_rethrows_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def inner() -> int64:
                        result: int64 = 1
                        try:
                            raise ValueError("bad")
                        except ValueError:
                            raise
                        return result

                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            result = inner()
                        except ValueError as e:
                            result = len(e.message) + 40
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"handled"()', ir)
            self.assertIn('define i64 @"inner"()', ir)
            self.assertIn('call void @"cy_rethrow"', ir)
            inner_ir = ir[ir.index('define i64 @"inner"()'):ir.index('define i64 @"handled"')]
            self.assertNotIn("__cy_exc_state", inner_ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 43)

    def test_zero_cost_except_binding_reraise_rethrows_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def inner() -> int64:
                        result: int64 = 1
                        try:
                            raise ValueError("bad")
                        except ValueError as e:
                            raise e
                        return result

                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            result = inner()
                        except ValueError as e:
                            result = len(e.message) + 50
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"inner"()', ir)
            self.assertIn('call void @"cy_rethrow"', ir)
            inner_ir = ir[ir.index('define i64 @"inner"()'):ir.index('define i64 @"handled"')]
            self.assertNotIn("__cy_exc_state", inner_ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 53)

    def test_zero_cost_builtin_except_return_ends_catch_context(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def handled() -> int64:
                        try:
                            raise ValueError("bad")
                        except ValueError as e:
                            return len(e.message) + 90
                        return 1

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"handled"() personality', ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertIn('call void @"cy_end_catch"()', handled_ir)
            self.assertIn('ret i64', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 93)

    def test_zero_cost_user_exception_return_cleans_payload_before_end_catch(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                        def __del__(self):
                            pass

                    def handled() -> int64:
                        try:
                            raise MyError(41)
                        except MyError as e:
                            return e.code + 1
                        return 1

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"handled"() personality', ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertIn('call void @"MyError____del__"', handled_ir)
            self.assertIn('call void @"cy_dealloc"', handled_ir)
            self.assertIn('call void @"cy_end_catch"()', handled_ir)
            self.assertLess(
                handled_ir.index('call void @"MyError____del__"'),
                handled_ir.rindex('call void @"cy_end_catch"()'),
            )
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_user_exception_normal_catch_exit_cleans_payload_before_end_catch(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                        def __del__(self):
                            pass

                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            raise MyError(41)
                        except MyError as e:
                            result = e.code + 1
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"handled"() personality', ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertIn('call void @"MyError____del__"', handled_ir)
            self.assertIn('call void @"cy_dealloc"', handled_ir)
            self.assertIn('call void @"cy_end_catch"()', handled_ir)
            self.assertLess(
                handled_ir.index('call void @"MyError____del__"'),
                handled_ir.rindex('call void @"cy_end_catch"()'),
            )
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_base_except_normal_exit_dynamically_cleans_user_payload(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                        def __del__(self):
                            pass

                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            raise MyError(41)
                        except Exception:
                            result = 42
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"handled"() personality', ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertIn('call void @"MyError____del__"', handled_ir)
            self.assertIn('call void @"cy_dealloc"', handled_ir)
            self.assertIn('call void @"cy_end_catch"()', handled_ir)
            self.assertIn('label %"payload_cleanup_MyError"', handled_ir)
            self.assertIn('payload_cleanup_done:\n  call void @"cy_end_catch"()', handled_ir)
            cleanup_ir = handled_ir[
                handled_ir.index('payload_cleanup_MyError:'):
                handled_ir.index('null_del_trap:')
            ]
            self.assertIn('call void @"MyError____del__"', cleanup_ir)
            self.assertIn('call void @"cy_dealloc"', cleanup_ir)
            self.assertIn('br label %"payload_cleanup_done"', cleanup_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_exception_record_copy_raise_rethrows_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def inner() -> int64:
                        result: int64 = 1
                        try:
                            raise ValueError("bad")
                        except ValueError as e:
                            copy = e
                            raise copy
                        return result

                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            result = inner()
                        except ValueError as e:
                            result = len(e.message) + 60
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"inner"()', ir)
            self.assertIn('invoke void @"cy_throw"', ir)
            inner_ir = ir[ir.index('define i64 @"inner"()'):ir.index('define i64 @"handled"')]
            self.assertNotIn("__cy_exc_state", inner_ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 63)

    def test_zero_cost_exception_record_parameter_raise_rethrows_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def bounce(e: ExceptionRecord):
                        raise e

                    def inner() -> int64:
                        result: int64 = 1
                        try:
                            raise RuntimeError("boom")
                        except RuntimeError as e:
                            bounce(e)
                        return result

                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            result = inner()
                        except RuntimeError as e:
                            result = len(e.message) + 80
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define void @"bounce"({{i8*, i64}, i64, i8*} %"e")', ir)
            self.assertIn('define i64 @"inner"()', ir)
            self.assertIn('invoke void @"bounce"', ir)
            bounce_ir = ir[ir.index('define void @"bounce"'):ir.index('define i64 @"inner"')]
            self.assertNotIn("__cy_exc_state", bounce_ir)
            inner_ir = ir[ir.index('define i64 @"inner"()'):ir.index('define i64 @"handled"')]
            self.assertNotIn("__cy_exc_state", inner_ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 84)

    def test_zero_cost_user_exception_name_raise_catches_user_exception(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        pass

                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            raise MyError
                        except MyError:
                            result = 42
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"handled"() personality', ir)
            self.assertIn('invoke void @"cy_throw"', ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertIn('call i8* @"cy_alloc"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_user_exception_except_as_binds_payload_ref(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64 = 41

                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            raise MyError
                        except MyError as e:
                            result = e.code + 1
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"handled"() personality', ir)
            self.assertIn('invoke void @"cy_throw"', ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertIn('call i8* @"cy_alloc"', handled_ir)
            self.assertIn('%"zero_try_payload" = call i8* @"cy_caught_exception_payload"', handled_ir)
            self.assertIn('%"e_addr" = alloca {i64}*', handled_ir)
            self.assertIn('bitcast i8* %"zero_try_payload" to {i64}*', handled_ir)
            self.assertNotIn("e_record_message_slot", handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_user_exception_with_trivial_explicit_constructor(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        def __init__(self):
                            self.code = 41

                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            raise MyError
                        except MyError as e:
                            result = e.code + 1
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"handled"() personality', ir)
            self.assertIn('invoke void @"cy_throw"', ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertIn('invoke void @"MyError____init__"', handled_ir)
            self.assertIn('%"e_addr" = alloca {i64}*', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_user_exception_with_trivial_constructor_argument(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            raise MyError(41)
                        except MyError as e:
                            result = e.code + 1
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"handled"() personality', ir)
            self.assertIn('invoke void @"cy_throw"', ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertIn('invoke void @"MyError____init__"', handled_ir)
            self.assertIn('%"e_addr" = alloca {i64}*', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_user_exception_constructor_argument_call_uses_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def seed() -> int64:
                        return 41

                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            raise MyError(seed())
                        except MyError as e:
                            result = e.code + 1
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"handled"() personality', ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertIn('invoke i64 @"seed"', handled_ir)
            self.assertIn('invoke void @"MyError____init__"', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_user_exception_constructor_body_call_to_zero_cost_helper(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def normalize(value: int64) -> int64:
                        return value + 1

                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = normalize(code)

                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            raise MyError(41)
                        except MyError as e:
                            result = e.code
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"handled"() personality', ir)
            self.assertIn('define void @"MyError____init__"({i64}* %"self", i64 %"code")', ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertIn('invoke void @"MyError____init__"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            ctor_ir = ir[ir.index('define void @"MyError____init__"'):ir.index('define i64 @"handled"')]
            self.assertIn('call i64 @"normalize"', ctor_ir)
            self.assertNotIn("__cy_exc_state", ctor_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_user_exception_constructor_normal_finally_helper_keeps_clean_abi(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def mark(value: int64) -> int64:
                        global flag
                        flag = flag + 1
                        return value + 1

                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            global flag
                            temp: int64 = 0
                            try:
                                temp = mark(code)
                            finally:
                                flag = flag + 1
                            self.code = temp

                    def handled() -> int64:
                        try:
                            raise MyError(40)
                        except MyError as e:
                            return e.code + flag
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            ctor_ir = ir_function(ir, "MyError____init__")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define void @"MyError____init__"({i64}* %"self", i64 %"code")', ctor_ir)
            self.assertIn('call i64 @"mark"', ctor_ir)
            self.assertNotIn("__cy_exc_state", ctor_ir)
            self.assertNotIn("call_exc_flag", ctor_ir)
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('invoke void @"MyError____init__"', handled_ir)
            self.assertIn('zero_try_catch_0_MyError', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 43)

    def test_zero_cost_finally_raise_overrides_user_exception_and_cleans_payload(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    destroyed: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global destroyed
                            destroyed = destroyed + 1

                    def inner():
                        try:
                            raise MyError
                        finally:
                            raise RuntimeError

                    def handled() -> int64:
                        global destroyed
                        try:
                            inner()
                        except RuntimeError:
                            return destroyed
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define void @"inner"() personality', ir)
            self.assertIn('define i64 @"handled"() personality', ir)
            inner_ir = ir[ir.index('define void @"inner"()'):ir.index('define i64 @"handled"')]
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('landingpad {i8*, i32} cleanup', inner_ir)
            self.assertIn('call i8* @"cy_begin_catch"', inner_ir)
            self.assertIn('call void @"MyError____del__"', inner_ir)
            self.assertIn('call void @"cy_dealloc"', inner_ir)
            self.assertIn('call void @"cy_end_catch"()', inner_ir)
            self.assertIn('call void @"__cy_throw_RuntimeError_0"', inner_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            helper_ir = ir[ir.index('define void @"__cy_throw_RuntimeError_0"()'):]
            self.assertIn("cold", helper_ir)
            self.assertIn("noreturn", helper_ir)
            self.assertIn('call void @"cy_throw"', helper_ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertIn('invoke void @"inner"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 1)

    def test_zero_cost_finally_raise_with_clean_arg_overrides_user_exception_after_cleanup(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    destroyed: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global destroyed
                            destroyed = destroyed + 1

                    class Replacement(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def code() -> int64:
                        global destroyed
                        return destroyed + 41

                    def inner():
                        try:
                            raise MyError
                        finally:
                            raise Replacement(code())

                    def handled() -> int64:
                        try:
                            inner()
                        except Replacement as e:
                            return e.code
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define void @"inner"() personality', ir)
            inner_ir = ir[ir.index('define void @"inner"()'):ir.index('define i64 @"handled"')]
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('landingpad {i8*, i32} cleanup', inner_ir)
            self.assertIn('call i8* @"cy_begin_catch"', inner_ir)
            self.assertIn('call void @"MyError____del__"', inner_ir)
            self.assertIn('call void @"cy_dealloc"', inner_ir)
            self.assertIn('call void @"cy_end_catch"()', inner_ir)
            self.assertIn('call i64 @"code"()', inner_ir)
            self.assertIn('call void @"Replacement____init__"', inner_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertIn('invoke void @"inner"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_finally_raise_throwing_arg_overrides_user_exception_after_cleanup(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    destroyed: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global destroyed
                            destroyed = destroyed + 1

                    class Replacement(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def fail() -> int64:
                        raise RuntimeError
                        return 0

                    def inner():
                        try:
                            raise MyError
                        finally:
                            raise Replacement(fail())

                    def handled() -> int64:
                        try:
                            inner()
                        except RuntimeError:
                            return destroyed
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir_function(ir, "inner")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define void @"inner"() personality', inner_ir)
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('call i64 @"fail"()', inner_ir)
            self.assertIn('call void @"MyError____del__"', inner_ir)
            self.assertIn('call void @"cy_dealloc"', inner_ir)
            self.assertIn('call void @"cy_end_catch"()', inner_ir)
            self.assertIn('invoke void @"inner"()', handled_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 1)

    def test_zero_cost_finally_return_overrides_user_exception_and_cleans_payload(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    destroyed: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global destroyed
                            destroyed = destroyed + 1

                    def inner() -> int64:
                        global destroyed
                        try:
                            raise MyError
                        finally:
                            return destroyed
                        return 0

                    def main() -> int64:
                        return inner()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"inner"() personality', ir)
            inner_ir = ir[ir.index('define i64 @"inner"()'):ir.index('define i64 @"main"')]
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('landingpad {i8*, i32} cleanup', inner_ir)
            self.assertIn('call i8* @"cy_begin_catch"', inner_ir)
            self.assertIn('call void @"MyError____del__"', inner_ir)
            self.assertIn('call void @"cy_dealloc"', inner_ir)
            self.assertIn('call void @"cy_end_catch"()', inner_ir)
            self.assertIn('ret i64', inner_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 1)

    def test_zero_cost_conditional_finally_return_can_override_or_rethrow_user_exception(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    destroyed: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global destroyed
                            destroyed = destroyed + 1

                    def inner(override: bool) -> int64:
                        try:
                            raise MyError
                        finally:
                            if override:
                                return destroyed + 41
                        return 0

                    def handled(override: bool) -> int64:
                        try:
                            return inner(override)
                        except MyError:
                            return 5
                        return 0

                    def main() -> int64:
                        return handled(True) + handled(False)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir_function(ir, "inner")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"inner"(i1 %"override") personality', inner_ir)
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('call void @"MyError____del__"', inner_ir)
            self.assertIn('call void @"cy_dealloc"', inner_ir)
            self.assertIn('call void @"cy_end_catch"()', inner_ir)
            self.assertIn('call void @"cy_rethrow"', inner_ir)
            self.assertIn('invoke i64 @"inner"(i1 %"override")', handled_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 47)

    def test_zero_cost_conditional_finally_raise_can_override_or_rethrow_user_exception(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    destroyed: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global destroyed
                            destroyed = destroyed + 1

                    def inner(override: bool) -> int64:
                        try:
                            raise MyError
                        finally:
                            if override:
                                raise RuntimeError
                        return 0

                    def handled(override: bool) -> int64:
                        try:
                            return inner(override)
                        except RuntimeError:
                            return destroyed + 40
                        except MyError:
                            return 5
                        return 0

                    def main() -> int64:
                        return handled(True) + handled(False)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir_function(ir, "inner")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"inner"(i1 %"override") personality', inner_ir)
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('call void @"MyError____del__"', inner_ir)
            self.assertIn('call void @"cy_dealloc"', inner_ir)
            self.assertIn('call void @"cy_end_catch"()', inner_ir)
            self.assertIn('call void @"cy_rethrow"', inner_ir)
            self.assertIn('call void @"__cy_throw_RuntimeError_0"', inner_ir)
            self.assertIn('invoke i64 @"inner"(i1 %"override")', handled_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 46)

    def test_zero_cost_finally_return_helper_overrides_user_exception_after_cleanup(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    destroyed: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global destroyed
                            destroyed = destroyed + 1

                    def report() -> int64:
                        global destroyed
                        return destroyed + 41

                    def inner() -> int64:
                        try:
                            raise MyError
                        finally:
                            return report()
                        return 0

                    def main() -> int64:
                        return inner()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir[ir.index('define i64 @"inner"()'):ir.index('define i64 @"main"')]
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('landingpad {i8*, i32} cleanup', inner_ir)
            self.assertIn('call i8* @"cy_begin_catch"', inner_ir)
            self.assertIn('call void @"MyError____del__"', inner_ir)
            self.assertIn('call void @"cy_dealloc"', inner_ir)
            self.assertIn('call void @"cy_end_catch"()', inner_ir)
            self.assertIn('call i64 @"report"()', inner_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_finally_return_throwing_helper_overrides_user_exception_after_cleanup(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    destroyed: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global destroyed
                            destroyed = destroyed + 1

                    def fail() -> int64:
                        raise RuntimeError
                        return 0

                    def inner() -> int64:
                        try:
                            raise MyError
                        finally:
                            return fail()
                        return 0

                    def handled() -> int64:
                        try:
                            return inner()
                        except RuntimeError:
                            return destroyed
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir_function(ir, "inner")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('call i64 @"fail"()', inner_ir)
            self.assertIn('call void @"MyError____del__"', inner_ir)
            self.assertIn('call void @"cy_dealloc"', inner_ir)
            self.assertIn('call void @"cy_end_catch"()', inner_ir)
            self.assertIn('invoke i64 @"inner"()', handled_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 1)

    def test_zero_cost_finally_call_over_user_exception_cleans_old_payload(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    destroyed: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global destroyed
                            destroyed = destroyed + 1

                    def fail() -> int64:
                        raise RuntimeError
                        return 0

                    def inner() -> int64:
                        try:
                            raise MyError
                        finally:
                            fail()
                        return 0

                    def handled() -> int64:
                        try:
                            return inner()
                        except RuntimeError:
                            return destroyed
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir[ir.index('define i64 @"inner"('):ir.index('define i64 @"handled"')]
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('zero_finally_call_cleanup_landing:', inner_ir)
            self.assertIn('invoke i64 @"fail"()', inner_ir)
            self.assertIn('call void @"MyError____del__"', inner_ir)
            self.assertIn('call void @"cy_dealloc"', inner_ir)
            self.assertIn('call void @"cy_end_catch"()', inner_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 1)

    def test_zero_cost_finally_call_over_user_exception_from_callee_cleans_old_payload(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    destroyed: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global destroyed
                            destroyed = destroyed + 1

                    def raise_my() -> int64:
                        raise MyError
                        return 0

                    def fail() -> int64:
                        raise RuntimeError
                        return 0

                    def inner() -> int64:
                        try:
                            raise_my()
                        finally:
                            fail()
                        return 0

                    def handled() -> int64:
                        try:
                            return inner()
                        except RuntimeError:
                            return destroyed
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir[ir.index('define i64 @"inner"('):ir.index('define i64 @"handled"')]
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('zero_finally_call_cleanup_landing:', inner_ir)
            self.assertIn('invoke i64 @"raise_my"()', inner_ir)
            self.assertIn('invoke i64 @"fail"()', inner_ir)
            self.assertIn('call void @"MyError____del__"', inner_ir)
            self.assertIn('call void @"cy_dealloc"', inner_ir)
            self.assertIn('call void @"cy_end_catch"()', inner_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 1)

    def test_zero_cost_finally_pre_return_no_unwind_call_over_user_exception(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    destroyed: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global destroyed
                            destroyed = destroyed + 1

                    def mark() -> int64:
                        return 40

                    def inner() -> int64:
                        try:
                            raise MyError
                        finally:
                            mark()
                            return 42
                        return 0

                    def main() -> int64:
                        return inner()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir[ir.index('define i64 @"inner"('):ir.index('define i64 @"main"')]
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('landingpad {i8*, i32} cleanup', inner_ir)
            self.assertIn('call i64 @"mark"()', inner_ir)
            self.assertIn('call void @"MyError____del__"', inner_ir)
            self.assertIn('call void @"cy_dealloc"', inner_ir)
            self.assertIn('call void @"cy_end_catch"()', inner_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_finally_break_overrides_user_exception_and_cleans_payload(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    destroyed: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global destroyed
                            destroyed = destroyed + 1

                    def loop() -> int64:
                        global destroyed
                        while True:
                            try:
                                raise MyError
                            finally:
                                break
                        return destroyed

                    def main() -> int64:
                        return loop()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"loop"() personality', ir)
            loop_ir = ir[ir.index('define i64 @"loop"()'):ir.index('define i64 @"main"')]
            self.assertIn('zero_finally_cleanup:', loop_ir)
            self.assertIn('landingpad {i8*, i32} cleanup', loop_ir)
            self.assertIn('call i8* @"cy_begin_catch"', loop_ir)
            self.assertIn('call void @"MyError____del__"', loop_ir)
            self.assertIn('call void @"cy_dealloc"', loop_ir)
            self.assertIn('call void @"cy_end_catch"()', loop_ir)
            self.assertNotIn("__cy_exc_state", loop_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 1)

    def test_zero_cost_finally_continue_overrides_user_exception_and_cleans_payload(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    destroyed: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global destroyed
                            destroyed = destroyed + 1

                    def loop() -> int64:
                        global destroyed
                        i: int64 = 0
                        while i < 1:
                            i = i + 1
                            try:
                                raise MyError
                            finally:
                                continue
                        return destroyed

                    def main() -> int64:
                        return loop()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"loop"() personality', ir)
            loop_ir = ir[ir.index('define i64 @"loop"()'):ir.index('define i64 @"main"')]
            self.assertIn('zero_finally_cleanup:', loop_ir)
            self.assertIn('landingpad {i8*, i32} cleanup', loop_ir)
            self.assertIn('call i8* @"cy_begin_catch"', loop_ir)
            self.assertIn('call void @"MyError____del__"', loop_ir)
            self.assertIn('call void @"cy_dealloc"', loop_ir)
            self.assertIn('call void @"cy_end_catch"()', loop_ir)
            self.assertNotIn("__cy_exc_state", loop_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 1)

    def test_zero_cost_conditional_finally_break_can_override_or_rethrow_user_exception(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    destroyed: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global destroyed
                            destroyed = destroyed + 1

                    def handled(override: bool) -> int64:
                        global destroyed
                        while True:
                            try:
                                raise MyError
                            finally:
                                if override:
                                    break
                        return destroyed + 40

                    def run_rethrow() -> int64:
                        try:
                            return handled(False)
                        except MyError:
                            return 5
                        return 0

                    def main() -> int64:
                        return handled(True) + run_rethrow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"(i1 %"override") personality', handled_ir)
            self.assertIn('zero_finally_cleanup:', handled_ir)
            self.assertIn('call void @"MyError____del__"', handled_ir)
            self.assertIn('call void @"cy_dealloc"', handled_ir)
            self.assertIn('call void @"cy_end_catch"()', handled_ir)
            self.assertIn('call void @"cy_rethrow"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 46)

    def test_zero_cost_conditional_finally_continue_can_override_or_rethrow_user_exception(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    destroyed: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global destroyed
                            destroyed = destroyed + 1

                    def handled(override: bool) -> int64:
                        global destroyed
                        i: int64 = 0
                        while i < 1:
                            i = i + 1
                            try:
                                raise MyError
                            finally:
                                if override:
                                    continue
                        return destroyed + 40

                    def run_rethrow() -> int64:
                        try:
                            return handled(False)
                        except MyError:
                            return 5
                        return 0

                    def main() -> int64:
                        return handled(True) + run_rethrow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"(i1 %"override") personality', handled_ir)
            self.assertIn('zero_finally_cleanup:', handled_ir)
            self.assertIn('call void @"MyError____del__"', handled_ir)
            self.assertIn('call void @"cy_dealloc"', handled_ir)
            self.assertIn('call void @"cy_end_catch"()', handled_ir)
            self.assertIn('call void @"cy_rethrow"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 46)

    def test_zero_cost_user_exception_constructor_body_throwing_helper_is_caught_by_outer_try(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail() -> int64:
                        raise ValueError("bad")
                        return 1

                    class MyError(Exception):
                        code: int64

                        def __init__(self):
                            self.code = fail()

                    def handled() -> int64:
                        try:
                            raise MyError
                        except ValueError as e:
                            return len(e.message) + 39
                        except MyError:
                            return 1
                        return 2

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"handled"() personality', ir)
            self.assertIn('define void @"MyError____init__"({i64}* %"self")', ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertIn('invoke void @"MyError____init__"', handled_ir)
            self.assertIn('unwind label %"payload_ctor_cleanup_landing"', handled_ir)
            self.assertIn('payload_ctor_cleanup_landing:', handled_ir)
            self.assertIn('call void @"cy_dealloc"', handled_ir)
            self.assertIn('call void @"cy_end_catch"()', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            ctor_ir = ir[ir.index('define void @"MyError____init__"'):ir.index('define i64 @"handled"')]
            self.assertIn('call i64 @"fail"', ctor_ir)
            self.assertNotIn("__cy_exc_state", ctor_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_user_exception_constructor_body_call_to_container_leaf_helper(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def normalize(value: int64) -> int64:
                        values: list[int64] = [value]
                        return value + 1

                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = normalize(code)

                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            raise MyError(41)
                        except MyError as e:
                            result = e.code
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        normalize_ir = ir_function(ir, "normalize")
        ctor_ir = ir_function(ir, "MyError____init__")
        handled_ir = ir_function(ir, "handled")
        self.assertIn('define i64 @"normalize"(i64 %"value")', normalize_ir)
        self.assertIn('define void @"MyError____init__"({i64}* %"self", i64 %"code")', ctor_ir)
        self.assertIn('define i64 @"handled"() personality', handled_ir)
        self.assertIn('call i64 @"normalize"', ctor_ir)
        self.assertIn('invoke void @"MyError____init__"', handled_ir)
        self.assertIn('zero_try_catch_0_MyError', handled_ir)
        self.assertNotIn("__cy_exc_state", normalize_ir)
        self.assertNotIn("__cy_exc_state", ctor_ir)
        self.assertNotIn("__cy_exc_state", handled_ir)
        self.assertNotIn("call_exc_flag", handled_ir)

    def test_zero_cost_user_exception_binding_reraise_rethrows_payload_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def inner() -> int64:
                        result: int64 = 1
                        try:
                            raise MyError(41)
                        except MyError as e:
                            raise e
                        return result

                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            result = inner()
                        except MyError as e:
                            result = e.code + 1
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"inner"() personality', ir)
            self.assertIn('define i64 @"handled"() personality', ir)
            self.assertIn('call void @"cy_rethrow"', ir)
            inner_ir = ir[ir.index('define i64 @"inner"()'):ir.index('define i64 @"handled"')]
            self.assertIn('invoke void @"cy_throw"', inner_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertIn('invoke i64 @"inner"', handled_ir)
            self.assertIn('%"e_addr" = alloca {i64}*', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_user_exception_binding_alias_reraise_rethrows_payload_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def inner() -> int64:
                        result: int64 = 1
                        try:
                            raise MyError(41)
                        except MyError as e:
                            copy = e
                            raise copy
                        return result

                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            result = inner()
                        except MyError as e:
                            result = e.code + 1
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"inner"() personality', ir)
            inner_ir = ir[ir.index('define i64 @"inner"()'):ir.index('define i64 @"handled"')]
            self.assertIn('call void @"cy_rethrow"', inner_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_user_exception_raise_different_object_from_catch_closes_current_catch(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                        def __del__(self):
                            pass

                    class OtherError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def inner() -> int64:
                        result: int64 = 1
                        try:
                            raise MyError(41)
                        except MyError as e:
                            other = OtherError(50)
                            raise other
                        return result

                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            result = inner()
                        except OtherError as e:
                            result = e.code + 2
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"inner"() personality', ir)
            inner_ir = ir[ir.index('define i64 @"inner"()'):ir.index('define i64 @"handled"')]
            self.assertIn('call void @"MyError____del__"', inner_ir)
            self.assertIn('call void @"cy_dealloc"', inner_ir)
            self.assertIn('call void @"cy_end_catch"()', inner_ir)
            self.assertIn('invoke void @"cy_throw"', inner_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 52)

    def test_zero_cost_base_except_without_binding_catches_user_exception(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def handled() -> int64:
                        try:
                            raise MyError(47)
                        except Exception:
                            return 47
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            self.assertIn('define i64 @"handled"() personality', ir)
            handled_ir = ir[ir.index('define i64 @"handled"()'):ir.index('define i64 @"main"')]
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertIn('call void @"cy_end_catch"()', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 47)

    def test_eh_runtime_externs_are_declared_and_linked_from_support_sources(self):
        ir = str(LLVMCodeGen("eh_codegen").module)

        self.assertRegex(ir, rf'declare void @"{EH_THROW_SYMBOL}"\(i8\*')
        self.assertRegex(ir, rf'declare void @"{EH_RETHROW_SYMBOL}"\(i8\*')
        self.assertRegex(ir, rf'declare i8\* @"{EH_BEGIN_CATCH_SYMBOL}"\(i8\*')
        self.assertIn(f'declare void @"{EH_END_CATCH_SYMBOL}"()', ir)
        self.assertRegex(ir, rf'declare i64 @"{EH_CAUGHT_EXCEPTION_TYPE_ID_SYMBOL}"\(i8\*')
        self.assertRegex(ir, rf'declare i8\* @"{EH_CAUGHT_EXCEPTION_MESSAGE_PTR_SYMBOL}"\(i8\*')
        self.assertRegex(ir, rf'declare i64 @"{EH_CAUGHT_EXCEPTION_MESSAGE_LEN_SYMBOL}"\(i8\*')
        self.assertRegex(ir, rf'declare i8\* @"{EH_CAUGHT_EXCEPTION_PAYLOAD_SYMBOL}"\(i8\*')
        self.assertIn("support/eh.cpp", support_sources())

    def test_linked_runtime_throw_reaches_catch_all_landingpad(self):
        main = MirFunction(
            name="main",
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            uses_exception_abi=True,
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
            personality=DEFAULT_EH_PERSONALITY,
        )
        entry = main.new_block("entry")
        normal = main.new_block("normal")
        landing = main.new_block("landing")
        lp = MirVar(name="%lp")
        main.landing_blocks[landing.label] = MirLandingPad(
            label=landing.label,
            result=lp,
            cleanup=False,
            catches=[MirCatchClause(type_name=None, type_id=None, target_label="catch_all")],
        )
        entry.terminator = MirInvokeTerminator(
            callee=MirOperand(kind="const", value=EH_THROW_SYMBOL),
            args=(ll.Constant(ll.PointerType(ll.IntType(8)), None),),
            normal_label=normal.label,
            unwind_label=landing.label,
        )
        normal.terminator = MirInstr(opcode=Opcode.RET, lhs=MirOperand(kind="const", value=1))
        caught = MirVar(name="%caught")
        landing.instructions.append(MirBeginCatchInstr(landing_pad=lp, dest=caught))
        landing.instructions.append(MirEndCatchInstr())
        landing.terminator = MirInstr(opcode=Opcode.RET, lhs=MirOperand(kind="const", value=42))

        module = MirModule(name="eh_runtime", functions=[main])
        ir = LLVMCodeGen("eh_runtime").generate_ir(module)

        linked = link_support_into_module(ir)
        with tempfile.TemporaryDirectory() as tmpdir:
            obj_path = os.path.join(tmpdir, "eh_runtime.o")
            exe_path = os.path.join(tmpdir, "eh_runtime")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_caught_exception_field_instrs_emit_runtime_reader_calls(self):
        may_throw = MirFunction(name="may_throw", return_type=None)
        caller = MirFunction(
            name="caller",
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            uses_exception_abi=True,
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
            personality=DEFAULT_EH_PERSONALITY,
        )
        entry = caller.new_block("entry")
        normal = caller.new_block("normal")
        landing = caller.new_block("landing")
        lp = MirVar(name="%lp")
        caught = MirVar(name="%caught")
        caught_type = MirVar(name="%caught_type", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        caught_message_ptr = MirVar(name="%caught_message_ptr", type=HirUrefType())
        caught_message_len = MirVar(name="%caught_message_len", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        caught_payload = MirVar(name="%caught_payload", type=HirUrefType())
        caller.landing_blocks[landing.label] = MirLandingPad(
            label=landing.label,
            result=lp,
            cleanup=False,
            catches=[MirCatchClause(type_name=None, type_id=None, target_label="catch_all")],
        )
        entry.terminator = MirInvokeTerminator(
            callee=MirOperand(kind="const", value="may_throw"),
            args=(),
            normal_label=normal.label,
            unwind_label=landing.label,
        )
        normal.terminator = MirInstr(opcode=Opcode.RET, lhs=MirOperand(kind="const", value=1))
        landing.instructions.extend([
            MirBeginCatchInstr(landing_pad=lp, dest=caught),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught,
                field=MirCaughtExceptionField.TYPE_ID,
                dest=caught_type,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught,
                field=MirCaughtExceptionField.MESSAGE_PTR,
                dest=caught_message_ptr,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught,
                field=MirCaughtExceptionField.MESSAGE_LEN,
                dest=caught_message_len,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught,
                field=MirCaughtExceptionField.PAYLOAD,
                dest=caught_payload,
            ),
            MirEndCatchInstr(),
        ])
        landing.terminator = MirInstr(opcode=Opcode.RET, lhs=MirOperand(kind="var", value=caught_type))

        ir = LLVMCodeGen("eh_fields").generate_ir(MirModule(name="eh_fields", functions=[may_throw, caller]))

        self.assertIn(f'call i64 @"{EH_CAUGHT_EXCEPTION_TYPE_ID_SYMBOL}"', ir)
        self.assertIn(f'call i8* @"{EH_CAUGHT_EXCEPTION_MESSAGE_PTR_SYMBOL}"', ir)
        self.assertIn(f'call i64 @"{EH_CAUGHT_EXCEPTION_MESSAGE_LEN_SYMBOL}"', ir)
        self.assertIn(f'call i8* @"{EH_CAUGHT_EXCEPTION_PAYLOAD_SYMBOL}"', ir)
        llvm.parse_assembly(ir).verify()

    def test_catch_dispatch_terminator_emits_type_id_switch(self):
        may_throw = MirFunction(name="may_throw", return_type=None)
        caller = MirFunction(
            name="caller",
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            uses_exception_abi=True,
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
            personality=DEFAULT_EH_PERSONALITY,
        )
        entry = caller.new_block("entry")
        normal = caller.new_block("normal")
        landing = caller.new_block("landing")
        catch_value = caller.new_block("catch_value")
        catch_all = caller.new_block("catch_all")
        unmatched = caller.new_block("unmatched")
        catches = (
            MirCatchClause(type_name="ValueError", type_id=77, target_label=catch_value.label),
            MirCatchClause(type_name=None, type_id=None, target_label=catch_all.label),
        )
        entry.terminator = MirInvokeTerminator(
            callee=MirOperand(kind="const", value="may_throw"),
            args=(),
            normal_label=normal.label,
            unwind_label=landing.label,
        )
        normal.terminator = MirInstr(opcode=Opcode.RET, lhs=MirOperand(kind="const", value=1))
        sequence = build_catch_landing_sequence(
            caller,
            landing,
            landing_pad=MirLandingPad(label=landing.label, cleanup=False),
            catches=catches,
            unmatched_label=unmatched.label,
            name_prefix="caught",
        )
        catch_value.instructions.append(MirEndCatchInstr())
        catch_value.terminator = MirInstr(opcode=Opcode.RET, lhs=MirOperand(kind="const", value=77))
        catch_all.instructions.append(MirEndCatchInstr())
        catch_all.terminator = MirInstr(opcode=Opcode.RET, lhs=MirOperand(kind="const", value=9))
        unmatched.terminator = MirResumeTerminator(landing_pad=sequence.landing_pad.result)

        ir = LLVMCodeGen("eh_dispatch").generate_ir(MirModule(name="eh_dispatch", functions=[may_throw, caller]))

        self.assertRegex(ir, r'switch i64 %"?caught_type"?, label %"?catch_all"?')
        self.assertRegex(ir, r'i64 77, label %"?catch_value"?')
        llvm.parse_assembly(ir).verify()

    def test_try_catch_layout_unmatched_block_lowers_to_resume(self):
        may_throw = MirFunction(name="may_throw", return_type=None)
        caller = MirFunction(
            name="caller",
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            uses_exception_abi=True,
            exception_lowering_mode=ExceptionLoweringMode.ZERO_COST,
        )
        entry = caller.new_block("entry")
        normal = caller.new_block("normal")
        layout = build_try_catch_layout(
            caller,
            name_prefix="try0",
            catch_names=("value",),
            catches=(MirCatchClause(type_name="ValueError", type_id=77, target_label="try0_catch_value"),),
        )
        entry.terminator = MirInvokeTerminator(
            callee=MirOperand(kind="const", value="may_throw"),
            args=(),
            normal_label=normal.label,
            unwind_label=layout.landing_block.label,
        )
        normal.terminator = MirInstr(opcode=Opcode.RET, lhs=MirOperand(kind="const", value=1))
        layout.catch_blocks[0].instructions.append(MirEndCatchInstr())
        layout.catch_blocks[0].terminator = MirInstr(opcode=Opcode.RET, lhs=MirOperand(kind="const", value=77))
        layout.after_block.terminator = MirInstr(opcode=Opcode.RET, lhs=MirOperand(kind="const", value=0))

        ir = LLVMCodeGen("eh_layout").generate_ir(MirModule(name="eh_layout", functions=[may_throw, caller]))

        self.assertIn("resume {i8*, i32}", ir)
        self.assertRegex(ir, r'i64 77, label %"?try0_catch_value"?')
        llvm.parse_assembly(ir).verify()

    def test_linked_runtime_catch_helpers_read_thrown_exception_fields(self):
        ir = textwrap.dedent(f"""
            ; ModuleID = "eh_runtime_fields"
            target triple = "{llvm.get_default_triple()}"
            @message = private unnamed_addr constant [2 x i8] c"ok"
            @payload = private global i8 0

            declare void @"{EH_THROW_SYMBOL}"(i8*)
            declare i8* @"{EH_BEGIN_CATCH_SYMBOL}"(i8*)
            declare void @"{EH_END_CATCH_SYMBOL}"()
            declare i64 @"{EH_CAUGHT_EXCEPTION_TYPE_ID_SYMBOL}"(i8*)
            declare i8* @"{EH_CAUGHT_EXCEPTION_MESSAGE_PTR_SYMBOL}"(i8*)
            declare i64 @"{EH_CAUGHT_EXCEPTION_MESSAGE_LEN_SYMBOL}"(i8*)
            declare i8* @"{EH_CAUGHT_EXCEPTION_PAYLOAD_SYMBOL}"(i8*)
            declare i32 @"__cy_personality_v0"(i32, i32, i64, i8*, i8*)

            define i64 @"main"() personality i32 (i32, i32, i64, i8*, i8*)* @"__cy_personality_v0" {{
            entry:
              %obj = alloca {{ i64, {{ i8*, i64 }}, i8* }}
              %typep = getelementptr {{ i64, {{ i8*, i64 }}, i8* }}, {{ i64, {{ i8*, i64 }}, i8* }}* %obj, i32 0, i32 0
              store i64 77, i64* %typep
              %msgptrp = getelementptr {{ i64, {{ i8*, i64 }}, i8* }}, {{ i64, {{ i8*, i64 }}, i8* }}* %obj, i32 0, i32 1, i32 0
              store i8* getelementptr ([2 x i8], [2 x i8]* @message, i32 0, i32 0), i8** %msgptrp
              %msglenp = getelementptr {{ i64, {{ i8*, i64 }}, i8* }}, {{ i64, {{ i8*, i64 }}, i8* }}* %obj, i32 0, i32 1, i32 1
              store i64 2, i64* %msglenp
              %payloadp = getelementptr {{ i64, {{ i8*, i64 }}, i8* }}, {{ i64, {{ i8*, i64 }}, i8* }}* %obj, i32 0, i32 2
              store i8* @payload, i8** %payloadp
              %erased = bitcast {{ i64, {{ i8*, i64 }}, i8* }}* %obj to i8*
              invoke void @"{EH_THROW_SYMBOL}"(i8* %erased) to label %normal unwind label %landing

            normal:
              ret i64 1

            landing:
              %lp = landingpad {{ i8*, i32 }} catch i8* null
              %exn = extractvalue {{ i8*, i32 }} %lp, 0
              %caught = call i8* @"{EH_BEGIN_CATCH_SYMBOL}"(i8* %exn)
              %type_id = call i64 @"{EH_CAUGHT_EXCEPTION_TYPE_ID_SYMBOL}"(i8* %caught)
              %message_ptr = call i8* @"{EH_CAUGHT_EXCEPTION_MESSAGE_PTR_SYMBOL}"(i8* %caught)
              %message_len = call i64 @"{EH_CAUGHT_EXCEPTION_MESSAGE_LEN_SYMBOL}"(i8* %caught)
              %payload_ptr = call i8* @"{EH_CAUGHT_EXCEPTION_PAYLOAD_SYMBOL}"(i8* %caught)
              call void @"{EH_END_CATCH_SYMBOL}"()
              %type_ok = icmp eq i64 %type_id, 77
              %message_ptr_ok = icmp ne i8* %message_ptr, null
              %message_len_ok = icmp eq i64 %message_len, 2
              %payload_ok = icmp eq i8* %payload_ptr, @payload
              %ok1 = and i1 %type_ok, %message_ptr_ok
              %ok2 = and i1 %message_len_ok, %payload_ok
              %ok = and i1 %ok1, %ok2
              %result = select i1 %ok, i64 37, i64 2
              ret i64 %result
            }}
        """).strip()

        linked = link_support_into_module(ir)
        with tempfile.TemporaryDirectory() as tmpdir:
            obj_path = os.path.join(tmpdir, "eh_runtime_fields.o")
            exe_path = os.path.join(tmpdir, "eh_runtime_fields")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 37)


if __name__ == "__main__":
    unittest.main()
