"""组合 vref witness 与 type-object table 的 LLVM lowering 职责。"""

from __future__ import annotations

from cyc.codegen.vref_table_codegen_constructor_dispatch import (
    VrefTableCodegenConstructorDispatchMixin,
)
from cyc.codegen.vref_table_codegen_indexes_and_manifest import (
    VrefTableCodegenIndexesAndManifestMixin,
)
from cyc.codegen.vref_table_codegen_result_layout import (
    VrefTableCodegenResultLayoutMixin,
)
from cyc.codegen.vref_table_codegen_static_dispatch import (
    VrefTableCodegenStaticDispatchMixin,
)
from cyc.codegen.vref_table_codegen_target_lookup import (
    VrefTableCodegenTargetLookupMixin,
)
from cyc.codegen.vref_table_codegen_type_object_tables import (
    VrefTableCodegenTypeObjectTablesMixin,
)
from cyc.codegen.vref_table_codegen_vref_witness import (
    VrefTableCodegenVrefWitnessMixin,
)
from cyc.codegen.vref_wrappers import VrefWrapperCodegenMixin

__all__: list[str] = ["VrefTableCodegenMixin"]


class VrefTableCodegenMixin(
    VrefTableCodegenVrefWitnessMixin,
    VrefTableCodegenTypeObjectTablesMixin,
    VrefTableCodegenIndexesAndManifestMixin,
    VrefTableCodegenStaticDispatchMixin,
    VrefTableCodegenConstructorDispatchMixin,
    VrefTableCodegenResultLayoutMixin,
    VrefTableCodegenTargetLookupMixin,
    VrefWrapperCodegenMixin,
):
    """组合 VRef witness、type-object dispatch 与 result layout 表生成。"""
