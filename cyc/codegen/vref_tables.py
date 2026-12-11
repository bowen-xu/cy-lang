"""Compose LLVM lowering responsibilities for vref witness and type-object tables."""

from __future__ import annotations

from typing import TYPE_CHECKING

from cyc.codegen.vref_table_codegen_constructor_dispatch import (
    VrefTableCodegenConstructorDispatchMixin,
)
from cyc.codegen.vref_table_codegen_host import VrefTableCodegenHost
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

if TYPE_CHECKING:
    class _VrefTableCodegenHostBase:
        pass
else:
    _VrefTableCodegenHostBase = VrefTableCodegenHost

__all__: list[str] = ["VrefTableCodegenMixin"]


class VrefTableCodegenMixin(
    VrefTableCodegenVrefWitnessMixin,
    VrefTableCodegenTypeObjectTablesMixin,
    VrefTableCodegenIndexesAndManifestMixin,
    VrefTableCodegenStaticDispatchMixin,
    VrefTableCodegenConstructorDispatchMixin,
    VrefTableCodegenResultLayoutMixin,
    VrefTableCodegenTargetLookupMixin,
    _VrefTableCodegenHostBase,
    VrefWrapperCodegenMixin,
):
    """Compose VRef witness, type-object dispatch, and result layout table emission."""
