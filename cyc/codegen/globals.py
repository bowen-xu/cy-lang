"""LLVM declarations for module-level global variables."""

from __future__ import annotations

from typing import cast

from cyc.codegen.call_codegen_contracts import reject_legacy_callable_value_generation
from cyc.codegen.global_codegen_host import GlobalCodegenHost
from cyc.hir.nodes import HirFuncType, HirTupleType, HirType
from cyc.mir.ir import MirGlobalVar

__all__: list[str] = ["GlobalCodegenMixin"]

type _Cache = dict[str, object]


class GlobalCodegenMixin:
    """Declare and expose module-level storage slots to function codegen."""

    # Provided by the module-state property at the composition root.
    @property
    def _global_var_cache(self) -> _Cache:
        """Return the module global cache; backing storage is provided by the composition root."""

        raise NotImplementedError("composition root must provide global cache")

    @_global_var_cache.setter
    def _global_var_cache(self, value: _Cache) -> None:
        """Update the module global cache; concrete storage is provided by the composition root."""

        del value
        raise NotImplementedError("composition root must provide global cache")

    def _declare_global_var(
        self: GlobalCodegenHost,
        global_var: MirGlobalVar,
    ) -> None:
        if global_var.symbol in self._var_cache:
            return
        name = global_var.symbol.lstrip("@")
        existing = self._find_global(name)
        if existing is not None:
            self._var_cache[global_var.symbol] = existing
            return

        if isinstance(global_var.type, HirFuncType):
            if not self._callable_metadata_uses_clean_abi(
                callable_abi=global_var.callable_abi,
                callable_storage_abi=global_var.callable_storage_abi,
            ):
                reject_legacy_callable_value_generation("global callable declaration")
            llvm_type = self._llvm_clean_callable_type(global_var.type)
        elif global_var.callable_storage_abi is not None:
            llvm_type = self._llvm_type_for_callable_storage_abi(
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
            llvm_type = self._llvm_tuple_type_for_abi(
                global_var.type,
                callable_storage_abi=(
                    storage_abi
                    if storage_abi is not None and storage_abi.kind == "tuple"
                    else None
                ),
                elem_callable_abis=global_var.tuple_elem_callable_abis,
            )
        else:
            llvm_type = self._llvm_type(cast(HirType | None, global_var.type))
        if self._is_void_type(llvm_type):
            raise TypeError(
                f"Cannot declare global variable {global_var.name} with void type"
            )
        storage = self._global_variable(name, llvm_type)
        if global_var.is_external_declaration:
            self._set_linkage(storage, "external")
        else:
            self._set_linkage(storage, "internal")
            self._set_initializer(storage, self._null(llvm_type))
        self._var_cache[global_var.symbol] = storage

    def _declare_global_vars(
        self: GlobalCodegenHost,
        global_vars: list[MirGlobalVar],
    ) -> None:
        """Declare all module globals and initialize function-stage caches."""

        self._global_var_cache = {}
        for global_var in global_vars:
            self._declare_global_var(global_var)
            self._global_var_cache[global_var.symbol] = self._var_cache[
                global_var.symbol
            ]

    def _seed_function_globals(self: GlobalCodegenHost) -> None:
        for name, value in self._global_var_cache.items():
            self._var_cache[name] = value
