import os
import tempfile
import textwrap
import unittest
from functools import partial

from cyc.compiler import CompileError
from cyc.compiler import compile_file as _compile_file
from cyc.hir.modules import ModuleLoadError
from cyc.hir.nodes import HirArrayIteratorType, HirPrimitiveType, PrimitiveKind
from cyc.support import jit_execute, link_support_into_module
from tests.integration.lljit_execution_helpers import run_linked_main_result
from tests.integration.ref_model_helpers import compile_source as _compile_source
from tests.integration.ref_model_helpers import function
from tests.llvm_ir_assertions import extract_ir_function as ir_function
from tests.unit.codegen_ir_helpers import create_test_ir_backend_provider


_TEST_IR_BACKEND_PROVIDER = create_test_ir_backend_provider()
compile_file = partial(
    _compile_file,
    ir_backend_provider=_TEST_IR_BACKEND_PROVIDER,
)
compile_source = partial(
    _compile_source,
    ir_backend_provider=_TEST_IR_BACKEND_PROVIDER,
)


def compile_source_to_executable_result(source: str):
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "case.cy")
        with open(path, "w") as f:
            f.write(textwrap.dedent(source).lstrip())

        ir = compile_file(path, search_paths=[tmpdir, root], compiled={})
        result = run_linked_main_result(ir, module_name="sequence_iterator_integration")

    return ir, result


class SequenceIteratorIntegrationTests(unittest.TestCase):
    def test_class_sequence_len_and_getitem_methods(self):
        module, ir = compile_source("""
            class Seq:
                def __init__(self):
                    self.base = 10

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    return self.base + index

            def main() -> int64:
                values = Seq()
                return len(values) + values[0] + values[2]
        """)

        self.assertIn('define i64 @"Seq____len__"({i64}* %"self")', ir)
        self.assertIn('define i64 @"Seq____getitem__"({i64}* %"self", i64 %"index")', ir)
        self.assertIn('invoke i64 @"Seq____len__"({i64}* %"values_addr")', ir)
        self.assertIn('invoke i64 @"Seq____getitem__"({i64}* %"values_addr", i64 0)', ir)
        self.assertNotIn('define i64 @"Seq____len__"({i64}* %"self", {i64, {i64, {i8*, i64}, i8*}}* %"__cy_legacy_exc_state")', ir)
        self.assertNotIn('define i64 @"Seq____getitem__"({i64}* %"self", i64 %"index", {i64, {i64, {i8*, i64}, i8*}}* %"__cy_legacy_exc_state")', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_sequence_methods"), 25)

    def test_sequence_getitem_returning_cref_reads_item_value(self):
        module, ir = compile_source("""
            class Seq:
                def __init__(self):
                    self.value = 12

                def __len__(self) -> int64:
                    return 1

                def __getitem__(self, index: int64) -> cref[int64]:
                    return self.value

            def main() -> int64:
                values = Seq()
                total = values[0]
                for item in values:
                    total = total + item
                if 12 in values:
                    total = total + 1
                return total
        """)

        self.assertIn('define i64* @"Seq____getitem__"({i64}* %"self", i64 %"index")', ir)
        self.assertIn('invoke i64* @"Seq____getitem__"', ir)
        self.assertNotIn('define i64* @"Seq____getitem__"({i64}* %"self", i64 %"index", {i64, {i64, {i8*, i64}, i8*}}* %"__cy_legacy_exc_state")', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "sequence_cref_getitem_value"), 25)

    def test_sequence_getitem_returning_ref_allows_item_lvalue(self):
        module, ir = compile_source("""
            class Seq:
                def __init__(self):
                    self.value = 12

                def __len__(self) -> int64:
                    return 1

                def __getitem__(self, index: int64) -> ref[int64]:
                    return ref(self.value)

            def main() -> int64:
                values = Seq()
                item: ref[int64] = ref(values[0])
                item() = 20
                values[0] = values[0] + 2
                return values.value
        """)

        self.assertIn('define i64* @"Seq____getitem__"({i64}* %"self", i64 %"index")', ir)
        self.assertIn('invoke i64* @"Seq____getitem__"', ir)
        self.assertNotIn('define i64* @"Seq____getitem__"({i64}* %"self", i64 %"index", {i64, {i64, {i8*, i64}, i8*}}* %"__cy_legacy_exc_state")', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "sequence_ref_getitem_lvalue"), 22)

    def test_class_setitem_accepts_int_index_argument(self):
        module, ir = compile_source("""
            class Seq:
                def __init__(self):
                    self.value = 0

                def __setitem__(self, index: int64, value: int64):
                    self.value = index + value

            def main() -> int64:
                values = Seq()
                values[3] = 9
                return values.value
        """)

        self.assertIn('define void @"Seq____setitem__"({i64}* %"self", i64 %"index", i64 %"value")', ir)
        self.assertIn('invoke void @"Seq____setitem__"({i64}* %"values_addr", i64 3, i64 9)', ir)
        self.assertNotIn('define void @"Seq____setitem__"({i64}* %"self", i64 %"index", i64 %"value", {i64, {i64, {i8*, i64}, i8*}}* %"__cy_legacy_exc_state")', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_setitem_int_index"), 12)

    def test_setitem_only_subscript_is_not_ref_lvalue(self):
        with self.assertRaisesRegex(ModuleLoadError, "ref\\(\\.\\.\\.\\) target must be an addressable lvalue"):
            compile_source("""
                class Seq:
                    def __setitem__(self, index: int64, value: int64):
                        pass

                def main() -> int64:
                    values = Seq()
                    item = ref(values[0])
                    return 0
            """)

    def test_class_setitem_accepts_slice_argument(self):
        module, ir = compile_source("""
            class Window:
                def __init__(self):
                    self.value = 0

                def __setitem__(self, idx: slice, value: int64):
                    self.value = value
                    if idx.has_start:
                        self.value = self.value + idx.start
                    if idx.has_stop:
                        self.value = self.value + idx.stop
                    if idx.has_step:
                        self.value = self.value + idx.step

            def main() -> int64:
                values = Window()
                values[1:4:2] = 30
                return values.value
        """)

        self.assertIn('invoke void @"Window____setitem__"', ir)
        self.assertNotIn('__cy_legacy_exc_state', ir_function(ir, "Window____setitem__"))
        self.assertIn('{i64, i64, i64, i1, i1, i1}', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_setitem_slice"), 37)

    def test_ref_sequence_setitem_uses_referenced_object(self):
        module, ir = compile_source("""
            class Seq:
                def __init__(self):
                    self.value = 0

                def __setitem__(self, index: int64, value: int64):
                    self.value = index + value

            def main() -> int64:
                values = Seq()
                values_ref: ref[Seq] = ref(values)
                values_ref[4] = 5
                return values.value
        """)

        self.assertIn('define void @"Seq____setitem__"({i64}* %"self", i64 %"index", i64 %"value")', ir)
        self.assertIn('invoke void @"Seq____setitem__"', ir)
        self.assertNotIn('define void @"Seq____setitem__"({i64}* %"self", i64 %"index", i64 %"value", {i64, {i64, {i8*, i64}, i8*}}* %"__cy_legacy_exc_state")', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ref_sequence_setitem"), 9)

    def test_vref_sequence_setitem_uses_dynamic_dispatch(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

                def __setitem__(self, index: int64, value: int64):
                    pass

            class Child(Base):
                def __init__(self):
                    self.value = 0

                def __setitem__(self, index: int64, value: int64):
                    self.value = index + value

            def main() -> int64:
                values = Child()
                dyn_values: vref[Base] = vref[Base](values)
                dyn_values[2] = 8
                return values.value
        """)

        self.assertIn('__cy_vref_clean_wrap_Child_as_Base_Base____setitem__', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_sequence_setitem"), 10)

    def test_vref_sequence_setitem_exception_can_be_caught_cleanly(self):
        ir, result = compile_source_to_executable_result("""
            class Base:
                def __init__(self):
                    pass

                def __setitem__(self, index: int64, value: int64):
                    pass

            class Child(Base):
                def __init__(self):
                    pass

                def __setitem__(self, index: int64, value: int64):
                    raise RuntimeError

            def main() -> int64:
                values = Child()
                dyn_values: vref[Base] = vref[Base](values)
                try:
                    dyn_values[2] = 8
                    return 1
                except RuntimeError:
                    return 7
                return 0
        """)

        main_ir = ir_function(ir, "main")
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable"', main_ir)
        self.assertIn('invoke void %"vref_fn', main_ir)
        self.assertIn("zero_try_catch_0_RuntimeError", main_ir)
        self.assertNotIn('%"vref_exc_state"', main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(result.returncode, 7)

    def test_sequence_setitem_exception_can_be_caught(self):
        ir, result = compile_source_to_executable_result("""
            class Seq:
                def __init__(self):
                    pass

                def __setitem__(self, index: int64, value: int64):
                    raise ValueError("bad")

            def main() -> int64:
                values = Seq()
                try:
                    values[1] = 2
                except ValueError as e:
                    return len(e.message)
                return 0
        """)

        self.assertIn('invoke void @"Seq____setitem__"', ir)
        self.assertNotIn('call void @"Seq____setitem__"', ir)
        self.assertEqual(result.returncode, 3)

    def test_sequence_getitem_returning_cref_rejects_ref_binding(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Seq:
                    def __init__(self):
                        self.value = 12

                    def __len__(self) -> int64:
                        return 1

                    def __getitem__(self, index: int64) -> cref[int64]:
                        return self.value

                def main() -> int64:
                    values = Seq()
                    item: ref[int64] = ref(values[0])
                    return 0
            """)

    def test_class_getitem_accepts_slice_argument(self):
        module, ir = compile_source("""
            class Window:
                def __init__(self):
                    pass

                def __getitem__(self, idx: slice) -> int64:
                    return 42

            def main() -> int64:
                values = Window()
                return values[1:4:2]
        """)

        self.assertIn('invoke i64 @"Window____getitem__"', ir)
        self.assertNotIn('__cy_legacy_exc_state', ir_function(ir, "Window____getitem__"))
        self.assertIn('{i64, i64, i64, i1, i1, i1}', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_getitem_slice"), 42)

    def test_class_getitem_can_read_slice_fields(self):
        module, ir = compile_source("""
            class Window:
                def __init__(self):
                    pass

                def __getitem__(self, idx: slice) -> int64:
                    total = idx.start + idx.stop + idx.step
                    if idx.has_start:
                        total = total + 100
                    if idx.has_stop:
                        total = total + 10
                    if idx.has_step:
                        total = total + 1
                    return total

            def main() -> int64:
                values = Window()
                return values[1:4:2] + values[:5]
        """)

        self.assertIn("getelementptr {i64, i64, i64, i1, i1, i1}", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_getitem_slice_fields"), 134)

    def test_class_getitem_accepts_explicit_slice_constructor(self):
        module, ir = compile_source("""
            class Window:
                def __init__(self):
                    pass

                def __getitem__(self, idx: slice) -> int64:
                    total = idx.start + idx.stop + idx.step
                    if idx.has_start:
                        total = total + 100
                    if idx.has_stop:
                        total = total + 10
                    if idx.has_step:
                        total = total + 1
                    return total

            def main() -> int64:
                values = Window()
                return values[slice(1, 5)] + values[slice(1, 5, 2)] + values[slice(None, 6)]
        """)

        self.assertIn('invoke i64 @"Window____getitem__"', ir)
        self.assertNotIn('__cy_legacy_exc_state', ir_function(ir, "Window____getitem__"))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_getitem_explicit_slice"), 253)

    def test_ref_getitem_accepts_slice_argument(self):
        module, ir = compile_source("""
            class Window:
                def __init__(self):
                    pass

                def __getitem__(self, idx: slice) -> int64:
                    total = idx.start + idx.stop + idx.step
                    if idx.has_start:
                        total = total + 100
                    if idx.has_stop:
                        total = total + 10
                    if idx.has_step:
                        total = total + 1
                    return total

            def main() -> int64:
                values = Window()
                view: ref[Window] = ref(values)
                return view[1:5] + view[slice(1, 5, 2)]
        """)

        self.assertIn('invoke i64 @"Window____getitem__"', ir)
        self.assertNotIn('__cy_legacy_exc_state', ir_function(ir, "Window____getitem__"))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ref_getitem_slice"), 236)

    def test_vref_getitem_accepts_slice_argument(self):
        module, ir = compile_source("""
            class Window:
                def __init__(self):
                    pass

                def __getitem__(self, idx: slice) -> int64:
                    total = idx.start + idx.stop + idx.step
                    if idx.has_start:
                        total = total + 100
                    if idx.has_stop:
                        total = total + 10
                    if idx.has_step:
                        total = total + 1
                    return total

            def main() -> int64:
                values = Window()
                view: vref[Window] = vref[Window](values)
                return view[1:5] + view[slice(None, 6)]
        """)

        self.assertIn('__cy_vref_clean_wrap_Window_as_Window_Window____getitem__', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_getitem_slice"), 134)

    def test_class_sequence_len_exception_can_be_caught(self):
        ir, result = compile_source_to_executable_result("""
            class Seq:
                def __init__(self):
                    pass

                def __len__(self) -> int64:
                    raise ValueError
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    return index

            def main() -> int64:
                values = Seq()
                try:
                    return len(values)
                except ValueError:
                    return 7
                return 0
        """)

        self.assertIn('define i64 @"Seq____len__"({i64}* %"self")', ir)
        self.assertIn('invoke i64 @"Seq____len__"', ir)
        self.assertNotIn('define i64 @"Seq____len__"({i64}* %"self", {i64, {i64, {i8*, i64}, i8*}}* %"__cy_legacy_exc_state")', ir)
        self.assertEqual(result.returncode, 7)

    def test_class_sequence_getitem_exception_can_be_caught(self):
        ir, result = compile_source_to_executable_result("""
            class Seq:
                def __init__(self):
                    pass

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    raise RuntimeError
                    return index

            def main() -> int64:
                values = Seq()
                try:
                    return values[1]
                except RuntimeError:
                    return 11
                return 0
        """)

        self.assertIn('define i64 @"Seq____getitem__"({i64}* %"self", i64 %"index")', ir)
        self.assertIn('invoke i64 @"Seq____getitem__"', ir)
        self.assertNotIn('define i64 @"Seq____getitem__"({i64}* %"self", i64 %"index", {i64, {i64, {i8*, i64}, i8*}}* %"__cy_legacy_exc_state")', ir)
        self.assertEqual(result.returncode, 11)

    def test_sequence_len_exception_cleans_function_scope_before_propagating(self):
        ir, result = compile_source_to_executable_result("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Seq:
                def __init__(self):
                    pass

                def __len__(self) -> int64:
                    raise ValueError("len")
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    return index

            def run() -> int64:
                guard = Tracked()
                values = Seq()
                return len(values)

            def main() -> int64:
                try:
                    return run()
                except ValueError:
                    return destroyed
                return 0
        """)

        run_ir = ir_function(ir, "run")
        self.assertIn('invoke i64 @"Seq____len__"', run_ir)
        self.assertIn("function_cleanup_landing", run_ir)
        self.assertIn('call void @"Tracked____del__"', run_ir)
        self.assertNotIn("__cy_legacy_exc_state", run_ir)
        self.assertNotIn("call_exc_flag", run_ir)
        self.assertEqual(result.returncode, 1)

    def test_sequence_getitem_exception_cleans_function_scope_before_propagating(self):
        ir, result = compile_source_to_executable_result("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Seq:
                def __init__(self):
                    pass

                def __len__(self) -> int64:
                    return 2

                def __getitem__(self, index: int64) -> int64:
                    raise RuntimeError("item")
                    return index

            def run() -> int64:
                guard = Tracked()
                values = Seq()
                total = 0
                for item in values:
                    total = total + item
                return total

            def main() -> int64:
                try:
                    return run()
                except RuntimeError:
                    return destroyed
                return 0
        """)

        run_ir = ir_function(ir, "run")
        self.assertIn('invoke i64 @"Seq____getitem__"', run_ir)
        self.assertIn("function_cleanup_landing", run_ir)
        self.assertIn('call void @"Tracked____del__"', run_ir)
        self.assertNotIn("__cy_legacy_exc_state", run_ir)
        self.assertNotIn("call_exc_flag", run_ir)
        self.assertEqual(result.returncode, 1)

    def test_for_loop_can_iterate_class_sequence_protocol(self):
        module, ir = compile_source("""
            class Seq:
                def __init__(self):
                    self.base = 4

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    return self.base + index

            def main() -> int64:
                values = Seq()
                total = 0
                for item in values:
                    total = total + item
                return total
        """)

        self.assertIn("for_seq_cond", ir)
        self.assertIn('invoke i64 @"Seq____len__"({i64}* %"', ir)
        self.assertIn('invoke i64 @"Seq____getitem__"({i64}* %"', ir)
        self.assertNotIn('define i64 @"Seq____len__"({i64}* %"self", {i64, {i64, {i8*, i64}, i8*}}* %"__cy_legacy_exc_state")', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_sequence_for"), 15)

    def test_raise_stop_iteration_breaks_sequence_protocol_for_loop(self):
        module, ir = compile_source("""
            class Seq:
                def __init__(self):
                    pass

                def __len__(self) -> int64:
                    return 4

                def __getitem__(self, index: int64) -> int64:
                    return index + 1

            def main() -> int64:
                values = Seq()
                total = 0
                for item in values:
                    if item == 3:
                        raise StopIteration()
                    total = total + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "sequence_protocol_stop_iteration_break"), 3)

    def test_membership_scans_class_sequence_protocol(self):
        module, ir = compile_source("""
            class Seq:
                def __init__(self):
                    self.base = 10

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    return self.base + index

            def main() -> int64:
                values = Seq()
                total = 0
                if 11 in values:
                    total = total + 1
                if 20 not in values:
                    total = total + 10
                return total
        """)

        self.assertIn("seq_contains_cond", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_sequence_membership"), 11)

    def test_membership_sequence_protocol_propagates_getitem_exception(self):
        ir, result = compile_source_to_executable_result("""
            class Seq:
                def __init__(self):
                    pass

                def __len__(self) -> int64:
                    return 2

                def __getitem__(self, index: int64) -> int64:
                    if index == 1:
                        raise RuntimeError("boom")
                    return 7

            def main() -> int64:
                values = Seq()
                try:
                    if 9 in values:
                        return 1
                    return 2
                except RuntimeError as e:
                    return len(e.message)
        """)

        self.assertIn('invoke i64 @"Seq____getitem__"', ir)
        self.assertEqual(result.returncode, 4)

    def test_membership_scans_ref_and_cref_sequence_protocol(self):
        module, ir = compile_source("""
            class Seq:
                def __init__(self):
                    self.base = 20

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    return self.base + index

            def main() -> int64:
                values = Seq()
                r: ref[Seq] = ref(values)
                c: cref[Seq] = cref(values)
                total = 0
                if 21 in r:
                    total = total + 1
                if 19 not in r:
                    total = total + 10
                if 22 in c:
                    total = total + 100
                if 18 not in c:
                    total = total + 1000
                return total
        """)

        self.assertIn("seq_contains_cond", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ref_cref_sequence_membership"), 1111)

    def test_membership_scans_vref_sequence_protocol(self):
        module, ir = compile_source("""
            class BaseSeq:
                def __init__(self):
                    pass

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    return index

            class ChildSeq(BaseSeq):
                def __init__(self):
                    pass

                def __len__(self) -> int64:
                    return 4

                def __getitem__(self, index: int64) -> int64:
                    return 30 + index

            def main() -> int64:
                values = ChildSeq()
                dyn_values: vref[BaseSeq] = vref[BaseSeq](values)
                total = 0
                if 32 in dyn_values:
                    total = total + 1
                if 20 not in dyn_values:
                    total = total + 10
                return total
        """)

        main_ir = ir_function(ir, "main")
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable"', main_ir)
        self.assertIn('invoke i64 %"vref_fn', main_ir)
        self.assertNotIn('%"vref_exc_state"', main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertIn("__cy_vref_clean_wrap_ChildSeq_as_BaseSeq_BaseSeq____getitem__", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_sequence_membership"), 11)

    def test_vref_sequence_membership_getitem_exception_can_be_caught(self):
        ir, result = compile_source_to_executable_result("""
            class BaseSeq:
                def __init__(self):
                    pass

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    return index

            class ChildSeq(BaseSeq):
                def __init__(self):
                    pass

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    if index == 1:
                        raise RuntimeError
                    return 30 + index

            def main() -> int64:
                values = ChildSeq()
                dyn_values: vref[BaseSeq] = vref[BaseSeq](values)
                try:
                    if 99 in dyn_values:
                        return 1
                    return 2
                except RuntimeError:
                    return 7
        """)

        main_ir = ir_function(ir, "main")
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable"', main_ir)
        self.assertIn('invoke i64 %"vref_fn', main_ir)
        self.assertIn("zero_try_catch_0_RuntimeError", main_ir)
        self.assertNotIn('%"vref_exc_state"', main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(result.returncode, 7)

    def test_class_sequence_for_handles_getitem_exception(self):
        ir, result = compile_source_to_executable_result("""
            class Seq:
                def __init__(self):
                    pass

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    if index == 1:
                        raise RuntimeError
                    return index

            def main() -> int64:
                values = Seq()
                total = 0
                try:
                    for item in values:
                        total = total + item
                except RuntimeError:
                    return total + 20
                return total
        """)

        self.assertIn('invoke i64 @"Seq____getitem__"', ir)
        self.assertNotIn('call i64 @"Seq____getitem__"({i64}* %"values_addr"', ir)
        self.assertEqual(result.returncode, 20)

    def test_for_loop_can_enumerate_class_sequence_protocol(self):
        module, ir = compile_source("""
            class Seq:
                def __init__(self):
                    self.base = 4

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    return self.base + index

            def main() -> int64:
                values = Seq()
                total = 0
                for i, item in enumerate(values):
                    total = total + i + item
                return total
        """)

        self.assertIn("for_seq_cond", ir)
        self.assertIn('invoke i64 @"Seq____len__"({i64}* %"', ir)
        self.assertIn('invoke i64 @"Seq____getitem__"({i64}* %"', ir)
        self.assertNotIn('define i64 @"Seq____getitem__"({i64}* %"self", i64 %"index", {i64, {i64, {i8*, i64}, i8*}}* %"__cy_legacy_exc_state")', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_sequence_enumerate"), 18)

    def test_for_loop_can_enumerate_ref_sequence_protocol(self):
        module, ir = compile_source("""
            class Seq:
                def __init__(self):
                    self.base = 10

                def __len__(self) -> int64:
                    return 2

                def __getitem__(self, index: int64) -> int64:
                    return self.base + index

            def main() -> int64:
                values = Seq()
                ref_values: ref[Seq] = ref(values)
                total = 0
                for i, item in enumerate(ref_values):
                    total = total + i + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ref_sequence_enumerate"), 22)

    def test_cref_sequence_protocol_supports_len_for_and_enumerate(self):
        module, ir = compile_source("""
            class Seq:
                def __init__(self):
                    self.base = 30

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    return self.base + index

            def main() -> int64:
                values = Seq()
                view: cref[Seq] = cref(values)
                total = len(view)
                for item in view:
                    total = total + item
                for i, item in enumerate(view):
                    total = total + i + item
                return total
        """)

        self.assertIn('invoke i64 @"Seq____len__"({i64}* %"', ir)
        self.assertIn('invoke i64 @"Seq____getitem__"({i64}* %"', ir)
        self.assertNotIn('define i64 @"Seq____len__"({i64}* %"self", {i64, {i64, {i8*, i64}, i8*}}* %"__cy_legacy_exc_state")', ir)
        self.assertNotIn('define i64 @"Seq____getitem__"({i64}* %"self", i64 %"index", {i64, {i64, {i8*, i64}, i8*}}* %"__cy_legacy_exc_state")', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cref_sequence_len_for_enumerate"), 192)

    def test_for_loop_can_enumerate_vref_sequence_protocol(self):
        module, ir = compile_source("""
            class BaseSeq:
                def __init__(self):
                    pass

                def __len__(self) -> int64:
                    return 2

                def __getitem__(self, index: int64) -> int64:
                    return index

            class ChildSeq(BaseSeq):
                def __init__(self):
                    self.base = 20

                def __len__(self) -> int64:
                    return 2

                def __getitem__(self, index: int64) -> int64:
                    return self.base + index

            def main() -> int64:
                values = ChildSeq()
                dyn_values: vref[BaseSeq] = vref[BaseSeq](values)
                total = 0
                for i, item in enumerate(dyn_values):
                    total = total + i + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_sequence_enumerate"), 42)

    def test_for_loop_can_iterate_iterator_protocol(self):
        ir, result = compile_source_to_executable_result("""
            class Iter:
                def __init__(self):
                    self.value = 0

                def __iter__(self) -> ref[Iter]:
                    return ref(self)

                def __next__(self) -> int64:
                    self.value = self.value + 1
                    if self.value > 3:
                        raise StopIteration
                    return self.value

            def main() -> int64:
                values = Iter()
                total = 0
                for item in values:
                    total = total + item
                return total
        """)

        self.assertIn("for_iter_next", ir)
        self.assertIn('invoke {i64}* @"Iter____iter__"', ir)
        self.assertIn('define i64 @"Iter____next__"({i64}* %"self")', ir)
        self.assertIn('invoke i64 @"Iter____next__"', ir)
        self.assertIn("for_iter_next_eh_stop", ir)
        self.assertNotIn('%"iter_exc_state"', ir)
        self.assertEqual(result.returncode, 6)

    def test_iterator_protocol_zero_cost_stop_iteration_reaches_loop_merge(self):
        ir, result = compile_source_to_executable_result("""
            class EmptyIter:
                def __iter__(self) -> ref[EmptyIter]:
                    return ref(self)

                def __next__(self) -> int64:
                    raise StopIteration

            def main() -> int64:
                values = EmptyIter()
                total = 0
                for item in values:
                    total = total + item
                return total
        """)

        self.assertIn('define i64 @"EmptyIter____next__"({i64}* %"self")', ir)
        self.assertIn('invoke i64 @"EmptyIter____next__"', ir)
        self.assertIn("for_iter_next_eh_landing", ir)
        self.assertIn("for_iter_next_eh_stop", ir)
        self.assertIn("for_iter_merge", ir)
        self.assertNotIn('define i64 @"EmptyIter____next__"({i64}* %"self", {i64, {i64, {i8*, i64}, i8*}}* %"__cy_legacy_exc_state")', ir)
        self.assertNotIn('%"iter_exc_state"', ir)
        self.assertEqual(result.returncode, 0)

    def test_iterator_protocol_zero_cost_propagates_non_stop_exception(self):
        ir, result = compile_source_to_executable_result("""
            class Iter:
                def __iter__(self) -> ref[Iter]:
                    return ref(self)

                def __next__(self) -> int64:
                    raise ValueError("done")

            def main() -> int64:
                values = Iter()
                try:
                    for item in values:
                        pass
                except ValueError as e:
                    return len(e.message)
                return 0
        """)

        self.assertIn('define i64 @"Iter____next__"({i64}* %"self")', ir)
        self.assertIn('invoke i64 @"Iter____next__"', ir)
        self.assertIn("for_iter_next_eh_unmatched", ir)
        self.assertIn('invoke void @"cy_rethrow"', ir)
        self.assertNotIn('%"iter_exc_state"', ir)
        self.assertEqual(result.returncode, 4)

    def test_iterator_protocol_non_stop_exception_keeps_try_local_until_function_exit(self):
        ir, result = compile_source_to_executable_result("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Iter:
                def __iter__(self) -> ref[Iter]:
                    return ref(self)

                def __next__(self) -> int64:
                    raise ValueError("done")

            def run() -> int64:
                values = Iter()
                try:
                    guard = Tracked()
                    for item in values:
                        pass
                except ValueError:
                    return destroyed
                return 99

            def main() -> int64:
                during_except = run()
                return during_except * 10 + destroyed
        """)

        run_ir = ir_function(ir, "run")
        self.assertIn("for_iter_next_eh_unmatched", run_ir)
        self.assertIn('@"Tracked____del__"', run_ir)
        self.assertIn('call void @"cy_cleanup_stack_drain_and_destroy"', run_ir)
        self.assertNotIn('%"iter_exc_state"', run_ir)
        self.assertEqual(result.returncode, 1)

    def test_iterator_protocol_non_stop_exception_cleans_function_scope_before_propagating(self):
        ir, result = compile_source_to_executable_result("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Iter:
                def __iter__(self) -> ref[Iter]:
                    return ref(self)

                def __next__(self) -> int64:
                    raise ValueError("done")

            def run() -> int64:
                values = Iter()
                guard = Tracked()
                for item in values:
                    pass
                return 0

            def main() -> int64:
                try:
                    return run()
                except ValueError:
                    return destroyed
                return 0
        """)

        run_ir = ir_function(ir, "run")
        self.assertIn("for_iter_next_eh_unmatched", run_ir)
        self.assertIn("function_cleanup_landing", run_ir)
        self.assertIn('call void @"Tracked____del__"', run_ir)
        self.assertNotIn('%"iter_exc_state"', run_ir)
        self.assertEqual(result.returncode, 1)

    def test_iterator_protocol_zero_cost_propagates_iter_exception(self):
        ir, result = compile_source_to_executable_result("""
            class Iter:
                def __iter__(self) -> ref[Iter]:
                    raise ValueError("bad")

                def __next__(self) -> int64:
                    raise StopIteration

            def main() -> int64:
                values = Iter()
                try:
                    for item in values:
                        pass
                except ValueError as e:
                    return len(e.message)
                return 0
        """)

        self.assertIn('define {i64}* @"Iter____iter__"({i64}* %"self")', ir)
        self.assertIn('invoke {i64}* @"Iter____iter__"', ir)
        self.assertIn('unwind label %"zero_try_landing"', ir)
        self.assertNotIn('%"iter_exc_state"', ir)
        self.assertNotIn('define {i64}* @"Iter____iter__"({i64}* %"self", {i64, {i64, {i8*, i64}, i8*}}* %"__cy_legacy_exc_state")', ir)
        self.assertEqual(result.returncode, 3)

    def test_iterator_protocol_iter_exception_keeps_try_local_until_function_exit(self):
        ir, result = compile_source_to_executable_result("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Iter:
                def __iter__(self) -> ref[Iter]:
                    raise ValueError("iter")
                    return ref(self)

                def __next__(self) -> int64:
                    raise StopIteration
                    return 0

            def run() -> int64:
                values = Iter()
                try:
                    guard = Tracked()
                    for item in values:
                        pass
                except ValueError:
                    return destroyed
                return 99

            def main() -> int64:
                during_except = run()
                return during_except * 10 + destroyed
        """)

        run_ir = ir_function(ir, "run")
        self.assertIn('invoke {i64}* @"Iter____iter__"', run_ir)
        self.assertIn('@"Tracked____del__"', run_ir)
        self.assertIn('call void @"cy_cleanup_stack_drain_and_destroy"', run_ir)
        self.assertNotIn('%"iter_exc_state"', run_ir)
        self.assertEqual(result.returncode, 1)

    def test_iterator_protocol_iter_exception_cleans_function_scope_before_propagating(self):
        ir, result = compile_source_to_executable_result("""
            destroyed: int64 = 0

            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Iter:
                def __iter__(self) -> ref[Iter]:
                    raise ValueError("iter")
                    return ref(self)

                def __next__(self) -> int64:
                    raise StopIteration
                    return 0

            def run() -> int64:
                guard = Tracked()
                values = Iter()
                for item in values:
                    pass
                return 0

            def main() -> int64:
                try:
                    return run()
                except ValueError:
                    return destroyed
                return 0
        """)

        run_ir = ir_function(ir, "run")
        self.assertIn('invoke {i64}* @"Iter____iter__"', run_ir)
        self.assertIn("function_cleanup_landing", run_ir)
        self.assertIn('call void @"Tracked____del__"', run_ir)
        self.assertNotIn('%"iter_exc_state"', run_ir)
        self.assertEqual(result.returncode, 1)

    def test_raise_stop_iteration_breaks_iterator_protocol_for_loop_body(self):
        ir, result = compile_source_to_executable_result("""
            class Iter:
                def __init__(self):
                    self.value = 0

                def __iter__(self) -> ref[Iter]:
                    return ref(self)

                def __next__(self) -> int64:
                    self.value = self.value + 1
                    if self.value > 4:
                        raise StopIteration
                    return self.value

            def main() -> int64:
                values = Iter()
                total = 0
                for item in values:
                    if item == 3:
                        raise StopIteration
                    total = total + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "iterator_protocol_body_stop_iteration_break"), 3)

    def test_sequence_protocol_can_unpack_tuple_items(self):
        module, ir = compile_source("""
            class Seq:
                def __init__(self):
                    self.base = 10

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> tuple[int64, int64]:
                    return (index + 1, self.base + index * 10)

            def main() -> int64:
                values = Seq()
                total = 0
                for left, right in values:
                    total = total + left + right
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "sequence_protocol_tuple_unpack"), 66)

    def test_iterator_protocol_can_unpack_tuple_items(self):
        ir, result = compile_source_to_executable_result("""
            class Iter:
                def __init__(self):
                    self.value = 0

                def __iter__(self) -> ref[Iter]:
                    return ref(self)

                def __next__(self) -> tuple[int64, int64]:
                    self.value = self.value + 1
                    if self.value > 3:
                        raise StopIteration
                    return (self.value, self.value * 10)

            def main() -> int64:
                values = Iter()
                total = 0
                for left, right in values:
                    total = total + left + right
                return total
        """)

        self.assertIn('define {i64, i64} @"Iter____next__"({i64}* %"self")', ir)
        self.assertIn('invoke {i64, i64} @"Iter____next__"', ir)
        self.assertIn("for_iter_next_eh_stop", ir)
        self.assertNotIn('%"iter_exc_state"', ir)
        self.assertEqual(result.returncode, 66)

    def test_iter_builtin_returns_iterator_protocol_object(self):
        ir, result = compile_source_to_executable_result("""
            class Iter:
                def __init__(self):
                    self.value = 0

                def __iter__(self) -> ref[Iter]:
                    return ref(self)

                def __next__(self) -> int64:
                    self.value = self.value + 1
                    if self.value > 3:
                        raise StopIteration
                    return self.value

            def main() -> int64:
                values = Iter()
                it = iter(values)
                total = 0
                for item in it:
                    total = total + item
                return total
        """)

        self.assertIn('invoke {i64}* @"Iter____iter__"', ir)
        self.assertIn('invoke i64 @"Iter____next__"', ir)
        self.assertIn("for_iter_next_eh_stop", ir)
        self.assertNotIn('%"iter_exc_state"', ir)
        self.assertEqual(result.returncode, 6)

    def test_iter_builtin_returns_saved_list_iterator_object(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2, 3]
                it = iter(values)
                total = 0
                for item in it:
                    total = total + item
                return total
        """)

        self.assertIn("for_iter_next", ir)
        self.assertIn("list_iterator__int64____next_opt__", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_iterator_saved"), 6)

    def test_saved_list_iterator_owns_returned_temporary_source(self):
        module, ir = compile_source("""
            def make_values() -> list[int64]:
                return [1, 2, 3]

            def main() -> int64:
                it = iter(make_values())
                total = 0
                for item in it:
                    total = total + item
                return total
        """)

        self.assertIn("list_iterator__int64____del__", ir)
        self.assertIn("std_raw_list_drop", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_iterator_owns_returned_temporary"), 6)

    def test_saved_list_iterator_can_be_enumerated(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [4, 5]
                it = iter(values)
                total = 0
                for i, item in enumerate(it):
                    total = total + i + item
                return total
        """)

        self.assertIn("for_iter_next", ir)
        self.assertIn("list_iterator__int64____next_opt__", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_iterator_enumerate"), 10)

    def test_saved_list_iterator_resumes_after_break(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2, 3]
                it = iter(values)
                total = 0
                for item in it:
                    total = total + item
                    break
                for item in it:
                    total = total + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_iterator_resume_after_break"), 6)

    def test_iter_builtin_returns_saved_array_iterator_object(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[int64, 3] = array[int64, 3]([1, 2, 3])
                it = iter(values)
                total = 0
                for item in it:
                    total = total + item
                return total
        """)

        main_func = function(module, "main")
        iter_decl = next(stmt for stmt in main_func.body if getattr(stmt, "name", None) == "it")
        self.assertIsInstance(iter_decl.resolved_type, HirArrayIteratorType)
        self.assertEqual(iter_decl.resolved_type.inner, HirPrimitiveType(PrimitiveKind.INT64))
        self.assertEqual(iter_decl.resolved_type.array_size, 3)
        self.assertIn("for_array_iter_cond", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_iterator_saved"), 6)

    def test_saved_array_iterator_can_be_enumerated(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[int64, 2] = array[int64, 2]([4, 5])
                it = iter(values)
                total = 0
                for i, item in enumerate(it):
                    total = total + i + item
                return total
        """)

        self.assertIn("for_array_iter_cond", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_iterator_enumerate"), 10)

    def test_saved_array_iterator_materializes_returned_temporary_source(self):
        module, ir = compile_source("""
            def make_values() -> array[int64, 3]:
                return array[int64, 3]([1, 2, 3])

            def main() -> int64:
                it = iter(make_values())
                total = 0
                for item in it:
                    total = total + item
                return total
        """)

        self.assertIn("array_iter_source", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_iterator_returned_temporary"), 6)

    def test_saved_array_iterator_resumes_after_break(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[int64, 3] = array[int64, 3]([1, 2, 3])
                it = iter(values)
                total = 0
                for item in it:
                    total = total + item
                    break
                for item in it:
                    total = total + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_iterator_resume_after_break"), 6)

    def test_for_loop_can_enumerate_iterator_protocol(self):
        ir, result = compile_source_to_executable_result("""
            class Iter:
                def __init__(self):
                    self.value = 4

                def __iter__(self) -> ref[Iter]:
                    return ref(self)

                def __next__(self) -> int64:
                    self.value = self.value + 1
                    if self.value > 7:
                        raise StopIteration
                    return self.value

            def main() -> int64:
                values = Iter()
                total = 0
                for i, item in enumerate(values):
                    total = total + i + item
                return total
        """)

        self.assertIn('invoke {i64}* @"Iter____iter__"', ir)
        self.assertIn('invoke i64 @"Iter____next__"', ir)
        self.assertIn("for_iter_next_eh_stop", ir)
        self.assertNotIn('%"iter_exc_state"', ir)
        self.assertEqual(result.returncode, 21)

    def test_saved_iterator_protocol_object_can_be_enumerated(self):
        ir, result = compile_source_to_executable_result("""
            class Iter:
                def __init__(self):
                    self.value = 1

                def __iter__(self) -> ref[Iter]:
                    return ref(self)

                def __next__(self) -> int64:
                    self.value = self.value + 1
                    if self.value > 4:
                        raise StopIteration
                    return self.value

            def main() -> int64:
                values = Iter()
                it = iter(values)
                total = 0
                for i, item in enumerate(it):
                    total = total + i + item
                return total
        """)

        self.assertIn('invoke {i64}* @"Iter____iter__"', ir)
        self.assertIn('invoke i64 @"Iter____next__"', ir)
        self.assertIn("for_iter_next_eh_stop", ir)
        self.assertNotIn('%"iter_exc_state"', ir)
        self.assertEqual(result.returncode, 12)

    def test_iterator_protocol_propagates_non_stop_iteration_exception(self):
        ir, result = compile_source_to_executable_result("""
            class Iter:
                def __init__(self):
                    self.value = 0

                def __iter__(self) -> ref[Iter]:
                    return ref(self)

                def __next__(self) -> int64:
                    self.value = self.value + 1
                    if self.value == 2:
                        raise RuntimeError
                    if self.value > 3:
                        raise StopIteration
                    return self.value

            def main() -> int64:
                values = Iter()
                total = 0
                try:
                    for item in values:
                        total = total + item
                except RuntimeError:
                    return total + 20
                return total
        """)

        self.assertIn('invoke i64 @"Iter____next__"', ir)
        self.assertIn("for_iter_next_eh_unmatched", ir)
        self.assertNotIn('%"iter_exc_state"', ir)
        self.assertEqual(result.returncode, 21)

    def test_for_loop_can_iterate_vref_iterator_protocol(self):
        ir, result = compile_source_to_executable_result("""
            class BaseIter:
                def __init__(self):
                    pass

                def __iter__(self) -> vref[BaseIter]:
                    return vref[BaseIter](self)

                def __next__(self) -> int64:
                    raise StopIteration
                    return 0

            class ChildIter(BaseIter):
                def __init__(self):
                    self.value = 0

                def __iter__(self) -> vref[BaseIter]:
                    return vref[BaseIter](self)

                def __next__(self) -> int64:
                    self.value = self.value + 1
                    if self.value > 3:
                        raise StopIteration
                    return self.value

            def main() -> int64:
                values = ChildIter()
                dyn_values: vref[BaseIter] = vref[BaseIter](values)
                total = 0
                for item in dyn_values:
                    total = total + item
                return total
        """)

        self.assertEqual(result.returncode, 6)

    def test_iter_builtin_can_save_vref_iterator_protocol_object(self):
        ir, result = compile_source_to_executable_result("""
            class BaseIter:
                def __init__(self):
                    pass

                def __iter__(self) -> vref[BaseIter]:
                    return vref[BaseIter](self)

                def __next__(self) -> int64:
                    raise StopIteration
                    return 0

            class ChildIter(BaseIter):
                def __init__(self):
                    self.value = 0

                def __iter__(self) -> vref[BaseIter]:
                    return vref[BaseIter](self)

                def __next__(self) -> int64:
                    self.value = self.value + 1
                    if self.value > 3:
                        raise StopIteration
                    return self.value

            def main() -> int64:
                values = ChildIter()
                dyn_values: vref[BaseIter] = vref[BaseIter](values)
                it = iter(dyn_values)
                total = 0
                for item in it:
                    total = total + item
                return total
        """)

        self.assertIn('__cy_vref_clean_wrap_ChildIter_as_BaseIter_BaseIter____iter__', ir)
        main_ir = ir_function(ir, "main")
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable"', main_ir)
        self.assertIn('invoke {i8*, {i8**, i8**, i64, i64}*} %"vref_fn', main_ir)
        self.assertNotIn('%"vref_exc_state"', main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(result.returncode, 6)

    def test_vref_iterator_iter_exception_can_be_caught_cleanly(self):
        ir, result = compile_source_to_executable_result("""
            class BaseIter:
                def __init__(self):
                    pass

                def __iter__(self) -> vref[BaseIter]:
                    return vref[BaseIter](self)

                def __next__(self) -> int64:
                    raise StopIteration
                    return 0

            class ChildIter(BaseIter):
                def __init__(self):
                    pass

                def __iter__(self) -> vref[BaseIter]:
                    raise RuntimeError
                    return vref[BaseIter](self)

                def __next__(self) -> int64:
                    raise StopIteration
                    return 0

            def main() -> int64:
                values = ChildIter()
                dyn_values: vref[BaseIter] = vref[BaseIter](values)
                try:
                    it = iter(dyn_values)
                    return 1
                except RuntimeError:
                    return 7
                return 0
        """)

        main_ir = ir_function(ir, "main")
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable"', main_ir)
        self.assertIn('invoke {i8*, {i8**, i8**, i64, i64}*} %"vref_fn', main_ir)
        self.assertIn("zero_try_catch_0_RuntimeError", main_ir)
        self.assertNotIn('%"vref_exc_state"', main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(result.returncode, 7)

    def test_saved_vref_iterator_protocol_object_can_be_enumerated(self):
        ir, result = compile_source_to_executable_result("""
            class BaseIter:
                def __init__(self):
                    pass

                def __iter__(self) -> vref[BaseIter]:
                    return vref[BaseIter](self)

                def __next__(self) -> int64:
                    raise StopIteration
                    return 0

            class ChildIter(BaseIter):
                def __init__(self):
                    self.value = 1

                def __iter__(self) -> vref[BaseIter]:
                    return vref[BaseIter](self)

                def __next__(self) -> int64:
                    self.value = self.value + 1
                    if self.value > 4:
                        raise StopIteration
                    return self.value

            def main() -> int64:
                values = ChildIter()
                dyn_values: vref[BaseIter] = vref[BaseIter](values)
                it = iter(dyn_values)
                total = 0
                for i, item in enumerate(it):
                    total = total + i + item
                return total
        """)

        self.assertIn('__cy_vref_clean_wrap_ChildIter_as_BaseIter_BaseIter____next__', ir)
        main_ir = ir_function(ir, "main")
        self.assertIn('%"vref_clean_slots" = extractvalue {i8**, i8**, i64, i64} %"vtable"', main_ir)
        self.assertIn('invoke {i8*, {i8**, i8**, i64, i64}*} %"vref_fn', main_ir)
        self.assertIn('invoke i64 %"vref_fn', main_ir)
        self.assertNotIn('%"vref_exc_state"', main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(result.returncode, 12)

    def test_for_loop_can_iterate_cref_iterator_protocol(self):
        ir, result = compile_source_to_executable_result("""
            class Iter:
                def __init__(self):
                    self.value = 0

                def __iter__(self) -> ref[Iter]:
                    return ref(self)

                def __next__(self) -> int64:
                    self.value = self.value + 1
                    if self.value > 3:
                        raise StopIteration
                    return self.value

            def main() -> int64:
                values = Iter()
                view: cref[Iter] = values
                total = 0
                for item in view:
                    total = total + item
                return total
        """)

        self.assertIn('invoke {i64}* @"Iter____iter__"', ir)
        self.assertIn('invoke i64 @"Iter____next__"', ir)
        self.assertIn("for_iter_next_eh_stop", ir)
        self.assertNotIn('%"iter_exc_state"', ir)
        self.assertEqual(result.returncode, 6)

    def test_iter_builtin_can_save_cref_iterator_protocol_object(self):
        ir, result = compile_source_to_executable_result("""
            class Iter:
                def __init__(self):
                    self.value = 0

                def __iter__(self) -> ref[Iter]:
                    return ref(self)

                def __next__(self) -> int64:
                    self.value = self.value + 1
                    if self.value > 3:
                        raise StopIteration
                    return self.value

            def main() -> int64:
                values = Iter()
                view: cref[Iter] = values
                it = iter(view)
                total = 0
                for item in it:
                    total = total + item
                return total
        """)

        self.assertIn('invoke {i64}* @"Iter____iter__"', ir)
        self.assertIn('invoke i64 @"Iter____next__"', ir)
        self.assertIn("for_iter_next_eh_stop", ir)
        self.assertNotIn('%"iter_exc_state"', ir)
        self.assertEqual(result.returncode, 6)

    def test_vref_sequence_getitem_exception_can_be_caught(self):
        ir, result = compile_source_to_executable_result("""
            class BaseSeq:
                def __init__(self):
                    pass

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    return index

            class ChildSeq(BaseSeq):
                def __init__(self):
                    pass

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    if index == 1:
                        raise RuntimeError
                    return index

            def main() -> int64:
                values = ChildSeq()
                dyn_values: vref[BaseSeq] = vref[BaseSeq](values)
                total = 0
                try:
                    for item in dyn_values:
                        total = total + item
                except RuntimeError:
                    return total + 30
                return total
        """)

        self.assertEqual(result.returncode, 30)
