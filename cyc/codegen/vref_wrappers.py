"""Compose identity, resolution, signature, and emission capabilities for vref witness wrappers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from cyc.codegen.vref_wrapper_codegen_actual_method_resolution import (
    VrefWrapperCodegenActualMethodResolutionMixin,
)
from cyc.codegen.vref_wrapper_codegen_defaults_and_signatures import (
    VrefWrapperCodegenDefaultsAndSignaturesMixin,
)
from cyc.codegen.vref_wrapper_codegen_host import VrefWrapperCodegenHost
from cyc.codegen.vref_wrapper_codegen_interface_identity import (
    VrefWrapperCodegenInterfaceIdentityMixin,
)
from cyc.codegen.vref_wrapper_codegen_type_keys_and_constants import (
    VrefWrapperCodegenTypeKeysAndConstantsMixin,
)
from cyc.codegen.vref_wrapper_codegen_wrapper_emission import (
    VrefWrapperCodegenWrapperEmissionMixin,
)

if TYPE_CHECKING:
    class _VrefWrapperCodegenHostBase:
        pass
else:
    _VrefWrapperCodegenHostBase = VrefWrapperCodegenHost

__all__: list[str] = ["VrefWrapperCodegenMixin"]


class VrefWrapperCodegenMixin(
    VrefWrapperCodegenInterfaceIdentityMixin,
    VrefWrapperCodegenWrapperEmissionMixin,
    VrefWrapperCodegenDefaultsAndSignaturesMixin,
    VrefWrapperCodegenActualMethodResolutionMixin,
    VrefWrapperCodegenTypeKeysAndConstantsMixin,
    _VrefWrapperCodegenHostBase,
):
    """Compose interface identity, wrapper emission, and concrete method matching."""
