"""Verify explicit reference dereferencing on object fields."""

from __future__ import annotations

import unittest
from typing import override

from cyc.hir.module_load_errors import ModuleLoadError
from cyc.support import jit_execute, link_support_into_module, reset_jit_state
from tests.integration.ref_model_helpers import compile_source


class ReferenceFieldCallIntegrationTests(unittest.TestCase):
    """Verify ref field read/write and cref field read-only contracts."""

    @override
    def setUp(self) -> None:
        reset_jit_state()

    def test_ref_field_dereference_reads_and_writes_target(self) -> None:
        _, ir = compile_source(
            """
            class Holder:
                value: ref[int64]

                def __init__(self, value: ref[int64]):
                    self.value = value

                def increment(self):
                    self.value() = self.value() + 1

            def main() -> int64:
                value = 4
                holder = Holder(ref(value))
                holder.increment()
                return holder.value()
            """
        )
        self.assertEqual(jit_execute(link_support_into_module(ir), "ref_field_call"), 5)

    def test_ref_class_field_dereference_allows_member_access(self) -> None:
        _, ir = compile_source(
            """
            class Counter:
                value: int64
                def __init__(self, value: int64):
                    self.value = value

            class Holder:
                counter: ref[Counter]
                def __init__(self, counter: ref[Counter]):
                    self.counter = counter
                def increment(self):
                    self.counter().value = self.counter().value + 1

            def main() -> int64:
                counter = Counter(4)
                holder = Holder(ref(counter))
                holder.increment()
                return counter.value
            """
        )
        self.assertEqual(
            jit_execute(link_support_into_module(ir), "ref_class_field_call"), 5
        )

    def test_cref_field_dereference_cannot_be_assigned(self) -> None:
        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign through cref"):
            _ = compile_source(
                """
                class Holder:
                    value: cref[int64]
                    def __init__(self, value: cref[int64]):
                        self.value = value
                    def increment(self):
                        self.value() = 1
                def main() -> int64:
                    return 0
                """
            )

    def test_cref_field_dereference_can_read_target(self) -> None:
        _, ir = compile_source(
            """
            class Holder:
                value: cref[int64]
                def __init__(self, value: cref[int64]):
                    self.value = value
                def get(self) -> int64:
                    return self.value()
            def main() -> int64:
                value = 7
                holder = Holder(cref(value))
                return holder.get()
            """
        )
        self.assertEqual(
            jit_execute(link_support_into_module(ir), "cref_field_call"), 7
        )
