"""MIR cleanup ownership registration and storage lookup."""

from __future__ import annotations

from typing import Literal, cast

from cyc.hir.nodes import (
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirLiteral,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.hir.type_identity import semantic_types_equal
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.cleanup_contract import (
    AggregateCleanupMetadata,
    CleanupEntry,
    CleanupLoweringContext,
    init_array_elem_guard_flags,
    mir_hir_type,
    required_class_cleanup_metadata,
    required_current_block,
    required_current_function,
)
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirFunction, MirInstr, MirVar, Opcode

__all__: list[str] = ["CleanupOwnershipRegistrationLoweringMixin"]


def _ensure_array_elem_guard_state(
    host: FunctionLoweringHost,
    name: str,
    array_type: HirArrayType,
) -> tuple[MirVar, MirVar] | None:
    """Allocate or reuse per-element initialization bitmap and descriptor for local arrays undergoing in-place subscript replacement."""

    allocation = host._alloc_for_name(name)
    if allocation is None:
        return None
    if (
        name not in host._subscript_assigned_names
        and allocation.name not in host._array_elem_guard_state
    ):
        return None
    count = host._array_static_size_value(array_type)
    if count <= 0:
        return None
    existing = host._array_elem_guard_state.get(allocation.name)
    if existing is None:
        function = required_current_function(host._current_func)
        entry = function.entry_block or required_current_block(host._current_block)
        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        flags_type = HirArrayType(
            inner=bool_type, size=HirLiteral(value=count, kind="int")
        )
        desc_type = HirTupleType(
            elements=[HirRefType(inner=array_type), HirRefType(inner=flags_type)]
        )
        flags_alloc = function.new_var(f"{name}_elem_flags")
        flags_alloc.type = flags_type
        desc_alloc = function.new_var(f"{name}_guard_desc")
        desc_alloc.type = desc_type
        insert_idx = 0
        while insert_idx < len(entry.instructions):
            inst = entry.instructions[insert_idx]
            if not isinstance(inst, MirInstr) or inst.opcode != Opcode.ALLOCA:
                break
            insert_idx += 1
        entry.instructions.insert(
            insert_idx, MirInstr(opcode=Opcode.ALLOCA, dest=flags_alloc)
        )
        entry.instructions.insert(
            insert_idx + 1, MirInstr(opcode=Opcode.ALLOCA, dest=desc_alloc)
        )
        host._array_elem_guard_state[allocation.name] = (flags_alloc, desc_alloc)
        existing = (flags_alloc, desc_alloc)
    flags_alloc, desc_alloc = existing
    init_array_elem_guard_flags(
        required_current_function(host._current_func),
        required_current_block(host._current_block),
        allocation,
        flags_alloc,
        desc_alloc,
        array_type,
        count,
    )
    return existing


def _register_dynamic_owned_entry(
    host: FunctionLoweringHost,
    kind: Literal[
        "list",
        "dict",
        "set",
        "array",
        "variant",
        "tuple",
        "callable",
        "iterator",
        "dict_view",
        "type_object_owned_result",
    ],
    name: str,
    value_type: HirType | None,
    *,
    initialized: bool = True,
) -> bool:
    """Register a local slot on the dynamic cleanup stack if enabled for the current function."""

    if host._dynamic_cleanup_stack is None:
        return False
    allocation = host._alloc_for_name(name)
    if allocation is None:
        return False
    slot_var = host._dynamic_slot_var_for_alloc(allocation)
    if initialized:
        host._emit_dynamic_cleanup_push(
            ptr_var=allocation,
            kind=kind,
            hir_type=value_type,
            owns_heap=False,
            slot_var=slot_var,
        )
    if name.startswith("%") or not any(
        entry.kind == kind and entry.variable_name == name
        for entry in host._cleanup_vars
    ):
        host._cleanup_vars.append(CleanupEntry(kind, name, value_type))
    return True


def _register_guarded_aggregate_cleanup(
    host: FunctionLoweringHost,
    kind: Literal["tuple", "array", "variant"],
    name: str,
    value_type: HirType,
    *,
    initialized: bool = True,
) -> None:
    """Register an aggregate and initialize its runtime ownership flag across exception paths at entry."""
    if _register_dynamic_owned_entry(
        host, kind, name, value_type, initialized=initialized
    ):
        return
    flag = host._new_cleanup_owner_flag(name, initialized=initialized)
    host._cleanup_vars.append(
        CleanupEntry(kind, name, AggregateCleanupMetadata(value_type, flag))
    )


def _register_owned_storage(
    host: FunctionLoweringHost,
    name: str,
    value_type: HirType | None,
    *,
    initialized: bool,
) -> None:
    """Register cleanup metadata and class type_hint for an owned local or temp slot."""

    if value_type is None:
        return
    allocation = host._alloc_for_name(name)
    struct_hint = host._class_name_from_type(value_type)
    if (
        allocation is not None
        and struct_hint is not None
        and not host._is_ref_like_type(value_type)
    ):
        allocation.type_hint = struct_hint
    host._register_owned_container(name, value_type, initialized=initialized)
    host._register_owned_array(name, value_type, initialized=initialized)
    host._register_owned_variant(name, value_type, initialized=initialized)
    host._register_owned_tuple(name, value_type, initialized=initialized)
    host._register_owned_callable(name, value_type, initialized=initialized)
    host._register_owned_iterator(name, value_type, initialized=initialized)
    host._register_owned_dict_view(name, value_type, initialized=initialized)
    if initialized:
        host._register_owned_type_object_result(name, value_type)
    if struct_hint is not None and not host._is_ref_like_type(value_type):
        host._register_initialized_class_cleanup(
            name, struct_hint, initialized=initialized
        )


class CleanupOwnershipRegistrationLoweringMixin:
    """Register owned MIR storage to be released in reverse scope order."""

    _dynamic_cleanup_stack: MirVar | None = None

    def _alloc_for_name(self: CleanupLoweringContext, name: str) -> MirVar | None:
        allocation = self._var_map.get(name)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
        if allocation is not None:
            return allocation
        current_function = cast(MirFunction | None, self._current_func)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
        if current_function is None:
            return None
        return next(
            (local for local in current_function.locals if local.name == name),
            None,
        )

    def _alloc_for_cleanup_name(
        self: CleanupLoweringContext,
        name: str,
        expected_type: HirType | None,
    ) -> MirVar | None:
        allocation = self._alloc_for_name(name)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
        if self._cleanup_alloc_matches_type(allocation, expected_type):  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
            return allocation
        if name.startswith("%"):
            return allocation

        current_function = required_current_function(self._current_func)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
        # Entry parameter SSA values precede materialized slots in locals; cleanup must read the current slot first.
        for candidate_name in (f"%{name}_addr", f"%{name}"):
            for local in current_function.locals:
                if local.name == candidate_name and self._cleanup_alloc_matches_type(  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
                    local, expected_type
                ):
                    return local
        return allocation

    def _cleanup_alloc_matches_type(
        self: CleanupLoweringContext,
        allocation: MirVar | None,
        expected_type: HirType | None,
    ) -> bool:
        if allocation is None or expected_type is None:
            return True
        allocation_type = mir_hir_type(allocation)
        if allocation_type is None:
            return True
        return semantic_types_equal(
            self._canonical_type(allocation_type),  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
            self._canonical_type(expected_type),  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
        )

    def _register_owned_container(
        self: FunctionLoweringHost,
        name: str,
        value_type: HirType | None,
        *,
        initialized: bool = True,
    ) -> None:
        canonical_type = self._canonical_type(value_type)
        if isinstance(canonical_type, HirListType):
            if not _register_dynamic_owned_entry(
                self, "list", name, canonical_type, initialized=initialized
            ):
                self._cleanup_vars.append(CleanupEntry("list", name, canonical_type))
        elif isinstance(canonical_type, HirDictType):
            if not _register_dynamic_owned_entry(
                self, "dict", name, canonical_type, initialized=initialized
            ):
                self._cleanup_vars.append(CleanupEntry("dict", name, canonical_type))
        elif isinstance(canonical_type, HirSetType) and not _register_dynamic_owned_entry(
            self, "set", name, canonical_type, initialized=initialized
        ):
            self._cleanup_vars.append(CleanupEntry("set", name, canonical_type))

    def _register_owned_array(
        self: FunctionLoweringHost,
        name: str,
        value_type: HirType | None,
        *,
        initialized: bool = True,
    ) -> None:
        canonical_type = self._canonical_type(value_type)
        if isinstance(canonical_type, HirArrayType) and self._type_needs_cleanup(
            canonical_type
        ):
            guard = _ensure_array_elem_guard_state(self, name, canonical_type)
            if guard is not None:
                _, desc_alloc = guard
                allocation = self._alloc_for_name(name)
                if self._dynamic_cleanup_stack is not None and allocation is not None:
                    slot_var = self._dynamic_slot_var_for_alloc(allocation)
                    if initialized:
                        self._emit_dynamic_cleanup_push(
                            ptr_var=desc_alloc,
                            kind="array",
                            hir_type=canonical_type,
                            owns_heap=False,
                            guarded_elements=True,
                            slot_var=slot_var,
                        )
                    self._cleanup_vars.append(
                        CleanupEntry("array", name, canonical_type)
                    )
                    return
                _register_guarded_aggregate_cleanup(
                    self, "array", name, canonical_type, initialized=initialized
                )
                return
            if not initialized or self._owned_cleanup_may_unwind(canonical_type):
                _register_guarded_aggregate_cleanup(
                    self, "array", name, canonical_type, initialized=initialized
                )
            elif not _register_dynamic_owned_entry(
                self, "array", name, canonical_type, initialized=initialized
            ):
                self._cleanup_vars.append(CleanupEntry("array", name, canonical_type))

    def _register_owned_variant(
        self: FunctionLoweringHost,
        name: str,
        value_type: HirType | None,
        *,
        initialized: bool = True,
    ) -> None:
        canonical_type = self._canonical_type(value_type)
        if self._variant_needs_cleanup(canonical_type):
            if canonical_type is not None and (
                not initialized or self._owned_cleanup_may_unwind(canonical_type)
            ):
                _register_guarded_aggregate_cleanup(
                    self, "variant", name, canonical_type, initialized=initialized
                )
            elif not _register_dynamic_owned_entry(
                self, "variant", name, canonical_type, initialized=initialized
            ):
                self._cleanup_vars.append(CleanupEntry("variant", name, canonical_type))

    def _register_owned_tuple(
        self: FunctionLoweringHost,
        name: str,
        value_type: HirType | None,
        *,
        initialized: bool = True,
    ) -> None:
        canonical_type = self._canonical_type(value_type)
        if isinstance(canonical_type, HirTupleType) and self._tuple_needs_cleanup(
            canonical_type
        ):
            if not initialized or self._owned_cleanup_may_unwind(canonical_type):
                _register_guarded_aggregate_cleanup(
                    self, "tuple", name, canonical_type, initialized=initialized
                )
            elif not _register_dynamic_owned_entry(
                self, "tuple", name, canonical_type, initialized=initialized
            ):
                self._cleanup_vars.append(CleanupEntry("tuple", name, canonical_type))

    def _register_owned_callable(
        self: FunctionLoweringHost,
        name: str,
        value_type: HirType | None,
        *,
        initialized: bool = True,
    ) -> None:
        canonical_type = self._canonical_type(value_type)
        if isinstance(canonical_type, HirFuncType) and not _register_dynamic_owned_entry(
            self, "callable", name, canonical_type, initialized=initialized
        ):
            self._cleanup_vars.append(CleanupEntry("callable", name, canonical_type))

    def _register_owned_iterator(
        self: CleanupLoweringContext,
        name: str,
        value_type: HirType | None,
        *,
        initialized: bool = True,
    ) -> None:
        canonical_type = self._canonical_type(value_type)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
        if (
            self._is_list_iterator_type(canonical_type)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
            or self._is_hash_iterator_type(canonical_type)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
            or self._is_dict_view_iterator_type(canonical_type)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
        ) and not _register_dynamic_owned_entry(
            cast(FunctionLoweringHost, cast(object, self)),
            "iterator",
            name,
            canonical_type,
            initialized=initialized,
        ):
            self._cleanup_vars.append(CleanupEntry("iterator", name, canonical_type))  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract

    def _register_owned_dict_view(
        self: CleanupLoweringContext,
        name: str,
        value_type: HirType | None,
        *,
        initialized: bool = True,
    ) -> None:
        canonical_type = self._canonical_type(value_type)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
        if self._is_dict_view_type(canonical_type) and not _register_dynamic_owned_entry(  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
            cast(FunctionLoweringHost, cast(object, self)),
            "dict_view",
            name,
            canonical_type,
            initialized=initialized,
        ):
            self._cleanup_vars.append(CleanupEntry("dict_view", name, canonical_type))  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract

    def _register_uninitialized_owned_local(
        self: FunctionLoweringHost,
        name: str,
        value_type: HirType | None,
    ) -> None:
        """Register uninitialized cleanup metadata and class type_hint for cross-branch preallocated merge locals."""

        _register_owned_storage(self, name, value_type, initialized=False)

    def _register_owned_temp_slot(
        self: FunctionLoweringHost,
        name: str,
        value_type: HirType | None,
    ) -> None:
        """Register an initialized owned temporary storage slot for scope cleanup."""

        _register_owned_storage(self, name, value_type, initialized=True)

    def _register_owned_type_object_result(
        self: CleanupLoweringContext,
        name: str,
        value_type: HirType | None,
    ) -> None:
        if self._is_type_object_owned_result_type(value_type) and not _register_dynamic_owned_entry(  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
            cast(FunctionLoweringHost, cast(object, self)),
            "type_object_owned_result",
            name,
            None,
        ):
            self._cleanup_vars.append(  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
                CleanupEntry("type_object_owned_result", name, None)
            )

    def _is_type_object_owned_result_type(
        self: CleanupLoweringContext, value_type: HirType | None
    ) -> bool:
        canonical_type = self._canonical_type(value_type)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
        return (
            isinstance(canonical_type, HirUnresolvedType)
            and canonical_type.name == "__cy_type_object_owned_result"
        )

    def _variant_has_class_value_member(
        self: CleanupLoweringContext, value_type: HirType
    ) -> bool:
        canonical_type = self._canonical_type(value_type)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
        if not is_variant_family_type(canonical_type):
            return False
        variant_type = canonical_type
        return any(
            member_type.name in self._class_fields  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
            for member in variant_type.members
            if isinstance(
                member_type := self._canonical_type(member),  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
                HirUnresolvedType,
            )
        )

    def _variant_needs_cleanup(
        self: CleanupLoweringContext, value_type: HirType | None
    ) -> bool:
        canonical_type = self._canonical_type(value_type)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
        if not is_variant_family_type(canonical_type):
            return False
        variant_type = canonical_type
        return any(self._type_needs_cleanup(member) for member in variant_type.members)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract

    def _type_needs_cleanup(
        self: CleanupLoweringContext, value_type: HirType | None
    ) -> bool:
        canonical_type = self._canonical_type(value_type)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
        if canonical_type is None:
            return False
        if isinstance(canonical_type, HirUnresolvedType):
            return (
                canonical_type.name in self._class_fields  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
                or canonical_type.name in self._external_dependency_value_type_names  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
                or self._is_type_object_owned_result_type(canonical_type)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
                or self._is_list_iterator_type(canonical_type)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
                or self._is_hash_iterator_type(canonical_type)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
                or self._is_dict_view_iterator_type(canonical_type)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
            )
        if isinstance(
            canonical_type,
            (HirListType, HirDictType, HirSetType, HirFuncType),
        ):
            return True
        if isinstance(canonical_type, HirArrayType):
            return self._type_needs_cleanup(canonical_type.inner)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
        if isinstance(canonical_type, HirTupleType):
            return any(
                self._type_needs_cleanup(element) for element in canonical_type.elements  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
            )
        if is_variant_family_type(canonical_type):
            return self._variant_needs_cleanup(canonical_type)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
        return False

    def _tuple_needs_cleanup(
        self: CleanupLoweringContext, value_type: HirType | None
    ) -> bool:
        canonical_type = self._canonical_type(value_type)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
        return isinstance(canonical_type, HirTupleType) and any(
            self._type_needs_cleanup(element) for element in canonical_type.elements  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
        )

    def _tuple_member_needs_cleanup(
        self: CleanupLoweringContext, value_type: HirType | None
    ) -> bool:
        return self._type_needs_cleanup(value_type)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract

    def _discard_class_cleanup_for_var(
        self: CleanupLoweringContext, variable: MirVar
    ) -> None:
        had_entry = any(
            entry.kind == "class" and entry.variable_name == variable.name
            for entry in self._cleanup_vars  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
        )
        self._discard_class_cleanup_for_name(variable.name)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
        if had_entry:
            variable.mark_cleanup_resource_owned("class")

    def _discard_class_cleanup_for_name(
        self: CleanupLoweringContext, variable_name: str
    ) -> None:
        allocation = self._alloc_for_name(variable_name)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
        if allocation is not None:
            self._emit_dynamic_cleanup_deactivate_for_alloc(allocation)  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
        for index in range(len(self._cleanup_vars) - 1, -1, -1):  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
            entry = self._cleanup_vars[index]  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
            if entry.kind == "class" and entry.variable_name == variable_name:
                metadata = required_class_cleanup_metadata(entry)
                if (
                    metadata.initialized_flag is not None
                    and self._current_block.terminator is None  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
                ):
                    self._store_class_cleanup_initialized_flag(  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
                        metadata.initialized_flag, False
                    )
                del self._cleanup_vars[index]  # pyright: ignore[reportPrivateUsage]  # cleanup ownership fragment invokes shared lowering via narrow host contract
                return
