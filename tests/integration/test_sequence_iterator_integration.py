import unittest

from cyc.support import jit_execute, link_support_into_module
from tests.integration.ref_model_helpers import compile_source, function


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

        self.assertIn('call i64 @"Seq____len__"({i64}* %"values_addr", {i64, {i64, {i8*, i64}, i8*}}* %"entry_exc_state"', ir)
        self.assertIn('call i64 @"Seq____getitem__"({i64}* %"values_addr", i64 0, {i64, {i64, {i8*, i64}, i8*}}* %"entry_exc_state"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_sequence_methods"), 25)

    def test_class_sequence_len_exception_can_be_caught(self):
        module, ir = compile_source("""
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

        self.assertIn('define i64 @"Seq____len__"({i64}* %"self", {i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state")', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_sequence_len_exception"), 7)

    def test_class_sequence_getitem_exception_can_be_caught(self):
        module, ir = compile_source("""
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

        self.assertIn('define i64 @"Seq____getitem__"({i64}* %"self", i64 %"index", {i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state")', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_sequence_getitem_exception"), 11)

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
        self.assertIn('call i64 @"Seq____len__"({i64}* %"values_addr", {i64, {i64, {i8*, i64}, i8*}}* %"entry_exc_state"', ir)
        self.assertIn('call i64 @"Seq____getitem__"({i64}* %"values_addr", i64 %"seq_idx', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_sequence_for"), 15)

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
        module, ir = compile_source("""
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

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "sequence_membership_getitem_exception"), 4)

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

        self.assertIn("__cy_vref_wrap_ChildSeq_as_BaseSeq_BaseSeq____getitem__", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_sequence_membership"), 11)

    def test_vref_sequence_membership_getitem_exception_can_be_caught(self):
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

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_sequence_membership_exception"), 7)

    def test_class_sequence_for_handles_getitem_exception(self):
        module, ir = compile_source("""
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

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_sequence_for_getitem_exception"), 20)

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
        self.assertIn('call i64 @"Seq____len__"({i64}* %"values_addr", {i64, {i64, {i8*, i64}, i8*}}* %"entry_exc_state"', ir)
        self.assertIn('call i64 @"Seq____getitem__"({i64}* %"values_addr", i64 %"seq_idx', ir)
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
        module, ir = compile_source("""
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
        self.assertIn('call {i64}* @"Iter____iter__"', ir)
        self.assertIn('call i64 @"Iter____next__"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "iterator_protocol_for"), 6)

    def test_iter_builtin_returns_iterator_protocol_object(self):
        module, ir = compile_source("""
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

        self.assertIn('call {i64}* @"Iter____iter__"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "iter_builtin_protocol"), 6)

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

        self.assertIn("for_list_iter_cond", ir)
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

        self.assertIn("iterator_free", ir)
        self.assertIn('call void @"cy_list_free"', ir)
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

        self.assertIn("for_list_iter_cond", ir)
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
        self.assertEqual(repr(iter_decl.resolved_type), "Unresolved(array.iterator)")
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
        module, ir = compile_source("""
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

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "iterator_protocol_enumerate"), 21)

    def test_iterator_protocol_propagates_non_stop_iteration_exception(self):
        module, ir = compile_source("""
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

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "iterator_protocol_runtime_error"), 21)

    def test_for_loop_can_iterate_vref_iterator_protocol(self):
        module, ir = compile_source("""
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

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_iterator_protocol"), 6)

    def test_iter_builtin_can_save_vref_iterator_protocol_object(self):
        module, ir = compile_source("""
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

        self.assertIn('__cy_vref_wrap_ChildIter_as_BaseIter_BaseIter____iter__', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "iter_builtin_vref_iterator_protocol"), 6)

    def test_for_loop_can_iterate_cref_iterator_protocol(self):
        module, ir = compile_source("""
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

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cref_iterator_protocol"), 6)

    def test_vref_sequence_getitem_exception_can_be_caught(self):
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

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_sequence_exception"), 30)
