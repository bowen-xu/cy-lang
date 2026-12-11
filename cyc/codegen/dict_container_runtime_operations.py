"""Encapsulate the temporary storage required for dict runtime set calls."""

from __future__ import annotations

from typing import TYPE_CHECKING

from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.dict_container_host import DictContainerHost

if TYPE_CHECKING:
    class _DictContainerHostBase:
        pass
else:
    _DictContainerHostBase = DictContainerHost

__all__: list[str] = ["DictContainerRuntimeOperationsMixin"]


class DictContainerRuntimeOperationsMixin(_DictContainerHostBase):
    """Write a retained key/value into dict runtime storage."""

    def _emit_dict_set(
        self: DictContainerHost,
        dict_pointer: ContainerIRValueLike,
        key: ContainerIRValueLike,
        value: ContainerIRValueLike,
        key_type: object,
        value_type: object,
    ) -> None:
        """Stage a temporary address for the key and write a dict entry."""

        key_pointer = self._emit_temp_ptr(key, key_type, "dict_set_key")
        self._emit_dict_set_with_key_ptr(
            dict_pointer,
            key_pointer,
            value,
            value_type,
        )

    def _emit_dict_set_with_key_ptr(
        self: DictContainerHost,
        dict_pointer: ContainerIRValueLike,
        key_pointer: ContainerIRValueLike,
        value: ContainerIRValueLike,
        value_type: object,
    ) -> None:
        """Reuse an existing key address and write a dict entry."""

        value_pointer = self._emit_temp_ptr(value, value_type, "dict_set_value")
        function = self._get_global("cy_dict_set")
        _ = self._call(function, [dict_pointer, key_pointer, value_pointer])
