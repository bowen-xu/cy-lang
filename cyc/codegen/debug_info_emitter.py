"""在 ``-g / --debug`` 编译模式下将 MIR 源码坐标与局部栈槽发射为 DWARF 元数据。"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from cyc.codegen.debug_manifest import (
    function_display_name,
    function_first_user_span,
    function_is_internal_helper,
)
from cyc.codegen.ir_backend_debug_provider import IRBackendDebugInfoProvider
from cyc.codegen.ir_backend_provider import IRBackendProvider
from cyc.codegen.llvm_type_contracts import concrete_array_size
from cyc.codegen.value_codegen_contracts import (
    ir_value_type,
    optional_ir_value_name,
    optional_pointer_pointee,
)
from cyc.codegen.variant_codegen_contracts import normalize_variant_type
from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirListType,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirUrefType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.source_location import (
    SYNTHETIC_SOURCE_SPAN,
    SourceSpan,
    unicode_column_to_utf8_byte_column_1based,
)
from cyc.hir.type_identity import format_cy_source_type
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.ir import MirFunction, MirInstr, MirVar, Opcode

__all__: list[str] = [
    "DebugInfoCodegenCallbacks",
    "ModuleDebugInfoEmitter",
]

_DW_ATE_BOOLEAN: int = 0x02
_DW_ATE_FLOAT: int = 0x04
_DW_ATE_SIGNED: int = 0x05
_DW_ATE_UNSIGNED: int = 0x07
_DW_ATE_SIGNED_CHAR: int = 0x06


@dataclass(frozen=True, slots=True)
class DebugInfoCodegenCallbacks:
    """向 DWARF 发射器暴露 ``LLVMCodeGen`` 所需的窄类型与指令构造回调。"""

    llvm_type: Callable[[HirType | None], object]
    struct_type: Callable[[list[object]], object]
    array_type: Callable[[object, int], object]
    ptr_to: Callable[[object], object]
    alloca: Callable[[object, str, object], object]
    store: Callable[[object, object, object], object]
    lookup_mir_var: Callable[[MirVar], object]
    current_block: Callable[[], object]
    current_builder: Callable[[], object | None]
    builder_current_function: Callable[[object], object]
    hir_class_map: Mapping[str, HirClass]
    class_types: Mapping[str, object]
    ordered_class_field_names: Callable[[HirClass], list[str]]
    ordered_class_field_types: Callable[[HirClass], list[HirType | None]]
    int8: object
    int64: object
    str_type: object
    vref_type: object


@dataclass(slots=True)
class _ActiveFunctionDebugState:
    """保存单个 LLVM 函数发射期间的 ``DISubprogram`` 与待声明栈槽。"""

    mir_function: MirFunction
    scope: object
    file_scope: object
    source_path: str
    decl_line: int
    current_line: int
    current_column: int
    pending_alloca_slots: dict[int, tuple[str, MirVar, int]]


class ModuleDebugInfoEmitter:
    """负责单个 LLVM module 生命周期内的 DWARF ``DIBuilder`` 元数据发射。"""

    _backend: IRBackendDebugInfoProvider
    _callbacks: DebugInfoCodegenCallbacks
    _default_source_path: str
    _is_optimized: bool
    _debug_builder: object
    _default_file_scope: object
    _finalized: bool
    _file_scopes: dict[str, object]
    _source_lines_cache: dict[str, tuple[str, ...]]
    _di_type_cache: dict[str, object]
    _active_classes: set[str]
    _function_states_by_symbol: dict[str, _ActiveFunctionDebugState]
    _current_state: _ActiveFunctionDebugState | None

    def __init__(
        self,
        *,
        backend: IRBackendDebugInfoProvider,
        llvm_module: object,
        source_path: str,
        is_optimized: bool,
        callbacks: DebugInfoCodegenCallbacks,
    ) -> None:
        """创建绑定至目标 module 的 DWARF 编译单元与缓存索引。"""

        self._backend = backend
        self._callbacks = callbacks
        abs_source = os.path.abspath(source_path)
        self._default_source_path = abs_source
        self._is_optimized = is_optimized
        filename = os.path.basename(abs_source) or "<cy>"
        directory = os.path.dirname(abs_source) or "."
        self._debug_builder = backend.debug_builder_create(
            llvm_module,
            filename,
            directory,
            "cyc",
            is_optimized=is_optimized,
        )
        self._default_file_scope = backend.debug_default_file(self._debug_builder)
        self._finalized = False
        self._file_scopes = {abs_source: self._default_file_scope}
        self._source_lines_cache = {}
        self._di_type_cache = {}
        self._active_classes = set()
        self._function_states_by_symbol = {}
        self._current_state = None

    @classmethod
    def try_create(
        cls,
        *,
        ir_backend: IRBackendProvider,
        llvm_module: object,
        source_path: str | None,
        is_optimized: bool,
        callbacks: DebugInfoCodegenCallbacks,
    ) -> ModuleDebugInfoEmitter | None:
        """当 backend 支持 DWARF 接口且提供了源文件路径时构造发射器。"""

        if not source_path or not isinstance(ir_backend, IRBackendDebugInfoProvider):
            return None
        return cls(
            backend=ir_backend,
            llvm_module=llvm_module,
            source_path=source_path,
            is_optimized=is_optimized,
            callbacks=callbacks,
        )

    def finalize(self) -> None:
        """封口当前编译单元的 DWARF 元数据图（幂等）。"""

        if self._finalized:
            return
        self._backend.debug_builder_finalize(self._debug_builder)
        self._finalized = True

    def configure_new_builder(self, builder: object) -> None:
        """在任意位置新建 ``IRBuilder`` 时，若所属函数含 ``DISubprogram`` 则自动继承当前调试位置。"""

        current_fn = self._callbacks.builder_current_function(builder)
        fn_name = optional_ir_value_name(current_fn) or ""
        state = self._function_states_by_symbol.get(fn_name)
        if state is None:
            return
        self._backend.builder_set_debug_location(
            builder,
            state.scope,
            state.current_line,
            state.current_column,
        )

    def begin_function(
        self,
        function: MirFunction,
        llvm_function: object,
        entry_block: object,
    ) -> None:
        """为用户函数创建 ``DISubprogram``，并在 ``entry`` 块为 SSA 参数生成调试栈槽。"""

        self._current_state = None
        if function_is_internal_helper(function):
            return

        src_path = (
            os.path.abspath(function.debug_source_path)
            if function.debug_source_path
            else self._default_source_path
        )
        file_scope = self._file_scope_for(src_path)
        first_span = function_first_user_span(function)
        decl_line = first_span.start.line if first_span is not None else 1

        ret_di = self._di_type_for_hir_type(function.return_type)
        param_di_types: list[object] = []
        param_index_by_id: dict[int, int] = {}
        user_arg_counter = 0
        for param in function.params:
            clean_name = param.name.lstrip("%")
            if not clean_name.startswith("__cy_"):
                user_arg_counter += 1
                param_index_by_id[id(param)] = user_arg_counter
            param_hir = param.type if isinstance(param.type, HirType) else None
            if (
                clean_name == "self"
                and function.binds_receiver
                and function.owner_type_name
            ):
                cls_di = self._di_type_for_class(function.owner_type_name)
                param_di = self._backend.debug_pointer_type(
                    self._debug_builder,
                    cls_di,
                    f"ref[{function.owner_type_name}]",
                )
            else:
                param_di = self._di_type_for_hir_type(param_hir) or self._int64_di()
            param_di_types.append(param_di)

        display_name = function_display_name(function)
        scope = self._backend.debug_function(
            self._debug_builder,
            file_scope,
            llvm_function,
            display_name,
            function.name,
            decl_line,
            decl_line,
            ret_di,
            param_di_types,
            is_local_to_unit=False,
            is_optimized=self._is_optimized,
        )

        pending_alloca_slots: dict[int, tuple[str, MirVar, int]] = {}
        ssa_param_ids = {id(p) for p in function.params}
        user_param_rank: dict[str, int] = {}
        rank_counter = 0
        for param in function.params:
            clean_name = param.name.lstrip("%")
            if not clean_name.startswith("__cy_"):
                rank_counter += 1
                user_param_rank[clean_name] = rank_counter

        state = _ActiveFunctionDebugState(
            mir_function=function,
            scope=scope,
            file_scope=file_scope,
            source_path=src_path,
            decl_line=decl_line,
            current_line=0,
            current_column=0,
            pending_alloca_slots=pending_alloca_slots,
        )
        self._function_states_by_symbol[function.name] = state
        self._current_state = state

        builder = self._callbacks.current_builder()
        if builder is not None:
            self._backend.builder_set_debug_location(builder, scope, 0, 0)

        for var_name, slot in function.debug_local_slots.items():
            if var_name.startswith("__cy_"):
                continue
            arg_idx = param_index_by_id.get(id(slot), user_param_rank.get(var_name, 0))
            if id(slot) in ssa_param_ids:
                if builder is not None:
                    self._spill_ssa_param_for_debug(
                        state=state,
                        var_name=var_name,
                        slot=slot,
                        arg_index_1based=arg_idx,
                        entry_block=entry_block,
                        builder=builder,
                    )
            else:
                pending_alloca_slots[id(slot)] = (var_name, slot, arg_idx)

    def set_item_location(self, function: MirFunction, item: object | None) -> None:
        """根据当前 MIR 指令或终结符的 ``SourceSpan`` 切换 IRBuilder 的 DWARF 行列坐标。"""

        state = self._function_states_by_symbol.get(function.name)
        if state is None:
            return
        # Clang 约定：静态 alloca 自身必须使用 line=0，否则 ARM64 FastISel 在后续每次物化
        # 栈槽偏移 (add xN, sp, #off) 时都会回跳到变量声明行；声明行号仅写入 dbg.declare。
        if isinstance(item, MirInstr) and item.opcode == Opcode.ALLOCA:
            line, col = (0, 0)
        else:
            span = function.debug_span_for(item)
            line, col = self._dwarf_line_col(state.source_path, span)
        state.current_line = line
        state.current_column = col
        builder = self._callbacks.current_builder()
        if builder is not None:
            self._backend.builder_set_debug_location(builder, state.scope, line, col)

    def after_instruction(self, function: MirFunction, instruction: object) -> None:
        """在翻译完用户 ``Opcode.ALLOCA`` 后立即在同一未终结基本块追加 ``dbg.declare``。"""

        state = self._function_states_by_symbol.get(function.name)
        if state is None or not isinstance(instruction, MirInstr):
            return
        if instruction.opcode != Opcode.ALLOCA or instruction.dest is None:
            return
        entry = state.pending_alloca_slots.pop(id(instruction.dest), None)
        if entry is None:
            return
        var_name, slot, arg_index_1based = entry
        storage_val = self._callbacks.lookup_mir_var(slot)
        var_di = self._di_type_for_storage_slot(
            var_name=var_name,
            slot=slot,
            storage_value=storage_val,
            function=function,
        )
        alloc_span = function.debug_span_for(instruction)
        span_line, _ = self._dwarf_line_col(state.source_path, alloc_span)
        decl_line = span_line if span_line > 0 else state.decl_line
        self._backend.debug_declare_local(
            self._debug_builder,
            state.scope,
            state.file_scope,
            storage_val,
            self._callbacks.current_block(),
            var_name,
            decl_line,
            var_di,
            arg_index_1based=arg_index_1based,
        )

    def end_function(self, function: MirFunction) -> None:
        """将当前函数重置为合成尾部位置并结束函数级调试状态。"""

        state = self._function_states_by_symbol.get(function.name)
        if state is not None:
            state.current_line = 0
            state.current_column = 0
            builder = self._callbacks.current_builder()
            if builder is not None:
                self._backend.builder_set_debug_location(builder, state.scope, 0, 0)
        self._current_state = None

    def _spill_ssa_param_for_debug(
        self,
        *,
        state: _ActiveFunctionDebugState,
        var_name: str,
        slot: MirVar,
        arg_index_1based: int,
        entry_block: object,
        builder: object,
    ) -> None:
        """为不经 ``Opcode.ALLOCA`` 绑定的寄存器参数（如 ``self``）生成独立调试栈槽。"""

        arg_val = self._callbacks.lookup_mir_var(slot)
        arg_ir_type = ir_value_type(arg_val)
        debug_slot = self._callbacks.alloca(arg_ir_type, f"__dbg_{var_name}", builder)
        _ = self._callbacks.store(arg_val, debug_slot, builder)
        var_di = self._di_type_for_storage_slot(
            var_name=var_name,
            slot=slot,
            storage_value=debug_slot,
            function=state.mir_function,
        )
        self._backend.debug_declare_local(
            self._debug_builder,
            state.scope,
            state.file_scope,
            debug_slot,
            entry_block,
            var_name,
            state.decl_line,
            var_di,
            arg_index_1based=arg_index_1based,
        )

    def _di_type_for_storage_slot(
        self,
        *,
        var_name: str,
        slot: MirVar,
        storage_value: object,
        function: MirFunction,
    ) -> object:
        """结合 ``MirVar`` 语义类型与实际 ``alloca`` 存储形态解析准确的 ``DIType``。"""

        allocated_ir_type = optional_pointer_pointee(ir_value_type(storage_value))
        allocated_is_pointer = (
            allocated_ir_type is not None
            and optional_pointer_pointee(allocated_ir_type) is not None
        )
        if (
            var_name == "self"
            and function.binds_receiver
            and function.owner_type_name
        ):
            cls_di = self._di_type_for_class(function.owner_type_name)
            return self._backend.debug_pointer_type(
                self._debug_builder,
                cls_di,
                f"ref[{function.owner_type_name}]",
            )
        slot_hir = slot.type if isinstance(slot.type, HirType) else None
        if slot_hir is not None:
            if (
                isinstance(slot_hir, HirUnresolvedType)
                and slot_hir.name in self._callbacks.hir_class_map
                and allocated_is_pointer
            ):
                cls_di = self._di_type_for_class(slot_hir.name)
                return self._backend.debug_pointer_type(
                    self._debug_builder,
                    cls_di,
                    f"ref[{slot_hir.name}]",
                )
            resolved = self._di_type_for_hir_type(slot_hir)
            if resolved is not None:
                return resolved
        if slot.type_hint and slot.type_hint in self._callbacks.hir_class_map:
            cls_di = self._di_type_for_class(slot.type_hint)
            if allocated_is_pointer:
                return self._backend.debug_pointer_type(
                    self._debug_builder,
                    cls_di,
                    f"ref[{slot.type_hint}]",
                )
            return cls_di
        return self._int64_di()

    def _di_type_for_hir_type(self, hir_type: HirType | None) -> object | None:
        """递归将 Cy ``HirType`` 映射为与 ABI 内存布局逐字节对齐的 DWARF ``DIType``。"""

        if hir_type is None:
            return None
        if isinstance(hir_type, HirConstType):
            return self._di_type_for_hir_type(hir_type.inner)
        if isinstance(hir_type, HirPrimitiveType):
            return self._di_type_for_primitive(hir_type.kind)

        cache_key = f"hir:{format_cy_source_type(hir_type)}"
        cached = self._di_type_cache.get(cache_key)
        if cached is not None:
            return cached

        result: object | None = None
        if isinstance(hir_type, (HirRefType, HirCrefType)):
            inner_di = self._di_type_for_hir_type(hir_type.inner)
            result = self._backend.debug_pointer_type(
                self._debug_builder,
                inner_di,
                format_cy_source_type(hir_type),
            )
        elif isinstance(hir_type, HirUrefType):
            result = self._void_ptr_di("uref")
        elif isinstance(hir_type, HirVrefType):
            spelling = format_cy_source_type(hir_type)
            vptr = self._void_ptr_di()
            result = self._backend.debug_struct_type(
                self._debug_builder,
                self._default_file_scope,
                f"cy_{spelling}",
                0,
                self._callbacks.vref_type,
                ("data", "vtable"),
                (vptr, vptr),
            )
        elif isinstance(hir_type, HirListType):
            result = self._di_type_for_list(hir_type)
        elif isinstance(hir_type, HirDictType):
            result = self._di_type_for_dict(hir_type)
        elif isinstance(hir_type, HirSetType):
            result = self._di_type_for_set(hir_type)
        elif isinstance(hir_type, HirTupleType):
            result = self._di_type_for_tuple(hir_type)
        elif isinstance(hir_type, HirArrayType):
            elem_di = self._di_type_for_hir_type(hir_type.inner) or self._int64_di()
            count = concrete_array_size(hir_type)
            ir_arr = self._callbacks.llvm_type(hir_type)
            result = self._backend.debug_array_type(
                self._debug_builder,
                elem_di,
                count,
                ir_arr,
            )
        elif is_variant_family_type(hir_type):
            result = self._di_type_for_variant(hir_type)
        elif (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name in self._callbacks.hir_class_map
        ):
            result = self._di_type_for_class(hir_type.name)
        else:
            result = self._int64_di()

        if result is not None:
            self._di_type_cache[cache_key] = result
        return result

    def _di_type_for_primitive(self, kind: PrimitiveKind) -> object | None:
        if kind == PrimitiveKind.NONETYPE:
            return None
        key = f"prim:{kind.name}"
        cached = self._di_type_cache.get(key)
        if cached is not None:
            return cached

        if kind == PrimitiveKind.STR:
            char_ty = self._backend.debug_basic_type(
                self._debug_builder, "char", 8, _DW_ATE_SIGNED_CHAR
            )
            char_ptr = self._backend.debug_pointer_type(
                self._debug_builder, char_ty, "const char*"
            )
            created = self._backend.debug_struct_type(
                self._debug_builder,
                self._default_file_scope,
                "cy_str_t",
                0,
                self._callbacks.str_type,
                ("ptr", "len"),
                (char_ptr, self._int64_di()),
            )
            self._di_type_cache[key] = created
            return created

        table: dict[PrimitiveKind, tuple[str, int, int]] = {
            PrimitiveKind.INT8: ("int8", 8, _DW_ATE_SIGNED),
            PrimitiveKind.INT16: ("int16", 16, _DW_ATE_SIGNED),
            PrimitiveKind.INT32: ("int32", 32, _DW_ATE_SIGNED),
            PrimitiveKind.INT64: ("int64", 64, _DW_ATE_SIGNED),
            PrimitiveKind.UINT8: ("uint8", 8, _DW_ATE_UNSIGNED),
            PrimitiveKind.UINT16: ("uint16", 16, _DW_ATE_UNSIGNED),
            PrimitiveKind.UINT32: ("uint32", 32, _DW_ATE_UNSIGNED),
            PrimitiveKind.UINT64: ("uint64", 64, _DW_ATE_UNSIGNED),
            PrimitiveKind.FLOAT32: ("float32", 32, _DW_ATE_FLOAT),
            PrimitiveKind.FLOAT64: ("float64", 64, _DW_ATE_FLOAT),
            PrimitiveKind.BOOL: ("bool", 8, _DW_ATE_BOOLEAN),
        }
        name, bits, encoding = table[kind]
        created = self._backend.debug_basic_type(
            self._debug_builder, name, bits, encoding
        )
        self._di_type_cache[key] = created
        return created

    def _di_type_for_list(self, hir_type: HirListType) -> object:
        elem_spelling = format_cy_source_type(hir_type.inner)
        elem_di = self._di_type_for_pointer_element(hir_type.inner)
        data_ptr_di = self._backend.debug_pointer_type(
            self._debug_builder, elem_di, f"{elem_spelling}*"
        )
        u8_ptr_di = self._uint8_ptr_di()
        i64_di = self._int64_di()
        p = self._callbacks.ptr_to(self._callbacks.int8)
        i64 = self._callbacks.int64
        ir_layout = self._callbacks.struct_type([p, p, i64, i64, i64])
        storage_di = self._backend.debug_struct_type(
            self._debug_builder,
            self._default_file_scope,
            f"cy_list_storage[{elem_spelling}]",
            0,
            ir_layout,
            ("data", "elem_states", "len", "cap", "elem_size"),
            (data_ptr_di, u8_ptr_di, i64_di, i64_di, i64_di),
        )
        return self._backend.debug_pointer_type(
            self._debug_builder, storage_di, f"cy_list[{elem_spelling}]"
        )

    def _di_type_for_dict(self, hir_type: HirDictType) -> object:
        k_spell = format_cy_source_type(hir_type.key)
        v_spell = format_cy_source_type(hir_type.value)
        k_ptr = self._backend.debug_pointer_type(
            self._debug_builder,
            self._di_type_for_pointer_element(hir_type.key),
            f"{k_spell}*",
        )
        v_ptr = self._backend.debug_pointer_type(
            self._debug_builder,
            self._di_type_for_pointer_element(hir_type.value),
            f"{v_spell}*",
        )
        u8_ptr = self._uint8_ptr_di()
        i64_di = self._int64_di()
        p = self._callbacks.ptr_to(self._callbacks.int8)
        i64 = self._callbacks.int64
        ir_layout = self._callbacks.struct_type(
            [p, p, p, i64, i64, i64, i64, i64, p, p, p, p]
        )
        storage_di = self._backend.debug_struct_type(
            self._debug_builder,
            self._default_file_scope,
            f"cy_dict_storage[{k_spell}, {v_spell}]",
            0,
            ir_layout,
            ("keys", "values", "states", "len", "cap", "key_size", "value_size", "key_kind"),
            (k_ptr, v_ptr, u8_ptr, i64_di, i64_di, i64_di, i64_di, i64_di),
        )
        return self._backend.debug_pointer_type(
            self._debug_builder, storage_di, f"cy_dict[{k_spell}, {v_spell}]"
        )

    def _di_type_for_set(self, hir_type: HirSetType) -> object:
        e_spell = format_cy_source_type(hir_type.inner)
        e_ptr = self._backend.debug_pointer_type(
            self._debug_builder,
            self._di_type_for_pointer_element(hir_type.inner),
            f"{e_spell}*",
        )
        u8_ptr = self._uint8_ptr_di()
        i64_di = self._int64_di()
        p = self._callbacks.ptr_to(self._callbacks.int8)
        i64 = self._callbacks.int64
        ir_layout = self._callbacks.struct_type([p, p, i64, i64, i64, i64, p, p, p, p])
        storage_di = self._backend.debug_struct_type(
            self._debug_builder,
            self._default_file_scope,
            f"cy_set_storage[{e_spell}]",
            0,
            ir_layout,
            ("elems", "states", "len", "cap", "elem_size", "elem_kind"),
            (e_ptr, u8_ptr, i64_di, i64_di, i64_di, i64_di),
        )
        return self._backend.debug_pointer_type(
            self._debug_builder, storage_di, f"cy_set[{e_spell}]"
        )

    def _di_type_for_tuple(self, hir_type: HirTupleType) -> object:
        try:
            ir_tuple = self._callbacks.llvm_type(hir_type)
        except TypeError:
            return self._void_ptr_di(format_cy_source_type(hir_type))
        names = [f"_{idx}" for idx in range(len(hir_type.elements))]
        types = [
            self._di_type_for_hir_type(elem) or self._uint8_di()
            for elem in hir_type.elements
        ]
        return self._backend.debug_struct_type(
            self._debug_builder,
            self._default_file_scope,
            f"cy_{format_cy_source_type(hir_type)}",
            0,
            ir_tuple,
            names,
            types,
        )

    def _di_type_for_variant(self, hir_type: HirType) -> object:
        from typing import cast

        from cyc.codegen.llvm_type_contracts import (
            LLVMArrayTypeLike,
            LLVMLiteralStructTypeLike,
        )

        normalized = normalize_variant_type(hir_type)
        for member in normalized.members:
            _ = self._di_type_for_pointer_element(member)
        try:
            ir_variant = self._callbacks.llvm_type(hir_type)
        except TypeError:
            return self._void_ptr_di(format_cy_source_type(hir_type))
        struct_like = cast(LLVMLiteralStructTypeLike, ir_variant)
        payload_ir = struct_like.elements[1]
        payload_count = cast(LLVMArrayTypeLike, payload_ir).count
        payload_di = self._backend.debug_array_type(
            self._debug_builder,
            self._uint8_di(),
            payload_count,
            payload_ir,
        )
        spelling = " | ".join(format_cy_source_type(m) for m in normalized.members)
        return self._backend.debug_struct_type(
            self._debug_builder,
            self._default_file_scope,
            f"cy_variant[{spelling}]",
            0,
            ir_variant,
            ("tag", "payload"),
            (self._int64_di(), payload_di),
        )

    def _di_type_for_class(self, class_name: str) -> object:
        cache_key = f"class:{class_name}"
        cached = self._di_type_cache.get(cache_key)
        if cached is not None:
            return cached
        cls = self._callbacks.hir_class_map.get(class_name)
        ir_cls = self._callbacks.class_types.get(class_name)
        if cls is None or ir_cls is None or class_name in self._active_classes:
            return self._void_ptr_di(class_name)

        self._active_classes.add(class_name)
        try:
            field_names = self._callbacks.ordered_class_field_names(cls)
            field_types = self._callbacks.ordered_class_field_types(cls)
            member_di_types: list[object] = []
            for idx in range(len(field_names)):
                f_type = field_types[idx] if idx < len(field_types) else None
                member_di_types.append(
                    self._di_type_for_class_field(f_type) or self._int64_di()
                )
            line = cls.span.start.line if cls.span and not cls.span.is_synthetic else 0
            src_path = (
                os.path.abspath(cls.provenance.origin_source_path)
                if cls.provenance.origin_source_path
                else self._default_source_path
            )
            created = self._backend.debug_struct_type(
                self._debug_builder,
                self._file_scope_for(src_path),
                class_name,
                line,
                ir_cls,
                field_names,
                member_di_types,
            )
            self._di_type_cache[cache_key] = created
            return created
        finally:
            self._active_classes.discard(class_name)

    def _di_type_for_class_field(self, field_type: HirType | None) -> object | None:
        if (
            isinstance(field_type, (HirRefType, HirCrefType))
            and isinstance(field_type.inner, HirUnresolvedType)
            and field_type.inner.name in self._active_classes
        ):
            return self._void_ptr_di(format_cy_source_type(field_type))
        return self._di_type_for_hir_type(field_type)

    def _di_type_for_pointer_element(self, elem_type: HirType) -> object | None:
        if (
            isinstance(elem_type, HirUnresolvedType)
            and elem_type.name in self._active_classes
        ):
            return None
        return self._di_type_for_hir_type(elem_type)

    def _int64_di(self) -> object:
        res = self._di_type_for_primitive(PrimitiveKind.INT64)
        if res is None:
            raise RuntimeError("failed to construct DWARF int64 basic type")
        return res

    def _uint8_di(self) -> object:
        res = self._di_type_for_primitive(PrimitiveKind.UINT8)
        if res is None:
            raise RuntimeError("failed to construct DWARF uint8 basic type")
        return res

    def _uint8_ptr_di(self) -> object:
        cached = self._di_type_cache.get("ptr:uint8")
        if cached is not None:
            return cached
        created = self._backend.debug_pointer_type(
            self._debug_builder, self._uint8_di(), "uint8*"
        )
        self._di_type_cache["ptr:uint8"] = created
        return created

    def _void_ptr_di(self, name: str = "void*") -> object:
        key = f"void_ptr:{name}"
        cached = self._di_type_cache.get(key)
        if cached is not None:
            return cached
        created = self._backend.debug_pointer_type(self._debug_builder, None, name)
        self._di_type_cache[key] = created
        return created

    def _file_scope_for(self, abs_source_path: str) -> object:
        cached = self._file_scopes.get(abs_source_path)
        if cached is not None:
            return cached
        filename = os.path.basename(abs_source_path) or "<cy>"
        directory = os.path.dirname(abs_source_path) or "."
        scope = self._backend.debug_file(self._debug_builder, filename, directory)
        self._file_scopes[abs_source_path] = scope
        return scope

    def _dwarf_line_col(
        self,
        source_path: str,
        span: SourceSpan | None,
    ) -> tuple[int, int]:
        if span is None or span == SYNTHETIC_SOURCE_SPAN or span.is_synthetic:
            return (0, 0)
        line = span.start.line
        if line <= 0:
            return (0, 0)
        lines = self._source_lines(source_path)
        if 1 <= line <= len(lines):
            col_1based = unicode_column_to_utf8_byte_column_1based(
                lines[line - 1], span.start.column
            )
        else:
            col_1based = span.start.column + 1
        return (line, col_1based)

    def _source_lines(self, source_path: str) -> tuple[str, ...]:
        cached = self._source_lines_cache.get(source_path)
        if cached is not None:
            return cached
        try:
            with open(source_path, encoding="utf-8") as handle:
                lines = tuple(handle.read().splitlines())
        except OSError:
            lines = ()
        self._source_lines_cache[source_path] = lines
        return lines
