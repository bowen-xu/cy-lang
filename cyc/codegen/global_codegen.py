"""Module-global declarations with an explicit LLVM host boundary."""

from __future__ import annotations

from typing import cast

from cyc.codegen.call_codegen_contracts import reject_legacy_callable_value_generation
from cyc.codegen.global_codegen_host import GlobalCodegenHost
from cyc.hir.nodes import HirFuncType, HirTupleType, HirType
from cyc.mir.ir import MirGlobalVar

__all__: list[str] = [
    "declare_global_var",
    "declare_global_vars",
    "seed_function_globals",
]


def declare_global_var(host: GlobalCodegenHost, global_var: MirGlobalVar) -> None:
    """Declare one module global and retain its storage in the host cache."""

    if global_var.symbol in host._var_cache:
        return
    name = global_var.symbol.lstrip("@")
    existing = host._find_global(name)
    if existing is not None:
        host._var_cache[global_var.symbol] = existing
        return

    if isinstance(global_var.type, HirFuncType):
        if not host._callable_metadata_uses_clean_abi(
            callable_abi=global_var.callable_abi,
            callable_storage_abi=global_var.callable_storage_abi,
        ):
            reject_legacy_callable_value_generation("global callable declaration")
        llvm_type = host._llvm_clean_callable_type(global_var.type)
    elif global_var.callable_storage_abi is not None:
        llvm_type = host._llvm_type_for_callable_storage_abi(
            cast(HirType | None, global_var.type),
            global_var.callable_storage_abi,
        )
    elif isinstance(global_var.type, HirTupleType) and (
        global_var.tuple_elem_callable_abis is not None
        or (
            global_var.callable_storage_abi is not None
            and global_var.callable_storage_abi.kind == "tuple"
        )
    ):
        storage_abi = global_var.callable_storage_abi
        llvm_type = host._llvm_tuple_type_for_abi(
            global_var.type,
            callable_storage_abi=(
                storage_abi
                if storage_abi is not None and storage_abi.kind == "tuple"
                else None
            ),
            elem_callable_abis=global_var.tuple_elem_callable_abis,
        )
    else:
        llvm_type = host._llvm_type(cast(HirType | None, global_var.type))
    if host._is_void_type(llvm_type):
        raise TypeError(f"Cannot declare global variable {global_var.name} with void type")
    storage = host._global_variable(name, llvm_type)
    if global_var.is_external_declaration:
        host._set_linkage(storage, "external")
    else:
        host._set_linkage(storage, "internal")
        host._set_initializer(storage, host._null(llvm_type))
    host._var_cache[global_var.symbol] = storage


def declare_global_vars(
    host: GlobalCodegenHost, global_vars: list[MirGlobalVar]
) -> None:
    """Declare all module globals and establish the function-stage cache."""

    host._global_var_cache = {}
    for global_var in global_vars:
        declare_global_var(host, global_var)
        host._global_var_cache[global_var.symbol] = host._var_cache[global_var.symbol]


def seed_function_globals(host: GlobalCodegenHost) -> None:
    """Copy module global storage into the current function lookup cache."""

    for name, value in host._global_var_cache.items():
        host._var_cache[name] = value
