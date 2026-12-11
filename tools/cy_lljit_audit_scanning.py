"""General backend-dependency scanning for the Cy LLJIT migration."""

from __future__ import annotations

import ast
import shlex
from collections.abc import Iterable
from pathlib import Path
from typing import cast

from tools.cy_lljit_audit_models import (
    COMPILER_TOOL_WRAPPERS,
    EXTERNAL_BUILD_TOOLS,
    SCAN_ROOTS,
    BackendMigrationHit,
)

__all__: list[str] = [
    "ast_call_name",
    "enclosing_function_name",
    "is_file_path_call",
    "is_ir_factory_provider_value",
    "is_support_ir_literal",
    "iter_python_files",
    "parent_map",
    "rel_path",
    "scan_cy_lljit_backend_migration",
    "scope_for_path",
    "source_line",
]


def rel_path(path: Path, root: Path) -> str:
    """Return the POSIX path relative to the audit root."""
    return path.relative_to(root).as_posix()


def scope_for_path(path: str) -> str:
    """Return the LLJIT audit ownership scope for a path."""
    if path == "cyc/legacy_llvm_backend.py":
        return "legacy_backend"
    if path in {"cyc/support.py", "cyc/optimization.py"}:
        return "runtime_backend"
    if path.startswith("cyc/codegen/"):
        return "producer_codegen"
    if path.startswith("tools/"):
        return "tooling"
    if path.startswith("tests/"):
        return "tests"
    if path.startswith("cyc/"):
        return "compiler_other"
    return "other"


def iter_python_files(root: Path) -> Iterable[Path]:
    """Iterate over Python source files within the audit scope."""
    for root_name in SCAN_ROOTS:
        scan_root = root / root_name
        if not scan_root.exists():
            continue
        for path in scan_root.rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            yield path


def source_line(source_lines: list[str], node: ast.AST) -> str:
    """Return the cleaned source line corresponding to an AST node."""
    line = _node_line(node)
    if line <= 0 or line > len(source_lines):
        return ""
    return source_lines[line - 1].strip()


def parent_map(tree: ast.AST) -> dict[ast.AST, ast.AST]:
    """Build a mapping from AST nodes to their parent nodes."""
    parents: dict[ast.AST, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent
    return parents


def enclosing_function_name(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> str:
    """Return the enclosing function name for an AST node."""
    current = node
    while current in parents:
        current = parents[current]
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return current.name
    return ""


def ast_call_name(node: ast.AST) -> str:
    """Convert a call expression into a stable qualified name."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = ast_call_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def _node_line(node: ast.AST) -> int:
    """Read the line number of an AST node with source location."""
    if isinstance(node, ast.Module):
        return 0
    return cast(ast.expr | ast.stmt, node).lineno


def _node_column(node: ast.AST) -> int:
    """Read the column number of an AST node with source location."""
    if isinstance(node, ast.Module):
        return 0
    return cast(ast.expr | ast.stmt, node).col_offset


def is_ir_factory_provider_value(node: ast.AST) -> bool:
    """Determine whether an AST expression is an IR factory provider value."""
    if isinstance(node, ast.Name):
        return node.id == "shim"
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "_shim"
        and isinstance(node.value, ast.Name)
        and node.value.id == "self"
    )


def _compiler_tool_from_literal_command(call: ast.Call) -> str | None:
    if not call.args:
        return None
    first_arg = call.args[0]
    if isinstance(first_arg, (ast.List, ast.Tuple)):
        command = [
            element.value
            for element in first_arg.elts
            if isinstance(element, ast.Constant) and isinstance(element.value, str)
        ]
        return _compiler_tool_from_command_words(command)
    if isinstance(first_arg, ast.Constant) and isinstance(first_arg.value, str):
        return _compiler_tool_from_shell_string(first_arg.value)
    return None


def _is_process_spawn_call(call_name: str) -> bool:
    return call_name in {
        "_run",
        "os.popen",
        "os.system",
        "run",
        "subprocess.call",
        "subprocess.check_call",
        "subprocess.check_output",
        "subprocess.Popen",
        "subprocess.run",
    }


def _compiler_tool_from_shell_string(command: str) -> str | None:
    try:
        words = shlex.split(command)
    except ValueError:
        words = command.split()
    return _compiler_tool_from_command_words(words)


def _compiler_tool_from_command_words(words: list[str]) -> str | None:
    if not words:
        return None
    first = _command_basename(words[0])
    if first in EXTERNAL_BUILD_TOOLS:
        return first
    if first in COMPILER_TOOL_WRAPPERS:
        for word in words[1:8]:
            if "=" in word and not word.startswith("/"):
                continue
            candidate = _command_basename(word)
            if candidate in EXTERNAL_BUILD_TOOLS:
                return candidate
    return None


def _command_basename(value: str) -> str:
    return value.rsplit("/", 1)[-1]


def is_file_path_call(call_name: str) -> bool:
    """Determine whether a call name belongs to a file-path read boundary."""
    return call_name in {
        "open",
        "Path",
        "pathlib.Path",
        "os.path.join",
    }


def is_support_ir_literal(value: str) -> bool:
    """Determine whether a string references a support IR literal."""
    return value == "support.ll" or "support/support.ll" in value


def _is_llvmlite_binding_module(module: str) -> bool:
    return module == "llvmlite.binding" or module.startswith("llvmlite.binding.")


def _is_llvmlite_ir_module(module: str) -> bool:
    return module == "llvmlite.ir" or module.startswith("llvmlite.ir.")


def _hit(
    *,
    path: str,
    node: ast.AST,
    kind: str,
    symbol: str,
    source_lines: list[str],
) -> BackendMigrationHit:
    return BackendMigrationHit(
        path=path,
        line=_node_line(node),
        column=_node_column(node),
        kind=kind,
        symbol=symbol,
        scope=scope_for_path(path),
        text=source_line(source_lines, node),
    )


def scan_cy_lljit_backend_migration(root: Path) -> tuple[BackendMigrationHit, ...]:
    """Return source inventory for the Cy LLJIT backend migration."""

    root = root.resolve()
    hits: list[BackendMigrationHit] = []
    for path in iter_python_files(root):
        rel = rel_path(path, root)
        source = path.read_text(encoding="utf-8")
        source_lines = source.splitlines()
        try:
            tree = ast.parse(source, filename=str(path))
        except SyntaxError as exc:
            hits.append(
                BackendMigrationHit(
                    path=rel,
                    line=exc.lineno or 0,
                    column=exc.offset or 0,
                    kind="syntax_error",
                    symbol="syntax_error",
                    scope=scope_for_path(rel),
                    text=exc.msg,
                )
            )
            continue

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if _is_llvmlite_binding_module(alias.name):
                        hits.append(
                            _hit(
                                path=rel,
                                node=node,
                                kind="llvmlite_binding_import",
                                symbol=alias.name,
                                source_lines=source_lines,
                            )
                        )
                    elif _is_llvmlite_ir_module(alias.name):
                        hits.append(
                            _hit(
                                path=rel,
                                node=node,
                                kind="llvmlite_ir_import",
                                symbol=alias.name,
                                source_lines=source_lines,
                            )
                        )
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                for alias in node.names:
                    imported = f"{module}.{alias.name}" if module else alias.name
                    if (
                        module == "llvmlite" and alias.name == "binding"
                    ) or _is_llvmlite_binding_module(imported):
                        hits.append(
                            _hit(
                                path=rel,
                                node=node,
                                kind="llvmlite_binding_import",
                                symbol=imported,
                                source_lines=source_lines,
                            )
                        )
                    elif (module == "llvmlite" and alias.name == "ir") or _is_llvmlite_ir_module(
                        imported
                    ):
                        hits.append(
                            _hit(
                                path=rel,
                                node=node,
                                kind="llvmlite_ir_import",
                                symbol=imported,
                                source_lines=source_lines,
                            )
                        )
            elif isinstance(node, ast.Call):
                call_name = ast_call_name(node.func)
                if call_name.endswith("create_mcjit_compiler"):
                    hits.append(
                        _hit(
                            path=rel,
                            node=node,
                            kind="mcjit_create_compiler",
                            symbol=call_name,
                            source_lines=source_lines,
                        )
                    )
                compiler_tool = (
                    _compiler_tool_from_literal_command(node)
                    if _is_process_spawn_call(call_name)
                    else None
                )
                if compiler_tool in EXTERNAL_BUILD_TOOLS:
                    hits.append(
                        _hit(
                            path=rel,
                            node=node,
                            kind="compiler_subprocess",
                            symbol=compiler_tool,
                            source_lines=source_lines,
                        )
                    )
    return tuple(
        sorted(hits, key=lambda hit: (hit.path, hit.line, hit.column, hit.kind, hit.symbol))
    )
