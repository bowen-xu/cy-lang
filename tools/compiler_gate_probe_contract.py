"""Shared failure and LLVM IR query contracts for compiler gate probes."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Protocol, cast

from cyc.codegen.ir_backend_provider import IRBackendProvider

__all__: list[str] = [
    "COMPILER_GATE_ROOT",
    "compile_error_type",
    "compile_gate_file",
    "compile_gate_file_with_provider",
    "compiler_gate_probe_errors",
    "llvm_function_has_no_arg_signature",
    "llvm_function_ir",
    "llvm_ir_has_call",
    "llvm_ir_has_invoke",
    "llvm_ir_has_no_call_exc_flag",
    "llvm_ir_has_no_legacy_state",
    "llvm_reachable_cleanup_ir",
]

COMPILER_GATE_ROOT: Path = Path(__file__).resolve().parents[1]


class _CompileGateFile(Protocol):
    """Describe the narrow compilation entry points used by gate probes."""

    def __call__(
        self,
        filepath: str,
        *,
        search_paths: list[str],
        compiled: dict[str, object],
        opt_level: str | int | None = 0,
    ) -> str: ...


def compile_error_type() -> type[Exception]:
    """Return the public compilation failure type exposed by the compiler."""

    # Lazy import avoids loading the full compiler composition root when only reading the gate contract.
    from cyc.compiler import CompileError

    return CompileError


def compile_gate_file(
    filepath: str,
    *,
    search_paths: list[str],
    compiled: dict[str, object],
    opt_level: str | int | None = 0,
) -> str:
    """Compile a single gate probe through the compiler's public entry point."""

    # Lazy import keeps gate step import boundaries light and centralizes compiler loading.
    from cyc.compiler import compile_file as compiler_compile_file

    compile_file = cast(_CompileGateFile, compiler_compile_file)
    return compile_file(
        filepath,
        search_paths=search_paths,
        compiled=compiled,
        opt_level=opt_level,
    )


def compile_gate_file_with_provider(
    filepath: str,
    *,
    search_paths: list[str],
    compiled: dict[str, object],
    ir_backend_provider: IRBackendProvider,
    externalize_imported_dependencies: bool = False,
    opt_level: str | int | None = 0,
) -> str:
    """Compile a single gate probe using the specified test backend."""

    from cyc.compiler import compile_file as compiler_compile_file

    return compiler_compile_file(
        filepath,
        search_paths=search_paths,
        compiled=compiled,
        ir_backend_provider=ir_backend_provider,
        externalize_imported_dependencies=externalize_imported_dependencies,
        opt_level=opt_level,
    )


def compiler_gate_probe_errors() -> tuple[type[Exception], ...]:
    """Return boundary exception types that allow converting a single probe into fail-closed evidence."""

    return (
        compile_error_type(),
        OSError,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
    )


def llvm_function_ir(ir: str, name: str) -> str:
    """Extract the specified function definition from module IR."""

    start = 0
    while True:
        define_start = ir.find("define ", start)
        if define_start == -1:
            return ""
        line_end = ir.find("\n", define_start)
        if line_end == -1:
            line_end = len(ir)
        header = ir[define_start:line_end]
        if f'@"{name}"(' in header or f"@{name}(" in header:
            next_define = ir.find("\ndefine ", line_end)
            return ir[define_start:] if next_define == -1 else ir[define_start:next_define]
        start = line_end + 1


def llvm_reachable_cleanup_ir(module_ir: str, function_ir: str) -> str:
    """Collect internal cleanup functions actually called by a function for cross-wrapper lifetime checks.

    Args:
        module_ir: LLVM module containing the caller and its internal cleanup functions.
        function_ir: Caller function definition to inspect.

    Returns:
        IR text of the caller and reachable internal cleanup functions; unrelated functions are excluded.
    """
    pattern: re.Pattern[str] = re.compile(
        r'(?:call|invoke)\s+void\s+@"?(__cy_(?:container_owner_dtor|list_dtor|dict_dtor|set_dtor|tuple_dtor|array_dtor|dtor_variant|callable_clean_dtor)[A-Za-z0-9_]+)"?\s*\('
    )
    parts = [function_ir]
    seen: set[str] = set()
    index = 0
    while index < len(parts):
        for match in pattern.finditer(parts[index]):
            name = match.group(1)
            if name in seen:
                continue
            seen.add(name)
            callee = llvm_function_ir(module_ir, name)
            if callee:
                parts.append(callee)
        index += 1
    return "\n".join(parts)


def llvm_ir_has_call(ir: str, return_type: str, name: str) -> bool:
    """Check whether IR contains the specified regular call."""

    return f'call {return_type} @"{name}"' in ir or f"call {return_type} @{name}" in ir


def llvm_ir_has_invoke(ir: str, return_type: str, name: str) -> bool:
    """Check whether IR contains the specified exception-aware call."""

    return f'invoke {return_type} @"{name}"' in ir or f"invoke {return_type} @{name}" in ir


def llvm_function_has_no_arg_signature(
    function_ir: str,
    return_type: str,
    name: str,
) -> bool:
    """Check whether a function definition has the specified zero-argument signature."""

    if not function_ir:
        return False
    header = function_ir.splitlines()[0]
    return (
        f'define {return_type} @"{name}"()' in header or f"define {return_type} @{name}()" in header
    )


def llvm_ir_has_no_legacy_state(*irs: str) -> bool:
    """Check whether a collection of IR snippets is completely free of legacy exception state."""

    return all("__cy_legacy_exc_state" not in ir for ir in irs)


def llvm_ir_has_no_call_exc_flag(*irs: str) -> bool:
    """Check whether a collection of IR snippets is completely free of legacy call-exception markers."""

    return all("call_exc_flag" not in ir for ir in irs)
