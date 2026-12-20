"""MIR block labels keep the lowest free suffix at a cost linear in the block count."""

from __future__ import annotations

import unittest
from collections.abc import Sequence
from typing import override

from cyc.mir.ir import MirBasicBlock, MirFunction

__all__: list[str] = ["BlockLabelTests"]


class _CountingBlocks(dict[str, MirBasicBlock]):
    """Count the label lookups a function performs while it creates blocks."""

    def __init__(self) -> None:
        super().__init__()
        self.lookups: int = 0

    @override
    def __contains__(self, key: object) -> bool:
        self.lookups += 1
        return super().__contains__(key)


class BlockLabelTests(unittest.TestCase):
    """Check label uniquing of ``MirFunction.new_block``."""

    def test_same_named_blocks_take_the_lowest_free_suffix(self) -> None:
        function = MirFunction(name="labels")
        function.blocks = _CountingBlocks()
        created: Sequence[str] = [function.new_block("pad").label for _ in range(12)]
        foreign = function.new_block("pad_20")
        self.assertEqual(foreign.label, "pad_20")

        expected = ["pad", *(f"pad_{index}" for index in range(1, 20))]
        self.assertEqual(list(created), expected[:12])
        following = [function.new_block("pad").label for _ in range(9)]
        # ``pad_20`` belongs to a caller that asked for that exact label, so the family skips it.
        self.assertEqual(following, [*expected[12:], "pad_21"])

    def test_label_lookup_grows_linearly_with_the_number_of_blocks(self) -> None:
        # The landing pads of nested expressions fill a function with blocks that share a
        # name. Searching for the lowest free suffix from 1 every time looks each earlier
        # block up once per new block; resuming after the last handed-out suffix looks each
        # block up a constant number of times.
        for count in (50, 400):
            with self.subTest(count=count):
                function = MirFunction(name="labels")
                function.blocks = _CountingBlocks()
                for _ in range(count):
                    _ = function.new_block("cleanup_next")
                self.assertLessEqual(function.blocks.lookups, 3 * count)


if __name__ == "__main__":
    unittest.main()
