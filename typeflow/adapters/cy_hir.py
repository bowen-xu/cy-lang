"""Concrete adapter from Cy HIR nodes into the independent TypeFlow model."""

from __future__ import annotations

from .cy_hir_adapter_part_01 import CyHIRAdapterPart01
from .cy_hir_adapter_part_02 import CyHIRAdapterPart02
from .cy_hir_adapter_part_03 import CyHIRAdapterPart03
from .cy_hir_adapter_part_04 import CyHIRAdapterPart04
from .cy_hir_adapter_part_05 import CyHIRAdapterPart05
from .cy_hir_adapter_part_06 import CyHIRAdapterPart06
from .cy_hir_adapter_part_07 import CyHIRAdapterPart07
from .cy_hir_adapter_part_08 import CyHIRAdapterPart08
from .cy_hir_adapter_part_09 import CyHIRAdapterPart09
from .cy_hir_adapter_part_10 import CyHIRAdapterPart10
from .cy_hir_context import IMPORT_ERROR, cy_hir_node_coverage, primitive_name


class CyHIRAdapter(
    CyHIRAdapterPart01,
    CyHIRAdapterPart02,
    CyHIRAdapterPart03,
    CyHIRAdapterPart04,
    CyHIRAdapterPart05,
    CyHIRAdapterPart06,
    CyHIRAdapterPart07,
    CyHIRAdapterPart08,
    CyHIRAdapterPart09,
    CyHIRAdapterPart10,
):
    """通过有界职责分片组合原有 CyHIRAdapter 行为。"""


__all__: list[str] = [
    "IMPORT_ERROR",
    "CyHIRAdapter",
    "cy_hir_node_coverage",
    "primitive_name",
]
