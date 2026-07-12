import unittest
from functools import partial

from cyc.hir.modules import ModuleLoadError
from cyc.support import jit_execute, link_support_into_module
from tests.integration.lljit_execution_helpers import run_linked_main
from tests.integration.ref_model_helpers import compile_source as _compile_source
from tests.integration.ref_model_helpers import ir_block
from tests.unit.codegen_ir_helpers import create_test_ir_backend_provider


# Step 1: 生命周期场景通过 JIT 验证行为，并保留 typed-pointer IR 的精细 cleanup 断言。
# Step 2: 仅为本文件固定 test-only provider；native producer 由独立 suites 覆盖。
compile_source = partial(
    _compile_source,
    ir_backend_provider=create_test_ir_backend_provider(),
)


def execute_linked_main(ir: str) -> int:
    return run_linked_main(ir, module_name="heap_lifecycle_main")


class HeapLifecycleIntegrationTests(unittest.TestCase):
    def test_new_array_size_accepts_const_name(self):
        module, ir = compile_source("""
            SIZE: const[int64] = 2

            def main() -> int64:
                values: ref[array[int64, SIZE]] = new array[int64, SIZE]()
                values()[0] = 4
                values()[1] = 8
                total = len(values()) + values()[0] + values()[1]
                del values
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "new_array_const_size"), 14)

    def test_new_allocates_class_ref_and_del_releases_it(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    pass

                def get(self) -> int64:
                    return self.value

            def main() -> int64:
                p: ref[Box] = new Box(7)
                result = p.get() + p.value
                del p
                return result
        """)

        self.assertIn('@"cy_alloc"', ir)
        self.assertIn('invoke void @"Box____init__"', ir)
        self.assertIn('call void @"Box____del__"', ir)
        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('invoke i64 @"Box__get"', main_ir)
        self.assertIn('call void @"cy_dealloc"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "new_del"), 14)

    def test_placement_new_constructs_existing_ref_without_allocating(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

            def main() -> int64:
                p: ref[Box] = new Box(1)
                q: ref[Box] = new (p) Box(7)
                result = p.value + q.value
                del p
                return result
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertEqual(main_ir.count('call i8* @"cy_alloc"'), 1)
        self.assertEqual(main_ir.count('invoke void @"Box____init__"'), 2)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "placement_new_reuses_ref"), 14)

    def test_placement_new_accepts_class_value_lvalue_target(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

            def main() -> int64:
                value = Box(1)
                p: ref[Box] = new (value) Box(9)
                return value.value + p.value
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertNotIn('call i8* @"cy_alloc"', main_ir)
        self.assertEqual(main_ir.count('invoke void @"Box____init__"'), 2)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "placement_new_class_lvalue"), 18)

    def test_placement_new_requires_addressable_target(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Box:
                    def __init__(self, value: int64 = 1):
                        self.value = value

                def main() -> int64:
                    p = new (Box()) Box()
                    return 0
            """)

    def test_placement_new_rejects_readonly_class_value_target(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Box:
                    def __init__(self, value: int64 = 1):
                        self.value = value

                def main() -> int64:
                    value = Box(1)
                    locked: cref[Box] = value
                    p = new (locked) Box(2)
                    return 0
            """)

    def test_placement_new_requires_matching_class_type(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Box:
                    def __init__(self):
                        pass

                class Other:
                    def __init__(self):
                        pass

                def main() -> int64:
                    p: ref[Box] = new Box()
                    q = new (p) Other()
                    del p
                    return 0
            """)

    def test_placement_new_constructor_exception_is_exceptable_without_extra_dealloc(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    if value == 2:
                        raise ValueError("bad")
                    self.value = value

            def main() -> int64:
                p: ref[Box] = new Box(1)
                try:
                    q: ref[Box] = new (p) Box(2)
                    return 100
                except ValueError as e:
                    result = 0
                    if e.message == "bad":
                        result = p.value + 3
                    del p
                    return result
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertEqual(main_ir.count('call i8* @"cy_alloc"'), 1)
        self.assertIn('invoke void @"Box____init__"', main_ir)
        self.assertIn('unwind label %"zero_try_landing"', main_ir)
        self.assertEqual(execute_linked_main(ir), 4)

    def test_class_value_placement_new_constructor_exception_is_exceptable_without_extra_dealloc(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    if value == 2:
                        raise ValueError("bad")
                    self.value = value

            def main() -> int64:
                value = Box(1)
                try:
                    p: ref[Box] = new (value) Box(2)
                    return 100
                except ValueError as e:
                    if e.message == "bad":
                        return value.value + 5
                    return 0
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertNotIn('call i8* @"cy_alloc"', main_ir)
        self.assertIn('invoke void @"Box____init__"', main_ir)
        self.assertIn('unwind label %"zero_try_landing"', main_ir)
        self.assertEqual(execute_linked_main(ir), 6)

    def test_array_placement_new_reinitializes_existing_ref_without_allocating(self):
        module, ir = compile_source("""
            def main() -> int64:
                p: ref[array[int64, 3]] = new array[int64, 3]([1, 2, 3])
                q: ref[array[int64, 3]] = new (p) array[int64, 3]([4, 5, 6])
                result = p()[0] + q()[1] + p()[2]
                del p
                return result
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertEqual(main_ir.count('call i8* @"cy_alloc"'), 1)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_placement_new_reuses_ref"), 15)

    def test_array_placement_new_accepts_array_value_lvalue_target(self):
        module, ir = compile_source("""
            def main() -> int64:
                values = array[int64, 3]([1, 2, 3])
                new (values) array[int64, 3]([4, 5, 6])
                return values[0] + values[1] + values[2]
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertNotIn('call i8* @"cy_alloc"', main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_placement_new_array_lvalue"), 15)

    def test_array_placement_new_default_constructs_class_elements(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64 = 9):
                    self.value = value

            def main() -> int64:
                p: ref[array[Box, 2]] = new array[Box, 2]([Box(1), Box(2)])
                q: ref[array[Box, 2]] = new (p) array[Box, 2]()
                result = p()[0].value + q()[1].value
                del p
                return result
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertEqual(main_ir.count('call i8* @"cy_alloc"'), 1)
        self.assertGreaterEqual(main_ir.count('invoke void @"Box____init__"'), 4)
        self.assertEqual(execute_linked_main(ir), 18)

    def test_array_value_placement_new_default_constructs_class_elements(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64 = 9):
                    self.value = value

            def main() -> int64:
                values = array[Box, 2]([Box(1), Box(2)])
                new (values) array[Box, 2]()
                return values[0].value + values[1].value
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertNotIn('call i8* @"cy_alloc"', main_ir)
        self.assertGreaterEqual(main_ir.count('invoke void @"Box____init__"'), 4)
        self.assertEqual(execute_linked_main(ir), 18)

    def test_array_placement_new_requires_matching_array_type(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    p: ref[array[int64, 2]] = new array[int64, 2]()
                    q = new (p) array[int64, 3]()
                    del p
                    return 0
            """)

    def test_array_placement_new_requires_addressable_target(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    p = new (array[int64, 3]()) array[int64, 3]()
                    return 0
            """)

    def test_array_placement_new_rejects_readonly_array_value_target(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values = array[int64, 3]([1, 2, 3])
                    locked: cref[array[int64, 3]] = values
                    p = new (locked) array[int64, 3]([4, 5, 6])
                    return 0
            """)

    def test_array_placement_new_constructor_exception_does_not_deallocate_storage(self):
        module, ir = compile_source("""
            should_raise: bool = False

            class Box:
                def __init__(self):
                    global should_raise
                    if should_raise:
                        raise ValueError("bad")

            def main() -> int64:
                p: ref[array[Box, 1]] = new array[Box, 1]()
                should_raise = True
                try:
                    q: ref[array[Box, 1]] = new (p) array[Box, 1]()
                    return 100
                except ValueError:
                    del p
                    return 7
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertEqual(main_ir.count('call i8* @"cy_alloc"'), 1)
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"Box____init__"', main_ir)
        self.assertIn('unwind label %"array_ctor_cleanup_landing"', main_ir)
        self.assertIn('array_ctor_cleanup_landing:', main_ir)
        self.assertIn('invoke void @"cy_throw"', main_ir)
        placement_cleanup = main_ir[
            main_ir.index('array_ctor_cleanup_landing_1:'):main_ir.index('invoke_normal_1:')
        ]
        self.assertNotIn("new_array_ctor_failed_ptr", placement_cleanup)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main(ir), 7)

    def test_del_name_clears_ref_slot_after_deallocation(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    pass

                def __del__(self):
                    pass

            def main() -> int64:
                p: ref[Box] = new Box()
                del p
                return 0
        """)

        self.assertIn('call void @"cy_dealloc"', ir)
        self.assertRegex(ir, r'store \{i64\}\* null, \{i64\}\*\* %"p_addr"')
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "del_clears_ref"), 0)

    def test_del_attribute_ref_releases_without_clearing_source_slot(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Box:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Holder:
                def __init__(self):
                    self.ptr = new Box()

            def main() -> int64:
                holder = Holder()
                del holder.ptr
                return destroyed
        """)

        self.assertIn('call void @"Box____del__"', ir)
        self.assertIn('call void @"cy_dealloc"', ir)
        self.assertNotRegex(ir, r'store \{i64\}\* null, \{i64\}\*\* %".*ptr')
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "del_attr_ref"), 1)

    def test_repeated_del_of_same_ref_name_is_compile_time_error(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Box:
                    def __init__(self):
                        pass

                def main() -> int64:
                    p: ref[Box] = new Box()
                    del p
                    del p
                    return 0
            """)

    def test_del_ref_name_can_be_reassigned_before_second_del(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    pass

            def main() -> int64:
                p: ref[Box] = new Box()
                del p
                p = new Box()
                del p
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "del_reassign"), 0)

    def test_del_after_all_if_branches_deleted_ref_is_compile_time_error(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Box:
                    def __init__(self):
                        pass

                def main() -> int64:
                    p: ref[Box] = new Box()
                    if True:
                        del p
                    else:
                        del p
                    del p
                    return 0
            """)

    def test_del_after_one_if_branch_deleted_ref_is_not_definitely_deleted(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    pass

            def run(cond: bool) -> int64:
                p: ref[Box] = new Box()
                if cond:
                    del p
                del p
                return 7

            def main() -> int64:
                return run(False)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "del_one_if_branch"), 7)

    def test_del_inside_while_body_does_not_propagate_to_after_loop(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    pass

            def main() -> int64:
                p: ref[Box] = new Box()
                i = 0
                while i < 0:
                    del p
                    i = i + 1
                del p
                return 11
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "del_while_body_not_propagated"), 11)

    def test_del_inside_for_body_does_not_propagate_to_after_loop(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    pass

            def main() -> int64:
                p: ref[Box] = new Box()
                for i in []:
                    del p
                del p
                return 13
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "del_for_body_not_propagated"), 13)

    def test_del_array_name_clears_slot_and_repeated_del_errors(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: ref[array[int64, 2]] = new array[int64, 2]([3, 4])
                del values
                return 17
        """)

        self.assertRegex(ir, r'store \[2 x i64\]\* null, \[2 x i64\]\*\* %"values_addr"')
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "del_array_clears_ref"), 17)

        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: ref[array[int64, 2]] = new array[int64, 2]()
                    del values
                    del values
                    return 0
            """)

    def test_try_body_deleted_ref_is_definitely_deleted_in_except_handler(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Box:
                    def __init__(self):
                        pass

                def main() -> int64:
                    p: ref[Box] = new Box()
                    try:
                        del p
                        raise RuntimeError("boom")
                    except RuntimeError:
                        del p
                    return 0
            """)

    def test_del_requires_ref_target(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value = 1
                    del value
                    return 0
            """)

    def test_new_array_allocates_zero_initialized_array_ref(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: ref[array[int64, 3]] = new array[int64, 3]()
                values()[0] = 4
                values()[2] = 9
                return values()[0] + values()[1] + values()[2]
        """)

        self.assertIn('@"cy_alloc"', ir)
        self.assertIn('store [3 x i64] zeroinitializer', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "new_array_zero"), 13)

    def test_new_array_accepts_initializer_list(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: ref[array[int64, 3]] = new array[int64, 3]([2, 5, 9])
                values()[1] = values()[1] + 1
                return values()[0] + values()[1] + values()[2]
        """)

        self.assertIn('store [3 x i64] zeroinitializer', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "new_array_init"), 17)

    def test_new_array_initializer_can_infer_ellipsis_size(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: ref[array[int64, 3]] = new array[int64, ...]([4, 5, 6])
                return values()[0] + values()[1] + values()[2]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "new_array_infer_size"), 15)

    def test_new_array_initializer_uses_variant_storage_element_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: ref[array[int64 | float64, 2]] = new array[int64 | float64, 2]([1, 2.5])
                total = 0
                if isinstance(values()[0], int64):
                    total = total + values()[0]
                if isinstance(values()[1], float64):
                    total = total + 41
                del values
                return total
        """)

        self.assertIn("variant_tag", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "new_array_variant_initializer"), 42)

    def test_cref_array_deref_subscript_isinstance_narrows_variant_element(self):
        module, ir = compile_source("""
            def read(values: cref[array[variant[int64, float64], 2]]) -> int64:
                total = 0
                if isinstance(values()[0], int64):
                    total = total + values()[0]
                if isinstance(values()[1], float64):
                    total = total + 41
                return total

            def main() -> int64:
                values: array[int64 | float64, 2] = array[int64 | float64, 2]([1, 2.5])
                return read(values)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cref_array_deref_subscript_variant_narrow"), 42)

    def test_placement_new_array_initializer_uses_variant_storage_element_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[int64 | float64, 2] = array[int64 | float64, 2]([0, 0])
                new (values) array[int64 | float64, 2]([1, 2.5])
                total = 0
                if isinstance(values[0], int64):
                    total = total + values[0]
                if isinstance(values[1], float64):
                    total = total + 41
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "placement_new_array_variant_initializer"), 42)

    def test_del_releases_array_ref_and_clears_name_slot(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: ref[array[int64, 2]] = new array[int64, 2]()
                values()[0] = 4
                del values
                return 0
        """)

        self.assertIn('call void @"cy_dealloc"', ir)
        self.assertIn('store [2 x i64]* null, [2 x i64]** %"values_addr"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "del_array"), 0)

    def test_new_array_of_class_default_constructs_and_del_destructs_elements(self):
        module, ir = compile_source("""
            class Counter:
                def __init__(self, value: int64 = 3):
                    self.value = value

                def __del__(self):
                    self.value = 99

            def main() -> int64:
                values: ref[array[Counter, 2]] = new array[Counter, 2]()
                total = values()[0].value + values()[1].value
                del values
                return total
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertEqual(main_ir.count('invoke void @"Counter____init__"'), 2)
        del_ir = main_ir[main_ir.index('null_del_array_ok:'):main_ir.index('null_del_array_trap:')]
        self.assertEqual(del_ir.count('call void @"Counter____del__"'), 2)
        self.assertLess(del_ir.index('call void @"Counter____del__"'), del_ir.index('call void @"cy_dealloc"'))
        self.assertLess(
            del_ir.index('i32 0, i32 1'),
            del_ir.index('i32 0, i32 0', del_ir.index('i32 0, i32 1')),
        )
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_array_lifetime"), 6)

    def test_new_array_default_constructor_exception_cleans_constructed_prefix(self):
        module, ir = compile_source("""
            constructed: int64 = 0
            destructed: int64 = 0

            class Counter:
                def __init__(self):
                    global constructed
                    constructed = constructed + 1
                    if constructed == 2:
                        raise ValueError("bad")

                def __del__(self):
                    global destructed
                    destructed = destructed + 1

            def main() -> int64:
                try:
                    values: ref[array[Counter, 3]] = new array[Counter, 3]()
                    del values
                    return 100
                except ValueError:
                    return constructed * 10 + destructed
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("array_ctor_cleanup_landing", main_ir)
        self.assertIn('call void @"Counter____del__"', main_ir)
        self.assertIn('call void @"cy_dealloc"', main_ir)
        self.assertEqual(execute_linked_main(ir), 21)

    def test_uncaught_new_array_constructor_exception_in_main_cleans_storage_before_resume(self):
        module, ir = compile_source("""
            class Counter:
                def __init__(self):
                    raise ValueError("bad")

            def main() -> int64:
                values: ref[array[Counter, 1]] = new array[Counter, 1]()
                return 9
        """)

        ctor_ir = ir[ir.index('define void @"Counter____init__"'):ir.index('define i64 @"main"')]
        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('define void @"Counter____init__"({i64}* %"self")', ctor_ir)
        cleanup_ir = main_ir[main_ir.index("array_ctor_cleanup_landing:"):]
        self.assertIn('define i64 @"main"() personality', main_ir)
        self.assertIn('invoke void @"Counter____init__"', main_ir)
        self.assertIn('unwind label %"array_ctor_cleanup_landing"', main_ir)
        self.assertIn('landingpad {i8*, i32} cleanup', cleanup_ir)
        self.assertIn('catch i8* null', cleanup_ir)
        self.assertIn("new_array_ctor_failed_ptr", cleanup_ir)
        self.assertIn('call void @"cy_dealloc"', cleanup_ir)
        self.assertIn('call i8* @"cy_begin_catch"', cleanup_ir)
        self.assertIn('call void @"cy_end_catch"', cleanup_ir)
        self.assertIn('invoke void @"cy_throw"', cleanup_ir)
        self.assertIn('unwind label %"main_uncaught_landing"', cleanup_ir)
        self.assertNotIn("__cy_legacy_exc_state", ctor_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertNotIn("call_exception_cleanup", main_ir)

    def test_new_array_of_class_accepts_initializer_list_and_destructs_elements(self):
        module, ir = compile_source("""
            class Counter:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __del__(self):
                    self.value = 99

            def main() -> int64:
                values: ref[array[Counter, 2]] = new array[Counter, 2]([Counter(4), Counter(5)])
                total = values()[0].value + values()[1].value
                del values
                return total
        """)

        self.assertIn('%"new_array_elem_value" = load {i64}', ir)
        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertGreaterEqual(main_ir.count('call void @"Counter____del__"'), 2)
        self.assertLess(main_ir.index('call void @"Counter____del__"'), main_ir.index('call void @"cy_dealloc"'))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_array_init_list"), 9)

    def test_new_array_of_class_requires_default_constructor_for_empty_initializer(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Counter:
                    def __init__(self, value: int64):
                        self.value = value

                def main() -> int64:
                    values: ref[array[Counter, 2]] = new array[Counter, 2]()
                    del values
                    return 0
            """)

    def test_new_array_requires_concrete_size_and_matching_initializer(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values = new array[int64, ...]()
                    return 0
            """)
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values = new array[int64, 2]([1, 2, 3])
                    return 0
            """)

    def test_break_inside_if_runs_loop_body_cleanup(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def main() -> int64:
                i = 0
                while i < 3:
                    value = Tracked()
                    if i == 0:
                        break
                    i = i + 1
                return destroyed
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        then_ir = ir_block(main_ir, "then")
        self.assertIn('call void @"Tracked____del__"', then_ir)
        self.assertLess(then_ir.index('call void @"Tracked____del__"'), then_ir.index('br label %"while_merge"'))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "break_cleanup"), 1)

    def test_continue_inside_if_runs_loop_body_cleanup_once(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def main() -> int64:
                i = 0
                while i < 3:
                    value = Tracked()
                    i = i + 1
                    if i < 3:
                        continue
                return destroyed
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        then_ir = ir_block(main_ir, "then")
        self.assertIn('call void @"Tracked____del__"', then_ir)
        self.assertLess(then_ir.index('call void @"Tracked____del__"'), then_ir.index('br label %"while_cond"'))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "continue_cleanup_once"), 3)
