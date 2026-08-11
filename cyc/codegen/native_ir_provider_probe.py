"""提供 native LLVM IRBuilder capability 探针。"""

from __future__ import annotations

from cyc.codegen.native_ir_provider_contracts import NativeIRProbeReport
from cyc.lljit_loader import probe_lljit_native_ir_builder

__all__: list[str] = ["native_ir_builder_probe_report"]


def native_ir_builder_probe_report() -> NativeIRProbeReport:
    """返回 native LLVM C++ IRBuilder 的最小 capability 报告。"""

    try:
        probe_ir = probe_lljit_native_ir_builder()
    except (AttributeError, ModuleNotFoundError, OSError, RuntimeError) as error:
        # native loader 失败依赖平台、动态库及构建状态；探针将这些边界错误稳定转换为报告。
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
