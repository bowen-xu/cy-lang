"""Emit memory loads, pointer arithmetic, and raw allocations."""

from __future__ import annotations

from typing import cast, override

from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.memory_contracts import (
    IRValueLike,
    class_base_address_layout,
    constant_index,
    ir_integer_width,
    ir_pointer_pointee,
    ir_struct_element_count,
    ir_value_type,
    mir_var_from_operand,
    optional_ir_pointer_pointee,
    required_dest,
    required_lhs,
    required_rhs,
)
from cyc.codegen.memory_host import MemoryCodegenMixinBase
from cyc.codegen.target_layout import target_storage_size
from cyc.hir.nodes import (
    HirArrayType,
    HirCrefType,
    HirLiteral,
    HirPtrType,
    HirRefType,
    HirTupleType,
    HirType,
    HirUrefType,
)
from cyc.hir.type_identity import is_str_hir_type
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.ir import MirInstr, MirVar

__all__: list[str] = ["MemoryCodegenLoadAndPointersMixin"]


class MemoryCodegenLoadAndPointersMixin(  # pyright: ignore[reportImplicitAbstractClass]  # host
    MemoryCodegenMixinBase,
):
    """Handle loads, pointer arithmetic, raw allocations, and pointer metadata."""

    @override
    def _coerce_store_value(
        self,
        source: IRValueLike,
        destination_pointee: object,
        destination_hir_type: HirType | None = None,
    ) -> ContainerIRValueLike:
        """Convert the value to be stored into the destination pointee's stable ABI layout."""

        source_type = ir_value_type(source)
        source_pointee = (
            optional_ir_pointer_pointee(source_type)
            if self._is_pointer_type(source_type)
            else None
        )
        if (
            source_pointee is not None
            and not self._is_pointer_type(destination_pointee)
            and self._llvm_types_equivalent(source_pointee, destination_pointee)
        ):
            source = self._load(source, name="agg_copy")
            source_type = ir_value_type(source)
        elif self._is_pointer_type(source_type) and (
            self._is_array_type(destination_pointee)
            or self._is_literal_struct_type(destination_pointee)
        ):
            aggregate_pointer = self._bitcast(
                source,
                self._ptr_to(destination_pointee),
                name="agg_copy_ptr",
            )
            source = self._load(aggregate_pointer, name="agg_copy")
            source_type = ir_value_type(source)
        if (
            self._is_int_type(source_type)
            and self._is_literal_struct_type(destination_pointee)
            and self._llvm_types_equivalent(destination_pointee, self._vref_type)
        ):
            source = self._null(self._vref_type)
            source_type = ir_value_type(source)
        if self._is_int_type(destination_pointee) and self._is_pointer_type(
            source_type
        ):
            return cast(
                ContainerIRValueLike, self._ptrtoint(source, destination_pointee)
            )
        if self._is_int_type(source_type) and self._is_pointer_type(
            destination_pointee
        ):
            return cast(
                ContainerIRValueLike, self._inttoptr(source, destination_pointee)
            )
        if self._is_pointer_type(source_type) and source_type != destination_pointee:
            return cast(
                ContainerIRValueLike, self._bitcast(source, destination_pointee)
            )
        if (
            self._is_literal_struct_type(source_type)
            and self._is_literal_struct_type(destination_pointee)
            and self._llvm_types_equivalent(source_type, destination_pointee)
        ):
            return cast(ContainerIRValueLike, source)
        if source_type != destination_pointee:
            return cast(
                ContainerIRValueLike,
                self._coerce_value_to_type(
                    source,
                    destination_pointee,
                    target_unsigned=self._is_unsigned_type(destination_hir_type),
                ),
            )
        return cast(ContainerIRValueLike, source)

    @override
    def _emit_load(
        self,
        instruction: MirInstr,
    ) -> None:
        destination = required_dest(instruction)
        pointer = self._get_operand(required_lhs(instruction))
        pointer_type = ir_value_type(pointer)
        if self._is_int_type(pointer_type):
            self._trap_if_null(pointer, "null_ref_load")
            pointer = self._inttoptr(pointer, self._ptr_to(self._int64))
            pointer_type = ir_value_type(pointer)
        elif self._is_nullable_ref_value(pointer):
            self._trap_if_null(pointer, "null_ref_load")
        if not (self._is_alloca_value(pointer) or self._is_pointer_type(pointer_type)):
            raise TypeError(
                f"Cannot load from non-pointer value {pointer} of type {pointer_type}"
            )
        pointee = optional_ir_pointer_pointee(pointer_type)
        if (
            is_str_hir_type(destination.type)
            and pointee is not None
            and self._is_literal_struct_type(pointee)
        ):
            resolved_layout = self._llvm_type_for_mir_var(destination)
            if self._llvm_types_equivalent(pointee, resolved_layout):
                # Field GEP may preserve the aggregate type while losing inner pointer metadata.
                pointer = self._bitcast(pointer, self._ptr_to(resolved_layout))
        result = self._load(pointer, name=destination.name.strip("%"))
        result = self._annotate_pointer_from_hir_type(result, destination)
        destination_type = cast(HirType | None, destination.type)
        self._mark_unsigned(result, destination_type)
        _ = self._bind_mir_var(destination, result)

    @override
    def _annotate_pointer_from_hir_type(
        self,
        value: IRValueLike,
        variable: MirVar | None,
    ) -> IRValueLike:
        """Recover pointee metadata of a native opaque pointer from the MIR resolved layout."""

        value_type = ir_value_type(value)
        if not self._is_pointer_type(value_type):
            return value
        hir_type = cast(HirType | None, variable.type) if variable is not None else None
        target_pointee: object | None = None
        if variable is not None and isinstance(hir_type, (HirRefType, HirCrefType)):
            # ref/cref can wrap a callable container; reuse MIR storage metadata,
            # rather than bypassing the clean callable ABI with generic HirFuncType lowering.
            target_pointer = self._llvm_type_for_mir_var(variable)
            target_pointee = optional_ir_pointer_pointee(target_pointer)
        elif isinstance(hir_type, HirUrefType):
            # Language ABI for uref is an opaque i8 pointer without typed inner HIR.
            target_pointee = self._int8
        elif variable is not None and (
            isinstance(hir_type, (HirArrayType, HirTupleType))
            or is_variant_family_type(hir_type)
        ):
            target_pointee = self._llvm_type_for_mir_var(variable)
        if target_pointee is None:
            return value
        current_pointee = optional_ir_pointer_pointee(value_type)
        # Self-referential class fields may carry forward-placeholder types; MIR resolved type is the actual layout.
        if current_pointee is not None and self._llvm_types_equivalent(
            current_pointee, target_pointee
        ):
            return value
        pointer_name = variable.name.strip("%") if variable is not None else "ptr"
        annotated = self._bitcast(
            value,
            self._ptr_to(target_pointee),
            name=f"{pointer_name}_typed",
        )
        if self._is_known_nonnull_address(value):
            self._mark_known_nonnull_address(annotated)
        return annotated

    @override
    def _emit_ptr_add(
        self,
        instruction: MirInstr,
    ) -> None:
        destination = required_dest(instruction)
        lhs_operand = required_lhs(instruction)
        lhs_var = mir_var_from_operand(lhs_operand)
        is_raw_ptr = isinstance(
            lhs_var.type if lhs_var is not None else None, HirPtrType
        ) or isinstance(destination.type, HirPtrType)
        pointer = self._get_operand(lhs_operand)
        offset = self._get_operand(required_rhs(instruction))
        pointer_type = ir_value_type(pointer)
        offset_type = ir_value_type(offset)
        if self._is_int_type(pointer_type):
            if not is_raw_ptr:
                self._trap_if_null(pointer, "null_ref_ptradd")
            target_type = self._llvm_type_for_mir_var(destination)
            pointer_type = (
                target_type
                if self._is_pointer_type(target_type)
                else self._ptr_to(self._int64)
            )
            pointer = self._inttoptr(pointer, pointer_type)
            pointer_type = ir_value_type(pointer)
        elif not is_raw_ptr and self._is_nullable_ref_value(pointer):
            self._trap_if_null(pointer, "null_ref_ptradd")
        if not self._is_pointer_type(pointer_type):
            raise TypeError(f"PTR_ADD requires pointer, got {pointer_type}")
        if not self._is_int_type(offset_type):
            raise TypeError(f"PTR_ADD offset must be integer, got {offset_type}")
        if ir_integer_width(offset_type) != ir_integer_width(self._int64):
            offset = self._coerce_value_to_type(offset, self._int64)
        result = self._gep(pointer, [offset], name=destination.name.strip("%"))
        _ = self._bind_mir_var(destination, result)

    @override
    def _emit_ptr_diff(
        self,
        instruction: MirInstr,
    ) -> None:
        destination = required_dest(instruction)
        lhs_operand = required_lhs(instruction)
        rhs_operand = required_rhs(instruction)
        lhs_var = mir_var_from_operand(lhs_operand)
        rhs_var = mir_var_from_operand(rhs_operand)
        left = self._get_operand(lhs_operand)
        right = self._get_operand(rhs_operand)
        left_type = ir_value_type(left)
        right_type = ir_value_type(right)
        if not self._is_pointer_type(left_type) or not self._is_pointer_type(
            right_type
        ):
            raise TypeError(
                f"PTR_DIFF requires pointers, got {left_type} and {right_type}"
            )
        if not isinstance(lhs_var.type if lhs_var is not None else None, HirPtrType):
            self._trap_if_null(left, "null_ref_ptrdiff_left")
        if not isinstance(rhs_var.type if rhs_var is not None else None, HirPtrType):
            self._trap_if_null(right, "null_ref_ptrdiff_right")
        value_name = destination.name.strip("%")
        left_address = self._ptrtoint(
            left,
            self._int64,
            name=f"{value_name}_left_addr",
        )
        right_address = self._ptrtoint(
            right,
            self._int64,
            name=f"{value_name}_right_addr",
        )
        byte_difference = self._sub(
            left_address,
            right_address,
            name=f"{value_name}_byte_diff",
        )
        element_size = target_storage_size(self, ir_pointer_pointee(left_type))
        result = self._sdiv(
            byte_difference,
            element_size,
            name=value_name,
        )
        _ = self._bind_mir_var(destination, result)

    @override
    def _emit_raw_alloc(
        self,
        instruction: MirInstr,
    ) -> None:
        destination = required_dest(instruction)
        count = self._get_operand(required_lhs(instruction))
        count_type = ir_value_type(count)
        if not self._is_int_type(count_type):
            raise TypeError(f"alloc count must be integer, got {count_type}")
        if ir_integer_width(count_type) != ir_integer_width(self._int64):
            count = self._coerce_value_to_type(count, self._int64)
        raw_element_type = (
            instruction.rhs.value if instruction.rhs is not None else None
        )
        element_type = (
            raw_element_type if isinstance(raw_element_type, HirType) else None
        )
        result_type = self._llvm_type_for_mir_var(destination)
        llvm_element_type = (
            ir_pointer_pointee(result_type)
            if self._is_pointer_type(result_type)
            else self._llvm_type(element_type)
        )
        if self._is_void_type(llvm_element_type):
            llvm_element_type = self._int8
        raw_pointer = self._call(
            self._get_global("cy_alloc"),
            [target_storage_size(self, llvm_element_type), count],
            name=f"{destination.name.strip('%')}_raw",
        )
        result = self._bitcast(
            raw_pointer,
            result_type,
            name=destination.name.strip("%"),
        )
        _ = self._bind_mir_var(destination, result)

    @override
    def _emit_raw_dealloc(
        self,
        instruction: MirInstr,
    ) -> None:
        lhs_operand = required_lhs(instruction)
        lhs_var = mir_var_from_operand(lhs_operand)
        dealloc_hir_type = (
            instruction.rhs.value
            if instruction.rhs is not None
            else (lhs_var.type if lhs_var is not None else None)
        )
        allow_null = isinstance(dealloc_hir_type, (HirPtrType, HirUrefType))
        pointer = self._get_operand(lhs_operand)
        pointer_type = ir_value_type(pointer)
        if self._is_int_type(pointer_type):
            if not allow_null:
                self._trap_if_null(pointer, "null_dealloc")
            pointer = self._inttoptr(pointer, self._ptr_to(self._int8))
            pointer_type = ir_value_type(pointer)
        elif not allow_null and self._is_nullable_ref_value(pointer):
            self._trap_if_null(pointer, "null_dealloc")
        if not self._is_pointer_type(pointer_type):
            raise TypeError(f"dealloc requires pointer, got {pointer_type}")
        raw_pointer = self._bitcast(
            pointer,
            self._ptr_to(self._int8),
            name="raw_dealloc_ptr",
        )
        _ = self._call(self._get_global("cy_dealloc"), [raw_pointer])

    @override
    def _emit_gep(
        self,
        instruction: MirInstr,
    ) -> None:
        destination = required_dest(instruction)
        left_operand = required_lhs(instruction)
        left_variable = mir_var_from_operand(left_operand)
        pointer = self._get_operand(left_operand)
        pointer = self._annotate_pointer_from_hir_type(
            pointer,
            left_variable,
        )
        is_base_nonnull = self._is_known_nonnull_address(pointer)
        is_inbounds_gep = False
        if instruction.rhs is not None and instruction.rhs.kind == "var":
            index = self._get_operand(instruction.rhs)
            index_type = ir_value_type(index)
            if self._is_int_type(index_type) and ir_integer_width(
                index_type
            ) != ir_integer_width(self._int32):
                index = self._coerce_value_to_type(index, self._int32)
            if is_base_nonnull:
                is_inbounds_gep = _is_nonempty_fixed_array_variable(left_variable)
        else:
            raw_index = constant_index(instruction.rhs)
            index = self._const_i32(raw_index)
            if is_base_nonnull:
                pointee = optional_ir_pointer_pointee(ir_value_type(pointer))
                is_inbounds_gep = _is_inbounds_gep_constant_index(
                    left_variable,
                    pointee,
                    raw_index,
                    is_literal_struct=(
                        pointee is not None and self._is_literal_struct_type(pointee)
                    ),
                )
        result = self._gep(
            pointer,
            [self._const_i32(0), index],
            name=destination.name.strip("%"),
        )
        if is_inbounds_gep:
            self._mark_known_nonnull_address(result)
        _ = self._bind_mir_var(destination, result)

    @override
    def _emit_class_base_addr(
        self,
        instruction: MirInstr,
    ) -> None:
        destination = required_dest(instruction)
        pointer = self._get_operand(required_lhs(instruction))
        layout = class_base_address_layout(instruction.rhs)
        adjusted = self._adjust_class_pointer(
            pointer,
            self._type_name(layout.actual_type),
            self._type_name(layout.target_type),
        )
        target_type = self._llvm_type(cast(HirType | None, destination.type))
        if not self._is_pointer_type(target_type):
            target_type = self._ptr_to(target_type)
        adjusted = self._coerce_value_to_type(adjusted, target_type)
        _ = self._bind_mir_var(destination, adjusted)


def _static_fixed_array_length(array_type: HirArrayType) -> int | None:
    """Return the static element count of a fixed-size array HIR type when known."""

    size = array_type.size
    if isinstance(size, HirLiteral):
        size = size.value
    if isinstance(size, int) and not isinstance(size, bool) and size >= 0:
        return size
    return None


def _unwrapped_aggregate_hir_type(variable: MirVar | None) -> HirType | None:
    """Return the underlying aggregate HIR type for a direct or reference-typed MIR variable."""

    hir_type = cast(HirType | None, variable.type) if variable is not None else None
    while isinstance(hir_type, (HirRefType, HirCrefType)):
        hir_type = hir_type.inner
    return hir_type


def _is_nonempty_fixed_array_variable(base_variable: MirVar | None) -> bool:
    """Return whether ``base_variable`` denotes a non-empty fixed-size array layout."""

    hir_type = _unwrapped_aggregate_hir_type(base_variable)
    if not isinstance(hir_type, HirArrayType):
        return False
    length = _static_fixed_array_length(hir_type)
    return length is not None and length > 0


def _is_inbounds_gep_constant_index(
    base_variable: MirVar | None,
    pointee_type: object | None,
    index: int,
    *,
    is_literal_struct: bool,
) -> bool:
    """Return whether a ``[0, index]`` GEP stays within an allocated aggregate."""

    if index < 0:
        return False
    hir_type = _unwrapped_aggregate_hir_type(base_variable)
    if isinstance(hir_type, HirArrayType):
        length = _static_fixed_array_length(hir_type)
        return length is not None and index < length
    if pointee_type is not None and is_literal_struct:
        return index < ir_struct_element_count(pointee_type)
    return False
