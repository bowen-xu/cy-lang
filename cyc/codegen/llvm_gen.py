"""通过可替换 IR provider 将 MIR lower 为 LLVM IR。

Reading guide: this is the backend dispatcher after ``MirLowerer``. Read
``cyc.mir.ir`` first, then map each MIR opcode to the codegen mixin that emits
LLVM. Codegen may use HIR class/interface surfaces for layout and ABI tables,
but it should not re-run semantic resolution.
"""

from abc import ABC
from collections.abc import Callable
from typing import cast

from cyc.codegen.call_codegen_host import CallCodegenHost
from cyc.codegen.calls import CallCodegenMixin
from cyc.codegen.class_codegen_host import ClassCodegenHost
from cyc.codegen.classes import ClassTypeCodegenMixin
from cyc.codegen.container_cleanup import ContainerCleanupCodegenMixin
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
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
from cyc.codegen.list_container_host import ListContainerHost
from cyc.codegen.memory import MemoryCodegenMixin
from cyc.codegen.memory_host import MemoryCodegenMixinBase
from cyc.codegen.numeric import NumericCodegenMixin
from cyc.codegen.numeric_codegen_host import NumericCodegenHost
from cyc.codegen.object_codegen_host import ObjectLifecycleCodegenHost
from cyc.codegen.objects import ObjectLifecycleCodegenMixin
from cyc.codegen.types import LLVMTypeCodegenMixin
from cyc.codegen.value_codegen_host import ValueCodegenHost
from cyc.codegen.variant import VariantCodegenMixin
from cyc.codegen.variant_codegen_host import VariantCodegenHost
from cyc.codegen.vref import VrefCodegenHost, VrefCodegenMixin
from cyc.codegen.vref_table_codegen_host import VrefTableCodegenHost
from cyc.grounding.grounding_space import GroundingSpace, grounding_for_module
from cyc.hir.nodes import HirClass, HirProtocol, HirType
from cyc.mir.ir import (
    MirFunction,
    MirInstr,
    MirModule,
    Opcode,
)
from cyc.mir.module_abi import MirCallableAbiMetadata
from cyc.target_info import default_triple

__all__: list[str] = ["LLVMCodeGen"]


class LLVMCodeGen(  # pyright: ignore[reportIncompatibleMethodOverride]  # 组合根 host
    ABC,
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
    _mir_function_cache: dict[str, MirFunction]
    _declaration_context: CodegenDeclarationContext
    _grounding: GroundingSpace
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
        self._var_cache: dict[str, object] = {}
        self._mir_var_cache: dict[int, object] = {}
        self._block_cache: dict[str, object] = {}
        self._func_cache: dict[str, object] = {}
        self._mir_function_cache = {}
        self._global_var_cache: dict[str, object] = {}
        self._extra_personality_functions: dict[str, str] = {}
        self._class_types: dict[str, object] = {}
        self._declaration_context = declaration_context or CodegenDeclarationContext()
        self._hir_classes: list[HirClass] = self._declaration_context.classes
        self._hir_class_map: dict[str, HirClass] = self._declaration_context.class_map
        self._hir_protocol_map: dict[str, HirProtocol] = (
            self._declaration_context.protocol_map
        )
        self._callable_abi_metadata: MirCallableAbiMetadata = MirCallableAbiMetadata()
        self._vref_witness_descriptors: dict[str, object] = {}
        self._vref_witness_lookup_entries: dict[tuple[int, int], object] = {}
        self._type_object_static_witness_table_descriptors: dict[str, object] = {}
        self._type_object_constructor_table_descriptors: dict[str, object] = {}
        self._type_object_result_layout_descriptors: dict[str, object] = {}
        self._external_dependency_value_type_origins: dict[str, str] = {}
        self._builder: object | None = None
        self._global_strs: list[ContainerIRValueLike] = []
        self._unsigned_values: set[str] = set()
        self._grounding = grounding_for_module(module_name)

        # 第二步：先创建 primitive 类型，作为 runtime aggregate ABI 的稳定叶节点。
        self._initialize_primitive_types()

        # 第三步：按依赖顺序创建 runtime aggregate，并在类型闭合后声明 extern symbols。
        self._initialize_runtime_abi_types()
        cast(ExternDeclCodegenHost, cast(object, self))._declare_externs()

    def _set_codegen_builder(self, builder: object | None) -> None:
        """切换当前 IR builder，并由 codegen session 维护状态所有权。"""

        self._builder = builder

    def set_codegen_builder(self, builder: object | None) -> None:
        """为外部 probe 或装配边界设置当前 IR builder。"""

        self._set_codegen_builder(builder)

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

        self._prepare_module_declarations(mir)

        # 第二步：仅在所有 symbol 可见后生成函数体，确保递归与跨函数引用稳定。
        for func in mir.functions:
            if func.is_external_declaration:
                continue
            cast(FunctionCodegenHost, cast(object, self))._generate_function(func)

        # 第三步：函数体收集完 descriptor 后，再生成 module-level ABI 索引与 manifest。
        self._emit_module_abi_indexes()
        return self._llvm_module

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
        self._hir_classes = self._declaration_context.classes
        self._hir_class_map = self._declaration_context.class_map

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
        self._hir_protocol_map = self._declaration_context.protocol_map

    def _translate_instr(self, instr: MirInstr) -> None:
        if (
            cast(MemoryCodegenMixinBase, cast(object, self))._emit_memory_instr(instr)
            or cast(NumericCodegenHost, cast(object, self))._emit_numeric_instr(instr)
        ):
            pass

        elif instr.opcode == Opcode.NEW_OBJECT:
            cast(ObjectLifecycleCodegenHost, cast(object, self))._emit_new_object(instr)

        elif instr.opcode == Opcode.NEW_ARRAY:
            cast(ObjectLifecycleCodegenHost, cast(object, self))._emit_new_array(instr)

        elif instr.opcode == Opcode.PLACEMENT_ARRAY:
            cast(ObjectLifecycleCodegenHost, cast(object, self))._emit_placement_array(instr)

        elif instr.opcode == Opcode.ARRAY_CTOR_CLEANUP:
            cast(ObjectLifecycleCodegenHost, cast(object, self))._emit_array_ctor_cleanup(instr)

        elif instr.opcode == Opcode.ARRAY_COPY:
            cast(ListContainerHost, cast(object, self))._emit_array_copy(instr)

        elif instr.opcode == Opcode.DELETE_OBJECT:
            cast(ObjectLifecycleCodegenHost, cast(object, self))._emit_delete_object(instr)

        elif instr.opcode == Opcode.DELETE_ARRAY:
            cast(ObjectLifecycleCodegenHost, cast(object, self))._emit_delete_array(instr)

        elif self._emit_container_instr(instr):
            pass

        elif instr.opcode == Opcode.ITERATOR_FREE:
            cast(ContainerCleanupHost, cast(object, self))._emit_iterator_free(instr)

        elif instr.opcode == Opcode.DICT_VIEW_FREE:
            cast(ContainerCleanupHost, cast(object, self))._emit_dict_view_free(instr)

        elif instr.opcode == Opcode.VARIANT_NEW:
            cast(VariantCodegenHost, cast(object, self))._emit_variant_new(instr)

        elif instr.opcode == Opcode.VARIANT_TAG:
            cast(VariantCodegenHost, cast(object, self))._emit_variant_tag(instr)

        elif instr.opcode == Opcode.VARIANT_TYPE_ID:
            cast(VariantCodegenHost, cast(object, self))._emit_variant_type_id(instr)

        elif instr.opcode == Opcode.VARIANT_HASATTR:
            cast(VariantCodegenHost, cast(object, self))._emit_variant_hasattr(instr)

        elif instr.opcode == Opcode.VARIANT_UNWRAP:
            cast(VariantCodegenHost, cast(object, self))._emit_variant_unwrap(instr)

        elif instr.opcode == Opcode.VARIANT_MEMBER_ADDR:
            cast(VariantCodegenHost, cast(object, self))._emit_variant_member_addr(instr)

        elif instr.opcode == Opcode.VARIANT_COPY:
            cast(VariantCodegenHost, cast(object, self))._emit_variant_copy(instr)

        elif instr.opcode == Opcode.VARIANT_DESTROY:
            cast(VariantCodegenHost, cast(object, self))._emit_variant_destroy(instr)

        elif instr.opcode == Opcode.TUPLE_COPY:
            cast(VariantCodegenHost, cast(object, self))._emit_tuple_copy(instr)

        elif instr.opcode == Opcode.TUPLE_DESTROY:
            cast(VariantCodegenHost, cast(object, self))._emit_tuple_destroy(instr)

        elif instr.opcode == Opcode.TRAP:
            panic = self._get_global("cy_panic_null_ref")
            _ = self._call(panic, [])
            _ = self._unreachable()

        elif instr.opcode == Opcode.THROW:
            exception_object = (
                self._get_operand(instr.lhs) if instr.lhs is not None else None
            )
            cast(EHCodegenHost, cast(object, self))._emit_throw(exception_object)

        elif instr.opcode == Opcode.BITCAST:
            value = cast(ValueCodegenHost, cast(object, self))._get_operand(instr.lhs)
            if instr.rhs is None:
                raise TypeError("BITCAST requires a target type operand")
            target_hir_type = instr.rhs.value
            if target_hir_type is not None and not isinstance(target_hir_type, HirType):
                raise TypeError("BITCAST target type must be HIR type metadata")
            target_type = self._llvm_type(target_hir_type)
            result = self._coerce_value_to_type(
                value,
                target_type,
                target_unsigned=cast(
                    FunctionCodegenHost, cast(object, self)
                )._is_unsigned_type(target_hir_type),
            )
            if instr.dest is None:
                raise TypeError("BITCAST requires a destination")
            _ = cast(FunctionCodegenHost, cast(object, self))._bind_mir_var(
                instr.dest, result
            )

        elif instr.opcode == Opcode.STR_LEN:
            cast(CallCodegenHost, cast(object, self))._emit_str_len(instr)

        elif instr.opcode == Opcode.STR_BYTE_AT:
            cast(CallCodegenHost, cast(object, self))._emit_str_byte_at(instr)

        elif instr.opcode == Opcode.STR_BYTE_SLICE:
            cast(CallCodegenHost, cast(object, self))._emit_str_byte_slice(instr)

        elif instr.opcode == Opcode.STR_CODEPOINT_AT:
            cast(CallCodegenHost, cast(object, self))._emit_str_codepoint_at(instr)

        elif instr.opcode == Opcode.STR_CODEPOINT_LEN:
            cast(CallCodegenHost, cast(object, self))._emit_str_codepoint_len(instr)

        elif instr.opcode == Opcode.STR_GRAPHEME_LEN:
            cast(CallCodegenHost, cast(object, self))._emit_str_grapheme_len(instr)

        elif (
            cast(CallCodegenHost, cast(object, self))._emit_call_instr(instr)
            or cast(VrefCodegenHost, cast(object, self))._emit_vref_instr(instr)
        ):
            pass

        elif instr.opcode == Opcode.TYPE_OBJECT_TABLE_DISPATCH:
            cast(VrefTableCodegenHost, cast(object, self))._emit_type_object_table_dispatch(instr)

        elif instr.opcode == Opcode.TYPE_OBJECT_STATIC_CALL:
            cast(VrefTableCodegenHost, cast(object, self))._emit_type_object_static_call(instr)

        elif instr.opcode == Opcode.TYPE_OBJECT_CONSTRUCTOR_CALL:
            cast(VrefTableCodegenHost, cast(object, self))._emit_type_object_constructor_call(instr)

        elif instr.opcode == Opcode.TYPE_OBJECT_RESULT_LAYOUT_LOOKUP:
            cast(VrefTableCodegenHost, cast(object, self))._emit_type_object_result_layout_lookup(
                instr
            )

        elif instr.opcode == Opcode.TYPE_OBJECT_OWNED_RESULT_FIELD:
            cast(VrefTableCodegenHost, cast(object, self))._emit_type_object_owned_result_field(
                instr
            )

        elif instr.opcode == Opcode.TYPE_OBJECT_OWNED_RESULT_VREF:
            cast(VrefTableCodegenHost, cast(object, self))._emit_type_object_owned_result_vref(
                instr
            )

        elif instr.opcode == Opcode.TYPE_OBJECT_OWNED_RESULT_DESTROY:
            cast(VrefTableCodegenHost, cast(object, self))._emit_type_object_owned_result_destroy(
                instr
            )

        else:
            raise NotImplementedError(
                f"Unsupported MIR opcode during LLVM codegen: {instr.opcode}"
            )
