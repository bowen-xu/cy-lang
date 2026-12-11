"""Structure and phase-ordering tests for the HIR module inference orchestration collaborator."""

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
    """Record phase invocations observed by the module inference collaborator."""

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
    """Verify that module inference phases are driven in a stable order by an explicit collaborator."""

    def test_run_keeps_module_phase_order(self) -> None:
        """Even an empty module must install bindings first, then cache protocols, and finally check the monomorphization queue."""

        host = _RecordingHost()
        module = HirModule(name="orchestrator_test")

        result = ModuleInferenceOrchestrator(host).run(module)

        self.assertIs(module, result)
        self.assertEqual(["configure", "cache-protocol", "count-monomorphized"], host.events)


if __name__ == "__main__":
    _ = unittest.main()
