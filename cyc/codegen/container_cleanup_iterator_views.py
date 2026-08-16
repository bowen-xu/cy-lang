"""生成 iterator 与 dict view 的容器 cleanup。"""

from __future__ import annotations

from typing import cast

from cyc.codegen.container_cleanup_contracts import (
    ContainerCleanupIteratorType,
    iterator_type_layout,
    mir_var_from_operand,
    optional_container_cleanup_metadata,
    required_cleanup_operand,
)
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRValueLike,
    ir_value_type,
    optional_ir_pointer_pointee,
)
from cyc.hir.nodes import (
    HirDictType,
    HirListType,
    HirSetType,
    HirType,
    HirUnresolvedType,
)
from cyc.mir.cleanup_contract import CleanupContainerKind
from cyc.mir.ir import MirInstr, MirVar

__all__: list[str] = ["ContainerCleanupIteratorViewsMixin"]


class ContainerCleanupIteratorViewsMixin:
    """释放 iterator 与 dict view 拥有的 runtime container。"""

    def _emit_dict_view_free(self: ContainerCleanupHost, instr: MirInstr) -> None:
        """按 ownership slot 释放 dict view 持有的 dict。"""

        metadata = optional_container_cleanup_metadata(
            instr.rhs.value if instr.rhs is not None else None
        )
        view_type = metadata.get("type")
        if view_type is None:
            return
        view_layout = iterator_type_layout(view_type)
        view_ptr = self._get_operand(required_cleanup_operand(instr.lhs))
        typed_view = self._bitcast(
            view_ptr,
            self._ptr_to(self._llvm_type(self._dict_view_storage_type(view_layout))),
            name="dict_view_cleanup",
        )
        owned = self._load_iterator_i64_slot(typed_view, 1, "dict_view_owned")
        is_owned = self._icmp_unsigned(
            "!=",
            owned,
            self._const_i64(0),
            name="dict_view_is_owned",
        )
        current_func = self._current_function()
        free_block = self._append_basic_block(current_func, "dict_view_free")
        done = self._append_basic_block(current_func, "dict_view_free_done")
        _ = self._cbranch(is_owned, free_block, done)

        self._position_at_end(free_block)
        dict_ptr = self._load_iterator_raw_slot(typed_view, 0, "dict_view_dict")
        if view_layout.key is None or view_layout.value is None:
            raise TypeError("dict view cleanup requires key/value layout metadata")
        self._emit_container_free_value(
            dict_ptr,
            "dict",
            HirDictType(key=view_layout.key, value=view_layout.value),
            **self._container_free_kwargs_from_meta(metadata),
        )
        _ = self._branch(done)
        self._position_at_end(done)

    def _emit_iterator_free(self: ContainerCleanupHost, instr: MirInstr) -> None:
        """按 ownership slot 释放 iterator 持有的 runtime container。"""

        metadata = optional_container_cleanup_metadata(
            instr.rhs.value if instr.rhs is not None else None
        )
        iterator_type = metadata.get("type")
        if iterator_type is None:
            return
        iterator_layout = iterator_type_layout(iterator_type)
        iter_ptr = self._get_operand(required_cleanup_operand(instr.lhs))
        lhs_var = mir_var_from_operand(instr.lhs)
        if self._iterator_cleanup_operand_is_storage_slot(lhs_var, iter_ptr):
            iter_ptr = self._load(iter_ptr, name="iterator_cleanup_value")
        typed_iter = self._bitcast(
            iter_ptr,
            self._ptr_to(self._llvm_type(self._iterator_storage_type(iterator_layout))),
            name="iterator_cleanup",
        )
        owned = self._load_iterator_i64_slot(typed_iter, 2, "iterator_owned")
        is_owned = self._icmp_unsigned(
            "!=",
            owned,
            self._const_i64(0),
            name="iterator_is_owned",
        )
        current_func = self._current_function()
        free_block = self._append_basic_block(current_func, "iterator_free")
        done = self._append_basic_block(current_func, "iterator_free_done")
        _ = self._cbranch(is_owned, free_block, done)

        self._position_at_end(free_block)
        container = self._load_iterator_container(typed_iter)
        kind, owned_container_type = self._iterator_container_cleanup_meta(
            iterator_layout
        )
        self._emit_container_free_value(
            container,
            kind,
            owned_container_type,
            **self._container_free_kwargs_from_meta(metadata),
        )
        _ = self._branch(done)
        self._position_at_end(done)

    def _iterator_cleanup_operand_is_storage_slot(
        self: ContainerCleanupHost,
        lhs_var: MirVar | None,
        iter_ptr: ContainerIRValueLike,
    ) -> bool:
        """判断 cleanup operand 是否仍是保存 iterator value 的 stack slot。"""

        lhs_type = cast(object, lhs_var.type) if lhs_var is not None else None
        if isinstance(lhs_type, HirType) and any(
            self._is_codegen_iterator_type(lhs_type, expected_name)
            for expected_name in (
                "list.iterator",
                "dict.iterator",
                "set.iterator",
                "dict.values.iterator",
                "dict.items.iterator",
                "tuple.iterator",
            )
        ):
            return True
        pointee = optional_ir_pointer_pointee(ir_value_type(iter_ptr))
        return pointee is not None and optional_ir_pointer_pointee(pointee) is not None

    def _load_iterator_container(
        self: ContainerCleanupHost,
        iter_ptr: ContainerIRValueLike,
    ) -> ContainerIRValueLike:
        """读取 iterator storage 持有的 runtime container pointer。"""

        return self._load_iterator_raw_slot(iter_ptr, 0, "iterator_container")

    def _load_iterator_i64_slot(
        self: ContainerCleanupHost,
        iter_ptr: ContainerIRValueLike,
        index: int,
        name: str,
    ) -> ContainerIRValueLike:
        """读取 iterator storage 的 ``i64`` slot。"""

        slot = self._iterator_slot(iter_ptr, index, name)
        return self._load(slot, name=name)

    def _load_iterator_raw_slot(
        self: ContainerCleanupHost,
        iter_ptr: ContainerIRValueLike,
        index: int,
        name: str,
    ) -> ContainerIRValueLike:
        """读取 iterator storage 的 raw pointer slot。"""

        slot = self._iterator_slot(iter_ptr, index, name)
        return self._load(slot, name=name)

    def _iterator_slot(
        self: ContainerCleanupHost,
        iter_ptr: ContainerIRValueLike,
        index: int,
        name: str,
    ) -> ContainerIRValueLike:
        """返回 iterator ABI storage 的指定字段地址。"""

        return self._gep(
            iter_ptr,
            [self._const_i32(0), self._const_i32(index)],
            name=f"{name}_slot",
        )

    def _iterator_container_cleanup_meta(
        self: ContainerCleanupHost,
        iterator_type: ContainerCleanupIteratorType,
    ) -> tuple[CleanupContainerKind, HirType]:
        """返回 iterator 拥有的 runtime container 种类与 HIR 类型。"""

        if self._is_codegen_iterator_type(iterator_type, "list.iterator"):
            if iterator_type.inner is None:
                raise TypeError("list iterator cleanup requires element type")
            return "list", HirListType(inner=iterator_type.inner)
        if self._is_codegen_iterator_type(iterator_type, "dict.iterator"):
            return "dict", self._dict_type_from_iterator(iterator_type)
        if self._is_codegen_iterator_type(iterator_type, "set.iterator"):
            if iterator_type.inner is None:
                raise TypeError("set iterator cleanup requires element type")
            return "set", HirSetType(inner=iterator_type.inner)
        if self._is_codegen_iterator_type(
            iterator_type, "dict.values.iterator"
        ) or self._is_codegen_iterator_type(iterator_type, "dict.items.iterator"):
            return "dict", self._dict_type_from_iterator(iterator_type)
        raise TypeError(f"Unsupported iterator cleanup type: {iterator_type}")

    def _dict_type_from_iterator(
        self: ContainerCleanupHost,
        iterator_type: ContainerCleanupIteratorType,
    ) -> HirDictType:
        """返回 dict iterator/view layout 对应的 dict HIR 类型。"""

        if iterator_type.key is None or iterator_type.value is None:
            raise TypeError("dict iterator cleanup requires key/value types")
        return HirDictType(key=iterator_type.key, value=iterator_type.value)

    def _is_codegen_iterator_type(
        self: ContainerCleanupHost,
        iterator_type: HirType,
        name: str,
    ) -> bool:
        """判断 HIR 类型是否为指定 codegen iterator 类型。"""

        return (
            isinstance(iterator_type, HirUnresolvedType) and iterator_type.name == name
        )

    def _dict_view_storage_type(
        self: ContainerCleanupHost,
        view_type: ContainerCleanupIteratorType,
    ) -> ContainerCleanupIteratorType:
        """返回 dict view cleanup 使用的显式 storage HIR layout。"""

        if view_type.name not in {"dict.values", "dict.items"}:
            raise TypeError(f"Unsupported dict view cleanup type: {view_type}")
        return ContainerCleanupIteratorType(
            name=f"{view_type.name}.view.storage",
            key=view_type.key,
            value=view_type.value,
        )

    def _iterator_storage_type(
        self: ContainerCleanupHost,
        iterator_type: ContainerCleanupIteratorType,
    ) -> ContainerCleanupIteratorType:
        """返回 iterator cleanup 使用的显式 storage HIR layout。"""

        return ContainerCleanupIteratorType(
            name=f"{iterator_type.name}.storage",
            inner=iterator_type.inner,
            key=iterator_type.key,
            value=iterator_type.value,
        )
