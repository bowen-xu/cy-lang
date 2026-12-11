"""Lower MIR to LLVM IR through a pluggable IR provider.

Reading guide: this is the backend dispatcher after ``MirLowerer``. Read
``cyc.mir.ir`` first, then map each MIR opcode to the codegen mixin that emits
LLVM. Codegen may use HIR class/interface surfaces for layout and ABI tables,
but it should not re-run semantic resolution.
"""

from collections.abc import Callable
from typing import cast, override

from cyc.codegen.calls import CallCodegenMixin
from cyc.codegen.class_codegen_host import ClassCodegenHost
from cyc.codegen.class_layout_codegen import (
    class_field_callable_storage_metadata,
    class_field_clean_storage_abi,
    declare_class_type,
    llvm_class_field_type,
    ordered_class_field_names_for_codegen,
    ordered_class_field_types_for_codegen,
)
from cyc.codegen.codegen_session import CodegenSession
from cyc.codegen.codegen_session_facade import CodegenSessionFacade
from cyc.codegen.codegen_state import CodegenModuleState
from cyc.codegen.container_cleanup import ContainerCleanupCodegenMixin
from cyc.codegen.containers import ContainerCodegenMixin
from cyc.codegen.debug_info_emitter import (
    DebugInfoCodegenCallbacks,
    ModuleDebugInfoEmitter,
)
from cyc.codegen.debug_manifest import CyDebugManifest, build_cy_debug_manifest
from cyc.codegen.declaration_context import CodegenDeclarationContext
from cyc.codegen.eh import EHCodegenMixin
from cyc.codegen.eh_codegen_host import EHCodegenHost
from cyc.codegen.extern_codegen import declare_externs, llvm_type_name
from cyc.codegen.externs_host import ExternDeclCodegenHost
from cyc.codegen.function_codegen_host import FunctionCodegenHost
from cyc.codegen.functions import FunctionCodegenMixin
from cyc.codegen.global_codegen import (
    declare_global_var,
    declare_global_vars,
    seed_function_globals,
)
from cyc.codegen.global_codegen_host import GlobalCodegenHost
from cyc.codegen.inline_builtins import InlineBuiltinCodegenMixin
from cyc.codegen.ir_backend_provider import IRBackendProvider
from cyc.codegen.llvm_instruction_dispatch import (
    LLVMInstructionDispatchHost,
    LLVMInstructionDispatchOrchestrator,
)
from cyc.codegen.memory import MemoryCodegenMixin
from cyc.codegen.module_orchestration import CodegenModuleOrchestrator
from cyc.codegen.numeric import NumericCodegenMixin
from cyc.codegen.objects import ObjectLifecycleCodegenMixin
from cyc.codegen.runtime_abi_types import (
    PrimitiveCodegenTypeCallbacks,
    RuntimeAbiTypeCallbacks,
    initialize_primitive_types,
    initialize_runtime_abi_types,
)
from cyc.codegen.types import LLVMTypeCodegenMixin
from cyc.codegen.value_codegen_host import ValueCodegenHost
from cyc.codegen.variant import VariantCodegenMixin
from cyc.codegen.vref import VrefCodegenMixin
from cyc.codegen.vref_table_codegen_host import VrefTableCodegenHost
from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.nodes import HirClass, HirProtocol, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import (
    MirFunction,
    MirGlobalVar,
    MirInstr,
    MirModule,
)
from cyc.mir.module_abi import ClassCallableFieldStorageMetadata
from cyc.target_info import default_triple

__all__: list[str] = ["LLVMCodeGen"]


# Composition root provides the host; function-entry state attributes are staged by the session facade.
# Method override diagnostics stem from the compatibility intersection of feature host `.pyi` stubs.
class LLVMCodeGen(  # pyright: ignore[reportIncompatibleMethodOverride]
    CodegenSessionFacade,
    CallCodegenMixin,
    ContainerCodegenMixin,
    ContainerCleanupCodegenMixin,
    EHCodegenMixin,
    FunctionCodegenMixin,
    InlineBuiltinCodegenMixin,
    MemoryCodegenMixin,
    NumericCodegenMixin,
    ObjectLifecycleCodegenMixin,
    LLVMTypeCodegenMixin,
    VrefCodegenMixin,
    VariantCodegenMixin,
):
    """Generate LLVM IR from MIR.

    Mixins mirror MIR feature families: calls, classes, containers, EH, globals,
    memory, numeric operations, vref, and variant. ``generate()`` below shows
    the backend pass order.
    """

    _module_name: str
    _ir_backend: IRBackendProvider | None
    _llvm_module: object
    _session: CodegenSession
    _module_orchestrator: CodegenModuleOrchestrator
    _instruction_dispatch_orchestrator: LLVMInstructionDispatchOrchestrator
    _int64: object
    _int32: object
    _int16: object
    _int8: object
    _int1: object
    _float: object
    _double: object
    _void: object
    _ptr: object
    _str_type: object
    _str_llvm_type: object
    _vfn_ptr_type: object
    _vtable_type: object
    _vref_witness_descriptor_type: object
    _vref_witness_lookup_entry_type: object
    _type_object_static_witness_entry_type: object
    _type_object_constructor_entry_type: object
    _type_object_dispatch_table_descriptor_type: object
    _type_object_result_layout_descriptor_type: object
    _type_object_owned_result_type: object
    _interface_abi_module_manifest_type: object
    _vref_type: object
    _native_personality_functions: set[str]
    _debug_info_emitter: ModuleDebugInfoEmitter | None
    _source_path: str | None

    def __init__(
        self,
        module_name: str = "main",
        *,
        ir_backend_provider: IRBackendProvider | None = None,
        declaration_context: CodegenDeclarationContext | None = None,
        debug_info: bool = False,
        source_path: str | None = None,
        is_optimized: bool = False,
    ) -> None:
        # Step 1: Pin provider and module; all IR objects must originate from the same backend.
        # context。
        self._module_name = module_name
        self._ir_backend = ir_backend_provider
        self._source_path = source_path
        self._debug_info_emitter = None
        self._llvm_module = self._create_module(module_name)
        self._set_module_triple(default_triple())
        self._session = CodegenSession.create(module_name)
        self._native_personality_functions = set()
        if declaration_context is not None:
            self._session.declaration_context = declaration_context
        self._module_orchestrator = CodegenModuleOrchestrator(
            self,
            cast(FunctionCodegenHost, cast(object, self)),
        )
        self._instruction_dispatch_orchestrator = LLVMInstructionDispatchOrchestrator(
            cast(LLVMInstructionDispatchHost, cast(object, self))
        )

        # Step 2: Create primitive types first as runtime ABI leaf nodes.
        self._initialize_primitive_types()

        # Step 3: Create runtime aggregates in dependency order, then declare externs once types close.
        # symbols。
        self._initialize_runtime_abi_types()
        cast(ExternDeclCodegenHost, cast(object, self))._declare_externs()

        if debug_info:
            self._debug_info_emitter = ModuleDebugInfoEmitter.try_create(
                ir_backend=self.ir_backend(),
                llvm_module=self._llvm_module,
                source_path=source_path,
                is_optimized=is_optimized,
                callbacks=DebugInfoCodegenCallbacks(
                    llvm_type=self._llvm_type,
                    struct_type=self._struct_type,
                    array_type=self._array_type,
                    ptr_to=self._ptr_to,
                    alloca=lambda typ, name, builder: self._alloca(
                        typ, name=name, builder=builder
                    ),
                    store=lambda val, ptr, builder: self._store(
                        val, ptr, builder=builder
                    ),
                    lookup_mir_var=lambda var: cast(
                        ValueCodegenHost, cast(object, self)
                    )._lookup_mir_var(var),
                    current_block=self._current_block,
                    current_builder=lambda: self._builder,
                    builder_current_function=(
                        lambda builder: self.ir_backend().builder_current_function(
                            builder
                        )
                    ),
                    hir_class_map=self._hir_class_map,
                    class_types=self._class_types,
                    ordered_class_field_names=self._ordered_class_field_names,
                    ordered_class_field_types=self._ordered_class_field_types,
                    int8=self._int8,
                    int64=self._int64,
                    str_type=self._str_type,
                    vref_type=self._vref_type,
                ),
            )

    def _declare_externs(self) -> None:
        """Declare ABI symbols via the runtime extern collaborator."""

        declare_externs(cast(ExternDeclCodegenHost, cast(object, self)))

    def _translate_instr(self, instr: MirInstr) -> None:
        """Translate a MIR instruction via an explicit instruction-dispatch collaborator."""

        self._instruction_dispatch_orchestrator.translate_instr(instr)

    def _llvm_type_name(self, name: str) -> object:
        """Return the LLVM type corresponding to a grounded type."""

        return llvm_type_name(cast(ExternDeclCodegenHost, cast(object, self)), name)

    @property
    @override
    def _module_state(self) -> CodegenModuleState:
        """Return the module cache for the current codegen session."""

        return self._session.module_state

    @_module_state.setter
    @override
    def _module_state(self, value: CodegenModuleState) -> None:
        self._session.module_state = value

    @property
    @override
    def _declaration_context(self) -> CodegenDeclarationContext:
        """Return the HIR declaration index for the current codegen session."""

        return self._session.declaration_context

    @_declaration_context.setter
    @override
    def _declaration_context(self, value: CodegenDeclarationContext) -> None:
        self._session.declaration_context = value

    @property
    @override
    def _external_dependency_value_type_origins(self) -> dict[str, str]:
        return self._module_state.external_dependency_value_type_origins

    @_external_dependency_value_type_origins.setter
    @override
    def _external_dependency_value_type_origins(self, value: dict[str, str]) -> None:
        self._module_state.external_dependency_value_type_origins = value

    @property
    @override
    def _grounding(self) -> GroundingSpace:
        """Return the grounding space for the current codegen session."""

        return self._session.grounding

    @_grounding.setter
    @override
    def _grounding(self, value: GroundingSpace) -> None:
        self._session.grounding = value

    @override
    def _set_codegen_builder(self, builder: object | None) -> None:
        """Switch the current IR builder while keeping state ownership in the codegen session."""

        self._builder = builder  # pyright: ignore[reportUnannotatedClassAttribute]  # session attribute

    def set_codegen_builder(self, builder: object | None) -> None:
        """Set the current IR builder for an external probe or assembly boundary."""

        self._set_codegen_builder(builder)

    def _initialize_primitive_types(self) -> None:
        """Create primitive LLVM types reused throughout codegen."""
        types = initialize_primitive_types(
            PrimitiveCodegenTypeCallbacks(
                int_type=self._int_type,
                float_type=self._float_type,
                double_type=self._double_type,
                void_type=self._void_type,
                ptr_to=self._ptr_to,
            )
        )
        self._int64 = types.int64
        self._int32 = types.int32
        self._int16 = types.int16
        self._int8 = types.int8
        self._int1 = types.int1
        self._float = types.float
        self._double = types.double
        self._void = types.void
        self._ptr = types.ptr

    def _initialize_runtime_abi_types(self) -> None:
        """Create runtime and interface ABI aggregate types in field dependency order."""
        types = initialize_runtime_abi_types(
            RuntimeAbiTypeCallbacks(
                ptr_to=self._ptr_to,
                struct_type=self._struct_type,
                int8=self._int8,
                int64=self._int64,
            )
        )
        self._str_type = types.str_type
        self._vfn_ptr_type = types.vfn_ptr_type
        self._vtable_type = types.vtable_type
        self._vref_witness_descriptor_type = types.vref_witness_descriptor_type
        self._vref_witness_lookup_entry_type = types.vref_witness_lookup_entry_type
        self._type_object_static_witness_entry_type = types.type_object_static_witness_entry_type
        self._type_object_constructor_entry_type = types.type_object_constructor_entry_type
        self._type_object_dispatch_table_descriptor_type = (
            types.type_object_dispatch_table_descriptor_type
        )
        self._type_object_result_layout_descriptor_type = (
            types.type_object_result_layout_descriptor_type
        )
        self._type_object_owned_result_type = types.type_object_owned_result_type
        self._interface_abi_module_manifest_type = types.interface_abi_module_manifest_type
        self._vref_type = types.vref_type

    def _set_str_llvm_type(self, value: object) -> None:
        """Set the string aggregate type, keeping its mutation inside the composition root."""

        self._str_llvm_type = value

    def _reset_global_var_cache(self) -> None:
        """Reset the module global cache while keeping state writes at the composition root."""

        self._module_state.global_var_cache = {}

    @property
    def module(self) -> object:
        """Return the backend module held by the current codegen lifecycle."""

        return self._llvm_module

    def generate(self, mir: MirModule) -> object:
        """Generate the backend module corresponding to a complete MIR module."""

        return self._module_orchestrator.run(mir)

    def _declare_class_type(self, cls: HirClass) -> None:
        """Declare an LLVM class struct via the class-layout collaborator."""

        declare_class_type(cast(ClassCodegenHost, cast(object, self)), cls)

    def _llvm_class_field_type(
        self,
        cls: HirClass,
        field_name: str,
        field_type: HirType | None,
    ) -> object:
        """Resolve the field LLVM type via the class-layout collaborator."""

        return llvm_class_field_type(
            cast(ClassCodegenHost, cast(object, self)),
            cls,
            field_name,
            field_type,
        )

    def _class_field_clean_storage_abi(
        self,
        cls: HirClass,
        field_name: str,
    ) -> CallableStorageAbi | None:
        """Return the callable-storage ABI metadata for a field."""

        return class_field_clean_storage_abi(
            cast(ClassCodegenHost, cast(object, self)), cls, field_name
        )

    def _class_field_callable_storage_metadata(
        self,
        cls: HirClass,
        field_name: str,
    ) -> ClassCallableFieldStorageMetadata | None:
        """Return the callable-storage metadata for a field resolved along the inheritance chain."""

        return class_field_callable_storage_metadata(
            cast(ClassCodegenHost, cast(object, self)), cls, field_name
        )

    def _ordered_class_field_types(self, cls: HirClass) -> list[HirType | None]:
        """Return the ordered field types of the class layout."""

        return ordered_class_field_types_for_codegen(
            cast(ClassCodegenHost, cast(object, self)), cls
        )

    def _ordered_class_field_names(self, cls: HirClass) -> list[str]:
        """Return the ordered field names of the class layout."""

        return ordered_class_field_names_for_codegen(
            cast(ClassCodegenHost, cast(object, self)), cls
        )

    def _declare_global_var(self, global_var: MirGlobalVar) -> None:
        """Declare a single module global via the global collaborator."""

        declare_global_var(cast(GlobalCodegenHost, cast(object, self)), global_var)

    def _declare_global_vars(self, global_vars: list[MirGlobalVar]) -> None:
        """Declare all module globals via the global collaborator."""

        declare_global_vars(cast(GlobalCodegenHost, cast(object, self)), global_vars)

    def _seed_function_globals(self) -> None:
        """Inject module globals into the current function lookup cache."""

        seed_function_globals(cast(GlobalCodegenHost, cast(object, self)))

    def prepare_module_declarations(self, mir: MirModule) -> None:
        """Prepare types, globals, and function declarations for the module orchestrator."""

        self._prepare_module_declarations(mir)

    def emit_module_abi_indexes(self) -> None:
        """Emit the module-level ABI index and manifest for the module orchestrator."""

        self._emit_module_abi_indexes()

    def _prepare_module_declarations(self, mir: MirModule) -> None:
        """Install MIR metadata and declare module-level types, globals, and function stubs."""

        callable_abi_metadata = mir.callable_abi_metadata
        # Session facade properties are provided by inherited properties on the composition root.
        self._callable_abi_metadata = (  # pyright: ignore[reportUnannotatedClassAttribute]
            callable_abi_metadata
        )
        external_type_origins = dict(mir.external_dependency_value_type_origins)
        self._external_dependency_value_type_origins = external_type_origins
        mir_function_cache = {func.name: func for func in mir.functions}
        # Session facade properties are provided by inherited properties on the composition root.
        self._mir_function_cache = (  # pyright: ignore[reportUnannotatedClassAttribute]
            mir_function_cache
        )
        # Step 1: Declare types, global storage, and function stubs to cross-reference bodies and ABI tables.
        for cls in self._hir_classes:
            cast(ClassCodegenHost, cast(object, self))._declare_class_type(cls)
        cast(GlobalCodegenHost, cast(object, self))._declare_global_vars(mir.global_vars)
        for func in mir.functions:
            cast(FunctionCodegenHost, cast(object, self))._declare_function(func)
        cast(EHCodegenHost, cast(object, self))._declare_eh_personalities(mir.functions)
        # Each feature fragment consumes the composition root via its own narrow host view.
        cast(VrefTableCodegenHost, cast(object, self))._emit_type_object_dispatch_tables(mir)

    def _emit_module_abi_indexes(self) -> None:
        """Emit the module-level vref/type-object ABI index and manifest."""

        vref_host = cast(VrefTableCodegenHost, cast(object, self))
        vref_host._emit_vref_witness_lookup_index()
        vref_host._emit_vref_witness_descriptor_index()
        vref_host._emit_interface_abi_module_manifest()

    def generate_ir(self, mir: MirModule) -> str:
        """Generate LLVM IR text with EH and optional DWARF metadata."""
        _ = self.generate(mir)
        if self._debug_info_emitter is not None:
            self._debug_info_emitter.finalize()
        return cast(EHCodegenHost, cast(object, self))._llvm_ir_with_personalities(mir.functions)

    def build_debug_manifest(
        self,
        mir: MirModule,
        *,
        entry_source_path: str | None = None,
    ) -> CyDebugManifest:
        """Construct a ``CyDebugManifest`` for the current module to be consumed by Cy DAP."""

        resolved_entry = entry_source_path or self._source_path or self._module_name
        return build_cy_debug_manifest(
            mir,
            entry_source_path=resolved_entry,
            classes=self._hir_classes,
            ordered_class_field_names=self._ordered_class_field_names,
            ordered_class_field_types=self._ordered_class_field_types,
        )

    @override
    def _on_builder_created(self, builder: object) -> None:
        """Sync the active ``DISubprogram`` debug location to a newly created IRBuilder."""

        if self._debug_info_emitter is not None:
            self._debug_info_emitter.configure_new_builder(builder)

    def _debug_begin_function(
        self,
        function: MirFunction,
        llvm_function: object,
        entry_block: object,
    ) -> None:
        if self._debug_info_emitter is not None:
            self._debug_info_emitter.begin_function(
                function, llvm_function, entry_block
            )

    def _debug_set_item_location(
        self,
        function: MirFunction,
        item: object | None,
    ) -> None:
        if self._debug_info_emitter is not None:
            self._debug_info_emitter.set_item_location(function, item)

    def _debug_after_instruction(
        self,
        function: MirFunction,
        instruction: object,
    ) -> None:
        if self._debug_info_emitter is not None:
            self._debug_info_emitter.after_instruction(function, instruction)

    def _debug_end_function(self, function: MirFunction) -> None:
        if self._debug_info_emitter is not None:
            self._debug_info_emitter.end_function(function)

    def set_hir_classes(self, classes: list[HirClass]) -> None:
        """Set the HIR classes required for type layout and class ABI generation."""
        self._declaration_context.set_classes(classes)

    def register_hir_classes(self, classes: list[HirClass]) -> None:
        """Register additional HIR classes for external probes and refresh the name index."""

        merged = list(self._hir_classes)
        positions = {hir_class.name: index for index, hir_class in enumerate(merged)}
        for hir_class in classes:
            index = positions.get(hir_class.name)
            if index is None:
                positions[hir_class.name] = len(merged)
                merged.append(hir_class)
            else:
                merged[index] = hir_class
        self.set_hir_classes(merged)

    def set_llvm_type_probe(
        self,
        probe: Callable[[HirType | None], object],
    ) -> None:
        """Inject temporary LLVM type mappings for layout-isolation probes."""

        object.__setattr__(self, "_llvm_type", probe)

    def set_hir_protocols(self, protocols: list[HirProtocol]) -> None:
        """Set the HIR protocols required for vref interface generation."""
        self._declaration_context.set_protocols(protocols)
