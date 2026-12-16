"""LLVM lowering helpers for Cy ``vref[T]`` values."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, cast, override

from cyc.codegen.container_runtime_contracts import (
    ContainerIRPhiLike,
    ContainerIRValueLike,
)
from cyc.codegen.vref_table_codegen_contracts import (
    mir_instruction_dest,
    required_mir_var_hir_type,
)
from cyc.codegen.vref_table_codegen_host import VrefTableCodegenHost
from cyc.codegen.vref_tables import VrefTableCodegenMixin
from cyc.codegen.vref_wrapper_codegen_contracts import VrefIRValueLike
from cyc.hir.nodes import HirFunction, HirType
from cyc.mir.callable_storage_abi import clean_callable_storage_abi_for_type
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.vref_abi import abi_identity_hash

if TYPE_CHECKING:

    class _VrefCodegenHost(
        VrefTableCodegenHost,
        Protocol,
    ):
        """Declare composite codegen capabilities consumed by vref instruction fragments."""

        _int1: object

        def _emit_vref_instr(self, instr: MirInstr) -> bool: ...

        def _and_(
            self, left: object, right: object, *, name: str = ""
        ) -> ContainerIRValueLike: ...

        def _or_(
            self, left: object, right: object, *, name: str = ""
        ) -> ContainerIRValueLike: ...

        def _phi(self, typ: object, *, name: str = "") -> ContainerIRPhiLike: ...

        def _select(
            self,
            condition: object,
            true_value: object,
            false_value: object,
            *,
            name: str = "",
        ) -> ContainerIRValueLike: ...

        def _trap_if_false(self, condition: object, label: str) -> None: ...

        def _trap_if_null(self, value: object, label: str) -> None: ...

        def _llvm_type_for_mir_var(self, variable: MirVar) -> object: ...

        def _const_i1(self, value: bool | int) -> ContainerIRValueLike: ...

        def _mark_unsigned(self, value: object, hir_type: HirType | None) -> None: ...

        def _class_pointer_adjustment_field_index(
            self,
            actual_name: str | None,
            target_name: str | None,
        ) -> int: ...

        def _emit_vref_construct(self, instr: MirInstr) -> None: ...
        @override
        def _emit_type_object_owned_result_vref(self, instr: MirInstr) -> None: ...
        def _emit_vref_call(self, instr: MirInstr) -> None: ...
        def _emit_vref_type_check(
            self, instr: MirInstr, vref_value: object, meta: dict[str, object]
        ) -> None: ...
        def _emit_vref_extract_type_id(
            self, instr: MirInstr, vref_value: object
        ) -> None: ...
        def _emit_vref_extract_raw_object(
            self, instr: MirInstr, vref_value: object
        ) -> None: ...
        def _emit_vref_method_ptr(
            self, instr: MirInstr, vref_value: object, meta: dict[str, object]
        ) -> None: ...
        def _emit_vref_extract_object(
            self, instr: MirInstr, vref_value: object, meta: dict[str, object]
        ) -> None: ...
        def _vref_type_id_match(
            self, actual_type_id: object, expected_type_ids: object
        ) -> object: ...
        def _vtable_pointer_for_target_and_type_id(
            self, target_name: str, actual_type_id: object
        ) -> object: ...
        def _populate_vref_witness_lookup_candidates(self, target_name: str) -> None: ...
        def _adjust_class_pointer_by_type_id(
            self,
            obj_ptr: VrefIRValueLike,
            actual_type_id: object,
            target_name: str,
        ) -> VrefIRValueLike: ...
        def _emit_vref_dynamic_call(
            self, instr: MirInstr, vref_value: object, meta: dict[str, object]
        ) -> None: ...
        def _vref_table_slots(
            self, vtable_ptr: object, *, clean: bool, name: str
        ) -> object: ...
        def _vref_table_type_id(self, vtable: object, *, name: str) -> object: ...

    class _VrefCodegenHostBase(_VrefCodegenHost, Protocol):
        """Allow vref mixins to directly inherit their composition contract during static checking."""

else:
    _VrefCodegenHost = object
    _VrefCodegenHostBase = object

if TYPE_CHECKING:
    VrefCodegenHost = _VrefCodegenHost
else:
    VrefCodegenHost = object

__all__: list[str] = ["VrefCodegenHost", "VrefCodegenMixin"]


def _metadata_hir_type(meta: dict[str, object], key: str) -> HirType | None:
    """Read the HIR type fixed during lowering from the MIR vref payload."""

    value = meta.get(key)
    if value is None or isinstance(value, HirType):
        return value
    raise TypeError(f"vref metadata {key!r} requires a HIR type")


def _instruction_metadata(instr: MirInstr) -> dict[str, object]:
    """Read structured MIR metadata of a vref instruction."""

    if instr.rhs is None or not isinstance(instr.rhs.value, dict):
        return {}
    # MIR operands intentionally carry opaque payloads; narrow that boundary once.
    return cast(dict[str, object], instr.rhs.value)


def _vref_call_arguments(meta: dict[str, object]) -> tuple[MirVar, ...]:
    """Read resolved MIR argument variables in a dynamic vref call."""

    raw_values = meta.get("args", ())
    if not isinstance(raw_values, (list, tuple)):
        raise TypeError("vref call args must contain MIR variables")
    values: tuple[object, ...] = tuple(
        cast(list[object] | tuple[object, ...], raw_values)
    )
    if not all(isinstance(value, MirVar) for value in values):
        raise TypeError("vref call args must contain MIR variables")
    return cast(tuple[MirVar, ...], values)


# The vref host is fully implemented by the composition root.
class VrefCodegenMixin(  # pyright: ignore[reportImplicitAbstractClass]
    VrefTableCodegenMixin,
    _VrefCodegenHostBase,
):
    """Lower MIR vref construction, dynamic calls, and unsafe casts."""

    @override
    def _emit_vref_instr(self, instr: MirInstr) -> bool:
        if instr.opcode == Opcode.VREF_CONSTRUCT:
            self._emit_vref_construct(instr)
            return True
        if instr.opcode == Opcode.TYPE_OBJECT_OWNED_RESULT_VREF:
            self._emit_type_object_owned_result_vref(instr)
            return True
        if instr.opcode == Opcode.VREF_CALL:
            self._emit_vref_call(instr)
            return True
        return False

    @override
    def _emit_vref_construct(self, instr: MirInstr) -> None:
        destination = mir_instruction_dest(instr)
        obj = self._get_operand(instr.lhs)
        meta = _instruction_metadata(instr)
        target_name = self._type_name(_metadata_hir_type(meta, "target_type"))
        actual_name = (
            self._type_name(_metadata_hir_type(meta, "actual_type")) or target_name
        )
        if target_name is None or actual_name is None:
            raise TypeError("vref construction requires class target and actual types")
        obj_ptr = self._coerce_value_to_type(obj, self._ptr_to(self._int8))
        vtable = self._vtable_pointer(target_name, actual_name)
        value = self._null(self._vref_type)
        value = self._insert_value(
            value, obj_ptr, 0, name=f"{destination.name.strip('%')}_obj"
        )
        value = self._insert_value(value, vtable, 1, name=destination.name.strip("%"))
        _ = self._bind_mir_var(destination, value)

    @override
    def _emit_type_object_owned_result_vref(self, instr: MirInstr) -> None:
        destination = mir_instruction_dest(instr)
        owned_result = self._get_operand(instr.lhs)
        meta = _instruction_metadata(instr)
        target_name = self._type_name(_metadata_hir_type(meta, "target_type"))
        if target_name is None:
            raise TypeError("owned type-object result vref view requires target type")
        obj_ptr = self._type_object_owned_result_field_value(
            owned_result,
            "data",
            name=f"{destination.name.strip('%')}_owned_data",
        )
        actual_type_id = self._type_object_owned_result_field_value(
            owned_result,
            "actual_type_id",
            name=f"{destination.name.strip('%')}_actual_type_id",
        )
        self._trap_if_null(obj_ptr, "null_type_object_owned_result_data")
        vtable_ptr = self._vtable_pointer_for_target_and_type_id(
            target_name, actual_type_id
        )
        value = self._null(self._vref_type)
        value = self._insert_value(
            value,
            self._coerce_value_to_type(obj_ptr, self._ptr_to(self._int8)),
            0,
            name=f"{destination.name.strip('%')}_obj",
        )
        value = self._insert_value(
            value, vtable_ptr, 1, name=destination.name.strip("%")
        )
        _ = self._bind_mir_var(destination, value)

    @override
    def _emit_vref_call(self, instr: MirInstr) -> None:
        vref_value = self._get_operand(instr.lhs)
        meta = _instruction_metadata(instr)
        if "check_type_id" in meta or "check_type_ids" in meta:
            self._emit_vref_type_check(instr, vref_value, meta)
            return
        if meta.get("extract_type_id"):
            self._emit_vref_extract_type_id(instr, vref_value)
            return
        if meta.get("extract_raw_object"):
            self._emit_vref_extract_raw_object(instr, vref_value)
            return
        if meta.get("extract_method_ptr"):
            self._emit_vref_method_ptr(instr, vref_value, meta)
            return
        if meta.get("extract_object"):
            self._emit_vref_extract_object(instr, vref_value, meta)
            return

        self._emit_vref_dynamic_call(instr, vref_value, meta)

    @override
    def _emit_vref_type_check(
        self, instr: MirInstr, vref_value: object, meta: dict[str, object]
    ) -> None:
        destination = mir_instruction_dest(instr)
        obj_ptr = self._extract_value(vref_value, 0, name="vref_match_obj")
        vtable_ptr = self._extract_value(vref_value, 1, name="vref_match_table")
        has_obj = self._icmp_unsigned(
            "!=", obj_ptr, self._null(obj_ptr.type), name="vref_match_has_obj"
        )
        has_table = self._icmp_unsigned(
            "!=", vtable_ptr, self._null(vtable_ptr.type), name="vref_match_has_table"
        )
        has_ref = self._and_(has_obj, has_table, name="vref_match_has_ref")

        fn = self._current_function()
        load_block = self._append_basic_block(fn, "vref_match_type_load")
        done_block = self._append_basic_block(fn, "vref_match_type_done")
        current = self._current_block()
        _ = self._cbranch(has_ref, load_block, done_block)

        self._position_at_end(load_block)
        vtable = self._load(vtable_ptr, name="vref_match_table_value")
        actual_type_id = self._vref_table_type_id(vtable, name="vref_cast_type_id")
        expected_type_ids = meta.get("check_type_ids")
        if expected_type_ids is None:
            expected_type_ids = [meta["check_type_id"]]
        is_match = self._vref_type_id_match(actual_type_id, expected_type_ids)
        _ = self._branch(done_block)
        load_block = self._current_block()

        self._position_at_end(done_block)
        result = self._phi(self._int1, name=destination.name.strip("%"))
        result.add_incoming(self._const_i1(False), current)
        result.add_incoming(is_match, load_block)
        _ = self._bind_mir_var(destination, result)

    @override
    def _emit_vref_extract_type_id(
        self, instr: MirInstr, vref_value: object
    ) -> None:
        destination = mir_instruction_dest(instr)
        obj_ptr = self._extract_value(vref_value, 0, name="vref_type_obj")
        vtable_ptr = self._extract_value(vref_value, 1, name="vref_type_table")
        self._trap_if_null(obj_ptr, "null_vref_type")
        self._trap_if_null(vtable_ptr, "null_vref_type_table")
        vtable = self._load(vtable_ptr, name="vref_type_table_value")
        actual_type_id = self._vref_table_type_id(
            vtable, name=destination.name.strip("%")
        )
        _ = self._bind_mir_var(destination, actual_type_id)

    @override
    def _emit_vref_extract_raw_object(
        self, instr: MirInstr, vref_value: object
    ) -> None:
        destination = mir_instruction_dest(instr)
        obj_ptr = self._extract_value(vref_value, 0, name=destination.name.strip("%"))
        vtable_ptr = self._extract_value(vref_value, 1, name="vref_obj_table")
        self._trap_if_null(obj_ptr, "null_vref_obj")
        self._trap_if_null(vtable_ptr, "null_vref_table")
        _ = self._bind_mir_var(
            destination, self._coerce_value_to_type(obj_ptr, self._ptr_to(self._int8))
        )

    @override
    def _emit_vref_method_ptr(
        self, instr: MirInstr, vref_value: object, meta: dict[str, object]
    ) -> None:
        method = meta.get("method")
        clean_abi = meta.get("vref_abi") == "clean"
        if not isinstance(method, HirFunction):
            raise TypeError(
                "vref method pointer extraction requires resolved method metadata"
            )
        if not clean_abi:
            raise TypeError(
                "legacy vref method pointer extraction is not supported; use clean vref ABI"
            )
        destination = mir_instruction_dest(instr)
        method_index = self._vref_method_index(
            method, _metadata_hir_type(meta, "target_type")
        )
        vtable_ptr = self._extract_value(vref_value, 1, name="vref_fn_table")
        self._trap_if_null(vtable_ptr, "null_vref_table")
        slots_ptr = self._vref_table_slots(
            vtable_ptr,
            clean=True,
            name="vref_clean_slots",
        )
        slot = self._gep(slots_ptr, [self._const_i32(method_index)], name="vref_slot")
        erased_fn = self._load(slot, name="vref_fn_erased")
        concrete_fn_type = self._vref_clean_wrapper_function_type(method)
        fn = self._bitcast(
            erased_fn, self._ptr_to(concrete_fn_type), name=destination.name.strip("%")
        )
        _ = self._bind_mir_var(destination, fn)

    @override
    def _emit_vref_extract_object(
        self, instr: MirInstr, vref_value: object, meta: dict[str, object]
    ) -> None:
        destination = mir_instruction_dest(instr)
        obj_ptr = self._extract_value(vref_value, 0, name=destination.name.strip("%"))
        vtable_ptr = self._extract_value(vref_value, 1, name="vref_cast_vtable")
        self._trap_if_null(obj_ptr, "null_vref_cast")
        self._trap_if_null(vtable_ptr, "null_vref_cast_table")
        expected_type_ids = meta.get("target_type_ids")
        if expected_type_ids is None and meta.get("target_type_id") is not None:
            expected_type_ids = [meta["target_type_id"]]
        target_name = self._type_name(_metadata_hir_type(meta, "target_type"))
        actual_type_id = None
        if expected_type_ids is not None:
            vtable = self._load(vtable_ptr, name="vref_cast_table_value")
            actual_type_id = self._vref_table_type_id(vtable, name="vref_cast_type_id")
            is_match = self._vref_type_id_match(actual_type_id, expected_type_ids)
            self._trap_if_false(is_match, "bad_vref_cast")
        if target_name is not None:
            if actual_type_id is None:
                vtable = self._load(vtable_ptr, name="vref_cast_table_value")
                actual_type_id = self._vref_table_type_id(
                    vtable, name="vref_cast_type_id"
                )
            obj_ptr = self._adjust_class_pointer_by_type_id(
                obj_ptr, actual_type_id, target_name
            )
        target_type = self._llvm_type_for_mir_var(destination)
        _ = self._bind_mir_var(
            destination,
            self._coerce_value_to_type(obj_ptr, target_type),
        )

    @override
    def _vref_type_id_match(
        self, actual_type_id: object, expected_type_ids: object
    ) -> object:
        if not isinstance(expected_type_ids, (list, tuple)):
            raise TypeError("vref expected type ids must be a sequence")
        raw_type_ids = cast(list[int] | tuple[int, ...], expected_type_ids)
        expected = [int(type_id) for type_id in raw_type_ids]
        if not expected:
            return self._const_i1(False)
        result = self._icmp_unsigned(
            "==",
            actual_type_id,
            self._const_i64(expected[0]),
            name="vref_cast_type_match",
        )
        for type_id in expected[1:]:
            next_match = self._icmp_unsigned(
                "==",
                actual_type_id,
                self._const_i64(type_id),
                name="vref_cast_type_match",
            )
            result = self._or_(result, next_match, name="vref_cast_type_match_any")
        return result

    @override
    def _vtable_pointer_for_target_and_type_id(
        self, target_name: str, actual_type_id: object
    ) -> object:
        self._populate_vref_witness_lookup_candidates(target_name)
        vtable_ptr_type = self._ptr_to(self._vtable_type)
        entry_ptr_global, count_global = self._ensure_vref_witness_lookup_globals()
        entries = self._load(entry_ptr_global, name="vref_witness_lookup_entries")
        entries = self._bitcast(
            entries,
            self._ptr_to(self._vref_witness_lookup_entry_type),
            name="vref_witness_lookup_entries_typed",
        )
        entry_count = self._load(count_global, name="vref_witness_lookup_count")
        result_slot = self._alloca(vtable_ptr_type, name="vref_witness_lookup_result")
        _ = self._store(self._null(vtable_ptr_type), result_slot)
        index_slot = self._alloca(self._int64, name="vref_witness_lookup_index")
        _ = self._store(self._const_i64(0), index_slot)

        fn = self._current_function()
        scan_block = self._append_basic_block(fn, "vref_witness_lookup_scan")
        check_block = self._append_basic_block(fn, "vref_witness_lookup_check")
        next_block = self._append_basic_block(fn, "vref_witness_lookup_next")
        found_block = self._append_basic_block(fn, "vref_witness_lookup_found")
        trap_block = self._append_basic_block(fn, "bad_type_object_owned_result_vref")
        done_block = self._append_basic_block(fn, "vref_witness_lookup_done")
        _ = self._branch(scan_block)

        self._position_at_end(scan_block)
        index = self._load(index_slot, name="vref_witness_lookup_index_value")
        has_entry = self._icmp_unsigned(
            "<", index, entry_count, name="vref_witness_lookup_has_entry"
        )
        _ = self._cbranch(has_entry, check_block, trap_block)

        self._position_at_end(check_block)
        entry_ptr = self._gep(entries, [index], name="vref_witness_lookup_entry")
        entry = self._load(entry_ptr, name="vref_witness_lookup_entry_value")
        entry_target = self._extract_value(
            entry, 0, name="vref_witness_lookup_entry_target"
        )
        entry_actual = self._extract_value(
            entry, 1, name="vref_witness_lookup_entry_actual"
        )
        entry_vtable = self._extract_value(
            entry, 2, name="vref_witness_lookup_entry_vtable"
        )
        target_match = self._icmp_unsigned(
            "==",
            entry_target,
            self._const_i64(abi_identity_hash(target_name)),
            name="vref_witness_lookup_target_match",
        )
        actual_match = self._icmp_unsigned(
            "==",
            entry_actual,
            actual_type_id,
            name="vref_witness_lookup_actual_match",
        )
        match = self._and_(target_match, actual_match, name="vref_witness_lookup_match")
        _ = self._cbranch(match, found_block, next_block)

        self._position_at_end(next_block)
        next_index = self._add(
            index, self._const_i64(1), name="vref_witness_lookup_next_index"
        )
        _ = self._store(next_index, index_slot)
        _ = self._branch(scan_block)

        self._position_at_end(found_block)
        _ = self._store(entry_vtable, result_slot)
        _ = self._branch(done_block)

        self._position_at_end(trap_block)
        panic = self._get_global("cy_panic_null_ref")
        _ = self._call(panic, [])
        _ = self._unreachable()

        self._position_at_end(done_block)
        return self._load(result_slot, name=f"owned_result_vref_{target_name}_table")

    @override
    def _populate_vref_witness_lookup_candidates(self, target_name: str) -> None:
        for actual_name in sorted(self._hir_class_map):
            try:
                _ = self._vtable_pointer(target_name, actual_name)
            except (KeyError, TypeError, ValueError):
                continue

    @override
    def _adjust_class_pointer_by_type_id(
        self,
        obj_ptr: VrefIRValueLike,
        actual_type_id: object,
        target_name: str | None,
    ) -> VrefIRValueLike:
        if target_name is None or target_name not in self._hir_class_map:
            return obj_ptr
        result = self._coerce_value_to_type(obj_ptr, self._ptr_to(self._int8))
        for actual_name in sorted(self._hir_class_map):
            if (
                self._class_pointer_adjustment_field_index(
                    actual_name,
                    target_name,
                )
                == 0
            ):
                continue
            adjusted = self._adjust_class_pointer(obj_ptr, actual_name, target_name)
            adjusted = self._coerce_value_to_type(adjusted, self._ptr_to(self._int8))
            matches_actual = self._icmp_unsigned(
                "==",
                actual_type_id,
                self._const_i64(self._static_class_type_id(actual_name)),
                name=f"vref_cast_is_{actual_name}",
            )
            result = self._select(
                matches_actual, adjusted, result, name=f"vref_cast_{target_name}_ptr"
            )
        return result

    @override
    def _emit_vref_dynamic_call(
        self, instr: MirInstr, vref_value: object, meta: dict[str, object]
    ) -> None:
        method = meta.get("method")
        call_args = _vref_call_arguments(meta)
        clean_abi = meta.get("vref_abi") == "clean"
        if not isinstance(method, HirFunction):
            raise TypeError("vref call requires resolved method metadata")
        if not clean_abi:
            raise TypeError(
                "legacy vref dynamic call is not supported; use clean vref ABI"
            )
        method_index = self._vref_method_index(
            method, _metadata_hir_type(meta, "target_type")
        )
        obj_ptr = self._extract_value(vref_value, 0, name="vref_obj")
        vtable_ptr = self._extract_value(vref_value, 1, name="vref_vtable")
        self._trap_if_null(obj_ptr, "null_vref_obj")
        self._trap_if_null(vtable_ptr, "null_vref_table")
        slots_ptr = self._vref_table_slots(
            vtable_ptr,
            clean=True,
            name="vref_clean_slots",
        )
        slot = self._gep(slots_ptr, [self._const_i32(method_index)], name="vref_slot")
        erased_fn = self._load(slot, name="vref_fn_erased")
        concrete_fn_type = self._vref_clean_wrapper_function_type(method)
        fn = self._bitcast(erased_fn, self._ptr_to(concrete_fn_type), name="vref_fn")
        args = [obj_ptr]
        concrete_arg_types = self._function_type_arg_types(concrete_fn_type)
        for idx, arg_var in enumerate(call_args):
            arg = self._get_operand(MirOperand(kind="var", value=arg_var))
            param_index = idx + 1
            clean_indices = (
                self._callable_abi_metadata.vref_clean_callable_param_indices.get(
                    id(method),
                    frozenset(),
                )
            )
            clean_callable_param = param_index in clean_indices
            param_type = None
            if param_index < len(method.params):
                parameter = method.params[param_index]
                param_type = parameter.type_annotation or parameter.resolved_type
            callable_storage_abi = (
                clean_callable_storage_abi_for_type(
                    param_type,
                    classes=self._hir_class_map,
                )
                if clean_callable_param
                else None
            )
            arg = self._retain_value_for_container_boundary(
                arg,
                required_mir_var_hir_type(arg_var),
                arg_var,
                callable_storage_abi=callable_storage_abi,
                clean_callable=clean_callable_param,
            )
            if idx + 1 < len(concrete_arg_types):
                arg = self._coerce_value_to_type(arg, concrete_arg_types[idx + 1])
            args.append(arg)
        if self._is_void_type(self._function_type_return_type(concrete_fn_type)):
            _ = self._call(fn, args)
        else:
            destination = mir_instruction_dest(instr)
            result = self._call(fn, args, name=destination.name.strip("%"))
            _ = self._bind_mir_var(destination, result)
            self._mark_unsigned(result, required_mir_var_hir_type(destination))

    @override
    def _vref_table_slots(
        self, vtable_ptr: object, *, clean: bool, name: str
    ) -> object:
        vtable_ptr = self._bitcast(
            vtable_ptr, self._ptr_to(self._vtable_type), name=f"{name}_table_ptr"
        )
        vtable = self._load(vtable_ptr, name="vtable")
        slots = self._extract_value(vtable, 1 if clean else 0, name=name)
        return self._bitcast(
            slots, self._ptr_to(self._vfn_ptr_type), name=f"{name}_ptr"
        )

    @override
    def _vref_table_type_id(self, vtable: object, *, name: str) -> object:
        return self._extract_value(vtable, 3, name=name)
