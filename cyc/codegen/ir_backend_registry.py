"""Default IR backend provider selection for Python codegen.

This is the only production module that should decide which transitional
producer provider backs ``LLVMIRFactoryMixin`` when no provider was injected.
Keeping the choice here makes the future C++/native producer switch a registry
change instead of a change in every codegen factory user.
"""

from __future__ import annotations

import os

from cyc.codegen.ir_backend_provider import IRBackendProvider


PRODUCER_BACKEND_ENV = "CY_LLJIT_PRODUCER_BACKEND"
_DEFAULT_BACKEND = "llvmlite"
_NATIVE_BACKEND_NAMES = frozenset({"native", "cpp", "c++"})


def selected_ir_backend_provider_name() -> str:
    """Return the configured default producer backend name."""

    return os.environ.get(PRODUCER_BACKEND_ENV, _DEFAULT_BACKEND).strip().lower() or _DEFAULT_BACKEND


def default_ir_backend_provider_cache_key() -> str:
    """Return the cache discriminator for the configured default provider."""

    name = selected_ir_backend_provider_name()
    if name == "llvmlite":
        return "llvmlite-ir-provider"
    if name in _NATIVE_BACKEND_NAMES:
        return "native-ir-provider"
    raise ValueError(
        f"unsupported {PRODUCER_BACKEND_ENV}={name!r}; expected 'llvmlite' or 'native'"
    )


def ir_backend_provider_capabilities() -> dict[str, object]:
    """Return a provider-selection report without instantiating the provider."""

    name = selected_ir_backend_provider_name()
    if name == "llvmlite":
        return {
            "available": True,
            "backend": "llvmlite",
            "cache_key": "llvmlite-ir-provider",
            "native_replacement": False,
            "missing": ["native_ir_provider"],
            "message": "default producer backend is still llvmlite.ir-backed",
            "env_var": PRODUCER_BACKEND_ENV,
        }
    if name in _NATIVE_BACKEND_NAMES:
        return {
            "available": False,
            "backend": name,
            "cache_key": "native-ir-provider",
            "native_replacement": False,
            "missing": ["native_ir_provider"],
            "message": "native/C++ producer backend is not implemented yet",
            "env_var": PRODUCER_BACKEND_ENV,
        }
    return {
        "available": False,
        "backend": name,
        "cache_key": None,
        "native_replacement": False,
        "missing": ["unsupported_producer_backend"],
        "message": f"unsupported {PRODUCER_BACKEND_ENV}={name!r}; expected 'llvmlite' or 'native'",
        "env_var": PRODUCER_BACKEND_ENV,
    }


def create_default_ir_backend_provider() -> IRBackendProvider:
    """Return the current default IR backend provider.

    The import stays lazy so importing codegen factories does not load
    ``llvmlite.ir``. The only remaining default provider is still llvmlite-backed;
    replacing this function is the producer-side migration cutover point.
    """

    name = selected_ir_backend_provider_name()
    if name == "llvmlite":
        from cyc.codegen.llvmlite_ir_provider import create_default_ir_backend_provider as create_llvmlite_provider

        return create_llvmlite_provider()
    if name in _NATIVE_BACKEND_NAMES:
        raise NotImplementedError(
            "native/C++ producer backend is not implemented yet; "
            "the remaining producer_codegen_llvmlite_ir_shim gate tracks this cutover"
        )

    raise ValueError(
        f"unsupported {PRODUCER_BACKEND_ENV}={name!r}; expected 'llvmlite' or 'native'"
    )
