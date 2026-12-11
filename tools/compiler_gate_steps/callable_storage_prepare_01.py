"""Stage implementation for a compiler gate."""

from __future__ import annotations

from tools.compiler_gate_probe_contract import COMPILER_GATE_ROOT
from tools.compiler_gate_sources import read_gate_source
from tools.compiler_gate_state import CompilerGateState

__all__: list[str] = []


def run(state: CompilerGateState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state for the gate stage.

    Returns:
        Updated gate state.
    """
    from tools import codegen_ir_helpers as ll

    state.ll = ll
    from cyc.codegen.callable_storage_meta import bind_storage_value_metadata_from_meta

    state.bind_storage_value_metadata_from_meta = bind_storage_value_metadata_from_meta
    from cyc.codegen.callable_storage_meta import bind_tuple_metadata_from_meta

    state.bind_tuple_metadata_from_meta = bind_tuple_metadata_from_meta
    # This gate builds and checks typed-pointer fixtures; it must not implicitly follow the default production backend.
    # Explicitly use test/tooling-only codegen; the native producer is verified separately by its dedicated gate.
    from tests.unit.codegen_ir_helpers import LLVMCodeGen

    state.LLVMCodeGen = LLVMCodeGen
    from cyc.hir.nodes import (
        HirArrayConsExpr,
        HirArrayType,
        HirAssign,
        HirBinOp,
        HirCall,
        HirClass,
        HirCrefExpr,
        HirCrefType,
        HirDictType,
        HirFor,
        HirFunction,
        HirFuncType,
        HirListType,
        HirLiteral,
        HirModule,
        HirNameRef,
        HirParam,
        HirPrimitiveType,
        HirRefExpr,
        HirRefType,
        HirReturn,
        HirSetType,
        HirSubscript,
        HirTupleLiteral,
        HirTupleType,
        HirUnionType,
        HirUnresolvedType,
        HirVarDecl,
        HirVariantConsExpr,
        HirVariantType,
        PrimitiveKind,
    )

    state.HirArrayConsExpr = HirArrayConsExpr
    state.HirArrayType = HirArrayType
    state.HirAssign = HirAssign
    state.HirBinOp = HirBinOp
    state.HirCall = HirCall
    state.HirDictType = HirDictType
    state.HirClass = HirClass
    state.HirCrefType = HirCrefType
    state.HirFuncType = HirFuncType
    state.HirFunction = HirFunction
    state.HirFor = HirFor
    state.HirLiteral = HirLiteral
    state.HirListType = HirListType
    state.HirModule = HirModule
    state.HirNameRef = HirNameRef
    state.HirParam = HirParam
    state.HirPrimitiveType = HirPrimitiveType
    state.HirCrefExpr = HirCrefExpr
    state.HirRefType = HirRefType
    state.HirRefExpr = HirRefExpr
    state.HirReturn = HirReturn
    state.HirSetType = HirSetType
    state.HirSubscript = HirSubscript
    state.HirTupleType = HirTupleType
    state.HirTupleLiteral = HirTupleLiteral
    state.HirUnionType = HirUnionType
    state.HirUnresolvedType = HirUnresolvedType
    state.HirVarDecl = HirVarDecl
    state.HirVariantConsExpr = HirVariantConsExpr
    state.HirVariantType = HirVariantType
    state.PrimitiveKind = PrimitiveKind
    from cyc.mir.callable_storage_abi import (
        clean_callable_storage_abi_for_type,
        project_callable_storage_fields_for_abi,
    )

    state.clean_callable_storage_abi_for_type = clean_callable_storage_abi_for_type
    state.project_callable_storage_fields_for_abi = project_callable_storage_fields_for_abi
    from cyc.mir.ir import (
        MirFunction,
        MirGlobalVar,
        MirInstr,
        MirOperand,
        MirVar,
        Opcode,
    )

    state.MirFunction = MirFunction
    state.MirGlobalVar = MirGlobalVar
    state.MirInstr = MirInstr
    state.MirOperand = MirOperand
    state.MirVar = MirVar
    state.Opcode = Opcode
    from cyc.mir.lower import MirLowerer

    state.MirLowerer = MirLowerer
    from cyc.vref_abi import TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION

    state.TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION = TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION
    from cyc.support import jit_execute, link_support_into_module

    state.jit_execute = jit_execute
    state.link_support_into_module = link_support_into_module
    state.codegen_types_source = read_gate_source(COMPILER_GATE_ROOT, "cyc/codegen/types.py")
    state.codegen_functions_source = read_gate_source(
        COMPILER_GATE_ROOT,
        "cyc/codegen/functions.py",
    )
    state.codegen_calls_source = read_gate_source(COMPILER_GATE_ROOT, "cyc/codegen/calls.py")
    state.codegen_eh_source = read_gate_source(COMPILER_GATE_ROOT, "cyc/codegen/eh.py")
    state.codegen_memory_source = read_gate_source(COMPILER_GATE_ROOT, "cyc/codegen/memory.py")
    state.codegen_container_list_source = read_gate_source(
        COMPILER_GATE_ROOT, "cyc/codegen/container_list.py"
    )
    state.codegen_container_cleanup_source = read_gate_source(
        COMPILER_GATE_ROOT, "cyc/codegen/container_cleanup.py"
    )
    state.mir_call_builtins_source = (COMPILER_GATE_ROOT / "cyc/mir/call_builtins.py").read_text(
        encoding="utf-8"
    )
    state.mir_functions_source = read_gate_source(COMPILER_GATE_ROOT, "cyc/mir/functions.py")
    state.mir_constructors_source = "\n".join(
        (
            (COMPILER_GATE_ROOT / "cyc/mir/constructors.py").read_text(encoding="utf-8"),
            (COMPILER_GATE_ROOT / "cyc/mir/call_ordered_args.py").read_text(
                encoding="utf-8"
            ),
        )
    )
    state.mir_call_attr_source = read_gate_source(COMPILER_GATE_ROOT, "cyc/mir/call_attr.py")
    state.mir_attr_vref_source = (
        COMPILER_GATE_ROOT / "cyc/mir/attribute_call_vref_primitive.py"
    ).read_text(encoding="utf-8")
    state.mir_expressions_source = read_gate_source(COMPILER_GATE_ROOT, "cyc/mir/expressions.py")
    state.mir_expr_utils_source = read_gate_source(COMPILER_GATE_ROOT, "cyc/mir/expr_utils.py")
    state.mir_variables_source = (COMPILER_GATE_ROOT / "cyc/mir/variables.py").read_text(
        encoding="utf-8"
    )
    state.mir_lifetimes_source = "\n".join(
        (
            (COMPILER_GATE_ROOT / "cyc/mir/lifetimes.py").read_text(encoding="utf-8"),
            (COMPILER_GATE_ROOT / "cyc/mir/lifetime_array_allocations.py").read_text(
                encoding="utf-8"
            ),
        )
    )
    state.mir_sequence_loops_source = (COMPILER_GATE_ROOT / "cyc/mir/sequence_loops.py").read_text(
        encoding="utf-8"
    )
    state.mir_variants_source = read_gate_source(COMPILER_GATE_ROOT, "cyc/mir/variants.py")
    state.mir_exceptions_source = read_gate_source(COMPILER_GATE_ROOT, "cyc/mir/exceptions.py")
    state.expression_calls_source = (COMPILER_GATE_ROOT / "cyc/mir/expression_calls.py").read_text(
        encoding="utf-8"
    )
    state.function_params_source = (COMPILER_GATE_ROOT / "cyc/mir/function_params.py").read_text(
        encoding="utf-8"
    )
    state.vref_tables_source = read_gate_source(COMPILER_GATE_ROOT, "cyc/codegen/vref_tables.py")
    state.vref_wrappers_source = read_gate_source(
        COMPILER_GATE_ROOT, "cyc/codegen/vref_wrappers.py"
    )
    state.vref_abi_source = (COMPILER_GATE_ROOT / "cyc/vref_abi.py").read_text(encoding="utf-8")

    def method_source(source: str, name: str) -> str:
        """Provide the tool-layer method_source operation."""
        start = source.find(f"    def {name}(")
        if start < 0:
            return ""
        end = source.find("\n    def ", start + 1)
        return source[start:] if end < 0 else source[start:end]

    def implementation_method_source(source: str, name: str) -> str:
        """Extract the last implementation from aggregated source, skipping leading Protocol declarations."""
        marker = f"    def {name}("
        starts: list[int] = []
        offset = 0
        while (start := source.find(marker, offset)) >= 0:
            starts.append(start)
            offset = start + 1
        if not starts:
            return ""
        start = starts[-1]
        end = source.find("\n    def ", start + 1)
        return source[start:] if end < 0 else source[start:end]

    state.method_source = method_source
    state.implementation_method_source = implementation_method_source
    state.llvm_type_source = state.method_source(state.codegen_types_source, "_llvm_type")
    state.llvm_clean_callable_type_source = state.method_source(
        state.codegen_types_source,
        "_llvm_clean_callable_type",
    )
    state.llvm_legacy_callable_type_source = state.method_source(
        state.codegen_types_source,
        "_llvm_legacy_callable_type",
    )
    state.callable_type_helper_requires_explicit_clean_flag = (
        "hir_type: HirFuncType" in state.llvm_clean_callable_type_source
        and "self._llvm_clean_function_type(hir_type)" in state.llvm_clean_callable_type_source
        and "hir_type: HirFuncType" in state.llvm_legacy_callable_type_source
        and "self._llvm_legacy_callable_function_type(hir_type)"
        in state.llvm_legacy_callable_type_source
        and ("def _llvm_callable_type_for_abi(" not in state.codegen_types_source)
    )
    state.llvm_param_type_source = state.method_source(
        state.codegen_types_source, "_llvm_param_type"
    )
    state.generic_llvm_type_rejects_callable_fallback = (
        "callable type requires explicit callable ABI" in state.llvm_type_source
        and "if isinstance(hir_type, HirFuncType):" in state.llvm_type_source
        and "raise TypeError(" in state.llvm_type_source
        and (
            "if isinstance(hir_type, HirFuncType):\n      "
            + "      return self._llvm_legacy_callable_type(hir_type)"
            not in state.llvm_type_source
        )
        and "hir_type: HirType | None" in state.llvm_param_type_source
        and ("clean_callable:" not in state.llvm_param_type_source)
        and ("clean_callable=" not in state.llvm_param_type_source)
        and ("_llvm_callable_type_for_abi(" not in state.llvm_param_type_source)
        and ("explicit named callable ABI helper" in state.llvm_param_type_source)
    )
    state.legacy_exception_state_type_is_private_codegen_helper = (
        bool(
            state.method_source(
                state.codegen_types_source,
                "_llvm_legacy_exception_state_type",
            )
        )
        and bool(
            state.method_source(
                state.codegen_types_source,
                "_llvm_legacy_exception_state_param_type",
            )
        )
        and (
            "arg_types.append(self._llvm_legacy_exception_state_param_type())"
            in state.method_source(
                state.codegen_types_source,
                "_llvm_legacy_callable_function_type",
            )
        )
        and ("LegacyExplicitState" not in state.codegen_types_source)
        and ("def _legacy_exception_state_param_type(" not in state.codegen_types_source)
    )
    state.codegen_clean_false_inventory_source = "\n".join(
        source_path.read_text(encoding="utf-8")
        for source_path in sorted((COMPILER_GATE_ROOT / "cyc/codegen").rglob("*.py"))
    )
    state.vref_legacy_callable_rejection_source = state.method_source(
        state.vref_wrappers_source, "_legacy_callable_type_for_clean_vref_rejection"
    )
    state.function_ptr_value_source = state.method_source(
        state.codegen_calls_source, "_emit_function_ptr_value"
    )
    state.closure_value_source = state.method_source(
        state.codegen_calls_source, "_emit_closure_value"
    )
    state.indirect_function_call_source = state.method_source(
        state.codegen_calls_source, "_emit_indirect_function_call"
    )
    state.top_level_callable_copy_source = state.method_source(
        state.codegen_calls_source, "_emit_callable_copy"
    )
    state.top_level_callable_free_source = state.method_source(
        state.codegen_calls_source, "_emit_callable_free"
    )
    state.direct_function_call_source = state.method_source(
        state.codegen_calls_source, "_emit_llvm_function_call"
    )
    state.invoke_arg_source = state.method_source(state.codegen_eh_source, "_get_invoke_arg")
    state.store_source = "\n".join(
        (
            state.method_source(state.codegen_memory_source, "_emit_store"),
            state.method_source(
                state.codegen_memory_source,
                "_retain_store_source",
            ),
        )
    )
    state.tuple_element_copy_source = state.method_source(
        state.codegen_memory_source, "_emit_tuple_element_copy"
    )
    state.list_retain_source = state.method_source(
        state.codegen_container_list_source, "_retain_value_for_container_boundary"
    )
    state.mir_var_type_source = state.method_source(
        state.codegen_types_source, "_llvm_type_for_mir_var"
    )
    state.global_var_decl_source = state.method_source(
        (COMPILER_GATE_ROOT / "cyc/codegen/globals.py").read_text(encoding="utf-8"),
        "_declare_global_var",
    )
    state.legacy_callable_layout_clean_false_uses_are_isolated = (
        "def _legacy_callable_thunk(" not in state.codegen_calls_source
        and "reject_legacy_callable_value_generation(" in state.codegen_calls_source
        and "_legacy_callable_thunk" not in state.function_ptr_value_source
        and "_legacy_callable_thunk" not in state.closure_value_source
        and "_llvm_callable_type_for_abi(" not in state.codegen_clean_false_inventory_source
        and "def _is_legacy_callable_layout_to_clean_vref_boundary(" in state.vref_wrappers_source
        and all(
            "_is_legacy_callable_layout_to_clean_vref_boundary(" in source
            for source in (
                state.method_source(state.vref_wrappers_source, "_coerce_vref_wrapper_return"),
                state.method_source(state.vref_wrappers_source, "_coerce_vref_wrapper_arg"),
                state.method_source(state.vref_wrappers_source, "_coerce_vref_tuple_wrapper_arg"),
            )
        )
        and "clean=False" not in state.codegen_clean_false_inventory_source
    )
    state.callable_value_uses_clean_storage_metadata = (
        "def _callable_metadata_uses_clean_abi(" in state.codegen_types_source
        and all(
            "_callable_metadata_uses_clean_abi(" in source
            for source in (
                state.codegen_calls_source,
                read_gate_source(COMPILER_GATE_ROOT, "cyc/codegen/container_utils.py"),
                read_gate_source(COMPILER_GATE_ROOT, "cyc/codegen/container_cleanup.py"),
                read_gate_source(COMPILER_GATE_ROOT, "cyc/codegen/variant.py"),
                read_gate_source(COMPILER_GATE_ROOT, "cyc/codegen/memory.py"),
                read_gate_source(COMPILER_GATE_ROOT, "cyc/codegen/container_list.py"),
                read_gate_source(COMPILER_GATE_ROOT, "cyc/codegen/container_set.py"),
                (COMPILER_GATE_ROOT / "cyc/codegen/globals.py").read_text(encoding="utf-8"),
            )
        )
        and (
            'clean=global_var.callable_abi == "clean"'
            not in (COMPILER_GATE_ROOT / "cyc/codegen/globals.py").read_text(encoding="utf-8")
        )
    )
    state.type_object_dispatch_param_consumes_recursive_storage_abi = (
        "arg_callable_storage_abis"
        in (COMPILER_GATE_ROOT / "cyc/mir/ir.py").read_text(encoding="utf-8")
        and "def _type_object_clean_callable_storage_abis_for_args(" in state.mir_variants_source
        and ("arg_callable_storage_abis = (" in state.mir_variants_source)
        and ("callable_param_storage_abis = (" in state.mir_variants_source)
        and ("arg_callable_storage_abis=arg_callable_storage_abis" in state.mir_variants_source)
        and ("callable_param_storage_abis=callable_param_storage_abis" in state.mir_variants_source)
        and ("def _type_object_constructor_arg_key_items(" in state.mir_functions_source)
        and (
            "storage_abi.describe() if storage_abi is not None else abi_flag"
            in state.mir_functions_source
        )
        and ("self._type_object_constructor_arg_key_items(entry)" in state.mir_functions_source)
        and ("callable_param_storage_abis" in state.vref_tables_source)
        and ("arg_callable_storage_abis" in state.vref_tables_source)
        and all(
            token in state.vref_tables_source
            for token in (
                "callable_storage_abi=callable_storage_abi",
                "clean_callable=clean_callable",
                "callable_param_storage_abis[arg_index]",
                "arg_callable_storage_abis[arg_index]",
                "clean_callable_storage_abi_for_type(hir_type)",
            )
        )
    )
