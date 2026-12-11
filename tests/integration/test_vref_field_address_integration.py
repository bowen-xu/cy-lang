"""Verify constructing a vref from a class subobject preserves the original address."""

from __future__ import annotations

import unittest
from typing import override

from cyc.support import jit_execute, link_support_into_module, reset_jit_state
from tests.integration.ref_model_helpers import compile_source


class VrefFieldAddressIntegrationTests(unittest.TestCase):
    """Verify dynamic dispatch on field vref and writes back to the original object."""

    @override
    def setUp(self) -> None:
        reset_jit_state()

    def test_returned_field_vref_updates_original_field(self) -> None:
        _, ir = compile_source(
            """
            class Product:
                @interface
                def update(self, value: int64) -> int64: ...
                @interface
                def get(self) -> int64: ...

            class Item(Product):
                value: int64
                def __init__(self, value: int64):
                    self.value = value
                def update(self, value: int64) -> int64:
                    self.value = value
                    return self.value
                def get(self) -> int64:
                    return self.value

            class Holder:
                item: Item
                def __init__(self):
                    self.item = Item(3)
                def get_item(self) -> vref[Product]:
                    return vref[Product](self.item)

            def main() -> int64:
                holder = Holder()
                product = holder.get_item()
                product.update(7)
                return holder.item.value * 10 + product.get()
            """
        )
        self.assertEqual(jit_execute(link_support_into_module(ir), "field_vref"), 77)

    def test_vref_to_list_element_updates_the_element(self) -> None:
        _, ir = compile_source(
            """
            class Product:
                @interface
                def update(self, value: int64) -> int64: ...

            class Item(Product):
                value: int64
                def __init__(self, value: int64):
                    self.value = value
                def update(self, value: int64) -> int64:
                    self.value = value
                    return self.value

            def main() -> int64:
                items: list[Item] = [Item(3)]
                product = vref[Product](items[0])
                product.update(8)
                return items[0].value
            """
        )
        self.assertEqual(
            jit_execute(link_support_into_module(ir), "list_element_vref"), 8
        )
