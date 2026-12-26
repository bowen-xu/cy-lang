"""Construct LLVM ABI layouts for callables, tuples, variants, and exception states."""

from __future__ import annotations

from typing import cast

from cyc.codegen.callable_storage_meta import (
    child_callable_storage_abi,
    tuple_element_callable_storage_abi,
)
from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.llvm_type_contracts import (
    LLVMValueLike,
    concrete_array_size,
)
from cyc.codegen.llvm_type_host import LLVMTypeCodegenHost
from cyc.codegen.variant_codegen_contracts import (
    VariantInstructionMetadata,
    normalize_variant_member_callable_storage_abis,
    normalize_variant_type,
    variant_member_callable_storage_abi,
    variant_member_callable_storage_abis,
    variant_members,
)
from cyc.hir.nodes import (
    HirArrayType,
    HirConstType,
    HirCrefType,
    HirFuncType,
    HirRefType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
)
from cyc.hir.type_normalization import (
    is_variant_family_type,
    normalize_variant_family_type,
)
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    CallableStorageAbiResolver,
)
from cyc.mir.exception_abi import EXCEPTION_OBJECT_TYPE_NAME
from cyc.mir.ir import MirVar

__all__: list[str] = ["LLVMTypeCodegenCallableAndAggregateAbiMixin"]


class LLVMTypeCodegenCallableAndAggregateAbiMixin:
    """Maintain LLVM layouts for callables and aggregates under legacy and clean ABIs."""

    # Owned by the codegen session; declared here for hosts that compose this mixin alone.
    _callable_storage_abi_resolver: CallableStorageAbiResolver | None = None

    def _clean_callable_storage_abi(
        self: LLVMTypeCodegenHost,
        hir_type: HirType | None,
    ) -> CallableStorageAbi | None:
        """Return the clean callable storage ABI of ``hir_type`` among the declared classes.

        The resolver is rebuilt when the declaration class map is replaced, since every
        memoized entry was resolved against the map the resolver was created with.
        """

        classes = self._hir_class_map
        resolver = self._callable_storage_abi_resolver
        if resolver is None or resolver.classes is not classes:
            resolver = CallableStorageAbiResolver(classes=classes)
            self._callable_storage_abi_resolver = resolver
        return resolver.for_type(hir_type)

    def _llvm_legacy_exception_state_type(
        self: LLVMTypeCodegenHost,
    ) -> object:
        return self._struct_type(
            [
                self._int64,
                self._llvm_type(HirUnresolvedType(name=EXCEPTION_OBJECT_TYPE_NAME)),
            ]
        )

    def _llvm_legacy_exception_state_param_type(
        self: LLVMTypeCodegenHost,
    ) -> object:
        return self._ptr_to(self._llvm_legacy_exception_state_type())

    def _llvm_legacy_callable_function_type(
        self: LLVMTypeCodegenHost,
        hir_type: HirFuncType,
    ) -> object:
        ret_type = self._llvm_legacy_signature_type(hir_type.return_type)
        if self._is_void_type(ret_type):
            ret_type = self._void
        arg_types: list[object] = [self._ptr_to(self._int8)]
        arg_types.extend(
            self._llvm_legacy_signature_type(param) for param in hir_type.params
        )
        arg_types.append(self._llvm_legacy_exception_state_param_type())
        return self._fn_type(ret_type, arg_types)

    def _llvm_clean_function_type(
        self: LLVMTypeCodegenHost,
        hir_type: HirFuncType,
    ) -> object:
        ret_type = self._llvm_clean_signature_type(hir_type.return_type)
        if self._is_void_type(ret_type):
            ret_type = self._void
        arg_types: list[object] = [self._ptr_to(self._int8)]
        arg_types.extend(
            self._llvm_clean_signature_type(param) for param in hir_type.params
        )
        return self._fn_type(ret_type, arg_types)

    def _llvm_legacy_signature_type(
        self: LLVMTypeCodegenHost,
        hir_type: HirType | None,
    ) -> object:
        if isinstance(hir_type, HirFuncType):
            return self._llvm_legacy_callable_type(hir_type)
        if isinstance(hir_type, (HirRefType, HirCrefType)):
            inner = self._llvm_legacy_signature_type(hir_type.inner)
            if self._is_void_type(inner):
                inner = self._int8
            return self._ptr_to(inner)
        if isinstance(hir_type, HirConstType):
            return self._llvm_legacy_signature_type(hir_type.inner)
        if isinstance(hir_type, HirTupleType):
            element_types = [
                self._llvm_legacy_signature_type(element)
                for element in hir_type.elements
            ]
            return self._struct_type(element_types or [self._int64])
        if isinstance(hir_type, HirArrayType):
            return self._array_type(
                self._llvm_legacy_signature_type(hir_type.inner),
                concrete_array_size(hir_type),
            )
        if is_variant_family_type(hir_type):
            return self._llvm_legacy_variant_type(hir_type)
        return self._llvm_type(hir_type)

    def _llvm_legacy_variant_type(
        self: LLVMTypeCodegenHost,
        hir_type: HirVariantType | HirUnionType,
    ) -> object:
        normalized_type = normalize_variant_family_type(hir_type, lambda typ: typ)
        max_size = max(
            (
                self._abi_sizeof(self._llvm_legacy_signature_type(member))
                for member in normalized_type.members
            ),
            default=1,
        )
        return self._struct_type([self._int64, self._array_type(self._int8, max_size)])

    def _llvm_legacy_callable_type(
        self: LLVMTypeCodegenHost,
        hir_type: HirFuncType,
    ) -> object:
        code_pointer = self._ptr_to(self._llvm_legacy_callable_function_type(hir_type))
        return self._struct_type([code_pointer, self._ptr_to(self._int8)])

    def _llvm_clean_callable_type(
        self: LLVMTypeCodegenHost,
        hir_type: HirFuncType,
    ) -> object:
        code_pointer = self._ptr_to(self._llvm_clean_function_type(hir_type))
        return self._struct_type([code_pointer, self._ptr_to(self._int8)])

    def _callable_metadata_uses_clean_abi(
        self: LLVMTypeCodegenHost,
        *,
        callable_abi: str | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> bool:
        return callable_abi == "clean" or (
            callable_storage_abi is not None and callable_storage_abi.kind == "callable"
        )

    def _callable_value_uses_clean_abi(
        self: LLVMTypeCodegenHost,
        value: MirVar | None,
    ) -> bool:
        if value is None:
            return False
        return self._callable_metadata_uses_clean_abi(
            callable_abi=value.callable_abi,
            callable_storage_abi=value.callable_storage_abi,
        )

    def _llvm_variant_member_value_type(
        self: LLVMTypeCodegenHost,
        value_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
    ) -> object:
        """Select the LLVM type of a variant member based on callable storage metadata."""

        if isinstance(
            value_type, HirFuncType
        ) and self._callable_metadata_uses_clean_abi(
            callable_abi=callable_abi,
            callable_storage_abi=callable_storage_abi,
        ):
            return self._llvm_clean_callable_type(value_type)
        if callable_storage_abi is not None:
            return self._llvm_type_for_callable_storage_abi(
                value_type,
                callable_storage_abi,
            )
        return self._llvm_type(value_type)

    def _llvm_variant_member_value_type_from_meta(
        self: LLVMTypeCodegenHost,
        value_type: HirType,
        metadata: VariantInstructionMetadata,
    ) -> object:
        """Resolve the LLVM storage type of a variant member from MIR metadata."""

        return self._llvm_variant_member_value_type(
            value_type,
            callable_storage_abi=metadata.get("callable_storage_abi"),
            callable_abi=metadata.get("callable_abi"),
        )

    def _llvm_variant_member_value_type_from_storage_abi(
        self: LLVMTypeCodegenHost,
        value_type: HirType,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object:
        """Resolve the LLVM storage type of a variant member from the recursive ABI."""

        return self._llvm_variant_member_value_type(
            value_type,
            callable_storage_abi=callable_storage_abi,
        )

    def _llvm_variant_type(
        self: LLVMTypeCodegenHost,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> object:
        """Construct a variant LLVM struct type preserving the tag+max-payload ABI."""

        original_members = variant_members(hir_type)
        normalized_type = normalize_variant_type(hir_type)
        if member_callable_storage_abis is None:
            member_callable_storage_abis = variant_member_callable_storage_abis(
                callable_storage_abi
            )
        member_callable_storage_abis = normalize_variant_member_callable_storage_abis(
            original_members,
            member_callable_storage_abis,
        )

        def member_llvm_type(index: int, member: HirType) -> object:
            member_storage_abi = variant_member_callable_storage_abi(
                member_callable_storage_abis,
                index,
            )
            return self._llvm_variant_member_value_type_from_storage_abi(
                member,
                member_storage_abi,
            )

        max_size = max(
            (
                self._abi_sizeof(member_llvm_type(index, member))
                for index, member in enumerate(normalized_type.members)
            ),
            default=1,
        )
        return self._struct_type([self._int64, self._array_type(self._int8, max_size)])

    def _llvm_type_for_callable_storage_abi(
        self: LLVMTypeCodegenHost,
        hir_type: HirType | None,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object:
        # Derived MIR values such as iterators may only keep a full HIR type; recover
        # the clean ABI from it instead of falling back to the removed legacy callable layout.
        if callable_storage_abi is None:
            callable_storage_abi = self._clean_callable_storage_abi(hir_type)
            if callable_storage_abi is None:
                return self._llvm_type(hir_type)
        if isinstance(hir_type, HirConstType):
            return self._llvm_type_for_callable_storage_abi(
                hir_type.inner,
                callable_storage_abi,
            )
        if (
            isinstance(hir_type, HirFuncType)
            and callable_storage_abi.kind == "callable"
        ):
            return self._llvm_clean_callable_type(hir_type)
        if (
            isinstance(hir_type, (HirRefType, HirCrefType))
            and callable_storage_abi.kind != "ref"
        ):
            # Some MIR ref values directly carry the pointee storage ABI.
            inner_type = self._llvm_type_for_callable_storage_abi(
                hir_type.inner,
                callable_storage_abi,
            )
            if self._is_void_type(inner_type):
                inner_type = self._int8
            return self._ptr_to(inner_type)
        if (
            isinstance(hir_type, (HirRefType, HirCrefType))
            and callable_storage_abi.kind == "ref"
        ):
            child_abi = child_callable_storage_abi(callable_storage_abi, "ref")
            if child_abi is None:
                return self._llvm_type(hir_type)
            inner_type = self._llvm_type_for_callable_storage_abi(
                hir_type.inner,
                child_abi,
            )
            if self._is_void_type(inner_type):
                inner_type = self._int8
            return self._ptr_to(inner_type)
        if isinstance(hir_type, HirArrayType) and callable_storage_abi.kind == "array":
            child_abi = child_callable_storage_abi(callable_storage_abi, "array")
            if child_abi is None:
                return self._llvm_type(hir_type)
            return self._array_type(
                self._llvm_type_for_callable_storage_abi(hir_type.inner, child_abi),
                concrete_array_size(hir_type),
            )
        if isinstance(hir_type, HirTupleType) and callable_storage_abi.kind == "tuple":
            return self._llvm_tuple_type_for_abi(
                hir_type,
                callable_storage_abi=callable_storage_abi,
            )
        if is_variant_family_type(hir_type) and callable_storage_abi.kind == "variant":
            return self._llvm_variant_type(
                hir_type,
                callable_storage_abi=callable_storage_abi,
            )
        if callable_storage_abi.kind == "fields":
            return self._llvm_type(hir_type)
        return self._llvm_type(hir_type)

    def _attach_clean_callable_function_type(
        self: LLVMTypeCodegenHost,
        code_pointer: object,
        hir_type: HirFuncType,
        *,
        name: str,
    ) -> tuple[ContainerIRValueLike, object]:
        """Recover the function type required for indirect calls to an opaque callable code pointer."""

        function_type = self._llvm_clean_function_type(hir_type)
        pointer_value = cast(LLVMValueLike, code_pointer)
        try:
            pointee = pointer_value.type.pointee
        except AttributeError:
            # Native opaque pointers may validly lack pointee metadata; reconstruct the type
            # at the provider boundary from the resolved HIR callable signature
            # without guessing internal LLVM state.
            pointee = None
        if pointee is not None and self._is_function_type(pointee):
            return cast(ContainerIRValueLike, code_pointer), pointee
        typed_pointer = self._bitcast(
            code_pointer,
            self._ptr_to(function_type),
            name=name,
        )
        return cast(ContainerIRValueLike, typed_pointer), function_type

    def _llvm_clean_signature_type(
        self: LLVMTypeCodegenHost,
        hir_type: HirType | None,
    ) -> object:
        return self._llvm_type_for_callable_storage_abi(
            hir_type,
            self._clean_callable_storage_abi(hir_type),
        )

    def _llvm_tuple_type_for_abi(
        self: LLVMTypeCodegenHost,
        hir_type: HirTupleType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> object:
        element_types: list[object] = []
        for index, element_type in enumerate(hir_type.elements):
            element_storage_abi = tuple_element_callable_storage_abi(
                callable_storage_abi,
                index,
            )
            if element_storage_abi is not None:
                element_types.append(
                    self._llvm_type_for_callable_storage_abi(
                        element_type,
                        element_storage_abi,
                    )
                )
            else:
                element_types.append(self._llvm_legacy_signature_type(element_type))
        return self._struct_type(element_types or [self._int64])
