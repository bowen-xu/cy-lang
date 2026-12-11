"""Emit MIR source locations and local stack slots as DWARF metadata in ``-g / --debug`` mode."""

from __future__ import annotations

import os
from dataclasses import dataclass

from cyc.codegen.debug_info_types import (
    DebugInfoCodegenCallbacks,
    DwarfTypeBuilder,
)
from cyc.codegen.debug_manifest import (
    function_display_name,
    function_first_user_span,
    function_is_internal_helper,
)
from cyc.codegen.ir_backend_debug_provider import IRBackendDebugInfoProvider
from cyc.codegen.ir_backend_provider import IRBackendProvider
from cyc.codegen.value_codegen_contracts import (
    ir_value_type,
    optional_ir_value_name,
)
from cyc.hir.nodes import HirType
from cyc.hir.source_location import (
    SYNTHETIC_SOURCE_SPAN,
    SourceSpan,
    unicode_column_to_utf8_byte_column_1based,
)
from cyc.mir.ir import MirFunction, MirInstr, MirVar, Opcode

__all__: list[str] = [
    "DebugInfoCodegenCallbacks",
    "DwarfTypeBuilder",
    "ModuleDebugInfoEmitter",
]


@dataclass(slots=True)
class _ActiveFunctionDebugState:
    """Hold the ``DISubprogram`` and pending stack slots during emission of a single LLVM function."""

    mir_function: MirFunction
    scope: object
    file_scope: object
    source_path: str
    decl_line: int
    current_line: int
    current_column: int
    pending_alloca_slots: dict[int, tuple[str, MirVar, int]]


class ModuleDebugInfoEmitter:
    """Emit DWARF ``DIBuilder`` metadata over the lifetime of a single LLVM module."""

    _backend: IRBackendDebugInfoProvider
    _callbacks: DebugInfoCodegenCallbacks
    _default_source_path: str
    _is_optimized: bool
    _debug_builder: object
    _default_file_scope: object
    _finalized: bool
    _file_scopes: dict[str, object]
    _source_lines_cache: dict[str, tuple[str, ...]]
    _types: DwarfTypeBuilder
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
        """Create a DWARF compile unit and cache indices bound to the target module."""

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
        self._types = DwarfTypeBuilder(
            backend=backend,
            callbacks=callbacks,
            debug_builder=self._debug_builder,
            default_file_scope=self._default_file_scope,
            default_source_path=abs_source,
            file_scope_resolver=self._file_scope_for,
        )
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
        """Construct an emitter when the backend supports DWARF APIs and a source file path is provided."""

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
        """Finalize the DWARF metadata graph for the current compile unit (idempotent)."""

        if self._finalized:
            return
        self._backend.debug_builder_finalize(self._debug_builder)
        self._finalized = True

    def configure_new_builder(self, builder: object) -> None:
        """Automatically inherit the current debug location on a new ``IRBuilder`` if its function has a ``DISubprogram``."""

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
        """Create a ``DISubprogram`` for a user function and emit debug stack slots for SSA parameters in the ``entry`` block."""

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

        user_param_set = set(function.debug_user_param_names)
        ret_di = self._types.di_type_for_hir_type(function.return_type)
        param_di_types: list[object] = []
        param_index_by_id: dict[int, int] = {}
        user_arg_counter = 0
        for param in function.params:
            clean_name = param.name.lstrip("%")
            if clean_name in user_param_set:
                user_arg_counter += 1
                param_index_by_id[id(param)] = user_arg_counter
            param_hir = param.type if isinstance(param.type, HirType) else None
            if (
                clean_name == "self"
                and function.binds_receiver
                and function.owner_type_name
            ):
                cls_di = self._types.di_type_for_class(function.owner_type_name)
                param_di = self._backend.debug_pointer_type(
                    self._debug_builder,
                    cls_di,
                    f"ref[{function.owner_type_name}]",
                )
            else:
                param_di = self._types.di_type_for_hir_type(param_hir) or self._types.int64_di()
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
            if clean_name in user_param_set:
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
        """Update the IRBuilder DWARF line and column from the ``SourceSpan`` of the current MIR instruction or terminator."""

        state = self._function_states_by_symbol.get(function.name)
        if state is None:
            return
        # Clang convention: static allocas must use line=0, or ARM64 FastISel jumps back to the
        # declaration line on each stack offset materialization (add xN, sp, #off); record line in dbg.declare only.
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
        """Append ``dbg.declare`` to the same unterminated basic block immediately after lowering a user ``Opcode.ALLOCA``."""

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
        var_di = self._types.di_type_for_storage_slot(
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
        """Reset the current function to a synthetic epilogue location and end function-level debug state."""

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
        """Emit a dedicated debug stack slot for register parameters not bound via ``Opcode.ALLOCA`` (such as ``self``)."""

        arg_val = self._callbacks.lookup_mir_var(slot)
        arg_ir_type = ir_value_type(arg_val)
        debug_slot = self._callbacks.alloca(arg_ir_type, f"__dbg_{var_name}", builder)
        _ = self._callbacks.store(arg_val, debug_slot, builder)
        var_di = self._types.di_type_for_storage_slot(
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
