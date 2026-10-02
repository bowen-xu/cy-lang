"""通过可替换 IR provider 将 MIR lower 为 LLVM IR。

Reading guide: this is the backend dispatcher after ``MirLowerer``. Read
``cyc.mir.ir`` first, then map each MIR opcode to the codegen mixin that emits
LLVM. Codegen may use HIR class/interface surfaces for layout and ABI tables,
but it should not re-run semantic resolution.
"""

from abc import ABC
from collections.abc import Callable
from typing import cast, override

from cyc.codegen.calls import CallCodegenMixin
from cyc.codegen.class_codegen_host import ClassCodegenHost
from cyc.codegen.classes import ClassTypeCodegenMixin
from cyc.codegen.codegen_session import CodegenSession
from cyc.codegen.codegen_state import CodegenModuleState
from cyc.codegen.container_cleanup import ContainerCleanupCodegenMixin
from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.containers import ContainerCodegenMixin
from cyc.codegen.declaration_context import CodegenDeclarationContext
from cyc.codegen.eh import EHCodegenMixin
from cyc.codegen.eh_codegen_host import EHCodegenHost
from cyc.codegen.externs import ExternDeclCodegenMixin
from cyc.codegen.externs_host import ExternDeclCodegenHost
from cyc.codegen.function_codegen_host import FunctionCodegenHost
from cyc.codegen.functions import FunctionCodegenMixin
from cyc.codegen.global_codegen_host import GlobalCodegenHost
from cyc.codegen.globals import GlobalCodegenMixin
from cyc.codegen.inline_builtins import InlineBuiltinCodegenMixin
from cyc.codegen.ir_backend_provider import IRBackendProvider
from cyc.codegen.llvm_instruction_dispatch import LLVMInstructionDispatchMixin
from cyc.codegen.memory import MemoryCodegenMixin
from cyc.codegen.module_orchestration import CodegenModuleOrchestrator
from cyc.codegen.numeric import NumericCodegenMixin
from cyc.codegen.objects import ObjectLifecycleCodegenMixin
from cyc.codegen.types import LLVMTypeCodegenMixin
from cyc.codegen.variant import VariantCodegenMixin
from cyc.codegen.vref import VrefCodegenMixin
from cyc.codegen.vref_table_codegen_host import VrefTableCodegenHost
from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.nodes import HirClass, HirProtocol, HirType
from cyc.mir.ir import (
    MirFunction,
    MirModule,
)
from cyc.mir.module_abi import MirCallableAbiMetadata
from cyc.target_info import default_triple

__all__: list[str] = ["LLVMCodeGen"]


class LLVMCodeGen(  # pyright: ignore[reportIncompatibleMethodOverride]  # 组合根 host
    ABC,
    LLVMInstructionDispatchMixin,
    CallCodegenMixin,
    ClassTypeCodegenMixin,
    ContainerCodegenMixin,
    ContainerCleanupCodegenMixin,
    EHCodegenMixin,
    ExternDeclCodegenMixin,
    FunctionCodegenMixin,
    GlobalCodegenMixin,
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

    def __init__(
        self,
        module_name: str = "main",
        *,
        ir_backend_provider: IRBackendProvider | None = None,
        declaration_context: CodegenDeclarationContext | None = None,
    ) -> None:
        # 第一步：固定 provider 与 module，后续所有 IR 对象必须来自同一个 backend context。
        self._module_name = module_name
        self._ir_backend = ir_backend_provider
        self._llvm_module = self._create_module(module_name)
        self._set_module_triple(default_triple())
        self._session = CodegenSession.create(module_name)
        if declaration_context is not None:
            self._session.declaration_context = declaration_context
        self._module_orchestrator = CodegenModuleOrchestrator(
            self,
            cast(FunctionCodegenHost, cast(object, self)),
        )

        # 第二步：先创建 primitive 类型，作为 runtime aggregate ABI 的稳定叶节点。
        self._initialize_primitive_types()

        # 第三步：按依赖顺序创建 runtime aggregate，并在类型闭合后声明 extern symbols。
        self._initialize_runtime_abi_types()
        cast(ExternDeclCodegenHost, cast(object, self))._declare_externs()

    @property
    def _module_state(self) -> CodegenModuleState:
        """返回当前 codegen session 的模块缓存。"""

        return self._session.module_state

    @_module_state.setter
    def _module_state(self, value: CodegenModuleState) -> None:
        self._session.module_state = value

    @property
    def _declaration_context(self) -> CodegenDeclarationContext:
        """返回当前 codegen session 的 HIR 声明索引。"""

        return self._session.declaration_context

    @_declaration_context.setter
    def _declaration_context(self, value: CodegenDeclarationContext) -> None:
        self._session.declaration_context = value

    @property
    def _grounding(self) -> GroundingSpace:
        """返回当前 codegen session 的 grounding 空间。"""

        return self._session.grounding

    @_grounding.setter
    def _grounding(self, value: GroundingSpace) -> None:
        self._session.grounding = value

    @override
    def _set_codegen_builder(self, builder: object | None) -> None:
        """切换当前 IR builder，并由 codegen session 维护状态所有权。"""

        self._builder = builder

    def set_codegen_builder(self, builder: object | None) -> None:
        """为外部 probe 或装配边界设置当前 IR builder。"""

        self._set_codegen_builder(builder)

    @property
    @override
    def _var_cache(self) -> dict[str, object]:
        return self._module_state.var_cache

    @_var_cache.setter
    def _var_cache(self, value: dict[str, object]) -> None:
        self._module_state.var_cache = value

    @property
    @override
    def _mir_var_cache(self) -> dict[int, object]:
        return self._module_state.mir_var_cache

    @_mir_var_cache.setter
    def _mir_var_cache(self, value: dict[int, object]) -> None:
        self._module_state.mir_var_cache = value

    @property
    @override
    def _block_cache(self) -> dict[str, object]:
        return self._module_state.block_cache

    @_block_cache.setter
    def _block_cache(self, value: dict[str, object]) -> None:
        self._module_state.block_cache = value

    @property
    @override
    def _func_cache(self) -> dict[str, object]:
        return self._module_state.func_cache

    @_func_cache.setter
    def _func_cache(self, value: dict[str, object]) -> None:
        self._module_state.func_cache = value

    @property
    def _mir_function_cache(self) -> dict[str, MirFunction]:
        return self._module_state.mir_function_cache

    @_mir_function_cache.setter
    def _mir_function_cache(self, value: dict[str, MirFunction]) -> None:
        self._module_state.mir_function_cache = value

    @property
    @override
    def _global_var_cache(
        self,
    ) -> dict[str, object]:
        return self._module_state.global_var_cache

    @_global_var_cache.setter
    def _global_var_cache(self, value: dict[str, object]) -> None:
        self._module_state.global_var_cache = value

    @property
    def _extra_personality_functions(self) -> dict[str, str]:
        return self._module_state.extra_personality_functions

    @_extra_personality_functions.setter
    def _extra_personality_functions(self, value: dict[str, str]) -> None:
        self._module_state.extra_personality_functions = value

    @property
    def _class_types(self) -> dict[str, object]:
        return self._module_state.class_types

    @_class_types.setter
    def _class_types(self, value: dict[str, object]) -> None:
        self._module_state.class_types = value

    @property
    def _callable_abi_metadata(self) -> MirCallableAbiMetadata:
        return self._module_state.callable_abi_metadata

    @_callable_abi_metadata.setter
    def _callable_abi_metadata(self, value: MirCallableAbiMetadata) -> None:
        self._module_state.callable_abi_metadata = value

    @property
    def _vref_witness_descriptors(self) -> dict[str, object]:
        return self._module_state.vref_witness_descriptors

    @_vref_witness_descriptors.setter
    def _vref_witness_descriptors(self, value: dict[str, object]) -> None:
        self._module_state.vref_witness_descriptors = value

    @property
    def _vref_witness_lookup_entries(self) -> dict[tuple[int, int], object]:
        return self._module_state.vref_witness_lookup_entries

    @_vref_witness_lookup_entries.setter
    def _vref_witness_lookup_entries(
        self, value: dict[tuple[int, int], object]
    ) -> None:
        self._module_state.vref_witness_lookup_entries = value

    @property
    def _type_object_static_witness_table_descriptors(self) -> dict[str, object]:
        return self._module_state.type_object_static_witness_table_descriptors

    @_type_object_static_witness_table_descriptors.setter
    def _type_object_static_witness_table_descriptors(
        self, value: dict[str, object]
    ) -> None:
        self._module_state.type_object_static_witness_table_descriptors = value

    @property
    def _type_object_constructor_table_descriptors(self) -> dict[str, object]:
        return self._module_state.type_object_constructor_table_descriptors

    @_type_object_constructor_table_descriptors.setter
    def _type_object_constructor_table_descriptors(
        self, value: dict[str, object]
    ) -> None:
        self._module_state.type_object_constructor_table_descriptors = value

    @property
    def _type_object_result_layout_descriptors(self) -> dict[str, object]:
        return self._module_state.type_object_result_layout_descriptors

    @_type_object_result_layout_descriptors.setter
    def _type_object_result_layout_descriptors(
        self, value: dict[str, object]
    ) -> None:
        self._module_state.type_object_result_layout_descriptors = value

    @property
    @override
    def _external_dependency_value_type_origins(self) -> dict[str, str]:
        return self._module_state.external_dependency_value_type_origins

    @_external_dependency_value_type_origins.setter
    def _external_dependency_value_type_origins(self, value: dict[str, str]) -> None:
        self._module_state.external_dependency_value_type_origins = value

    @property
    @override
    def _builder(self) -> object | None:
        return self._module_state.builder

    @_builder.setter
    def _builder(self, value: object | None) -> None:
        self._module_state.builder = value

    @property
    def _global_strs(self) -> list[ContainerIRValueLike]:
        return self._module_state.global_strs

    @_global_strs.setter
    def _global_strs(self, value: list[ContainerIRValueLike]) -> None:
        self._module_state.global_strs = value

    @property
    @override
    def _unsigned_values(self) -> set[str]:
        return self._module_state.unsigned_values

    @_unsigned_values.setter
    def _unsigned_values(self, value: set[str]) -> None:
        self._module_state.unsigned_values = value

    @property
    def _hir_classes(self) -> list[HirClass]:
        return self._declaration_context.classes

    @property
    def _hir_class_map(self) -> dict[str, HirClass]:
        return self._declaration_context.class_map

    @_hir_class_map.setter
    def _hir_class_map(self, value: dict[str, HirClass]) -> None:
        """更新兼容 class map，并同步声明顺序上下文。"""

        self._declaration_context.set_classes(value.values())

    @property
    def _hir_protocol_map(self) -> dict[str, HirProtocol]:
        return self._declaration_context.protocol_map

    def _initialize_primitive_types(self) -> None:
        """创建 codegen 全程复用的 primitive LLVM 类型。"""

        self._int64 = self._int_type(64)
        self._int32 = self._int_type(32)
        self._int16 = self._int_type(16)
        self._int8 = self._int_type(8)
        self._int1 = self._int_type(1)
        self._float = self._float_type()
        self._double = self._double_type()
        self._void = self._void_type()
        self._ptr = self._ptr_to(self._int64)

    def _initialize_runtime_abi_types(self) -> None:
        """按字段依赖顺序创建 runtime 与 interface ABI aggregate 类型。"""

        self._str_type = self._struct_type([self._ptr_to(self._int8), self._int64])
        self._vfn_ptr_type = self._ptr_to(self._int8)
        # vtable 同时保存 legacy/clean erased slots、slot 数量与 concrete type id。
        self._vtable_type = self._struct_type(
            [
                self._ptr_to(self._vfn_ptr_type),
                self._ptr_to(self._vfn_ptr_type),
                self._int64,
                self._int64,
            ]
        )
        self._vref_witness_descriptor_type = self._struct_type(
            [
                self._int64,  # ABI version
                self._int64,  # target interface key hash
                self._int64,  # slot count
                self._int64,  # concrete runtime type id
                self._ptr_to(self._vfn_ptr_type),
                self._ptr_to(self._vfn_ptr_type),
                self._ptr_to(self._vtable_type),
            ]
        )
        self._vref_witness_lookup_entry_type = self._struct_type(
            [
                self._int64,  # target interface key hash
                self._int64,  # concrete runtime type id
                self._ptr_to(self._vtable_type),
            ]
        )
        self._type_object_static_witness_entry_type = self._struct_type(
            [
                self._int64,
                self._ptr_to(self._int8),
            ]
        )
        self._type_object_constructor_entry_type = self._struct_type(
            [
                self._int64,
                self._int64,
                self._ptr_to(self._int8),
            ]
        )
        self._type_object_dispatch_table_descriptor_type = self._struct_type(
            [
                self._int64,
                self._int64,
                self._int64,
                self._int64,
                self._ptr_to(self._int8),
            ]
        )
        self._type_object_result_layout_descriptor_type = self._struct_type(
            [
                self._int64,  # layout ABI version
                self._int64,  # actual type id
                self._int64,  # ABI size in bytes
                self._int64,  # ABI alignment in bytes
                self._ptr_to(self._int8),  # void(i8*) drop-value helper
            ]
        )
        self._type_object_owned_result_type = self._struct_type(
            [
                self._int64,  # actual type id
                self._ptr_to(self._int8),  # owned erased data pointer
                self._ptr_to(
                    self._type_object_result_layout_descriptor_type
                ),  # layout descriptor
            ]
        )
        self._interface_abi_module_manifest_type = self._struct_type(
            [
                self._int64,  # manifest ABI version
                self._int64,  # module identity hash
                self._int64,  # vref witness descriptor count
                self._ptr_to(self._int8),
                self._int64,  # static witness table descriptor count
                self._ptr_to(self._int8),
                self._int64,  # constructor table descriptor count
                self._ptr_to(self._int8),
            ]
        )
        self._vref_type = self._struct_type(
            [self._ptr_to(self._int8), self._ptr_to(self._vtable_type)]
        )

    @property
    def module(self) -> object:
        """返回当前 codegen 生命周期持有的 backend module。"""

        return self._llvm_module

    def generate(self, mir: MirModule) -> object:
        """生成完整 MIR module 对应的 backend module。"""

        return self._module_orchestrator.run(mir)

    def prepare_module_declarations(self, mir: MirModule) -> None:
        """为 module orchestrator 准备类型、全局变量和函数声明。"""

        self._prepare_module_declarations(mir)

    def emit_module_abi_indexes(self) -> None:
        """为 module orchestrator 发射 module-level ABI 索引与 manifest。"""

        self._emit_module_abi_indexes()

    def _prepare_module_declarations(self, mir: MirModule) -> None:
        """安装 MIR metadata，并声明模块级类型、全局量与函数壳。"""

        self._callable_abi_metadata = mir.callable_abi_metadata
        self._external_dependency_value_type_origins = dict(
            mir.external_dependency_value_type_origins
        )
        self._mir_function_cache = {func.name: func for func in mir.functions}
        # 第一步：先声明类型、全局存储和函数壳，建立 body 与 ABI table 的交叉引用。
        for cls in self._hir_classes:
            cast(ClassCodegenHost, cast(object, self))._declare_class_type(cls)
        cast(GlobalCodegenHost, cast(object, self))._declare_global_vars(
            mir.global_vars
        )
        for func in mir.functions:
            cast(FunctionCodegenHost, cast(object, self))._declare_function(func)
        cast(EHCodegenHost, cast(object, self))._declare_eh_personalities(mir.functions)
        # 每个 feature fragment 通过自己的窄 host view 消费 composition root。
        cast(VrefTableCodegenHost, cast(object, self))._emit_type_object_dispatch_tables(mir)

    def _emit_module_abi_indexes(self) -> None:
        """发射 module-level vref/type-object ABI 索引与 manifest。"""

        vref_host = cast(VrefTableCodegenHost, cast(object, self))
        vref_host._emit_vref_witness_lookup_index()
        vref_host._emit_vref_witness_descriptor_index()
        vref_host._emit_interface_abi_module_manifest()

    def generate_ir(self, mir: MirModule) -> str:
        """生成包含 EH metadata 的 LLVM IR 文本。"""
        _ = self.generate(mir)
        return cast(EHCodegenHost, cast(object, self))._llvm_ir_with_personalities(
            mir.functions
        )

    def set_hir_classes(self, classes: list[HirClass]) -> None:
        """设置 type layout 与 class ABI 生成所需的 HIR 类。"""
        self._declaration_context.set_classes(classes)

    def register_hir_classes(self, classes: list[HirClass]) -> None:
        """为外部 probe 登记额外的 HIR class，并刷新名称索引。"""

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
        """为布局隔离 probe 注入临时 LLVM type 映射。"""

        object.__setattr__(self, "_llvm_type", probe)

    def set_hir_protocols(self, protocols: list[HirProtocol]) -> None:
        """设置 vref interface 生成所需的 HIR protocol。"""
        self._declaration_context.set_protocols(protocols)
