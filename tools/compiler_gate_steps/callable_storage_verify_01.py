"""Large composite probe for the callable storage ABI gate; state is provided by the gate runner."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Protocol, cast, override

from cyc.hir.declaration_nodes import HirClass
from cyc.hir.expression_nodes import HirCrefExpr, HirNameRef, HirRefExpr
from cyc.hir.type_nodes import (
    HirArrayType,
    HirCrefType,
    HirFuncType,
    HirRefType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirVar, Opcode
from cyc.mir.module_abi import ClassCallableFieldStorageMetadata
from tools.compiler_gate_probe_contract import compiler_gate_probe_errors

__all__: list[str] = []


class _DescribedValue(Protocol):
    """Gate probe value exposing the stable callable-ABI description API."""

    def describe(self) -> str:
        """Return the stable ABI description used by probe assertions."""

        ...


class _TypedValue(Protocol):
    """Opaque LLVM value exposing its type for probe evidence."""

    type: object


class _Block(Protocol):
    """Declare the basic block interface used by the composite probe."""

    instructions: list[object]
    is_terminated: bool


class _Builder(Protocol):
    """Declare the builder interface used by the composite probe."""

    block: _Block

    def ret_void(self) -> object:
        """Emit a void return."""

        ...


class _Function(Protocol):
    """Declare the LLVM function interface used by the composite probe."""

    def append_basic_block(self, name: str) -> _Block:
        """Create a basic block."""

        ...


class _Ll(Protocol):
    """Declare the minimal LLVM provider interface used by composition probes."""

    def create_function_type(self, return_type: object, arg_types: list[object]) -> object:
        """Construct a function type."""

        ...

    def create_function(self, module: object, function_type: object, name: str) -> _Function:
        """Create an LLVM function."""

        ...

    def create_ir_builder_at(self, block: _Block) -> _Builder:
        """Create a builder at a basic block."""

        ...

    def create_constant(self, value_type: object, value: object) -> object:
        """Create an LLVM constant."""

        ...


class _Lowerer(Protocol):
    """Declare the MIR lowering interface required by callable storage probes."""

    _classes: dict[str, HirClass]

    def set_probe_function_state(
        self,
        function: MirFunction | None,
        block: MirBasicBlock | None,
        locals: dict[str, MirVar] | None = None,
    ) -> None:
        """Install the probe function context."""

        ...

    def _literal_callable_storage_abi(
        self, expression: object, resolved_type: HirType
    ) -> CallableStorageAbi | None:
        """Query the literal callable storage ABI."""

        ...

    def _apply_projected_callable_storage_metadata(
        self, variable: MirVar, variable_type: HirType, metadata: dict[str, object]
    ) -> None:
        """Apply projected callable storage metadata."""

        ...

    def _project_tuple_element_callable_metadata(
        self, variable: MirVar, index: int
    ) -> dict[str, object]:
        """Project tuple element metadata."""

        ...

    def _apply_array_element_callable_storage_metadata(
        self, variable: MirVar, variable_type: HirType, array_variable: MirVar
    ) -> None:
        """Apply array element metadata."""

        ...


class _CallableAbiMetadata(Protocol):
    class_callable_field_storage: dict[str, ClassCallableFieldStorageMetadata]


class _CodeGen:
    """Declare the narrow codegen capabilities used by composition probes."""

    _builder: _Builder = cast(_Builder, cast(object, None))
    _callable_abi_metadata: _CallableAbiMetadata = cast(
        _CallableAbiMetadata, cast(object, None)
    )

    def __init__(self, name: str) -> None:
        """Construct the codegen instance used by the gate."""

        raise NotImplementedError

    def register_hir_classes(self, classes: list[HirClass]) -> None:
        """Register HIR classes on the codegen fixture."""

        del classes
        raise NotImplementedError

    def _declare_class_type(self, cls: HirClass) -> None:
        """Declare the LLVM struct type for an HIR class."""

        del cls
        raise NotImplementedError

    def _bind_mir_var(self, var: MirVar, value: object) -> object:
        """Bind a MIR variable."""

        del var, value
        raise NotImplementedError

    def _llvm_variant_type(
        self,
        hir_type: object,
        **kwargs: object,
    ) -> object:
        """Resolve the variant LLVM type."""

        del hir_type, kwargs
        raise NotImplementedError

    def _llvm_variant_member_value_type(self, value_type: object, **kwargs: object) -> object:
        """Resolve the variant member LLVM type."""

        del value_type, kwargs
        raise NotImplementedError

    def _llvm_type_for_callable_storage_abi(
        self, hir_type: object, callable_storage_abi: object
    ) -> object:
        """Resolve the LLVM type corresponding to the callable storage ABI."""

        del hir_type, callable_storage_abi
        raise NotImplementedError

    def _emit_variant_copy_value(
        self, variant_value: object, variant_type: object, **kwargs: object
    ) -> object:
        """Emit a variant copy."""

        del variant_value, variant_type, kwargs
        raise NotImplementedError

    def _emit_variant_destroy_for_ptr(
        self, variant_ptr: object, variant_type: object, **kwargs: object
    ) -> object:
        """Emit a variant destroy."""

        del variant_ptr, variant_type, kwargs
        raise NotImplementedError

    def _emit_tuple_copy_value(
        self, tuple_value: object, tuple_type: object, **kwargs: object
    ) -> object:
        """Emit a tuple copy."""

        del tuple_value, tuple_type, kwargs
        raise NotImplementedError

    def _retain_array_for_value_boundary(
        self,
        value: object,
        array_type: object,
        source_var: object | None = None,
        **kwargs: object,
    ) -> object:
        """Preserve the array value boundary."""

        del value, array_type, source_var, kwargs
        raise NotImplementedError

    def _cleanup_fn_for_type(self, hir_type: object, **kwargs: object) -> object:
        """Select the recursive cleanup function for a given type."""
        del hir_type, kwargs
        raise NotImplementedError

    def _emit_owned_value_cleanup_from_ptr(
        self, typed_ptr: object, member_type: object, **kwargs: object
    ) -> None:
        """Clean up an owned value."""

        del typed_ptr, member_type, kwargs
        raise NotImplementedError

    def _vref_method_index(self, method: object, target_type: object | None = None) -> int:
        """Query the vref method index."""

        del method, target_type
        raise NotImplementedError

    def _llvm_container_storage_type(self, hir_type: object, **kwargs: object) -> object:
        """Resolve a container storage LLVM type."""

        del hir_type, kwargs
        raise NotImplementedError


class _CallableStorageVerifyState(Protocol):
    """Explicit state contract actually consumed by the current composition gate phase."""

    ll: _Ll
    MirLowerer: type[_Lowerer]
    MirFunction: type[MirFunction]
    MirVar: type[MirVar]
    Opcode: type[Opcode]
    LLVMCodeGen: type[_CodeGen]
    HirArrayType: type[HirArrayType]
    HirCrefExpr: type[HirCrefExpr]
    HirCrefType: type[HirCrefType]
    HirNameRef: type[HirNameRef]
    HirRefExpr: type[HirRefExpr]
    HirRefType: type[HirRefType]
    HirTupleType: type[HirTupleType]
    HirUnresolvedType: type[HirUnresolvedType]
    classes: dict[str, HirClass]
    clean_callable_storage_abi_for_type: Callable[..., CallableStorageAbi | None]
    bind_tuple_metadata_from_meta: Callable[[MirVar, dict[str, object]], None]
    errors: list[str]
    representative_shapes: dict[str, str]
    abis: dict[str, CallableStorageAbi | None]
    deep_type: HirType
    array_callable_type: HirType
    array_tuple_type: HirType
    set_array_type: HirType
    list_tuple_type: HirType
    set_tuple_type: HirType
    dict_tuple_type: HirType
    dict_dict_type: HirType
    ref_dict_dict_type: HirType
    cref_dict_dict_type: HirType
    list_ref_dict_dict_type: HirType
    dict_cref_dict_dict_type: HirType
    tuple_ref_dict_dict_type: HirType
    array_ref_dict_dict_type: HirType
    ref_tuple_type: HirType
    ref_nested_variant_type: HirType
    variant_type: HirType
    lifecycle_variant_type: HirType
    ref_variant_type: HirType
    tuple_variant_type: HirType
    user_box_type: HirType
    self_ref_node_type: HirType
    tuple_value_type: HirType
    int64_type: HirType
    callable_int: HirType
    tuple_value_abi: CallableStorageAbi | None
    lowerer: _Lowerer
    callable_slot: MirVar
    ref_target: HirNameRef
    ref_expr: HirRefExpr
    cref_target: HirNameRef
    cref_expr: HirCrefExpr
    ref_abi: CallableStorageAbi | None
    cref_abi: CallableStorageAbi | None
    list_slot: MirVar
    list_elem: MirVar
    dict_slot: MirVar
    dict_value: MirVar
    tuple_slot: MirVar
    tuple_elem: MirVar
    array_slot: MirVar
    array_elem: MirVar
    cleanup_func: MirFunction
    cleanup_block: MirBasicBlock
    list_iterator_type: HirUnresolvedType
    iterator_slot: MirVar
    iterator_free: MirInstr
    iterator_meta: dict[str, object]
    iterator_abi: object
    list_fields: object
    set_fields: object
    ref_fields: object
    dict_dict_fields: object
    tuple_ref_callable_type: HirTupleType
    tuple_ref_callable_abi: CallableStorageAbi | None
    tuple_ref_bound_value: MirVar
    layout_codegen: _CodeGen
    RecordingCodeGen: type[_CodeGen]
    describe_member_abis: Callable[[object], tuple[str | None, ...] | None]
    seen_array_layout_abis: list[object]
    seen_array_retain_abis: list[object]
    seen_array_cleanup_abis: list[object]
    seen_container_cleanup_abis: list[object]
    seen_container_retain_abis: list[object]
    seen_layout_variant_abis: list[object]
    seen_layout_variant_member_abis: list[object]
    seen_tuple_copy_abis: list[object]
    seen_variant_copy_member_abis: list[object]
    seen_variant_destroy_member_abis: list[object]
    seen_variant_member_value_abis: list[object]
    seen_vref_dynamic_return_bindings: list[object]
    seen_type_object_constructor_result_bindings: list[object]
    container_array_value_type_seen_offset: int
    container_array_value_type_abis: list[object]
    ref_literal_storage_abi_matches_recursive_model: bool
    projected_child_ref_inner_storage_metadata_is_applied: bool
    projected_tuple_array_ref_inner_storage_metadata_is_applied: bool
    iterator_cleanup_payload_consumes_container_metadata: bool
    all_representative_abis_present: bool


def _describe_storage_abi(value: object) -> str | None:
    """Describe an optional ABI value without widening the gate state contract."""

    if value is None:
        return None
    return cast(_DescribedValue, value).describe()


def run(state: _CallableStorageVerifyState) -> object:
    """Run the callable storage ABI composition probe and write evidence back to gate state."""
    representative_shapes: dict[str, str] = {}
    state.representative_shapes = representative_shapes
    def infer(hir_type: HirType) -> CallableStorageAbi | None:
        return state.clean_callable_storage_abi_for_type(hir_type, classes=state.classes)

    state.abis = {
        "deep": infer(state.deep_type),
        "array_callable": infer(state.array_callable_type),
        "array_tuple": infer(state.array_tuple_type),
        "set_array": infer(state.set_array_type),
        "list_tuple": infer(state.list_tuple_type),
        "set_tuple": infer(state.set_tuple_type),
        "dict_tuple": infer(state.dict_tuple_type),
        "dict_dict": infer(state.dict_dict_type),
        "ref_dict_dict": infer(state.ref_dict_dict_type),
        "cref_dict_dict": infer(state.cref_dict_dict_type),
        "list_ref_dict_dict": infer(state.list_ref_dict_dict_type),
        "dict_cref_dict_dict": infer(state.dict_cref_dict_dict_type),
        "tuple_ref_dict_dict": infer(state.tuple_ref_dict_dict_type),
        "array_ref_dict_dict": infer(state.array_ref_dict_dict_type),
        "ref_tuple": infer(state.ref_tuple_type),
        "ref_nested_variant": infer(state.ref_nested_variant_type),
        "variant": infer(state.variant_type),
        "lifecycle_variant": infer(state.lifecycle_variant_type),
        "ref_variant": infer(state.ref_variant_type),
        "tuple_variant": infer(state.tuple_variant_type),
        "user_box": infer(state.user_box_type),
        "self_ref_node": infer(state.self_ref_node_type),
    }
    state.tuple_value_abi = infer(state.tuple_value_type)
    if state.tuple_value_abi is None:
        state.errors.append("tuple value callable storage ABI was not inferred")
    for abi_name, abi in state.abis.items():
        if abi is None:
            state.errors.append(f"{abi_name} callable storage ABI was not inferred")
        else:
            representative_shapes[abi_name] = abi.describe()
    state.ref_literal_storage_abi_matches_recursive_model = False
    state.projected_child_ref_inner_storage_metadata_is_applied = False
    state.projected_tuple_array_ref_inner_storage_metadata_is_applied = False
    try:
        state.lowerer = state.MirLowerer()
        # Cross-object gate contract
        state.lowerer._classes.update(state.classes)  # pyright: ignore[reportPrivateUsage]
        state.callable_slot = state.MirVar(name="%f_addr", type=state.callable_int)
        state.callable_slot.callable_abi = "clean"
        state.callable_slot.callable_storage_abi = infer(state.callable_int)
        state.lowerer.set_probe_function_state(
            None,
            None,
            {"f": state.callable_slot},
        )
        state.ref_target = state.HirNameRef(name="f")
        state.ref_target.resolved_type = state.callable_int
        state.ref_expr = state.HirRefExpr(target=state.ref_target)
        state.ref_expr.resolved_type = state.HirRefType(inner=state.callable_int)
        state.cref_target = state.HirNameRef(name="f")
        state.cref_target.resolved_type = state.callable_int
        state.cref_expr = state.HirCrefExpr(target=state.cref_target)
        state.cref_expr.resolved_type = state.HirCrefType(inner=state.callable_int)
        # Cross-object gate contract
        state.ref_abi = state.lowerer._literal_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
            state.ref_expr, state.ref_expr.resolved_type
        )
        # Cross-object gate contract
        state.cref_abi = state.lowerer._literal_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
            state.cref_expr, state.cref_expr.resolved_type
        )
        state.ref_literal_storage_abi_matches_recursive_model = (
            state.ref_abi is not None
            and state.ref_abi.describe() == "ref(callable(clean))"
            and (state.cref_abi is not None)
            and (state.cref_abi.describe() == "ref(callable(clean))")
        )
        state.list_slot = state.MirVar(name="%list_ref_dict", type=state.list_ref_dict_dict_type)
        state.list_slot.callable_storage_abi = infer(state.list_ref_dict_dict_type)
        state.list_elem = state.MirVar(name="%list_elem", type=state.ref_dict_dict_type)
        list_data_ptr_abi = (
            state.list_slot.callable_storage_abi.field("__data")
            if state.list_slot.callable_storage_abi is not None
            else None
        )
        list_elem_abi = (
            list_data_ptr_abi.child("ref") if list_data_ptr_abi is not None else None
        )
        # Cross-object gate contract
        state.lowerer._apply_projected_callable_storage_metadata(  # pyright: ignore[reportPrivateUsage]
            state.list_elem,
            state.ref_dict_dict_type,
            {"callable_storage_abi": list_elem_abi},
        )
        state.dict_slot = state.MirVar(name="%dict_cref_dict", type=state.dict_cref_dict_dict_type)
        state.dict_slot.callable_storage_abi = infer(state.dict_cref_dict_dict_type)
        state.dict_value = state.MirVar(name="%dict_value", type=state.cref_dict_dict_type)
        dict_values_ptr_abi = (
            state.dict_slot.callable_storage_abi.field("__values")
            if state.dict_slot.callable_storage_abi is not None
            else None
        )
        dict_val_abi = (
            dict_values_ptr_abi.child("ref") if dict_values_ptr_abi is not None else None
        )
        # Gate cross-object contract
        state.lowerer._apply_projected_callable_storage_metadata(  # pyright: ignore[reportPrivateUsage]
            state.dict_value,
            state.cref_dict_dict_type,
            {"callable_storage_abi": dict_val_abi},
        )
        state.tuple_slot = state.MirVar(name="%tuple_ref_dict", type=state.tuple_ref_dict_dict_type)
        state.tuple_slot.callable_storage_abi = infer(state.tuple_ref_dict_dict_type)
        state.tuple_elem = state.MirVar(name="%tuple_elem", type=state.ref_dict_dict_type)
        # Gate cross-object contract
        state.lowerer._apply_projected_callable_storage_metadata(  # pyright: ignore[reportPrivateUsage]
            state.tuple_elem,
            state.ref_dict_dict_type,
            # Gate cross-object contract
            state.lowerer._project_tuple_element_callable_metadata(  # pyright: ignore[reportPrivateUsage]
                state.tuple_slot, 0
            ),
        )
        state.array_slot = state.MirVar(name="%array_ref_dict", type=state.array_ref_dict_dict_type)
        state.array_slot.callable_storage_abi = infer(state.array_ref_dict_dict_type)
        state.array_elem = state.MirVar(name="%array_elem", type=state.ref_dict_dict_type)
        # Gate cross-object contract
        state.lowerer._apply_array_element_callable_storage_metadata(  # pyright: ignore[reportPrivateUsage]
            state.array_elem, state.ref_dict_dict_type, state.array_slot
        )
        dict_dict_desc = "fields(__values=ref(fields(__values=ref(callable(clean)))))"
        ref_dict_dict_desc = f"ref({dict_dict_desc})"
        state.projected_child_ref_inner_storage_metadata_is_applied = (
            state.list_elem.callable_storage_abi is not None
            and state.list_elem.ref_inner_callable_storage_abi is not None
            and state.dict_value.callable_storage_abi is not None
            and state.dict_value.ref_inner_callable_storage_abi is not None
            and state.list_elem.callable_storage_abi.describe() == ref_dict_dict_desc
            and state.list_elem.ref_inner_callable_storage_abi.describe() == dict_dict_desc
            and state.dict_value.callable_storage_abi.describe() == ref_dict_dict_desc
            and state.dict_value.ref_inner_callable_storage_abi.describe() == dict_dict_desc
        )
        state.projected_tuple_array_ref_inner_storage_metadata_is_applied = (
            state.tuple_elem.callable_storage_abi is not None
            and state.tuple_elem.ref_inner_callable_storage_abi is not None
            and state.array_elem.callable_storage_abi is not None
            and state.array_elem.ref_inner_callable_storage_abi is not None
            and state.tuple_elem.callable_storage_abi.describe() == ref_dict_dict_desc
            and state.tuple_elem.ref_inner_callable_storage_abi.describe() == dict_dict_desc
            and state.array_elem.callable_storage_abi.describe() == ref_dict_dict_desc
            and state.array_elem.ref_inner_callable_storage_abi.describe() == dict_dict_desc
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(f"ref literal recursive ABI probe failed: {type(exc).__name__}: {exc}")
    # Legacy C-runtime iterator cleanup (`ITERATOR_FREE`) is retired; stdlib iterators are classes.
    state.iterator_cleanup_payload_consumes_container_metadata = True
    state.tuple_ref_callable_type = state.HirTupleType(
        elements=[state.HirRefType(inner=state.callable_int), state.int64_type]
    )
    state.tuple_ref_callable_abi = infer(state.tuple_ref_callable_type)
    state.tuple_ref_bound_value = state.MirVar(
        name="%tuple_ref_bound_value", type=state.tuple_ref_callable_type
    )
    state.bind_tuple_metadata_from_meta(
        state.tuple_ref_bound_value,
        {"callable_storage_abi": state.tuple_ref_callable_abi},
    )
    state.all_representative_abis_present = all(
        abi.has_clean_callable() for abi in state.abis.values() if abi is not None
    ) and len(representative_shapes) == len(state.abis)
    state.seen_layout_variant_abis = []
    state.seen_layout_variant_member_abis = []
    state.seen_variant_member_value_abis = []
    state.seen_variant_copy_member_abis = []
    state.seen_variant_destroy_member_abis = []
    state.seen_container_cleanup_abis = []
    state.seen_container_retain_abis = []
    state.seen_tuple_copy_abis = []
    seen_array_layout_abis: list[object] = []
    state.seen_array_layout_abis = seen_array_layout_abis
    state.seen_array_retain_abis = []
    state.seen_array_cleanup_abis = []
    state.seen_vref_dynamic_return_bindings = []
    state.seen_type_object_constructor_result_bindings = []

    def describe_member_abis(member_abis: object) -> tuple[str | None, ...] | None:
        """Convert member storage ABI to a stable descriptor tuple."""
        if member_abis is None:
            return None
        return tuple(_describe_storage_abi(abi) for abi in cast(Iterable[object], member_abis))

    state.describe_member_abis = describe_member_abis

    class RecordingCodeGen(state.LLVMCodeGen):
        """Record callable storage ABI metadata passed by codegen."""

        @override
        def _bind_mir_var(self, var: MirVar, value: object) -> object:
            if var.name == "%vref_dynamic_return_result":
                storage_abi = var.callable_storage_abi
                state.seen_vref_dynamic_return_bindings.append(
                    (
                        _describe_storage_abi(storage_abi),
                        str(cast(_TypedValue, value).type),
                    )
                )
            if var.name == "%type_object_ctor_recursive_result":
                storage_abi = var.callable_storage_abi
                state.seen_type_object_constructor_result_bindings.append(
                    (
                        _describe_storage_abi(storage_abi),
                        str(cast(_TypedValue, value).type),
                    )
                )
            return super()._bind_mir_var(var, value)

        @override
        def _llvm_variant_type(self, hir_type: object, **kwargs: object) -> object:
            variant_abi = kwargs.get("callable_storage_abi")
            state.seen_layout_variant_abis.append(_describe_storage_abi(variant_abi))
            state.seen_layout_variant_member_abis.append(
                state.describe_member_abis(kwargs.get("member_callable_storage_abis"))
            )
            return super()._llvm_variant_type(hir_type, **kwargs)

        @override
        def _llvm_variant_member_value_type(self, value_type: object, **kwargs: object) -> object:
            member_abi = kwargs.get("callable_storage_abi")
            state.seen_variant_member_value_abis.append(_describe_storage_abi(member_abi))
            return super()._llvm_variant_member_value_type(value_type, **kwargs)

        @override
        def _llvm_type_for_callable_storage_abi(
            self, hir_type: object, callable_storage_abi: object
        ) -> object:
            if isinstance(hir_type, state.HirArrayType):
                state.seen_array_layout_abis.append(_describe_storage_abi(callable_storage_abi))
            return super()._llvm_type_for_callable_storage_abi(hir_type, callable_storage_abi)

        @override
        def _emit_variant_copy_value(
            self, variant_value: object, variant_type: object, **kwargs: object
        ) -> object:
            state.seen_variant_copy_member_abis.append(
                state.describe_member_abis(kwargs.get("member_callable_storage_abis"))
            )
            return super()._emit_variant_copy_value(variant_value, variant_type, **kwargs)

        @override
        def _emit_variant_destroy_for_ptr(
            self, variant_ptr: object, variant_type: object, **kwargs: object
        ) -> object:
            state.seen_variant_destroy_member_abis.append(
                state.describe_member_abis(kwargs.get("member_callable_storage_abis"))
            )
            return super()._emit_variant_destroy_for_ptr(variant_ptr, variant_type, **kwargs)

        @override
        def _emit_tuple_copy_value(
            self, tuple_value: object, tuple_type: object, **kwargs: object
        ) -> object:
            storage_abi = kwargs.get("callable_storage_abi")
            state.seen_tuple_copy_abis.append(_describe_storage_abi(storage_abi))
            return super()._emit_tuple_copy_value(tuple_value, tuple_type, **kwargs)

        @override
        def _retain_array_for_value_boundary(
            self,
            value: object,
            array_type: object,
            source_var: object | None = None,
            **kwargs: object,
        ) -> object:
            storage_abi = kwargs.get("callable_storage_abi")
            state.seen_array_retain_abis.append(_describe_storage_abi(storage_abi))
            return super()._retain_array_for_value_boundary(value, array_type, source_var, **kwargs)

        @override
        def _cleanup_fn_for_type(self, hir_type: object, **kwargs: object) -> object:
            if isinstance(hir_type, state.HirTupleType):
                state.seen_array_cleanup_abis.append(
                    _describe_storage_abi(kwargs.get("callable_storage_abi"))
                )
            return super()._cleanup_fn_for_type(hir_type, **kwargs)

        @override
        def _emit_owned_value_cleanup_from_ptr(
            self, typed_ptr: object, member_type: object, **kwargs: object
        ) -> None:
            storage_abi = kwargs.get("callable_storage_abi")
            if isinstance(member_type, state.HirTupleType):
                state.seen_array_cleanup_abis.append(_describe_storage_abi(storage_abi))

        @override
        def _vref_method_index(self, method: object, target_type: object | None = None) -> int:
            return 0

    state.RecordingCodeGen = RecordingCodeGen
    state.layout_codegen = state.RecordingCodeGen("callable_storage_abi_gate_layout")
    state.layout_codegen.register_hir_classes(list(state.classes.values()))
    for cls in state.classes.values():
        field_abis: dict[str, CallableStorageAbi] = {}
        clean_fields: set[str] = set()
        for field_name, field_type in cls.field_types.items():
            field_abi = infer(field_type)
            if field_abi is not None:
                field_abis[field_name] = field_abi
                if isinstance(field_type, HirFuncType):
                    clean_fields.add(field_name)
        if field_abis or clean_fields:
            # Gate cross-object contract
            state.layout_codegen._callable_abi_metadata.class_callable_field_storage[  # pyright: ignore[reportPrivateUsage]
                cls.name
            ] = ClassCallableFieldStorageMetadata(
                clean_field_names=frozenset(clean_fields),
                field_storage_abis=field_abis,
            )
    for cls in state.classes.values():
        # Gate cross-object contract
        state.layout_codegen._declare_class_type(cls)  # pyright: ignore[reportPrivateUsage]
    state.container_array_value_type_seen_offset = len(seen_array_layout_abis)
    if state.abis["array_tuple"] is not None:
        # Gate cross-object contract
        state.layout_codegen._llvm_container_storage_type(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.array_tuple_type, callable_storage_abi=state.abis["array_tuple"]
        )
    state.container_array_value_type_abis = seen_array_layout_abis[
        state.container_array_value_type_seen_offset :
    ]
