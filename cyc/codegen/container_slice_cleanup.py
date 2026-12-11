"""LLVM helpers for list slice element cleanup."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, cast

from cyc.codegen.callable_storage_meta import projected_list_element_fields
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import ContainerIRValueLike, ir_value_type
from cyc.hir.nodes import HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi

if TYPE_CHECKING:

    class _ContainerSliceCleanupHost(ContainerCleanupHost, Protocol):
        """Declare additional provider capabilities required for list slice cleanup."""

        _int1: object
        _int64: object
        _int8: object

        def _and_(
            self, left: object, right: object, *, name: str = ""
        ) -> ContainerIRValueLike: ...

        def _const(self, typ: object, value: object) -> ContainerIRValueLike: ...

        def _icmp_signed(
            self,
            operator: str,
            left: object,
            right: object,
            *,
            name: str = "",
        ) -> ContainerIRValueLike: ...

        def _select(
            self,
            condition: object,
            true_value: object,
            false_value: object,
            *,
            name: str = "",
        ) -> ContainerIRValueLike: ...

else:
    _ContainerSliceCleanupHost = object

__all__: list[str] = ["ContainerSliceCleanupCodegenMixin"]


# LLVMCodeGen assembles the full host at runtime; declare only the static contract here.
class ContainerSliceCleanupCodegenMixin(  # pyright: ignore[reportImplicitAbstractClass]
    _ContainerSliceCleanupHost,
):
    """Emit destructor loops for list slice replacement."""

    def _emit_list_slice_replaced_dtors(
        self,
        list_ptr: object,
        start: object,
        stop: object,
        step: object,
        has_start: object,
        has_stop: object,
        elem_hir_type: HirType,
        *,
        elem_callable_abi: str | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
        | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None:
        projected = projected_list_element_fields(callable_storage_abi)
        elem_callable_abi = (
            cast(str | None, projected.get("elem_callable_abi")) or elem_callable_abi
        )
        elem_list_elem_callable_abi = (
            cast(str | None, projected.get("elem_list_elem_callable_abi"))
            or elem_list_elem_callable_abi
        )
        elem_tuple_elem_callable_abis = (
            cast(
                tuple[str | None, ...] | None,
                projected.get("elem_tuple_elem_callable_abis"),
            )
            or elem_tuple_elem_callable_abis
        )
        elem_tuple_elem_list_elem_callable_abis = (
            cast(
                tuple[str | None, ...] | None,
                projected.get("elem_tuple_elem_list_elem_callable_abis"),
            )
            or elem_tuple_elem_list_elem_callable_abis
        )
        elem_tuple_elem_tuple_elem_callable_abis = (
            cast(
                tuple[tuple[str | None, ...] | None, ...] | None,
                projected.get("elem_tuple_elem_tuple_elem_callable_abis"),
            )
            or elem_tuple_elem_tuple_elem_callable_abis
        )
        elem_tuple_elem_dict_value_callable_abis = (
            cast(
                tuple[str | None, ...] | None,
                projected.get("elem_tuple_elem_dict_value_callable_abis"),
            )
            or elem_tuple_elem_dict_value_callable_abis
        )
        elem_dict_value_callable_abi = (
            cast(
                str | None,
                projected.get("elem_dict_value_callable_abi"),
            )
            or elem_dict_value_callable_abi
        )
        elem_dict_value_list_elem_callable_abi = (
            cast(
                str | None,
                projected.get("elem_dict_value_list_elem_callable_abi"),
            )
            or elem_dict_value_list_elem_callable_abi
        )
        elem_dict_value_tuple_elem_callable_abis = (
            cast(
                tuple[str | None, ...] | None,
                projected.get("elem_dict_value_tuple_elem_callable_abis"),
            )
            or elem_dict_value_tuple_elem_callable_abis
        )
        elem_dict_value_tuple_elem_list_elem_callable_abis = (
            cast(
                tuple[str | None, ...] | None,
                projected.get("elem_dict_value_tuple_elem_list_elem_callable_abis"),
            )
            or elem_dict_value_tuple_elem_list_elem_callable_abis
        )
        elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
            cast(
                tuple[tuple[str | None, ...] | None, ...] | None,
                projected.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis"),
            )
            or elem_dict_value_tuple_elem_tuple_elem_callable_abis
        )
        elem_dict_value_tuple_elem_dict_value_callable_abis = (
            cast(
                tuple[str | None, ...] | None,
                projected.get("elem_dict_value_tuple_elem_dict_value_callable_abis"),
            )
            or elem_dict_value_tuple_elem_dict_value_callable_abis
        )
        dtor = self._cleanup_fn_for_type(
            elem_hir_type,
            callable_storage_abi=callable_storage_abi,
            callable_abi=elem_list_elem_callable_abi
            if self._type_name(elem_hir_type) in {"list", "array"}
            else elem_callable_abi,
            tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=elem_tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
            tuple_elem_dict_value_callable_abis=elem_tuple_elem_dict_value_callable_abis,
            dict_value_callable_abi=elem_dict_value_callable_abi,
            dict_value_list_elem_callable_abi=elem_dict_value_list_elem_callable_abi,
            dict_value_tuple_elem_callable_abis=elem_dict_value_tuple_elem_callable_abis,
            dict_value_tuple_elem_list_elem_callable_abis=(
                elem_dict_value_tuple_elem_list_elem_callable_abis
            ),
            dict_value_tuple_elem_tuple_elem_callable_abis=(
                elem_dict_value_tuple_elem_tuple_elem_callable_abis
            ),
            dict_value_tuple_elem_dict_value_callable_abis=(
                elem_dict_value_tuple_elem_dict_value_callable_abis
            ),
        )
        if dtor is None:
            return
        elem_type = self._llvm_list_elem_type(
            elem_hir_type,
            callable_storage_abi=callable_storage_abi,
            clean_callable=elem_callable_abi == "clean",
            tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
        )
        len_fn = self._get_global("cy_list_len")
        get_fn = self._get_global("cy_list_get_ref")
        length = self._call(len_fn, [list_ptr], name="list_slice_dtor_len")
        norm_start, norm_stop = self._emit_normalized_slice_bounds(
            length, start, stop, step, has_start, has_stop, "list_slice_dtor"
        )
        zero = self._const_i64(0)
        one = self._const_i64(1)
        is_step_one = self._icmp_signed(
            "==", step, one, name="list_slice_dtor_step_is_one"
        )
        current_func = self._current_function()
        contiguous_block = self._append_basic_block(
            current_func, "list_slice_dtor_contiguous"
        )
        stepped_block = self._append_basic_block(
            current_func, "list_slice_dtor_stepped"
        )
        done_block = self._append_basic_block(current_func, "list_slice_dtor_done")
        _ = self._cbranch(is_step_one, contiguous_block, stepped_block)

        self._position_at_end(contiguous_block)
        # Runtime inserts without removing when stop < start; cleanup must use the same empty range.
        self._emit_slice_dtor_index_loop(
            list_ptr,
            norm_start,
            norm_stop,
            one,
            get_fn,
            dtor,
            elem_type,
            "list_slice_dtor_contig",
        )
        if not self._block_is_terminated():
            _ = self._branch(done_block)

        self._position_at_end(stepped_block)
        is_step_positive = self._icmp_signed(
            ">", step, zero, name="list_slice_dtor_step_positive"
        )
        pos_block = self._append_basic_block(current_func, "list_slice_dtor_pos")
        neg_block = self._append_basic_block(current_func, "list_slice_dtor_neg")
        step_done_block = self._append_basic_block(
            current_func, "list_slice_dtor_step_done"
        )
        _ = self._cbranch(is_step_positive, pos_block, neg_block)

        self._position_at_end(pos_block)
        self._emit_slice_dtor_index_loop(
            list_ptr,
            norm_start,
            norm_stop,
            step,
            get_fn,
            dtor,
            elem_type,
            "list_slice_dtor_pos",
            compare_op="<",
        )
        if not self._block_is_terminated():
            _ = self._branch(step_done_block)

        self._position_at_end(neg_block)
        self._emit_slice_dtor_index_loop(
            list_ptr,
            norm_start,
            norm_stop,
            step,
            get_fn,
            dtor,
            elem_type,
            "list_slice_dtor_neg",
            compare_op=">",
        )
        if not self._block_is_terminated():
            _ = self._branch(step_done_block)

        self._position_at_end(step_done_block)
        _ = self._branch(done_block)
        self._position_at_end(done_block)

    def _emit_normalized_slice_bounds(
        self,
        length: object,
        start: object,
        stop: object,
        step: object,
        has_start: object,
        has_stop: object,
        name: str,
    ) -> tuple[ContainerIRValueLike, ContainerIRValueLike]:
        zero = self._const_i64(0)
        one = self._const_i64(1)
        neg_one = self._const_i64(-1)
        step_positive = self._icmp_signed(">", step, zero, name=f"{name}_step_positive")
        default_start = self._select(
            step_positive, zero, self._sub(length, one), name=f"{name}_default_start"
        )
        default_stop = self._select(
            step_positive, length, neg_one, name=f"{name}_default_stop"
        )
        has_start_flag = self._slice_presence_flag(has_start, f"{name}_has_start")
        has_stop_flag = self._slice_presence_flag(has_stop, f"{name}_has_stop")
        norm_start = self._select(
            has_start_flag, start, default_start, name=f"{name}_norm_start"
        )
        norm_stop = self._select(
            has_stop_flag, stop, default_stop, name=f"{name}_norm_stop"
        )
        start_negative = self._icmp_signed(
            "<", norm_start, zero, name=f"{name}_start_negative"
        )
        norm_start = self._select(
            start_negative,
            self._add(norm_start, length),
            norm_start,
            name=f"{name}_start_adj",
        )
        stop_negative = self._icmp_signed(
            "<", norm_stop, zero, name=f"{name}_stop_negative"
        )
        norm_stop = self._select(
            self._and_(has_stop_flag, stop_negative),
            self._add(norm_stop, length),
            norm_stop,
            name=f"{name}_stop_adj",
        )
        norm_start = self._clamp_slice_bound(
            norm_start, zero, length, neg_one, step_positive, name + "_start"
        )
        norm_stop = self._clamp_slice_bound(
            norm_stop, zero, length, neg_one, step_positive, name + "_stop"
        )
        return norm_start, norm_stop

    def _slice_presence_flag(self, value: object, name: str) -> ContainerIRValueLike:
        if isinstance(value, bool):
            return self._const_i1(value)
        value_type = ir_value_type(cast(ContainerIRValueLike, value))
        if value_type == self._int1:
            return cast(ContainerIRValueLike, value)
        return self._icmp_unsigned("!=", value, self._const(value_type, 0), name=name)

    def _clamp_slice_bound(
        self,
        value: object,
        zero: object,
        length: object,
        neg_one: object,
        step_positive: object,
        name: str,
    ) -> ContainerIRValueLike:
        pos_lower = zero
        pos_upper = length
        neg_lower = neg_one
        neg_upper = self._sub(length, self._const_i64(1), name=f"{name}_neg_upper")
        lower = self._select(step_positive, pos_lower, neg_lower, name=f"{name}_lower")
        upper = self._select(step_positive, pos_upper, neg_upper, name=f"{name}_upper")
        below = self._icmp_signed("<", value, lower, name=f"{name}_below")
        above = self._icmp_signed(">", value, upper, name=f"{name}_above")
        value = self._select(below, lower, value, name=f"{name}_clamped_low")
        return self._select(above, upper, value, name=f"{name}_clamped")

    def _emit_slice_dtor_index_loop(
        self,
        list_ptr: object,
        start: object,
        stop: object,
        step: object,
        get_fn: object,
        dtor: object,
        elem_type: object,
        name: str,
        *,
        compare_op: str = "<",
    ) -> None:
        current_func = self._current_function()
        cond_block = self._append_basic_block(current_func, f"{name}_cond")
        body_block = self._append_basic_block(current_func, f"{name}_body")
        run_block = self._append_basic_block(current_func, f"{name}_run")
        step_block = self._append_basic_block(current_func, f"{name}_step")
        done_block = self._append_basic_block(current_func, f"{name}_done")
        begin_destroy_fn = self._get_global("cy_list_elem_begin_destroy")
        idx_slot = self._alloca(self._int64, name=f"{name}_idx")
        _ = self._store(start, idx_slot)
        _ = self._branch(cond_block)

        self._position_at_end(cond_block)
        idx = self._load(idx_slot, name=f"{name}_idx_value")
        has_next = self._icmp_signed(compare_op, idx, stop, name=f"{name}_has_next")
        _ = self._cbranch(has_next, body_block, done_block)

        self._position_at_end(body_block)
        # Mark slot out of initialized state before slice-replace destruction to prevent double-destroy on throw.
        was_init = self._call(
            begin_destroy_fn, [list_ptr, idx], name=f"{name}_elem_state"
        )
        should_destroy = self._icmp_unsigned(
            "!=", was_init, self._const_i64(0), name=f"{name}_elem_init"
        )
        _ = self._cbranch(should_destroy, run_block, step_block)

        self._position_at_end(run_block)
        raw = self._call(get_fn, [list_ptr, idx], name=f"{name}_elem_raw")
        elem_ptr = self._bitcast(raw, self._ptr_to(elem_type), name=f"{name}_elem")
        dtor_arg_type = self._function_arg_types(dtor)[0]
        dtor_arg = raw if dtor_arg_type == self._ptr_to(self._int8) else elem_ptr
        if dtor_arg.type != dtor_arg_type:
            dtor_arg = self._coerce_value_to_type(dtor_arg, dtor_arg_type)
        _ = self._call(dtor, [dtor_arg])
        _ = self._branch(step_block)

        self._position_at_end(step_block)
        next_idx = self._add(idx, step, name=f"{name}_next_idx")
        _ = self._store(next_idx, idx_slot)
        _ = self._branch(cond_block)

        self._position_at_end(done_block)
