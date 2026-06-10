import unittest
import os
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
            self.assertIn('call void @"MyError____init__"', handled_ir)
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
            self.assertIn('call void @"MyError____init__"', handled_ir)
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
            self.assertIn('call void @"MyError____init__"', handled_ir)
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
