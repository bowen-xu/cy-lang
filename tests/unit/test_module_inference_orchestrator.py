"""HIR 模块推断编排协作者的结构与阶段顺序测试。"""

from __future__ import annotations

import unittest

from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirModule,
    HirProtocol,
    HirType,
    HirTypeAlias,
)
from cyc.hir.semantic_analysis.module_inference import ModuleInferenceOrchestrator

__all__: list[str] = ["ModuleInferenceOrchestratorTests"]


class _RecordingHost:
    """记录模块推断协作者看到的阶段调用。"""

    def __init__(self) -> None:
        self.events: list[str] = []

    def configure_module_bindings(
        self,
        classes: dict[str, HirClass],
        type_aliases: dict[str, HirType],
        protocols: dict[str, HirProtocol],
        grounding: GroundingSpace,
        module_assigned: set[str],
    ) -> None:
        del classes, type_aliases, protocols, grounding, module_assigned
        self.events.append("configure")

    def mark_module_variable_assigned(self, name: str) -> None:
        del name
        self.events.append("mark-assigned")

    def resolve_module_type_alias(self, alias: HirTypeAlias) -> None:
        del alias
        self.events.append("resolve-alias")

    def infer_module_declaration(self, node: object) -> None:
        del node
        self.events.append("infer-declaration")

    def check_explicit_protocol_impls(self, cls: HirClass) -> None:
        del cls
        self.events.append("check-protocol")

    def cache_protocol_runtime_classes(self) -> None:
        self.events.append("cache-protocol")

    def monomorphized_function_count(self) -> int:
        self.events.append("count-monomorphized")
        return 0

    def monomorphized_function_at(self, index: int) -> HirFunction:
        raise AssertionError(f"unexpected monomorphized function index: {index}")

    def infer_monomorphized_function(self, func: HirFunction) -> None:
        del func
        self.events.append("infer-monomorphized")


class ModuleInferenceOrchestratorTests(unittest.TestCase):
    """验证模块推断阶段由显式协作者按稳定顺序驱动。"""

    def test_run_keeps_module_phase_order(self) -> None:
        """空模块也必须先安装绑定，再缓存协议，最后检查单态化队列。"""

        host = _RecordingHost()
        module = HirModule(name="orchestrator_test")

        result = ModuleInferenceOrchestrator(host).run(module)

        self.assertIs(module, result)
        self.assertEqual(["configure", "cache-protocol", "count-monomorphized"], host.events)


if __name__ == "__main__":
    _ = unittest.main()
