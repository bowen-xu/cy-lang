"""封装 dict runtime set 调用所需的临时 storage。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.dict_container_host import DictContainerHost

if TYPE_CHECKING:
    class _DictContainerHostBase:
        pass
else:
    _DictContainerHostBase = DictContainerHost

__all__: list[str] = ["DictContainerRuntimeOperationsMixin"]


class _DictSetHost(Protocol):
    """声明 dict set helper 只消费的临时 storage 与 call 能力。"""

    def _emit_temp_ptr(
        self,
        value: ContainerIRValueLike,
        target_type: object,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _get_global(self, name: str) -> object: ...
    def _call(
        self,
        function: object,
        args: list[object],
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...

    def _emit_dict_set_with_key_ptr(
        self,
        dict_pointer: ContainerIRValueLike,
        key_pointer: ContainerIRValueLike,
        value: ContainerIRValueLike,
        value_type: object,
    ) -> None: ...


class DictContainerRuntimeOperationsMixin(_DictContainerHostBase):
    """把 retained key/value 写入 dict runtime storage。"""

    def _emit_dict_set(
        self: _DictSetHost,
        dict_pointer: ContainerIRValueLike,
        key: ContainerIRValueLike,
        value: ContainerIRValueLike,
        key_type: object,
        value_type: object,
    ) -> None:
        """为 key 建立临时地址并写入一个 dict entry。"""

        key_pointer = self._emit_temp_ptr(key, key_type, "dict_set_key")
        self._emit_dict_set_with_key_ptr(
            dict_pointer,
            key_pointer,
            value,
            value_type,
        )

    def _emit_dict_set_with_key_ptr(
        self: _DictSetHost,
        dict_pointer: ContainerIRValueLike,
        key_pointer: ContainerIRValueLike,
        value: ContainerIRValueLike,
        value_type: object,
    ) -> None:
        """复用现有 key 地址并写入一个 dict entry。"""

        value_pointer = self._emit_temp_ptr(value, value_type, "dict_set_value")
        function = self._get_global("cy_dict_set")
        _ = self._call(function, [dict_pointer, key_pointer, value_pointer])
