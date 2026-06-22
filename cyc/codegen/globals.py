"""LLVM declarations for module-level global variables."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.hir.nodes import HirFuncType, HirTupleType
from cyc.mir.ir import MirGlobalVar


class GlobalCodegenMixin:
    """Declare and expose module-level storage slots to function codegen."""

    def _declare_global_var(self, global_var: MirGlobalVar) -> None:
        if global_var.symbol in self._var_cache:
            return
        name = global_var.symbol.lstrip("@")
        existing = self._llvm_module.globals.get(name)
        if existing is not None:
            self._var_cache[global_var.symbol] = existing
            return

        if isinstance(global_var.type, HirFuncType):
            if not self._callable_metadata_uses_clean_abi(
                callable_abi=global_var.callable_abi,
                callable_storage_abi=getattr(global_var, "callable_storage_abi", None),
            ):
                self._reject_legacy_callable_value_generation("global callable declaration")
            llvm_type = self._llvm_clean_callable_type(global_var.type)
        elif getattr(global_var, "callable_storage_abi", None) is not None:
            llvm_type = self._llvm_type_for_callable_storage_abi(
                global_var.type,
                getattr(global_var, "callable_storage_abi", None),
            )
        elif (
            isinstance(global_var.type, HirTupleType)
            and (
                getattr(global_var, "tuple_elem_callable_abis", None) is not None
                or getattr(getattr(global_var, "callable_storage_abi", None), "kind", None) == "tuple"
            )
        ):
            storage_abi = getattr(global_var, "callable_storage_abi", None)
            llvm_type = self._llvm_tuple_type_for_abi(
                global_var.type,
                callable_storage_abi=(
                    storage_abi
                    if getattr(storage_abi, "kind", None) == "tuple"
                    else None
                ),
                elem_callable_abis=getattr(global_var, "tuple_elem_callable_abis", None),
            )
        else:
            llvm_type = self._llvm_type(global_var.type)
        if isinstance(llvm_type, ll.VoidType):
            raise TypeError(f"Cannot declare global variable {global_var.name} with void type")
        storage = ll.GlobalVariable(self._llvm_module, llvm_type, name=name)
        if global_var.is_external_declaration:
            storage.linkage = "external"
        else:
            storage.linkage = "internal"
            storage.initializer = ll.Constant(llvm_type, None)
        self._var_cache[global_var.symbol] = storage

    def _declare_global_vars(self, global_vars: list[MirGlobalVar]) -> None:
        self._global_var_cache = {}
        for global_var in global_vars:
            self._declare_global_var(global_var)
            self._global_var_cache[global_var.symbol] = self._var_cache[global_var.symbol]

    def _seed_function_globals(self) -> None:
        for name, value in getattr(self, "_global_var_cache", {}).items():
            self._var_cache[name] = value
