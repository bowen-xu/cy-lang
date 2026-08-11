"""实现 native IR provider 的 function 与 global symbol 职责。"""

from __future__ import annotations

from cyc.codegen.native_ir_provider_handles import (
    NativeIRCatchClause,
    NativeIRHandle,
    native_ir_pointer,
    require_native_ir_handle,
)
from cyc.codegen.native_ir_provider_host import NativeIRProviderHost

__all__: list[str] = ["NativeIRProviderFunctionsAndGlobalsMixin"]


class NativeIRProviderFunctionsAndGlobalsMixin(NativeIRProviderHost):
    """提供 native function、argument、global 与 linkage capability。"""

    def catch_clause(self, value: object) -> NativeIRCatchClause:
        """包装 landingpad catch clause value。"""

        return NativeIRCatchClause(require_native_ir_handle(value))

    def function(
        self,
        module: object,
        function_type: object,
        name: str,
    ) -> NativeIRHandle:
        """在 module 中创建 function 并登记 metadata-preserving lookup。"""

        function = self.native_call_handle(
            "lljit_cy_ir_function_create",
            native_ir_pointer(module),
            native_ir_pointer(function_type),
            name.encode("utf-8"),
            kind="value",
            class_names=("Function", "Value"),
        )
        self.remember_global(module, name, function)
        return function

    def function_args(self, function: object) -> tuple[NativeIRHandle, ...]:
        """返回 function 的 argument handles。"""

        pointer = native_ir_pointer(function)
        count = self.native_call_u64("lljit_cy_ir_function_arg_count", pointer)
        return tuple(
            self.native_call_handle(
                "lljit_cy_ir_function_arg",
                pointer,
                index,
                kind="value",
                class_names=("Argument", "Value"),
            )
            for index in range(count)
        )

    def function_arg_types(self, function: object) -> tuple[NativeIRHandle, ...]:
        """返回 function 参数类型 handles。"""

        pointer = native_ir_pointer(function)
        count = self.native_call_u64("lljit_cy_ir_function_arg_count", pointer)
        return tuple(
            self.native_call_handle(
                "lljit_cy_ir_function_arg_type",
                pointer,
                index,
                kind="type",
                class_names=None,
            )
            for index in range(count)
        )

    def function_return_type(self, function: object) -> NativeIRHandle:
        """返回 function 的返回类型 handle。"""

        return self.native_call_handle(
            "lljit_cy_ir_function_return_type",
            native_ir_pointer(function),
            kind="type",
            class_names=None,
        )

    def function_set_personality(
        self,
        function: object,
        personality: object,
    ) -> bool:
        """设置 zero-cost EH personality function。"""

        self.native_call_status(
            "lljit_cy_ir_function_set_personality",
            native_ir_pointer(function),
            native_ir_pointer(personality),
        )
        return True

    def function_add_attribute(self, function: object, attribute: str) -> None:
        """向 function 添加 LLVM string attribute。"""

        self.native_call_status(
            "lljit_cy_ir_function_add_attribute",
            native_ir_pointer(function),
            attribute.encode("utf-8"),
        )

    def global_variable(
        self,
        module: object,
        typ: object,
        name: str,
    ) -> NativeIRHandle:
        """创建 global variable 并登记 metadata-preserving lookup。"""

        global_value = self.native_call_handle(
            "lljit_cy_ir_global_variable_create",
            native_ir_pointer(module),
            native_ir_pointer(typ),
            name.encode("utf-8"),
            kind="value",
            class_names=("GlobalVariable", "Value"),
        )
        self.remember_global(module, name, global_value)
        return global_value

    def set_linkage(self, value: object, linkage: str) -> None:
        """设置 function 或 global 的 LLVM linkage。"""

        self.native_call_status(
            "lljit_cy_ir_value_set_linkage",
            native_ir_pointer(value),
            linkage.encode("utf-8"),
        )

    def set_global_constant(self, global_value: object, is_constant: bool) -> None:
        """设置 global variable 的 constant 标记。"""

        self.native_call_status(
            "lljit_cy_ir_global_set_constant",
            native_ir_pointer(global_value),
            int(is_constant),
        )

    def set_initializer(self, global_value: object, initializer: object) -> None:
        """设置 global variable initializer。"""

        self.native_call_status(
            "lljit_cy_ir_global_set_initializer",
            native_ir_pointer(global_value),
            native_ir_pointer(initializer),
        )
