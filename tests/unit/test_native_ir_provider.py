import os
import unittest
from unittest import mock

from cyc.codegen.ir_backend_registry import PRODUCER_BACKEND_ENV, create_default_ir_backend_provider
from cyc.codegen.native_ir_provider import NativeIRProviderNotImplementedError


class NativeIRProviderTests(unittest.TestCase):
    def _create_native_provider(self):
        try:
            with mock.patch.dict(os.environ, {PRODUCER_BACKEND_ENV: "native"}):
                return create_default_ir_backend_provider()
        except Exception as exc:
            self.skipTest(f"native lljit producer provider is unavailable: {exc}")

    def test_minimal_native_provider_slice_builds_returning_main_ir(self):
        provider = self._create_native_provider()
        try:
            i64 = provider.int_type(64)
            fn_type = provider.function_type(i64, [])
            module = provider.module("native_provider_slice")
            function = provider.function(module, fn_type, "main")
            entry = provider.append_basic_block(function, "entry")
            builder = provider.builder_at(entry)

            provider.builder_return(builder, provider.constant(i64, 42))
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("define i64 @main()", ir)
        self.assertIn("ret i64 42", ir)

    def test_native_provider_type_and_global_slice_builds_constant_global(self):
        provider = self._create_native_provider()
        try:
            i64 = provider.int_type(64)
            provider.pointer_type(i64)
            provider.array_type(i64, 4)
            provider.literal_struct_type([i64, i64])
            module = provider.module("native_provider_globals")
            global_value = provider.global_variable(module, i64, "answer")

            provider.set_linkage(global_value, "internal")
            provider.set_global_constant(global_value, True)
            provider.set_initializer(global_value, provider.constant(i64, 42))
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn('@answer = internal constant i64 42', ir)

    def test_native_provider_function_metadata_and_global_lookup(self):
        provider = self._create_native_provider()
        try:
            i64 = provider.int_type(64)
            ptr = provider.pointer_type(i64)
            fn_type = provider.function_type(i64, [i64, ptr])
            module = provider.module("native_provider_metadata")
            function = provider.function(module, fn_type, "takes_args")
            global_value = provider.global_variable(module, i64, "answer")

            self.assertTrue(provider.is_backend_instance(i64, "IntType"))
            self.assertTrue(provider.is_backend_instance(ptr, "PointerType"))
            self.assertTrue(provider.is_backend_instance(fn_type, "FunctionType"))
            self.assertTrue(provider.is_backend_instance(function, "Function"))
            self.assertTrue(provider.is_backend_instance(global_value, "GlobalVariable"))
            self.assertEqual(len(provider.function_type_arg_types(fn_type)), 2)
            self.assertTrue(provider.is_backend_instance(provider.function_type_return_type(fn_type), "Type"))
            self.assertEqual(len(provider.function_args(function)), 2)
            self.assertEqual(len(provider.function_arg_types(function)), 2)
            self.assertTrue(provider.is_backend_instance(provider.function_return_type(function), "Type"))
            self.assertIsNotNone(provider.find_global(module, "answer"))
            self.assertIsNone(provider.find_global(module, "missing"))
            self.assertTrue(provider.is_backend_instance(provider.get_global(module, "takes_args"), "Value"))
        finally:
            provider.close()

    def test_native_provider_builder_arithmetic_and_bitwise_slice(self):
        provider = self._create_native_provider()
        try:
            i64 = provider.int_type(64)
            fn_type = provider.function_type(i64, [i64, i64])
            module = provider.module("native_provider_arithmetic")
            function = provider.function(module, fn_type, "mix")
            lhs, rhs = provider.function_args(function)
            entry = provider.append_basic_block(function, "entry")
            builder = provider.builder_at(entry)

            added = provider.builder_add(builder, lhs, rhs, name="added")
            subbed = provider.builder_sub(builder, added, rhs, name="subbed")
            multiplied = provider.builder_mul(builder, subbed, lhs, name="multiplied")
            masked = provider.builder_and_(builder, multiplied, rhs, name="masked")
            ored = provider.builder_or_(builder, masked, lhs, name="ored")
            xored = provider.builder_xor(builder, ored, rhs, name="xored")
            provider.builder_return(builder, xored)
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("%added = add i64", ir)
        self.assertIn("%subbed = sub i64", ir)
        self.assertIn("%multiplied = mul i64", ir)
        self.assertIn("%masked = and i64", ir)
        self.assertIn("%ored = or i64", ir)
        self.assertIn("%xored = xor i64", ir)

    def test_native_provider_integer_div_rem_shift_and_not_slice(self):
        provider = self._create_native_provider()
        try:
            i64 = provider.int_type(64)
            fn_type = provider.function_type(i64, [i64, i64])
            module = provider.module("native_provider_integer_ops")
            function = provider.function(module, fn_type, "integer_ops")
            lhs, rhs = provider.function_args(function)
            entry = provider.append_basic_block(function, "entry")
            builder = provider.builder_at(entry)

            signed_div = provider.builder_sdiv(builder, lhs, rhs, name="signed_div")
            unsigned_div = provider.builder_udiv(builder, lhs, rhs, name="unsigned_div")
            signed_rem = provider.builder_srem(builder, signed_div, rhs, name="signed_rem")
            unsigned_rem = provider.builder_urem(builder, unsigned_div, rhs, name="unsigned_rem")
            shifted_left = provider.builder_shl(builder, signed_rem, rhs, name="shifted_left")
            shifted_logical = provider.builder_lshr(builder, shifted_left, rhs, name="shifted_logical")
            shifted_arithmetic = provider.builder_ashr(builder, shifted_logical, rhs, name="shifted_arithmetic")
            inverted = provider.builder_not_(builder, shifted_arithmetic, name="inverted")
            result = provider.builder_xor(builder, inverted, unsigned_rem, name="result")
            provider.builder_return(builder, result)
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("%signed_div = sdiv i64 %0, %1", ir)
        self.assertIn("%unsigned_div = udiv i64 %0, %1", ir)
        self.assertIn("%signed_rem = srem i64 %signed_div, %1", ir)
        self.assertIn("%unsigned_rem = urem i64 %unsigned_div, %1", ir)
        self.assertIn("%shifted_left = shl i64 %signed_rem, %1", ir)
        self.assertIn("%shifted_logical = lshr i64 %shifted_left, %1", ir)
        self.assertIn("%shifted_arithmetic = ashr i64 %shifted_logical, %1", ir)
        self.assertIn("%inverted = xor i64 %shifted_arithmetic, -1", ir)
        self.assertIn("%result = xor i64 %inverted, %unsigned_rem", ir)

    def test_native_provider_branch_and_return_void_slice(self):
        provider = self._create_native_provider()
        try:
            void = provider.void_type()
            fn_type = provider.function_type(void, [])
            module = provider.module("native_provider_branch")
            function = provider.function(module, fn_type, "go")
            entry = provider.append_basic_block(function, "entry")
            done = provider.append_basic_block(function, "done")

            entry_builder = provider.builder_at(entry)
            provider.builder_branch(entry_builder, done)
            done_builder = provider.builder_at(done)
            provider.builder_return_void(done_builder)
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("br label %done", ir)
        self.assertIn("ret void", ir)

    def test_native_provider_block_introspection_and_positioning_slice(self):
        provider = self._create_native_provider()
        try:
            void = provider.void_type()
            fn_type = provider.function_type(void, [])
            module = provider.module("native_provider_blocks")
            function = provider.function(module, fn_type, "move_builder")
            entry = provider.append_basic_block(function, "entry")
            done = provider.append_basic_block(function, "done")
            builder = provider.builder_at(entry)

            self.assertEqual(provider.block_name(provider.builder_current_block(builder)), "entry")
            self.assertTrue(provider.is_backend_instance(provider.builder_current_function(builder), "Function"))
            self.assertEqual(provider.block_name(done), "done")
            self.assertFalse(provider.block_is_terminated(entry))
            provider.builder_branch(builder, done)
            self.assertTrue(provider.block_is_terminated(entry))

            provider.builder_position_at_end(builder, done)
            self.assertEqual(provider.block_name(provider.builder_current_block(builder)), "done")
            self.assertFalse(provider.block_is_terminated(done))
            provider.builder_return_void(builder)
            self.assertTrue(provider.block_is_terminated(done))
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("entry:", ir)
        self.assertIn("done:", ir)
        self.assertIn("br label %done", ir)
        self.assertIn("ret void", ir)

    def test_native_provider_conditional_branch_slice(self):
        provider = self._create_native_provider()
        try:
            i64 = provider.int_type(64)
            fn_type = provider.function_type(i64, [i64, i64])
            module = provider.module("native_provider_cbranch")
            function = provider.function(module, fn_type, "choose")
            lhs, rhs = provider.function_args(function)
            entry = provider.append_basic_block(function, "entry")
            then_block = provider.append_basic_block(function, "then")
            else_block = provider.append_basic_block(function, "else")
            merge = provider.append_basic_block(function, "merge")

            entry_builder = provider.builder_at(entry)
            condition = provider.builder_icmp_signed(entry_builder, "<", lhs, rhs, name="lt")
            provider.builder_conditional_branch(entry_builder, condition, then_block, else_block)

            then_builder = provider.builder_at(then_block)
            provider.builder_branch(then_builder, merge)
            else_builder = provider.builder_at(else_block)
            provider.builder_branch(else_builder, merge)

            merge_builder = provider.builder_at(merge)
            result = provider.builder_phi(merge_builder, i64, name="result")
            result.add_incoming(lhs, then_block)
            result.add_incoming(rhs, else_block)
            provider.builder_return(merge_builder, result)
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("%lt = icmp slt i64 %0, %1", ir)
        self.assertIn("br i1 %lt, label %then, label %else", ir)
        self.assertIn("%result = phi i64 [ %0, %then ], [ %1, %else ]", ir)
        self.assertIn("ret i64 %result", ir)

    def test_native_provider_switch_slice(self):
        provider = self._create_native_provider()
        try:
            i64 = provider.int_type(64)
            fn_type = provider.function_type(i64, [i64])
            module = provider.module("native_provider_switch")
            function = provider.function(module, fn_type, "dispatch")
            (selector,) = provider.function_args(function)
            entry = provider.append_basic_block(function, "entry")
            default = provider.append_basic_block(function, "default")
            case_one = provider.append_basic_block(function, "case_one")
            case_two = provider.append_basic_block(function, "case_two")

            entry_builder = provider.builder_at(entry)
            switch = provider.builder_switch(entry_builder, selector, default)
            switch.add_case(provider.constant(i64, 1), case_one)
            switch.add_case(provider.constant(i64, 2), case_two)
            default_builder = provider.builder_at(default)
            provider.builder_return(default_builder, provider.constant(i64, 0))
            case_one_builder = provider.builder_at(case_one)
            provider.builder_return(case_one_builder, provider.constant(i64, 10))
            case_two_builder = provider.builder_at(case_two)
            provider.builder_return(case_two_builder, provider.constant(i64, 20))
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("switch i64 %0, label %default [", ir)
        self.assertIn("i64 1, label %case_one", ir)
        self.assertIn("i64 2, label %case_two", ir)
        self.assertIn("ret i64 20", ir)

    def test_native_provider_float_arithmetic_compare_slice(self):
        provider = self._create_native_provider()
        try:
            double = provider.double_type()
            fn_type = provider.function_type(double, [double, double])
            module = provider.module("native_provider_float_arithmetic")
            function = provider.function(module, fn_type, "float_math")
            lhs, rhs = provider.function_args(function)
            entry = provider.append_basic_block(function, "entry")
            builder = provider.builder_at(entry)

            sum_value = provider.builder_fadd(builder, lhs, rhs, name="sum")
            diff = provider.builder_fsub(builder, sum_value, rhs, name="diff")
            product = provider.builder_fmul(builder, diff, lhs, name="product")
            quotient = provider.builder_fdiv(builder, product, rhs, name="quotient")
            provider.builder_fcmp_ordered(builder, ">", quotient, lhs, name="gt")
            biased = provider.builder_fadd(builder, quotient, provider.constant(double, 1.5), name="biased")
            provider.builder_return(builder, biased)
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("%sum = fadd double %0, %1", ir)
        self.assertIn("%diff = fsub double %sum, %1", ir)
        self.assertIn("%product = fmul double %diff, %0", ir)
        self.assertIn("%quotient = fdiv double %product, %1", ir)
        self.assertIn("%gt = fcmp ogt double %quotient, %0", ir)
        self.assertIn("%biased = fadd double %quotient, 1.500000e+00", ir)
        self.assertIn("ret double %biased", ir)

    def test_native_provider_float_conversion_slice(self):
        provider = self._create_native_provider()
        try:
            i64 = provider.int_type(64)
            float_ty = provider.float_type()
            double = provider.double_type()
            fn_type = provider.function_type(double, [i64])
            module = provider.module("native_provider_float_conversion")
            function = provider.function(module, fn_type, "convert_number")
            (value,) = provider.function_args(function)
            entry = provider.append_basic_block(function, "entry")
            builder = provider.builder_at(entry)

            signed = provider.builder_sitofp(builder, value, double, name="signed")
            unsigned = provider.builder_uitofp(builder, value, double, name="unsigned")
            total = provider.builder_fadd(builder, signed, unsigned, name="total")
            narrowed = provider.builder_fptrunc(builder, total, float_ty, name="narrowed")
            widened = provider.builder_fpext(builder, narrowed, double, name="widened")
            provider.builder_return(builder, widened)
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("%signed = sitofp i64 %0 to double", ir)
        self.assertIn("%unsigned = uitofp i64 %0 to double", ir)
        self.assertIn("%total = fadd double %signed, %unsigned", ir)
        self.assertIn("%narrowed = fptrunc double %total to float", ir)
        self.assertIn("%widened = fpext float %narrowed to double", ir)
        self.assertIn("ret double %widened", ir)

    def test_native_provider_invoke_cleanup_landingpad_resume_slice(self):
        provider = self._create_native_provider()
        try:
            void = provider.void_type()
            i8 = provider.int_type(8)
            i32 = provider.int_type(32)
            i8_ptr = provider.pointer_type(i8)
            landingpad_type = provider.literal_struct_type([i8_ptr, i32])
            i64 = provider.int_type(64)
            personality_type = provider.function_type(i32, [i32, i32, i64, i8_ptr, i8_ptr])
            callee_type = provider.function_type(void, [])
            fn_type = provider.function_type(void, [])
            module = provider.module("native_provider_eh_cleanup")
            personality = provider.function(module, personality_type, "__cy_personality_v0")
            callee = provider.function(module, callee_type, "may_throw")
            function = provider.function(module, fn_type, "with_cleanup")
            provider.function_set_personality(function, personality)
            entry = provider.append_basic_block(function, "entry")
            normal = provider.append_basic_block(function, "normal")
            unwind = provider.append_basic_block(function, "unwind")

            entry_builder = provider.builder_at(entry)
            provider.builder_invoke(entry_builder, callee, [], normal, unwind)
            normal_builder = provider.builder_at(normal)
            provider.builder_return_void(normal_builder)
            unwind_builder = provider.builder_at(unwind)
            landingpad = provider.builder_landingpad(unwind_builder, landingpad_type, name="lp", cleanup=True)
            provider.builder_resume(unwind_builder, landingpad)
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("invoke void @may_throw()", ir)
        self.assertIn("to label %normal unwind label %unwind", ir)
        self.assertIn("%lp = landingpad { ptr, i32 }", ir)
        self.assertIn("cleanup", ir)
        self.assertIn("resume { ptr, i32 } %lp", ir)

    def test_native_provider_landingpad_catch_all_clause_slice(self):
        provider = self._create_native_provider()
        try:
            void = provider.void_type()
            i8 = provider.int_type(8)
            i32 = provider.int_type(32)
            i64 = provider.int_type(64)
            i8_ptr = provider.pointer_type(i8)
            landingpad_type = provider.literal_struct_type([i8_ptr, i32])
            personality_type = provider.function_type(i32, [i32, i32, i64, i8_ptr, i8_ptr])
            callee_type = provider.function_type(void, [])
            fn_type = provider.function_type(void, [])
            module = provider.module("native_provider_eh_catch_all")
            personality = provider.function(module, personality_type, "__cy_personality_v0")
            callee = provider.function(module, callee_type, "may_throw")
            function = provider.function(module, fn_type, "with_catch")
            provider.function_set_personality(function, personality)
            entry = provider.append_basic_block(function, "entry")
            normal = provider.append_basic_block(function, "normal")
            unwind = provider.append_basic_block(function, "unwind")

            entry_builder = provider.builder_at(entry)
            provider.builder_invoke(entry_builder, callee, [], normal, unwind)
            normal_builder = provider.builder_at(normal)
            provider.builder_return_void(normal_builder)
            unwind_builder = provider.builder_at(unwind)
            landingpad = provider.builder_landingpad(unwind_builder, landingpad_type, name="lp")
            landingpad.add_clause(provider.catch_clause(provider.constant(i8_ptr, None)))
            provider.builder_return_void(unwind_builder)
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("%lp = landingpad { ptr, i32 }", ir)
        self.assertIn("catch ptr null", ir)
        self.assertIn('define void @with_catch() personality ptr @__cy_personality_v0', ir)

    def test_native_provider_alloca_load_store_slice(self):
        provider = self._create_native_provider()
        try:
            i64 = provider.int_type(64)
            fn_type = provider.function_type(i64, [])
            module = provider.module("native_provider_memory")
            function = provider.function(module, fn_type, "memory")
            entry = provider.append_basic_block(function, "entry")
            builder = provider.builder_at(entry)

            slot = provider.builder_alloca(builder, i64, name="slot")
            provider.builder_store(builder, provider.constant(i64, 42), slot)
            loaded = provider.builder_load(builder, slot, name="loaded")
            provider.builder_return(builder, loaded)
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("%slot = alloca i64", ir)
        self.assertIn("store i64 42, ptr %slot", ir)
        self.assertIn("%loaded = load i64, ptr %slot", ir)
        self.assertIn("ret i64 %loaded", ir)

    def test_native_provider_bitcast_and_gep_slice(self):
        provider = self._create_native_provider()
        try:
            i64 = provider.int_type(64)
            i8 = provider.int_type(8)
            i32 = provider.int_type(32)
            i8_ptr = provider.pointer_type(i8)
            i64_array = provider.array_type(i64, 2)
            fn_type = provider.function_type(i64, [])
            module = provider.module("native_provider_pointer_ops")
            function = provider.function(module, fn_type, "pointer_ops")
            entry = provider.append_basic_block(function, "entry")
            builder = provider.builder_at(entry)

            array_slot = provider.builder_alloca(builder, i64_array, name="array_slot")
            array_bytes = provider.builder_bitcast(builder, array_slot, i8_ptr, name="array_bytes")
            self.assertTrue(provider.is_backend_instance(array_bytes, "Value"))
            zero = provider.constant(i32, 0)
            one = provider.constant(i32, 1)
            elem = provider.builder_gep(builder, array_slot, [zero, one], name="elem")
            provider.builder_store(builder, provider.constant(i64, 42), elem)
            loaded = provider.builder_load(builder, elem, name="loaded")
            provider.builder_return(builder, loaded)
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("%array_slot = alloca [2 x i64]", ir)
        self.assertIn("%elem = getelementptr [2 x i64], ptr %array_slot, i32 0, i32 1", ir)
        self.assertIn("store i64 42, ptr %elem", ir)
        self.assertIn("%loaded = load i64, ptr %elem", ir)

    def test_native_provider_integer_comparison_and_cast_slice(self):
        provider = self._create_native_provider()
        try:
            i1 = provider.int_type(1)
            i8 = provider.int_type(8)
            i32 = provider.int_type(32)
            i64 = provider.int_type(64)
            fn_type = provider.function_type(i64, [i64, i64])
            module = provider.module("native_provider_cmp_cast")
            function = provider.function(module, fn_type, "cmp_cast")
            lhs, rhs = provider.function_args(function)
            entry = provider.append_basic_block(function, "entry")
            builder = provider.builder_at(entry)

            signed_lt = provider.builder_icmp_signed(builder, "<", lhs, rhs, name="signed_lt")
            unsigned_ge = provider.builder_icmp_unsigned(builder, ">=", lhs, rhs, name="unsigned_ge")
            signed_i64 = provider.builder_zext(builder, signed_lt, i64, name="signed_i64")
            unsigned_i64 = provider.builder_zext(builder, unsigned_ge, i64, name="unsigned_i64")
            combined = provider.builder_add(builder, signed_i64, unsigned_i64, name="combined")
            narrowed = provider.builder_trunc(builder, combined, i8, name="narrowed")
            widened = provider.builder_sext(builder, narrowed, i32, name="widened")
            result = provider.builder_zext(builder, widened, i64, name="result")
            self.assertTrue(provider.is_backend_instance(i1, "IntType"))
            provider.builder_return(builder, result)
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("%signed_lt = icmp slt i64", ir)
        self.assertIn("%unsigned_ge = icmp uge i64", ir)
        self.assertIn("%signed_i64 = zext i1 %signed_lt to i64", ir)
        self.assertIn("%narrowed = trunc i64 %combined to i8", ir)
        self.assertIn("%widened = sext i8 %narrowed to i32", ir)

    def test_native_provider_pointer_integer_cast_slice(self):
        provider = self._create_native_provider()
        try:
            i64 = provider.int_type(64)
            i8 = provider.int_type(8)
            i8_ptr = provider.pointer_type(i8)
            fn_type = provider.function_type(i64, [])
            module = provider.module("native_provider_ptr_cast")
            function = provider.function(module, fn_type, "ptr_cast")
            entry = provider.append_basic_block(function, "entry")
            builder = provider.builder_at(entry)

            slot = provider.builder_alloca(builder, i64, name="slot")
            provider.builder_store(builder, provider.constant(i64, 0), slot)
            loaded = provider.builder_load(builder, slot, name="loaded")
            ptr = provider.builder_inttoptr(builder, loaded, i8_ptr, name="ptr")
            addr = provider.builder_ptrtoint(builder, ptr, i64, name="addr")
            provider.builder_return(builder, addr)
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("%ptr = inttoptr i64 %loaded to ptr", ir)
        self.assertIn("%addr = ptrtoint ptr %ptr to i64", ir)

    def test_native_provider_select_slice(self):
        provider = self._create_native_provider()
        try:
            i64 = provider.int_type(64)
            fn_type = provider.function_type(i64, [i64, i64])
            module = provider.module("native_provider_select")
            function = provider.function(module, fn_type, "choose")
            lhs, rhs = provider.function_args(function)
            entry = provider.append_basic_block(function, "entry")
            builder = provider.builder_at(entry)

            condition = provider.builder_icmp_signed(builder, "<", lhs, rhs, name="lt")
            choice = provider.builder_select(builder, condition, lhs, rhs, name="choice")
            provider.builder_return(builder, choice)
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("%lt = icmp slt i64", ir)
        self.assertIn("%choice = select i1 %lt, i64", ir)

    def test_native_provider_phi_slice_supports_add_incoming(self):
        provider = self._create_native_provider()
        try:
            i64 = provider.int_type(64)
            fn_type = provider.function_type(i64, [])
            module = provider.module("native_provider_phi")
            function = provider.function(module, fn_type, "join")
            entry = provider.append_basic_block(function, "entry")
            left = provider.append_basic_block(function, "left")
            right = provider.append_basic_block(function, "right")
            merge = provider.append_basic_block(function, "merge")

            entry_builder = provider.builder_at(entry)
            provider.builder_branch(entry_builder, left)
            left_builder = provider.builder_at(left)
            provider.builder_branch(left_builder, merge)
            right_builder = provider.builder_at(right)
            provider.builder_branch(right_builder, merge)
            merge_builder = provider.builder_at(merge)
            result = provider.builder_phi(merge_builder, i64, name="result")
            result.add_incoming(provider.constant(i64, 1), left)
            result.add_incoming(provider.constant(i64, 2), right)
            provider.builder_return(merge_builder, result)
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("%result = phi i64 [ 1, %left ], [ 2, %right ]", ir)
        self.assertIn("ret i64 %result", ir)

    def test_native_provider_call_slice(self):
        provider = self._create_native_provider()
        try:
            i64 = provider.int_type(64)
            callee_type = provider.function_type(i64, [i64, i64])
            caller_type = provider.function_type(i64, [])
            module = provider.module("native_provider_call")
            callee = provider.function(module, callee_type, "add_two")
            lhs, rhs = provider.function_args(callee)
            callee_entry = provider.append_basic_block(callee, "entry")
            callee_builder = provider.builder_at(callee_entry)
            provider.builder_return(callee_builder, provider.builder_add(callee_builder, lhs, rhs, name="sum"))

            caller = provider.function(module, caller_type, "caller")
            caller_entry = provider.append_basic_block(caller, "entry")
            caller_builder = provider.builder_at(caller_entry)
            result = provider.builder_call(
                caller_builder,
                callee,
                [provider.constant(i64, 40), provider.constant(i64, 2)],
                name="result",
            )
            provider.builder_return(caller_builder, result)
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("define i64 @add_two(i64 %0, i64 %1)", ir)
        self.assertIn("%result = call i64 @add_two(i64 40, i64 2)", ir)
        self.assertIn("ret i64 %result", ir)

    def test_native_provider_call_through_function_pointer_slice(self):
        provider = self._create_native_provider()
        try:
            i64 = provider.int_type(64)
            callee_type = provider.function_type(i64, [i64])
            callee_ptr_type = provider.pointer_type(callee_type)
            caller_type = provider.function_type(i64, [])
            module = provider.module("native_provider_fn_ptr_call")
            callee = provider.function(module, callee_type, "identity")
            (arg,) = provider.function_args(callee)
            callee_entry = provider.append_basic_block(callee, "entry")
            callee_builder = provider.builder_at(callee_entry)
            provider.builder_return(callee_builder, arg)

            caller = provider.function(module, caller_type, "caller")
            caller_entry = provider.append_basic_block(caller, "entry")
            caller_builder = provider.builder_at(caller_entry)
            fn_ptr = provider.builder_bitcast(caller_builder, callee, callee_ptr_type, name="fn_ptr")
            result = provider.builder_call(caller_builder, fn_ptr, [provider.constant(i64, 42)], name="result")
            provider.builder_return(caller_builder, result)
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("%result = call i64 @identity(i64 42)", ir)

    def test_native_provider_aggregate_extract_insert_slice(self):
        provider = self._create_native_provider()
        try:
            i64 = provider.int_type(64)
            pair_type = provider.literal_struct_type([i64, i64])
            fn_type = provider.function_type(i64, [pair_type])
            module = provider.module("native_provider_aggregate")
            function = provider.function(module, fn_type, "touch_pair")
            (pair,) = provider.function_args(function)
            entry = provider.append_basic_block(function, "entry")
            builder = provider.builder_at(entry)

            first = provider.builder_extract_value(builder, pair, 0, name="first")
            updated = provider.builder_insert_value(builder, pair, provider.constant(i64, 42), 1, name="updated")
            second = provider.builder_extract_value(builder, updated, 1, name="second")
            result = provider.builder_add(builder, first, second, name="result")
            provider.builder_return(builder, result)
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("define i64 @touch_pair({ i64, i64 } %0)", ir)
        self.assertIn("%first = extractvalue { i64, i64 } %0, 0", ir)
        self.assertIn("%updated = insertvalue { i64, i64 } %0, i64 42, 1", ir)
        self.assertIn("%second = extractvalue { i64, i64 } %updated, 1", ir)
        self.assertIn("%result = add i64 %first, %second", ir)

    def test_native_provider_constant_expression_slice(self):
        provider = self._create_native_provider()
        try:
            i8 = provider.int_type(8)
            i32 = provider.int_type(32)
            i64 = provider.int_type(64)
            i8_ptr = provider.pointer_type(i8)
            i64_ptr = provider.pointer_type(i64)
            array_type = provider.array_type(i64, 2)
            void_type = provider.void_type()
            callback_type = provider.function_type(void_type, [])
            module = provider.module("native_provider_constant_expr")

            data = provider.global_variable(module, array_type, "data")
            provider.set_global_constant(data, True)
            second_ptr = provider.global_variable(module, i64_ptr, "second_ptr")
            callback = provider.function(module, callback_type, "callback")
            callback_erased = provider.global_variable(module, i8_ptr, "callback_erased")

            zero = provider.constant(i32, 0)
            one = provider.constant(i32, 1)
            second = provider.gep_value(data, [zero, one])
            callback_as_i8 = provider.bitcast_value(callback, i8_ptr)
            provider.set_initializer(second_ptr, second)
            provider.set_initializer(callback_erased, callback_as_i8)
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn("@second_ptr = global ptr getelementptr", ir)
        self.assertIn("[2 x i64], ptr @data, i32 0, i32 1", ir)
        self.assertIn("@callback_erased = global ptr @callback", ir)

    def test_native_provider_structured_constant_slice(self):
        provider = self._create_native_provider()
        try:
            i8 = provider.int_type(8)
            i64 = provider.int_type(64)
            bytes_type = provider.array_type(i8, 3)
            i64_array_type = provider.array_type(i64, 2)
            pair_type = provider.literal_struct_type([i64, i64_array_type])
            module = provider.module("native_provider_structured_constants")

            bytes_global = provider.global_variable(module, bytes_type, "bytes")
            array_global = provider.global_variable(module, i64_array_type, "numbers")
            pair_global = provider.global_variable(module, pair_type, "pair")

            array_constant = provider.constant(
                i64_array_type,
                [provider.constant(i64, 40), provider.constant(i64, 2)],
            )
            pair_constant = provider.constant(
                pair_type,
                [provider.constant(i64, 7), array_constant],
            )
            provider.set_initializer(bytes_global, provider.constant(bytes_type, bytearray(b"cy!")))
            provider.set_initializer(array_global, array_constant)
            provider.set_initializer(pair_global, pair_constant)
            ir = provider.module_ir(module)
        finally:
            provider.close()

        self.assertIn('@bytes = global [3 x i8] c"cy!"', ir)
        self.assertIn("@numbers = global [2 x i64] [i64 40, i64 2]", ir)
        self.assertIn("@pair = global { i64, [2 x i64] } { i64 7, [2 x i64] [i64 40, i64 2] }", ir)

    def test_unsupported_native_provider_constants_remain_specific(self):
        provider = self._create_native_provider()
        try:
            with self.assertRaisesRegex(NativeIRProviderNotImplementedError, "integer, floating, null, bytes, and aggregate"):
                provider.constant(provider.int_type(64), object())
        finally:
            provider.close()


if __name__ == "__main__":
    unittest.main()
