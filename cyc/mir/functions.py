"""MIR lowering for modules, functions, methods, and nested functions."""

from __future__ import annotations

from dataclasses import dataclass

from cyc.exceptions import BUILTIN_EXCEPTIONS, exception_class_matches

from cyc.grounding.grounding_space import grounding_for_module

from cyc.hir.decorators import (
    decorators_mark_const_method,
    decorators_mark_interface,
    decorators_mark_overload,
    decorators_mark_staticmethod,
)

from cyc.hir.class_layout import class_linearization, direct_nominal_base_names, is_interface_only_class

from cyc.hir.class_layout import ordered_class_field_names

from cyc.hir.nodes import (
    HirAssign,
    HirArrayConsExpr,
    HirArrayType,
    HirAttr,
    HirBinOp,
    HirBreak,
    HirClass,
    HirConstType,
    HirConstrainedProtocolType,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirContinue,
    HirDel,
    HirExpression,
    HirFor,
    HirFuncType,
    HirFunction,
    HirGenericClassTypeObjectExpr,
    HirIf,
    HirLiteral,
    HirMatch,
    HirModule,
    HirNameRef,
    HirNewExpr,
    HirParam,
    HirProtocol,
    HirPrimitiveType,
    PrimitiveKind,
    HirRaise,
    HirRefExpr,
    HirReturn,
    HirListLiteral,
    HirListType,
    HirCrefType,
    HirDictLiteral,
    HirDictType,
    HirSetLiteral,
    HirSetType,
    HirSlice,
    HirSubscript,
    HirType,
    HirTypeObjectType,
    HirRefType,
    HirTry,
    HirTupleLiteral,
    HirTupleType,
    HirTypeAlias,
    HirUnionType,
    HirUnresolvedType,
    HirUrefType,
    HirVariantConsExpr,
    HirVariantType,
    HirVarDecl,
    HirVrefExpr,
    HirVrefType,
    HirWhile,
)

from cyc.hir.protocol_defaults import protocol_default_function

from cyc.hir.traversal import direct_hir_children

from cyc.hir.type_normalization import is_variant_family_type

from cyc.mir.eh import (
    DEFAULT_EH_PERSONALITY,
    MirCatchClause,
    MirEHRegion,
    MirEndCatchInstr,
    MirLandingPad,
    MirRethrowTerminator,
    build_catch_landing_sequence,
)

from cyc.mir.exception_abi import (
    ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS,
    ExceptionLoweringMode,
)

from cyc.mir.exception_context import ExceptionAbiContextMixin

from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    project_callable_storage_fields_for_abi,
)

from cyc.mir.callable_tracking import CallableTrackingMixin

from cyc.mir.ir import (
    MirFunction,
    MirInstr,
    MirModule,
    MirOperand,
    MirTypeObjectConstructorEntry,
    MirTypeObjectConstructorTable,
    MirTypeObjectStaticWitnessEntry,
    MirTypeObjectStaticWitnessTable,
    MirVar,
    Opcode,
)

from cyc.vref_abi import (
    is_vref_protocol_method_name,
    type_object_constructor_argument_key,
    type_object_constructor_helper_symbol,
    type_object_constructor_table_symbol,
    type_object_static_witness_table_symbol,
)

MODULE_INIT_FUNCTION_NAME = "__cy_module_init"

MODULE_FINI_FUNCTION_NAME = "__cy_module_fini"

@dataclass(frozen=True, slots=True)
class _LegacyCallableScanContext:
    """legacy callable target 扫描在当前 storage 边界上的类型与 ABI 约束。"""

    expected_type: HirType | None
    storage_abi: CallableStorageAbi | None
    is_callable_boundary: bool

    def child_abi(self, kind: str, index: int) -> CallableStorageAbi | None:
        """仅在当前 ABI kind 匹配时返回指定 child。"""

        if self.storage_abi is None or self.storage_abi.kind != kind:
            return None
        return self.storage_abi.child_at(kind, index)

    def child_allows_clean_callable(self, kind: str, index: int) -> bool:
        """报告指定 child 是否已经证明可使用 clean callable storage。"""

        child = self.child_abi(kind, index)
        return child is not None and child.has_clean_callable()

from ._function_lowering_module_surface_01 import _FunctionLoweringModuleSurface01
from ._function_lowering_module_surface_02 import _FunctionLoweringModuleSurface02
from ._function_lowering_module_surface_03 import _FunctionLoweringModuleSurface03
from ._function_lowering_module_surface_04 import _FunctionLoweringModuleSurface04
from ._function_lowering_callable_storage_analysis_01 import _FunctionLoweringCallableStorageAnalysis01
from ._function_lowering_callable_storage_analysis_02 import _FunctionLoweringCallableStorageAnalysis02
from ._function_lowering_callable_storage_analysis_03 import _FunctionLoweringCallableStorageAnalysis03
from ._function_lowering_callable_storage_analysis_04 import _FunctionLoweringCallableStorageAnalysis04
from ._function_lowering_callable_storage_analysis_05 import _FunctionLoweringCallableStorageAnalysis05
from ._function_lowering_callable_storage_analysis_06 import _FunctionLoweringCallableStorageAnalysis06
from ._function_lowering_callable_storage_analysis_07 import _FunctionLoweringCallableStorageAnalysis07
from ._function_lowering_callable_storage_analysis_08 import _FunctionLoweringCallableStorageAnalysis08
from ._function_lowering_callable_storage_analysis_09 import _FunctionLoweringCallableStorageAnalysis09
from ._function_lowering_callable_storage_analysis_10 import _FunctionLoweringCallableStorageAnalysis10
from ._function_lowering_declaration_lowering_01 import _FunctionLoweringDeclarationLowering01
from ._function_lowering_declaration_lowering_02 import _FunctionLoweringDeclarationLowering02
from ._function_lowering_declaration_lowering_03 import _FunctionLoweringDeclarationLowering03
from ._function_lowering_zero_cost_support_01 import _FunctionLoweringZeroCostSupport01
from ._function_lowering_zero_cost_support_02 import _FunctionLoweringZeroCostSupport02
from ._function_lowering_zero_cost_support_03 import _FunctionLoweringZeroCostSupport03
from ._function_lowering_zero_cost_support_04 import _FunctionLoweringZeroCostSupport04
from ._function_lowering_zero_cost_support_05 import _FunctionLoweringZeroCostSupport05
from ._function_lowering_zero_cost_support_06 import _FunctionLoweringZeroCostSupport06
from ._function_lowering_zero_cost_support_07 import _FunctionLoweringZeroCostSupport07
from ._function_lowering_iterator_storage_analysis_01 import _FunctionLoweringIteratorStorageAnalysis01
from ._function_lowering_iterator_storage_analysis_02 import _FunctionLoweringIteratorStorageAnalysis02
from ._function_lowering_iterator_storage_analysis_03 import _FunctionLoweringIteratorStorageAnalysis03
from ._function_lowering_iterator_storage_analysis_04 import _FunctionLoweringIteratorStorageAnalysis04
from ._function_lowering_iterator_storage_analysis_05 import _FunctionLoweringIteratorStorageAnalysis05
from ._function_lowering_iterator_storage_analysis_06 import _FunctionLoweringIteratorStorageAnalysis06
from ._function_lowering_iterator_storage_analysis_07 import _FunctionLoweringIteratorStorageAnalysis07
from ._function_lowering_dynamic_abi_analysis_01 import _FunctionLoweringDynamicAbiAnalysis01
from ._function_lowering_dynamic_abi_analysis_02 import _FunctionLoweringDynamicAbiAnalysis02
from ._function_lowering_dynamic_abi_analysis_03 import _FunctionLoweringDynamicAbiAnalysis03
from ._function_lowering_module_lifecycle_01 import _FunctionLoweringModuleLifecycle01

__all__: list[str] = ["FunctionLoweringMixin"]


class FunctionLoweringMixin(
    _FunctionLoweringModuleSurface01,
    _FunctionLoweringModuleSurface02,
    _FunctionLoweringModuleSurface03,
    _FunctionLoweringModuleSurface04,
    _FunctionLoweringCallableStorageAnalysis01,
    _FunctionLoweringCallableStorageAnalysis02,
    _FunctionLoweringCallableStorageAnalysis03,
    _FunctionLoweringCallableStorageAnalysis04,
    _FunctionLoweringCallableStorageAnalysis05,
    _FunctionLoweringCallableStorageAnalysis06,
    _FunctionLoweringCallableStorageAnalysis07,
    _FunctionLoweringCallableStorageAnalysis08,
    _FunctionLoweringCallableStorageAnalysis09,
    _FunctionLoweringCallableStorageAnalysis10,
    _FunctionLoweringDeclarationLowering01,
    _FunctionLoweringDeclarationLowering02,
    _FunctionLoweringDeclarationLowering03,
    _FunctionLoweringZeroCostSupport01,
    _FunctionLoweringZeroCostSupport02,
    _FunctionLoweringZeroCostSupport03,
    _FunctionLoweringZeroCostSupport04,
    _FunctionLoweringZeroCostSupport05,
    _FunctionLoweringZeroCostSupport06,
    _FunctionLoweringZeroCostSupport07,
    _FunctionLoweringIteratorStorageAnalysis01,
    _FunctionLoweringIteratorStorageAnalysis02,
    _FunctionLoweringIteratorStorageAnalysis03,
    _FunctionLoweringIteratorStorageAnalysis04,
    _FunctionLoweringIteratorStorageAnalysis05,
    _FunctionLoweringIteratorStorageAnalysis06,
    _FunctionLoweringIteratorStorageAnalysis07,
    _FunctionLoweringDynamicAbiAnalysis01,
    _FunctionLoweringDynamicAbiAnalysis02,
    _FunctionLoweringDynamicAbiAnalysis03,
    _FunctionLoweringModuleLifecycle01,
    CallableTrackingMixin,
    ExceptionAbiContextMixin,
):
    """组合模块、函数、ABI 与生命周期 lowering 职责。"""
