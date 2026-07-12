"""LLVM lowering helpers for function calls."""

from __future__ import annotations

from cyc.codegen.callable_storage_meta import dict_value_callable_storage_abi

from cyc.codegen.callable_storage_meta import list_element_callable_storage_abi

from cyc.codegen.callable_storage_meta import set_element_callable_storage_abi

from cyc.codegen.callable_storage_meta import tuple_child_callable_storage_metadata

from cyc.codegen.callable_storage_meta import with_projected_callable_storage_fields

from cyc.codegen.unicode_grapheme_data import (
    EXTENDED_PICTOGRAPHIC_RANGES,
    GRAPHEME_CONTROL_RANGES,
    GRAPHEME_CR_RANGES,
    GRAPHEME_EXTEND_RANGES,
    GRAPHEME_HANGUL_L_RANGES,
    GRAPHEME_HANGUL_T_RANGES,
    GRAPHEME_HANGUL_V_RANGES,
    GRAPHEME_INCB_CONSONANT_RANGES,
    GRAPHEME_INCB_EXTEND_RANGES,
    GRAPHEME_INCB_LINKER_RANGES,
    GRAPHEME_LF_RANGES,
    GRAPHEME_PREPEND_RANGES,
    GRAPHEME_REGIONAL_INDICATOR_RANGES,
    GRAPHEME_ZWJ_RANGES,
)

from cyc.hir.nodes import (
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirFunction,
    HirListType,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirUnionType,
    HirVariantType,
    HirUnresolvedType,
    PrimitiveKind,
)

from cyc.hir.type_normalization import is_variant_family_type

from cyc.hir.type_normalization import normalize_variant_family_type

from cyc.grounding.grounded import is_supported_inline_primitive

from cyc.mir.callable_storage_abi import CallableStorageAbi, clean_callable_storage_abi_for_type

from cyc.mir.ir import MirOperand, MirVar, Opcode

from cyc.vref_abi import abi_identity_hash

from ._call_codegen_dispatch_and_strings_01 import _CallCodegenDispatchAndStrings01
from ._call_codegen_dispatch_and_strings_02 import _CallCodegenDispatchAndStrings02
from ._call_codegen_direct_and_grounded_01 import _CallCodegenDirectAndGrounded01
from ._call_codegen_callable_thunks_01 import _CallCodegenCallableThunks01
from ._call_codegen_callable_thunks_02 import _CallCodegenCallableThunks02
from ._call_codegen_closure_metadata_01 import _CallCodegenClosureMetadata01
from ._call_codegen_callable_lifecycle_01 import _CallCodegenCallableLifecycle01
from ._call_codegen_callable_lifecycle_02 import _CallCodegenCallableLifecycle02

__all__: list[str] = ["CallCodegenMixin"]


class CallCodegenMixin(
    _CallCodegenDispatchAndStrings01,
    _CallCodegenDispatchAndStrings02,
    _CallCodegenDirectAndGrounded01,
    _CallCodegenCallableThunks01,
    _CallCodegenCallableThunks02,
    _CallCodegenClosureMetadata01,
    _CallCodegenCallableLifecycle01,
    _CallCodegenCallableLifecycle02,
):
    """组合调用分派、thunk、closure metadata 与生命周期生成职责。"""
