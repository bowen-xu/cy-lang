"""Audit Cy backend dependencies that must move to native LLVM / ORC LLJIT."""

from __future__ import annotations

import argparse
import ast
import json
import shlex
import subprocess
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable


SCAN_ROOTS: tuple[str, ...] = ("cyc", "tools", "tests")
COMPILER_TOOLS: frozenset[str] = frozenset({"clang", "clang++", "c++"})
LINKER_AND_ARCHIVE_TOOLS: frozenset[str] = frozenset({
    "ar",
    "ld",
    "ld.lld",
    "ld64",
    "ld64.lld",
    "lld",
    "llvm-ar",
    "ranlib",
    "wasm-ld",
})
EXTERNAL_BUILD_TOOLS: frozenset[str] = COMPILER_TOOLS | LINKER_AND_ARCHIVE_TOOLS
COMPILER_TOOL_WRAPPERS: frozenset[str] = frozenset({"env", "xcrun"})
CURRENT_ALLOWED_HITS: tuple[tuple[str, str, str, str], ...] = (
    (
        "tests/unit/codegen_ir_helpers.py",
        "llvmlite_ir_import",
        "llvmlite.ir",
        "tests",
    ),
    (
        "tools/codegen_ir_helpers.py",
        "llvmlite_ir_import",
        "llvmlite.ir",
        "tooling",
    ),
)
CURRENT_ALLOWED_PRODUCER_IR_SYMBOLS: frozenset[str] = frozenset(
    {
        "create_array_type",
        "create_constant",
        "create_double_type",
        "create_float_type",
        "create_function",
        "create_function_type",
        "create_global_variable",
        "create_int_type",
        "create_ir_builder_at",
        "create_literal_struct_type",
        "create_module",
        "create_pointer_type",
        "create_void_type",
    }
)
CURRENT_ALLOWED_PRODUCER_CODEGEN_IR_SYMBOLS: frozenset[str] = frozenset(
    {
        "create_array_type",
        "create_constant",
        "create_double_type",
        "create_float_type",
        "create_function",
        "create_function_type",
        "create_global_variable",
        "create_int_type",
        "create_ir_builder_at",
        "create_literal_struct_type",
        "create_module",
        "create_pointer_type",
        "create_void_type",
    }
)
CURRENT_ALLOWED_PRODUCER_CODEGEN_IR_IMPORTS: frozenset[str] = frozenset()
CURRENT_ALLOWED_PRODUCER_IR_GROUPS: frozenset[str] = frozenset(
    {
        "builder",
        "constant",
        "eh",
        "module_function",
        "provider",
        "type",
    }
)
PRODUCER_IR_MIGRATION_GROUP_ORDER: tuple[str, ...] = (
    "type",
    "provider",
    "constant",
    "module_function",
    "builder",
    "eh",
)
PRODUCER_IR_FACTORY_CLASS_NAMES: frozenset[str] = frozenset(
    {
        "LLVMIRTypeFactoryMixin",
        "LLVMIRModuleFactoryMixin",
        "LLVMIRBuilderFactoryMixin",
        "LLVMIRConstantFactoryMixin",
        "LLVMIREHFactoryMixin",
        "LLVMIRFactoryMixin",
    }
)
PRODUCER_IR_PROVIDER_PROTOCOL_CLASS_NAME = "IRBackendProvider"
PRODUCER_IR_IMPORT_TIME_TARGETS: tuple[str, ...] = (
    "cyc.compiler",
    "cyc.codegen.llvm_gen",
    "cyc.codegen.ir_factory",
    "cyc.codegen.ir_backend_registry",
)
PRODUCER_IR_IMPORT_TIME_FORBIDDEN_MODULES: tuple[str, ...] = (
    "cyc.codegen.ir",
    "cyc.codegen.llvmlite_ir_provider",
    "llvmlite.ir",
)


@dataclass(frozen=True)
class BackendMigrationHit:
    path: str
    line: int
    column: int
    kind: str
    symbol: str
    scope: str
    text: str


@dataclass(frozen=True)
class ProducerIRSurfaceUse:
    path: str
    line: int
    column: int
    symbol: str
    access: str
    text: str


@dataclass(frozen=True)
class ProducerIRShimImport:
    path: str
    line: int
    column: int
    scope: str
    import_form: str
    text: str


@dataclass(frozen=True)
class SupportIRHotPathHit:
    path: str
    line: int
    column: int
    scope: str
    call: str
    text: str


@dataclass(frozen=True)
class SupportIRFileReferenceHit:
    path: str
    line: int
    column: int
    scope: str
    function: str
    literal: str
    text: str


@dataclass(frozen=True)
class SupportIRCacheAPIHit:
    path: str
    line: int
    column: int
    scope: str
    name: str
    text: str


def _rel_path(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _scope_for_path(path: str) -> str:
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


def _iter_python_files(root: Path) -> Iterable[Path]:
    for root_name in SCAN_ROOTS:
        scan_root = root / root_name
        if not scan_root.exists():
            continue
        for path in scan_root.rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            yield path


def _source_line(source_lines: list[str], node: ast.AST) -> str:
    line = getattr(node, "lineno", 0)
    if line <= 0 or line > len(source_lines):
        return ""
    return source_lines[line - 1].strip()


def _parent_map(tree: ast.AST) -> dict[ast.AST, ast.AST]:
    parents: dict[ast.AST, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent
    return parents


def _enclosing_function_name(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> str:
    current = node
    while current in parents:
        current = parents[current]
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return current.name
    return ""


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _call_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def _is_ir_factory_provider_value(node: ast.AST) -> bool:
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


def _is_file_path_call(call_name: str) -> bool:
    return call_name in {
        "open",
        "Path",
        "pathlib.Path",
        "os.path.join",
    }


def _is_support_ir_literal(value: str) -> bool:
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
        line=getattr(node, "lineno", 0),
        column=getattr(node, "col_offset", 0),
        kind=kind,
        symbol=symbol,
        scope=_scope_for_path(path),
        text=_source_line(source_lines, node),
    )


def scan_cy_lljit_backend_migration(root: Path) -> tuple[BackendMigrationHit, ...]:
    """Return source inventory for the Cy LLJIT backend migration."""

    root = root.resolve()
    hits: list[BackendMigrationHit] = []
    for path in _iter_python_files(root):
        rel = _rel_path(path, root)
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
                    scope=_scope_for_path(rel),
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
                    if (module == "llvmlite" and alias.name == "binding") or _is_llvmlite_binding_module(imported):
                        hits.append(
                            _hit(
                                path=rel,
                                node=node,
                                kind="llvmlite_binding_import",
                                symbol=imported,
                                source_lines=source_lines,
                            )
                        )
                    elif (module == "llvmlite" and alias.name == "ir") or _is_llvmlite_ir_module(imported):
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
                call_name = _call_name(node.func)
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
                compiler_tool = _compiler_tool_from_literal_command(node) if _is_process_spawn_call(call_name) else None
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
    return tuple(sorted(hits, key=lambda hit: (hit.path, hit.line, hit.column, hit.kind, hit.symbol)))


def scan_producer_ir_surface(root: Path) -> tuple[ProducerIRSurfaceUse, ...]:
    """Return the current Python codegen surface used from ``cyc.codegen.ir``.

    This is the actionable Phase 8 inventory for replacing the transitional
    Python ``llvmlite.ir`` shim with the eventual C++ LLVM IRBuilder producer.
    """

    root = root.resolve()
    uses: list[ProducerIRSurfaceUse] = []
    for path in _iter_python_files(root):
        rel = _rel_path(path, root)
        source = path.read_text(encoding="utf-8")
        source_lines = source.splitlines()
        try:
            tree = ast.parse(source, filename=str(path))
        except SyntaxError:
            continue

        module_aliases: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "cyc.codegen.ir":
                        module_aliases.add(alias.asname or alias.name.rsplit(".", 1)[-1])
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if module == "cyc.codegen":
                    for alias in node.names:
                        if alias.name == "ir":
                            module_aliases.add(alias.asname or alias.name)
                elif module == "cyc.codegen.ir":
                    for alias in node.names:
                        if alias.name == "*":
                            uses.append(
                                ProducerIRSurfaceUse(
                                    path=rel,
                                    line=getattr(node, "lineno", 0),
                                    column=getattr(node, "col_offset", 0),
                                    symbol="*",
                                    access="star_import",
                                    text=_source_line(source_lines, node),
                                )
                            )
                        else:
                            uses.append(
                                ProducerIRSurfaceUse(
                                    path=rel,
                                    line=getattr(node, "lineno", 0),
                                    column=getattr(node, "col_offset", 0),
                                    symbol=alias.name,
                                    access="direct_import",
                                    text=_source_line(source_lines, node),
                                )
                            )

        if not module_aliases:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in module_aliases:
                if node.attr.startswith("__"):
                    continue
                uses.append(
                    ProducerIRSurfaceUse(
                        path=rel,
                        line=getattr(node, "lineno", 0),
                        column=getattr(node, "col_offset", 0),
                        symbol=node.attr,
                        access=f"module_alias:{node.value.id}",
                        text=_source_line(source_lines, node),
                    )
                )
            elif (
                (
                    rel in {"cyc/codegen/ir_factory.py", "cyc/codegen/llvmlite_ir_provider.py"}
                    or rel.startswith("cyc/codegen/_ir_factory_")
                )
                and isinstance(node, ast.Attribute)
                and _is_ir_factory_provider_value(node.value)
                and node.attr in CURRENT_ALLOWED_PRODUCER_IR_SYMBOLS
            ):
                uses.append(
                    ProducerIRSurfaceUse(
                        path=rel,
                        line=getattr(node, "lineno", 0),
                        column=getattr(node, "col_offset", 0),
                        symbol=node.attr,
                        access="backend_provider",
                        text=_source_line(source_lines, node),
                    )
                )
    return tuple(sorted(uses, key=lambda use: (use.symbol, use.path, use.line, use.column, use.access)))


def scan_producer_ir_shim_imports(root: Path) -> tuple[ProducerIRShimImport, ...]:
    """Return imports of the transitional ``cyc.codegen.ir`` shim."""

    root = root.resolve()
    imports: list[ProducerIRShimImport] = []
    for path in _iter_python_files(root):
        rel = _rel_path(path, root)
        source = path.read_text(encoding="utf-8")
        source_lines = source.splitlines()
        try:
            tree = ast.parse(source, filename=str(path))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "cyc.codegen.ir":
                        imports.append(
                            ProducerIRShimImport(
                                path=rel,
                                line=getattr(node, "lineno", 0),
                                column=getattr(node, "col_offset", 0),
                                scope=_scope_for_path(rel),
                                import_form="import",
                                text=_source_line(source_lines, node),
                            )
                        )
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if module == "cyc.codegen":
                    if any(alias.name == "ir" for alias in node.names):
                        imports.append(
                            ProducerIRShimImport(
                                path=rel,
                                line=getattr(node, "lineno", 0),
                                column=getattr(node, "col_offset", 0),
                                scope=_scope_for_path(rel),
                                import_form="from_package",
                                text=_source_line(source_lines, node),
                            )
                        )
                elif module == "cyc.codegen.ir":
                    imports.append(
                        ProducerIRShimImport(
                            path=rel,
                            line=getattr(node, "lineno", 0),
                            column=getattr(node, "col_offset", 0),
                            scope=_scope_for_path(rel),
                            import_form="from_shim",
                            text=_source_line(source_lines, node),
                        )
                    )
    return tuple(sorted(imports, key=lambda item: (item.path, item.line, item.column, item.import_form)))


def scan_support_ir_hot_path(root: Path) -> tuple[SupportIRHotPathHit, ...]:
    """Return calls that would reintroduce ``support/support.ll`` into hot paths."""

    root = root.resolve()
    hits: list[SupportIRHotPathHit] = []
    for path in _iter_python_files(root):
        rel = _rel_path(path, root)
        source = path.read_text(encoding="utf-8")
        source_lines = source.splitlines()
        try:
            tree = ast.parse(source, filename=str(path))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            call_name = _call_name(node.func)
            if call_name.endswith("ensure_support_ir"):
                hits.append(
                    SupportIRHotPathHit(
                        path=rel,
                        line=getattr(node, "lineno", 0),
                        column=getattr(node, "col_offset", 0),
                        scope=_scope_for_path(rel),
                        call=call_name,
                        text=_source_line(source_lines, node),
                    )
                )
    return tuple(sorted(hits, key=lambda hit: (hit.path, hit.line, hit.column, hit.call)))


def scan_support_ir_cache_api_definitions(root: Path) -> tuple[SupportIRCacheAPIHit, ...]:
    """Return definitions of removed runtime-facing support IR cache APIs."""

    root = root.resolve()
    hits: list[SupportIRCacheAPIHit] = []
    removed_names = {"ensure_support_ir"}
    for path in _iter_python_files(root):
        rel = _rel_path(path, root)
        source = path.read_text(encoding="utf-8")
        source_lines = source.splitlines()
        try:
            tree = ast.parse(source, filename=str(path))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if node.name not in removed_names:
                continue
            hits.append(
                SupportIRCacheAPIHit(
                    path=rel,
                    line=getattr(node, "lineno", 0),
                    column=getattr(node, "col_offset", 0),
                    scope=_scope_for_path(rel),
                    name=node.name,
                    text=_source_line(source_lines, node),
                )
            )
    return tuple(sorted(hits, key=lambda hit: (hit.path, hit.line, hit.column, hit.name)))


def support_ir_cache_api_definitions_allowed(hits: Iterable[SupportIRCacheAPIHit]) -> bool:
    """Return whether removed support IR cache APIs are absent from runtime code."""

    return all(hit.scope == "tests" for hit in hits)


def support_ir_hot_path_allowed(hits: Iterable[SupportIRHotPathHit]) -> bool:
    """Return whether support IR references are restricted to tests."""

    return all(hit.scope == "tests" for hit in hits)


def scan_support_ir_file_references(root: Path) -> tuple[SupportIRFileReferenceHit, ...]:
    """Return direct runtime references to the old ``support/support.ll`` file."""

    root = root.resolve()
    hits: list[SupportIRFileReferenceHit] = []
    for path in _iter_python_files(root):
        rel = _rel_path(path, root)
        source = path.read_text(encoding="utf-8")
        source_lines = source.splitlines()
        try:
            tree = ast.parse(source, filename=str(path))
        except SyntaxError:
            continue
        parents = _parent_map(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
                continue
            if not _is_support_ir_literal(node.value):
                continue
            parent = parents.get(node)
            if not isinstance(parent, ast.Call):
                continue
            if not _is_file_path_call(_call_name(parent.func)):
                continue
            hits.append(
                SupportIRFileReferenceHit(
                    path=rel,
                    line=getattr(node, "lineno", 0),
                    column=getattr(node, "col_offset", 0),
                    scope=_scope_for_path(rel),
                    function=_enclosing_function_name(node, parents),
                    literal=node.value,
                    text=_source_line(source_lines, parent),
                )
            )
    return tuple(sorted(hits, key=lambda hit: (hit.path, hit.line, hit.column, hit.literal)))


def support_ir_file_references_allowed(hits: Iterable[SupportIRFileReferenceHit]) -> bool:
    """Return whether support.ll file references are restricted to test/audit code."""

    for hit in hits:
        if hit.scope == "tests":
            continue
        if hit.path == "tools/audit_cy_lljit_backend.py":
            continue
        return False
    return True


def producer_ir_surface_summary_dict(uses: Iterable[ProducerIRSurfaceUse], *, root: Path | None = None) -> dict[str, Any]:
    use_tuple = tuple(uses)
    by_symbol = Counter(use.symbol for use in use_tuple)
    by_access = Counter(use.access for use in use_tuple)
    group_map = producer_ir_shim_migration_groups(root) if root is not None else {}
    by_group = Counter(group_map.get(use.symbol, "<unmapped>") for use in use_tuple)
    data = {
        "total": len(use_tuple),
        "symbols": dict(sorted(by_symbol.items())),
        "by_access": dict(sorted(by_access.items())),
        "by_migration_group": dict(sorted(by_group.items())),
        "uses": [asdict(use) for use in use_tuple],
    }
    if root is not None:
        shim_exports = producer_ir_shim_exports(root)
        data["shim_exports"] = list(shim_exports)
        data["shim_factory_surface_only"] = producer_ir_shim_factory_surface_only(shim_exports)
        data["shim_migration_targets"] = producer_ir_shim_migration_targets(root)
        data["shim_migration_groups"] = group_map
        data["factory_methods"] = list(producer_ir_factory_methods(root))
        data["factory_method_migration_targets"] = producer_ir_factory_migration_targets(root)
        data["factory_method_migration_groups"] = producer_ir_factory_migration_groups(root)
        data["provider_contract_methods"] = list(producer_ir_provider_contract_methods(root))
        data["provider_contract_migration_targets"] = producer_ir_provider_migration_targets(root)
        data["provider_contract_migration_groups"] = producer_ir_provider_migration_groups(root)
    return data


def producer_ir_shim_import_summary_dict(imports: Iterable[ProducerIRShimImport]) -> dict[str, Any]:
    import_tuple = tuple(imports)
    by_scope = Counter(item.scope for item in import_tuple)
    by_path = Counter(item.path for item in import_tuple)
    by_form = Counter(item.import_form for item in import_tuple)
    return {
        "total": len(import_tuple),
        "by_scope": dict(sorted(by_scope.items())),
        "by_path": dict(sorted(by_path.items())),
        "by_form": dict(sorted(by_form.items())),
        "imports": [asdict(item) for item in import_tuple],
    }


def producer_ir_migration_plan_dict(uses: Iterable[ProducerIRSurfaceUse], *, root: Path) -> dict[str, Any]:
    """Return an actionable grouped plan for removing the producer IR shim.

    This report is intentionally migration-oriented rather than a raw audit:
    each group is ordered by a practical C++ IRBuilder migration sequence, and
    every shim symbol carries its current use count, touched files, and target
    C++ LLVM API.
    """

    use_tuple = tuple(uses)
    exports = producer_ir_shim_exports(root)
    targets = producer_ir_shim_migration_targets(root)
    groups = producer_ir_shim_migration_groups(root)
    factory_methods = producer_ir_factory_methods(root)
    factory_targets = producer_ir_factory_migration_targets(root)
    factory_groups = producer_ir_factory_migration_groups(root)
    provider_methods = producer_ir_provider_contract_methods(root)
    provider_targets = producer_ir_provider_migration_targets(root)
    provider_groups = producer_ir_provider_migration_groups(root)
    by_symbol = Counter(use.symbol for use in use_tuple)
    by_file = Counter(use.path for use in use_tuple)
    by_group = Counter(groups.get(use.symbol, "<unmapped>") for use in use_tuple)
    by_scope = Counter(_scope_for_path(use.path) for use in use_tuple)
    by_scope_group = Counter(
        (_scope_for_path(use.path), groups.get(use.symbol, "<unmapped>"))
        for use in use_tuple
    )
    files_by_group: dict[str, Counter[str]] = {}
    files_by_symbol: dict[str, Counter[str]] = {}
    scopes_by_group: dict[str, Counter[str]] = {}
    scopes_by_symbol: dict[str, Counter[str]] = {}
    for use in use_tuple:
        group = groups.get(use.symbol, "<unmapped>")
        scope = _scope_for_path(use.path)
        files_by_group.setdefault(group, Counter())[use.path] += 1
        files_by_symbol.setdefault(use.symbol, Counter())[use.path] += 1
        scopes_by_group.setdefault(group, Counter())[scope] += 1
        scopes_by_symbol.setdefault(use.symbol, Counter())[scope] += 1

    remaining_groups = sorted(group for group in by_group if group not in PRODUCER_IR_MIGRATION_GROUP_ORDER)
    group_order = [group for group in PRODUCER_IR_MIGRATION_GROUP_ORDER if group in by_group] + remaining_groups
    grouped_plan: list[dict[str, Any]] = []
    for group in group_order:
        symbols = sorted(
            (symbol for symbol, symbol_group in groups.items() if symbol_group == group),
            key=lambda symbol: (-by_symbol.get(symbol, 0), symbol),
        )
        grouped_plan.append(
            {
                "group": group,
                "uses": by_group.get(group, 0),
                "by_scope": dict(sorted(scopes_by_group.get(group, Counter()).items())),
                "files": dict(sorted(files_by_group.get(group, Counter()).items())),
                "symbols": [
                    {
                        "symbol": symbol,
                        "uses": by_symbol.get(symbol, 0),
                        "target": targets.get(symbol, ""),
                        "by_scope": dict(sorted(scopes_by_symbol.get(symbol, Counter()).items())),
                        "files": dict(sorted(files_by_symbol.get(symbol, Counter()).items())),
                    }
                    for symbol in symbols
                ],
            }
        )

    scoped_plan: list[dict[str, Any]] = []
    for scope, scope_uses in sorted(by_scope.items()):
        scope_uses_tuple = tuple(use for use in use_tuple if _scope_for_path(use.path) == scope)
        scope_files = Counter(use.path for use in scope_uses_tuple)
        scope_file_groups: dict[str, Counter[str]] = {}
        scope_file_symbols: dict[str, Counter[str]] = {}
        for use in scope_uses_tuple:
            group = groups.get(use.symbol, "<unmapped>")
            scope_file_groups.setdefault(use.path, Counter())[group] += 1
            scope_file_symbols.setdefault(use.path, Counter())[use.symbol] += 1
        file_batches = []
        for path, uses_in_file in sorted(scope_files.items(), key=lambda item: (-item[1], item[0])):
            group_counts = scope_file_groups.get(path, Counter())
            symbol_counts = scope_file_symbols.get(path, Counter())
            primary_group = ""
            if group_counts:
                primary_group = sorted(group_counts.items(), key=lambda item: (-item[1], item[0]))[0][0]
            file_batches.append(
                {
                    "path": path,
                    "uses": uses_in_file,
                    "primary_group": primary_group,
                    "by_migration_group": dict(sorted(group_counts.items())),
                    "symbols": dict(sorted(symbol_counts.items())),
                }
            )
        scoped_plan.append(
            {
                "scope": scope,
                "uses": scope_uses,
                "file_count": len(scope_files),
                "files": dict(sorted(scope_files.items())),
                "file_batches": file_batches,
                "by_migration_group": {
                    group: count
                    for (scope_name, group), count in sorted(by_scope_group.items())
                    if scope_name == scope
                },
            }
        )

    unmapped_symbols = sorted(symbol for symbol in by_symbol if symbol not in groups)
    unused_exports = sorted(symbol for symbol in exports if by_symbol.get(symbol, 0) == 0)
    return {
        "total": len(use_tuple),
        "file_count": len(by_file),
        "group_order": group_order,
        "by_scope": dict(sorted(by_scope.items())),
        "by_scope_migration_group": {
            f"{scope}:{group}": count
            for (scope, group), count in sorted(by_scope_group.items())
        },
        "by_migration_group": dict(sorted(by_group.items())),
        "groups": grouped_plan,
        "scopes": scoped_plan,
        "shim_exports": list(exports),
        "factory_methods": list(factory_methods),
        "factory_method_migration_targets": factory_targets,
        "factory_method_migration_groups": factory_groups,
        "provider_contract_methods": list(provider_methods),
        "provider_contract_migration_targets": provider_targets,
        "provider_contract_migration_groups": provider_groups,
        "unused_exports": unused_exports,
        "unmapped_symbols": unmapped_symbols,
    }


def format_producer_ir_migration_plan(plan: dict[str, Any], *, top_files: int = 10) -> str:
    """Return a concise human-readable producer IR migration plan summary."""

    lines = [
        "Producer IR shim migration plan:",
        f"Total uses: {plan.get('total', 0)}",
        f"Files: {plan.get('file_count', 0)}",
        "By scope:",
    ]
    for scope, count in dict(plan.get("by_scope") or {}).items():
        lines.append(f"  {scope}: {count}")
    lines.append("By migration group:")
    for group in plan.get("group_order") or sorted(dict(plan.get("by_migration_group") or {})):
        count = dict(plan.get("by_migration_group") or {}).get(group, 0)
        lines.append(f"  {group}: {count}")
    factory_methods = list(plan.get("factory_methods") or ())
    if factory_methods:
        lines.append(f"Factory boundary methods: {len(factory_methods)}")
        factory_groups = dict(plan.get("factory_method_migration_groups") or {})
        factory_targets = dict(plan.get("factory_method_migration_targets") or {})
        if factory_groups:
            lines.append("Factory boundary methods by migration group:")
            remaining_factory_groups = sorted(
                group
                for group in set(factory_groups.values())
                if group not in PRODUCER_IR_MIGRATION_GROUP_ORDER
            )
            for group in [*PRODUCER_IR_MIGRATION_GROUP_ORDER, *remaining_factory_groups]:
                methods = sorted(method for method in factory_methods if factory_groups.get(method) == group)
                if methods:
                    lines.append(f"  {group}: {len(methods)} ({', '.join(methods)})")
        if factory_targets:
            lines.append("Factory boundary C++ targets:")
            for method in sorted(factory_methods):
                target = factory_targets.get(method, "")
                lines.append(f"  {method}: {target}")
    provider_methods = list(plan.get("provider_contract_methods") or ())
    if provider_methods:
        lines.append(f"Provider contract methods: {len(provider_methods)}")
        provider_groups = dict(plan.get("provider_contract_migration_groups") or {})
        provider_targets = dict(plan.get("provider_contract_migration_targets") or {})
        if provider_groups:
            lines.append("Provider contract methods by migration group:")
            remaining_provider_groups = sorted(
                group
                for group in set(provider_groups.values())
                if group not in PRODUCER_IR_MIGRATION_GROUP_ORDER
            )
            for group in [*PRODUCER_IR_MIGRATION_GROUP_ORDER, *remaining_provider_groups]:
                methods = sorted(method for method in provider_methods if provider_groups.get(method) == group)
                if methods:
                    lines.append(f"  {group}: {len(methods)} ({', '.join(methods)})")
        if provider_targets:
            lines.append("Provider contract C++ targets:")
            for method in sorted(provider_methods):
                target = provider_targets.get(method, "")
                lines.append(f"  {method}: {target}")

    scopes = {
        scope_plan.get("scope"): scope_plan
        for scope_plan in plan.get("scopes", ())
        if isinstance(scope_plan, dict)
    }
    production = scopes.get("producer_codegen")
    if production:
        lines.append("Top producer codegen files:")
        for batch in list(production.get("file_batches") or ())[:max(top_files, 0)]:
            path = batch.get("path", "")
            uses = batch.get("uses", 0)
            primary_group = batch.get("primary_group", "")
            lines.append(f"  {path}: {uses} uses, primary_group={primary_group}")
    return "\n".join(lines)


def support_ir_hot_path_summary_dict(hits: Iterable[SupportIRHotPathHit]) -> dict[str, Any]:
    hit_tuple = tuple(hits)
    by_scope = Counter(hit.scope for hit in hit_tuple)
    return {
        "total": len(hit_tuple),
        "by_scope": dict(sorted(by_scope.items())),
        "hits": [asdict(hit) for hit in hit_tuple],
    }


def support_ir_file_reference_summary_dict(hits: Iterable[SupportIRFileReferenceHit]) -> dict[str, Any]:
    hit_tuple = tuple(hits)
    by_scope = Counter(hit.scope for hit in hit_tuple)
    return {
        "total": len(hit_tuple),
        "by_scope": dict(sorted(by_scope.items())),
        "hits": [asdict(hit) for hit in hit_tuple],
    }


def support_ir_cache_api_summary_dict(hits: Iterable[SupportIRCacheAPIHit]) -> dict[str, Any]:
    hit_tuple = tuple(hits)
    by_scope = Counter(hit.scope for hit in hit_tuple)
    by_name = Counter(hit.name for hit in hit_tuple)
    return {
        "total": len(hit_tuple),
        "by_scope": dict(sorted(by_scope.items())),
        "by_name": dict(sorted(by_name.items())),
        "hits": [asdict(hit) for hit in hit_tuple],
    }


def producer_ir_shim_exports(root: Path) -> tuple[str, ...]:
    """Return legacy IR facade exports from the source-only migration manifest."""

    return _module_string_sequence(
        root,
        "cyc/codegen/ir_migration_manifest.py",
        "IR_BUILDER_LEGACY_EXPORTS",
    )


def producer_ir_factory_methods(root: Path) -> tuple[str, ...]:
    """Return transitional factory method names on grouped IR factory mixins."""

    codegen_root = root.resolve() / "cyc" / "codegen"
    factory_path = codegen_root / "ir_factory.py"
    if not factory_path.exists():
        return ()
    methods: set[str] = set()
    factory_paths = (factory_path, *sorted(codegen_root.glob("_ir_factory_*.py")))
    for path in factory_paths:
        source = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=str(path))
        except SyntaxError:
            return ()
        for node in tree.body:
            if not isinstance(node, ast.ClassDef) or node.name not in PRODUCER_IR_FACTORY_CLASS_NAMES:
                continue
            methods.update(
                item.name
                for item in node.body
                if isinstance(item, ast.FunctionDef) and item.name.startswith("_")
            )
    return tuple(sorted(methods))


def producer_ir_provider_contract_methods(root: Path) -> tuple[str, ...]:
    """Return method names required by the IR backend provider protocol."""

    provider_path = root.resolve() / "cyc" / "codegen" / "ir_backend_provider.py"
    if not provider_path.exists():
        return ()
    source = provider_path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source, filename=str(provider_path))
    except SyntaxError:
        return ()
    classes = {
        node.name: node
        for node in tree.body
        if isinstance(node, ast.ClassDef)
    }

    def base_class_names(node: ast.ClassDef) -> tuple[str, ...]:
        names: list[str] = []
        for base in node.bases:
            if isinstance(base, ast.Name):
                names.append(base.id)
            elif isinstance(base, ast.Attribute):
                names.append(base.attr)
        return tuple(names)

    def collect_methods(class_name: str, visiting: set[str] | None = None) -> set[str]:
        visiting = visiting or set()
        if class_name in visiting:
            return set()
        visiting.add(class_name)
        node = classes.get(class_name)
        if node is None:
            return set()
        methods = {
            item.name
            for item in node.body
            if isinstance(item, ast.FunctionDef) and not item.name.startswith("_")
        }
        for base_name in base_class_names(node):
            methods.update(collect_methods(base_name, visiting))
        return methods

    methods = collect_methods(PRODUCER_IR_PROVIDER_PROTOCOL_CLASS_NAME)
    return tuple(sorted(methods))


def producer_ir_shim_migration_targets(root: Path) -> dict[str, str]:
    """Return C++ LLVM API migration notes for the producer IR shim exports."""

    return _module_string_mapping(
        root,
        "cyc/codegen/ir_migration_manifest.py",
        "IR_BUILDER_MIGRATION_TARGETS",
    )


def producer_ir_shim_migration_groups(root: Path) -> dict[str, str]:
    """Return migration grouping for each producer IR shim export."""

    return _module_string_mapping(
        root,
        "cyc/codegen/ir_migration_manifest.py",
        "IR_BUILDER_MIGRATION_GROUPS",
    )


def producer_ir_factory_migration_targets(root: Path) -> dict[str, str]:
    """Return C++ LLVM API migration notes for transitional factory methods."""

    return _module_string_mapping(
        root,
        "cyc/codegen/ir_factory.py",
        "IR_FACTORY_METHOD_MIGRATION_TARGETS",
    )


def producer_ir_factory_migration_groups(root: Path) -> dict[str, str]:
    """Return migration grouping for each transitional factory method."""

    return _module_string_mapping(
        root,
        "cyc/codegen/ir_factory.py",
        "IR_FACTORY_METHOD_MIGRATION_GROUPS",
    )


def producer_ir_provider_migration_targets(root: Path) -> dict[str, str]:
    """Return C++ LLVM API migration notes for the provider contract."""

    return _module_string_mapping(
        root,
        "cyc/codegen/ir_backend_provider.py",
        "IR_BACKEND_PROVIDER_MIGRATION_TARGETS",
    )


def producer_ir_provider_migration_groups(root: Path) -> dict[str, str]:
    """Return migration grouping for each provider contract method."""

    return _module_string_mapping(
        root,
        "cyc/codegen/ir_backend_provider.py",
        "IR_BACKEND_PROVIDER_MIGRATION_GROUPS",
    )


def _module_string_mapping(root: Path, relative_path: str, assignment_name: str) -> dict[str, str]:
    module_path = root.resolve() / relative_path
    if not module_path.exists():
        return {}
    source = module_path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source, filename=str(module_path))
    except SyntaxError:
        return {}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(target, ast.Name) and target.id == assignment_name for target in node.targets):
            continue
        dict_node = _mapping_proxy_dict_arg(node.value)
        if dict_node is None:
            return {}
        values: dict[str, str] = {}
        for key, value in zip(dict_node.keys, dict_node.values):
            if not isinstance(key, ast.Constant) or not isinstance(key.value, str):
                return {}
            if not isinstance(value, ast.Constant) or not isinstance(value.value, str):
                return {}
            values[key.value] = value.value
        return dict(sorted(values.items()))
    return {}


def _module_string_sequence(root: Path, relative_path: str, assignment_name: str) -> tuple[str, ...]:
    module_path = root.resolve() / relative_path
    if not module_path.exists():
        return ()
    source = module_path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source, filename=str(module_path))
    except SyntaxError:
        return ()
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(target, ast.Name) and target.id == assignment_name for target in node.targets):
            continue
        if not isinstance(node.value, (ast.List, ast.Tuple)):
            return ()
        values: list[str] = []
        for element in node.value.elts:
            if not isinstance(element, ast.Constant) or not isinstance(element.value, str):
                return ()
            values.append(element.value)
        return tuple(sorted(values))
    return ()


def _mapping_proxy_dict_arg(node: ast.AST) -> ast.Dict | None:
    if isinstance(node, ast.Dict):
        return node
    if isinstance(node, ast.Call):
        if _call_name(node.func) not in {"MappingProxyType", "types.MappingProxyType"}:
            return None
        if len(node.args) != 1 or not isinstance(node.args[0], ast.Dict):
            return None
        return node.args[0]
    return None


def producer_ir_shim_migration_targets_allowed(exports: Iterable[str], targets: dict[str, str]) -> bool:
    """Return whether every exported shim symbol has an explicit C++ migration target."""

    export_set = frozenset(exports)
    return frozenset(targets) == export_set and all(target.strip() for target in targets.values())


def producer_ir_shim_migration_groups_allowed(exports: Iterable[str], groups: dict[str, str]) -> bool:
    """Return whether every exported shim symbol has an allowed migration group."""

    export_set = frozenset(exports)
    return (
        frozenset(groups) == export_set
        and all(group in CURRENT_ALLOWED_PRODUCER_IR_GROUPS for group in groups.values())
    )


def producer_ir_factory_migration_targets_allowed(methods: Iterable[str], targets: dict[str, str]) -> bool:
    """Return whether every transitional factory method has a C++ migration target."""

    method_set = frozenset(methods)
    return frozenset(targets) == method_set and all(target.strip() for target in targets.values())


def producer_ir_factory_migration_groups_allowed(methods: Iterable[str], groups: dict[str, str]) -> bool:
    """Return whether every transitional factory method has an allowed migration group."""

    method_set = frozenset(methods)
    return (
        frozenset(groups) == method_set
        and all(group in CURRENT_ALLOWED_PRODUCER_IR_GROUPS for group in groups.values())
    )


def producer_ir_provider_migration_targets_allowed(methods: Iterable[str], targets: dict[str, str]) -> bool:
    """Return whether every provider contract method has a C++ migration target."""

    method_set = frozenset(methods)
    return frozenset(targets) == method_set and all(target.strip() for target in targets.values())


def producer_ir_provider_migration_groups_allowed(methods: Iterable[str], groups: dict[str, str]) -> bool:
    """Return whether every provider contract method has an allowed migration group."""

    method_set = frozenset(methods)
    return (
        frozenset(groups) == method_set
        and all(group in CURRENT_ALLOWED_PRODUCER_IR_GROUPS for group in groups.values())
    )


def producer_ir_shim_exports_allowed(exports: Iterable[str]) -> bool:
    """Return whether the producer shim exports exactly the approved IR surface."""

    return frozenset(exports) == CURRENT_ALLOWED_PRODUCER_IR_SYMBOLS


def producer_ir_shim_factory_surface_only(exports: Iterable[str]) -> bool:
    """Return whether the public shim surface contains only Cy-owned factories."""

    return all(symbol.startswith("create_") for symbol in exports)


def producer_ir_surface_allowed(uses: Iterable[ProducerIRSurfaceUse]) -> bool:
    """Return whether the current producer shim surface is still explicit."""

    for use in uses:
        if use.access == "star_import":
            return False
        if use.symbol not in CURRENT_ALLOWED_PRODUCER_IR_SYMBOLS:
            return False
        if use.path.startswith("cyc/codegen/") and use.symbol not in CURRENT_ALLOWED_PRODUCER_CODEGEN_IR_SYMBOLS:
            return False
    return True


def producer_ir_shim_import_boundary_allowed(imports: Iterable[ProducerIRShimImport]) -> bool:
    """Return whether any remaining shim imports are explicitly allowlisted."""

    for item in imports:
        if item.path in CURRENT_ALLOWED_PRODUCER_CODEGEN_IR_IMPORTS:
            continue
        return False
    return True


def producer_ir_import_time_isolation_dict(root: Path) -> dict[str, Any]:
    """Return whether key codegen/compiler imports avoid loading the llvmlite shim.

    This checks import-time behavior in fresh Python subprocesses. It proves the
    current provider boundary can be imported without pulling in
    ``cyc.codegen.ir`` / ``llvmlite.ir`` as a side effect, which is important for
    the future C++ producer backend.
    """

    root = root.resolve()
    targets: list[dict[str, Any]] = []
    for target in PRODUCER_IR_IMPORT_TIME_TARGETS:
        script = (
            "import importlib, json, sys\n"
            "target = sys.argv[1]\n"
            "forbidden = tuple(sys.argv[2:])\n"
            "error = None\n"
            "try:\n"
            "    importlib.import_module(target)\n"
            "except Exception as exc:\n"
            "    error = f'{type(exc).__name__}: {exc}'\n"
            "loaded = sorted(name for name in forbidden if name in sys.modules)\n"
            "print(json.dumps({\n"
            "    'module': target,\n"
            "    'imported': error is None,\n"
            "    'error': error,\n"
            "    'loaded_forbidden_modules': loaded,\n"
            "    'clean': error is None and not loaded,\n"
            "}, sort_keys=True))\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", script, target, *PRODUCER_IR_IMPORT_TIME_FORBIDDEN_MODULES],
            cwd=str(root),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        target_report: dict[str, Any]
        try:
            target_report = json.loads(result.stdout)
        except json.JSONDecodeError:
            target_report = {
                "module": target,
                "imported": False,
                "error": "invalid subprocess JSON output",
                "loaded_forbidden_modules": [],
                "clean": False,
            }
        target_report["returncode"] = result.returncode
        target_report["stderr"] = result.stderr.strip()
        if result.returncode != 0:
            target_report["clean"] = False
            if not target_report.get("error"):
                target_report["error"] = f"subprocess exited with {result.returncode}"
        targets.append(target_report)

    leaked_modules = sorted(
        {
            module
            for target_report in targets
            for module in target_report.get("loaded_forbidden_modules", ())
        }
    )
    failed_imports = [
        target_report["module"]
        for target_report in targets
        if not target_report.get("imported")
    ]
    clean = all(bool(target_report.get("clean")) for target_report in targets)
    return {
        "clean": clean,
        "targets": targets,
        "forbidden_modules": list(PRODUCER_IR_IMPORT_TIME_FORBIDDEN_MODULES),
        "leaked_modules": leaked_modules,
        "failed_imports": failed_imports,
    }


def migration_summary_dict(hits: Iterable[BackendMigrationHit]) -> dict[str, Any]:
    hit_tuple = tuple(hits)
    by_kind = Counter(hit.kind for hit in hit_tuple)
    by_scope = Counter(hit.scope for hit in hit_tuple)
    by_scope_kind = Counter((hit.scope, hit.kind) for hit in hit_tuple)
    return {
        "total": len(hit_tuple),
        "by_kind": dict(sorted(by_kind.items())),
        "by_scope": dict(sorted(by_scope.items())),
        "by_scope_kind": {
            f"{scope}:{kind}": count
            for (scope, kind), count in sorted(by_scope_kind.items())
        },
        "hits": [asdict(hit) for hit in hit_tuple],
    }


def current_allowed_inventory(hits: Iterable[BackendMigrationHit]) -> bool:
    """Return whether hits match the current transitional migration inventory."""

    return tuple((hit.path, hit.kind, hit.symbol, hit.scope) for hit in hits) == CURRENT_ALLOWED_HITS


def external_build_tool_hits(hits: Iterable[BackendMigrationHit]) -> tuple[BackendMigrationHit, ...]:
    """Return external compiler/linker/archive subprocess hits."""

    return tuple(hit for hit in hits if hit.kind == "compiler_subprocess")


def external_build_tools_allowed(hits: Iterable[BackendMigrationHit]) -> bool:
    """Return whether no external build-tool subprocess use remains."""

    return not external_build_tool_hits(hits)


def external_build_tool_summary_dict(hits: Iterable[BackendMigrationHit]) -> dict[str, Any]:
    hit_tuple = external_build_tool_hits(hits)
    by_symbol = Counter(hit.symbol for hit in hit_tuple)
    by_scope = Counter(hit.scope for hit in hit_tuple)
    return {
        "total": len(hit_tuple),
        "by_symbol": dict(sorted(by_symbol.items())),
        "by_scope": dict(sorted(by_scope.items())),
        "hits": [asdict(hit) for hit in hit_tuple],
    }


def format_migration_summary(hits: Iterable[BackendMigrationHit]) -> str:
    data = migration_summary_dict(hits)
    lines = [
        "Cy LLJIT backend migration source audit:",
        f"Total: {data['total']}",
        "By kind:",
    ]
    for kind, count in data["by_kind"].items():
        lines.append(f"  {kind}: {count}")
    lines.append("By scope:")
    for scope, count in data["by_scope"].items():
        lines.append(f"  {scope}: {count}")
    return "\n".join(lines)


def cy_lljit_migration_status_dict(root: Path) -> dict[str, Any]:
    """Return a machine-readable completion status for the Cy LLJIT migration.

    The source audit answers "what legacy surface is still present"; the
    runtime/build probes answer "which native backend capabilities are actually
    available in this checkout". Keeping both views together avoids treating a
    clean grep-style inventory as proof that the full migration is complete.
    """

    root = root.resolve()
    root_str = str(root)
    if root_str not in sys.path:
        sys.path.insert(0, root_str)
    hits = scan_cy_lljit_backend_migration(root)
    producer_ir_uses = scan_producer_ir_surface(root)
    producer_ir_imports = scan_producer_ir_shim_imports(root)
    producer_ir_exports = producer_ir_shim_exports(root)
    producer_ir_factory_surface_only = producer_ir_shim_factory_surface_only(producer_ir_exports)
    producer_ir_targets = producer_ir_shim_migration_targets(root)
    producer_ir_groups = producer_ir_shim_migration_groups(root)
    factory_methods = producer_ir_factory_methods(root)
    factory_targets = producer_ir_factory_migration_targets(root)
    factory_groups = producer_ir_factory_migration_groups(root)
    provider_methods = producer_ir_provider_contract_methods(root)
    provider_targets = producer_ir_provider_migration_targets(root)
    provider_groups = producer_ir_provider_migration_groups(root)
    producer_ir_plan = producer_ir_migration_plan_dict(producer_ir_uses, root=root)
    producer_ir_import_time_isolation = producer_ir_import_time_isolation_dict(root)
    support_ir_hot_path_hits = scan_support_ir_hot_path(root)
    support_ir_file_reference_hits = scan_support_ir_file_references(root)
    support_ir_cache_api_hits = scan_support_ir_cache_api_definitions(root)

    producer_backend = _producer_backend_capability_dict()
    runtime_backend = _runtime_backend_capability_dict()
    executable_linker = _build_linker_capability_dict("executable")
    shared_library_linker = _build_linker_capability_dict("shared-library")

    source_inventory_current = current_allowed_inventory(hits) or not hits
    external_build_tools_clean = external_build_tools_allowed(hits)
    producer_ir_surface_current = _producer_ir_surface_current_or_complete(
        producer_ir_uses,
        producer_ir_exports,
        producer_ir_targets,
        producer_ir_groups,
        factory_methods,
        factory_targets,
        factory_groups,
        provider_methods,
        provider_targets,
        provider_groups,
        producer_ir_imports,
    )
    producer_ir_import_time_isolated = bool(producer_ir_import_time_isolation.get("clean"))
    support_ir_hot_path_clean = support_ir_hot_path_allowed(support_ir_hot_path_hits)
    support_ir_file_references_clean = support_ir_file_references_allowed(support_ir_file_reference_hits)
    support_ir_cache_api_clean = support_ir_cache_api_definitions_allowed(support_ir_cache_api_hits)
    support_ir_clean = (
        support_ir_hot_path_clean
        and support_ir_file_references_clean
        and support_ir_cache_api_clean
    )

    producer_ir_remaining = any(
        hit.scope == "producer_codegen" and hit.kind == "llvmlite_ir_import"
        for hit in hits
    )
    runtime_backend_ready = bool(runtime_backend.get("available"))
    eh_available = runtime_backend.get("eh_supported") is True
    executable_linker_available = bool(executable_linker.get("available"))
    shared_library_linker_available = bool(shared_library_linker.get("available"))

    remaining_major_gaps: list[str] = []
    if not source_inventory_current:
        remaining_major_gaps.append("source_audit_unexpected_inventory")
    if not external_build_tools_clean:
        remaining_major_gaps.append("external_build_tool_subprocess")
    if producer_ir_remaining:
        remaining_major_gaps.append("producer_codegen_llvmlite_ir_shim")
    if not producer_ir_surface_current:
        remaining_major_gaps.append("producer_ir_surface_unbounded")
    if not producer_ir_import_time_isolated:
        remaining_major_gaps.append("producer_ir_import_time_leak")
    if not support_ir_clean:
        remaining_major_gaps.append("support_ir_hot_path_or_cache")
    if not runtime_backend_ready:
        remaining_major_gaps.append("lljit_runtime_backend")
    elif not eh_available:
        remaining_major_gaps.append("cy_runtime_eh")
    if not executable_linker_available:
        remaining_major_gaps.append("in_process_executable_linker")
    if not shared_library_linker_available:
        remaining_major_gaps.append("in_process_shared_library_linker")

    blocked_by_lld = _capability_missing_lld(executable_linker) or _capability_missing_lld(shared_library_linker)
    blocker_details = _migration_blocker_details(
        remaining_major_gaps,
        producer_backend=producer_backend,
        runtime_backend=runtime_backend,
        executable_linker=executable_linker,
        shared_library_linker=shared_library_linker,
        producer_ir_remaining=producer_ir_remaining,
        producer_ir_exports=producer_ir_exports,
        producer_ir_factory_surface_only=producer_ir_factory_surface_only,
        producer_ir_targets=producer_ir_targets,
        producer_ir_groups=producer_ir_groups,
        producer_ir_factory_methods=factory_methods,
        producer_ir_factory_targets=factory_targets,
        producer_ir_factory_groups=factory_groups,
        producer_ir_provider_methods=provider_methods,
        producer_ir_provider_targets=provider_targets,
        producer_ir_provider_groups=provider_groups,
        producer_ir_plan=producer_ir_plan,
        producer_ir_import_time_isolation=producer_ir_import_time_isolation,
    )
    progress = _migration_progress_dict(
        source_inventory_current=source_inventory_current,
        external_build_tools_clean=external_build_tools_clean,
        runtime_backend_ready=runtime_backend_ready,
        eh_available=eh_available,
        support_ir_clean=support_ir_clean,
        producer_ir_surface_current=producer_ir_surface_current,
        producer_ir_import_time_isolated=producer_ir_import_time_isolated,
        producer_ir_remaining=producer_ir_remaining,
        executable_linker_available=executable_linker_available,
        shared_library_linker_available=shared_library_linker_available,
    )

    return {
        "source_audit": migration_summary_dict(hits),
        "external_build_tools": external_build_tool_summary_dict(hits),
        "producer_ir_surface": producer_ir_surface_summary_dict(producer_ir_uses, root=root),
        "producer_ir_shim_imports": producer_ir_shim_import_summary_dict(producer_ir_imports),
        "producer_ir_import_time_isolation": producer_ir_import_time_isolation,
        "support_ir_hot_path": support_ir_hot_path_summary_dict(support_ir_hot_path_hits),
        "support_ir_file_references": support_ir_file_reference_summary_dict(support_ir_file_reference_hits),
        "support_ir_cache_api": support_ir_cache_api_summary_dict(support_ir_cache_api_hits),
        "capabilities": {
            "producer_backend": producer_backend,
            "runtime_backend": runtime_backend,
            "build_executable_linker": executable_linker,
            "build_shared_library_linker": shared_library_linker,
        },
        "gates": {
            "source_inventory_current": source_inventory_current,
            "external_build_tools_clean": external_build_tools_clean,
            "producer_ir_surface_current": producer_ir_surface_current,
            "producer_ir_factory_surface_only": producer_ir_factory_surface_only,
            "producer_ir_import_time_isolated": producer_ir_import_time_isolated,
            "support_ir_hot_path_clean": support_ir_hot_path_clean,
            "support_ir_file_references_clean": support_ir_file_references_clean,
            "support_ir_cache_api_clean": support_ir_cache_api_clean,
            "support_ir_clean": support_ir_clean,
            "runtime_backend_ready": runtime_backend_ready,
            "eh_available": eh_available,
            "executable_linker_available": executable_linker_available,
            "shared_library_linker_available": shared_library_linker_available,
            "blocked_by_lld": blocked_by_lld,
        },
        "completion": {
            "complete": not remaining_major_gaps,
            "progress": progress,
            "remaining_major_gaps": remaining_major_gaps,
            "blockers": blocker_details,
        },
    }


def _migration_progress_dict(
    *,
    source_inventory_current: bool,
    external_build_tools_clean: bool,
    runtime_backend_ready: bool,
    eh_available: bool,
    support_ir_clean: bool,
    producer_ir_surface_current: bool,
    producer_ir_import_time_isolated: bool,
    producer_ir_remaining: bool,
    executable_linker_available: bool,
    shared_library_linker_available: bool,
) -> dict[str, Any]:
    """Return a stable progress breakdown for user-facing status output.

    This is intentionally gate-based rather than an estimate. It answers how
    many current completion gates are proven by the status audit; it does not
    redefine the actual completion condition.
    """

    items: dict[str, dict[str, Any]] = {
        "source_inventory_current": {
            "complete": source_inventory_current,
            "description": "source audit matches the current transitional inventory",
        },
        "external_build_tools_clean": {
            "complete": external_build_tools_clean,
            "description": "no compiler/linker/archive subprocess remains in the audited backend path",
        },
        "runtime_backend_ready": {
            "complete": runtime_backend_ready,
            "description": "Cy LLJIT runtime backend can be loaded",
        },
        "eh_available": {
            "complete": eh_available,
            "description": "Cy zero-cost EH support is validated by the LLJIT backend probe",
        },
        "support_ir_clean": {
            "complete": support_ir_clean,
            "description": "support runtime no longer depends on support.ll hot-path/cache/file references",
        },
        "producer_ir_surface_current": {
            "complete": producer_ir_surface_current,
            "description": "remaining Python producer IR surface is isolated and mapped to C++ targets",
        },
        "producer_ir_import_time_isolated": {
            "complete": producer_ir_import_time_isolated,
            "description": "compiler/codegen imports do not load the transitional llvmlite.ir shim",
        },
        "producer_codegen_replaced": {
            "complete": not producer_ir_remaining,
            "description": "producer codegen no longer depends on the transitional llvmlite.ir shim",
        },
        "in_process_executable_linker": {
            "complete": executable_linker_available,
            "description": "cy build executable output has an in-process linker",
        },
        "in_process_shared_library_linker": {
            "complete": shared_library_linker_available,
            "description": "cy build shared-library output has an in-process linker",
        },
    }
    completed = sum(1 for item in items.values() if item["complete"])
    total = len(items)
    percent = round((completed / total) * 100.0, 1) if total else 100.0
    return {
        "completed": completed,
        "total": total,
        "percent": percent,
        "items": items,
    }


def _runtime_backend_capability_dict() -> dict[str, Any]:
    try:
        from cyc.jit_backend import check_lljit_backend_capabilities

        report = check_lljit_backend_capabilities(require_eh=True)
        return _selected_attrs_dict(
            report,
            (
                "available",
                "runtime_symbols",
                "runtime_metadata",
                "eh_supported",
                "eh_runtime_symbols",
                "cy_runtime_eh",
                "missing",
                "message",
            ),
        )
    except Exception as exc:
        return {
            "available": False,
            "runtime_symbols": False,
            "runtime_metadata": False,
            "eh_supported": None,
            "eh_runtime_symbols": None,
            "cy_runtime_eh": None,
            "missing": ("cyc.jit_backend",),
            "message": f"{type(exc).__name__}: {exc}",
        }


def _build_linker_capability_dict(artifact_kind: str) -> dict[str, Any]:
    try:
        from cyc.build_backend import (
            check_in_process_linker_capabilities,
            check_in_process_shared_library_linker_capabilities,
            planned_executable_linker_args_in_process,
            planned_shared_library_linker_args_in_process,
        )

        if artifact_kind == "shared-library":
            report = check_in_process_shared_library_linker_capabilities()
            planned_fn = planned_shared_library_linker_args_in_process
            planned_args = planned_fn("main.o", "libmain.dylib")
        else:
            report = check_in_process_linker_capabilities()
            planned_fn = planned_executable_linker_args_in_process
            planned_args = planned_fn("main.o", "program")
        data = _selected_attrs_dict(
            report,
            (
                "available",
                "backend",
                "missing",
                "message",
                "artifact_kind",
                "strict_no_external_linker",
                "details",
                "diagnostic_hint",
            ),
        )
        data["planned_args"] = list(planned_args)
        return data
    except Exception as exc:
        data = {
            "available": False,
            "backend": "lljit",
            "missing": ("cyc.build_backend",),
            "message": f"{type(exc).__name__}: {exc}",
            "artifact_kind": artifact_kind,
            "strict_no_external_linker": True,
            "details": {},
            "diagnostic_hint": "",
        }
        try:
            from cyc.build_backend import (
                check_in_process_linker_capabilities,
                check_in_process_shared_library_linker_capabilities,
            )

            report = (
                check_in_process_shared_library_linker_capabilities()
                if artifact_kind == "shared-library"
                else check_in_process_linker_capabilities()
            )
            data.update(_selected_attrs_dict(
                report,
                (
                    "available",
                    "backend",
                    "missing",
                    "message",
                    "artifact_kind",
                    "strict_no_external_linker",
                    "details",
                    "diagnostic_hint",
                ),
            ))
        except Exception:
            pass
        data["planned_args_error"] = f"{type(exc).__name__}: {exc}"
        return data


def _producer_backend_capability_dict() -> dict[str, Any]:
    try:
        from cyc.codegen.ir_backend_registry import ir_backend_provider_capabilities

        return dict(ir_backend_provider_capabilities())
    except Exception as exc:
        return {
            "available": False,
            "backend": None,
            "cache_key": None,
            "native_replacement": False,
            "missing": ["producer_backend_capability_api"],
            "message": f"{type(exc).__name__}: {exc}",
            "env_var": "CY_LLJIT_PRODUCER_BACKEND",
        }


def _selected_attrs_dict(obj: object, attrs: tuple[str, ...]) -> dict[str, Any]:
    data: dict[str, Any] = {}
    for attr in attrs:
        value = getattr(obj, attr)
        if isinstance(value, tuple):
            data[attr] = list(value)
        elif isinstance(value, frozenset):
            data[attr] = sorted(value)
        elif isinstance(value, dict):
            data[attr] = dict(value)
        else:
            data[attr] = value
    return data


def _capability_missing_lld(report: dict[str, Any]) -> bool:
    missing = set(report.get("missing") or ())
    details = dict(report.get("details") or {})
    return (
        "in_process_lld" in missing
        or details.get("lld_config_found") is False
        or details.get("lld_headers_found") is False
        or details.get("lld_link_libraries_found") is False
    )


def _producer_ir_surface_current_or_complete(
    uses: tuple[ProducerIRSurfaceUse, ...],
    exports: tuple[str, ...],
    targets: dict[str, str],
    groups: dict[str, str],
    factory_methods: tuple[str, ...],
    factory_targets: dict[str, str],
    factory_groups: dict[str, str],
    provider_methods: tuple[str, ...],
    provider_targets: dict[str, str],
    provider_groups: dict[str, str],
    shim_imports: tuple[ProducerIRShimImport, ...],
) -> bool:
    """Return whether producer IR is either controlled transitionally or gone."""

    if (
        not uses
        and not exports
        and not targets
        and not groups
        and not factory_methods
        and not factory_targets
        and not factory_groups
        and not provider_methods
        and not provider_targets
        and not provider_groups
        and not shim_imports
    ):
        return True
    return (
        producer_ir_surface_allowed(uses)
        and producer_ir_shim_import_boundary_allowed(shim_imports)
        and producer_ir_shim_exports_allowed(exports)
        and producer_ir_shim_migration_targets_allowed(exports, targets)
        and producer_ir_shim_migration_groups_allowed(exports, groups)
        and producer_ir_factory_migration_targets_allowed(factory_methods, factory_targets)
        and producer_ir_factory_migration_groups_allowed(factory_methods, factory_groups)
        and producer_ir_provider_migration_targets_allowed(provider_methods, provider_targets)
        and producer_ir_provider_migration_groups_allowed(provider_methods, provider_groups)
    )


def _migration_blocker_details(
    gaps: list[str],
    *,
    producer_backend: dict[str, Any],
    runtime_backend: dict[str, Any],
    executable_linker: dict[str, Any],
    shared_library_linker: dict[str, Any],
    producer_ir_remaining: bool,
    producer_ir_exports: tuple[str, ...],
    producer_ir_factory_surface_only: bool,
    producer_ir_targets: dict[str, str],
    producer_ir_groups: dict[str, str],
    producer_ir_factory_methods: tuple[str, ...],
    producer_ir_factory_targets: dict[str, str],
    producer_ir_factory_groups: dict[str, str],
    producer_ir_provider_methods: tuple[str, ...],
    producer_ir_provider_targets: dict[str, str],
    producer_ir_provider_groups: dict[str, str],
    producer_ir_plan: dict[str, Any],
    producer_ir_import_time_isolation: dict[str, Any],
) -> list[dict[str, Any]]:
    """Return machine-readable details for the remaining migration gaps."""

    blockers: list[dict[str, Any]] = []
    for gap in gaps:
        if gap == "producer_codegen_llvmlite_ir_shim" and producer_ir_remaining:
            producer_summary = _producer_ir_blocker_summary(producer_ir_plan)
            blockers.append(
                {
                    "gap": gap,
                    "kind": "producer_codegen",
                    "message": "cyc.codegen.llvmlite_ir_provider is still backed by llvmlite.ir",
                    "shim_exports": list(producer_ir_exports),
                    "shim_factory_surface_only": producer_ir_factory_surface_only,
                    "migration_targets": dict(producer_ir_targets),
                    "migration_groups": dict(producer_ir_groups),
                    "factory_methods": list(producer_ir_factory_methods),
                    "factory_method_migration_targets": dict(producer_ir_factory_targets),
                    "factory_method_migration_groups": dict(producer_ir_factory_groups),
                    "provider_contract_methods": list(producer_ir_provider_methods),
                    "provider_contract_migration_targets": dict(producer_ir_provider_targets),
                    "provider_contract_migration_groups": dict(producer_ir_provider_groups),
                    "migration_plan": producer_summary,
                    "producer_backend": dict(producer_backend),
                }
            )
        elif gap == "lljit_runtime_backend":
            blockers.append(
                {
                    "gap": gap,
                    "kind": "runtime_backend",
                    "message": runtime_backend.get("message", "LLJIT runtime backend is unavailable"),
                    "missing": list(runtime_backend.get("missing") or ()),
                }
            )
        elif gap == "cy_runtime_eh":
            blockers.append(
                {
                    "gap": gap,
                    "kind": "runtime_backend",
                    "message": runtime_backend.get("message", "Cy EH support is not validated"),
                    "missing": list(runtime_backend.get("missing") or ()),
                    "eh_runtime_symbols": runtime_backend.get("eh_runtime_symbols"),
                    "cy_runtime_eh": runtime_backend.get("cy_runtime_eh"),
                }
            )
        elif gap == "producer_ir_import_time_leak":
            blockers.append(
                {
                    "gap": gap,
                    "kind": "producer_codegen",
                    "message": "compiler/codegen imports load the transitional llvmlite.ir shim at import time",
                    "leaked_modules": list(producer_ir_import_time_isolation.get("leaked_modules") or ()),
                    "failed_imports": list(producer_ir_import_time_isolation.get("failed_imports") or ()),
                    "targets": list(producer_ir_import_time_isolation.get("targets") or ()),
                }
            )
        elif gap == "in_process_executable_linker":
            blockers.append(_linker_blocker_detail(gap, "executable", executable_linker))
        elif gap == "in_process_shared_library_linker":
            blockers.append(_linker_blocker_detail(gap, "shared-library", shared_library_linker))
        else:
            blockers.append(
                {
                    "gap": gap,
                    "kind": "audit",
                    "message": "see migration status summary for this gate",
                }
            )
    return blockers


def _producer_ir_blocker_summary(plan: dict[str, Any]) -> dict[str, Any]:
    """Return compact producer migration details suitable for status blockers."""

    scopes = {
        scope_plan.get("scope"): scope_plan
        for scope_plan in plan.get("scopes", ())
        if isinstance(scope_plan, dict)
    }
    production = scopes.get("producer_codegen") or {}
    return {
        "total_uses": plan.get("total", 0),
        "file_count": plan.get("file_count", 0),
        "by_scope": dict(plan.get("by_scope") or {}),
        "by_migration_group": dict(plan.get("by_migration_group") or {}),
        "producer_codegen": {
            "uses": production.get("uses", 0),
            "file_count": production.get("file_count", 0),
            "by_migration_group": dict(production.get("by_migration_group") or {}),
            "top_files": list(production.get("file_batches") or ())[:5],
        },
    }


def _linker_blocker_detail(gap: str, artifact_kind: str, report: dict[str, Any]) -> dict[str, Any]:
    return {
        "gap": gap,
        "kind": "build_linker",
        "artifact_kind": artifact_kind,
        "message": report.get("message", f"in-process {artifact_kind} linking is unavailable"),
        "missing": list(report.get("missing") or ()),
        "diagnostic_hint": report.get("diagnostic_hint", ""),
        "strict_no_external_linker": bool(report.get("strict_no_external_linker", True)),
        "details": dict(report.get("details") or {}),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--summary-json", type=Path)
    parser.add_argument("--producer-ir-surface-json", type=Path)
    parser.add_argument("--producer-ir-migration-plan-json", type=Path)
    parser.add_argument("--external-build-tools-json", type=Path)
    parser.add_argument("--support-ir-hot-path-json", type=Path)
    parser.add_argument("--support-ir-file-reference-json", type=Path)
    parser.add_argument("--support-ir-cache-api-json", type=Path)
    parser.add_argument("--migration-status-json", type=Path)
    parser.add_argument("--print-migration-status", action="store_true")
    parser.add_argument("--list-hits", action="store_true")
    parser.add_argument("--list-producer-ir-surface", action="store_true")
    parser.add_argument("--print-producer-ir-migration-plan", action="store_true")
    parser.add_argument("--producer-ir-plan-top-files", type=int, default=10)
    parser.add_argument("--list-support-ir-hot-path", action="store_true")
    parser.add_argument("--list-support-ir-file-references", action="store_true")
    parser.add_argument("--list-support-ir-cache-api", action="store_true")
    parser.add_argument(
        "--enforce-producer-ir-surface",
        action="store_true",
        help="fail if producer codegen uses a non-allowlisted cyc.codegen.ir symbol or star import",
    )
    parser.add_argument(
        "--enforce-current-inventory",
        action="store_true",
        help="fail unless the only remaining hit is the transitional llvmlite.ir codegen shim",
    )
    parser.add_argument(
        "--enforce-no-external-build-tools",
        action="store_true",
        help="fail if code invokes external compiler/linker/archive subprocesses",
    )
    parser.add_argument(
        "--enforce-no-support-ir-hot-path",
        action="store_true",
        help="fail if non-test code calls ensure_support_ir and reintroduces support/support.ll",
    )
    parser.add_argument(
        "--enforce-no-support-ir-file-references",
        action="store_true",
        help="fail if runtime code directly references support/support.ll as a file path",
    )
    parser.add_argument(
        "--enforce-no-support-ir-cache-api",
        action="store_true",
        help="fail if runtime code redefines removed support IR cache APIs such as ensure_support_ir",
    )
    parser.add_argument(
        "--enforce-complete",
        action="store_true",
        help="fail unless all Cy LLJIT migration status gates prove completion",
    )
    args = parser.parse_args(argv)

    hits = scan_cy_lljit_backend_migration(args.root)
    migration_status: dict[str, Any] | None = None
    print(format_migration_summary(hits))
    if args.list_hits:
        for hit in hits:
            print(f"{hit.path}:{hit.line}:{hit.column}: {hit.scope}: {hit.kind}: {hit.symbol}: {hit.text}")
    if args.summary_json is not None:
        args.summary_json.write_text(
            json.dumps(migration_summary_dict(hits), indent=2, sort_keys=True),
            encoding="utf-8",
        )
    if args.external_build_tools_json is not None:
        args.external_build_tools_json.write_text(
            json.dumps(external_build_tool_summary_dict(hits), indent=2, sort_keys=True),
            encoding="utf-8",
        )
    if (
        args.list_producer_ir_surface
        or args.producer_ir_surface_json is not None
        or args.producer_ir_migration_plan_json is not None
        or args.print_producer_ir_migration_plan
        or args.enforce_producer_ir_surface
    ):
        producer_ir_uses = scan_producer_ir_surface(args.root)
        producer_ir_imports = scan_producer_ir_shim_imports(args.root)
        producer_ir_exports = producer_ir_shim_exports(args.root)
        producer_ir_targets = producer_ir_shim_migration_targets(args.root)
        producer_ir_groups = producer_ir_shim_migration_groups(args.root)
        factory_methods = producer_ir_factory_methods(args.root)
        factory_targets = producer_ir_factory_migration_targets(args.root)
        factory_groups = producer_ir_factory_migration_groups(args.root)
        provider_methods = producer_ir_provider_contract_methods(args.root)
        provider_targets = producer_ir_provider_migration_targets(args.root)
        provider_groups = producer_ir_provider_migration_groups(args.root)
        if args.list_producer_ir_surface:
            for use in producer_ir_uses:
                print(f"{use.path}:{use.line}:{use.column}: {use.symbol}: {use.access}: {use.text}")
        if args.producer_ir_surface_json is not None:
            data = producer_ir_surface_summary_dict(producer_ir_uses, root=args.root)
            data["shim_imports"] = producer_ir_shim_import_summary_dict(producer_ir_imports)
            data["shim_exports"] = list(producer_ir_exports)
            data["shim_migration_targets"] = producer_ir_targets
            data["shim_migration_groups"] = producer_ir_groups
            args.producer_ir_surface_json.write_text(
                json.dumps(data, indent=2, sort_keys=True),
                encoding="utf-8",
            )
        if args.producer_ir_migration_plan_json is not None:
            args.producer_ir_migration_plan_json.write_text(
                json.dumps(producer_ir_migration_plan_dict(producer_ir_uses, root=args.root), indent=2, sort_keys=True),
                encoding="utf-8",
            )
        if args.print_producer_ir_migration_plan:
            print(
                format_producer_ir_migration_plan(
                    producer_ir_migration_plan_dict(producer_ir_uses, root=args.root),
                    top_files=args.producer_ir_plan_top_files,
                )
            )
        if args.enforce_producer_ir_surface and not producer_ir_surface_allowed(producer_ir_uses):
            print("Producer IR surface check failed: unexpected cyc.codegen.ir symbol or star import.")
            return 1
        if args.enforce_producer_ir_surface and not producer_ir_shim_import_boundary_allowed(producer_ir_imports):
            print(
                "Producer IR import boundary check failed: cyc.codegen.ir has active runtime imports; "
                "use provider-backed helpers or source/audit metadata instead."
            )
            return 1
        if args.enforce_producer_ir_surface and not producer_ir_shim_exports_allowed(producer_ir_exports):
            print("Producer IR shim export check failed: cyc.codegen.ir __all__ does not match the allowlist.")
            return 1
        if args.enforce_producer_ir_surface and not producer_ir_shim_migration_targets_allowed(
            producer_ir_exports,
            producer_ir_targets,
        ):
            print("Producer IR shim migration target check failed: every exported symbol must map to a C++ LLVM API target.")
            return 1
        if args.enforce_producer_ir_surface and not producer_ir_shim_migration_groups_allowed(
            producer_ir_exports,
            producer_ir_groups,
        ):
            print("Producer IR shim migration group check failed: every exported symbol must map to an allowed migration group.")
            return 1
        if args.enforce_producer_ir_surface and not producer_ir_factory_migration_targets_allowed(
            factory_methods,
            factory_targets,
        ):
            print("Producer IR factory method target check failed: every factory helper must map to a C++ LLVM API target.")
            return 1
        if args.enforce_producer_ir_surface and not producer_ir_factory_migration_groups_allowed(
            factory_methods,
            factory_groups,
        ):
            print("Producer IR factory method group check failed: every factory helper must map to an allowed migration group.")
            return 1
        if args.enforce_producer_ir_surface and not producer_ir_provider_migration_targets_allowed(
            provider_methods,
            provider_targets,
        ):
            print("Producer IR provider contract target check failed: every provider method must map to a C++ LLVM API target.")
            return 1
        if args.enforce_producer_ir_surface and not producer_ir_provider_migration_groups_allowed(
            provider_methods,
            provider_groups,
        ):
            print("Producer IR provider contract group check failed: every provider method must map to an allowed migration group.")
            return 1
    if args.list_support_ir_hot_path or args.support_ir_hot_path_json is not None or args.enforce_no_support_ir_hot_path:
        support_ir_hits = scan_support_ir_hot_path(args.root)
        if args.list_support_ir_hot_path:
            for hit in support_ir_hits:
                print(f"{hit.path}:{hit.line}:{hit.column}: {hit.scope}: {hit.call}: {hit.text}")
        if args.support_ir_hot_path_json is not None:
            args.support_ir_hot_path_json.write_text(
                json.dumps(support_ir_hot_path_summary_dict(support_ir_hits), indent=2, sort_keys=True),
                encoding="utf-8",
            )
        if args.enforce_no_support_ir_hot_path and not support_ir_hot_path_allowed(support_ir_hits):
            print("Support IR hot-path check failed: non-test code calls ensure_support_ir().")
            return 1
    if (
        args.list_support_ir_cache_api
        or args.support_ir_cache_api_json is not None
        or args.enforce_no_support_ir_cache_api
    ):
        support_ir_api_hits = scan_support_ir_cache_api_definitions(args.root)
        if args.list_support_ir_cache_api:
            for hit in support_ir_api_hits:
                print(f"{hit.path}:{hit.line}:{hit.column}: {hit.scope}: {hit.name}: {hit.text}")
        if args.support_ir_cache_api_json is not None:
            args.support_ir_cache_api_json.write_text(
                json.dumps(support_ir_cache_api_summary_dict(support_ir_api_hits), indent=2, sort_keys=True),
                encoding="utf-8",
            )
        if args.enforce_no_support_ir_cache_api and not support_ir_cache_api_definitions_allowed(support_ir_api_hits):
            print("Support IR cache API check failed: non-test code defines removed support IR cache APIs.")
            return 1
    if (
        args.list_support_ir_file_references
        or args.support_ir_file_reference_json is not None
        or args.enforce_no_support_ir_file_references
    ):
        support_ir_file_hits = scan_support_ir_file_references(args.root)
        if args.list_support_ir_file_references:
            for hit in support_ir_file_hits:
                print(f"{hit.path}:{hit.line}:{hit.column}: {hit.scope}: {hit.function}: {hit.literal}: {hit.text}")
        if args.support_ir_file_reference_json is not None:
            args.support_ir_file_reference_json.write_text(
                json.dumps(support_ir_file_reference_summary_dict(support_ir_file_hits), indent=2, sort_keys=True),
                encoding="utf-8",
            )
        if args.enforce_no_support_ir_file_references and not support_ir_file_references_allowed(support_ir_file_hits):
            print("Support IR file-reference check failed: non-test code directly references support/support.ll.")
            return 1
    if args.print_migration_status or args.migration_status_json is not None or args.enforce_complete:
        migration_status = cy_lljit_migration_status_dict(args.root)
        if args.print_migration_status:
            print(json.dumps(migration_status, indent=2, sort_keys=True))
        if args.migration_status_json is not None:
            args.migration_status_json.write_text(
                json.dumps(migration_status, indent=2, sort_keys=True),
                encoding="utf-8",
            )
    if args.enforce_current_inventory and not current_allowed_inventory(hits):
        print("Current inventory check failed: unexpected backend migration hit set.")
        return 1
    if args.enforce_no_external_build_tools and not external_build_tools_allowed(hits):
        print("External build-tool check failed: compiler/linker/archive subprocess use remains.")
        return 1
    if args.enforce_complete:
        assert migration_status is not None
        if not bool(migration_status["completion"]["complete"]):
            gaps = ", ".join(migration_status["completion"]["remaining_major_gaps"])
            print(f"Cy LLJIT migration is incomplete: {gaps}")
            for blocker in migration_status["completion"].get("blockers", ()):
                gap = blocker.get("gap", "unknown")
                message = blocker.get("message", "")
                hint = blocker.get("diagnostic_hint", "")
                suffix = f" hint={hint}" if hint else ""
                print(f"  - {gap}: {message}{suffix}")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
