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
from cyc.hir.nodes import HirFuncType, HirFunction, HirParam, HirPrimitiveType, HirUrefType, HirUnresolvedType, PrimitiveKind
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
from cyc.mir.exception_abi import ExceptionLoweringMode, exception_state_param_type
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
    def test_clean_dynamic_dispatch_type_helpers_omit_exception_state(self):
        codegen = LLVMCodeGen("clean_dynamic_dispatch_types")
        int64 = HirPrimitiveType(PrimitiveKind.INT64)
        callable_type = HirFuncType(params=[int64], return_type=int64)
        method = HirFunction(
            name="run",
            params=[
                HirParam("self", HirUnresolvedType("Base")),
                HirParam("value", int64),
            ],
            return_type=int64,
        )
        exception_state_type = codegen._llvm_type(exception_state_param_type())

        legacy_callable_fn = codegen._llvm_function_type(callable_type)
        clean_callable_fn = codegen._llvm_clean_function_type(callable_type)
        legacy_callable_value = codegen._llvm_callable_type(callable_type)
        clean_callable_value = codegen._llvm_clean_callable_type(callable_type)
        legacy_vref_wrapper = codegen._vref_wrapper_function_type(method)
        clean_vref_wrapper = codegen._vref_clean_wrapper_function_type(method)

        self.assertEqual(len(legacy_callable_fn.args), len(clean_callable_fn.args) + 1)
        self.assertEqual(str(legacy_callable_fn.args[-1]), str(exception_state_type))
        self.assertNotIn(str(exception_state_type), [str(arg) for arg in clean_callable_fn.args])
        self.assertEqual(
            str(legacy_callable_value.elements[0].pointee.args[-1]),
            str(exception_state_type),
        )
        self.assertNotIn(
            str(exception_state_type),
            [str(arg) for arg in clean_callable_value.elements[0].pointee.args],
        )
        self.assertEqual(len(legacy_vref_wrapper.args), len(clean_vref_wrapper.args) + 1)
        self.assertEqual(str(legacy_vref_wrapper.args[-1]), str(exception_state_type))
        self.assertNotIn(str(exception_state_type), [str(arg) for arg in clean_vref_wrapper.args])

    def test_clean_callable_thunk_omits_exception_state(self):
        codegen = LLVMCodeGen("clean_callable_thunk")
        int64 = HirPrimitiveType(PrimitiveKind.INT64)
        callable_type = HirFuncType(params=[int64], return_type=int64)
        hir_func = HirFunction(
            name="inc",
            params=[HirParam("x", int64)],
            return_type=int64,
        )
        real_fn = ll.Function(
            codegen._llvm_module,
            ll.FunctionType(codegen._int64, [codegen._int64]),
            "inc",
        )
        codegen._func_cache["inc"] = real_fn
        block = real_fn.append_basic_block("entry")
        builder = ll.IRBuilder(block)
        builder.ret(real_fn.args[0])

        thunk = codegen._callable_clean_thunk("inc", hir_func, callable_type)
        thunk_ir = str(thunk)

        self.assertIn('define internal i64 @"__cy_callable_clean_thunk_inc_', thunk_ir)
        self.assertEqual(len(thunk.function_type.args), 2)
        self.assertNotIn(str(codegen._llvm_type(exception_state_param_type())), [str(arg) for arg in thunk.function_type.args])
        self.assertIn('call i64 @"inc"(i64 %".2")', thunk_ir)
        self.assertNotIn("__cy_exc_state", thunk_ir)
        self.assertNotIn("call_exc_flag", thunk_ir)
        llvm.parse_assembly(str(codegen._llvm_module)).verify()

    def test_clean_callable_function_ptr_value_uses_clean_thunk_type(self):
        codegen = LLVMCodeGen("clean_callable_function_ptr_value")
        int64 = HirPrimitiveType(PrimitiveKind.INT64)
        callable_type = HirFuncType(params=[int64], return_type=int64)
        hir_func = HirFunction(
            name="inc",
            params=[HirParam("x", int64)],
            return_type=int64,
        )
        real_fn = ll.Function(
            codegen._llvm_module,
            ll.FunctionType(codegen._int64, [codegen._int64]),
            "inc",
        )
        codegen._func_cache["inc"] = real_fn
        real_block = real_fn.append_basic_block("entry")
        real_builder = ll.IRBuilder(real_block)
        real_builder.ret(real_fn.args[0])

        owner = ll.Function(codegen._llvm_module, ll.FunctionType(codegen._void, []), "owner")
        codegen._builder = ll.IRBuilder(owner.append_basic_block("entry"))
        dest = MirVar("%f", type=callable_type, callable_abi="clean")
        instr = MirInstr(opcode=Opcode.CALL, dest=dest)

        codegen._emit_function_ptr_value(instr, ["inc", hir_func])
        codegen._builder.ret_void()

        value = codegen._lookup_mir_var(dest)
        self.assertEqual(str(value.type), str(codegen._llvm_clean_callable_type(callable_type)))
        self.assertIn('define internal i64 @"__cy_callable_clean_thunk_inc_', str(codegen._llvm_module))
        self.assertNotIn(str(codegen._llvm_type(exception_state_param_type())), str(value.type))
        llvm.parse_assembly(str(codegen._llvm_module)).verify()

    def test_clean_callable_indirect_call_omits_exception_state_arg(self):
        codegen = LLVMCodeGen("clean_callable_indirect_call")
        int64 = HirPrimitiveType(PrimitiveKind.INT64)
        callable_type = HirFuncType(params=[int64], return_type=int64)
        clean_callable_type = codegen._llvm_clean_callable_type(callable_type)
        caller = ll.Function(
            codegen._llvm_module,
            ll.FunctionType(codegen._int64, [clean_callable_type, codegen._int64]),
            "caller",
        )
        block = caller.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
        f_var = MirVar("%f", type=callable_type, callable_abi="clean")
        x_var = MirVar("%x", type=int64)
        result_var = MirVar("%result", type=int64)
        caller.args[0].name = "f"
        caller.args[1].name = "x"
        codegen._bind_mir_var(f_var, caller.args[0])
        codegen._bind_mir_var(x_var, caller.args[1])
        instr = MirInstr(
            opcode=Opcode.CALL,
            dest=result_var,
            lhs=MirOperand(kind="var", value=f_var, type=callable_type),
            rhs=MirOperand(kind="const", value=[x_var]),
        )

        codegen._emit_indirect_function_call(instr, [x_var])
        codegen._builder.ret(codegen._lookup_mir_var(result_var))

        caller_ir = str(caller)
        self.assertIn('call i64 %"callable_code"', caller_ir)
        self.assertNotIn(str(codegen._llvm_type(exception_state_param_type())), caller_ir)
        self.assertNotIn("__cy_exc_state", caller_ir)
        self.assertNotIn("call_exc_flag", caller_ir)
        llvm.parse_assembly(str(codegen._llvm_module)).verify()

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

    def test_trivial_list_parameter_and_return_use_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def grow(values: list[int64]) -> int64:
                        values.append(9)
                        return len(values)

                    def make_values() -> list[int64]:
                        values: list[int64] = [1, 2]
                        return values

                    def main() -> int64:
                        original: list[int64] = [1, 2]
                        returned: list[int64] = make_values()
                        return grow(original) * 10 + len(original) + len(returned)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        grow_ir = ir_function(ir, "grow")
        make_ir = ir_function(ir, "make_values")
        main_ir = ir_function(ir, "main")
        self.assertIn('define i64 @"grow"(i8* %"values")', grow_ir)
        self.assertIn('define i8* @"make_values"()', make_ir)
        self.assertNotIn("__cy_exc_state", grow_ir)
        self.assertNotIn("__cy_exc_state", make_ir)
        self.assertNotIn("call_exc_flag", grow_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 34)

    def test_trivial_set_parameter_and_return_use_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def grow(values: set[int64]) -> int64:
                        values.add(9)
                        return len(values)

                    def make_values() -> set[int64]:
                        values: set[int64] = {1, 2, 2}
                        return values

                    def main() -> int64:
                        original: set[int64] = {1, 2, 2}
                        returned: set[int64] = make_values()
                        return grow(original) * 10 + len(original) + len(returned)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        grow_ir = ir_function(ir, "grow")
        make_ir = ir_function(ir, "make_values")
        main_ir = ir_function(ir, "main")
        self.assertIn('define i64 @"grow"(i8* %"values")', grow_ir)
        self.assertIn('define i8* @"make_values"()', make_ir)
        self.assertNotIn("__cy_exc_state", grow_ir)
        self.assertNotIn("__cy_exc_state", make_ir)
        self.assertNotIn("call_exc_flag", grow_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 34)

    def test_trivial_dict_parameter_and_return_use_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def grow(values: dict[int64, int64]) -> int64:
                        values[3] = 9
                        return len(values)

                    def make_values() -> dict[int64, int64]:
                        values: dict[int64, int64] = {1: 10, 2: 20}
                        return values

                    def main() -> int64:
                        original: dict[int64, int64] = {1: 10, 2: 20}
                        returned: dict[int64, int64] = make_values()
                        return grow(original) * 10 + len(original) + len(returned)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        grow_ir = ir_function(ir, "grow")
        make_ir = ir_function(ir, "make_values")
        main_ir = ir_function(ir, "main")
        self.assertIn('define i64 @"grow"(i8* %"values")', grow_ir)
        self.assertIn('define i8* @"make_values"()', make_ir)
        self.assertNotIn("__cy_exc_state", grow_ir)
        self.assertNotIn("__cy_exc_state", make_ir)
        self.assertNotIn("call_exc_flag", grow_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 34)

    def test_constructor_call_to_container_helper_that_directly_raises_uses_zero_cost(self):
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

                    def handled() -> int64:
                        try:
                            make()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            normalize_ir = ir_function(ir, "normalize")
            ctor_ir = ir_function(ir, "Box____init__")
            make_ir = ir_function(ir, "make")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"normalize"(i64 %"value")', normalize_ir)
            self.assertIn('define void @"Box____init__"({i64}* %"self", i64 %"value")', ctor_ir)
            self.assertIn('define i64 @"make"()', make_ir)
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('call void @"cy_list_free"', normalize_ir)
            self.assertLess(
                normalize_ir.index('%"throw_exc_obj" = alloca'),
                normalize_ir.index('call void @"cy_list_free"'),
            )
            self.assertLess(
                normalize_ir.index('call void @"cy_list_free"'),
                normalize_ir.index('call void @"cy_throw"'),
            )
            self.assertIn('call i64 @"normalize"', ctor_ir)
            self.assertIn('call void @"Box____init__"', make_ir)
            self.assertIn('invoke i64 @"make"', handled_ir)
            self.assertNotIn("__cy_exc_state", normalize_ir)
            self.assertNotIn("__cy_exc_state", ctor_ir)
            self.assertNotIn("__cy_exc_state", make_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", normalize_ir)
            self.assertNotIn("call_exc_flag", ctor_ir)
            self.assertNotIn("call_exc_flag", make_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

    def test_container_helper_calling_throwing_helper_uses_function_cleanup_landing(self):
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

                    def handled() -> int64:
                        try:
                            make()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            normalize_ir = ir_function(ir, "normalize")
            ctor_ir = ir_function(ir, "Box____init__")
            make_ir = ir_function(ir, "make")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"fail"(i64 %"value")', fail_ir)
            self.assertIn('define i64 @"normalize"(i64 %"value") personality', normalize_ir)
            self.assertIn('define void @"Box____init__"({i64}* %"self", i64 %"value")', ctor_ir)
            self.assertIn('define i64 @"make"()', make_ir)
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('invoke i64 @"fail"', normalize_ir)
            self.assertIn('unwind label %"function_cleanup_landing"', normalize_ir)
            self.assertIn('function_cleanup_landing:', normalize_ir)
            self.assertIn('call void @"cy_list_free"', normalize_ir)
            self.assertIn('resume {i8*, i32} %"function_cleanup_landing_lp"', normalize_ir)
            self.assertIn('call i64 @"normalize"', ctor_ir)
            self.assertIn('invoke i64 @"make"', handled_ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertNotIn("__cy_exc_state", normalize_ir)
            self.assertNotIn("__cy_exc_state", ctor_ir)
            self.assertNotIn("__cy_exc_state", make_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", normalize_ir)
            self.assertNotIn("call_exc_flag", ctor_ir)
            self.assertNotIn("call_exc_flag", make_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 42)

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

    def test_unrelated_generic_class_does_not_disable_module_lifecycle_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    value: int64 = 3

                    class Box[T]:
                        value: T

                        def __init__(self, value: T):
                            self.value = value

                    def main() -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return value
                        return 1
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        main_ir = ir_function(ir, "main")
        init_ir = ir_function(ir, "__cy_module_init")
        fini_ir = ir_function(ir, "__cy_module_fini")
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"__cy_module_init"()', main_ir)
        self.assertIn('invoke void @"__cy_module_fini"()', main_ir)
        self.assertNotIn("__cy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertIn('define void @"__cy_module_init"()', init_ir)
        self.assertNotIn("__cy_exc_state", init_ir)
        self.assertNotIn("call_exc_flag", init_ir)
        self.assertIn('define void @"__cy_module_fini"()', fini_ir)
        self.assertNotIn("__cy_exc_state", fini_ir)
        self.assertNotIn("call_exc_flag", fini_ir)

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

    def test_main_local_try_with_interface_only_base_module_global_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Named:
                        @interface
                        def name(self) -> int64:
                            return 0

                    class User(Named):
                        value: int64

                        def __init__(self, value: int64):
                            self.value = value

                        @interface
                        def name(self) -> int64:
                            return self.value

                    user: User = User(41)

                    def main() -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return user.name() + 1
                        return 1
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        main_ir = ir_function(ir, "main")
        init_ir = ir_function(ir, "__cy_module_init")
        user_init_ir = ir_function(ir, "User____init__")
        user_name_ir = ir_function(ir, "User__name")
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"__cy_module_init"()', main_ir)
        self.assertIn('invoke void @"cy_throw"', main_ir)
        self.assertNotIn("__cy_exc_state", main_ir)
        self.assertNotIn("entry_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertIn('define void @"__cy_module_init"() personality', init_ir)
        self.assertIn('invoke void @"User____init__"', init_ir)
        self.assertNotIn("__cy_exc_state", init_ir)
        self.assertNotIn("entry_exc_state", init_ir)
        self.assertNotIn("call_exc_flag", init_ir)
        self.assertNotIn("__cy_exc_state", user_init_ir)
        self.assertNotIn("__cy_exc_state", user_name_ir)

    def test_module_global_class_ignores_unrelated_legacy_sibling_method(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Box:
                        value: int64

                        def __init__(self, value: int64):
                            self.value = value

                        def legacy_boundary(self) -> callable[[int64], int64]:
                            base = 1
                            def fail_if(x: int64) -> int64:
                                if x == ref(base)():
                                    raise ValueError
                                return x + ref(base)()
                            return fail_if

                    box: Box = Box(41)

                    def main() -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return box.value + 1
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        main_ir = ir_function(ir, "main")
        init_ir = ir_function(ir, "__cy_module_init")
        ctor_ir = ir_function(ir, "Box____init__")
        legacy_ir = ir_function(ir, "Box__legacy_boundary")
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"__cy_module_init"()', main_ir)
        self.assertNotIn("__cy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertIn('define void @"__cy_module_init"() personality', init_ir)
        self.assertIn('invoke void @"Box____init__"', init_ir)
        self.assertNotIn("__cy_exc_state", init_ir)
        self.assertNotIn("call_exc_flag", init_ir)
        self.assertNotIn("__cy_exc_state", ctor_ir)
        self.assertIn(
            'define {i64 (i8*, i64, {i64, {i64, {i8*, i64}, i8*}}*)*, i8*} @"Box__legacy_boundary"({i64}* %"self")',
            legacy_ir,
        )
        self.assertNotIn("__cy_exc_state", legacy_ir)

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

    def test_callable_parameter_without_dynamic_call_uses_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def keep(f: callable[[int64], int64]) -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        keep_ir = ir_function(ir, "keep")
        self.assertIn('define i64 @"keep"({i64 (i8*, i64)*, i8*} %"f") personality', keep_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', keep_ir)
        self.assertNotIn("call_exc_flag", keep_ir)

    def test_returned_callable_target_uses_clean_callable_abi(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def inc(x: int64) -> int64:
                        return x + 1

                    def make() -> callable[[int64], int64]:
                        return inc
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        inc_ir = ir_function(ir, "inc")
        make_ir = ir_function(ir, "make")
        self.assertIn('define i64 @"inc"(i64 %"x")', inc_ir)
        self.assertIn('define {i64 (i8*, i64)*, i8*} @"make"()', make_ir)
        self.assertIn('define internal i64 @"__cy_callable_clean_thunk_inc_', ir)
        self.assertIn('call i64 @"inc"(i64 %".2")', ir)
        self.assertNotIn("__cy_exc_state", inc_ir)
        self.assertNotIn("__cy_exc_state", make_ir)
        self.assertNotIn("call_exc_flag", make_ir)
        llvm.parse_assembly(ir).verify()

    def test_forwarded_callable_parameter_preserves_clean_callable_abi(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def forward(f: callable[[int64], int64]) -> callable[[int64], int64]:
                        return f

                    def apply() -> int64:
                        f = forward(fail)
                        try:
                            return f(1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            forward_ir = ir_function(ir, "forward")
            apply_ir = ir_function(ir, "apply")
            self.assertIn('define i64 @"fail"(i64 %"x")', fail_ir)
            self.assertIn('define {i64 (i8*, i64)*, i8*} @"forward"({i64 (i8*, i64)*, i8*} %"f")', forward_ir)
            self.assertIn('define i64 @"apply"() personality', apply_ir)
            self.assertIn('call {i64 (i8*, i64)*, i8*} @"forward"(', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertNotIn("__cy_exc_state", forward_ir)
            self.assertNotIn("__cy_exc_state", apply_ir)
            self.assertNotIn("call_exc_flag", apply_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_forwarded_callable_call_result_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def forward(f: callable[[int64], int64]) -> callable[[int64], int64]:
                        return f

                    def apply() -> int64:
                        try:
                            return forward(fail)(1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            forward_ir = ir_function(ir, "forward")
            apply_ir = ir_function(ir, "apply")
            self.assertIn('define i64 @"fail"(i64 %"x")', fail_ir)
            self.assertIn('define {i64 (i8*, i64)*, i8*} @"forward"({i64 (i8*, i64)*, i8*} %"f")', forward_ir)
            self.assertIn('define i64 @"apply"() personality', apply_ir)
            self.assertIn('invoke {i64 (i8*, i64)*, i8*} @"forward"(', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertNotIn("__cy_exc_state", forward_ir)
            self.assertNotIn("__cy_exc_state", apply_ir)
            self.assertNotIn("call_exc_flag", apply_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_assigned_callable_target_uses_clean_callable_abi(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def inc(x: int64) -> int64:
                        return x + 1

                    def dec(x: int64) -> int64:
                        return x - 1

                    def choose(flag: bool) -> callable[[int64], int64]:
                        f: callable[[int64], int64] = inc
                        if flag:
                            f = dec
                        return f
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        inc_ir = ir_function(ir, "inc")
        dec_ir = ir_function(ir, "dec")
        choose_ir = ir_function(ir, "choose")
        self.assertIn('define i64 @"inc"(i64 %"x")', inc_ir)
        self.assertIn('define i64 @"dec"(i64 %"x")', dec_ir)
        self.assertIn('define {i64 (i8*, i64)*, i8*} @"choose"(i1 %"flag")', choose_ir)
        self.assertIn('define internal i64 @"__cy_callable_clean_thunk_inc_', ir)
        self.assertIn('define internal i64 @"__cy_callable_clean_thunk_dec_', ir)
        self.assertIn('call i64 @"inc"(i64 %".2")', ir)
        self.assertIn('call i64 @"dec"(i64 %".2")', ir)
        self.assertNotIn("__cy_exc_state", inc_ir)
        self.assertNotIn("__cy_exc_state", dec_ir)
        self.assertNotIn("__cy_exc_state", choose_ir)
        self.assertNotIn("call_exc_flag", choose_ir)
        llvm.parse_assembly(ir).verify()

    def test_local_callable_variable_uses_clean_indirect_invoke_in_try(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError("bad")
                        return x

                    def apply() -> int64:
                        f: callable[[int64], int64] = fail
                        try:
                            return f(1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        fail_ir = ir_function(ir, "fail")
        apply_ir = ir_function(ir, "apply")
        self.assertIn('define i64 @"fail"(i64 %"x")', fail_ir)
        self.assertIn('define i64 @"apply"() personality', apply_ir)
        self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
        self.assertIn('%"invoke_callable_code" = extractvalue {i64 (i8*, i64)*, i8*} %"load', apply_ir)
        self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
        self.assertIn('unwind label %"zero_try_landing"', apply_ir)
        self.assertNotIn("__cy_exc_state", fail_ir)
        self.assertNotIn("__cy_exc_state", apply_ir)
        self.assertNotIn("call_exc_flag", apply_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_callable_field_storage_uses_clean_callable_abi(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    class Box:
                        f: callable[[int64], int64]

                        def __init__(self, f: callable[[int64], int64]):
                            self.f = f

                    def apply(box: ref[Box]) -> int64:
                        f = box.f
                        try:
                            return f(1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        box: ref[Box] = new Box(fail)
                        return apply(box)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            init_ir = ir_function(ir, "Box____init__")
            apply_ir = ir_function(ir, "apply")
            self.assertIn('define i64 @"fail"(i64 %"x")', fail_ir)
            self.assertIn('define void @"Box____init__"({{i64 (i8*, i64)*, i8*}}* %"self", {i64 (i8*, i64)*, i8*} %"f")', init_ir)
            self.assertIn('define i64 @"apply"({{i64 (i8*, i64)*, i8*}}* %"box") personality', apply_ir)
            self.assertIn('%"gep', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertNotIn("__cy_exc_state", init_ir)
            self.assertNotIn("__cy_exc_state", apply_ir)
            self.assertNotIn("call_exc_flag", apply_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_callable_field_direct_call_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    class Box:
                        f: callable[[int64], int64]

                        def __init__(self, f: callable[[int64], int64]):
                            self.f = f

                    def apply(box: ref[Box]) -> int64:
                        try:
                            return box.f(1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        box: ref[Box] = new Box(fail)
                        return apply(box)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            init_ir = ir_function(ir, "Box____init__")
            apply_ir = ir_function(ir, "apply")
            self.assertIn('define i64 @"fail"(i64 %"x")', fail_ir)
            self.assertIn('define void @"Box____init__"({{i64 (i8*, i64)*, i8*}}* %"self", {i64 (i8*, i64)*, i8*} %"f")', init_ir)
            self.assertIn('define i64 @"apply"({{i64 (i8*, i64)*, i8*}}* %"box") personality', apply_ir)
            self.assertIn('%"gep', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertNotIn("__cy_exc_state", init_ir)
            self.assertNotIn("__cy_exc_state", apply_ir)
            self.assertNotIn("call_exc_flag", apply_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_tuple_callable_field_dynamic_index_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    class Box:
                        funcs: tuple[callable[[int64], int64], callable[[int64], int64]]

                        def __init__(self, funcs: tuple[callable[[int64], int64], callable[[int64], int64]]):
                            self.funcs = funcs

                    def apply(box: ref[Box], idx: int64) -> int64:
                        try:
                            return box.funcs[idx](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        funcs: tuple[callable[[int64], int64], callable[[int64], int64]] = (fail, fail)
                        box: ref[Box] = new Box(funcs)
                        return apply(box, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            init_ir = ir_function(ir, "Box____init__")
            apply_ir = ir_function(ir, "apply")
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertIn('define void @"Box____init__"', init_ir)
            self.assertNotIn("__cy_exc_state", init_ir)
            self.assertIn('define i64 @"apply"', apply_ir)
            self.assertIn("personality", apply_ir)
            self.assertIn("tuple_dyn_case0:", apply_ir)
            self.assertIn("tuple_dyn_case1:", apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertNotIn("__cy_exc_state", apply_ir)
            self.assertNotIn("call_exc_flag", apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_callable_field_constructor_raise_cleans_captured_env(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def make_fail(base: int64) -> callable[[int64], int64]:
                        def inner(x: int64) -> int64:
                            raise RuntimeError
                            return base + x
                        return inner

                    class Box:
                        f: callable[[int64], int64]

                        def __init__(self, f: callable[[int64], int64]):
                            self.f = f
                            raise ValueError

                    def handled() -> int64:
                        try:
                            box: ref[Box] = new Box(make_fail(10))
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        make_ir = ir_function(ir, "make_fail")
        ctor_ir = ir_function(ir, "Box____init__")
        handled_ir = ir_function(ir, "handled")
        self.assertIn('define {i64 (i8*, i64)*, i8*} @"make_fail"', make_ir)
        self.assertIn('define void @"Box____init__"({{i64 (i8*, i64)*, i8*}}* %"self", {i64 (i8*, i64)*, i8*} %"f")', ctor_ir)
        self.assertIn('callable_copy_done:', ctor_ir)
        self.assertIn('store {i64 (i8*, i64)*, i8*} %"callable_copy_value"', ctor_ir)
        self.assertNotIn('store {i64 (i8*, i64)*, i8*} %"f", {i64 (i8*, i64)*, i8*}* %"lvalue_gep', ctor_ir)
        self.assertIn('f_field_cleanup:', ctor_ir)
        self.assertIn('%"callable_free_env" = extractvalue {i64 (i8*, i64)*, i8*}', ctor_ir)
        self.assertIn('call void @"cy_dealloc"(i8* %"callable_free_env")', ctor_ir)
        self.assertIn('call void @"cy_throw"', ctor_ir)
        self.assertLess(
            ctor_ir.index('f_field_cleanup:'),
            ctor_ir.index('call void @"cy_throw"'),
        )
        self.assertIn('invoke void @"Box____init__"', handled_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handled_ir)
        self.assertIn('define internal i64 @"__cy_callable_clean_thunk_make_fail__local_inner_0_', ir)
        self.assertNotIn('define internal i64 @"__cy_callable_thunk_make_fail__local_inner_0_', ir)
        self.assertNotIn("__cy_exc_state", make_ir)
        self.assertNotIn("__cy_exc_state", ctor_ir)
        self.assertNotIn("call_exc_flag", ctor_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_callable_field_returned_from_method_preserves_clean_callable_abi(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    class Box:
                        f: callable[[int64], int64]

                        def __init__(self, f: callable[[int64], int64]):
                            self.f = f

                        def get(self) -> callable[[int64], int64]:
                            return self.f

                    def apply(box: ref[Box]) -> int64:
                        f = box.get()
                        try:
                            return f(1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        box: ref[Box] = new Box(fail)
                        return apply(box)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            init_ir = ir_function(ir, "Box____init__")
            get_ir = ir_function(ir, "Box__get")
            apply_ir = ir_function(ir, "apply")
            self.assertIn('define i64 @"fail"(i64 %"x")', fail_ir)
            self.assertIn('define void @"Box____init__"({{i64 (i8*, i64)*, i8*}}* %"self", {i64 (i8*, i64)*, i8*} %"f")', init_ir)
            self.assertIn('define {i64 (i8*, i64)*, i8*} @"Box__get"({{i64 (i8*, i64)*, i8*}}* %"self")', get_ir)
            self.assertIn('define i64 @"apply"({{i64 (i8*, i64)*, i8*}}* %"box") personality', apply_ir)
            self.assertIn('call {i64 (i8*, i64)*, i8*} @"Box__get"(', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertNotIn("__cy_exc_state", init_ir)
            self.assertNotIn("__cy_exc_state", get_ir)
            self.assertNotIn("__cy_exc_state", apply_ir)
            self.assertNotIn("call_exc_flag", apply_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_unrelated_nested_callable_field_does_not_disable_clean_method_call(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def inc(x: int64) -> int64:
                        return x + 1

                    class Box:
                        value: int64
                        callbacks: tuple[callable[[int64], int64]]

                        def get(self) -> int64:
                            return self.value

                    def use(box: ref[Box]) -> int64:
                        return box().get()

                    def main() -> int64:
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        get_ir = ir_function(ir, "Box__get")
        use_ir = ir_function(ir, "use")
        self.assertIn('define i64 @"Box__get"', get_ir)
        self.assertIn('define i64 @"use"', use_ir)
        self.assertIn('call i64 @"Box__get"', use_ir)
        self.assertNotIn("__cy_exc_state", get_ir)
        self.assertNotIn("call_exc_flag", get_ir)
        self.assertNotIn("__cy_exc_state", use_ir)
        self.assertNotIn("call_exc_flag", use_ir)
        llvm.parse_assembly(ir).verify()

    def test_inherited_class_value_call_result_can_feed_by_value_param(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        value: int64

                    class Child(Base):
                        extra: int64

                        def __init__(self, value: int64):
                            self.value = value
                            self.extra = value + 1

                        def get(self) -> int64:
                            return self.value + self.extra

                    def make() -> Child:
                        return Child(41)

                    def use(item: Child) -> int64:
                        return item.get()

                    def main() -> int64:
                        return use(make())
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            llvm.parse_assembly(ir).verify()

            make_ir = ir_function(ir, "make")
            use_ir = ir_function(ir, "use__class_item_Child")
            self.assertIn('define {i64, i64} @"make"', make_ir)
            self.assertIn('define i64 @"use__class_item_Child"({i64, i64}* %"item"', use_ir)

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 83)

    def test_callable_method_call_result_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    class Box:
                        f: callable[[int64], int64]

                        def __init__(self, f: callable[[int64], int64]):
                            self.f = f

                        def get(self) -> callable[[int64], int64]:
                            return self.f

                    def apply(box: ref[Box]) -> int64:
                        try:
                            return box.get()(1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        box: ref[Box] = new Box(fail)
                        return apply(box)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            init_ir = ir_function(ir, "Box____init__")
            get_ir = ir_function(ir, "Box__get")
            apply_ir = ir_function(ir, "apply")
            self.assertIn('define i64 @"fail"(i64 %"x")', fail_ir)
            self.assertIn('define void @"Box____init__"({{i64 (i8*, i64)*, i8*}}* %"self", {i64 (i8*, i64)*, i8*} %"f")', init_ir)
            self.assertIn('define {i64 (i8*, i64)*, i8*} @"Box__get"({{i64 (i8*, i64)*, i8*}}* %"self")', get_ir)
            self.assertIn('define i64 @"apply"({{i64 (i8*, i64)*, i8*}}* %"box") personality', apply_ir)
            self.assertIn('invoke {i64 (i8*, i64)*, i8*} @"Box__get"(', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertNotIn("__cy_exc_state", init_ir)
            self.assertNotIn("__cy_exc_state", get_ir)
            self.assertNotIn("__cy_exc_state", apply_ir)
            self.assertNotIn("call_exc_flag", apply_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_by_value_captured_callable_result_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def make_fail(base: int64) -> callable[[int64], int64]:
                        def fail_if(x: int64) -> int64:
                            if x == base:
                                raise ValueError
                            return x + base
                        return fail_if

                    def apply() -> int64:
                        try:
                            f = make_fail(1)
                            return f(1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            make_ir = ir_function(ir, "make_fail")
            nested_ir = ir_function(ir, "make_fail__local_fail_if_0")
            apply_ir = ir_function(ir, "apply")
            self.assertIn('define {i64 (i8*, i64)*, i8*} @"make_fail"(i64 %"base")', make_ir)
            self.assertIn('define i64 @"make_fail__local_fail_if_0"(i64 %"x", i64 %"base")', nested_ir)
            self.assertIn('define i64 @"apply"() personality', apply_ir)
            self.assertIn('invoke {i64 (i8*, i64)*, i8*} @"make_fail"(i64 1)', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('%"callable_free_env" = extractvalue {i64 (i8*, i64)*, i8*} %"callable_cleanup', apply_ir)
            self.assertIn('call void @"cy_dealloc"(i8* %"callable_free_env")', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_make_fail__local_fail_if_0_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_make_fail__local_fail_if_0_', ir)
            self.assertNotIn("__cy_exc_state", make_ir)
            self.assertNotIn("__cy_exc_state", nested_ir)
            self.assertNotIn("__cy_exc_state", apply_ir)
            self.assertNotIn("call_exc_flag", apply_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_by_value_captured_callable_function_cleanup_frees_env_before_resume(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def make_fail(base: int64) -> callable[[int64], int64]:
                        def fail_if(x: int64) -> int64:
                            if x == base:
                                raise ValueError
                            return x + base
                        return fail_if

                    def caller() -> int64:
                        values: list[int64] = [1]
                        f = make_fail(1)
                        return f(1)

                    def handled() -> int64:
                        try:
                            return caller()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            caller_ir = ir_function(ir, "caller")
            handled_ir = ir_function(ir, "handled")
            cleanup_ir = caller_ir[
                caller_ir.index("function_cleanup_landing:"):
                caller_ir.index("invoke_normal:")
            ]
            self.assertIn('define i64 @"caller"() personality', caller_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', caller_ir)
            self.assertIn('unwind label %"function_cleanup_landing"', caller_ir)
            self.assertIn('%"callable_free_env" = extractvalue {i64 (i8*, i64)*, i8*} %"callable_cleanup', cleanup_ir)
            self.assertIn('call void @"cy_dealloc"(i8* %"callable_free_env")', caller_ir)
            self.assertIn('call void @"cy_list_free"', caller_ir)
            self.assertIn('resume {i8*, i32} %"function_cleanup_landing_lp"', caller_ir)
            self.assertIn('invoke i64 @"caller"()', handled_ir)
            self.assertNotIn("__cy_exc_state", caller_ir)
            self.assertNotIn("call_exc_flag", caller_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_by_ref_captured_callable_result_keeps_legacy_value_without_polluting_factory(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def make_fail() -> callable[[int64], int64]:
                        base = 1
                        def fail_if(x: int64) -> int64:
                            if x == ref(base)():
                                raise ValueError
                            return x + ref(base)()
                        return fail_if

                    def apply() -> int64:
                        try:
                            f = make_fail()
                            return f(1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            make_ir = ir_function(ir, "make_fail")
            apply_ir = ir_function(ir, "apply")
            self.assertIn(
                'define {i64 (i8*, i64, {i64, {i64, {i8*, i64}, i8*}}*)*, i8*} @"make_fail"()',
                make_ir,
            )
            self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', make_ir)
            self.assertNotIn("call_exc_flag", make_ir)
            self.assertIn('@"__cy_callable_thunk_make_fail__local_fail_if_', make_ir)
            self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', apply_ir)
            self.assertIn("call_exc_flag", apply_ir)
            self.assertNotIn('define i64 @"apply"() personality', apply_ir)
            llvm.parse_assembly(ir).verify()

    def test_compile_time_function_alias_does_not_force_callable_abi(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def inc(x: int64) -> int64:
                        return x + 1

                    def use_alias() -> int64:
                        f = inc
                        return f(41)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        inc_ir = ir_function(ir, "inc")
        alias_ir = ir_function(ir, "use_alias")
        self.assertIn('define i64 @"inc"(i64 %"x")', inc_ir)
        self.assertNotIn("__cy_exc_state", inc_ir)
        self.assertIn('call i64 @"inc"(i64 41)', alias_ir)
        self.assertNotIn("__cy_exc_state", alias_ir)
        self.assertNotIn("call_exc_flag", alias_ir)
        llvm.parse_assembly(ir).verify()

    def test_keyword_callable_argument_target_uses_clean_callable_abi(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def inc(x: int64) -> int64:
                        return x + 1

                    def consume(f: callable[[int64], int64]) -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return 42
                        return 0

                    def use() -> int64:
                        return consume(f=inc)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        inc_ir = ir_function(ir, "inc")
        consume_ir = ir_function(ir, "consume")
        use_ir = ir_function(ir, "use")
        self.assertIn('define i64 @"inc"(i64 %"x")', inc_ir)
        self.assertIn('define i64 @"consume"({i64 (i8*, i64)*, i8*} %"f") personality', consume_ir)
        self.assertNotIn('%"__cy_exc_state"', consume_ir.split("{", 1)[0])
        self.assertIn('call i64 @"consume"(', use_ir)
        self.assertNotIn("__cy_exc_state", use_ir)
        self.assertIn('define internal i64 @"__cy_callable_clean_thunk_inc_', ir)
        self.assertIn('call i64 @"inc"(i64 %".2")', ir)
        llvm.parse_assembly(ir).verify()

    def test_runtime_callable_param_call_uses_clean_indirect_invoke_for_param_cleanup(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def inc(x: int64) -> int64:
                        return x + 1

                    def apply(f: callable[[int64], int64]) -> int64:
                        return f(41)

                    def main() -> int64:
                        return apply(inc)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inc_ir = ir_function(ir, "inc")
            apply_ir = ir_function(ir, "apply")
            main_ir = ir_function(ir, "main")
            self.assertIn('define i64 @"inc"(i64 %"x")', inc_ir)
            self.assertIn('define i64 @"apply"({i64 (i8*, i64)*, i8*} %"f") personality', apply_ir)
            self.assertRegex(apply_ir, r'%"load\d+" = load \{i64 \(i8\*, i64\)\*, i8\*\}, \{i64 \(i8\*, i64\)\*, i8\*\}\* %"f_addr"')
            self.assertRegex(apply_ir, r'%"invoke_callable_code" = extractvalue \{i64 \(i8\*, i64\)\*, i8\*\} %"load\d+", 0')
            self.assertRegex(apply_ir, r'%"invoke_callable_env" = extractvalue \{i64 \(i8\*, i64\)\*, i8\*\} %"load\d+", 1')
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 41)', apply_ir)
            self.assertIn('unwind label %"function_cleanup_landing"', apply_ir)
            self.assertIn('function_cleanup_landing:', apply_ir)
            self.assertIn('resume {i8*, i32} %"function_cleanup_landing_lp"', apply_ir)
            self.assertIn('invoke i64 @"apply"(', main_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_inc_', ir)
            self.assertIn('call i64 @"inc"(i64 %".2")', ir)
            self.assertNotIn("__cy_exc_state", inc_ir)
            self.assertNotIn("__cy_exc_state", apply_ir)
            self.assertNotIn("__cy_exc_state", main_ir)
            self.assertNotIn("call_exc_flag", apply_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_runtime_callable_param_call_with_owned_local_uses_function_cleanup_landing(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        def inner() -> int64:
                            return ref(x)()
                        raise ValueError
                        return x

                    def apply(f: callable[[int64], int64]) -> int64:
                        values: list[int64] = [1]
                        result = f(1)
                        return result + len(values)

                    def handled() -> int64:
                        try:
                            return apply(fail)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            apply_ir = ir_function(ir, "apply")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"apply"({i64 (i8*, i64)*, i8*} %"f") personality', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('unwind label %"function_cleanup_landing"', apply_ir)
            self.assertIn('function_cleanup_landing:', apply_ir)
            self.assertIn('call void @"cy_list_free"', apply_ir)
            self.assertIn('resume {i8*, i32} %"function_cleanup_landing_lp"', apply_ir)
            self.assertIn('invoke i64 @"apply"(', handled_ir)
            self.assertIn('zero_try_catch_0_ValueError:', handled_ir)
            self.assertNotIn("__cy_exc_state", apply_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", apply_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_list_callable_element_uses_clean_callable_storage_and_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def apply() -> int64:
                        values: list[callable[[int64], int64]] = [fail]
                        try:
                            return values[0](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        fail_ir = ir_function(ir, "fail")
        apply_ir = ir_function(ir, "apply")
        self.assertIn('define i64 @"fail"(i64 %"x")', fail_ir)
        self.assertIn('define i64 @"apply"() personality', apply_ir)
        self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
        self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
        self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
        self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
        self.assertIn('call void @"cy_list_free"', apply_ir)
        self.assertIn('call void @"__cy_callable_clean_dtor_', apply_ir)
        self.assertNotIn('__cy_exc_state', fail_ir)
        self.assertNotIn('__cy_exc_state', apply_ir)
        self.assertNotIn('call_exc_flag', apply_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_empty_list_callable_append_uses_clean_callable_storage_and_bridge(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        def inner() -> int64:
                            return ref(x)()
                        raise ValueError
                        return x

                    def apply() -> int64:
                        values: list[callable[[int64], int64]] = []
                        values.append(fail)
                        try:
                            return values[0](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        fail_ir = ir_function(ir, "fail")
        apply_ir = ir_function(ir, "apply")
        clean_thunk_match = re.search(
            r'define internal i64 @"(__cy_callable_clean_thunk_fail_[^"]+)"',
            ir,
        )
        self.assertIsNotNone(clean_thunk_match)
        clean_thunk_ir = ir_function(ir, clean_thunk_match.group(1))
        self.assertIn('define i64 @"fail"(i64 %"x")', fail_ir)
        self.assertNotIn('__cy_exc_state', fail_ir)
        self.assertIn('define i64 @"apply"() personality', apply_ir)
        self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
        self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
        self.assertIn('call i64 @"fail"(i64 %".2")', clean_thunk_ir)
        self.assertNotIn('__cy_exc_state', clean_thunk_ir)
        self.assertNotIn('call void @"cy_throw"', clean_thunk_ir)
        self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
        self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
        self.assertIn('call void @"__cy_callable_clean_dtor_', apply_ir)
        self.assertNotIn('__cy_exc_state', apply_ir)
        self.assertNotIn('call_exc_flag', apply_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_returned_list_callable_copy_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        def inner() -> int64:
                            return ref(x)()
                        raise ValueError
                        return x

                    def make_values() -> list[callable[[int64], int64]]:
                        values: list[callable[[int64], int64]] = []
                        values.append(fail)
                        return values

                    def apply() -> int64:
                        values = make_values()
                        try:
                            return values[0](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        make_ir = ir_function(ir, "make_values")
        apply_ir = ir_function(ir, "apply")
        self.assertIn('define i8* @"make_values"()', make_ir)
        self.assertIn('call void @"__cy_callable_clean_dtor_', make_ir)
        self.assertRegex(apply_ir, r'(call|invoke) i8\* @"make_values"\(\)')
        self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
        self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
        self.assertIn('call void @"__cy_callable_clean_dtor_', apply_ir)
        self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
        self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
        self.assertNotIn('__cy_exc_state', make_ir)
        self.assertNotIn('__cy_exc_state', apply_ir)
        self.assertNotIn('call_exc_flag', apply_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_list_callable_local_copy_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def apply(values: list[callable[[int64], int64]]) -> int64:
                        copy: list[callable[[int64], int64]] = values
                        try:
                            return copy[0](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply([fail])
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        fail_ir = ir_function(ir, "fail")
        apply_ir = ir_function(ir, "apply")
        self.assertNotIn('__cy_exc_state', fail_ir)
        self.assertIn('define i64 @"apply"(i8* %"values") personality', apply_ir)
        self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
        self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
        self.assertIn('call void @"__cy_callable_clean_dtor_', apply_ir)
        self.assertNotIn('__cy_exc_state', apply_ir)
        self.assertNotIn('call_exc_flag', apply_ir)
        self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
        self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_list_callable_rebind_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def apply(values: list[callable[[int64], int64]]) -> int64:
                        copy: list[callable[[int64], int64]] = []
                        copy = values
                        try:
                            return copy[0](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply([fail])
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            apply_ir = ir_function(ir, "apply")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"apply"(i8* %"values") personality', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertIn('call void @"__cy_callable_clean_dtor_', apply_ir)
            self.assertNotIn('__cy_exc_state', apply_ir)
            self.assertNotIn('call_exc_flag', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_list_callable_slice_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def apply() -> int64:
                        source: list[callable[[int64], int64]] = [fail]
                        values = source[:]
                        try:
                            return values[0](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            apply_ir = ir_function(ir, "apply")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"apply"() personality', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertIn('call void @"__cy_callable_clean_dtor_', apply_ir)
            self.assertNotIn('__cy_exc_state', apply_ir)
            self.assertNotIn('call_exc_flag', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_list_callable_concat_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def apply() -> int64:
                        left: list[callable[[int64], int64]] = [fail]
                        right: list[callable[[int64], int64]] = []
                        values = left + right
                        try:
                            return values[0](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            apply_ir = ir_function(ir, "apply")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"apply"() personality', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertIn('call void @"__cy_callable_clean_dtor_', apply_ir)
            self.assertNotIn('__cy_exc_state', apply_ir)
            self.assertNotIn('call_exc_flag', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_unused_nested_function_does_not_force_callable_target_legacy(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        def inner() -> int64:
                            return ref(x)()
                        raise ValueError
                        return x

                    def apply(f: callable[[int64], int64]) -> int64:
                        try:
                            return f(1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        legacy_values: tuple[callable[[int64], int64]] = (fail,)
                        return apply(fail)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            apply_ir = ir_function(ir, "apply")
            clean_thunk_match = re.search(
                r'define internal i64 @"(__cy_callable_clean_thunk_fail_[^"]+)"',
                ir,
            )
            self.assertIsNotNone(clean_thunk_match)
            clean_thunk_ir = ir_function(ir, clean_thunk_match.group(1))
            self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', fail_ir)
            self.assertNotIn("call_exc_flag", fail_ir)
            self.assertIn('define i64 @"apply"({i64 (i8*, i64)*, i8*} %"f") personality', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertNotIn('alloca {i64, {i64, {i8*, i64}, i8*}}', clean_thunk_ir)
            self.assertIn('call i64 @"fail"(i64 %".2")', clean_thunk_ir)
            self.assertNotIn('%"callable_bridge_exc_flag" = load i64', clean_thunk_ir)
            self.assertNotIn('call void @"cy_throw"', clean_thunk_ir)
            self.assertNotIn("__cy_exc_state", apply_ir)
            self.assertNotIn("call_exc_flag", apply_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_legacy_callable_thunk_bridges_clean_target_exception_state(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def mark(x: int64) -> int64:
                        return x

                    def consume(f: callable[[int64], int64]) -> int64:
                        try:
                            try:
                                return f(1)
                            finally:
                                if mark(1) == 1:
                                    mark(2)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return consume(fail)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            consume_ir = ir_function(ir, "consume")
            legacy_thunk_match = re.search(
                r'define internal i64 @"(__cy_callable_thunk_fail_[^"]+)"',
                ir,
            )
            self.assertIsNotNone(legacy_thunk_match)
            legacy_thunk_ir = ir_function(ir, legacy_thunk_match.group(1))
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"consume"({i64 (i8*, i64, {i64, {i64, {i8*, i64}, i8*}}*)*, i8*} %"f", {i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state")', consume_ir)
            self.assertIn('personality i32 (i32, i32, i64, i8*, i8*)* @"__cy_personality_v0"', legacy_thunk_ir)
            self.assertIn('invoke i64 @"fail"(i64 %".2")', legacy_thunk_ir)
            self.assertIn('landingpad {i8*, i32} cleanup', legacy_thunk_ir)
            self.assertIn('call i8* @"cy_begin_catch"', legacy_thunk_ir)
            self.assertIn('call i64 @"cy_caught_exception_type_id"', legacy_thunk_ir)
            self.assertIn('call void @"cy_end_catch"', legacy_thunk_ir)
            self.assertNotIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_list_callable_param_uses_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def consume(values: list[callable[[int64], int64]]) -> int64:
                        try:
                            return values[0](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return consume([fail])
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            consume_ir = ir_function(ir, "consume")
            main_ir = ir_function(ir, "main")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"consume"(i8* %"values") personality', consume_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', consume_ir)
            self.assertIn('zero_try_catch_0_ValueError:', consume_ir)
            self.assertNotIn('__cy_exc_state', consume_ir)
            self.assertNotIn('call_exc_flag', consume_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('invoke i64 @"consume"(i8*', main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_dict_callable_value_param_uses_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def consume(values: dict[int64, callable[[int64], int64]]) -> int64:
                        try:
                            return values[1](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return consume({1: fail})
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            consume_ir = ir_function(ir, "consume")
            main_ir = ir_function(ir, "main")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"consume"(i8* %"values") personality', consume_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', consume_ir)
            self.assertIn('zero_try_catch_0_ValueError:', consume_ir)
            self.assertNotIn('__cy_exc_state', consume_ir)
            self.assertNotIn('call_exc_flag', consume_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('invoke i64 @"consume"(i8*', main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_returned_dict_callable_value_copy_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def make_values() -> dict[int64, callable[[int64], int64]]:
                        values: dict[int64, callable[[int64], int64]] = {1: fail}
                        return values

                    def apply() -> int64:
                        values = make_values()
                        try:
                            return values[1](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            make_ir = ir_function(ir, "make_values")
            apply_ir = ir_function(ir, "apply")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i8* @"make_values"()', make_ir)
            self.assertRegex(apply_ir, r'(call|invoke) i8\* @"make_values"\(\)')
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertNotIn('__cy_exc_state', make_ir)
            self.assertNotIn('__cy_exc_state', apply_ir)
            self.assertNotIn('call_exc_flag', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_dict_callable_value_local_copy_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def consume(values: dict[int64, callable[[int64], int64]], key: int64) -> int64:
                        copy: dict[int64, callable[[int64], int64]] = values
                        try:
                            return copy[key](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return consume({1: fail}, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            consume_ir = ir_function(ir, "consume")
            main_ir = ir_function(ir, "main")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"consume"(i8* %"values", i64 %"key") personality', consume_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', consume_ir)
            self.assertIn('zero_try_catch_0_ValueError:', consume_ir)
            self.assertNotIn('__cy_exc_state', consume_ir)
            self.assertNotIn('call_exc_flag', consume_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('invoke i64 @"consume"(i8*', main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_dict_callable_value_rebind_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def consume(values: dict[int64, callable[[int64], int64]], key: int64) -> int64:
                        copy: dict[int64, callable[[int64], int64]] = {0: fail}
                        copy = values
                        try:
                            return copy[key](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return consume({1: fail}, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            consume_ir = ir_function(ir, "consume")
            main_ir = ir_function(ir, "main")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"consume"(i8* %"values", i64 %"key") personality', consume_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', consume_ir)
            self.assertIn('zero_try_catch_0_ValueError:', consume_ir)
            self.assertNotIn('__cy_exc_state', consume_ir)
            self.assertNotIn('call_exc_flag', consume_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('invoke i64 @"consume"(i8*', main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_list_tuple_callable_rebind_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def apply(values: list[tuple[callable[[int64], int64], callable[[int64], int64]]], idx: int64) -> int64:
                        copy: list[tuple[callable[[int64], int64], callable[[int64], int64]]] = []
                        copy = values
                        try:
                            return copy[0][idx](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply([(fail, fail)], 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            apply_ir = ir_function(ir, "apply")
            main_ir = ir_function(ir, "main")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"apply"(i8* %"values", i64 %"idx") personality', apply_ir)
            self.assertIn('tuple_dyn_case0:', apply_ir)
            self.assertIn('tuple_dyn_case1:', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertNotIn('__cy_exc_state', apply_ir)
            self.assertNotIn('call_exc_flag', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('invoke i64 @"apply"(i8*', main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_dict_tuple_callable_rebind_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def apply(values: dict[int64, tuple[callable[[int64], int64], callable[[int64], int64]]], idx: int64) -> int64:
                        copy: dict[int64, tuple[callable[[int64], int64], callable[[int64], int64]]] = {0: (fail, fail)}
                        copy = values
                        try:
                            return copy[1][idx](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply({1: (fail, fail)}, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            apply_ir = ir_function(ir, "apply")
            main_ir = ir_function(ir, "main")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"apply"(i8* %"values", i64 %"idx") personality', apply_ir)
            self.assertIn('tuple_dyn_case0:', apply_ir)
            self.assertIn('tuple_dyn_case1:', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertNotIn('__cy_exc_state', apply_ir)
            self.assertNotIn('call_exc_flag', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('invoke i64 @"apply"(i8*', main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_dict_values_callable_loop_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def consume(values: dict[int64, callable[[int64], int64]]) -> int64:
                        for f in values.values():
                            try:
                                return f(1)
                            except ValueError:
                                return 42
                        return 0

                    def main() -> int64:
                        return consume({1: fail})
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            consume_ir = ir_function(ir, "consume")
            main_ir = ir_function(ir, "main")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"consume"(i8* %"values") personality', consume_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', consume_ir)
            self.assertIn('zero_try_catch_0_ValueError:', consume_ir)
            self.assertNotIn('__cy_exc_state', consume_ir)
            self.assertNotIn('call_exc_flag', consume_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('invoke i64 @"consume"(i8*', main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_dict_items_callable_value_loop_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def consume(values: dict[int64, callable[[int64], int64]]) -> int64:
                        for key, f in values.items():
                            try:
                                return f(key)
                            except ValueError:
                                return 42
                        return 0

                    def main() -> int64:
                        return consume({1: fail})
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            consume_ir = ir_function(ir, "consume")
            main_ir = ir_function(ir, "main")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"consume"(i8* %"values") personality', consume_ir)
            self.assertRegex(consume_ir, r'invoke i64 %"invoke_callable_code"\(i8\* %"invoke_callable_env", i64 %"[^\"]+"\)')
            self.assertIn('zero_try_catch_0_ValueError:', consume_ir)
            self.assertNotIn('__cy_exc_state', consume_ir)
            self.assertNotIn('call_exc_flag', consume_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('invoke i64 @"consume"(i8*', main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_dict_items_single_target_callable_value_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def consume(values: dict[int64, callable[[int64], int64]]) -> int64:
                        for item in values.items():
                            try:
                                return item[1](item[0])
                            except ValueError:
                                return 42
                        return 0

                    def main() -> int64:
                        return consume({1: fail})
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            consume_ir = ir_function(ir, "consume")
            main_ir = ir_function(ir, "main")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"consume"(i8* %"values") personality', consume_ir)
            self.assertRegex(consume_ir, r'invoke i64 %"invoke_callable_code"\(i8\* %"invoke_callable_env", i64 %"[^\"]+"\)')
            self.assertIn('zero_try_catch_0_ValueError:', consume_ir)
            self.assertNotIn('__cy_exc_state', consume_ir)
            self.assertNotIn('call_exc_flag', consume_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('invoke i64 @"consume"(i8*', main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_dict_items_enumerate_single_target_callable_value_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def consume(values: dict[int64, callable[[int64], int64]]) -> int64:
                        for index, item in enumerate(values.items()):
                            try:
                                return item[1](item[0] + index)
                            except ValueError:
                                return 42
                        return 0

                    def main() -> int64:
                        return consume({1: fail})
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            consume_ir = ir_function(ir, "consume")
            main_ir = ir_function(ir, "main")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"consume"(i8* %"values") personality', consume_ir)
            self.assertRegex(consume_ir, r'invoke i64 %"invoke_callable_code"\(i8\* %"invoke_callable_env", i64 %"[^\"]+"\)')
            self.assertIn('zero_try_catch_0_ValueError:', consume_ir)
            self.assertNotIn('__cy_exc_state', consume_ir)
            self.assertNotIn('call_exc_flag', consume_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('invoke i64 @"consume"(i8*', main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_saved_dict_values_iterator_callable_value_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def consume(values: dict[int64, callable[[int64], int64]]) -> int64:
                        it = iter(values.values())
                        for f in it:
                            try:
                                return f(1)
                            except ValueError:
                                return 42
                        return 0

                    def main() -> int64:
                        return consume({1: fail})
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            consume_ir = ir_function(ir, "consume")
            main_ir = ir_function(ir, "main")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"consume"(i8* %"values") personality', consume_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', consume_ir)
            self.assertIn('zero_try_catch_0_ValueError:', consume_ir)
            self.assertNotIn('__cy_exc_state', consume_ir)
            self.assertNotIn('call_exc_flag', consume_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('invoke i64 @"consume"(i8*', main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_saved_dict_items_iterator_callable_value_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def consume(values: dict[int64, callable[[int64], int64]]) -> int64:
                        it = iter(values.items())
                        for key, f in it:
                            try:
                                return f(key)
                            except ValueError:
                                return 42
                        return 0

                    def main() -> int64:
                        return consume({1: fail})
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            consume_ir = ir_function(ir, "consume")
            main_ir = ir_function(ir, "main")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"consume"(i8* %"values") personality', consume_ir)
            self.assertRegex(consume_ir, r'invoke i64 %"invoke_callable_code"\(i8\* %"invoke_callable_env", i64 %"[^\"]+"\)')
            self.assertIn('zero_try_catch_0_ValueError:', consume_ir)
            self.assertNotIn('__cy_exc_state', consume_ir)
            self.assertNotIn('call_exc_flag', consume_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('invoke i64 @"consume"(i8*', main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_saved_dict_items_iterator_single_target_callable_value_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def consume(values: dict[int64, callable[[int64], int64]]) -> int64:
                        it = iter(values.items())
                        for item in it:
                            try:
                                return item[1](item[0])
                            except ValueError:
                                return 42
                        return 0

                    def main() -> int64:
                        return consume({1: fail})
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            consume_ir = ir_function(ir, "consume")
            main_ir = ir_function(ir, "main")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"consume"(i8* %"values") personality', consume_ir)
            self.assertRegex(consume_ir, r'invoke i64 %"invoke_callable_code"\(i8\* %"invoke_callable_env", i64 %"[^\"]+"\)')
            self.assertIn('zero_try_catch_0_ValueError:', consume_ir)
            self.assertNotIn('__cy_exc_state', consume_ir)
            self.assertNotIn('call_exc_flag', consume_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('invoke i64 @"consume"(i8*', main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_returned_list_tuple_callable_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def make_values() -> list[tuple[callable[[int64], int64], callable[[int64], int64]]]:
                        pair: tuple[callable[[int64], int64], callable[[int64], int64]] = (fail, fail)
                        return [pair]

                    def apply(idx: int64) -> int64:
                        values = make_values()
                        try:
                            return values[0][idx](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply(1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            make_ir = ir_function(ir, "make_values")
            apply_ir = ir_function(ir, "apply")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i8* @"make_values"()', make_ir)
            self.assertNotIn('__cy_exc_state', make_ir)
            self.assertIn('define i64 @"apply"(i64 %"idx") personality', apply_ir)
            self.assertIn('tuple_dyn_case0:', apply_ir)
            self.assertIn('tuple_dyn_case1:', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertNotIn('__cy_exc_state', apply_ir)
            self.assertNotIn('call_exc_flag', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_returned_dict_tuple_callable_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def make_values() -> dict[int64, tuple[callable[[int64], int64], callable[[int64], int64]]]:
                        pair: tuple[callable[[int64], int64], callable[[int64], int64]] = (fail, fail)
                        return {1: pair}

                    def apply(idx: int64) -> int64:
                        values = make_values()
                        try:
                            return values[1][idx](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply(1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            make_ir = ir_function(ir, "make_values")
            apply_ir = ir_function(ir, "apply")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i8* @"make_values"()', make_ir)
            self.assertNotIn('__cy_exc_state', make_ir)
            self.assertIn('define i64 @"apply"(i64 %"idx") personality', apply_ir)
            self.assertIn('tuple_dyn_case0:', apply_ir)
            self.assertIn('tuple_dyn_case1:', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertNotIn('__cy_exc_state', apply_ir)
            self.assertNotIn('call_exc_flag', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_tuple_callable_param_uses_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def consume(values: tuple[callable[[int64], int64]]) -> int64:
                        try:
                            return values[0](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return consume((fail,))
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            consume_ir = ir_function(ir, "consume")
            main_ir = ir_function(ir, "main")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"consume"({{i64 (i8*, i64)*, i8*}} %"values") personality', consume_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', consume_ir)
            self.assertIn('zero_try_catch_0_ValueError:', consume_ir)
            self.assertNotIn('__cy_exc_state', consume_ir)
            self.assertNotIn('call_exc_flag', consume_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('invoke i64 @"consume"({{i64 (i8*, i64)*, i8*}}', main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_returned_tuple_callable_copy_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def make_values() -> tuple[callable[[int64], int64]]:
                        values: tuple[callable[[int64], int64]] = (fail,)
                        return values

                    def apply() -> int64:
                        values = make_values()
                        try:
                            return values[0](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            make_ir = ir_function(ir, "make_values")
            apply_ir = ir_function(ir, "apply")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define {{i64 (i8*, i64)*, i8*}} @"make_values"()', make_ir)
            self.assertRegex(apply_ir, r'(call|invoke) \{\{i64 \(i8\*, i64\)\*, i8\*\}\} @"make_values"\(\)')
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertNotIn('__cy_exc_state', make_ir)
            self.assertNotIn('__cy_exc_state', apply_ir)
            self.assertNotIn('call_exc_flag', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_tuple_callable_local_copy_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def apply(values: tuple[callable[[int64], int64], callable[[int64], int64]], idx: int64) -> int64:
                        copy: tuple[callable[[int64], int64], callable[[int64], int64]] = values
                        try:
                            return copy[idx](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply((fail, fail), 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            apply_ir = ir_function(ir, "apply")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"apply"({{i64 (i8*, i64)*, i8*}, {i64 (i8*, i64)*, i8*}} %"values", i64 %"idx") personality', apply_ir)
            self.assertIn('tuple_dyn_case0:', apply_ir)
            self.assertIn('tuple_dyn_case1:', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertNotIn('__cy_exc_state', apply_ir)
            self.assertNotIn('call_exc_flag', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_tuple_callable_rebind_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def apply(values: tuple[callable[[int64], int64], callable[[int64], int64]], idx: int64) -> int64:
                        copy: tuple[callable[[int64], int64], callable[[int64], int64]] = (fail, fail)
                        copy = values
                        try:
                            return copy[idx](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply((fail, fail), 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            apply_ir = ir_function(ir, "apply")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"apply"({{i64 (i8*, i64)*, i8*}, {i64 (i8*, i64)*, i8*}} %"values", i64 %"idx") personality', apply_ir)
            self.assertIn('tuple_dyn_case0:', apply_ir)
            self.assertIn('tuple_dyn_case1:', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertNotIn('__cy_exc_state', apply_ir)
            self.assertNotIn('call_exc_flag', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_tuple_callable_call_result_static_index_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def make_values() -> tuple[callable[[int64], int64]]:
                        return (fail,)

                    def apply() -> int64:
                        try:
                            return make_values()[0](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            make_ir = ir_function(ir, "make_values")
            apply_ir = ir_function(ir, "apply")
            self.assertIn('define {{i64 (i8*, i64)*, i8*}} @"make_values"()', make_ir)
            self.assertNotIn('__cy_exc_state', make_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertNotIn('__cy_exc_state', apply_ir)
            self.assertNotIn('call_exc_flag', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_tuple_callable_call_result_dynamic_index_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def make_values() -> tuple[callable[[int64], int64], callable[[int64], int64]]:
                        return (fail, fail)

                    def apply(idx: int64) -> int64:
                        try:
                            return make_values()[idx](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply(1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            make_ir = ir_function(ir, "make_values")
            apply_ir = ir_function(ir, "apply")
            self.assertIn('define {{i64 (i8*, i64)*, i8*}, {i64 (i8*, i64)*, i8*}} @"make_values"()', make_ir)
            self.assertNotIn('__cy_exc_state', make_ir)
            self.assertIn('tuple_dyn_case0:', apply_ir)
            self.assertIn('tuple_dyn_case1:', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertNotIn('__cy_exc_state', apply_ir)
            self.assertNotIn('call_exc_flag', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_tuple_callable_loop_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def consume(values: tuple[callable[[int64], int64]]) -> int64:
                        for f in values:
                            try:
                                return f(1)
                            except ValueError:
                                return 42
                        return 0

                    def main() -> int64:
                        return consume((fail,))
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            consume_ir = ir_function(ir, "consume")
            main_ir = ir_function(ir, "main")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"consume"({{i64 (i8*, i64)*, i8*}} %"values") personality', consume_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', consume_ir)
            self.assertIn('zero_try_catch_0_ValueError:', consume_ir)
            self.assertNotIn('__cy_exc_state', consume_ir)
            self.assertNotIn('call_exc_flag', consume_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('invoke i64 @"consume"({{i64 (i8*, i64)*, i8*}}', main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_tuple_callable_enumerate_loop_preserves_clean_callable_storage(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def consume(values: tuple[callable[[int64], int64]]) -> int64:
                        for index, f in enumerate(values):
                            try:
                                return f(index + 1)
                            except ValueError:
                                return 42
                        return 0

                    def main() -> int64:
                        return consume((fail,))
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            consume_ir = ir_function(ir, "consume")
            main_ir = ir_function(ir, "main")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"consume"({{i64 (i8*, i64)*, i8*}} %"values") personality', consume_ir)
            self.assertRegex(consume_ir, r'invoke i64 %"invoke_callable_code"\(i8\* %"invoke_callable_env", i64 %"[^\"]+"\)')
            self.assertIn('zero_try_catch_0_ValueError:', consume_ir)
            self.assertNotIn('__cy_exc_state', consume_ir)
            self.assertNotIn('call_exc_flag', consume_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('invoke i64 @"consume"({{i64 (i8*, i64)*, i8*}}', main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_tuple_callable_storage_uses_clean_callable_value(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def consume(f: callable[[int64], int64]) -> int64:
                        values: tuple[callable[[int64], int64]] = (f,)
                        try:
                            return values[0](1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return consume(fail)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            consume_ir = ir_function(ir, "consume")
            main_ir = ir_function(ir, "main")
            clean_thunk_match = re.search(
                r'define internal i64 @"(__cy_callable_clean_thunk_fail_[^"]+)"',
                ir,
            )
            self.assertIsNotNone(clean_thunk_match)
            clean_thunk_ir = ir_function(ir, clean_thunk_match.group(1))
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertIn('define i64 @"consume"({i64 (i8*, i64)*, i8*} %"f") personality', consume_ir)
            self.assertIn('%"values_addr" = alloca {{i64 (i8*, i64)*, i8*}}', consume_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', consume_ir)
            self.assertIn('zero_try_catch_0_ValueError:', consume_ir)
            self.assertNotIn("__cy_exc_state", consume_ir)
            self.assertNotIn("call_exc_flag", consume_ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertIn('call i64 @"fail"(i64 %".2")', clean_thunk_ir)
            self.assertNotIn("__cy_exc_state", clean_thunk_ir)
            self.assertIn('invoke i64 @"consume"({i64 (i8*, i64)*, i8*}', main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_module_attr_call_to_clean_list_callable_param_uses_clean_callable_value(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            helper_path = os.path.join(tmpdir, "helpers.cy")
            with open(helper_path, "w") as f:
                f.write(textwrap.dedent("""
                    def consume(f: callable[[int64], int64]) -> int64:
                        legacy_values: list[callable[[int64], int64]] = [f]
                        return 7
                """).lstrip())

            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    import helpers

                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def main() -> int64:
                        return helpers.consume(fail)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            consume_ir = ir_function(ir, "consume")
            main_ir = ir_function(ir, "main")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"consume"({i64 (i8*, i64)*, i8*} %"f")', consume_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('call void @"__cy_callable_clean_dtor_', consume_ir)
            self.assertIn('invoke i64 @"consume"({i64 (i8*, i64)*, i8*}', main_ir)
            self.assertNotIn('__cy_exc_state', consume_ir)
            self.assertNotIn('call_exc_flag', consume_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 7)

    def test_module_attr_callable_call_result_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            helper_path = os.path.join(tmpdir, "helpers.cy")
            with open(helper_path, "w") as f:
                f.write(textwrap.dedent("""
                    def forward(f: callable[[int64], int64]) -> callable[[int64], int64]:
                        return f
                """).lstrip())

            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    import helpers

                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def apply() -> int64:
                        try:
                            return helpers.forward(fail)(1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            forward_ir = ir_function(ir, "forward")
            apply_ir = ir_function(ir, "apply")
            self.assertIn('define i64 @"fail"(i64 %"x")', fail_ir)
            self.assertIn('define {i64 (i8*, i64)*, i8*} @"forward"({i64 (i8*, i64)*, i8*} %"f")', forward_ir)
            self.assertIn('define i64 @"apply"() personality', apply_ir)
            self.assertIn('invoke {i64 (i8*, i64)*, i8*} @"forward"(', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertNotIn("__cy_exc_state", forward_ir)
            self.assertNotIn("__cy_exc_state", apply_ir)
            self.assertNotIn("call_exc_flag", apply_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_staticmethod_call_to_clean_list_callable_param_uses_clean_callable_value(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    class Tool:
                        @staticmethod
                        def consume(f: callable[[int64], int64]) -> int64:
                            legacy_values: list[callable[[int64], int64]] = [f]
                            return 7

                    def main() -> int64:
                        return Tool.consume(fail)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            consume_ir = ir_function(ir, "Tool__consume")
            main_ir = ir_function(ir, "main")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"Tool__consume"({i64 (i8*, i64)*, i8*} %"f")', consume_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('call void @"__cy_callable_clean_dtor_', consume_ir)
            self.assertIn('invoke i64 @"Tool__consume"({i64 (i8*, i64)*, i8*}', main_ir)
            self.assertNotIn('__cy_exc_state', consume_ir)
            self.assertNotIn('call_exc_flag', consume_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 7)

    def test_staticmethod_callable_call_result_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    class Tool:
                        @staticmethod
                        def forward(f: callable[[int64], int64]) -> callable[[int64], int64]:
                            return f

                    def apply() -> int64:
                        try:
                            return Tool.forward(fail)(1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            forward_ir = ir_function(ir, "Tool__forward")
            apply_ir = ir_function(ir, "apply")
            self.assertIn('define i64 @"fail"(i64 %"x")', fail_ir)
            self.assertIn('define {i64 (i8*, i64)*, i8*} @"Tool__forward"({i64 (i8*, i64)*, i8*} %"f")', forward_ir)
            self.assertIn('define i64 @"apply"() personality', apply_ir)
            self.assertIn('invoke {i64 (i8*, i64)*, i8*} @"Tool__forward"(', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertNotIn("__cy_exc_state", forward_ir)
            self.assertNotIn("__cy_exc_state", apply_ir)
            self.assertNotIn("call_exc_flag", apply_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_class_method_call_to_clean_list_callable_param_uses_clean_callable_value(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    class Tool:
                        def consume(self, f: callable[[int64], int64]) -> int64:
                            legacy_values: list[callable[[int64], int64]] = [f]
                            return 7

                    def main() -> int64:
                        tool = Tool()
                        return tool.consume(fail)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            consume_ir = ir_function(ir, "Tool__consume")
            main_ir = ir_function(ir, "main")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"Tool__consume"({i64}* %"self", {i64 (i8*, i64)*, i8*} %"f")', consume_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('call void @"__cy_callable_clean_dtor_', consume_ir)
            self.assertIn('invoke i64 @"Tool__consume"({i64}* %"tool_addr", {i64 (i8*, i64)*, i8*}', main_ir)
            self.assertNotIn('__cy_exc_state', consume_ir)
            self.assertNotIn('call_exc_flag', consume_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 7)

    def test_vref_clean_slot_to_clean_tuple_callable_storage_uses_clean_callable_value(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    class Runner(Protocol):
                        @interface
                        def run(self, f: callable[[int64], int64]) -> int64: ...

                    class Impl(Runner):
                        def run(self, f: callable[[int64], int64]) -> int64:
                            legacy_values: tuple[callable[[int64], int64]] = (f,)
                            return 7

                    def main() -> int64:
                        impl = Impl()
                        runner: vref[Runner] = vref[Runner](impl)
                        return runner.run(fail)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            run_ir = ir_function(ir, "Impl__run")
            main_ir = ir_function(ir, "main")
            clean_thunk_match = re.search(
                r'define internal i64 @"(__cy_callable_clean_thunk_fail_[^"]+)"',
                ir,
            )
            self.assertIsNotNone(clean_thunk_match)
            clean_thunk_ir = ir_function(ir, clean_thunk_match.group(1))
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"Impl__run"({i64}* %"self", {i64 (i8*, i64)*, i8*} %"f"', run_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('call i64 @"fail"(i64 %".2")', clean_thunk_ir)
            self.assertNotIn('cy_begin_catch', clean_thunk_ir)
            self.assertNotIn('__cy_exc_state', run_ir)
            self.assertNotIn('call_exc_flag', run_ir)
            self.assertIn('function_ptr', main_ir)
            self.assertIn('@"__cy_callable_clean_thunk_fail_', main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 7)

    def test_clean_vref_callable_param_uses_clean_abi_with_legacy_slot_adapter(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    class Runner(Protocol):
                        @interface
                        def run(self, f: callable[[int64], int64]) -> int64: ...

                    class Impl(Runner):
                        def run(self, f: callable[[int64], int64]) -> int64:
                            return f(1)

                    def handle(runner: vref[Runner]) -> int64:
                        try:
                            return runner.run(fail)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        impl = Impl()
                        runner: vref[Runner] = vref[Runner](impl)
                        return handle(runner)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            run_ir = ir_function(ir, "Impl__run")
            handle_ir = ir_function(ir, "handle")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"Impl__run"({i64}* %"self", {i64 (i8*, i64)*, i8*} %"f") personality', run_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', run_ir)
            self.assertNotIn('__cy_exc_state', run_ir)
            self.assertNotIn('call_exc_flag', run_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('define i64 @"handle"({i8*, {i8**, i8**, i64, i64}*} %"runner") personality', handle_ir)
            self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', handle_ir)
            self.assertIn('bitcast i8* %"vref_fn_erased" to i64 (i8*, {i64 (i8*, i64)*, i8*})*', handle_ir)
            self.assertIn('invoke i64 %"vref_fn', handle_ir)
            self.assertIn('unwind label %"zero_try_landing"', handle_ir)
            self.assertNotIn('__cy_exc_state', handle_ir)
            self.assertNotIn('call_exc_flag', handle_ir)
            legacy_wrapper_ir = ir_function(ir, "__cy_vref_wrap_Impl_as_Runner_run")
            clean_wrapper_ir = ir_function(ir, "__cy_vref_clean_wrap_Impl_as_Runner_run")
            self.assertIn('__cy_vref_legacy_callable_clean_adapter_', legacy_wrapper_ir)
            self.assertIn('invoke i64 @"Impl__run', legacy_wrapper_ir)
            self.assertIn('{i64 (i8*, i64)*, i8*} %"__cy_vref_wrap_Impl_as_Runner_run_arg0_clean_callable"', legacy_wrapper_ir)
            self.assertIn('define internal i64 @"__cy_vref_clean_wrap_Impl_as_Runner_run"(i8* %"obj", {i64 (i8*, i64)*, i8*}', clean_wrapper_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_clean_vref_callable_param_with_owned_local_uses_cleanup_landing(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    class Runner(Protocol):
                        @interface
                        def run(self, f: callable[[int64], int64]) -> int64: ...

                    class Impl(Runner):
                        def run(self, f: callable[[int64], int64]) -> int64:
                            return f(1)

                    def apply(runner: vref[Runner]) -> int64:
                        values: list[int64] = [1]
                        return runner.run(fail) + len(values)

                    def handled(runner: vref[Runner]) -> int64:
                        try:
                            return apply(runner)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        impl = Impl()
                        runner: vref[Runner] = vref[Runner](impl)
                        return handled(runner)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            run_ir = ir_function(ir, "Impl__run")
            apply_ir = ir_function(ir, "apply")
            handled_ir = ir_function(ir, "handled")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"Impl__run"({i64}* %"self", {i64 (i8*, i64)*, i8*} %"f") personality', run_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', run_ir)
            self.assertNotIn('__cy_exc_state', run_ir)
            self.assertNotIn('call_exc_flag', run_ir)
            self.assertIn('define i64 @"apply"({i8*, {i8**, i8**, i64, i64}*} %"runner") personality', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', apply_ir)
            self.assertIn('bitcast i8* %"vref_fn_erased" to i64 (i8*, {i64 (i8*, i64)*, i8*})*', apply_ir)
            self.assertIn('invoke i64 %"vref_fn', apply_ir)
            self.assertIn('unwind label %"function_cleanup_landing"', apply_ir)
            self.assertIn('function_cleanup_landing:', apply_ir)
            self.assertIn('call void @"cy_list_free"', apply_ir)
            self.assertIn('resume {i8*, i32} %"function_cleanup_landing_lp"', apply_ir)
            self.assertNotIn('__cy_exc_state', apply_ir)
            self.assertNotIn('call_exc_flag', apply_ir)
            self.assertIn('invoke i64 @"apply"', handled_ir)
            self.assertIn('zero_try_catch_0_ValueError:', handled_ir)
            self.assertNotIn('__cy_exc_state', handled_ir)
            self.assertNotIn('call_exc_flag', handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_vref_call_unwinds_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runner(Protocol):
                        @interface
                        def recover(self) -> int64: ...

                    class Impl(Runner):
                        def recover(self) -> int64:
                            raise RuntimeError
                            return 7

                    def handle(runner: vref[Runner]) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                return runner.recover()
                        except RuntimeError:
                            return 42
                        return 0

                    def main() -> int64:
                        impl = Impl()
                        runner: vref[Runner] = vref[Runner](impl)
                        return handle(runner)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"({i8*, {i8**, i8**, i64, i64}*} %"runner") personality', handle_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', handle_ir)
        self.assertIn('invoke i64 %"vref_fn', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_RuntimeError:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_list_vref_copy_call_unwinds_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runner(Protocol):
                        @interface
                        def recover(self) -> int64: ...

                    class Impl(Runner):
                        def recover(self) -> int64:
                            raise RuntimeError
                            return 7

                    def handle(items: list[vref[Runner]]) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                copy: list[vref[Runner]] = items
                                return copy[0].recover()
                        except RuntimeError:
                            return 42
                        return 0

                    def main() -> int64:
                        impl = Impl()
                        runner: vref[Runner] = vref[Runner](impl)
                        return handle([runner])
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"(i8* %"items") personality', handle_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', handle_ir)
        self.assertIn('invoke i64 %"vref_fn', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_RuntimeError:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_dict_vref_copy_call_unwinds_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runner(Protocol):
                        @interface
                        def recover(self) -> int64: ...

                    class Impl(Runner):
                        def recover(self) -> int64:
                            raise RuntimeError
                            return 7

                    def handle(items: dict[int64, vref[Runner]]) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                copy: dict[int64, vref[Runner]] = items
                                return copy[1].recover()
                        except RuntimeError:
                            return 42
                        return 0

                    def main() -> int64:
                        impl = Impl()
                        runner: vref[Runner] = vref[Runner](impl)
                        return handle({1: runner})
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"(i8* %"items") personality', handle_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', handle_ir)
        self.assertIn('invoke i64 %"vref_fn', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_RuntimeError:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_tuple_vref_copy_call_unwinds_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runner(Protocol):
                        @interface
                        def recover(self) -> int64: ...

                    class Impl(Runner):
                        def recover(self) -> int64:
                            raise RuntimeError
                            return 7

                    def handle(items: tuple[vref[Runner], vref[Runner]], idx: int64) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                copy: tuple[vref[Runner], vref[Runner]] = items
                                return copy[idx].recover()
                        except RuntimeError:
                            return 42
                        return 0

                    def main() -> int64:
                        impl = Impl()
                        runner: vref[Runner] = vref[Runner](impl)
                        return handle((runner, runner), 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn(
            'define i64 @"handle"({{i8*, {i8**, i8**, i64, i64}*}, {i8*, {i8**, i8**, i64, i64}*}} %"items", i64 %"idx") personality',
            handle_ir,
        )
        self.assertIn('tuple_dyn_case0:', handle_ir)
        self.assertIn('tuple_dyn_case1:', handle_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', handle_ir)
        self.assertIn('invoke i64 %"vref_fn', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_RuntimeError:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_list_tuple_vref_copy_call_unwinds_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runner(Protocol):
                        @interface
                        def recover(self) -> int64: ...

                    class Impl(Runner):
                        def recover(self) -> int64:
                            raise RuntimeError
                            return 7

                    def handle(items: list[tuple[vref[Runner], vref[Runner]]], idx: int64) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                copy: list[tuple[vref[Runner], vref[Runner]]] = items
                                return copy[0][idx].recover()
                        except RuntimeError:
                            return 42
                        return 0

                    def main() -> int64:
                        impl = Impl()
                        runner: vref[Runner] = vref[Runner](impl)
                        return handle([(runner, runner)], 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"(i8* %"items", i64 %"idx") personality', handle_ir)
        self.assertIn('tuple_dyn_case0:', handle_ir)
        self.assertIn('tuple_dyn_case1:', handle_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', handle_ir)
        self.assertIn('invoke i64 %"vref_fn', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_RuntimeError:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_dict_tuple_vref_copy_call_unwinds_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runner(Protocol):
                        @interface
                        def recover(self) -> int64: ...

                    class Impl(Runner):
                        def recover(self) -> int64:
                            raise RuntimeError
                            return 7

                    def handle(items: dict[int64, tuple[vref[Runner], vref[Runner]]], idx: int64) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                copy: dict[int64, tuple[vref[Runner], vref[Runner]]] = items
                                return copy[1][idx].recover()
                        except RuntimeError:
                            return 42
                        return 0

                    def main() -> int64:
                        impl = Impl()
                        runner: vref[Runner] = vref[Runner](impl)
                        return handle({1: (runner, runner)}, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"(i8* %"items", i64 %"idx") personality', handle_ir)
        self.assertIn('tuple_dyn_case0:', handle_ir)
        self.assertIn('tuple_dyn_case1:', handle_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', handle_ir)
        self.assertIn('invoke i64 %"vref_fn', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_RuntimeError:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_callable_call_unwinds_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise RuntimeError
                        return x

                    def handle(f: callable[[int64], int64]) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                return f(1)
                        except BaseException:
                            return 42
                        return 0

                    def main() -> int64:
                        return handle(fail)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"({i64 (i8*, i64)*, i8*} %"f") personality', handle_ir)
        self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_BaseException:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_callable_list_element_call_unwinds_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise RuntimeError
                        return x

                    def handle(values: list[callable[[int64], int64]]) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                return values[0](1)
                        except BaseException:
                            return 42
                        return 0

                    def main() -> int64:
                        return handle([fail])
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"(i8* %"values") personality', handle_ir)
        self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_BaseException:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_callable_list_element_alias_call_unwinds_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise RuntimeError
                        return x

                    def handle(values: list[callable[[int64], int64]]) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                f = values[0]
                                return f(1)
                        except BaseException:
                            return 42
                        return 0

                    def main() -> int64:
                        return handle([fail])
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"(i8* %"values") personality', handle_ir)
        self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_BaseException:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_callable_list_local_copy_call_unwinds_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise RuntimeError
                        return x

                    def handle(values: list[callable[[int64], int64]]) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                copy = values
                                return copy[0](1)
                        except BaseException:
                            return 42
                        return 0

                    def main() -> int64:
                        return handle([fail])
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"(i8* %"values") personality', handle_ir)
        self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_BaseException:', handle_ir)
        self.assertIn('zero_try_0_catch_cleanup_landing:', handle_ir)
        self.assertIn('call void @"cy_list_free"', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_callable_dict_local_copy_call_unwinds_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise RuntimeError
                        return x

                    def handle(values: dict[int64, callable[[int64], int64]]) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                copy = values
                                return copy[1](1)
                        except BaseException:
                            return 42
                        return 0

                    def main() -> int64:
                        return handle({1: fail})
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"(i8* %"values") personality', handle_ir)
        self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_BaseException:', handle_ir)
        self.assertIn('zero_try_0_catch_cleanup_landing:', handle_ir)
        self.assertIn('call void @"cy_dict_free"', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_callable_dict_values_loop_unwinds_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise RuntimeError
                        return x

                    def handle(values: dict[int64, callable[[int64], int64]]) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                for f in values.values():
                                    return f(1)
                        except BaseException:
                            return 42
                        return 0

                    def main() -> int64:
                        return handle({1: fail})
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"(i8* %"values") personality', handle_ir)
        self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_BaseException:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_callable_dict_values_saved_iterator_unwinds_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise RuntimeError
                        return x

                    def handle(values: dict[int64, callable[[int64], int64]]) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                it = iter(values.values())
                                for f in it:
                                    return f(1)
                        except BaseException:
                            return 42
                        return 0

                    def main() -> int64:
                        return handle({1: fail})
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"(i8* %"values") personality', handle_ir)
        self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_BaseException:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_callable_dict_items_loop_unwinds_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise RuntimeError
                        return x

                    def handle(values: dict[int64, callable[[int64], int64]]) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                for key, f in values.items():
                                    return f(key)
                        except BaseException:
                            return 42
                        return 0

                    def main() -> int64:
                        return handle({1: fail})
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"(i8* %"values") personality', handle_ir)
        self.assertRegex(handle_ir, r'invoke i64 %"invoke_callable_code"\(i8\* %"invoke_callable_env", i64 %"[^\"]+"\)')
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_BaseException:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_callable_dict_items_saved_iterator_unwinds_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise RuntimeError
                        return x

                    def handle(values: dict[int64, callable[[int64], int64]]) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                it = iter(values.items())
                                for key, f in it:
                                    return f(key)
                        except BaseException:
                            return 42
                        return 0

                    def main() -> int64:
                        return handle({1: fail})
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"(i8* %"values") personality', handle_ir)
        self.assertRegex(handle_ir, r'invoke i64 %"invoke_callable_code"\(i8\* %"invoke_callable_env", i64 %"[^\"]+"\)')
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_BaseException:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_callable_tuple_local_copy_call_unwinds_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise RuntimeError
                        return x

                    def handle(values: tuple[callable[[int64], int64]]) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                copy = values
                                return copy[0](1)
                        except BaseException:
                            return 42
                        return 0

                    def main() -> int64:
                        return handle((fail,))
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"({{i64 (i8*, i64)*, i8*}} %"values") personality', handle_ir)
        self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_BaseException:', handle_ir)
        self.assertIn('zero_try_0_catch_cleanup_landing:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_callable_tuple_loop_unwinds_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise RuntimeError
                        return x

                    def handle(values: tuple[callable[[int64], int64]]) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                for f in values:
                                    return f(1)
                        except BaseException:
                            return 42
                        return 0

                    def main() -> int64:
                        return handle((fail,))
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"({{i64 (i8*, i64)*, i8*}} %"values") personality', handle_ir)
        self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_BaseException:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_callable_tuple_saved_iterator_unwinds_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise RuntimeError
                        return x

                    def handle(values: tuple[callable[[int64], int64]]) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                it = iter(values)
                                for f in it:
                                    return f(1)
                        except BaseException:
                            return 42
                        return 0

                    def main() -> int64:
                        return handle((fail,))
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"({{i64 (i8*, i64)*, i8*}} %"values") personality', handle_ir)
        self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_BaseException:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_callable_alias_call_unwinds_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise RuntimeError
                        return x

                    def handle(f: callable[[int64], int64]) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                g = f
                                return g(1)
                        except BaseException:
                            return 42
                        return 0

                    def main() -> int64:
                        return handle(fail)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"({i64 (i8*, i64)*, i8*} %"f") personality', handle_ir)
        self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_BaseException:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_static_callable_alias_uses_precise_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise RuntimeError
                        return x

                    def handle() -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                g: callable[[int64], int64] = fail
                                return g(1)
                        except RuntimeError:
                            return 42
                        return 0

                    def main() -> int64:
                        return handle()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"() personality', handle_ir)
        self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_RuntimeError:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_static_callable_list_uses_precise_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise RuntimeError
                        return x

                    def handle() -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                values: list[callable[[int64], int64]] = [fail]
                                return values[0](1)
                        except RuntimeError:
                            return 42
                        return 0

                    def main() -> int64:
                        return handle()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"() personality', handle_ir)
        self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_RuntimeError:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_callable_alias_assignment_in_if_branches_unwinds_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise RuntimeError
                        return x

                    def handle(f: callable[[int64], int64], flag: bool) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                g = f
                                if flag:
                                    g = f
                                else:
                                    g = f
                                return g(1)
                        except BaseException:
                            return 42
                        return 0

                    def main() -> int64:
                        return handle(fail, True)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"({i64 (i8*, i64)*, i8*} %"f", i1 %"flag") personality', handle_ir)
        self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_BaseException:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_callable_alias_if_branch_var_decl_call_uses_clean_gate(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise RuntimeError
                        return x

                    def handle(f: callable[[int64], int64], flag: bool) -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                g = f
                                if flag:
                                    g = f
                                else:
                                    g = f
                                value = g(1)
                                return value
                        except BaseException:
                            return 42
                        return 0

                    def main() -> int64:
                        return handle(fail, True)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handle_ir = ir_function(ir, "handle")
        self.assertIn('define i64 @"handle"({i64 (i8*, i64)*, i8*} %"f", i1 %"flag") personality', handle_ir)
        self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', handle_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handle_ir)
        self.assertIn('zero_try_catch_0_BaseException:', handle_ir)
        self.assertNotIn('__cy_exc_state', handle_ir)
        self.assertNotIn('call_exc_flag', handle_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_class_vref_clean_slot_to_clean_tuple_callable_storage_uses_clean_callable_value(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    class Runner:
                        @interface
                        def run(self, f: callable[[int64], int64]) -> int64:
                            return 0

                    class Impl(Runner):
                        def run(self, f: callable[[int64], int64]) -> int64:
                            legacy_values: tuple[callable[[int64], int64]] = (f,)
                            return 7

                    def main() -> int64:
                        impl = Impl()
                        runner: vref[Runner] = vref[Runner](impl)
                        return runner.run(fail)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            run_ir = ir_function(ir, "Impl__run")
            main_ir = ir_function(ir, "main")
            clean_thunk_match = re.search(
                r'define internal i64 @"(__cy_callable_clean_thunk_fail_[^"]+)"',
                ir,
            )
            self.assertIsNotNone(clean_thunk_match)
            clean_thunk_ir = ir_function(ir, clean_thunk_match.group(1))
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"Impl__run"({i64}* %"self", {i64 (i8*, i64)*, i8*} %"f"', run_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('call i64 @"fail"(i64 %".2")', clean_thunk_ir)
            self.assertNotIn('cy_begin_catch', clean_thunk_ir)
            self.assertNotIn('__cy_exc_state', run_ir)
            self.assertNotIn('call_exc_flag', run_ir)
            self.assertIn('function_ptr', main_ir)
            self.assertIn('@"__cy_callable_clean_thunk_fail_', main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 7)

    def test_class_vref_clean_callable_param_with_owned_local_uses_cleanup_landing(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    class Runner:
                        @interface
                        def run(self, f: callable[[int64], int64]) -> int64:
                            return 0

                    class Impl(Runner):
                        def run(self, f: callable[[int64], int64]) -> int64:
                            return f(1)

                    def apply(runner: vref[Runner]) -> int64:
                        values: list[int64] = [1]
                        return runner.run(fail) + len(values)

                    def handled(runner: vref[Runner]) -> int64:
                        try:
                            return apply(runner)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        impl = Impl()
                        runner: vref[Runner] = vref[Runner](impl)
                        return handled(runner)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            fail_ir = ir_function(ir, "fail")
            run_ir = ir_function(ir, "Impl__run")
            apply_ir = ir_function(ir, "apply")
            handled_ir = ir_function(ir, "handled")
            self.assertNotIn('__cy_exc_state', fail_ir)
            self.assertIn('define i64 @"Impl__run"({i64}* %"self", {i64 (i8*, i64)*, i8*} %"f") personality', run_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', run_ir)
            self.assertNotIn('__cy_exc_state', run_ir)
            self.assertNotIn('call_exc_flag', run_ir)
            self.assertIn('define i64 @"apply"({i8*, {i8**, i8**, i64, i64}*} %"runner") personality', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', apply_ir)
            self.assertIn('bitcast i8* %"vref_fn_erased" to i64 (i8*, {i64 (i8*, i64)*, i8*})*', apply_ir)
            self.assertIn('invoke i64 %"vref_fn', apply_ir)
            self.assertIn('unwind label %"function_cleanup_landing"', apply_ir)
            self.assertIn('function_cleanup_landing:', apply_ir)
            self.assertIn('call void @"cy_list_free"', apply_ir)
            self.assertIn('resume {i8*, i32} %"function_cleanup_landing_lp"', apply_ir)
            self.assertNotIn('__cy_exc_state', apply_ir)
            self.assertNotIn('call_exc_flag', apply_ir)
            self.assertIn('invoke i64 @"apply"', handled_ir)
            self.assertIn('zero_try_catch_0_ValueError:', handled_ir)
            self.assertNotIn('__cy_exc_state', handled_ir)
            self.assertNotIn('call_exc_flag', handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_try_function_with_runtime_callable_param_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def apply(f: callable[[int64], int64]) -> int64:
                        try:
                            return f(1)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return apply(fail)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            apply_ir = ir_function(ir, "apply")
            fail_ir = ir_function(ir, "fail")
            main_ir = ir_function(ir, "main")
            self.assertIn('define i64 @"fail"(i64 %"x")', fail_ir)
            self.assertIn('define i64 @"apply"({i64 (i8*, i64)*, i8*} %"f") personality', apply_ir)
            self.assertRegex(apply_ir, r'%"load\d+" = load \{i64 \(i8\*, i64\)\*, i8\*\}, \{i64 \(i8\*, i64\)\*, i8\*\}\* %"f_addr"')
            self.assertRegex(apply_ir, r'%"invoke_callable_code" = extractvalue \{i64 \(i8\*, i64\)\*, i8\*\} %"load\d+", 0')
            self.assertRegex(apply_ir, r'%"invoke_callable_env" = extractvalue \{i64 \(i8\*, i64\)\*, i8\*\} %"load\d+", 1')
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('zero_try_catch_0_ValueError:', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertIn('invoke i64 @"apply"(', main_ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertNotIn("__cy_exc_state", apply_ir)
            self.assertNotIn("call_exc_flag", apply_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_try_finally_runtime_callable_return_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def mark() -> int64:
                        global marker
                        marker = marker + 5
                        return marker

                    def apply(f: callable[[int64], int64]) -> int64:
                        try:
                            return f(1)
                        finally:
                            mark()

                    def handled() -> int64:
                        try:
                            return apply(fail)
                        except ValueError:
                            return marker
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            apply_ir = ir_function(ir, "apply")
            fail_ir = ir_function(ir, "fail")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"fail"(i64 %"x")', fail_ir)
            self.assertIn('define i64 @"apply"({i64 (i8*, i64)*, i8*} %"f") personality', apply_ir)
            self.assertRegex(apply_ir, r'%"load\d+" = load \{i64 \(i8\*, i64\)\*, i8\*\}, \{i64 \(i8\*, i64\)\*, i8\*\}\* %"f_addr"')
            self.assertRegex(apply_ir, r'%"invoke_callable_code" = extractvalue \{i64 \(i8\*, i64\)\*, i8\*\} %"load\d+", 0')
            self.assertRegex(apply_ir, r'%"invoke_callable_env" = extractvalue \{i64 \(i8\*, i64\)\*, i8\*\} %"load\d+", 1')
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('unwind label %"zero_finally_cleanup"', apply_ir)
            self.assertIn('call i64 @"mark"', apply_ir)
            self.assertIn('zero_finally_cleanup:', apply_ir)
            self.assertIn('resume {i8*, i32} %"zero_finally_cleanup_lp"', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertIn('invoke i64 @"apply"(', handled_ir)
            self.assertNotIn("__cy_exc_state", apply_ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", apply_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 5)

    def test_try_finally_runtime_callable_return_with_owned_local_cleans_before_resume(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def mark() -> int64:
                        global marker
                        marker = marker + 5
                        return marker

                    def apply(f: callable[[int64], int64]) -> int64:
                        values: list[int64] = [1]
                        try:
                            return f(1)
                        finally:
                            mark()

                    def handled() -> int64:
                        try:
                            return apply(fail)
                        except ValueError:
                            return marker
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            apply_ir = ir_function(ir, "apply")
            cleanup_ir = apply_ir[
                apply_ir.index("zero_finally_cleanup:"):
                apply_ir.index("invoke_normal:")
            ]
            self.assertIn('define i64 @"apply"({i64 (i8*, i64)*, i8*} %"f") personality', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('unwind label %"zero_finally_cleanup"', apply_ir)
            self.assertIn('call i64 @"mark"', cleanup_ir)
            self.assertIn('call void @"cy_list_free"', cleanup_ir)
            self.assertIn('resume {i8*, i32} %"zero_finally_cleanup_lp"', apply_ir)
            self.assertNotIn("__cy_exc_state", apply_ir)
            self.assertNotIn("call_exc_flag", apply_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 5)

    def test_try_finally_callable_field_direct_return_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def mark() -> int64:
                        global marker
                        marker = marker + 7
                        return marker

                    class Box:
                        f: callable[[int64], int64]

                        def __init__(self, f: callable[[int64], int64]):
                            self.f = f

                    def apply(box: ref[Box]) -> int64:
                        try:
                            return box.f(1)
                        finally:
                            mark()

                    def handled() -> int64:
                        box: ref[Box] = new Box(fail)
                        try:
                            return apply(box)
                        except ValueError:
                            return marker
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            apply_ir = ir_function(ir, "apply")
            fail_ir = ir_function(ir, "fail")
            init_ir = ir_function(ir, "Box____init__")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"fail"(i64 %"x")', fail_ir)
            self.assertIn('define void @"Box____init__"({{i64 (i8*, i64)*, i8*}}* %"self", {i64 (i8*, i64)*, i8*} %"f")', init_ir)
            self.assertIn('define i64 @"apply"({{i64 (i8*, i64)*, i8*}}* %"box") personality', apply_ir)
            self.assertIn('%"gep', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('unwind label %"zero_finally_cleanup"', apply_ir)
            self.assertIn('call i64 @"mark"', apply_ir)
            self.assertIn('zero_finally_cleanup:', apply_ir)
            self.assertIn('resume {i8*, i32} %"zero_finally_cleanup_lp"', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertIn('invoke i64 @"apply"(', handled_ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertNotIn("__cy_exc_state", init_ir)
            self.assertNotIn("__cy_exc_state", apply_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", apply_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 7)

    def test_try_finally_local_clean_callable_return_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def mark() -> int64:
                        global marker
                        marker = marker + 9
                        return marker

                    def apply() -> int64:
                        f: callable[[int64], int64] = fail
                        try:
                            return f(1)
                        finally:
                            mark()

                    def handled() -> int64:
                        try:
                            return apply()
                        except ValueError:
                            return marker
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            apply_ir = ir_function(ir, "apply")
            fail_ir = ir_function(ir, "fail")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"fail"(i64 %"x")', fail_ir)
            self.assertIn('define i64 @"apply"() personality', apply_ir)
            self.assertIn('%"invoke_callable_code" = extractvalue {i64 (i8*, i64)*, i8*}', apply_ir)
            self.assertIn('%"invoke_callable_env" = extractvalue {i64 (i8*, i64)*, i8*}', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('unwind label %"zero_finally_cleanup"', apply_ir)
            self.assertIn('call i64 @"mark"', apply_ir)
            self.assertIn('zero_finally_cleanup:', apply_ir)
            self.assertIn('resume {i8*, i32} %"zero_finally_cleanup_lp"', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertIn('invoke i64 @"apply"()', handled_ir)
            self.assertNotIn("__cy_exc_state", apply_ir)
            self.assertNotIn("__cy_exc_state", fail_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", apply_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 9)

    def test_try_finally_local_clean_callable_return_with_owned_local_cleans_before_resume(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def mark() -> int64:
                        global marker
                        marker = marker + 11
                        return marker

                    def apply() -> int64:
                        values: list[int64] = [1]
                        f: callable[[int64], int64] = fail
                        try:
                            return f(1)
                        finally:
                            mark()

                    def handled() -> int64:
                        try:
                            return apply()
                        except ValueError:
                            return marker
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            apply_ir = ir_function(ir, "apply")
            cleanup_ir = apply_ir[
                apply_ir.index("zero_finally_cleanup:"):
                apply_ir.index("invoke_normal:")
            ]
            self.assertIn('define i64 @"apply"() personality', apply_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', apply_ir)
            self.assertIn('unwind label %"zero_finally_cleanup"', apply_ir)
            self.assertIn('call i64 @"mark"', cleanup_ir)
            self.assertIn('callable_free_done:\n  %"list_cleanup', apply_ir)
            self.assertIn('call void @"cy_list_free"', apply_ir)
            self.assertIn('resume {i8*, i32} %"zero_finally_cleanup_lp"', apply_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn("__cy_exc_state", apply_ir)
            self.assertNotIn("call_exc_flag", apply_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 11)

    def test_vref_table_carries_legacy_and_clean_slots(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        @interface
                        def run(self) -> int64:
                            return 0

                    class Impl(Base):
                        def run(self) -> int64:
                            return 7

                    def make(x: ref[Impl]) -> vref[Base]:
                        return vref[Base](x)

                    def main() -> int64:
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        self.assertIn(
            '@"__cy_vtable_Impl_as_Base" = internal constant {i8**, i8**, i64, i64}',
            ir,
        )
        self.assertIn(
            '@"__cy_vtable_Impl_as_Base_slots" = internal constant [1 x i8*] '
            '[i8* bitcast (i64 (i8*, {i64, {i64, {i8*, i64}, i8*}}*)* '
            '@"__cy_vref_wrap_Impl_as_Base_Base__run" to i8*)]',
            ir,
        )
        self.assertIn(
            '@"__cy_vtable_Impl_as_Base_clean_slots" = internal constant [1 x i8*] '
            '[i8* bitcast (i64 (i8*)* @"__cy_vref_clean_wrap_Impl_as_Base_Base__run" to i8*)]',
            ir,
        )
        self.assertIn('define internal i64 @"__cy_vref_wrap_Impl_as_Base_Base__run"', ir)
        self.assertIn('define internal i64 @"__cy_vref_clean_wrap_Impl_as_Base_Base__run"(i8* %"obj")', ir)
        llvm.parse_assembly(ir).verify()

    def test_immediate_vref_call_uses_clean_slot_via_legacy_bridge(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        @interface
                        def run(self) -> int64:
                            return 0

                    class Impl(Base):
                        def run(self) -> int64:
                            return 7

                    def run(x: ref[Impl]) -> int64:
                        return vref[Base](x).run()

                    def main() -> int64:
                        value = Impl()
                        return vref[Base](value).run()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        run_ir = ir_function(ir, "run")
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', run_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', run_ir)
        self.assertIn('bitcast i8* %"vref_fn_erased" to i64 (i8*)*', run_ir)
        self.assertNotIn('call_exc_flag', run_ir)
        impl_ir = ir_function(ir, "Impl__run")
        clean_wrapper_ir = ir_function(ir, "__cy_vref_clean_wrap_Impl_as_Base_Base__run")
        legacy_wrapper_ir = ir_function(ir, "__cy_vref_wrap_Impl_as_Base_Base__run")
        self.assertNotIn("__cy_exc_state", impl_ir)
        self.assertNotIn('%"__cy_vref_clean_wrap_Impl_as_Base_Base__run_exc_state"', clean_wrapper_ir)
        self.assertIn('call i64 @"Impl__run', clean_wrapper_ir)
        self.assertNotIn("landingpad", clean_wrapper_ir)
        self.assertNotIn("resume", clean_wrapper_ir)
        self.assertIn('personality i32 (i32, i32, i64, i8*, i8*)* @"__cy_personality_v0"', legacy_wrapper_ir)
        self.assertIn('invoke i64 @"Impl__run', legacy_wrapper_ir)
        self.assertIn('call i8* @"cy_begin_catch"', legacy_wrapper_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 7)

    def test_try_immediate_vref_call_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        @interface
                        def fail(self) -> int64:
                            return 0

                    class Impl(Base):
                        def fail(self) -> int64:
                            raise ValueError("bad")
                            return 0

                    def handled(x: ref[Impl]) -> int64:
                        try:
                            return vref[Base](x).fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Impl] = new Impl()
                        return handled(p)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        handled_ir = ir_function(ir, "handled")
        self.assertIn('define i64 @"handled"({i64}* %"x") personality', handled_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', handled_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', handled_ir)
        self.assertIn('invoke i64 %"vref_fn', handled_ir)
        self.assertIn('unwind label %"zero_try_landing"', handled_ir)
        self.assertNotIn("call_exc_flag", handled_ir)
        fail_ir = ir_function(ir, "Impl__fail")
        clean_wrapper_ir = ir_function(ir, "__cy_vref_clean_wrap_Impl_as_Base_Base__fail")
        legacy_wrapper_ir = ir_function(ir, "__cy_vref_wrap_Impl_as_Base_Base__fail")
        self.assertNotIn('__cy_exc_state', fail_ir)
        self.assertNotIn('__cy_exc_state', clean_wrapper_ir)
        self.assertNotIn('call_exc_flag', clean_wrapper_ir)
        self.assertNotIn('call void @"cy_throw"', clean_wrapper_ir)
        self.assertIn('call i64 @"Impl__fail', clean_wrapper_ir)
        self.assertIn('call i64 @"Impl__fail', legacy_wrapper_ir)
        self.assertNotIn('call i8* @"cy_begin_catch"', legacy_wrapper_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_vref_param_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            return 1

                    class Impl(Base):
                        def __init__(self):
                            pass

                        def fail(self) -> int64:
                            raise ValueError("bad")
                            return 0

                    def dyn(x: vref[Base]) -> int64:
                        try:
                            return x.fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Impl] = new Impl()
                        return dyn(vref[Base](p))
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        start = ir.index('define i64 @"dyn"')
        end = ir.find("\ndefine ", start + 1)
        if end == -1:
            end = len(ir)
        dyn_ir = ir[start:end]
        self.assertIn('define i64 @"dyn"({i8*, {i8**, i8**, i64, i64}*} %"x") personality', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_vref_param_and_clean_helper_arg_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        @interface
                        def add(self, value: int64) -> int64:
                            return value

                    class Impl(Base):
                        def add(self, value: int64) -> int64:
                            if value == 7:
                                raise ValueError("bad")
                            return value

                    def seed() -> int64:
                        return 7

                    def dyn(x: vref[Base]) -> int64:
                        try:
                            return x.add(seed())
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Impl] = new Impl()
                        return dyn(vref[Base](p))
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn")
        seed_ir = ir_function(ir, "seed")
        self.assertIn('define i64 @"dyn"({i8*, {i8**, i8**, i64, i64}*} %"x") personality', dyn_ir)
        self.assertIn('define i64 @"seed"()', seed_ir)
        self.assertNotIn("__cy_exc_state", seed_ir)
        self.assertIn('invoke i64 @"seed"()', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('bitcast i8* %"vref_fn_erased" to i64 (i8*, i64)*', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn("call_exc_flag", dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_vref_param_call_with_owned_local_uses_function_cleanup_landing(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            return 1

                    class Impl(Base):
                        def __init__(self):
                            pass

                        def fail(self) -> int64:
                            raise ValueError("bad")
                            return 0

                    def apply(x: vref[Base]) -> int64:
                        values: list[int64] = [1]
                        result = x.fail()
                        return result + len(values)

                    def handled() -> int64:
                        p: ref[Impl] = new Impl()
                        try:
                            return apply(vref[Base](p))
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        apply_ir = ir_function(ir, "apply")
        handled_ir = ir_function(ir, "handled")
        self.assertIn('define i64 @"apply"({i8*, {i8**, i8**, i64, i64}*} %"x") personality', apply_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', apply_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', apply_ir)
        self.assertIn('invoke i64 %"vref_fn', apply_ir)
        self.assertIn('unwind label %"function_cleanup_landing"', apply_ir)
        self.assertIn('function_cleanup_landing:', apply_ir)
        self.assertIn('call void @"cy_list_free"', apply_ir)
        self.assertIn('resume {i8*, i32} %"function_cleanup_landing_lp"', apply_ir)
        self.assertIn('invoke i64 @"apply"(', handled_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handled_ir)
        self.assertNotIn('__cy_exc_state', handled_ir)
        self.assertNotIn('call_exc_flag', apply_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_vref_param_call_with_owned_local_and_clean_helper_arg_uses_cleanup_landing(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        @interface
                        def add(self, value: int64) -> int64:
                            return value

                    class Impl(Base):
                        def add(self, value: int64) -> int64:
                            raise ValueError("method")
                            return value

                    def seed_fail() -> int64:
                        raise ValueError("seed")
                        return 0

                    def seed_ok() -> int64:
                        return 7

                    def apply_seed(x: vref[Base]) -> int64:
                        values: list[int64] = [1]
                        result = x.add(seed_fail())
                        return result + len(values)

                    def apply_method(x: vref[Base]) -> int64:
                        values: list[int64] = [2]
                        result = x.add(seed_ok())
                        return result + len(values)

                    def handled_seed(x: vref[Base]) -> int64:
                        try:
                            return apply_seed(x)
                        except ValueError:
                            return 40
                        return 0

                    def handled_method(x: vref[Base]) -> int64:
                        try:
                            return apply_method(x)
                        except ValueError:
                            return 2
                        return 0

                    def main() -> int64:
                        p: ref[Impl] = new Impl()
                        x = vref[Base](p)
                        return handled_seed(x) + handled_method(x)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        apply_seed_ir = ir_function(ir, "apply_seed")
        apply_method_ir = ir_function(ir, "apply_method")
        self.assertIn('define i64 @"apply_seed"({i8*, {i8**, i8**, i64, i64}*} %"x") personality', apply_seed_ir)
        self.assertIn('invoke i64 @"seed_fail"()', apply_seed_ir)
        self.assertIn('unwind label %"function_cleanup_landing"', apply_seed_ir)
        self.assertIn('function_cleanup_landing:', apply_seed_ir)
        self.assertIn('call void @"cy_list_free"', apply_seed_ir)
        self.assertIn('resume {i8*, i32} %"function_cleanup_landing_lp"', apply_seed_ir)
        self.assertNotIn('__cy_exc_state', apply_seed_ir)
        self.assertNotIn('call_exc_flag', apply_seed_ir)
        self.assertIn('define i64 @"apply_method"({i8*, {i8**, i8**, i64, i64}*} %"x") personality', apply_method_ir)
        self.assertIn('call i64 @"seed_ok"()', apply_method_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', apply_method_ir)
        self.assertIn('invoke i64 %"vref_fn', apply_method_ir)
        self.assertIn('unwind label %"function_cleanup_landing"', apply_method_ir)
        self.assertIn('function_cleanup_landing:', apply_method_ir)
        self.assertIn('call void @"cy_list_free"', apply_method_ir)
        self.assertIn('resume {i8*, i32} %"function_cleanup_landing_lp"', apply_method_ir)
        self.assertNotIn('__cy_exc_state', apply_method_ir)
        self.assertNotIn('call_exc_flag', apply_method_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_ref_vref_param_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        @const
                        def fail(self) -> int64:
                            return 1

                    class Impl(Base):
                        @const
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_slot(x: ref[vref[Base]]) -> int64:
                        try:
                            return x().fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Impl] = new Impl()
                        slot: vref[Base] = vref[Base](p)
                        return dyn_slot(ref(slot))
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        start = ir.index('define i64 @"dyn_slot"')
        end = ir.find("\ndefine ", start + 1)
        if end == -1:
            end = len(ir)
        dyn_ir = ir[start:end]
        self.assertIn('define i64 @"dyn_slot"({i8*, {i8**, i8**, i64, i64}*}* %"x") personality', dyn_ir)
        self.assertIn('%"deref', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_cref_vref_param_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        @const
                        def fail(self) -> int64:
                            return 1

                    class Impl(Base):
                        @const
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_slot(x: cref[vref[Base]]) -> int64:
                        try:
                            return x().fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Impl] = new Impl()
                        slot: vref[Base] = vref[Base](p)
                        return dyn_slot(cref(slot))
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        start = ir.index('define i64 @"dyn_slot"')
        end = ir.find("\ndefine ", start + 1)
        if end == -1:
            end = len(ir)
        dyn_ir = ir[start:end]
        self.assertIn('define i64 @"dyn_slot"({i8*, {i8**, i8**, i64, i64}*}* %"x") personality', dyn_ir)
        self.assertIn('%"deref', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_nested_ref_vref_static_index_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_slot(x: ref[tuple[vref[Base]]]) -> int64:
                        try:
                            return x()[0].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        slot: tuple[vref[Base]] = (item,)
                        return dyn_slot(ref(slot))
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        start = ir.index('define i64 @"dyn_slot"')
        end = ir.find("\ndefine ", start + 1)
        if end == -1:
            end = len(ir)
        dyn_ir = ir[start:end]
        self.assertIn('define i64 @"dyn_slot"({{i8*, {i8**, i8**, i64, i64}*}}* %"x") personality', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_nested_ref_vref_dynamic_index_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_slot(x: ref[tuple[vref[Base], vref[Base]]], idx: int64) -> int64:
                        try:
                            return x()[idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        slot: tuple[vref[Base], vref[Base]] = (item, item)
                        return dyn_slot(ref(slot), 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('define i64 @"dyn_slot"({{i8*, {i8**, i8**, i64, i64}*}, {i8*, {i8**, i8**, i64, i64}*}}* %"x", i64 %"idx") personality', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_nested_cref_vref_dynamic_index_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_slot(x: cref[tuple[vref[Base], vref[Base]]], idx: int64) -> int64:
                        try:
                            return x()[idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        slot: tuple[vref[Base], vref[Base]] = (item, item)
                        return dyn_slot(cref(slot), 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('define i64 @"dyn_slot"({{i8*, {i8**, i8**, i64, i64}*}, {i8*, {i8**, i8**, i64, i64}*}}* %"x", i64 %"idx") personality', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_tuple_vref_static_index_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_slot(items: tuple[vref[Base]]) -> int64:
                        try:
                            return items[0].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        items: tuple[vref[Base]] = (item,)
                        return dyn_slot(items)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('define i64 @"dyn_slot"', dyn_ir)
        self.assertIn('personality', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_tuple_vref_dynamic_index_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_slot(items: tuple[vref[Base], vref[Base]], idx: int64) -> int64:
                        try:
                            return items[idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        items: tuple[vref[Base], vref[Base]] = (item, item)
                        return dyn_slot(items, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('define i64 @"dyn_slot"', dyn_ir)
        self.assertIn('personality', dyn_ir)
        self.assertIn('tuple_dyn_case0:', dyn_ir)
        self.assertIn('tuple_dyn_case1:', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_list_vref_dynamic_index_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_slot(items: list[vref[Base]], idx: int64) -> int64:
                        try:
                            return items[idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        return dyn_slot([item, item], 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('define i64 @"dyn_slot"(i8* %"items", i64 %"idx") personality', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_local_copy_list_vref_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_slot(items: list[vref[Base]], idx: int64) -> int64:
                        copy: list[vref[Base]] = items
                        try:
                            return copy[idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        return dyn_slot([item, item], 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('define i64 @"dyn_slot"(i8* %"items", i64 %"idx") personality', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_returned_list_vref_local_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def make_items(p: ref[Base]) -> list[vref[Base]]:
                        item: vref[Base] = vref[Base](p)
                        return [item, item]

                    def dyn_slot(p: ref[Base], idx: int64) -> int64:
                        try:
                            items: list[vref[Base]] = make_items(p)
                            return items[idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        return dyn_slot(p, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        make_ir = ir_function(ir, "make_items")
        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('define i8* @"make_items"({i64}* %"p")', make_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', make_ir)
        self.assertIn('define i64 @"dyn_slot"({i64}* %"p", i64 %"idx") personality', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_list_tuple_vref_dynamic_index_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_slot(items: list[tuple[vref[Base], vref[Base]]], idx: int64) -> int64:
                        try:
                            return items[0][idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        return dyn_slot([(item, item)], 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('define i64 @"dyn_slot"(i8* %"items", i64 %"idx") personality', dyn_ir)
        self.assertIn('tuple_dyn_case0:', dyn_ir)
        self.assertIn('tuple_dyn_case1:', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_returned_list_tuple_vref_local_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def make_items(p: ref[Base]) -> list[tuple[vref[Base], vref[Base]]]:
                        item: vref[Base] = vref[Base](p)
                        return [(item, item)]

                    def dyn_slot(p: ref[Base], idx: int64) -> int64:
                        try:
                            items: list[tuple[vref[Base], vref[Base]]] = make_items(p)
                            return items[0][idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        return dyn_slot(p, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        make_ir = ir_function(ir, "make_items")
        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('define i8* @"make_items"({i64}* %"p")', make_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', make_ir)
        self.assertIn('define i64 @"dyn_slot"({i64}* %"p", i64 %"idx") personality', dyn_ir)
        self.assertIn('tuple_dyn_case0:', dyn_ir)
        self.assertIn('tuple_dyn_case1:', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_dict_vref_value_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_slot(items: dict[int64, vref[Base]], key: int64) -> int64:
                        try:
                            return items[key].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        return dyn_slot({1: item}, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('define i64 @"dyn_slot"(i8* %"items", i64 %"key") personality', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_dict_tuple_vref_dynamic_index_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_slot(items: dict[int64, tuple[vref[Base], vref[Base]]], key: int64, idx: int64) -> int64:
                        try:
                            return items[key][idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        return dyn_slot({1: (item, item)}, 1, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('define i64 @"dyn_slot"(i8* %"items", i64 %"key", i64 %"idx") personality', dyn_ir)
        self.assertIn('tuple_dyn_case0:', dyn_ir)
        self.assertIn('tuple_dyn_case1:', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_returned_dict_tuple_vref_local_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def make_items(p: ref[Base]) -> dict[int64, tuple[vref[Base], vref[Base]]]:
                        item: vref[Base] = vref[Base](p)
                        return {1: (item, item)}

                    def dyn_slot(p: ref[Base], key: int64, idx: int64) -> int64:
                        try:
                            items: dict[int64, tuple[vref[Base], vref[Base]]] = make_items(p)
                            return items[key][idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        return dyn_slot(p, 1, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        make_ir = ir_function(ir, "make_items")
        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('define i8* @"make_items"({i64}* %"p")', make_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', make_ir)
        self.assertIn('define i64 @"dyn_slot"({i64}* %"p", i64 %"key", i64 %"idx") personality', dyn_ir)
        self.assertIn('tuple_dyn_case0:', dyn_ir)
        self.assertIn('tuple_dyn_case1:', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_returned_dict_vref_value_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def make_items(p: ref[Base]) -> dict[int64, vref[Base]]:
                        item: vref[Base] = vref[Base](p)
                        return {1: item}

                    def dyn_slot(p: ref[Base], key: int64) -> int64:
                        try:
                            items: dict[int64, vref[Base]] = make_items(p)
                            return items[key].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        return dyn_slot(p, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        make_ir = ir_function(ir, "make_items")
        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('define i8* @"make_items"({i64}* %"p")', make_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', make_ir)
        self.assertIn('define i64 @"dyn_slot"({i64}* %"p", i64 %"key") personality', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_list_vref_loop_target_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_loop(items: list[vref[Base]]) -> int64:
                        try:
                            for item in items:
                                return item.fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        return dyn_loop([item])
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_loop")
        self.assertIn('define i64 @"dyn_loop"(i8* %"items") personality', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_list_tuple_vref_loop_target_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_loop(items: list[tuple[vref[Base], vref[Base]]], idx: int64) -> int64:
                        try:
                            for item in items:
                                return item[idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        return dyn_loop([(item, item)], 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_loop")
        self.assertIn('define i64 @"dyn_loop"(i8* %"items", i64 %"idx") personality', dyn_ir)
        self.assertIn('tuple_dyn_case0:', dyn_ir)
        self.assertIn('tuple_dyn_case1:', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_returned_list_tuple_vref_loop_target_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def make_items(p: ref[Base]) -> list[tuple[vref[Base], vref[Base]]]:
                        item: vref[Base] = vref[Base](p)
                        return [(item, item)]

                    def dyn_loop(p: ref[Base], idx: int64) -> int64:
                        try:
                            items: list[tuple[vref[Base], vref[Base]]] = make_items(p)
                            for item in items:
                                return item[idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        return dyn_loop(p, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        make_ir = ir_function(ir, "make_items")
        dyn_ir = ir_function(ir, "dyn_loop")
        self.assertIn('define i8* @"make_items"({i64}* %"p")', make_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', make_ir)
        self.assertIn('define i64 @"dyn_loop"({i64}* %"p", i64 %"idx") personality', dyn_ir)
        self.assertIn('tuple_dyn_case0:', dyn_ir)
        self.assertIn('tuple_dyn_case1:', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_dict_vref_values_loop_target_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_loop(items: dict[int64, vref[Base]]) -> int64:
                        try:
                            for item in items.values():
                                return item.fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        return dyn_loop({1: item})
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_loop")
        self.assertIn('define i64 @"dyn_loop"(i8* %"items") personality', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_dict_tuple_vref_values_loop_target_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_loop(items: dict[int64, tuple[vref[Base], vref[Base]]], idx: int64) -> int64:
                        try:
                            for item in items.values():
                                return item[idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        return dyn_loop({1: (item, item)}, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_loop")
        self.assertIn('define i64 @"dyn_loop"(i8* %"items", i64 %"idx") personality', dyn_ir)
        self.assertIn('tuple_dyn_case0:', dyn_ir)
        self.assertIn('tuple_dyn_case1:', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_list_vref_enumerate_target_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_loop(items: list[vref[Base]]) -> int64:
                        try:
                            for idx, item in enumerate(items):
                                return item.fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        return dyn_loop([item])
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_loop")
        self.assertIn('define i64 @"dyn_loop"(i8* %"items") personality', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_list_tuple_vref_enumerate_target_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_loop(items: list[tuple[vref[Base], vref[Base]]], idx: int64) -> int64:
                        try:
                            for pos, item in enumerate(items):
                                return item[idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        return dyn_loop([(item, item)], 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_loop")
        self.assertIn('define i64 @"dyn_loop"(i8* %"items", i64 %"idx") personality', dyn_ir)
        self.assertIn('tuple_dyn_case0:', dyn_ir)
        self.assertIn('tuple_dyn_case1:', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_dict_vref_items_loop_target_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_loop(items: dict[int64, vref[Base]]) -> int64:
                        try:
                            for key, item in items.items():
                                return item.fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        return dyn_loop({1: item})
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_loop")
        self.assertIn('define i64 @"dyn_loop"(i8* %"items") personality', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_dict_tuple_vref_items_loop_target_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_loop(items: dict[int64, tuple[vref[Base], vref[Base]]], idx: int64) -> int64:
                        try:
                            for key, item in items.items():
                                return item[idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        return dyn_loop({1: (item, item)}, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_loop")
        self.assertIn('define i64 @"dyn_loop"(i8* %"items", i64 %"idx") personality', dyn_ir)
        self.assertIn('tuple_dyn_case0:', dyn_ir)
        self.assertIn('tuple_dyn_case1:', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_saved_list_vref_iterator_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_loop(items: list[vref[Base]]) -> int64:
                        it = iter(items)
                        try:
                            for item in it:
                                return item.fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        return dyn_loop([item])
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_loop")
        self.assertIn('define i64 @"dyn_loop"(i8* %"items") personality', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_saved_list_tuple_vref_iterator_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_loop(items: list[tuple[vref[Base], vref[Base]]], idx: int64) -> int64:
                        it = iter(items)
                        try:
                            for item in it:
                                return item[idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        return dyn_loop([(item, item)], 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_loop")
        self.assertIn('define i64 @"dyn_loop"(i8* %"items", i64 %"idx") personality', dyn_ir)
        self.assertIn('tuple_dyn_case0:', dyn_ir)
        self.assertIn('tuple_dyn_case1:', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_saved_dict_vref_values_iterator_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_loop(items: dict[int64, vref[Base]]) -> int64:
                        it = iter(items.values())
                        try:
                            for item in it:
                                return item.fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        return dyn_loop({1: item})
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_loop")
        self.assertIn('define i64 @"dyn_loop"(i8* %"items") personality', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_saved_dict_tuple_vref_values_iterator_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_loop(items: dict[int64, tuple[vref[Base], vref[Base]]], idx: int64) -> int64:
                        it = iter(items.values())
                        try:
                            for item in it:
                                return item[idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        return dyn_loop({1: (item, item)}, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_loop")
        self.assertIn('define i64 @"dyn_loop"(i8* %"items", i64 %"idx") personality', dyn_ir)
        self.assertIn('tuple_dyn_case0:', dyn_ir)
        self.assertIn('tuple_dyn_case1:', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_saved_dict_vref_items_iterator_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_loop(items: dict[int64, vref[Base]]) -> int64:
                        it = iter(items.items())
                        try:
                            for key, item in it:
                                return item.fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        return dyn_loop({1: item})
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_loop")
        self.assertIn('define i64 @"dyn_loop"(i8* %"items") personality', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_saved_dict_tuple_vref_items_iterator_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def dyn_loop(items: dict[int64, tuple[vref[Base], vref[Base]]], idx: int64) -> int64:
                        it = iter(items.items())
                        try:
                            for key, item in it:
                                return item[idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        item: vref[Base] = vref[Base](p)
                        return dyn_loop({1: (item, item)}, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_loop")
        self.assertIn('define i64 @"dyn_loop"(i8* %"items", i64 %"idx") personality', dyn_ir)
        self.assertIn('tuple_dyn_case0:', dyn_ir)
        self.assertIn('tuple_dyn_case1:', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_returned_dict_tuple_vref_saved_items_iterator_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def make_items(p: ref[Base]) -> dict[int64, tuple[vref[Base], vref[Base]]]:
                        item: vref[Base] = vref[Base](p)
                        return {1: (item, item)}

                    def dyn_loop(p: ref[Base], idx: int64) -> int64:
                        items: dict[int64, tuple[vref[Base], vref[Base]]] = make_items(p)
                        it = iter(items.items())
                        try:
                            for key, item in it:
                                return item[idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        return dyn_loop(p, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        make_ir = ir_function(ir, "make_items")
        dyn_ir = ir_function(ir, "dyn_loop")
        self.assertIn('define i8* @"make_items"({i64}* %"p")', make_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', make_ir)
        self.assertIn('define i64 @"dyn_loop"({i64}* %"p", i64 %"idx") personality', dyn_ir)
        self.assertIn('tuple_dyn_case0:', dyn_ir)
        self.assertIn('tuple_dyn_case1:', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_returned_tuple_vref_local_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def make_items(p: ref[Base]) -> tuple[vref[Base], vref[Base]]:
                        item: vref[Base] = vref[Base](p)
                        return (item, item)

                    def dyn_slot(p: ref[Base], idx: int64) -> int64:
                        try:
                            items: tuple[vref[Base], vref[Base]] = make_items(p)
                            return items[idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        return dyn_slot(p, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        make_ir = ir_function(ir, "make_items")
        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('define {{i8*, {i8**, i8**, i64, i64}*}, {i8*, {i8**, i8**, i64, i64}*}} @"make_items"({i64}* %"p")', make_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', make_ir)
        self.assertIn('define i64 @"dyn_slot"({i64}* %"p", i64 %"idx") personality', dyn_ir)
        self.assertIn('tuple_dyn_case0:', dyn_ir)
        self.assertIn('tuple_dyn_case1:', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_tuple_vref_call_result_dynamic_index_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def make_items(p: ref[Base]) -> tuple[vref[Base], vref[Base]]:
                        item: vref[Base] = vref[Base](p)
                        return (item, item)

                    def dyn_slot(p: ref[Base], idx: int64) -> int64:
                        try:
                            return make_items(p)[idx].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        return dyn_slot(p, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('define i64 @"dyn_slot"({i64}* %"p", i64 %"idx") personality', dyn_ir)
        self.assertIn('tuple_dyn_case0:', dyn_ir)
        self.assertIn('tuple_dyn_case1:', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_tuple_vref_call_result_static_index_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            raise ValueError
                            return 0

                    def make_items(p: ref[Base]) -> tuple[vref[Base]]:
                        item: vref[Base] = vref[Base](p)
                        return (item,)

                    def dyn_slot(p: ref[Base]) -> int64:
                        try:
                            return make_items(p)[0].fail()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Base] = new Base()
                        return dyn_slot(p)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('define i64 @"dyn_slot"({i64}* %"p") personality', dyn_ir)
        self.assertIn('%"tuple_subscript_tmp', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn('call_exc_flag', dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_tuple_vref_method_call_result_dynamic_index_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runner(Protocol):
                        @interface
                        def run(self) -> int64: ...

                    class Impl(Runner):
                        def run(self) -> int64:
                            raise ValueError("bad")
                            return 0

                    class Box:
                        items: tuple[vref[Runner], vref[Runner]]

                        def __init__(self, items: tuple[vref[Runner], vref[Runner]]):
                            self.items = items

                        def get_items(self) -> tuple[vref[Runner], vref[Runner]]:
                            return self.items

                    def dyn_slot(box: ref[Box], idx: int64) -> int64:
                        try:
                            return box.get_items()[idx].run()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Impl] = new Impl()
                        item: vref[Runner] = vref[Runner](p)
                        items: tuple[vref[Runner], vref[Runner]] = (item, item)
                        box: ref[Box] = new Box(items)
                        return dyn_slot(box, 1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        get_items_ir = ir_function(ir, "Box__get_items")
        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('define {{i8*, {i8**, i8**, i64, i64}*}, {i8*, {i8**, i8**, i64, i64}*}} @"Box__get_items"', get_items_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', get_items_ir)
        self.assertIn('define i64 @"dyn_slot"', dyn_ir)
        self.assertIn("personality", dyn_ir)
        self.assertIn("tuple_dyn_case0:", dyn_ir)
        self.assertIn("tuple_dyn_case1:", dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertNotIn("call_exc_flag", dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_unused_nested_cref_vref_param_uses_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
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
        self.assertIn('define i64 @"dyn_slot"({{i8*, {i8**, i8**, i64, i64}*}}* %"x") personality', dyn_ir)
        self.assertIn('invoke void @"cy_throw"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError', dyn_ir)
        self.assertNotIn("__cy_exc_state", dyn_ir)
        self.assertNotIn("call_exc_flag", dyn_ir)
        llvm.parse_assembly(ir).verify()

    def test_try_function_with_unused_nested_ref_vref_param_uses_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Base:
                        def __init__(self):
                            pass

                        @interface
                        def fail(self) -> int64:
                            return 1

                    def dyn_slot(x: ref[tuple[vref[Base]]]) -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('define i64 @"dyn_slot"({{i8*, {i8**, i8**, i64, i64}*}}* %"x") personality', dyn_ir)
        self.assertIn('invoke void @"cy_throw"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError', dyn_ir)
        self.assertNotIn("__cy_exc_state", dyn_ir)
        self.assertNotIn("call_exc_flag", dyn_ir)
        llvm.parse_assembly(ir).verify()

    def test_try_function_with_unused_ref_callable_param_uses_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def inc(x: int64) -> int64:
                        return x + 1

                    def keep(slot: ref[callable[[int64], int64]]) -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        keep_ir = ir_function(ir, "keep")
        self.assertIn('define i64 @"keep"({i64 (i8*, i64, {i64, {i64, {i8*, i64}, i8*}}*)*, i8*}* %"slot") personality', keep_ir)
        self.assertIn('invoke void @"cy_throw"', keep_ir)
        self.assertIn('zero_try_catch_0_ValueError', keep_ir)
        self.assertNotIn("__cy_exc_state", keep_ir)
        self.assertNotIn("call_exc_flag", keep_ir)
        llvm.parse_assembly(ir).verify()

    def test_try_function_with_owned_runtime_containers_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        cases = {
            "list_case": ("""
                def list_case() -> int64:
                    values: list[int64] = [1, 2]
                    try:
                        raise ValueError
                    except ValueError:
                        return len(values)
                    return 0
            """, "cy_list_len", "cy_list_free", 2),
            "dict_case": ("""
                def dict_case() -> int64:
                    values: dict[int64, int64] = {1: 2}
                    try:
                        raise ValueError
                    except ValueError:
                        return len(values)
                    return 0
            """, "cy_dict_len", "cy_dict_free", 1),
            "set_case": ("""
                def set_case() -> int64:
                    values: set[int64] = {1, 2}
                    try:
                        raise ValueError
                    except ValueError:
                        return len(values)
                    return 0
            """, "cy_set_len", "cy_set_free", 2),
        }

        for name, (source, len_symbol, free_symbol, expected_exit_code) in cases.items():
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmpdir:
                path = os.path.join(tmpdir, "case.cy")
                with open(path, "w") as f:
                    f.write(textwrap.dedent(source).lstrip())
                    f.write(textwrap.dedent(f"""

                        def main() -> int64:
                            return {name}()
                    """))

                ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
                llvm.parse_assembly(ir).verify()

                linked = link_support_into_module(ir)
                obj_path = os.path.join(tmpdir, "case.o")
                exe_path = os.path.join(tmpdir, "case")
                emit_object(linked, obj_path)
                link_exe(obj_path, exe_path)
                result = subprocess.run([exe_path], text=True, capture_output=True)

            func_ir = ir_function(ir, name)
            self.assertIn('personality i32 (i32, i32, i64, i8*, i8*)* @"__cy_personality_v0"', func_ir)
            self.assertIn(f'call i64 @"{len_symbol}"', func_ir)
            self.assertIn(f'call void @"{free_symbol}"', func_ir)
            self.assertLess(
                func_ir.index(f'call i64 @"{len_symbol}"'),
                func_ir.index(f'call void @"{free_symbol}"'),
            )
            self.assertNotIn('__cy_exc_state', func_ir)
            self.assertNotIn('call_exc_flag', func_ir)
            self.assertEqual(result.returncode, expected_exit_code, result.stderr)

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
                    class Sized(Protocol):
                        @interface
                        def size(self) -> int64: ...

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
                    class Sized(Protocol):
                        @interface
                        def size(self) -> int64: ...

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
                    class Runner(Protocol):
                        @interface
                        def run(self) -> int64: ...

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

    def test_try_function_with_vref_field_dynamic_call_uses_clean_slot(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runner(Protocol):
                        @interface
                        def run(self) -> int64: ...

                    class Impl(Runner):
                        def run(self) -> int64:
                            raise ValueError("bad")
                            return 0

                    class Box:
                        item: vref[Runner]

                        def __init__(self, item: vref[Runner]):
                            self.item = item

                        def read(self) -> int64:
                            return self.item.run()

                    def drive(box: ref[Box]) -> int64:
                        try:
                            return box.read()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Impl] = new Impl()
                        box: ref[Box] = new Box(vref[Runner](p))
                        return drive(box)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        run_ir = ir_function(ir, "drive")
        read_ir = ir_function(ir, "Box__read")
        self.assertIn('define i64 @"Box__read"({{i8*, {i8**, i8**, i64, i64}*}}* %"self")', read_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', read_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', read_ir)
        self.assertIn('%"vref_fn', read_ir)
        self.assertNotIn("call_exc_flag", read_ir)
        self.assertIn('define i64 @"drive"({{i8*, {i8**, i8**, i64, i64}*}}* %"box") personality', run_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', run_ir)
        self.assertIn('invoke i64 @"Box__read"', run_ir)
        self.assertNotIn("call_exc_flag", run_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_vref_field_dynamic_call_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runner(Protocol):
                        @interface
                        def run(self) -> int64: ...

                    class Impl(Runner):
                        def run(self) -> int64:
                            raise ValueError("bad")
                            return 0

                    class Box:
                        item: vref[Runner]

                        def __init__(self, item: vref[Runner]):
                            self.item = item

                        def read(self) -> int64:
                            try:
                                return self.item.run()
                            except ValueError:
                                return 42
                            return 0

                    def main() -> int64:
                        p: ref[Impl] = new Impl()
                        box: ref[Box] = new Box(vref[Runner](p))
                        return box.read()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        read_ir = ir_function(ir, "Box__read")
        self.assertIn('define i64 @"Box__read"({{i8*, {i8**, i8**, i64, i64}*}}* %"self") personality', read_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', read_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', read_ir)
        self.assertIn('invoke i64 %"vref_fn', read_ir)
        self.assertIn('unwind label %"zero_try_landing"', read_ir)
        self.assertNotIn("call_exc_flag", read_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_nested_vref_field_dynamic_call_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runner(Protocol):
                        @interface
                        def run(self) -> int64: ...

                    class Impl(Runner):
                        def run(self) -> int64:
                            raise ValueError("bad")
                            return 0

                    class Holder:
                        item: vref[Runner]

                        def __init__(self, item: vref[Runner]):
                            self.item = item

                    class Box:
                        holder: Holder

                        def __init__(self, holder: Holder):
                            self.holder = holder

                        def read(self) -> int64:
                            try:
                                return self.holder.item.run()
                            except ValueError:
                                return 42
                            return 0

                    def main() -> int64:
                        p: ref[Impl] = new Impl()
                        holder: Holder = Holder(vref[Runner](p))
                        box: ref[Box] = new Box(holder)
                        return box.read()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        read_ir = ir_function(ir, "Box__read")
        self.assertIn('define i64 @"Box__read"', read_ir)
        self.assertIn("personality", read_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', read_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', read_ir)
        self.assertIn('invoke i64 %"vref_fn', read_ir)
        self.assertIn('unwind label %"zero_try_landing"', read_ir)
        self.assertNotIn("call_exc_flag", read_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_tuple_vref_field_dynamic_call_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runner(Protocol):
                        @interface
                        def run(self) -> int64: ...

                    class Impl(Runner):
                        def run(self) -> int64:
                            raise ValueError("bad")
                            return 0

                    class Box:
                        items: tuple[vref[Runner], vref[Runner]]

                        def __init__(self, items: tuple[vref[Runner], vref[Runner]]):
                            self.items = items

                        def read(self, idx: int64) -> int64:
                            try:
                                return self.items[idx].run()
                            except ValueError:
                                return 42
                            return 0

                    def main() -> int64:
                        p: ref[Impl] = new Impl()
                        item: vref[Runner] = vref[Runner](p)
                        items: tuple[vref[Runner], vref[Runner]] = (item, item)
                        box: ref[Box] = new Box(items)
                        return box.read(1)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        read_ir = ir_function(ir, "Box__read")
        self.assertIn('define i64 @"Box__read"', read_ir)
        self.assertIn("personality", read_ir)
        self.assertIn("tuple_dyn_case0:", read_ir)
        self.assertIn("tuple_dyn_case1:", read_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', read_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', read_ir)
        self.assertIn('invoke i64 %"vref_fn', read_ir)
        self.assertIn('unwind label %"zero_try_landing"', read_ir)
        self.assertNotIn("call_exc_flag", read_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_ref_deref_vref_field_dynamic_call_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runner(Protocol):
                        @interface
                        def run(self) -> int64: ...

                    class Impl(Runner):
                        def run(self) -> int64:
                            raise ValueError("bad")
                            return 0

                    class Box:
                        item: vref[Runner]

                        def __init__(self, item: vref[Runner]):
                            self.item = item

                    def dyn_slot(box: ref[Box]) -> int64:
                        try:
                            return box().item.run()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Impl] = new Impl()
                        box: ref[Box] = new Box(vref[Runner](p))
                        return dyn_slot(box)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('define i64 @"dyn_slot"({{i8*, {i8**, i8**, i64, i64}*}}* %"box") personality', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn("call_exc_flag", dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_ref_call_result_vref_field_dynamic_call_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runner:
                        @interface
                        def run(self) -> int64:
                            return 0

                    class Impl(Runner):
                        def run(self) -> int64:
                            raise ValueError("bad")
                            return 0

                    class Box:
                        item: vref[Runner]

                        def __init__(self, item: vref[Runner]):
                            self.item = item

                    def make_box(p: ref[Impl]) -> ref[Box]:
                        return new Box(vref[Runner](p))

                    def dyn_slot(p: ref[Impl]) -> int64:
                        try:
                            return make_box(p)().item.run()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Impl] = new Impl()
                        return dyn_slot(p)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_slot")
        make_box_ir = ir_function(ir, "make_box")
        self.assertIn('define i64 @"dyn_slot"', dyn_ir)
        self.assertIn("personality", dyn_ir)
        self.assertIn('define {{i8*, {i8**, i8**, i64, i64}*}}* @"make_box"({i64}* %"p")', make_box_ir)
        self.assertIn('invoke {{i8*, {i8**, i8**, i64, i64}*}}* @"make_box"', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn("call_exc_flag", dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_new_ref_vref_field_dynamic_call_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runner:
                        @interface
                        def run(self) -> int64:
                            return 0

                    class Impl(Runner):
                        def run(self) -> int64:
                            raise ValueError("bad")
                            return 0

                    class Box:
                        item: vref[Runner]

                        def __init__(self, item: vref[Runner]):
                            self.item = item

                    def dyn_slot(p: ref[Impl]) -> int64:
                        try:
                            return new Box(vref[Runner](p))().item.run()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Impl] = new Impl()
                        return dyn_slot(p)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_slot")
        box_init_ir = ir_function(ir, "Box____init__")
        self.assertIn('define i64 @"dyn_slot"({i64}* %"p") personality', dyn_ir)
        self.assertIn('define void @"Box____init__"({{i8*, {i8**, i8**, i64, i64}*}}* %"self"', box_init_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn("call_exc_flag", dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_cleanup_new_ref_vref_field_dynamic_call_uses_clean_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runner:
                        @interface
                        def run(self) -> int64:
                            return 0

                    class Impl(Runner):
                        def run(self) -> int64:
                            raise ValueError("bad")
                            return 0

                    class Box:
                        item: vref[Runner]

                        def __init__(self, item: vref[Runner]):
                            self.item = item

                        def __del__(self):
                            pass

                    def dyn_slot(p: ref[Impl]) -> int64:
                        try:
                            return new Box(vref[Runner](p))().item.run()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Impl] = new Impl()
                        return dyn_slot(p)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_slot")
        self.assertIn('define i64 @"dyn_slot"({i64}* %"p") personality', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn("call_exc_flag", dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_throwing_ctor_new_ref_vref_field_dynamic_call_uses_clean_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runner:
                        @interface
                        def run(self) -> int64:
                            return 0

                    class Impl(Runner):
                        def run(self) -> int64:
                            raise ValueError("method")
                            return 0

                    class Box:
                        item: vref[Runner]

                        def __init__(self, item: vref[Runner], fail_ctor: bool):
                            if fail_ctor:
                                raise ValueError("ctor")
                            self.item = item

                    def dyn_slot(p: ref[Impl], fail_ctor: bool) -> int64:
                        try:
                            return new Box(vref[Runner](p), fail_ctor)().item.run()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Impl] = new Impl()
                        return dyn_slot(p, False) + dyn_slot(p, True)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_slot")
        box_init_ir = ir_function(ir, "Box____init__")
        self.assertIn('define i64 @"dyn_slot"({i64}* %"p", i1 %"fail_ctor") personality', dyn_ir)
        self.assertIn('define void @"Box____init__"({{i8*, {i8**, i8**, i64, i64}*}}* %"self", {i8*, {i8**, i8**, i64, i64}*} %"item", i1 %"fail_ctor")', box_init_ir)
        self.assertIn('call void @"__cy_throw_ValueError_', box_init_ir)
        self.assertIn('invoke void @"Box____init__"', dyn_ir)
        self.assertIn('unwind label %"payload_ctor_cleanup_landing"', dyn_ir)
        self.assertIn('payload_ctor_cleanup_landing:', dyn_ir)
        self.assertIn('call void @"cy_dealloc"', dyn_ir)
        self.assertIn('invoke void @"cy_throw"', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn("call_exc_flag", dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 84)

    def test_new_ref_vref_field_dynamic_call_with_owned_local_uses_cleanup_landing(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runner:
                        @interface
                        def run(self) -> int64:
                            return 0

                    class Impl(Runner):
                        def run(self) -> int64:
                            raise ValueError("bad")
                            return 0

                    class Box:
                        item: vref[Runner]

                        def __init__(self, item: vref[Runner]):
                            self.item = item

                    def apply(p: ref[Impl]) -> int64:
                        values: list[int64] = [1]
                        result = new Box(vref[Runner](p))().item.run()
                        return result + len(values)

                    def handled() -> int64:
                        p: ref[Impl] = new Impl()
                        try:
                            return apply(p)
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        apply_ir = ir_function(ir, "apply")
        handled_ir = ir_function(ir, "handled")
        self.assertIn('define i64 @"apply"({i64}* %"p") personality', apply_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', apply_ir)
        self.assertIn('invoke i64 %"vref_fn', apply_ir)
        self.assertIn('unwind label %"function_cleanup_landing"', apply_ir)
        self.assertIn('function_cleanup_landing:', apply_ir)
        self.assertIn('call void @"cy_list_free"', apply_ir)
        self.assertIn('resume {i8*, i32} %"function_cleanup_landing_lp"', apply_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', apply_ir)
        self.assertNotIn("call_exc_flag", apply_ir)
        self.assertIn('invoke i64 @"apply"', handled_ir)
        self.assertIn('zero_try_catch_0_ValueError:', handled_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_clean_helper_arg_new_ref_vref_field_dynamic_call_uses_clean_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runner:
                        @interface
                        def run(self) -> int64:
                            return 0

                    class Impl(Runner):
                        def run(self) -> int64:
                            raise ValueError("bad")
                            return 0

                    class Box:
                        item: vref[Runner]

                        def __init__(self, item: vref[Runner]):
                            self.item = item

                    def make_runner(p: ref[Impl]) -> vref[Runner]:
                        return vref[Runner](p)

                    def dyn_slot(p: ref[Impl]) -> int64:
                        try:
                            return new Box(make_runner(p))().item.run()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Impl] = new Impl()
                        return dyn_slot(p)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_slot")
        make_runner_ir = ir_function(ir, "make_runner")
        self.assertIn('define i64 @"dyn_slot"({i64}* %"p") personality', dyn_ir)
        self.assertIn('define {i8*, {i8**, i8**, i64, i64}*} @"make_runner"({i64}* %"p")', make_runner_ir)
        self.assertIn('invoke {i8*, {i8**, i8**, i64, i64}*} @"make_runner"', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn("__cy_exc_state", make_runner_ir)
        self.assertNotIn("call_exc_flag", dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_try_function_with_vref_call_result_dynamic_call_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runner:
                        @interface
                        def run(self) -> int64:
                            return 0

                    class Impl(Runner):
                        def run(self) -> int64:
                            raise ValueError("bad")
                            return 0

                    def make_runner(p: ref[Impl]) -> vref[Runner]:
                        return vref[Runner](p)

                    def dyn_slot(p: ref[Impl]) -> int64:
                        try:
                            return make_runner(p).run()
                        except ValueError:
                            return 42
                        return 0

                    def main() -> int64:
                        p: ref[Impl] = new Impl()
                        return dyn_slot(p)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)
            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        dyn_ir = ir_function(ir, "dyn_slot")
        make_runner_ir = ir_function(ir, "make_runner")
        self.assertIn('define i64 @"dyn_slot"', dyn_ir)
        self.assertIn("personality", dyn_ir)
        self.assertIn('define {i8*, {i8**, i8**, i64, i64}*} @"make_runner"({i64}* %"p")', make_runner_ir)
        self.assertIn('invoke {i8*, {i8**, i8**, i64, i64}*} @"make_runner"', dyn_ir)
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', dyn_ir)
        self.assertIn('invoke i64 %"vref_fn', dyn_ir)
        self.assertIn('unwind label %"zero_try_landing"', dyn_ir)
        self.assertIn('zero_try_catch_0_ValueError:', dyn_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', dyn_ir)
        self.assertNotIn("call_exc_flag", dyn_ir)
        llvm.parse_assembly(ir).verify()
        self.assertEqual(result.returncode, 42)

    def test_type_object_for_dynamic_class_uses_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runner(Protocol):
                        @interface
                        def run(self) -> int64: ...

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

    def test_tuple_iterator_with_callable_value_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def read() -> int64:
                        funcs: tuple[callable[[int64], int64]] = (fail,)
                        it = iter(funcs)
                        for f in it:
                            try:
                                return f(1)
                            except ValueError:
                                return 42
                        return 0

                    def main() -> int64:
                        return read()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            read_ir = ir_function(ir, "read")
            self.assertIn('define i64 @"read"() personality', read_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', read_ir)
            self.assertIn('zero_try_catch_0_ValueError:', read_ir)
            self.assertNotIn('__cy_exc_state', read_ir)
            self.assertNotIn('call_exc_flag', read_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_tuple_iterator_enumerate_callable_value_uses_clean_indirect_invoke(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail(x: int64) -> int64:
                        raise ValueError
                        return x

                    def read() -> int64:
                        funcs: tuple[callable[[int64], int64]] = (fail,)
                        it = iter(funcs)
                        for index, f in enumerate(it):
                            try:
                                return f(index + 1)
                            except ValueError:
                                return 42
                        return 0

                    def main() -> int64:
                        return read()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            read_ir = ir_function(ir, "read")
            self.assertIn('define i64 @"read"() personality', read_ir)
            self.assertRegex(read_ir, r'invoke i64 %"invoke_callable_code"\(i8\* %"invoke_callable_env", i64 %"[^\"]+"\)')
            self.assertIn('zero_try_catch_0_ValueError:', read_ir)
            self.assertNotIn('__cy_exc_state', read_ir)
            self.assertNotIn('call_exc_flag', read_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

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
                    class Runnable(Protocol):
                        @interface
                        def run(self) -> int64: ...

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

    def test_protocol_parameter_without_dynamic_call_uses_zero_cost_signature(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class Runnable(Protocol):
                        @interface
                        def run(self) -> int64: ...

                    def read(x: vref[Runnable]) -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

        read_ir = ir_function(ir, "read")
        self.assertIn('define i64 @"read"({i8*, {i8**, i8**, i64, i64}*} %"x") personality', read_ir)
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', read_ir)
        self.assertNotIn("call_exc_flag", read_ir)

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

    def test_zero_cost_unwind_finally_allows_nested_try_except_unwinding_to_handler(self):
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
                        try:
                            return normal()
                        except RuntimeError:
                            return flag
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            normal_ir = ir_function(ir, "normal")
            main_ir = ir_function(ir, "main")
            self.assertIn('define i64 @"normal"() personality', normal_ir)
            self.assertIn('zero_finally_cleanup:', normal_ir)
            self.assertIn('try_landing:', normal_ir)
            self.assertIn('invoke void @"cy_rethrow"', normal_ir)
            self.assertIn('invoke i64 @"normal"()', main_ir)
            self.assertNotIn("__cy_exc_state", normal_ir)
            self.assertNotIn("call_exc_flag", normal_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 31)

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

    def test_zero_cost_return_finally_with_nested_try_helper_is_no_unwind_for_outer_finally(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    class MyError(Exception):
                        pass

                    def helper() -> int64:
                        global flag
                        try:
                            try:
                                raise RuntimeError
                            except RuntimeError:
                                flag = flag + 1
                            return 0
                        finally:
                            flag = flag + 0
                        return 0

                    def outer() -> int64:
                        try:
                            raise MyError
                        finally:
                            helper()
                        return 0

                    def handled() -> int64:
                        try:
                            return outer()
                        except MyError:
                            return flag + 41
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            helper_ir = ir_function(ir, "helper")
            outer_ir = ir_function(ir, "outer")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"helper"() personality', helper_ir)
            self.assertIn('try_landing:', helper_ir)
            self.assertIn('define i64 @"outer"() personality', outer_ir)
            self.assertIn('zero_finally_cleanup:', outer_ir)
            self.assertIn('call i64 @"helper"()', outer_ir)
            self.assertNotIn('invoke i64 @"helper"()', outer_ir)
            self.assertNotIn('zero_finally_call_cleanup_landing:', outer_ir)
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
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_loop_exit_finally_with_nested_try_helper_is_no_unwind_for_outer_finally(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    class MyError(Exception):
                        pass

                    def helper() -> int64:
                        global flag
                        while True:
                            try:
                                try:
                                    raise RuntimeError
                                except RuntimeError:
                                    flag = flag + 1
                                break
                            finally:
                                flag = flag + 0
                        return 0

                    def outer() -> int64:
                        try:
                            raise MyError
                        finally:
                            helper()
                        return 0

                    def handled() -> int64:
                        try:
                            return outer()
                        except MyError:
                            return flag + 41
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            helper_ir = ir_function(ir, "helper")
            outer_ir = ir_function(ir, "outer")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"helper"() personality', helper_ir)
            self.assertIn('try_landing:', helper_ir)
            self.assertIn('define i64 @"outer"() personality', outer_ir)
            self.assertIn('zero_finally_cleanup:', outer_ir)
            self.assertIn('call i64 @"helper"()', outer_ir)
            self.assertNotIn('invoke i64 @"helper"()', outer_ir)
            self.assertNotIn('zero_finally_call_cleanup_landing:', outer_ir)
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
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_try_except_catch_body_nested_try_helper_is_no_unwind_for_outer_finally(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    class MyError(Exception):
                        pass

                    def helper() -> int64:
                        global flag
                        try:
                            raise ValueError
                        except ValueError:
                            try:
                                raise RuntimeError
                            except RuntimeError:
                                flag = flag + 1
                        return 0

                    def outer() -> int64:
                        try:
                            raise MyError
                        finally:
                            helper()
                        return 0

                    def handled() -> int64:
                        try:
                            return outer()
                        except MyError:
                            return flag + 41
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            helper_ir = ir_function(ir, "helper")
            outer_ir = ir_function(ir, "outer")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"helper"() personality', helper_ir)
            self.assertIn('try_landing:', helper_ir)
            self.assertIn('define i64 @"outer"() personality', outer_ir)
            self.assertIn('zero_finally_cleanup:', outer_ir)
            self.assertIn('call i64 @"helper"()', outer_ir)
            self.assertNotIn('invoke i64 @"helper"()', outer_ir)
            self.assertNotIn('zero_finally_call_cleanup_landing:', outer_ir)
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
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_try_except_uncaught_branch_raise_helper_unwinds_for_outer_finally(self):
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

                    def helper(cond: bool) -> int64:
                        try:
                            if cond:
                                raise RuntimeError
                        except ValueError:
                            return 1
                        return 0

                    def outer() -> int64:
                        try:
                            raise MyError
                        finally:
                            helper(True)
                        return 0

                    def handled() -> int64:
                        try:
                            return outer()
                        except RuntimeError:
                            return destroyed + 41
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            helper_ir = ir_function(ir, "helper")
            outer_ir = ir_function(ir, "outer")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"helper"(i1 %"cond") personality', helper_ir)
            self.assertIn('resume {i8*, i32}', helper_ir)
            self.assertIn('define i64 @"outer"() personality', outer_ir)
            self.assertIn('zero_finally_cleanup:', outer_ir)
            self.assertIn('zero_finally_call_cleanup_landing:', outer_ir)
            self.assertIn('invoke i64 @"helper"(i1 1)', outer_ir)
            self.assertIn('call void @"MyError____del__"', outer_ir)
            self.assertIn('call void @"cy_dealloc"', outer_ir)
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
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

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

    def test_zero_cost_try_finally_cleanup_releases_owned_local_before_resume(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def fail() -> int64:
                        raise ValueError
                        return 0

                    def mark() -> int64:
                        global flag
                        flag = flag + 5
                        return flag

                    def inner() -> int64:
                        values: list[int64] = [1]
                        try:
                            fail()
                        finally:
                            mark()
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
            cleanup_ir = inner_ir[
                inner_ir.index("zero_finally_cleanup:"):
                inner_ir.index("invoke_normal:")
            ]
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('invoke i64 @"fail"()', inner_ir)
            self.assertIn('unwind label %"zero_finally_cleanup"', inner_ir)
            self.assertIn('call i64 @"mark"', cleanup_ir)
            self.assertIn('call void @"cy_list_free"', cleanup_ir)
            self.assertIn('resume {i8*, i32} %"zero_finally_cleanup_lp"', cleanup_ir)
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
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 5)

    def test_zero_cost_try_finally_cleanup_releases_try_body_owned_local_before_resume(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def fail() -> int64:
                        raise ValueError
                        return 0

                    def mark() -> int64:
                        global flag
                        flag = flag + 5
                        return flag

                    def inner() -> int64:
                        try:
                            values: list[int64] = [1]
                            fail()
                        finally:
                            mark()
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
            cleanup_ir = inner_ir[
                inner_ir.index("zero_finally_cleanup:"):
                inner_ir.index("invoke_normal:")
            ]
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('invoke i64 @"fail"()', inner_ir)
            self.assertIn('unwind label %"zero_finally_cleanup"', inner_ir)
            self.assertIn('call i64 @"mark"', cleanup_ir)
            self.assertIn('call void @"cy_list_free"', cleanup_ir)
            self.assertIn('resume {i8*, i32} %"zero_finally_cleanup_lp"', cleanup_ir)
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
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 5)

    def test_zero_cost_try_finally_cleanup_releases_try_body_owned_dict_and_set_before_resume(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        cases = {
            "dict_case": ('values: dict[int64, int64] = {1: 2}', "cy_dict_free"),
            "set_case": ("values: set[int64] = {1, 2}", "cy_set_free"),
        }

        for name, (decl, free_symbol) in cases.items():
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmpdir:
                path = os.path.join(tmpdir, "case.cy")
                with open(path, "w") as f:
                    f.write(textwrap.dedent(f"""
                        flag: int64 = 0

                        def fail() -> int64:
                            raise ValueError
                            return 0

                        def mark() -> int64:
                            global flag
                            flag = flag + 7
                            return flag

                        def inner() -> int64:
                            try:
                                {decl}
                                fail()
                            finally:
                                mark()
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
                cleanup_ir = inner_ir[
                    inner_ir.index("zero_finally_cleanup:"):
                    inner_ir.index("invoke_normal:")
                ]
                self.assertIn('define i64 @"inner"() personality', inner_ir)
                self.assertIn('invoke i64 @"fail"()', inner_ir)
                self.assertIn('unwind label %"zero_finally_cleanup"', inner_ir)
                self.assertIn('call i64 @"mark"', cleanup_ir)
                self.assertIn(f'call void @"{free_symbol}"', cleanup_ir)
                self.assertIn('resume {i8*, i32} %"zero_finally_cleanup_lp"', cleanup_ir)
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
                result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

            self.assertEqual(result.returncode, 7)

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

    def test_zero_cost_unwind_finally_allows_nested_unwind_finally_to_caller(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def fail() -> int64:
                        raise ValueError
                        return 0

                    def inner() -> int64:
                        global flag
                        try:
                            try:
                                fail()
                            finally:
                                flag = flag + 3
                        finally:
                            flag = flag + 7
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
            self.assertIn('invoke i64 @"fail"()', inner_ir)
            self.assertGreaterEqual(inner_ir.count('landingpad {i8*, i32} cleanup'), 2)
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('zero_finally_cleanup_1:', inner_ir)
            self.assertIn('invoke void @"cy_rethrow"', inner_ir)
            self.assertIn('resume {i8*, i32} %"zero_finally_cleanup_lp"', inner_ir)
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
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 10)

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

    def test_zero_cost_unwind_finally_nested_try_except_unwinds_to_caller(self):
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
                        try:
                            return inner()
                        except RuntimeError:
                            return flag
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir_function(ir, "inner")
            main_ir = ir_function(ir, "main")
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('try_landing:', inner_ir)
            self.assertIn('invoke void @"cy_rethrow"', inner_ir)
            self.assertIn('invoke i64 @"inner"()', main_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 31)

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
            self.assertIn('RuntimeError', handled_ir)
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

    def test_zero_cost_nested_try_uncaught_name_can_unwind_past_outer_try(self):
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
                        try:
                            handled()
                        except RuntimeError:
                            return 42
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            main_ir = ir_function(ir, "main")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('zero_try_unmatched:', handled_ir)
            self.assertIn('invoke void @"cy_rethrow"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            self.assertIn('invoke i64 @"handled"()', main_ir)
            self.assertNotIn("__cy_exc_state", main_ir)
            self.assertNotIn("call_exc_flag", main_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_nested_try_uncaught_name_can_hit_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def handled() -> int64:
                        try:
                            try:
                                raise RuntimeError
                            except ValueError:
                                return 1
                        except RuntimeError:
                            return 42
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('zero_try_catch_0_RuntimeError', handled_ir)
            self.assertIn('zero_try_unmatched_1:', handled_ir)
            self.assertIn('invoke void @"cy_rethrow"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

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

    def test_zero_cost_catch_body_nested_try_unwind_can_reach_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def handled() -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                try:
                                    raise RuntimeError
                                except TypeError:
                                    return 1
                                return 2
                        except RuntimeError:
                            return 42
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('zero_try_0_catch_cleanup_landing:', handled_ir)
            self.assertIn('zero_try_unmatched_2:', handled_ir)
            self.assertIn('invoke void @"cy_rethrow"', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_nested_try_unwind_cleans_user_payload(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    class OldError(Exception):
                        def __del__(self):
                            global marker
                            marker = marker + 1

                    def handled() -> int64:
                        try:
                            try:
                                raise OldError
                            except OldError:
                                try:
                                    raise RuntimeError
                                except TypeError:
                                    return 1
                                return 2
                        except RuntimeError:
                            return marker + 41
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('zero_try_0_catch_cleanup_landing:', handled_ir)
            self.assertIn('call void @"OldError____del__"', handled_ir)
            self.assertIn('call void @"cy_dealloc"', handled_ir)
            self.assertIn('invoke void @"cy_rethrow"', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_nested_raise_inside_if_can_unwind_to_caller(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def handled(cond: bool) -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            if cond:
                                raise RuntimeError("override")
                            return 1
                        return 0

                    def wrapped() -> int64:
                        try:
                            return handled(True)
                        except RuntimeError as err:
                            return len(err.message) + 33
                        return 0

                    def main() -> int64:
                        return handled(False) + wrapped()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            wrapped_ir = ir_function(ir, "wrapped")
            self.assertIn('define i64 @"handled"(i1 %"cond") personality', handled_ir)
            self.assertIn('define i64 @"wrapped"() personality', wrapped_ir)
            self.assertIn('zero_try_catch_0_ValueError:', handled_ir)
            self.assertIn('call void @"cy_end_catch"', handled_ir)
            self.assertIn('call void @"cy_throw"', handled_ir)
            self.assertIn('invoke i64 @"handled"', wrapped_ir)
            self.assertIn('zero_try_catch_0_RuntimeError:', wrapped_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            self.assertNotIn("__cy_exc_state", wrapped_ir)
            self.assertNotIn("call_exc_flag", wrapped_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_raise_can_unwind_to_same_function_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def handled() -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                raise RuntimeError("override")
                        except RuntimeError as err:
                            return len(err.message) + 34
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('zero_try_catch_0_ValueError:', handled_ir)
            self.assertIn('zero_try_catch_0_RuntimeError:', handled_ir)
            self.assertIn('call void @"cy_end_catch"', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_can_raise_new_user_exception_to_caller(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global marker
                            marker = marker + 1

                    def handled() -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            raise MyError
                        return 0

                    def wrapped() -> int64:
                        try:
                            handled()
                        except MyError:
                            return 41
                        return 0

                    def main() -> int64:
                        return wrapped() + marker
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            wrapped_ir = ir_function(ir, "wrapped")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('define i64 @"wrapped"() personality', wrapped_ir)
            self.assertIn('zero_try_catch_0_ValueError:', handled_ir)
            self.assertIn('call void @"cy_end_catch"', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertIn('invoke i64 @"handled"', wrapped_ir)
            self.assertIn('zero_try_catch_0_MyError:', wrapped_ir)
            self.assertIn('call void @"MyError____del__"', wrapped_ir)
            self.assertIn('call void @"cy_dealloc"', wrapped_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            self.assertNotIn("__cy_exc_state", wrapped_ir)
            self.assertNotIn("call_exc_flag", wrapped_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_can_raise_new_user_exception_to_same_function_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global marker
                            marker = marker + 1

                    def handled() -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                raise MyError
                        except MyError:
                            return 41
                        return 0

                    def main() -> int64:
                        return handled() + marker
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('zero_try_catch_0_ValueError:', handled_ir)
            self.assertIn('zero_try_catch_0_MyError:', handled_ir)
            self.assertIn('call void @"cy_end_catch"', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertIn('call void @"MyError____del__"', handled_ir)
            self.assertIn('call void @"cy_dealloc"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_can_raise_user_exception_constructor_to_caller(self):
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
                            raise ValueError
                        except ValueError:
                            raise MyError(41)
                        return 0

                    def wrapped() -> int64:
                        try:
                            handled()
                        except MyError as e:
                            return e.code + 1
                        return 0

                    def main() -> int64:
                        return wrapped()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            wrapped_ir = ir_function(ir, "wrapped")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('define i64 @"wrapped"() personality', wrapped_ir)
            self.assertIn('zero_try_catch_0_ValueError:', handled_ir)
            self.assertIn('call void @"cy_end_catch"', handled_ir)
            self.assertIn('@"MyError____init__"', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertIn('invoke i64 @"handled"', wrapped_ir)
            self.assertIn('zero_try_catch_0_MyError:', wrapped_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            self.assertNotIn("__cy_exc_state", wrapped_ir)
            self.assertNotIn("call_exc_flag", wrapped_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_can_raise_user_exception_constructor_to_same_function_handler(self):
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
                            try:
                                raise ValueError
                            except ValueError:
                                raise MyError(41)
                        except MyError as e:
                            return e.code + 1
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('zero_try_catch_0_ValueError:', handled_ir)
            self.assertIn('zero_try_catch_0_MyError:', handled_ir)
            self.assertIn('call void @"cy_end_catch"', handled_ir)
            self.assertIn('@"MyError____init__"', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_can_raise_user_exception_constructor_with_keyword_arg(self):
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
                            try:
                                raise ValueError
                            except ValueError:
                                raise MyError(code=41)
                        except MyError as e:
                            return e.code + 1
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('zero_try_catch_0_ValueError:', handled_ir)
            self.assertIn('zero_try_catch_0_MyError:', handled_ir)
            self.assertIn('invoke void @"MyError____init__', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_can_raise_user_exception_constructor_with_static_keyword_unpack(self):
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
                            try:
                                raise ValueError
                            except ValueError:
                                raise MyError(**{"code": 41})
                        except MyError as e:
                            return e.code + 1
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('zero_try_catch_0_ValueError:', handled_ir)
            self.assertIn('zero_try_catch_0_MyError:', handled_ir)
            self.assertIn('invoke void @"MyError____init__', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_catch_body_runtime_keyword_unpack_user_exception_constructor_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def make_kwargs() -> dict[str, int64]:
                        return {"code": 41}

                    def handled() -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                raise MyError(**make_kwargs())
                        except MyError as e:
                            return e.code + 1
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('invoke i8* @"make_kwargs"', handled_ir)
            self.assertIn('invoke void @"MyError____init__"', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_can_raise_default_constructible_user_exception(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64 = 41):
                            self.code = code

                    def handled() -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                raise MyError
                        except MyError as e:
                            return e.code + 1
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('zero_try_catch_0_ValueError:', handled_ir)
            self.assertIn('zero_try_catch_0_MyError:', handled_ir)
            self.assertIn('invoke void @"MyError____init__', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_can_raise_overloaded_default_user_exception(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        @overload
                        def __init__(self):
                            self.code = 41

                        @overload
                        def __init__(self, code: int64):
                            self.code = code

                    def handled() -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                raise MyError
                        except MyError as e:
                            return e.code + 1
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('zero_try_catch_0_ValueError:', handled_ir)
            self.assertIn('zero_try_catch_0_MyError:', handled_ir)
            self.assertIn('invoke void @"MyError____init__', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_can_raise_overloaded_arg_user_exception(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        @overload
                        def __init__(self):
                            self.code = 1

                        @overload
                        def __init__(self, code: int64):
                            self.code = code

                    def handled() -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                raise MyError(40)
                        except MyError as e:
                            return e.code + 2
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('zero_try_catch_0_ValueError:', handled_ir)
            self.assertIn('zero_try_catch_0_MyError:', handled_ir)
            self.assertIn('invoke void @"MyError____init__', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_can_raise_user_exception_with_dynamic_arg_to_caller(self):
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
                        try:
                            raise ValueError
                        except ValueError:
                            raise MyError(seed())
                        return 0

                    def wrapped() -> int64:
                        try:
                            handled()
                        except MyError as e:
                            return e.code + 1
                        return 0

                    def main() -> int64:
                        return wrapped()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            wrapped_ir = ir_function(ir, "wrapped")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('invoke i64 @"seed"()', handled_ir)
            self.assertIn('@"MyError____init__"', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertIn('invoke i64 @"handled"', wrapped_ir)
            self.assertIn('zero_try_catch_0_MyError:', wrapped_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            self.assertNotIn("__cy_exc_state", wrapped_ir)
            self.assertNotIn("call_exc_flag", wrapped_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_dynamic_arg_throw_cleans_old_payload_before_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    class OldError(Exception):
                        def __del__(self):
                            global marker
                            marker = marker + 1

                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def seed() -> int64:
                        raise RuntimeError
                        return 41

                    def handled() -> int64:
                        try:
                            try:
                                raise OldError
                            except OldError:
                                raise MyError(seed())
                        except RuntimeError:
                            return marker + 41
                        except MyError:
                            return 0
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('invoke i64 @"seed"()', handled_ir)
            self.assertIn('call void @"OldError____del__"', handled_ir)
            self.assertIn('call void @"cy_dealloc"', handled_ir)
            self.assertIn('zero_try_catch_0_RuntimeError:', handled_ir)
            self.assertIn('zero_try_catch_1_MyError:', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_throwing_arg_that_reads_payload_cleans_old_payload(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    class OldError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                        def __del__(self):
                            global marker
                            marker = marker + 1
                            self.code = 0

                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def fail(code: int64) -> int64:
                        raise RuntimeError("bad")
                        return code

                    def handled() -> int64:
                        try:
                            try:
                                raise OldError(41)
                            except OldError as e:
                                raise MyError(fail(e.code))
                        except RuntimeError as err:
                            return marker * 100 + len(err.message)
                        except MyError:
                            return 0
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('invoke i64 @"fail"', handled_ir)
            self.assertIn('zero_try_0_catch_cleanup_landing:', handled_ir)
            self.assertIn('call void @"OldError____del__"', handled_ir)
            self.assertIn('call void @"cy_dealloc"', handled_ir)
            self.assertIn('call void @"cy_end_catch"', handled_ir)
            self.assertIn('zero_try_catch_0_RuntimeError:', handled_ir)
            self.assertIn('zero_try_catch_1_MyError:', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 103)

    def test_zero_cost_catch_body_constructor_body_throw_cleans_old_payload_before_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    class OldError(Exception):
                        def __del__(self):
                            global marker
                            marker = marker + 1

                    def fail() -> int64:
                        raise RuntimeError("bad")
                        return 0

                    class MyError(Exception):
                        code: int64

                        def __init__(self):
                            self.code = fail()

                    def handled() -> int64:
                        try:
                            try:
                                raise OldError
                            except OldError:
                                raise MyError
                        except RuntimeError as e:
                            return marker + len(e.message) + 38
                        except MyError:
                            return 0
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            ctor_ir = ir_function(ir, "MyError____init__")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('invoke void @"MyError____init__', handled_ir)
            self.assertIn('payload_ctor_cleanup_landing:', handled_ir)
            self.assertIn('call void @"OldError____del__"', handled_ir)
            self.assertIn('call void @"cy_dealloc"', handled_ir)
            self.assertIn('call void @"cy_end_catch"', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertIn('zero_try_catch_0_RuntimeError:', handled_ir)
            self.assertIn('zero_try_catch_1_MyError:', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            self.assertIn('call i64 @"fail"', ctor_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_builtin_message_helper_reads_payload_before_cleanup(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    class MyError(Exception):
                        label: str

                        def __init__(self, label: str):
                            self.label = label

                        def __del__(self):
                            global marker
                            marker = marker + 1
                            self.label = "gone"

                    def keep(label: str) -> str:
                        return label

                    def handled() -> int64:
                        try:
                            try:
                                raise MyError("bad")
                            except MyError as e:
                                raise RuntimeError(keep(e.label))
                        except RuntimeError as err:
                            return marker * 100 + len(err.message)
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('invoke {i8*, i64} @"keep"', handled_ir)
            self.assertIn('call void @"MyError____del__"', handled_ir)
            self.assertIn('call void @"cy_dealloc"', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertIn('zero_try_catch_0_RuntimeError:', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 103)

    def test_zero_cost_catch_body_builtin_message_helper_unwind_cleans_old_payload(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    class MyError(Exception):
                        label: str

                        def __init__(self, label: str):
                            self.label = label

                        def __del__(self):
                            global marker
                            marker = marker + 1

                    def fail(label: str) -> str:
                        raise RuntimeError("bad")
                        return label

                    def handled() -> int64:
                        try:
                            try:
                                raise MyError("old")
                            except MyError as e:
                                raise ValueError(fail(e.label))
                        except RuntimeError as err:
                            return marker * 100 + len(err.message)
                        except ValueError:
                            return 0
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('invoke {i8*, i64} @"fail"', handled_ir)
            self.assertIn('zero_try_0_catch_cleanup_landing:', handled_ir)
            self.assertIn('call void @"MyError____del__"', handled_ir)
            self.assertIn('call void @"cy_dealloc"', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertIn('zero_try_catch_0_RuntimeError:', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 103)

    def test_zero_cost_catch_body_throwing_helper_can_unwind_to_same_function_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fail() -> int64:
                        raise RuntimeError
                        return 0

                    def handled() -> int64:
                        try:
                            try:
                                raise ValueError
                            except ValueError:
                                fail()
                        except RuntimeError:
                            return 42
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('invoke i64 @"fail"()', handled_ir)
            self.assertIn('zero_try_0_catch_cleanup_landing:', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertIn('zero_try_catch_0_RuntimeError:', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_throwing_helper_cleans_user_payload_before_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global marker
                            marker = marker + 1

                    def fail() -> int64:
                        raise RuntimeError
                        return 0

                    def handled() -> int64:
                        try:
                            try:
                                raise MyError
                            except MyError:
                                fail()
                        except RuntimeError:
                            return marker + 41
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('invoke i64 @"fail"()', handled_ir)
            self.assertIn('zero_try_0_catch_cleanup_landing:', handled_ir)
            self.assertIn('call void @"MyError____del__"', handled_ir)
            self.assertIn('call void @"cy_dealloc"', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertIn('zero_try_catch_0_RuntimeError:', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_catch_body_throwing_helper_cleans_user_payload_before_caller_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global marker
                            marker = marker + 1

                    def fail() -> int64:
                        raise RuntimeError
                        return 0

                    def inner() -> int64:
                        try:
                            raise MyError
                        except MyError:
                            fail()
                        return 0

                    def handled() -> int64:
                        try:
                            inner()
                        except RuntimeError:
                            return marker + 41
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir_function(ir, "inner")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"inner"() personality', inner_ir)
            self.assertIn('invoke i64 @"fail"()', inner_ir)
            self.assertIn('zero_try_0_catch_cleanup_landing:', inner_ir)
            self.assertIn('resume {i8*, i32}', inner_ir)
            self.assertIn('call void @"MyError____del__"', inner_ir)
            self.assertIn('call void @"cy_dealloc"', inner_ir)
            self.assertIn('invoke i64 @"inner"', handled_ir)
            self.assertIn('zero_try_catch_0_RuntimeError:', handled_ir)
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
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_try_except_finally_normal_cleanup_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def explicit_helper() -> int64:
                        value: int64 = 0
                        try:
                            raise ValueError
                        except ValueError:
                            return 2
                        finally:
                            value = 1
                        return value

                    def handled() -> int64:
                        try:
                            raise ValueError
                        except ValueError:
                            return explicit_helper()
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            helper_ir = ir_function(ir, "explicit_helper")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"explicit_helper"() personality', helper_ir)
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('invoke i64 @"explicit_helper"()', handled_ir)
            self.assertIn('zero_try_catch_0_ValueError:', helper_ir)
            self.assertIn('zero_try_catch_0_ValueError:', handled_ir)
            self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', helper_ir)
            self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', handled_ir)
            self.assertNotIn("call_exc_flag", helper_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 2)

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

    def test_base_exception_binding_multi_user_payload_none_check_uses_zero_cost(self):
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
            main_ir = ir_function(ir, "main")
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('define i64 @"outer"() personality', outer_ir)
            self.assertIn('invoke i64 @"fail_any"', swallow_ir)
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

        self.assertEqual(result.returncode, 2)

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

    def test_base_exception_binding_record_copy_payload_none_check_multi_user_uses_zero_cost(self):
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
            self.assertIn('define i64 @"swallow"(i1 %"flag") personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_any"', swallow_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 2)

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

    def test_base_exception_binding_record_copy_call_to_view_only_helper_uses_zero_cost(self):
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
            read_ir = ir_function(ir, "read")
            self.assertIn('define i64 @"read"({{i8*, i64}, i64, i8*} %"e")', read_ir)
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_my"()', swallow_ir)
            self.assertIn('label %"payload_cleanup_MyError"', swallow_ir)
            self.assertIn('invoke i64 @"read"', swallow_ir)
            self.assertNotIn("__cy_exc_state", read_ir)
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

    def test_base_exception_binding_record_copy_keyword_call_to_view_helper_uses_zero_cost(self):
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
                            return read(e=copy)
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            swallow_ir = ir_function(ir, "swallow")
            read_ir = ir_function(ir, "read")
            self.assertIn('define i64 @"read"({{i8*, i64}, i64, i8*} %"e")', read_ir)
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"read"', swallow_ir)
            self.assertIn('label %"payload_cleanup_MyError"', swallow_ir)
            self.assertNotIn("__cy_exc_state", read_ir)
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

    def test_base_exception_binding_record_copy_dict_literal_escape_stays_explicit(self):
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
                            items = {1: copy}
                            return len(copy.message)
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

    def test_base_exception_binding_rebound_safe_alias_call_uses_zero_cost(self):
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
            read_ir = ir_function(ir, "read")
            self.assertIn('define i64 @"read"({{i8*, i64}, i64, i8*} %"e")', read_ir)
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"read"', swallow_ir)
            self.assertIn('label %"payload_cleanup_MyError"', swallow_ir)
            self.assertNotIn("__cy_exc_state", read_ir)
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

    def test_base_exception_binding_alias_rebound_from_dynamic_record_stays_explicit(self):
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

                    def identity(e: ExceptionRecord) -> ExceptionRecord:
                        return e

                    def read(e: ExceptionRecord) -> int64:
                        return len(e.message)

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            other = e
                            other = identity(e)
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

    def test_base_exception_binding_record_copy_chain_call_to_view_only_helper_uses_zero_cost(self):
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
            read_ir = ir_function(ir, "read")
            self.assertIn('define i64 @"read"({{i8*, i64}, i64, i8*} %"e")', read_ir)
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_my"()', swallow_ir)
            self.assertIn('label %"payload_cleanup_MyError"', swallow_ir)
            self.assertIn('invoke i64 @"read"', swallow_ir)
            self.assertNotIn("__cy_exc_state", read_ir)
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

    def test_base_exception_binding_record_copy_call_payload_helper_uses_zero_cost_for_unique_user_payload(self):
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

                    def read_payload(e: ExceptionRecord) -> int64:
                        p = ref[MyError].unsafe_cast(e.payload)
                        return p().code

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            copy = e
                            return read_payload(copy)
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            read_ir = ir_function(ir, "read_payload")
            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"read_payload"({{i8*, i64}, i64, i8*} %"e")', read_ir)
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"fail_my"()', swallow_ir)
            self.assertIn('invoke i64 @"read_payload"', swallow_ir)
            self.assertIn('label %"payload_cleanup_MyError"', swallow_ir)
            self.assertNotIn("__cy_exc_state", read_ir)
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

    def test_base_exception_binding_record_copy_call_payload_helper_multi_user_stays_explicit(self):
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

                    def read_payload(e: ExceptionRecord) -> int64:
                        p = ref[MyError].unsafe_cast(e.payload)
                        return p().code

                    def swallow(flag: bool) -> int64:
                        try:
                            fail_any(flag)
                        except Exception as e:
                            copy = e
                            return read_payload(copy)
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

    def test_base_exception_binding_record_copy_chained_view_helper_uses_zero_cost(self):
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

                    def read2(e: ExceptionRecord) -> int64:
                        return read(e)

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            copy = e
                            return read2(copy)
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            read2_ir = ir_function(ir, "read2")
            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"read2"({{i8*, i64}, i64, i8*} %"e")', read2_ir)
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"read2"', swallow_ir)
            self.assertIn('label %"payload_cleanup_MyError"', swallow_ir)
            self.assertNotIn("__cy_exc_state", read2_ir)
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

    def test_base_exception_binding_record_copy_chained_payload_helper_uses_zero_cost_for_unique_user_payload(self):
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
                        raise MyError(39)
                        return 0

                    def read_payload(e: ExceptionRecord) -> int64:
                        p = ref[MyError].unsafe_cast(e.payload)
                        return p().code

                    def read_payload2(e: ExceptionRecord) -> int64:
                        return read_payload(e)

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            copy = e
                            return read_payload2(copy)
                        return 0

                    def main() -> int64:
                        return swallow()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            read_ir = ir_function(ir, "read_payload2")
            swallow_ir = ir_function(ir, "swallow")
            self.assertIn('define i64 @"read_payload2"({{i8*, i64}, i64, i8*} %"e")', read_ir)
            self.assertIn('define i64 @"swallow"() personality', swallow_ir)
            self.assertIn('invoke i64 @"read_payload2"', swallow_ir)
            self.assertIn('label %"payload_cleanup_MyError"', swallow_ir)
            self.assertNotIn("__cy_exc_state", read_ir)
            self.assertNotIn("__cy_exc_state", swallow_ir)
            self.assertNotIn("call_exc_flag", swallow_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True)

        self.assertEqual(result.returncode, 39)

    def test_base_exception_binding_record_copy_recursive_helper_stays_explicit(self):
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

                    def read_loop(e: ExceptionRecord) -> int64:
                        return read_loop(e)

                    def swallow() -> int64:
                        try:
                            fail_my()
                        except Exception as e:
                            copy = e
                            return read_loop(copy)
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

    def test_zero_cost_finally_clean_callable_call_overrides_builtin_exception(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    def fail(x: int64) -> int64:
                        raise RuntimeError
                        return x

                    def inner(f: callable[[int64], int64]) -> int64:
                        global marker
                        try:
                            raise ValueError
                        finally:
                            marker = marker + 5
                            f(1)
                        return 0

                    def handled() -> int64:
                        try:
                            inner(fail)
                        except RuntimeError:
                            return marker
                        except ValueError:
                            return 99
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir_function(ir, "inner")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"inner"({i64 (i8*, i64)*, i8*} %"f") personality', inner_ir)
            self.assertRegex(inner_ir, r'%"load\d+" = load \{i64 \(i8\*, i64\)\*, i8\*\}, \{i64 \(i8\*, i64\)\*, i8\*\}\* %"f_addr"')
            self.assertRegex(inner_ir, r'%"invoke_callable_code" = extractvalue \{i64 \(i8\*, i64\)\*, i8\*\} %"load\d+", 0')
            self.assertRegex(inner_ir, r'%"invoke_callable_env" = extractvalue \{i64 \(i8\*, i64\)\*, i8\*\} %"load\d+", 1')
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', inner_ir)
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('zero_finally_call_cleanup_landing:', inner_ir)
            self.assertIn('resume {i8*, i32}', inner_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertIn('invoke i64 @"inner"(', handled_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 5)

    def test_zero_cost_finally_clean_callable_field_call_overrides_builtin_exception(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    def fail(x: int64) -> int64:
                        raise RuntimeError
                        return x

                    class Box:
                        f: callable[[int64], int64]

                        def __init__(self, f: callable[[int64], int64]):
                            self.f = f

                    def inner(box: ref[Box]) -> int64:
                        global marker
                        try:
                            raise ValueError
                        finally:
                            marker = marker + 7
                            box.f(1)
                        return 0

                    def handled() -> int64:
                        box: ref[Box] = new Box(fail)
                        try:
                            inner(box)
                        except RuntimeError:
                            return marker
                        except ValueError:
                            return 99
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir_function(ir, "inner")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"inner"({{i64 (i8*, i64)*, i8*}}* %"box") personality', inner_ir)
            self.assertIn('%"gep', inner_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', inner_ir)
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('zero_finally_call_cleanup_landing:', inner_ir)
            self.assertIn('resume {i8*, i32}', inner_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertNotIn('define internal i64 @"__cy_callable_thunk_fail_', ir)
            self.assertIn('invoke i64 @"inner"(', handled_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 7)

    def test_zero_cost_finally_clean_callable_call_cleans_user_payload_before_override(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global marker
                            marker = marker + 20

                    def fail(x: int64) -> int64:
                        raise RuntimeError
                        return x

                    def inner(f: callable[[int64], int64]) -> int64:
                        global marker
                        try:
                            raise MyError
                        finally:
                            marker = marker + 5
                            f(1)
                        return 0

                    def handled() -> int64:
                        try:
                            inner(fail)
                        except RuntimeError:
                            return marker
                        except MyError:
                            return 99
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir_function(ir, "inner")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"inner"({i64 (i8*, i64)*, i8*} %"f") personality', inner_ir)
            self.assertIn('invoke i64 %"invoke_callable_code"(i8* %"invoke_callable_env", i64 1)', inner_ir)
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('zero_finally_call_cleanup_landing:', inner_ir)
            self.assertIn('call void @"MyError____del__"', inner_ir)
            self.assertIn('call void @"cy_dealloc"', inner_ir)
            self.assertIn('define internal i64 @"__cy_callable_clean_thunk_fail_', ir)
            self.assertIn('invoke i64 @"inner"(', handled_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 25)

    def test_zero_cost_finally_clean_vref_call_cleans_user_payload_before_override(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global marker
                            marker = marker + 20

                    class Runner(Protocol):
                        @interface
                        def run(self) -> int64: ...

                    class Impl(Runner):
                        def run(self) -> int64:
                            raise RuntimeError
                            return 0

                    def inner(item: vref[Runner]) -> int64:
                        global marker
                        try:
                            raise MyError
                        finally:
                            marker = marker + 5
                            item.run()
                        return 0

                    def handled(x: ref[Impl]) -> int64:
                        try:
                            inner(vref[Runner](x))
                        except RuntimeError:
                            return marker
                        except MyError:
                            return 99
                        return 0

                    def main() -> int64:
                        p: ref[Impl] = new Impl()
                        return handled(p)
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            inner_ir = ir_function(ir, "inner")
            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"inner"({i8*, {i8**, i8**, i64, i64}*} %"item") personality', inner_ir)
            self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable", 1', inner_ir)
            self.assertIn('invoke i64 %"vref_fn', inner_ir)
            self.assertIn('zero_finally_cleanup:', inner_ir)
            self.assertIn('zero_finally_call_cleanup_landing:', inner_ir)
            self.assertIn('call void @"MyError____del__"', inner_ir)
            self.assertIn('call void @"cy_dealloc"', inner_ir)
            self.assertIn('invoke i64 @"inner"(', handled_ir)
            self.assertNotIn("__cy_exc_state", inner_ir)
            self.assertNotIn("call_exc_flag", inner_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 25)

    def test_zero_cost_nested_finally_rethrows_user_payload_to_outer_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def handled() -> int64:
                        global marker
                        try:
                            try:
                                raise MyError(33)
                            finally:
                                marker = 9
                        except MyError as e:
                            return marker + e.code
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('zero_finally_cleanup:', handled_ir)
            self.assertIn('catch i8* null', handled_ir)
            self.assertIn('invoke void @"cy_rethrow"', handled_ir)
            self.assertIn('zero_try_catch_0_MyError:', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_nested_finally_throwing_call_overrides_builtin_to_same_function_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    def fail() -> int64:
                        raise RuntimeError
                        return 0

                    def handled() -> int64:
                        global marker
                        try:
                            try:
                                raise ValueError
                            finally:
                                marker = 41
                                fail()
                        except ValueError:
                            return 0
                        except RuntimeError:
                            return marker + 1
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('zero_finally_cleanup:', handled_ir)
            self.assertIn('zero_finally_call_cleanup_landing:', handled_ir)
            self.assertIn('invoke i64 @"fail"()', handled_ir)
            self.assertIn('invoke void @"cy_rethrow"', handled_ir)
            self.assertIn('zero_try_catch_1_RuntimeError:', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_nested_finally_throwing_call_cleans_user_payload_before_same_function_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    class MyError(Exception):
                        def __del__(self):
                            global marker
                            marker = marker + 1

                    def fail() -> int64:
                        raise RuntimeError
                        return 0

                    def handled() -> int64:
                        global marker
                        try:
                            try:
                                raise MyError
                            finally:
                                marker = marker + 40
                                fail()
                        except MyError:
                            return 0
                        except RuntimeError:
                            return marker + 1
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('zero_finally_cleanup:', handled_ir)
            self.assertIn('zero_finally_call_cleanup_landing:', handled_ir)
            self.assertIn('invoke i64 @"fail"()', handled_ir)
            self.assertIn('invoke void @"cy_rethrow"', handled_ir)
            self.assertIn('zero_try_catch_1_RuntimeError:', handled_ir)
            self.assertIn('call void @"MyError____del__"', handled_ir)
            self.assertIn('call void @"cy_dealloc"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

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

    def test_zero_cost_return_finally_can_call_nested_try_helper(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def mark() -> int64:
                        global flag
                        try:
                            raise RuntimeError
                        except RuntimeError:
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

            mark_ir = ir_function(ir, "mark")
            function_ir = ir_function(ir, "final_call")
            self.assertIn('define i64 @"mark"() personality', mark_ir)
            self.assertIn('try_landing:', mark_ir)
            self.assertIn('call i64 @"mark"', function_ir)
            self.assertNotIn("__cy_exc_state", mark_ir)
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

    def test_zero_cost_return_finally_allows_nested_try_with_return(self):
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

        self.assertEqual(result.returncode, 41)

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

    def test_zero_cost_nested_finally_raise_overrides_to_same_function_handler(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def handled() -> int64:
                        try:
                            try:
                                raise ValueError
                            finally:
                                raise RuntimeError
                        except ValueError:
                            return 0
                        except RuntimeError:
                            return 42
                        return 1

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('zero_finally_cleanup:', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertIn('zero_try_catch_1_RuntimeError:', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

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

    def test_zero_cost_loop_exit_finally_allows_nested_non_unwinding_try_except_in_try_body(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def final_break() -> int64:
                        global flag
                        while True:
                            try:
                                try:
                                    raise RuntimeError
                                except RuntimeError:
                                    flag = flag + 11
                                break
                            finally:
                                flag = flag + 31
                        return flag

                    def main() -> int64:
                        return final_break()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            function_ir = ir_function(ir, "final_break")
            self.assertIn('define i64 @"final_break"() personality', function_ir)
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

    def test_zero_cost_loop_exit_finally_allows_nested_non_unwinding_try_except_in_finally_body(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def final_break() -> int64:
                        global flag
                        while True:
                            try:
                                break
                            finally:
                                try:
                                    raise RuntimeError
                                except RuntimeError:
                                    flag = flag + 42
                        return flag

                    def main() -> int64:
                        return final_break()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            function_ir = ir_function(ir, "final_break")
            self.assertIn('define i64 @"final_break"() personality', function_ir)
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

    def test_zero_cost_loop_exit_finally_allows_nested_try_with_break(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def final_break() -> int64:
                        global flag
                        while True:
                            try:
                                try:
                                    break
                                except RuntimeError:
                                    flag = flag + 11
                            finally:
                                flag = flag + 40
                        return flag

                    def main() -> int64:
                        return final_break()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            function_ir = ir_function(ir, "final_break")
            self.assertIn('define i64 @"final_break"() personality', function_ir)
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

        self.assertEqual(result.returncode, 40)

    def test_zero_cost_continue_finally_allows_nested_non_unwinding_try_except_in_try_body(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    flag: int64 = 0

                    def final_continue() -> int64:
                        global flag
                        i: int64 = 0
                        while i < 1:
                            i = i + 1
                            try:
                                try:
                                    raise RuntimeError
                                except RuntimeError:
                                    flag = flag + 11
                                continue
                            finally:
                                flag = flag + 31
                        return flag

                    def main() -> int64:
                        return final_continue()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            function_ir = ir_function(ir, "final_continue")
            self.assertIn('define i64 @"final_continue"() personality', function_ir)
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

    def test_zero_cost_user_exception_with_default_constructor_argument(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64 = 41):
                            self.code = code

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

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertIn('invoke void @"MyError____init__', handled_ir)
            self.assertIn('%"e_addr" = alloca {i64}*', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_user_exception_with_overloaded_constructor_argument(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        @overload
                        def __init__(self):
                            self.code = 1

                        @overload
                        def __init__(self, code: int64):
                            self.code = code

                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            raise MyError(40)
                        except MyError as e:
                            result = e.code + 2
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertIn('invoke void @"MyError____init__', handled_ir)
            self.assertIn('%"e_addr" = alloca {i64}*', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_user_exception_with_overloaded_default_constructor(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        @overload
                        def __init__(self):
                            self.code = 41

                        @overload
                        def __init__(self, code: int64):
                            self.code = code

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

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertIn('invoke void @"MyError____init__', handled_ir)
            self.assertIn('%"e_addr" = alloca {i64}*', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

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

    def test_zero_cost_user_exception_with_keyword_constructor_argument(self):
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
                            raise MyError(code=41)
                        except MyError as e:
                            result = e.code + 1
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertIn('invoke void @"MyError____init__"', handled_ir)
            self.assertIn('%"e_addr" = alloca {i64}*', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_user_exception_with_static_keyword_unpack_constructor_argument(self):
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
                            raise MyError(**{"code": 41})
                        except MyError as e:
                            result = e.code + 1
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertIn('invoke void @"MyError____init__"', handled_ir)
            self.assertIn('%"e_addr" = alloca {i64}*', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_runtime_keyword_unpack_user_exception_constructor_uses_zero_cost(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    def make_kwargs() -> dict[str, int64]:
                        return {"code": 41}

                    def handled() -> int64:
                        result: int64 = 1
                        try:
                            raise MyError(**make_kwargs())
                        except MyError as e:
                            result = e.code + 1
                        return result

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('invoke i8* @"make_kwargs"', handled_ir)
            self.assertIn('invoke void @"MyError____init__"', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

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

    def test_zero_cost_user_exception_constructor_body_user_raise_is_caught_by_outer_try(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    class OtherError(Exception):
                        pass

                    class MyError(Exception):
                        def __init__(self):
                            raise OtherError

                    def handled() -> int64:
                        try:
                            raise MyError
                        except OtherError:
                            return 42
                        except MyError:
                            return 0
                        return 1

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            ctor_ir = ir_function(ir, "MyError____init__")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('define void @"MyError____init__"({i64}* %"self")', ctor_ir)
            self.assertIn('invoke void @"MyError____init__"', handled_ir)
            self.assertIn('unwind label %"payload_ctor_cleanup_landing"', handled_ir)
            self.assertIn('payload_ctor_cleanup_landing:', handled_ir)
            self.assertIn('call void @"cy_dealloc"', handled_ir)
            self.assertIn('invoke void @"cy_throw"', handled_ir)
            self.assertIn('zero_try_catch_0_OtherError:', handled_ir)
            self.assertIn('zero_try_catch_1_MyError:', handled_ir)
            self.assertIn('call void @"cy_throw"', ctor_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("__cy_exc_state", ctor_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 42)

    def test_zero_cost_user_exception_constructor_body_user_raise_cleans_initialized_field(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    class Tracked:
                        def __del__(self):
                            global marker
                            marker = marker + 1

                    class OtherError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    class MyError(Exception):
                        item: Tracked

                        def __init__(self):
                            self.item = Tracked()
                            raise OtherError(41)

                    def handled() -> int64:
                        try:
                            raise MyError
                        except OtherError as e:
                            return marker * 100 + e.code + 1
                        except MyError:
                            return 0
                        return 1

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            ctor_ir = ir_function(ir, "MyError____init__")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('define void @"MyError____init__"({{i64}}* %"self")', ctor_ir)
            self.assertIn('invoke void @"MyError____init__"', handled_ir)
            self.assertIn('payload_ctor_cleanup_landing:', handled_ir)
            self.assertIn('call void @"cy_dealloc"', handled_ir)
            self.assertIn('call void @"Tracked____del__"', ctor_ir)
            self.assertIn('call void @"cy_throw"', ctor_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("__cy_exc_state", ctor_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 142)

    def test_zero_cost_user_exception_constructor_body_user_raise_arg_unwind_cleans_initialized_field(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    class Tracked:
                        def __del__(self):
                            global marker
                            marker = marker + 1

                    def fail() -> int64:
                        raise ValueError("bad")
                        return 41

                    class OtherError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                    class MyError(Exception):
                        item: Tracked

                        def __init__(self):
                            self.item = Tracked()
                            raise OtherError(fail())

                    def handled() -> int64:
                        try:
                            raise MyError
                        except ValueError as e:
                            return marker * 100 + len(e.message)
                        except OtherError:
                            return 1
                        except MyError:
                            return 2
                        return 3

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            ctor_ir = ir_function(ir, "MyError____init__")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('define void @"MyError____init__"({{i64}}* %"self") personality', ctor_ir)
            self.assertIn('invoke void @"MyError____init__"', handled_ir)
            self.assertIn('payload_ctor_cleanup_landing:', handled_ir)
            self.assertIn('invoke i64 @"fail"()', ctor_ir)
            self.assertIn('function_cleanup_landing:', ctor_ir)
            self.assertIn('call void @"Tracked____del__"', ctor_ir)
            self.assertIn('resume {i8*, i32} %"function_cleanup_landing_lp"', ctor_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("__cy_exc_state", ctor_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 103)

    def test_zero_cost_catch_body_constructor_arg_reads_payload_before_constructor_throw_cleanup(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    marker: int64 = 0

                    class OldError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = code

                        def __del__(self):
                            global marker
                            marker = marker + 1
                            self.code = 0

                    def fail(code: int64) -> int64:
                        if code == 41:
                            raise RuntimeError("good")
                        raise RuntimeError("bad")
                        return code

                    class MyError(Exception):
                        code: int64

                        def __init__(self, code: int64):
                            self.code = fail(code)

                    def handled() -> int64:
                        try:
                            try:
                                raise OldError(41)
                            except OldError as e:
                                raise MyError(e.code)
                        except RuntimeError as err:
                            return marker * 100 + len(err.message)
                        except MyError:
                            return 0
                        return 0

                    def main() -> int64:
                        return handled()
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, root], compiled={}, opt_level=0)

            handled_ir = ir_function(ir, "handled")
            ctor_ir = ir_function(ir, "MyError____init__")
            self.assertIn('define i64 @"handled"() personality', handled_ir)
            self.assertIn('invoke void @"MyError____init__', handled_ir)
            self.assertIn('payload_ctor_cleanup_landing:', handled_ir)
            self.assertIn('call void @"OldError____del__"', handled_ir)
            self.assertIn('call void @"cy_dealloc"', handled_ir)
            self.assertIn('call void @"cy_end_catch"', handled_ir)
            self.assertIn('zero_try_catch_0_RuntimeError:', handled_ir)
            self.assertIn('call i64 @"fail"', ctor_ir)
            self.assertNotIn("__cy_exc_state", handled_ir)
            self.assertNotIn("call_exc_flag", handled_ir)
            llvm.parse_assembly(ir).verify()

            linked = link_support_into_module(ir)
            obj_path = os.path.join(tmpdir, "case.o")
            exe_path = os.path.join(tmpdir, "case")
            emit_object(linked, obj_path)
            link_exe(obj_path, exe_path)
            result = subprocess.run([exe_path], text=True, capture_output=True, timeout=10)

        self.assertEqual(result.returncode, 104)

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

    def test_try_catch_layout_unmatched_block_rethrows_current_exception(self):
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

        self.assertIn('call void @"cy_rethrow"', ir)
        self.assertIn("unreachable", ir)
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
