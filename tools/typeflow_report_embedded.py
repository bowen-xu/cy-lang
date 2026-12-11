"""Extract runnable embedded Cy sources from Python tests."""

from __future__ import annotations

import ast
import os
import textwrap
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import override

__all__: list[str] = []


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_EMBEDDED_CY_SOURCE_CALLS = {
    "_load_semantic_hir_source",
    "compile_source",
    "compile_source_to_executable_result",
}

_EMBEDDED_CY_PATH_LOAD_CALLS = {
    "compile_file",
    "load_semantic_hir",
}

_EMBEDDED_CY_STANDALONE_IMPORT_ALLOWLIST = {"time"}


@dataclass(frozen=True)
class EmbeddedCySourceCase:
    """Represents a runnable Cy source snippet extracted from a Python test."""

    lineno: int
    source: str
    root_path: str | None = None
    companions: Mapping[str, str] | None = None


def _call_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _is_assert_raises_context(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    name = _call_name(node.func)
    return name in {"assertRaises", "assertRaisesRegex"}


def _string_expr_value(node: ast.AST, string_vars: Mapping[str, str]) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return string_vars.get(node.id)
    if isinstance(node, ast.Call):
        if (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "lstrip"
            and not node.args
            and not node.keywords
        ):
            value = _string_expr_value(node.func.value, string_vars)
            return value.lstrip() if value is not None else None
        if _call_name(node.func) == "dedent" and len(node.args) == 1 and not node.keywords:
            value = _string_expr_value(node.args[0], string_vars)
            return textwrap.dedent(value) if value is not None else None
    return None


def _path_expr_key(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _path_expr_relpath(node: ast.AST, path_vars: Mapping[str, str]) -> str | None:
    if isinstance(node, ast.Name):
        return path_vars.get(node.id)
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        value = node.value
        if "\n" in value:
            return None
        basename = os.path.basename(value)
        return value if value.endswith(".cy") or "." not in basename else None
    if isinstance(node, ast.Call) and _call_name(node.func) == "join":
        parts: list[str] = []
        for arg in node.args:
            if isinstance(arg, ast.Name):
                value = path_vars.get(arg.id)
                if value is not None:
                    parts.extend(part for part in value.split(os.sep) if part)
                continue
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                parts.append(arg.value)
        if parts:
            relpath = os.path.join(*parts)
            basename = os.path.basename(relpath)
            return relpath if relpath.endswith(".cy") or "." not in basename else None
    return None


def _has_unmaterialized_cy_import(source: str) -> bool:
    for raw_line in source.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        module_names: list[str] = []
        if line.startswith("from "):
            parts = line.split()
            if len(parts) >= 2:
                module_names.append(parts[1])
        elif line.startswith("import "):
            imported = line.removeprefix("import ").split("#", 1)[0]
            module_names.extend(
                part.strip().split()[0] for part in imported.split(",") if part.strip()
            )
        for module_name in module_names:
            top_level = module_name.split(".", 1)[0]
            if top_level not in _EMBEDDED_CY_STANDALONE_IMPORT_ALLOWLIST:
                return True
    return False


class _EmbeddedCySourceExtractor(ast.NodeVisitor):
    def __init__(self, *, skip_unsafe_tests: bool = False) -> None:
        self.sources: list[EmbeddedCySourceCase] = []
        self._skip_unsafe_tests: bool = skip_unsafe_tests
        self._unsafe_test_depth: int = 0
        self._assert_raises_depth: int = 0
        self._string_vars: dict[str, str] = {}
        self._path_vars: dict[str, str] = {}
        self._path_sources: dict[str, str] = {}
        self._file_alias_scopes: list[dict[str, str]] = []

    @override
    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        """Visit a function definition and skip unsafe tests according to policy."""
        if self._skip_unsafe_tests and node.name.startswith("test_") and "unsafe" in node.name:
            self._unsafe_test_depth += 1
            try:
                for stmt in node.body:
                    self.visit(stmt)
            finally:
                self._unsafe_test_depth -= 1
            return
        self.generic_visit(node)

    @override
    def visit_With(self, node: ast.With) -> None:
        """Visit a context block and maintain temporary file path scopes."""
        if any(_is_assert_raises_context(item.context_expr) for item in node.items):
            self._assert_raises_depth += 1
            try:
                for stmt in node.body:
                    self.visit(stmt)
            finally:
                self._assert_raises_depth -= 1
            return
        scoped_paths = any(
            isinstance(item.context_expr, ast.Call)
            and _call_name(item.context_expr.func) == "TemporaryDirectory"
            for item in node.items
        )
        previous_path_vars = dict(self._path_vars) if scoped_paths else None
        previous_path_sources = dict(self._path_sources) if scoped_paths else None
        file_aliases: dict[str, str] = {}
        for item in node.items:
            context = item.context_expr
            if not isinstance(context, ast.Call) or _call_name(context.func) != "open":
                continue
            if not context.args:
                continue
            path_key = _path_expr_key(context.args[0])
            if path_key is None:
                continue
            if isinstance(item.optional_vars, ast.Name):
                file_aliases[item.optional_vars.id] = path_key
        self._file_alias_scopes.append(file_aliases)
        try:
            for stmt in node.body:
                self.visit(stmt)
        finally:
            _ = self._file_alias_scopes.pop()
            if previous_path_vars is not None:
                self._path_vars = previous_path_vars
            if previous_path_sources is not None:
                self._path_sources = previous_path_sources

    @override
    def visit_Assign(self, node: ast.Assign) -> None:
        """Record assignments to string and Cy file path variables."""
        value = _string_expr_value(node.value, self._string_vars)
        for target in node.targets:
            if isinstance(target, ast.Name):
                if value is not None:
                    self._string_vars[target.id] = value
                else:
                    _ = self._string_vars.pop(target.id, None)
        relpath = _path_expr_relpath(node.value, self._path_vars)
        for target in node.targets:
            if isinstance(target, ast.Name):
                if relpath is not None:
                    self._path_vars[target.id] = relpath
                else:
                    _ = self._path_vars.pop(target.id, None)
        self.generic_visit(node)

    @override
    def visit_Call(self, node: ast.Call) -> None:
        """Extract source calls, file writes, and path-loading calls."""
        if (
            self._assert_raises_depth == 0
            and self._unsafe_test_depth == 0
            and _call_name(node.func) in _EMBEDDED_CY_SOURCE_CALLS
            and node.args
        ):
            source_value = _string_expr_value(node.args[0], self._string_vars)
            source = textwrap.dedent(source_value).lstrip() if source_value is not None else ""
            if source:
                self.sources.append(EmbeddedCySourceCase(node.lineno, source))
        if (
            self._assert_raises_depth == 0
            and self._unsafe_test_depth == 0
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "write"
        ):
            file_obj = node.func.value
            if isinstance(file_obj, ast.Name) and node.args:
                path_key = self._file_path_for_alias(file_obj.id)
                source_value = _string_expr_value(node.args[0], self._string_vars)
                relpath = self._path_vars.get(path_key or "")
                if (
                    path_key is not None
                    and relpath is not None
                    and relpath.endswith(".cy")
                    and source_value is not None
                ):
                    self._path_sources[path_key] = source_value
        if (
            self._assert_raises_depth == 0
            and self._unsafe_test_depth == 0
            and _call_name(node.func) in _EMBEDDED_CY_PATH_LOAD_CALLS
            and node.args
        ):
            path_key = _path_expr_key(node.args[0])
            source_value = self._path_sources.get(path_key or "")
            source = textwrap.dedent(source_value).lstrip() if source_value is not None else ""
            companions = self._companion_sources_for(path_key)
            root_relpath = self._path_vars.get(path_key or "")
            if (
                root_relpath is not None
                and root_relpath.endswith(".cy")
                and source
                and (companions or not _has_unmaterialized_cy_import(source))
            ):
                self.sources.append(
                    EmbeddedCySourceCase(
                        node.lineno,
                        source,
                        root_path=root_relpath,
                        companions=companions,
                    )
                )
        self.generic_visit(node)

    def _file_path_for_alias(self, alias: str) -> str | None:
        for scope in reversed(self._file_alias_scopes):
            path = scope.get(alias)
            if path is not None:
                return path
        return None

    def _companion_sources_for(self, root_key: str | None) -> dict[str, str]:
        companions: dict[str, str] = {}
        for path_key, source in self._path_sources.items():
            if path_key == root_key:
                continue
            relpath = self._path_vars.get(path_key)
            if relpath is None:
                continue
            if not relpath.endswith(".cy"):
                continue
            companions[relpath] = textwrap.dedent(source).lstrip()
        return companions


def extract_embedded_cy_source_cases_from_python_test(
    path: str,
    *,
    skip_unsafe_tests: bool = False,
) -> tuple[EmbeddedCySourceCase, ...]:
    """Extract source cases and their companion modules from a test file."""
    with open(path) as f:
        tree = ast.parse(f.read(), filename=path)
    extractor = _EmbeddedCySourceExtractor(skip_unsafe_tests=skip_unsafe_tests)
    extractor.visit(tree)
    return tuple(extractor.sources)


def extract_embedded_cy_sources_from_python_test(
    path: str,
    *,
    skip_unsafe_tests: bool = False,
) -> tuple[tuple[int, str], ...]:
    """Extract embedded Cy source code and its line numbers from a test file."""
    return tuple(
        (case.lineno, case.source)
        for case in extract_embedded_cy_source_cases_from_python_test(
            path, skip_unsafe_tests=skip_unsafe_tests
        )
    )


def expand_python_test_corpus_paths(paths: Iterable[str]) -> tuple[str, ...]:
    """Expand a test file or directory into a deterministically sorted collection of Python paths."""
    result: list[str] = []
    for path in paths:
        abs_path = os.path.abspath(path)
        if os.path.isdir(abs_path):
            for root, dirs, filenames in os.walk(abs_path):
                dirs[:] = sorted(dirname for dirname in dirs if dirname != "__pycache__")
                for filename in sorted(filenames):
                    if filename.endswith(".py"):
                        result.append(os.path.join(root, filename))
            continue
        result.append(abs_path)
    return tuple(result)


def materialize_embedded_cy_sources(
    paths: Iterable[str],
    root: str,
    *,
    skip_unsafe_tests: bool = False,
) -> tuple[str, ...]:
    """Write extracted Cy source code and companion modules to a temporary directory."""
    result: list[str] = []
    for abs_path in expand_python_test_corpus_paths(paths):
        rel = os.path.relpath(abs_path, ROOT)
        if rel == os.pardir or rel.startswith(os.pardir + os.sep):
            rel = os.path.basename(abs_path)
        stem = os.path.splitext(rel.replace(os.sep, "__"))[0]
        for index, case in enumerate(
            extract_embedded_cy_source_cases_from_python_test(
                abs_path,
                skip_unsafe_tests=skip_unsafe_tests,
            ),
            1,
        ):
            if case.root_path is None and not case.companions:
                out_path = os.path.join(root, f"{stem}__L{case.lineno}__{index}.cy")
                with open(out_path, "w") as f:
                    _ = f.write(case.source)
                result.append(out_path)
                continue
            case_root = os.path.join(root, f"{stem}__L{case.lineno}__{index}")
            root_relpath = case.root_path or "case.cy"
            out_path = os.path.join(case_root, root_relpath)
            os.makedirs(os.path.dirname(out_path), exist_ok=True)
            for relpath, source in sorted((case.companions or {}).items()):
                companion_path = os.path.join(case_root, relpath)
                os.makedirs(os.path.dirname(companion_path), exist_ok=True)
                with open(companion_path, "w") as f:
                    _ = f.write(source)
            with open(out_path, "w") as f:
                _ = f.write(case.source)
            result.append(out_path)
    return tuple(result)
