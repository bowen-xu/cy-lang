"""Callable-storage prepare cleanup-helper evidence reader."""

from __future__ import annotations

from collections.abc import Callable

__all__: list[str] = ["callable_cleanup_helpers_require_explicit_clean"]


def callable_cleanup_helpers_require_explicit_clean(
    method_source: Callable[[str, str], str],
    codegen_calls_source: str,
    codegen_container_cleanup_source: str,
) -> bool:
    """Verify that callable copy/free/destructor helpers all use explicit clean ABI.

    Args:
        method_source: Reader that extracts a single method implementation from gate source.
        codegen_calls_source: Source containing callable copy/free helpers.
        codegen_container_cleanup_source: Source containing the callable destructor helper.

    Returns:
        True if all three helpers satisfy explicit clean ABI.
    """

    copy_source = method_source(codegen_calls_source, "_emit_callable_copy_value")
    free_source = method_source(codegen_calls_source, "_emit_callable_free_value")
    destructor_source = method_source(codegen_container_cleanup_source, "_callable_dtor_for_type")
    return (
        "clean: bool = False" not in copy_source
        and "clean: bool = False" not in free_source
        and "clean: bool = False" not in destructor_source
        and "clean: bool" in copy_source
        and "clean: bool" in free_source
        and 'reject_legacy_callable_value_generation("callable copy helper")' in copy_source
        and 'reject_legacy_callable_value_generation("callable free helper")' in free_source
        and "_llvm_clean_callable_type(callable_type)" in copy_source
        and "_llvm_clean_callable_type(callable_type)" in free_source
        and "_llvm_callable_type_for_abi(callable_type, clean=clean)" not in copy_source
        and "_llvm_callable_type_for_abi(callable_type, clean=clean)" not in free_source
        and "clean: bool" in destructor_source
        and 'reject_legacy_callable_value_generation("callable destructor wrapper")'
        in destructor_source
        and "__cy_callable_clean_dtor_" in destructor_source
        and "_llvm_clean_callable_type(hir_type)" in destructor_source
        and "_llvm_callable_type_for_abi(hir_type, clean=clean)" not in destructor_source
    )
