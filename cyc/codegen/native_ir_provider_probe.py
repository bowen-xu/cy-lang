"""Provide a native LLVM IRBuilder capability probe."""

from __future__ import annotations

from cyc.codegen.native_ir_provider_contracts import NativeIRProbeReport
from cyc.lljit_loader import probe_lljit_native_ir_builder

__all__: list[str] = ["native_ir_builder_probe_report"]


def native_ir_builder_probe_report() -> NativeIRProbeReport:
    """Return a minimal capability report for the native LLVM C++ IRBuilder."""

    try:
        probe_ir = probe_lljit_native_ir_builder()
    except (AttributeError, ModuleNotFoundError, OSError, RuntimeError) as error:
        # Native loader failures depend on platform, shared library, and build state; probe converts them into a stable report.
        return {
            "available": False,
            "ok": False,
            "message": f"{type(error).__name__}: {error}",
        }
    return {
        "available": True,
        "ok": "define i64 @main()" in probe_ir and "ret i64 42" in probe_ir,
        "message": "native C++ LLVM IRBuilder probe succeeded",
        "module_ir_bytes": len(probe_ir.encode("utf-8")),
    }
