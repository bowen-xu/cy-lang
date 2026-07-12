"""Native IR provider 的 calls_eh_and_fallback capability 分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.native_ir_provider import (
    IR_BACKEND_PROVIDER_MIGRATION_TARGETS,
    NativeIRProviderNotImplementedError,
    _IMPLEMENTED_METHODS,
    ctypes,
)

class _NativeIrProviderCallsEhAndFallback01:
    """封装 calls_eh_and_fallback 相关的 native provider 适配。"""

    def builder_call(self, builder, function, args, name: str = ""):
        arg_values = tuple(args)
        array = None
        if arg_values:
            array_type = ctypes.c_void_p * len(arg_values)
            array = array_type(*(ctypes.c_void_p(arg.ptr) for arg in arg_values))
        return self._call_handle(
            self._native.lljit_cy_ir_builder_call,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(function.ptr),
            array,
            len(arg_values),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_invoke(self, builder, function, args, normal_block, unwind_block, name: str = ""):
        arg_values = tuple(args)
        array = None
        if arg_values:
            array_type = ctypes.c_void_p * len(arg_values)
            array = array_type(*(ctypes.c_void_p(arg.ptr) for arg in arg_values))
        return self._call_handle(
            self._native.lljit_cy_ir_builder_invoke,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(function.ptr),
            array,
            len(arg_values),
            ctypes.c_void_p(normal_block.ptr),
            ctypes.c_void_p(unwind_block.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_landingpad(self, builder, typ, name: str = "", cleanup: bool = False):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_landingpad,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(typ.ptr),
            str(name).encode("utf-8"),
            1 if cleanup else 0,
            kind="value",
            class_names=("LandingPadInst", "Instruction", "Value"),
            supports_add_clause=True,
        )

    def builder_resume(self, builder, value):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_resume,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(value.ptr),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def __getattribute__(self, name: str):
        if name in IR_BACKEND_PROVIDER_MIGRATION_TARGETS and name not in _IMPLEMENTED_METHODS:
            return object.__getattribute__(self, "_unimplemented_method")(name)
        return object.__getattribute__(self, name)

    def _unimplemented_method(self, name: str):
        if name not in IR_BACKEND_PROVIDER_MIGRATION_TARGETS:
            raise AttributeError(name)

        def _unimplemented(*_args, **_kwargs):
            target = IR_BACKEND_PROVIDER_MIGRATION_TARGETS[name]
            raise NativeIRProviderNotImplementedError(
                f"native/C++ producer method {name!r} is not implemented yet; "
                f"planned LLVM C++ target: {target}"
            )

        return _unimplemented
