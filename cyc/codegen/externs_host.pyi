"""Declare static host capabilities consumed by the runtime extern declaration fragment."""

from collections.abc import Sequence
from typing import Protocol

__all__: list[str] = ["ExternDeclCodegenHost"]


class ExternDeclCodegenHost(Protocol):
    """Provide LLVM type/building capabilities required for runtime symbol declaration."""

    _double: object
    _float: object
    _int1: object
    _int8: object
    _int16: object
    _int32: object
    _int64: object
    _str_type: object
    _str_llvm_type: object
    _type_object_owned_result_type: object
    _type_object_result_layout_descriptor_type: object
    _void: object

    def _declare_externs(self) -> None: ...

    def _create_function(
        self,
        name: str,
        return_type: object,
        argument_types: Sequence[object] = (),
    ) -> object: ...
    def _fn_ptr_type(
        self, return_type: object, argument_types: Sequence[object]
    ) -> object: ...
    def _ptr_to(self, typ: object) -> object: ...
    def _struct_type(self, elements: Sequence[object]) -> object: ...
    def _set_str_llvm_type(self, value: object) -> None: ...
    def _declare_runtime_function(
        self,
        name: str,
        ret_type: object,
        arg_types: Sequence[object] = (),
    ) -> object: ...
    def _llvm_type_name(self, name: str) -> object: ...
    def _declare_memory_externs(self) -> None: ...
    def _declare_list_externs(self) -> None: ...
    def _declare_dict_externs(self) -> None: ...
    def _declare_set_externs(self) -> None: ...
    def _declare_eh_externs(self) -> None: ...
