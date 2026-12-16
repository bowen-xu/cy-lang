"""Union, cleanup, and lifecycle probes for the callable storage ABI gate."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, cast, override

from cyc.hir.nodes import (
    HirClass,
    HirExpression,
    HirFuncType,
    HirNameRef,
    HirTupleLiteral,
    HirType,
    HirUnionType,
    HirVariantConsExpr,
    HirVariantType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.module_abi import ClassCallableFieldStorageMetadata
from tools.compiler_gate_probe_contract import compiler_gate_probe_errors

__all__: list[str] = []


class _DescribedValue(Protocol):
    """Gate probe value exposing the stable callable-ABI description API."""

    def describe(self) -> str:
        """Return the stable ABI description used by probe assertions."""

        ...


class _AbiNode(Protocol):
    """Recursive callable-storage ABI node consumed by this probe."""

    children: tuple[_AbiNode | None, ...]

    def describe(self) -> str:
        """Return the stable textual representation used by the gate."""

        ...


class _Module(Protocol):
    globals: dict[str, object]

    def __getattr__(self, name: str) -> object:
        """Expose backend-specific module helpers without leaking ``Any``."""

        ...


class _Builder(Protocol):
    def ret_void(self) -> object:
        """Emit the probe function's void return."""

        ...


class _Function(Protocol):
    def append_basic_block(self, name: str) -> object:
        """Create a basic block for a probe function."""

        ...


class _LlHelpers(Protocol):
    def create_function_type(self, return_type: object, arg_types: list[object]) -> object:
        """Build a backend function type."""

        ...

    def create_function(self, module: object, function_type: object, name: str) -> _Function:
        """Create a backend function in a probe module."""

        ...

    def create_ir_builder_at(self, block: object) -> _Builder:
        """Create a builder positioned at a probe block."""

        ...

    def create_constant(self, value_type: object, value: object) -> object:
        """Create a backend constant for the union extraction probe."""

        ...


class _CallableAbiMetadata(Protocol):
    class_callable_field_storage: dict[str, ClassCallableFieldStorageMetadata]


class _CodeGen:
    """Minimal codegen capability consumed by this gate fragment."""

    _llvm_module: _Module
    _void: object
    _builder: _Builder
    _llvm_type: Callable[[HirType | None], object]
    _callable_abi_metadata: _CallableAbiMetadata

    def __init__(self, name: str) -> None:
        """Describe the constructor shape of the test codegen fixture."""

        _ = name
        self._llvm_module = cast(_Module, cast(object, None))
        self._void = None
        self._builder = cast(_Builder, cast(object, None))
        self._llvm_type = cast(Callable[[HirType | None], object], None)
        raise NotImplementedError

    def _cleanup_fn_for_type(
        self, hir_type: HirType, *, callable_storage_abi: CallableStorageAbi
    ) -> object:
        """Emit a cleanup helper for a typed container value."""

        _ = (hir_type, callable_storage_abi)
        raise NotImplementedError

    def set_codegen_builder(self, builder: object) -> None:
        """Install the temporary probe builder."""

        _ = builder
        raise NotImplementedError

    def _dtor_wrapper_for_variant(
        self,
        hir_type: HirType,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None = None,
    ) -> object:
        """Emit a lifecycle destructor wrapper for a typed variant."""

        _ = (hir_type, member_callable_storage_abis)
        raise NotImplementedError

    def set_llvm_type_probe(self, probe: Callable[[HirType | None], object]) -> None:
        """Install a temporary layout probe."""

        _ = probe
        raise NotImplementedError

    def _variant_return_member_index(
        self, variant_type: HirVariantType, source_type: HirType
    ) -> int | None:
        """Select a variant member using HIR type identity."""

        _ = (variant_type, source_type)
        raise NotImplementedError

    def _llvm_type_for_callable_storage_abi(
        self, hir_type: HirType, callable_storage_abi: CallableStorageAbi | None
    ) -> object:
        """Resolve an LLVM type using recursive callable-storage metadata."""

        _ = (hir_type, callable_storage_abi)
        raise NotImplementedError

    def _llvm_variant_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> object:
        """Build the LLVM variant type for a storage ABI."""

        _ = (hir_type, callable_storage_abi)
        raise NotImplementedError

    def _extract_callable_union_arg(self, variant_value: object, member_type: HirType) -> object:
        """Extract a callable union member from a backend value."""

        _ = (variant_value, member_type)
        raise NotImplementedError

    def register_hir_classes(self, classes: list[HirClass]) -> None:
        """Register HIR classes on the codegen probe."""

        _ = classes
        raise NotImplementedError

    def _declare_class_type(self, cls: HirClass) -> None:
        """Declare an HIR class LLVM struct type."""

        _ = cls
        raise NotImplementedError

    def _variant_contains_runtime_callable_storage(self, hir_type: HirType) -> bool:
        """Check whether a variant contains runtime callable storage."""

        _ = hir_type
        raise NotImplementedError


class _Lowerer(Protocol):
    _classes: dict[str, HirClass]

    def _expr_matches_clean_callable_storage(
        self,
        expression: HirExpression,
        hir_type: HirType,
        expected: CallableStorageAbi | None,
        clean_locals: set[str],
    ) -> bool:
        """Match a HIR expression against recursive clean-storage metadata."""

        ...


class _CallableStorageVerifyState(Protocol):
    """Explicit state contract for union/cleanup callable-storage probes."""

    ll: _LlHelpers
    layout_codegen: _CodeGen
    LLVMCodeGen: type[_CodeGen]
    RecordingCodeGen: type[_CodeGen]
    variant_type: HirVariantType
    lifecycle_variant_type: HirType
    callable_int: HirType
    list_tuple_type: HirType
    dict_tuple_type: HirType
    set_tuple_type: HirType
    array_tuple_type: HirType
    set_array_type: HirType
    container_ptr: object
    container_cleanup_seen_offset: int
    fn: _Function
    block: object
    abis: dict[str, CallableStorageAbi | None]
    seen_array_cleanup_abis: list[CallableStorageAbi | None]
    seen_container_cleanup_abis: list[tuple[str, CallableStorageAbi | None]]
    seen_array_retain_abis: list[CallableStorageAbi | None]
    seen_layout_variant_member_abis: list[tuple[str | None, ...] | None]
    seen_variant_destroy_member_abis: list[tuple[str | None, ...] | None]
    errors: list[str]
    HirUnionType: Callable[..., HirUnionType]
    HirNameRef: Callable[..., HirNameRef]
    HirTupleLiteral: Callable[..., HirTupleLiteral]
    HirVariantConsExpr: Callable[..., HirVariantConsExpr]
    classes: dict[str, HirClass]
    clean_callable_storage_abi_for_type: Callable[..., CallableStorageAbi | None]
    MirLowerer: Callable[[], _Lowerer]
    exception_scanner_clean_context_omissions: Callable[[], list[str]]
    checks: dict[str, bool]
    thunk_member_selection_uses_hir_key: bool
    array_cleanup_wrapper_abis: list[CallableStorageAbi | None]
    set_array_retain_abis: list[CallableStorageAbi | None]
    container_cleanup_abis: list[tuple[str, CallableStorageAbi | None]]
    runtime_lifecycle_layout_member_abis: list[tuple[str | None, ...] | None]
    runtime_lifecycle_destroy_member_abis: list[tuple[str | None, ...] | None]
    union_extract_abis: list[str | None]
    union_constructor_match_ok: bool
    union_runtime_callable_storage_ok: bool
    exception_scanner_context_omissions: list[str]


def _describe_storage_abi(value: object) -> str | None:
    """Describe an optional ABI value without widening the gate state contract."""

    if value is None:
        return None
    return cast(_DescribedValue, value).describe()


def run(state: _CallableStorageVerifyState) -> object:
    """Run combined probes for union, cleanup, and exception scanner."""
    array_cleanup_wrapper_seen_offset = len(state.seen_array_cleanup_abis)
    if state.abis["array_tuple"] is not None:
        # gate probe inspects cleanup capability  # gate cross-object contract
        _ = state.layout_codegen._cleanup_fn_for_type(  # pyright: ignore[reportPrivateUsage]
            state.array_tuple_type, callable_storage_abi=state.abis["array_tuple"]
        )
    state.container_cleanup_abis = state.seen_container_cleanup_abis[
        state.container_cleanup_seen_offset :
    ]
    state.array_cleanup_wrapper_abis = state.seen_array_cleanup_abis[
        array_cleanup_wrapper_seen_offset:
    ]
    state.set_array_retain_abis = []
    runtime_lifecycle_layout_seen_offset = len(state.seen_layout_variant_member_abis)
    runtime_lifecycle_destroy_seen_offset = len(state.seen_variant_destroy_member_abis)
    if state.abis["lifecycle_variant"] is not None:
        # gate probe inspects variant lifecycle destructor wrapper  # gate cross-object contract
        _ = state.layout_codegen._dtor_wrapper_for_variant(  # pyright: ignore[reportPrivateUsage]
            state.lifecycle_variant_type,
            member_callable_storage_abis=state.abis["lifecycle_variant"].children_for("variant"),
        )
    state.runtime_lifecycle_layout_member_abis = state.seen_layout_variant_member_abis[
        runtime_lifecycle_layout_seen_offset:
    ]
    state.runtime_lifecycle_destroy_member_abis = state.seen_variant_destroy_member_abis[
        runtime_lifecycle_destroy_seen_offset:
    ]
    thunk_member_selection_uses_hir_key = False
    thunk_codegen = state.LLVMCodeGen("callable_storage_abi_gate_thunk_member_selection")
    # gate probe replaces layout lookup temporarily  # gate cross-object contract
    original_thunk_llvm_type = thunk_codegen._llvm_type  # pyright: ignore[reportPrivateUsage]

    def fail_thunk_llvm_type(hir_type: HirType | None) -> object:
        _ = hir_type
        raise AssertionError("callable thunk variant member selection must not use LLVM layout")

    try:
        thunk_codegen.set_llvm_type_probe(fail_thunk_llvm_type)
        thunk_member_selection_uses_hir_key = (
            # gate probe checks HIR-key selection  # gate cross-object contract
            thunk_codegen._variant_return_member_index(  # pyright: ignore[reportPrivateUsage]
                state.variant_type, state.variant_type.members[0]
            )
            == 0
        )
    except AssertionError as exc:
        state.errors.append(str(exc))
    finally:
        thunk_codegen.set_llvm_type_probe(original_thunk_llvm_type)
    state.thunk_member_selection_uses_hir_key = thunk_member_selection_uses_hir_key
    union_type = state.HirUnionType(members=list(state.variant_type.members))
    union_extract_abis: list[str | None] = []

    base_codegen = state.LLVMCodeGen

    class UnionExtractRecordingCodeGen(base_codegen):
        """Record recursive callable storage ABI used by union extract."""

        @override
        def _llvm_type_for_callable_storage_abi(
            self,
            hir_type: HirType,
            callable_storage_abi: CallableStorageAbi | None,
        ) -> object:
            if repr(hir_type) == repr(state.variant_type.members[0]):
                union_extract_abis.append(_describe_storage_abi(callable_storage_abi))
            return super()._llvm_type_for_callable_storage_abi(hir_type, callable_storage_abi)

    union_codegen = UnionExtractRecordingCodeGen("callable_storage_abi_gate_union_extract")
    union_codegen.register_hir_classes(list(state.classes.values()))
    for cls in state.classes.values():
        field_abis: dict[str, CallableStorageAbi] = {}
        clean_fields: set[str] = set()
        for field_name, field_type in cls.field_types.items():
            field_abi = state.clean_callable_storage_abi_for_type(
                field_type, classes=state.classes
            )
            if field_abi is not None:
                field_abis[field_name] = field_abi
                if isinstance(field_type, HirFuncType):
                    clean_fields.add(field_name)
        if field_abis or clean_fields:
            # gate probe registers class callable storage metadata  # gate cross-object contract
            union_codegen._callable_abi_metadata.class_callable_field_storage[  # pyright: ignore[reportPrivateUsage]
                cls.name
            ] = ClassCallableFieldStorageMetadata(
                clean_field_names=frozenset(clean_fields),
                field_storage_abis=field_abis,
            )
    for cls in state.classes.values():
        # gate probe declares class layouts  # gate cross-object contract
        union_codegen._declare_class_type(cls)  # pyright: ignore[reportPrivateUsage]
    union_abi = state.clean_callable_storage_abi_for_type(union_type, classes=state.classes)
    if union_abi is None:
        state.errors.append("union callable storage ABI was not inferred")
    else:
        state.fn = state.ll.create_function(
            # gate probe inspects test codegen module  # gate cross-object contract
            union_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            # gate probe inspects test codegen type  # gate cross-object contract
            state.ll.create_function_type(union_codegen._void, []),  # pyright: ignore[reportPrivateUsage]
            "probe",
        )
        state.block = state.fn.append_basic_block("entry")
        union_codegen.set_codegen_builder(state.ll.create_ir_builder_at(state.block))
        union_value = state.ll.create_constant(
            # gate probe inspects variant layout  # gate cross-object contract
            union_codegen._llvm_variant_type(  # pyright: ignore[reportPrivateUsage]
                union_type, callable_storage_abi=union_abi
            ),
            None,
        )
        union_extract_abis.clear()
        # gate probe inspects union extraction  # gate cross-object contract
        _ = union_codegen._extract_callable_union_arg(  # pyright: ignore[reportPrivateUsage]
            union_value, state.variant_type.members[0]
        )
        # gate probe closes the temporary function  # gate cross-object contract
        _ = union_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage]
    union_constructor_match_ok = False
    try:
        union_value_ref = state.HirNameRef(name="f")
        union_value_ref.resolved_type = state.callable_int
        union_tuple_value = state.HirTupleLiteral(elements=[union_value_ref])
        union_tuple_value.resolved_type = union_type.members[0]
        union_constructor = state.HirVariantConsExpr(
            variant_type=union_type,
            value=union_tuple_value,
            selected_index=0,
        )
        union_constructor.resolved_type = union_type
        union_lowerer = state.MirLowerer()
        # gate probe registers classes on MIR lowerer  # gate cross-object contract
        union_lowerer._classes.update(state.classes)  # pyright: ignore[reportPrivateUsage]
        # gate probe inspects MIR matcher  # gate cross-object contract
        union_constructor_match_ok = union_lowerer._expr_matches_clean_callable_storage(  # pyright: ignore[reportPrivateUsage]
            union_constructor, union_type, union_abi, {"f"}
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "union variant constructor recursive storage probe failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    runtime_storage_codegen = UnionExtractRecordingCodeGen(
        "callable_storage_abi_gate_union_runtime_callable_storage"
    )
    runtime_storage_codegen.register_hir_classes(list(state.classes.values()))
    union_runtime_callable_storage_ok = (
        union_abi is not None
        # gate probe inspects variant storage capability  # gate cross-object contract
        and runtime_storage_codegen._variant_contains_runtime_callable_storage(union_type)  # pyright: ignore[reportPrivateUsage]
    )
    state.union_extract_abis = union_extract_abis
    state.union_constructor_match_ok = union_constructor_match_ok
    state.union_runtime_callable_storage_ok = union_runtime_callable_storage_ok
    state.exception_scanner_context_omissions = state.exception_scanner_clean_context_omissions()
    state.checks = {}
