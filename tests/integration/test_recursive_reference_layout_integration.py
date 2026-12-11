"""Verify native IR pointee layout propagation for recursive class references."""

from __future__ import annotations

import unittest
from typing import override

from cyc.support import jit_execute, link_support_into_module, reset_jit_state
from tests.integration.ref_model_helpers import compile_source


class RecursiveReferenceLayoutIntegrationTests(unittest.TestCase):
    """Cover further projection, reads, writes, and deallocation from recursive reference fields."""

    @override
    def setUp(self) -> None:
        reset_jit_state()

    def test_recursive_reference_field_chain_reads_and_writes_target(self) -> None:
        _, ir = compile_source(
            """
            class Node:
                value: int64
                next: ref[Node]
                def __init__(self, value: int64):
                    self.value = value
                    self.next = None

            def main() -> int64:
                first = new Node(1)
                second = new Node(2)
                third = new Node(3)
                first.next = second
                second.next = third
                first.next.next.value = 9
                result = first.next.value * 10 + first.next.next.value
                del third
                del second
                del first
                return result
            """
        )
        self.assertEqual(
            jit_execute(link_support_into_module(ir), "recursive_refs"), 29
        )

    def test_rebound_reference_projects_and_updates_new_target(self) -> None:
        _, ir = compile_source(
            """
            class Node:
                value: int64
                def __init__(self, value: int64):
                    self.value = value

            def main() -> int64:
                first = new Node(1)
                second = new Node(2)
                current: ref[Node] = first
                current = second
                current.value = 7
                result = first.value * 10 + current.value
                del second
                del first
                return result
            """
        )
        self.assertEqual(
            jit_execute(link_support_into_module(ir), "rebound_ref_field"), 17
        )
