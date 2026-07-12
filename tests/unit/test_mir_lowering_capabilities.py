"""MIR lowering 组合根 capability 校验测试。"""

from __future__ import annotations

import unittest

from cyc.mir.lower import MirLowerer
from cyc.mir.lowering_capabilities import (
    MirLoweringCapabilityError,
    validate_mir_lowering_capabilities,
)


class MirLoweringCapabilityTests(unittest.TestCase):
    """验证完整组合可启动，缺失安全关键能力时 fail-fast。"""

    def test_complete_lowerer_satisfies_required_capabilities(self) -> None:
        validate_mir_lowering_capabilities(MirLowerer())

    def test_missing_capabilities_fail_with_stable_diagnostic(self) -> None:
        with self.assertRaisesRegex(
            MirLoweringCapabilityError,
            "_canonical_type",
        ):
            validate_mir_lowering_capabilities(object())


if __name__ == "__main__":
    unittest.main()
