"""Scan producer IR and support-runtime boundaries."""

from __future__ import annotations

import ast
from collections.abc import Iterable
from pathlib import Path

from tools._cy_lljit_audit_models import (
    CURRENT_ALLOWED_PRODUCER_IR_SYMBOLS,
    ProducerIRShimImport,
    ProducerIRSurfaceUse,
    SupportIRCacheAPIHit,
    SupportIRFileReferenceHit,
    SupportIRHotPathHit,
)
from tools._cy_lljit_audit_scanning import (
    _call_name,
    _enclosing_function_name,
    _is_file_path_call,
    _is_ir_factory_provider_value,
    _is_support_ir_literal,
    _iter_python_files,
    _parent_map,
    _rel_path,
    _scope_for_path,
    _source_line,
)

__all__: list[str] = []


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
                        module_aliases.add(
                            alias.asname or alias.name.rsplit(".", 1)[-1]
                        )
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
                                    line=node.lineno,
                                    column=node.col_offset,
                                    symbol="*",
                                    access="star_import",
                                    text=_source_line(source_lines, node),
                                )
                            )
                        else:
                            uses.append(
                                ProducerIRSurfaceUse(
                                    path=rel,
                                    line=node.lineno,
                                    column=node.col_offset,
                                    symbol=alias.name,
                                    access="direct_import",
                                    text=_source_line(source_lines, node),
                                )
                            )

        if not module_aliases:
            continue
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id in module_aliases
            ):
                if node.attr.startswith("__"):
                    continue
                uses.append(
                    ProducerIRSurfaceUse(
                        path=rel,
                        line=node.lineno,
                        column=node.col_offset,
                        symbol=node.attr,
                        access=f"module_alias:{node.value.id}",
                        text=_source_line(source_lines, node),
                    )
                )
            elif (
                (
                    rel
                    in {
                        "cyc/codegen/ir_factory.py",
                        "cyc/codegen/llvmlite_ir_provider.py",
                    }
                    or rel.startswith("cyc/codegen/_ir_factory_")
                )
                and isinstance(node, ast.Attribute)
                and _is_ir_factory_provider_value(node.value)
                and node.attr in CURRENT_ALLOWED_PRODUCER_IR_SYMBOLS
            ):
                uses.append(
                    ProducerIRSurfaceUse(
                        path=rel,
                        line=node.lineno,
                        column=node.col_offset,
                        symbol=node.attr,
                        access="backend_provider",
                        text=_source_line(source_lines, node),
                    )
                )
    return tuple(
        sorted(
            uses,
            key=lambda use: (use.symbol, use.path, use.line, use.column, use.access),
        )
    )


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
                                line=node.lineno,
                                column=node.col_offset,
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
                                line=node.lineno,
                                column=node.col_offset,
                                scope=_scope_for_path(rel),
                                import_form="from_package",
                                text=_source_line(source_lines, node),
                            )
                        )
                elif module == "cyc.codegen.ir":
                    imports.append(
                        ProducerIRShimImport(
                            path=rel,
                            line=node.lineno,
                            column=node.col_offset,
                            scope=_scope_for_path(rel),
                            import_form="from_shim",
                            text=_source_line(source_lines, node),
                        )
                    )
    return tuple(
        sorted(
            imports,
            key=lambda item: (item.path, item.line, item.column, item.import_form),
        )
    )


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
                        line=node.lineno,
                        column=node.col_offset,
                        scope=_scope_for_path(rel),
                        call=call_name,
                        text=_source_line(source_lines, node),
                    )
                )
    return tuple(
        sorted(hits, key=lambda hit: (hit.path, hit.line, hit.column, hit.call))
    )


def scan_support_ir_cache_api_definitions(
    root: Path,
) -> tuple[SupportIRCacheAPIHit, ...]:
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
                    line=node.lineno,
                    column=node.col_offset,
                    scope=_scope_for_path(rel),
                    name=node.name,
                    text=_source_line(source_lines, node),
                )
            )
    return tuple(
        sorted(hits, key=lambda hit: (hit.path, hit.line, hit.column, hit.name))
    )


def support_ir_cache_api_definitions_allowed(
    hits: Iterable[SupportIRCacheAPIHit],
) -> bool:
    """Return whether removed support IR cache APIs are absent from runtime code."""

    return all(hit.scope == "tests" for hit in hits)


def support_ir_hot_path_allowed(hits: Iterable[SupportIRHotPathHit]) -> bool:
    """Return whether support IR references are restricted to tests."""

    return all(hit.scope == "tests" for hit in hits)


def scan_support_ir_file_references(
    root: Path,
) -> tuple[SupportIRFileReferenceHit, ...]:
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
                    line=node.lineno,
                    column=node.col_offset,
                    scope=_scope_for_path(rel),
                    function=_enclosing_function_name(node, parents),
                    literal=node.value,
                    text=_source_line(source_lines, parent),
                )
            )
    return tuple(
        sorted(hits, key=lambda hit: (hit.path, hit.line, hit.column, hit.literal))
    )


def support_ir_file_references_allowed(
    hits: Iterable[SupportIRFileReferenceHit],
) -> bool:
    """Return whether support.ll file references are restricted to test/audit code."""

    for hit in hits:
        if hit.scope == "tests":
            continue
        if hit.path == "tools/audit_cy_lljit_backend.py":
            continue
        return False
    return True
