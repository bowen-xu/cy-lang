"""MIR lowering helpers for dict-view element materialization."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, override

from cyc.hir.nodes import HirDictType, HirType, HirUnresolvedType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:
    from cyc.mir.lower_host import LoweringHost

else:

    class LoweringHost(Protocol):
        """Static host placeholder not instantiated at runtime."""

__all__: list[str] = ["DictViewValueLoweringMixin"]


class DictViewValueLoweringHost(LoweringHost, Protocol):
    """Declare the host capabilities required to materialize dict view elements."""

    @property
    @override
    def _current_block(self) -> MirBasicBlock: ...
    @_current_block.setter
    def _current_block(self, value: MirBasicBlock) -> None: ...

    def _dict_view_key_type(self, view_type: HirUnresolvedType) -> HirType: ...

    def _dict_view_value_type(self, view_type: HirUnresolvedType) -> HirType: ...

    def _dict_value_callable_storage_abi(
        self,
        dict_var: MirVar,
        dict_callable_storage_abi: CallableStorageAbi | None,
    ) -> CallableStorageAbi | None: ...

    @override
    def _project_dict_value_callable_metadata(
        self,
        dict_var: MirVar | None,
        dict_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> dict[str, object]: ...

    def _apply_dict_value_callable_metadata(
        self,
        value: MirVar,
        value_type: HirType,
        **metadata: object,
    ) -> None: ...

    def _dict_value_callable_abi_for_clean_signature(
        self, dict_type: HirDictType
    ) -> str | None: ...

    def _dict_value_list_elem_callable_abi_for_clean_signature(
        self, dict_type: HirDictType
    ) -> str | None: ...


class DictViewValueLoweringMixin:
    """Lower dict-view keys, values and item tuples."""

    def _lower_dict_view_key(
        self: DictViewValueLoweringHost,
        dict_var: MirVar,
        key_type: HirType,
        idx_val: MirVar,
    ) -> MirVar:
        key_addr = self._current_func.new_var("dict_view_key_addr")
        key_addr.type = key_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(
                opcode=Opcode.DICT_KEY_ADDR,
                dest=key_addr,
                lhs=MirOperand(kind="var", value=dict_var),
                rhs=MirOperand(
                    kind="const",
                    value={"key_type": key_type, "index": idx_val},
                ),
            )
        )
        key_var = self._current_func.new_var("dict_view_key")
        key_var.type = key_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=key_var,
                lhs=MirOperand(kind="var", value=key_addr),
            )
        )
        return key_var

    def _lower_dict_view_value(
        self: DictViewValueLoweringHost,
        dict_var: MirVar,
        value_type: HirType,
        idx_val: MirVar,
    ) -> MirVar:
        dict_callable_storage_abi = dict_var.callable_storage_abi
        value_callable_storage_abi = self._dict_value_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            dict_var, dict_callable_storage_abi
        )
        value_metadata = self._project_dict_value_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            dict_var, dict_callable_storage_abi
        )
        value_addr = self._current_func.new_var("dict_view_value_addr")
        value_addr.type = value_type
        value_addr.callable_storage_abi = value_callable_storage_abi
        self._apply_dict_value_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            value_addr,
            value_type,
            **value_metadata,
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(
                opcode=Opcode.DICT_VALUE_ADDR,
                dest=value_addr,
                lhs=MirOperand(kind="var", value=dict_var),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "value_type": value_type,
                        "index": idx_val,
                        **value_metadata,
                        "callable_storage_abi": dict_callable_storage_abi,
                    },
                ),
            )
        )
        value_var = self._current_func.new_var("dict_view_value")
        value_var.type = value_type
        value_var.callable_storage_abi = value_callable_storage_abi
        self._apply_dict_value_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            value_var,
            value_type,
            **value_metadata,
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=value_var,
                lhs=MirOperand(kind="var", value=value_addr),
            )
        )
        return value_var

    def _dict_view_target_uses_clean_callable_value(
        self: DictViewValueLoweringHost,
        view_type: HirUnresolvedType,
        _target_type: HirType,
        source: str,
    ) -> bool:
        return (
            view_type.name in {"dict.values", "dict.items"}
            and source in {"value", "dict_value"}
            and self._dict_value_callable_abi_for_clean_signature(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
                HirDictType(
                    key=self._dict_view_key_type(view_type),  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
                    value=self._dict_view_value_type(view_type),  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
                )
            )
            == "clean"
        )

    def _dict_view_target_uses_clean_callable_list_value(
        self: DictViewValueLoweringHost,
        view_type: HirUnresolvedType,
        _target_type: HirType,
        source: str,
    ) -> bool:
        return (
            view_type.name in {"dict.values", "dict.items"}
            and source in {"value", "dict_value"}
            and self._dict_value_list_elem_callable_abi_for_clean_signature(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
                HirDictType(
                    key=self._dict_view_key_type(view_type),  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
                    value=self._dict_view_value_type(view_type),  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
                )
            )
            == "clean"
        )

    def _lower_dict_view_item_tuple(
        self: DictViewValueLoweringHost,
        key_var: MirVar,
        value_var: MirVar,
        key_type: HirType,
        value_type: HirType,
        iter_type: HirType,
    ) -> MirVar:
        iter_var = self._current_func.new_var("dict_view_item")
        iter_var.type = iter_type
        value_callable_storage_abi = value_var.callable_storage_abi
        iter_var.callable_storage_abi = (
            CallableStorageAbi.tuple((None, value_callable_storage_abi))
            if value_callable_storage_abi is not None
            else None
        )
        iter_var.tuple_elem_callable_abis = (None, value_var.callable_abi)
        iter_var.tuple_elem_ref_inner_callable_abis = (
            None,
            value_var.ref_inner_callable_abi,
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(opcode=Opcode.ALLOCA, dest=iter_var)
        )
        key_elem = self._current_func.new_var("dict_view_item_key")
        key_elem.type = key_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(
                opcode=Opcode.GEP,
                dest=key_elem,
                lhs=MirOperand(kind="var", value=iter_var),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=key_var),
                rhs=MirOperand(kind="var", value=key_elem),
            )
        )
        value_elem = self._current_func.new_var("dict_view_item_value")
        value_elem.type = value_type
        value_elem.callable_storage_abi = value_callable_storage_abi
        value_elem.callable_abi = value_var.callable_abi
        value_elem.ref_inner_callable_abi = value_var.ref_inner_callable_abi
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(
                opcode=Opcode.GEP,
                dest=value_elem,
                lhs=MirOperand(kind="var", value=iter_var),
                rhs=MirOperand(kind="const", value=1),
            )
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=value_var),
                rhs=MirOperand(kind="var", value=value_elem),
            )
        )
        return iter_var
