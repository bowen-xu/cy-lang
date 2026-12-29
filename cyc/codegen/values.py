"""Provide LLVM operand, value coercion, and trap helper capabilities."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.value_codegen_contracts import (
    constant_payload,
    integer_type_width,
    ir_value_type,
    optional_ir_value_name,
    optional_ir_value_type,
    optional_pointer_pointee,
)
from cyc.codegen.value_codegen_host import ValueCodegenHost
from cyc.hir.class_layout import class_base_field_offset, ordered_class_field_types
from cyc.hir.nodes import (
    HirConstrainedProtocolType,
    HirPrimitiveType,
    HirRefType,
    HirType,
    HirUnresolvedType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.type_identity import semantic_type_spelling
from cyc.mir.ir import MirOperand, MirVar

if TYPE_CHECKING:

    class _ValueCodegenHostBase:
        pass

else:
    _ValueCodegenHostBase = ValueCodegenHost

__all__: list[str] = ["LLVMValueCodegenMixin"]


class LLVMValueCodegenMixin(_ValueCodegenHostBase):
    """Shared helpers for mapping MIR operands onto LLVM IR values."""

    def _bind_mir_var(
        self: ValueCodegenHost,
        variable: MirVar,
        value: object,
    ) -> ContainerIRValueLike:
        """Bind a MIR variable object to its LLVM value.

        MIR names are human-oriented and may repeat across scopes or CFG
        construction phases. The object binding is authoritative; the string
        binding remains as a compatibility fallback for older lowering code.
        """
        self._mir_var_cache[id(variable)] = value
        self._var_cache[variable.name] = value
        return cast(ContainerIRValueLike, value)

    def _lookup_mir_var(
        self: ValueCodegenHost, variable: MirVar
    ) -> ContainerIRValueLike:
        cached = self._mir_var_cache.get(id(variable))
        if cached is not None:
            return cast(ContainerIRValueLike, cached)

        name = variable.name
        if name in self._var_cache:
            return cast(ContainerIRValueLike, self._var_cache[name])
        clean = name.lstrip("%")
        if clean in self._var_cache:
            return cast(ContainerIRValueLike, self._var_cache[clean])
        prefixed = f"%{clean}"
        if prefixed in self._var_cache:
            return cast(ContainerIRValueLike, self._var_cache[prefixed])
        for func in self._func_cache.values():
            for arg in self._function_args(func):
                if arg.name == clean or arg.name == name:
                    return arg
        raise KeyError(f"Unknown variable during LLVM codegen: {name}")

    def _get_operand(
        self: ValueCodegenHost, operand: MirOperand | None
    ) -> ContainerIRValueLike:
        """Resolve a MIR operand to an LLVM Value."""
        if operand is None:
            return self._const_i64(0)

        operand_value = operand.value
        if operand.kind == "var":
            if isinstance(operand_value, MirVar):
                return self._lookup_mir_var(operand_value)
            if self._is_llvm_value(operand_value):
                return operand_value
            raise TypeError(f"Unsupported var operand value: {operand_value!r}")

        if operand.kind == "const":
            operand_type = cast(HirType | None, operand.type)
            llvm_type = (
                self._llvm_type(operand_type) if operand_type is not None else None
            )
            if self._is_void_type(llvm_type):
                llvm_type = None
            if isinstance(operand_value, bool):
                return self._const(
                    llvm_type or self._int1,
                    1 if operand_value else 0,
                )
            if isinstance(operand_value, int):
                if self._is_float_type(llvm_type):
                    return self._const(llvm_type, float(operand_value))
                return self._const(llvm_type or self._int64, operand_value)
            if isinstance(operand_value, float):
                return self._const(llvm_type or self._double, operand_value)
            if operand_value is None:
                if llvm_type is not None:
                    return self._zero_llvm_constant(llvm_type)
                return self._const(self._int64, 0)
            raise TypeError(f"Unsupported const operand value: {operand_value!r}")

        raise TypeError(f"Unsupported operand kind: {operand.kind}")

    def _make_const(
        self: ValueCodegenHost,
        value: float | bool,
        hir_type: HirType | None = None,
    ) -> ContainerIRValueLike:
        llvm_type = self._llvm_type(hir_type) if hir_type is not None else None
        if self._is_void_type(llvm_type):
            llvm_type = None
        if optional_pointer_pointee(llvm_type) is not None and value == 0:
            return self._null(llvm_type)
        if isinstance(value, bool):
            return self._const(llvm_type or self._int1, 1 if value else 0)
        if isinstance(value, float):
            return self._const(llvm_type or self._double, value)
        if self._is_float_type(llvm_type):
            return self._const(llvm_type, float(value))
        return self._const(llvm_type or self._int64, value)

    def _const_i64(self: ValueCodegenHost, value: int) -> ContainerIRValueLike:
        return self._const(self._int64, int(value))

    def _const_i32(self: ValueCodegenHost, value: int) -> ContainerIRValueLike:
        return self._const(self._int32, int(value))

    def _const_i1(self: ValueCodegenHost, value: bool | int) -> ContainerIRValueLike:
        return self._const(self._int1, 1 if bool(value) else 0)

    def _null(self: ValueCodegenHost, typ: object) -> ContainerIRValueLike:
        return self._const(typ, None)

    def _is_null_constant(self: ValueCodegenHost, value: object) -> bool:
        return self._is_constant_value(value) and constant_payload(value) is None

    def _zero_llvm_constant(
        self: ValueCodegenHost, typ: object
    ) -> ContainerIRValueLike:
        if self._is_literal_struct_type(typ) or self._is_array_type(typ):
            return self._null(typ)
        if optional_pointer_pointee(typ) is not None:
            return self._null(typ)
        if self._is_float_type(typ):
            return self._const(typ, 0.0)
        return self._const(typ, 0)

    def _zero_constant_for_type(
        self: ValueCodegenHost, hir_type: HirType | None
    ) -> ContainerIRValueLike:
        llvm_type = self._llvm_type(hir_type) if hir_type is not None else self._int64
        return self._zero_llvm_constant(llvm_type)

    def _coerce_value_to_type(
        self: ValueCodegenHost,
        value: object,
        target_type: object,
        *,
        target_unsigned: bool = False,
    ) -> ContainerIRValueLike:
        value_type = ir_value_type(value)
        if value_type == target_type:
            return cast(ContainerIRValueLike, value)
        if self._is_void_type(value_type) and not self._is_void_type(target_type):
            if optional_pointer_pointee(target_type) is not None:
                return self._null(target_type)
            return self._const(target_type, 0)
        if (
            self._is_literal_struct_type(value_type)
            and self._is_literal_struct_type(target_type)
            and self._llvm_types_equivalent(value_type, target_type)
        ):
            return cast(ContainerIRValueLike, value)
        if (
            self._is_literal_struct_type(value_type)
            and (target_pointee := optional_pointer_pointee(target_type)) is not None
            and self._llvm_types_equivalent(value_type, target_pointee)
        ):
            slot = self._alloca(target_pointee, name="by_value_arg")
            _ = self._store(value, slot)
            return slot
        value_pointee = optional_pointer_pointee(value_type)
        if (
            value_pointee is not None
            and (
                self._is_array_type(target_type)
                or self._is_literal_struct_type(target_type)
            )
            and self._llvm_types_equivalent(value_pointee, target_type)
        ):
            return self._load(value, name="by_value_arg")
        source_unsigned = self._is_unsigned(value)
        primitive_conversion = self._emit_inline_primitive_conversion(
            value,
            target_type,
            source_unsigned=source_unsigned,
            target_unsigned=target_unsigned,
        )
        if primitive_conversion is not None:
            if target_unsigned or (
                source_unsigned
                and self._is_int_type(value_type)
                and self._is_int_type(target_type)
            ):
                self._mark_llvm_unsigned(primitive_conversion)
            return primitive_conversion
        target_pointee = optional_pointer_pointee(target_type)
        if value_pointee is not None and target_pointee is not None:
            casted = self._bitcast(value, target_type)
            if self._is_known_nonnull_address(value):
                self._mark_known_nonnull_address(casted)
            return casted
        if self._is_int_type(value_type) and target_pointee is not None:
            return self._inttoptr(value, target_type)
        if value_pointee is not None and self._is_int_type(target_type):
            return self._ptrtoint(value, target_type)
        if (
            self._is_int_type(value_type)
            and self._is_literal_struct_type(target_type)
            and self._llvm_types_equivalent(target_type, self._vref_type)
        ):
            return self._null(self._vref_type)
        return cast(ContainerIRValueLike, value)

    def _is_known_nonnull_address(self: ValueCodegenHost, value: object) -> bool:
        """Return whether an IR pointer value is statically guaranteed non-null.

        Direct stack allocas, module global variable symbols, and inbounds
        aggregate projections or pointer casts derived exclusively from
        known-nonnull bases without intermediate memory loads cannot be null.
        """
        return (
            self._is_alloca_value(value)
            or self._is_global_variable_value(value)
            or value in self._known_nonnull_values
        )

    def _mark_known_nonnull_address(self: ValueCodegenHost, value: object) -> None:
        """Record a derived IR pointer proven non-null within the active function."""
        value_type = optional_ir_value_type(value)
        if value_type is not None and optional_pointer_pointee(value_type) is not None:
            self._known_nonnull_values.add(value)

    def _is_nullable_ref_value(self: ValueCodegenHost, value: object) -> bool:
        value_type = optional_ir_value_type(value)
        return (
            value_type is not None
            and optional_pointer_pointee(value_type) is not None
            and not self._is_known_nonnull_address(value)
        )

    def _adjust_class_pointer(
        self: ValueCodegenHost,
        pointer: object,
        actual_name: str | None,
        target_name: str | None,
    ) -> ContainerIRValueLike:
        field_index = self._class_pointer_adjustment_field_index(
            actual_name,
            target_name,
        )
        if field_index == 0:
            return cast(ContainerIRValueLike, pointer)
        if actual_name is None:
            raise TypeError("class pointer adjustment requires actual class")
        actual_type = self._class_types.get(actual_name)
        if actual_type is None:
            raise TypeError(f"missing class layout for {actual_name}")
        actual_ptr = self._coerce_value_to_type(pointer, self._ptr_to(actual_type))
        actual_class = self._hir_class_map[actual_name]
        field_count = len(ordered_class_field_types(actual_class, self._hir_class_map))
        indices = (
            [self._const_i32(0), self._const_i32(field_index)]
            if field_index < field_count
            else [self._const_i32(1)]
        )
        adjusted = self._gep(
            actual_ptr,
            indices,
            name=f"{target_name}_base_ptr",
        )
        if self._is_known_nonnull_address(pointer):
            self._mark_known_nonnull_address(adjusted)
        return adjusted

    def _class_pointer_adjustment_field_index(
        self: ValueCodegenHost,
        actual_name: str | None,
        target_name: str | None,
    ) -> int:
        """Return the first field index of the base-view; zero means no adjustment is needed."""

        if not actual_name or not target_name or actual_name == target_name:
            return 0
        actual_cls = self._hir_class_map.get(actual_name)
        if actual_cls is None or target_name not in self._hir_class_map:
            return 0
        field_offset = class_base_field_offset(
            actual_cls, target_name, self._hir_class_map
        )
        if not field_offset:
            return 0
        return field_offset

    def _trap_if_null(self: ValueCodegenHost, value: object, label: str) -> None:
        if (
            self._builder is None
            or self._block_is_terminated()
            or self._is_known_nonnull_address(value)
        ):
            return
        ptr_value = value
        i8_ptr_type = self._ptr_to(self._int8)
        value_type = ir_value_type(value)
        if self._is_int_type(value_type):
            ptr_value = self._inttoptr(value, i8_ptr_type, name=f"{label}_ptr")
        elif (
            optional_pointer_pointee(value_type) is not None
            and value_type != i8_ptr_type
        ):
            ptr_value = self._bitcast(value, i8_ptr_type, name=f"{label}_ptr")
        elif optional_pointer_pointee(value_type) is None:
            return

        ptr_value_type = ir_value_type(ptr_value)
        is_null = self._icmp_unsigned(
            "==",
            ptr_value,
            self._null(ptr_value_type),
            name=f"{label}_is_null",
        )
        ok_block = self._append_basic_block(self._current_function(), f"{label}_ok")
        trap_block = self._append_basic_block(self._current_function(), f"{label}_trap")
        _ = self._cbranch(is_null, trap_block, ok_block)

        self._position_at_end(trap_block)
        panic = self._get_global("cy_panic_null_ref")
        _ = self._call(panic, [])
        _ = self._unreachable()

        self._position_at_end(ok_block)

    def _trap_if_false(self: ValueCodegenHost, condition: object, label: str) -> None:
        if self._builder is None or self._block_is_terminated():
            return
        condition_type = ir_value_type(condition)
        if (
            not self._is_int_type(condition_type)
            or integer_type_width(condition_type) != 1
        ):
            condition = self._icmp_unsigned(
                "!=",
                condition,
                self._const(condition_type, 0),
                name=f"{label}_as_i1",
            )
        ok_block = self._append_basic_block(self._current_function(), f"{label}_ok")
        trap_block = self._append_basic_block(self._current_function(), f"{label}_trap")
        _ = self._cbranch(condition, ok_block, trap_block)

        self._position_at_end(trap_block)
        panic = self._get_global("cy_panic_null_ref")
        _ = self._call(panic, [])
        _ = self._unreachable()

        self._position_at_end(ok_block)

    def _type_name(self: ValueCodegenHost, hir_type: HirType | None) -> str | None:
        if isinstance(hir_type, HirConstrainedProtocolType):
            return self._protocol_runtime_key(hir_type)
        if isinstance(hir_type, HirUnresolvedType):
            return hir_type.name
        if isinstance(hir_type, HirRefType):
            return self._type_name(hir_type.inner)
        if isinstance(hir_type, HirVrefType):
            return self._type_name(hir_type.inner)
        return None

    def _protocol_runtime_key(
        self: ValueCodegenHost, protocol_type: HirConstrainedProtocolType
    ) -> str:
        parts = [
            f"{name}_{self._protocol_type_key(typ)}"
            for name, typ in sorted(protocol_type.associated_types.items())
        ]
        return protocol_type.name + "__" + "__".join(parts)

    def _protocol_type_key(self: ValueCodegenHost, typ: HirType) -> str:
        text = semantic_type_spelling(typ)
        for old, new in (
            ("[", "_"),
            ("]", "_"),
            (", ", "_"),
            (" ", ""),
            ("=", "_"),
            ("|", "_or_"),
            (".", "_"),
        ):
            text = text.replace(old, new)
        return text

    def _is_unsigned(self: ValueCodegenHost, value: object) -> bool:
        name = optional_ir_value_name(value) or ""
        return name in self._unsigned_values or f"%{name}" in self._unsigned_values

    def _mark_unsigned(
        self: ValueCodegenHost, value: object, hir_type: HirType | None
    ) -> None:
        if not self._is_unsigned_type(hir_type):
            return
        self._mark_llvm_unsigned(value)

    def _mark_llvm_unsigned(self: ValueCodegenHost, value: object) -> None:
        name = optional_ir_value_name(value) or ""
        if name:
            self._unsigned_values.add(name)
            self._unsigned_values.add(f"%{name}")

    def _is_unsigned_type(self: ValueCodegenHost, hir_type: HirType | None) -> bool:
        return isinstance(hir_type, HirPrimitiveType) and hir_type.kind in (
            PrimitiveKind.UINT8,
            PrimitiveKind.UINT16,
            PrimitiveKind.UINT32,
            PrimitiveKind.UINT64,
        )
