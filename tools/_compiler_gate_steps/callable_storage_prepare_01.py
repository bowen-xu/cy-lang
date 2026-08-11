from __future__ import annotations
from typing import Any


def run(state: Any) -> Any:
    from tools import codegen_ir_helpers as ll

    state.ll = ll
    from cyc.codegen.callable_storage_meta import bind_storage_value_metadata_from_meta

    state.bind_storage_value_metadata_from_meta = bind_storage_value_metadata_from_meta
    from cyc.codegen.callable_storage_meta import bind_tuple_metadata_from_meta

    state.bind_tuple_metadata_from_meta = bind_tuple_metadata_from_meta
    # 该 gate 构造并检查 typed-pointer fixture，不能隐式跟随生产默认 backend。
    # 显式使用 test/tooling-only codegen，native producer 由专项 gate 单独验证。
    from tests.unit.codegen_ir_helpers import LLVMCodeGen

    state.LLVMCodeGen = LLVMCodeGen
    from cyc.hir.nodes import (
        HirArrayConsExpr,
        HirArrayType,
        HirAssign,
        HirBinOp,
        HirCall,
        HirDictType,
        HirClass,
        HirCrefType,
        HirFuncType,
        HirFunction,
        HirFor,
        HirLiteral,
        HirListType,
        HirModule,
        HirNameRef,
        HirParam,
        HirPrimitiveType,
        HirCrefExpr,
        HirRefType,
        HirRefExpr,
        HirReturn,
        HirSetType,
        HirSubscript,
        HirTupleType,
        HirTupleLiteral,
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
    state.project_callable_storage_fields_for_abi = (
        project_callable_storage_fields_for_abi
    )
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

    state.TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION = (
        TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION
    )
    from cyc.compiler import compile_file

    state.compile_file = compile_file
    from cyc.support import jit_execute, link_support_into_module

    state.jit_execute = jit_execute
    state.link_support_into_module = link_support_into_module
    state.codegen_types_source = _read_gate_source(ROOT, "cyc/codegen/types.py")
    state.codegen_functions_source = (ROOT / "cyc/codegen/functions.py").read_text(
        encoding="utf-8"
    )
    state.codegen_calls_source = _read_gate_source(ROOT, "cyc/codegen/calls.py")
    state.codegen_eh_source = (ROOT / "cyc/codegen/eh.py").read_text(encoding="utf-8")
    state.codegen_memory_source = _read_gate_source(ROOT, "cyc/codegen/memory.py")
    state.codegen_container_list_source = _read_gate_source(
        ROOT, "cyc/codegen/container_list.py"
    )
    state.codegen_container_cleanup_source = _read_gate_source(
        ROOT, "cyc/codegen/container_cleanup.py"
    )
    state.mir_call_builtins_source = (ROOT / "cyc/mir/call_builtins.py").read_text(
        encoding="utf-8"
    )
    state.mir_functions_source = _read_gate_source(ROOT, "cyc/mir/functions.py")
    state.mir_constructors_source = (ROOT / "cyc/mir/constructors.py").read_text(
        encoding="utf-8"
    )
    state.mir_call_attr_source = _read_gate_source(ROOT, "cyc/mir/call_attr.py")
    state.mir_attr_vref_source = (
        ROOT / "cyc/mir/attribute_call_vref_primitive.py"
    ).read_text(encoding="utf-8")
    state.mir_expressions_source = _read_gate_source(ROOT, "cyc/mir/expressions.py")
    state.mir_expr_utils_source = _read_gate_source(ROOT, "cyc/mir/expr_utils.py")
    state.mir_variables_source = (ROOT / "cyc/mir/variables.py").read_text(
        encoding="utf-8"
    )
    state.mir_lifetimes_source = (ROOT / "cyc/mir/lifetimes.py").read_text(
        encoding="utf-8"
    )
    state.mir_sequence_loops_source = (ROOT / "cyc/mir/sequence_loops.py").read_text(
        encoding="utf-8"
    )
    state.mir_variants_source = _read_gate_source(ROOT, "cyc/mir/variants.py")
    state.mir_exceptions_source = _read_gate_source(ROOT, "cyc/mir/exceptions.py")
    state.expression_calls_source = (ROOT / "cyc/mir/expression_calls.py").read_text(
        encoding="utf-8"
    )
    state.function_params_source = (ROOT / "cyc/mir/function_params.py").read_text(
        encoding="utf-8"
    )
    state.vref_tables_source = _read_gate_source(ROOT, "cyc/codegen/vref_tables.py")
    state.vref_wrappers_source = _read_gate_source(ROOT, "cyc/codegen/vref_wrappers.py")
    state.vref_abi_source = (ROOT / "cyc/vref_abi.py").read_text(encoding="utf-8")

    def method_source(source: str, name: str) -> str:
        start = source.find(f"    def {name}(")
        if start < 0:
            return ""
        end = source.find("\n    def ", start + 1)
        return source[start:] if end < 0 else source[start:end]

    state.method_source = method_source
    state.llvm_type_source = state.method_source(
        state.codegen_types_source, "_llvm_type"
    )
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
        and "self._llvm_clean_function_type(hir_type)"
        in state.llvm_clean_callable_type_source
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
            "if isinstance(hir_type, HirFuncType):\n            return self._llvm_legacy_callable_type(hir_type)"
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
        and (
            "def _legacy_exception_state_param_type(" not in state.codegen_types_source
        )
    )
    state.codegen_clean_false_inventory_source = "\n".join(
        (
            source_path.read_text(encoding="utf-8")
            for source_path in sorted((ROOT / "cyc/codegen").rglob("*.py"))
        )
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
    state.invoke_arg_source = state.method_source(
        state.codegen_eh_source, "_get_invoke_arg"
    )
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
        (ROOT / "cyc/codegen/globals.py").read_text(encoding="utf-8"),
        "_declare_global_var",
    )
    state.legacy_callable_layout_clean_false_uses_are_isolated = (
        "def _legacy_callable_thunk(" in state.codegen_calls_source
        and "def _callable_thunk(" not in state.codegen_calls_source
        and (
            "legacy callable thunk generation is disabled"
            in state.method_source(state.codegen_calls_source, "_legacy_callable_thunk")
        )
        and (
            "def _reject_legacy_callable_value_generation("
            in state.codegen_calls_source
        )
        and (
            '_reject_legacy_callable_value_generation("function pointer value")'
            in state.function_ptr_value_source
        )
        and (
            '_reject_legacy_callable_value_generation("closure value")'
            in state.closure_value_source
        )
        and (
            '_reject_legacy_callable_value_generation("indirect callable call")'
            in state.indirect_function_call_source
        )
        and (
            '_reject_legacy_callable_value_generation("top-level callable copy")'
            in state.top_level_callable_copy_source
        )
        and (
            '_reject_legacy_callable_value_generation("top-level callable free")'
            in state.top_level_callable_free_source
        )
        and (
            '_reject_legacy_callable_value_generation("direct callable argument")'
            in state.direct_function_call_source
        )
        and (
            '_reject_legacy_callable_value_generation("invoke callable argument")'
            in state.invoke_arg_source
        )
        and (
            '_reject_legacy_callable_value_generation("callable store value")'
            in state.store_source
        )
        and (
            "_reject_legacy_callable_value_generation("
            in state.tuple_element_copy_source
            and '"tuple callable element copy"'
            in state.tuple_element_copy_source
        )
        and (
            '_reject_legacy_callable_value_generation("list callable element retain")'
            in state.list_retain_source
        )
        and (
            "_reject_legacy_callable_value_generation("
            in state.mir_var_type_source
            and '"MIR callable value layout"' in state.mir_var_type_source
        )
        and (
            '_reject_legacy_callable_value_generation("global callable declaration")'
            in state.global_var_decl_source
        )
        and ("_legacy_callable_thunk" not in state.function_ptr_value_source)
        and ("_legacy_callable_thunk" not in state.closure_value_source)
        and (
            "_llvm_callable_type_for_abi(target_type, clean=clean)"
            not in state.function_ptr_value_source
        )
        and (
            "_llvm_callable_type_for_abi(target_type, clean=clean)"
            not in state.closure_value_source
        )
        and (
            "_llvm_callable_type_for_abi(func_type, clean=clean)"
            not in state.indirect_function_call_source
        )
        and (
            "self._llvm_clean_callable_type(target_type)"
            in state.function_ptr_value_source
        )
        and (
            "self._llvm_clean_callable_type(target_type)" in state.closure_value_source
        )
        and (
            "self._llvm_clean_callable_type(func_type)"
            in state.indirect_function_call_source
        )
        and ("clean=True" in state.top_level_callable_copy_source)
        and ("clean=True" in state.top_level_callable_free_source)
        and ("clean=True" in state.direct_function_call_source)
        and ("clean=True" in state.invoke_arg_source)
        and ("clean=True" in state.store_source)
        and ("clean=True" in state.tuple_element_copy_source)
        and ("clean=True" in state.list_retain_source)
        and (
            "consume_callable_environment_ownership()"
            in state.direct_function_call_source
        )
        and (
            "consume_callable_environment_ownership()" in state.invoke_arg_source
        )
        and (
            "consume_callable_environment_ownership()" in state.store_source
        )
        and (
            "consume_callable_environment_ownership()" in state.list_retain_source
        )
        and ("clean=clean_callable" not in state.list_retain_source)
        and (
            "_llvm_callable_type_for_abi("
            not in state.codegen_clean_false_inventory_source
        )
        and (
            "return self._llvm_legacy_callable_type(hir_type)"
            in state.vref_legacy_callable_rejection_source
        )
        and (
            "def _is_legacy_callable_layout_to_clean_vref_boundary("
            in state.vref_wrappers_source
        )
        and (
            "_is_legacy_callable_layout_to_clean_vref_boundary(result.type, hir_type, target_type)"
            in state.method_source(
                state.vref_wrappers_source, "_coerce_vref_wrapper_return"
            )
        )
        and (
            "_is_legacy_callable_layout_to_clean_vref_boundary(arg.type, hir_type, target_type)"
            in state.method_source(
                state.vref_wrappers_source, "_coerce_vref_wrapper_arg"
            )
        )
        and (
            "_is_legacy_callable_layout_to_clean_vref_boundary(\n                elem_value.type"
            in state.method_source(
                state.vref_wrappers_source, "_coerce_vref_tuple_wrapper_arg"
            )
        )
        and ("clean=False" not in state.codegen_clean_false_inventory_source)
    )
    state.callable_value_uses_clean_storage_metadata = (
        "def _callable_metadata_uses_clean_abi(" in state.codegen_types_source
        and "return self._callable_metadata_uses_clean_abi("
        in state.method_source(
            state.codegen_types_source, "_callable_value_uses_clean_abi"
        )
        and (
            state.codegen_clean_false_inventory_source.count(
                'callable_storage_abi is not None and callable_storage_abi.kind == "callable"'
            )
            == 1
        )
        and ("_callable_metadata_uses_clean_abi(" in state.codegen_calls_source)
        and (
            "_callable_metadata_uses_clean_abi("
            in _read_gate_source(ROOT, "cyc/codegen/container_utils.py")
        )
        and (
            "_callable_metadata_uses_clean_abi("
            in _read_gate_source(ROOT, "cyc/codegen/container_cleanup.py")
        )
        and (
            "_callable_metadata_uses_clean_abi("
            in _read_gate_source(ROOT, "cyc/codegen/variant.py")
        )
        and (
            "_callable_metadata_uses_clean_abi("
            in _read_gate_source(ROOT, "cyc/codegen/memory.py")
        )
        and (
            "_callable_metadata_uses_clean_abi("
            in _read_gate_source(ROOT, "cyc/codegen/container_list.py")
        )
        and (
            "_callable_metadata_uses_clean_abi("
            in (ROOT / "cyc/codegen/container_set.py").read_text(encoding="utf-8")
        )
        and (
            "_callable_metadata_uses_clean_abi("
            in (ROOT / "cyc/codegen/globals.py").read_text(encoding="utf-8")
        )
        and (
            'clean=global_var.callable_abi == "clean"'
            not in (ROOT / "cyc/codegen/globals.py").read_text(encoding="utf-8")
        )
    )
    state.type_object_dispatch_param_consumes_recursive_storage_abi = (
        "arg_callable_storage_abis"
        in (ROOT / "cyc/mir/ir.py").read_text(encoding="utf-8")
        and "def _type_object_clean_callable_storage_abis_for_args("
        in state.mir_variants_source
        and (
            '"arg_callable_storage_abis": self._type_object_clean_callable_storage_abis_for_args('
            in state.mir_variants_source
        )
        and (
            '"callable_param_storage_abis": self._type_object_clean_callable_storage_abis_for_args('
            in state.mir_variants_source
        )
        and (
            "arg_callable_storage_abis=arg_callable_storage_abis"
            in state.mir_variants_source
        )
        and (
            "def _type_object_constructor_arg_key_items(" in state.mir_functions_source
        )
        and (
            "storage_abi.describe() if storage_abi is not None else abi_flag"
            in state.mir_functions_source
        )
        and (
            "self._type_object_constructor_arg_key_items(entry)"
            in state.mir_functions_source
        )
        and (
            'callable_param_storage_abis = tuple(meta.get("callable_param_storage_abis") or ())'
            in state.vref_tables_source
        )
        and (
            'arg_callable_storage_abis = tuple(meta.get("arg_callable_storage_abis") or ())'
            in state.vref_tables_source
        )
        and (
            'arg_callable_storage_abis = tuple(getattr(entry, "arg_callable_storage_abis", ()) or ())'
            in state.vref_tables_source
        )
        and (
            "callable_storage_abi=callable_storage_abi"
            in state.method_source(
                state.vref_tables_source, "_type_object_dispatch_arg_value"
            )
        )
        and (
            "clean_callable=clean_callable"
            in state.method_source(
                state.vref_tables_source, "_type_object_dispatch_arg_value"
            )
        )
        and (
            "callable_param_storage_abis[arg_index]"
            in state.method_source(
                state.vref_tables_source, "_emit_type_object_static_call"
            )
        )
        and (
            "arg_callable_storage_abis[arg_index]"
            in state.method_source(
                state.vref_tables_source, "_emit_type_object_constructor_call"
            )
        )
        and (
            "callable_storage_abi=None"
            in state.method_source(
                state.vref_tables_source, "_llvm_type_object_static_param_type"
            )
        )
        and (
            'if callable_storage_abi is not None or callable_abi == "clean":'
            in state.method_source(
                state.vref_tables_source, "_llvm_type_object_static_param_type"
            )
        )
        and (
            "storage_abi = callable_storage_abi or clean_callable_storage_abi_for_type(hir_type)"
            in state.method_source(
                state.vref_tables_source, "_llvm_type_object_static_param_type"
            )
        )
    )
