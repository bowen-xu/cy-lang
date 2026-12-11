"""Generate container cleanup for iterators and dict views."""

from __future__ import annotations

from typing import cast

from cyc.codegen.container_cleanup_contracts import (
    HEAP_ITERATOR_STORAGE_NAMES,
    HEAP_ITERATOR_TYPE_NAMES,
    ContainerCleanupIteratorType,
    ContainerCleanupMetadata,
    is_heap_iterator_type,
    iterator_type_layout,
    mir_var_from_operand,
    optional_container_cleanup_metadata,
    required_cleanup_operand,
)
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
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
from cyc.hir.type_identity import storage_abi_type_key
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import CleanupContainerKind
from cyc.mir.ir import MirInstr, MirVar
from cyc.vref_abi import abi_identity_hash

__all__: list[str] = ["ContainerCleanupIteratorViewsMixin"]


def _normalize_heap_iterator_type(hir_type: HirType) -> HirUnresolvedType:
    """Normalize ``*.iterator.storage`` to the corresponding ``*.iterator`` type."""

    if not isinstance(hir_type, HirUnresolvedType):
        raise TypeError(f"Expected heap iterator type, got: {hir_type}")
    if hir_type.name in HEAP_ITERATOR_TYPE_NAMES:
        return hir_type
    if hir_type.name in HEAP_ITERATOR_STORAGE_NAMES:
        normalized = HirUnresolvedType(name=hir_type.name.removesuffix(".storage"))
        normalized.iterator_metadata.inner = hir_type.iterator_metadata.inner
        normalized.iterator_metadata.key = hir_type.iterator_metadata.key
        normalized.iterator_metadata.value = hir_type.iterator_metadata.value
        return normalized
    raise TypeError(f"Unsupported heap iterator type: {hir_type}")


class ContainerCleanupIteratorViewsMixin:
    """Free the runtime container owned by iterators and dict views."""

    def _emit_dict_view_free(self: ContainerCleanupHost, instr: MirInstr) -> None:
        """Free the dict held by a dict view via its ownership slot."""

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

    def _is_heap_iterator_type(
        self: ContainerCleanupHost, hir_type: HirType | None
    ) -> bool:
        """Check whether the given HIR type is a heap-allocated reference-counted iterator."""

        return is_heap_iterator_type(hir_type)

    def _emit_iterator_retain_value(
        self: ContainerCleanupHost,
        iter_ptr: ContainerIRValueLike,
        hir_type: HirType,
    ) -> ContainerIRValueLike:
        """Increment the reference count of a non-null heap-allocated iterator control block and return the original handle (shared cursor)."""

        normalized = _normalize_heap_iterator_type(hir_type)
        iterator_layout = iterator_type_layout(normalized)
        storage_llvm = self._llvm_type(self._iterator_storage_type(iterator_layout))
        ptr_type = self._ptr_to(storage_llvm)
        typed_iter = self._bitcast(iter_ptr, ptr_type, name="iter_retain_typed")
        is_non_null = self._icmp_unsigned(
            "!=", typed_iter, self._null(ptr_type), name="iter_retain_nonnull"
        )
        current_func = self._current_function()
        retain_block = self._append_basic_block(current_func, "iter_retain")
        done_block = self._append_basic_block(current_func, "iter_retain_done")
        _ = self._cbranch(is_non_null, retain_block, done_block)
        self._position_at_end(retain_block)
        rc_slot = self._iterator_slot(typed_iter, 3, "iter_rc")
        rc = self._load(rc_slot, name="iter_rc")
        next_rc = self._add(rc, self._const_i64(1), name="iter_rc_inc")
        _ = self._store(next_rc, rc_slot)
        _ = self._branch(done_block)
        self._position_at_end(done_block)
        return iter_ptr

    def _retain_iterator_for_value_boundary(
        self: ContainerCleanupHost,
        iter_ptr: ContainerIRValueLike,
        hir_type: HirType,
        source_var: MirVar | None = None,
    ) -> ContainerIRValueLike:
        """Move owned iterator ownership or increment the shared reference count at value boundaries."""

        if (
            source_var is not None
            and source_var.owns_cleanup_resource("iterator")
            and not source_var.cleanup_ownership_was_moved("iterator")
        ):
            source_var.mark_cleanup_ownership_moved("iterator")
            return iter_ptr
        return self._emit_iterator_retain_value(iter_ptr, hir_type)

    def _emit_iterator_copy(
        self: ContainerCleanupHost, instr: MirInstr
    ) -> None:
        """Lower ``ITERATOR_COPY``: increment the reference count and mark the result as owned."""

        if instr.dest is None or instr.lhs is None:
            raise TypeError("ITERATOR_COPY requires destination and source operands")
        hir_type = (
            instr.rhs.value
            if instr.rhs is not None and isinstance(instr.rhs.value, HirType)
            else cast(HirType | None, instr.dest.type)
        )
        if hir_type is None:
            raise TypeError("ITERATOR_COPY requires resolved iterator type")
        value = self._get_operand(instr.lhs)
        retained = self._emit_iterator_retain_value(value, hir_type)
        _ = self._bind_mir_var(instr.dest, retained)
        instr.dest.mark_cleanup_resource_owned("iterator")

    def _iterator_dtor_for_type(
        self: ContainerCleanupHost,
        hir_type: HirType,
        *,
        metadata: ContainerCleanupMetadata | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRFunctionLike:
        """Return a ``void(i8*)`` iterator destructor wrapper with reference-count release and container destruction."""

        normalized = _normalize_heap_iterator_type(hir_type)
        iterator_layout = iterator_type_layout(normalized)
        kind, owned_container_type = self._iterator_container_cleanup_meta(
            iterator_layout
        )
        effective_meta: ContainerCleanupMetadata = (
            metadata.copy() if metadata is not None else ContainerCleanupMetadata()
        )
        if (
            callable_storage_abi is not None
            and "callable_storage_abi" not in effective_meta
        ):
            effective_meta["callable_storage_abi"] = callable_storage_abi
        meta_key = tuple(
            sorted(
                (k, repr(v))
                for k, v in effective_meta.items()
                if k not in {"type", "kind", "active_unwind"}
            )
        )
        identity = (
            f"{normalized.name}:{storage_abi_type_key(owned_container_type).stable_text()}:"
            f"{meta_key!r}"
        )
        name = (
            f"__cy_iterator_dtor_{abi_identity_hash(identity):016x}"
            + self._cleanup_variant_suffix()
        )
        existing = self._func_cache.get(name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)

        i8_ptr = self._ptr_to(self._int8)
        wrapper = self._create_function(name, self._void, [i8_ptr])
        self._set_linkage(wrapper, "internal")
        self._func_cache[name] = wrapper
        saved_builder = self._builder
        try:
            entry = self._append_basic_block(wrapper, "entry")
            self._set_codegen_builder(self._ir_builder_at(entry))
            raw_slot = self._function_args(wrapper)[0]
            raw_slot.name = "iter_slot_raw"
            storage_llvm = self._llvm_type(self._iterator_storage_type(iterator_layout))
            ptr_type = self._ptr_to(storage_llvm)
            slot = self._bitcast(raw_slot, self._ptr_to(ptr_type), name="iter_slot")
            raw_iter = self._load(slot, name="iter_ptr")
            typed_iter = self._bitcast(raw_iter, ptr_type, name="iter_typed")
            is_live = self._icmp_unsigned(
                "!=", typed_iter, self._null(ptr_type), name="iter_is_live"
            )
            release_block = self._append_basic_block(wrapper, "iter_release")
            destroy_block = self._append_basic_block(wrapper, "iter_destroy")
            free_container_block = self._append_basic_block(
                wrapper, "iterator_free"
            )
            done_block = self._append_basic_block(wrapper, "iter_done")
            _ = self._cbranch(is_live, release_block, done_block)

            self._position_at_end(release_block)
            # Clear the slot before decrementing the refcount so exception paths cannot double-free the same slot.
            _ = self._store(self._null(ptr_type), slot)
            rc_slot = self._iterator_slot(typed_iter, 3, "iter_rc")
            rc = self._load(rc_slot, name="iter_rc")
            next_rc = self._sub(rc, self._const_i64(1), name="iter_rc_dec")
            _ = self._store(next_rc, rc_slot)
            is_last = self._icmp_unsigned(
                "==", next_rc, self._const_i64(0), name="iter_is_last"
            )
            _ = self._cbranch(is_last, destroy_block, done_block)

            self._position_at_end(destroy_block)
            container = self._load_iterator_container(typed_iter)
            owned = self._load_iterator_i64_slot(typed_iter, 2, "iter_owned")
            # Free the control block first to avoid leaking it if underlying container destruction raises.
            dealloc = self._get_global("cy_dealloc")
            _ = self._call(
                dealloc,
                [self._bitcast(typed_iter, i8_ptr, name="iter_ctrl_raw")],
            )
            is_owned = self._icmp_unsigned(
                "!=", owned, self._const_i64(0), name="iter_is_owned"
            )
            _ = self._cbranch(is_owned, free_container_block, done_block)

            self._position_at_end(free_container_block)
            self._emit_container_free_value(
                container,
                kind,
                owned_container_type,
                **self._container_free_kwargs_from_meta(effective_meta),
            )
            _ = self._branch(done_block)

            self._position_at_end(done_block)
            _ = self._ret_void()
        finally:
            self._set_codegen_builder(saved_builder)
        return wrapper

    def _emit_iterator_free(self: ContainerCleanupHost, instr: MirInstr) -> None:
        """Release the iterator control block by reference count and free the owned container when the last owner exits."""

        metadata = optional_container_cleanup_metadata(
            instr.rhs.value if instr.rhs is not None else None
        )
        iterator_type = metadata.get("type")
        if iterator_type is None:
            return
        iter_operand = self._get_operand(required_cleanup_operand(instr.lhs))
        lhs_var = mir_var_from_operand(instr.lhs)
        if self._iterator_cleanup_operand_is_storage_slot(lhs_var, iter_operand):
            slot_arg = self._coerce_value_to_type(
                iter_operand, self._ptr_to(self._int8)
            )
        else:
            tmp_slot = self._alloca(
                ir_value_type(iter_operand), name="iter_free_tmp_slot"
            )
            _ = self._store(iter_operand, tmp_slot)
            slot_arg = self._coerce_value_to_type(tmp_slot, self._ptr_to(self._int8))
        dtor = self._iterator_dtor_for_type(iterator_type, metadata=metadata)
        _ = self._call(dtor, [slot_arg])

    def _iterator_cleanup_operand_is_storage_slot(
        self: ContainerCleanupHost,
        lhs_var: MirVar | None,
        iter_ptr: ContainerIRValueLike,
    ) -> bool:
        """Check whether the cleanup operand is still a stack slot holding the iterator value."""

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
        """Read the runtime container pointer held by iterator storage."""

        return self._load_iterator_raw_slot(iter_ptr, 0, "iterator_container")

    def _load_iterator_i64_slot(
        self: ContainerCleanupHost,
        iter_ptr: ContainerIRValueLike,
        index: int,
        name: str,
    ) -> ContainerIRValueLike:
        """Read the ``i64`` slot of iterator storage."""

        slot = self._iterator_slot(iter_ptr, index, name)
        return self._load(slot, name=name)

    def _load_iterator_raw_slot(
        self: ContainerCleanupHost,
        iter_ptr: ContainerIRValueLike,
        index: int,
        name: str,
    ) -> ContainerIRValueLike:
        """Read the raw pointer slot of iterator storage."""

        slot = self._iterator_slot(iter_ptr, index, name)
        return self._load(slot, name=name)

    def _iterator_slot(
        self: ContainerCleanupHost,
        iter_ptr: ContainerIRValueLike,
        index: int,
        name: str,
    ) -> ContainerIRValueLike:
        """Return the address of the specified field in iterator ABI storage."""

        return self._gep(
            iter_ptr,
            [self._const_i32(0), self._const_i32(index)],
            name=f"{name}_slot",
        )

    def _iterator_container_cleanup_meta(
        self: ContainerCleanupHost,
        iterator_type: ContainerCleanupIteratorType,
    ) -> tuple[CleanupContainerKind, HirType]:
        """Return the kind and HIR type of the runtime container owned by an iterator."""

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
        """Return the dict HIR type corresponding to a dict iterator/view layout."""

        if iterator_type.key is None or iterator_type.value is None:
            raise TypeError("dict iterator cleanup requires key/value types")
        return HirDictType(key=iterator_type.key, value=iterator_type.value)

    def _is_codegen_iterator_type(
        self: ContainerCleanupHost,
        iterator_type: HirType,
        name: str,
    ) -> bool:
        """Check whether an HIR type is the specified codegen iterator type."""

        return (
            isinstance(iterator_type, HirUnresolvedType) and iterator_type.name == name
        )

    def _dict_view_storage_type(
        self: ContainerCleanupHost,
        view_type: ContainerCleanupIteratorType,
    ) -> ContainerCleanupIteratorType:
        """Return the explicit storage HIR layout used by dict view cleanup."""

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
        """Return the explicit storage HIR layout used by iterator cleanup."""

        return ContainerCleanupIteratorType(
            name=f"{iterator_type.name}.storage",
            inner=iterator_type.inner,
            key=iterator_type.key,
            value=iterator_type.value,
        )
