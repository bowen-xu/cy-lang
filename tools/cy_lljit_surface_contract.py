"""Inspect and validate the transitional producer IR surface contract."""

from __future__ import annotations

import ast
from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict
from pathlib import Path

from tools.cy_lljit_audit_models import (
    CURRENT_ALLOWED_PRODUCER_CODEGEN_IR_IMPORTS,
    CURRENT_ALLOWED_PRODUCER_CODEGEN_IR_SYMBOLS,
    CURRENT_ALLOWED_PRODUCER_IR_GROUPS,
    CURRENT_ALLOWED_PRODUCER_IR_SYMBOLS,
    PRODUCER_IR_FACTORY_CLASS_NAMES,
    PRODUCER_IR_PROVIDER_PROTOCOL_CLASS_NAME,
    ProducerIRShimImport,
    ProducerIRSurfaceUse,
    SupportIRCacheAPIHit,
    SupportIRFileReferenceHit,
    SupportIRHotPathHit,
)

__all__: list[str] = []


def support_ir_hot_path_summary_dict(
    hits: Iterable[SupportIRHotPathHit],
) -> dict[str, object]:
    """提供工具层的 support_ir_hot_path_summary_dict 操作。"""
    hit_tuple = tuple(hits)
    by_scope = Counter(hit.scope for hit in hit_tuple)
    return {
        "total": len(hit_tuple),
        "by_scope": dict(sorted(by_scope.items())),
        "hits": [asdict(hit) for hit in hit_tuple],
    }


def support_ir_file_reference_summary_dict(
    hits: Iterable[SupportIRFileReferenceHit],
) -> dict[str, object]:
    """提供工具层的 support_ir_file_reference_summary_dict 操作。"""
    hit_tuple = tuple(hits)
    by_scope = Counter(hit.scope for hit in hit_tuple)
    return {
        "total": len(hit_tuple),
        "by_scope": dict(sorted(by_scope.items())),
        "hits": [asdict(hit) for hit in hit_tuple],
    }


def support_ir_cache_api_summary_dict(
    hits: Iterable[SupportIRCacheAPIHit],
) -> dict[str, object]:
    """提供工具层的 support_ir_cache_api_summary_dict 操作。"""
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
    factory_paths = (factory_path, *sorted(codegen_root.glob("ir_factory_*.py")))
    for path in factory_paths:
        source = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=str(path))
        except SyntaxError:
            return ()
        for node in tree.body:
            if (
                not isinstance(node, ast.ClassDef)
                or node.name not in PRODUCER_IR_FACTORY_CLASS_NAMES
            ):
                continue
            methods.update(
                item.name
                for item in node.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                and _is_factory_boundary_method(item)
            )
    return tuple(sorted(methods))


def _is_factory_boundary_method(node: ast.stmt) -> bool:
    """判断类成员是否为需要迁移映射的实例 factory 边界。"""

    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or not node.name.startswith(
        "_"
    ):
        return False
    decorator_names = {_qualified_name(decorator) for decorator in node.decorator_list}
    return not decorator_names.intersection({"classmethod", "staticmethod"})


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
    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}

    def base_class_names(node: ast.ClassDef) -> tuple[str, ...]:
        """提供工具层的 base_class_names 操作。"""
        names: list[str] = []
        for base in node.bases:
            if isinstance(base, ast.Name):
                names.append(base.id)
            elif isinstance(base, ast.Attribute):
                names.append(base.attr)
        return tuple(names)

    def collect_methods(class_name: str, visiting: set[str] | None = None) -> set[str]:
        """提供工具层的 collect_methods 操作。"""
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
        value = _named_assignment_value(node, assignment_name)
        if value is None:
            continue
        dict_node = _mapping_proxy_dict_arg(value)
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


def _module_string_sequence(
    root: Path, relative_path: str, assignment_name: str
) -> tuple[str, ...]:
    module_path = root.resolve() / relative_path
    if not module_path.exists():
        return ()
    source = module_path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source, filename=str(module_path))
    except SyntaxError:
        return ()
    for node in tree.body:
        value = _named_assignment_value(node, assignment_name)
        if value is None:
            continue
        if not isinstance(value, (ast.List, ast.Tuple)):
            return ()
        values: list[str] = []
        for element in value.elts:
            if not isinstance(element, ast.Constant) or not isinstance(element.value, str):
                return ()
            values.append(element.value)
        return tuple(sorted(values))
    return ()


def _named_assignment_value(node: ast.stmt, assignment_name: str) -> ast.expr | None:
    if isinstance(node, ast.Assign):
        if any(
            isinstance(target, ast.Name) and target.id == assignment_name for target in node.targets
        ):
            return node.value
        return None
    if (
        isinstance(node, ast.AnnAssign)
        and isinstance(node.target, ast.Name)
        and node.target.id == assignment_name
    ):
        return node.value
    return None


def _mapping_proxy_dict_arg(node: ast.AST) -> ast.Dict | None:
    if isinstance(node, ast.Dict):
        return node
    if isinstance(node, ast.Call):
        if _qualified_name(node.func) not in {
            "MappingProxyType",
            "types.MappingProxyType",
        }:
            return None
        if len(node.args) != 1 or not isinstance(node.args[0], ast.Dict):
            return None
        return node.args[0]
    return None


def _qualified_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _qualified_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def producer_ir_shim_migration_targets_allowed(
    exports: Iterable[str], targets: dict[str, str]
) -> bool:
    """Return whether every exported shim symbol has an explicit C++ migration target."""

    export_set = frozenset(exports)
    return frozenset(targets) == export_set and all(target.strip() for target in targets.values())


def producer_ir_shim_migration_groups_allowed(
    exports: Iterable[str], groups: dict[str, str]
) -> bool:
    """Return whether every exported shim symbol has an allowed migration group."""

    export_set = frozenset(exports)
    return frozenset(groups) == export_set and all(
        group in CURRENT_ALLOWED_PRODUCER_IR_GROUPS for group in groups.values()
    )


def producer_ir_factory_migration_targets_allowed(
    methods: Iterable[str], targets: dict[str, str]
) -> bool:
    """Return whether every transitional factory method has a C++ migration target."""

    method_set = frozenset(methods)
    return frozenset(targets) == method_set and all(target.strip() for target in targets.values())


def producer_ir_factory_migration_groups_allowed(
    methods: Iterable[str], groups: dict[str, str]
) -> bool:
    """Return whether every transitional factory method has an allowed migration group."""

    method_set = frozenset(methods)
    return frozenset(groups) == method_set and all(
        group in CURRENT_ALLOWED_PRODUCER_IR_GROUPS for group in groups.values()
    )


def producer_ir_provider_migration_targets_allowed(
    methods: Iterable[str], targets: dict[str, str]
) -> bool:
    """Return whether every provider contract method has a C++ migration target."""

    method_set = frozenset(methods)
    return frozenset(targets) == method_set and all(target.strip() for target in targets.values())


def producer_ir_provider_migration_groups_allowed(
    methods: Iterable[str], groups: dict[str, str]
) -> bool:
    """Return whether every provider contract method has an allowed migration group."""

    method_set = frozenset(methods)
    return frozenset(groups) == method_set and all(
        group in CURRENT_ALLOWED_PRODUCER_IR_GROUPS for group in groups.values()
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
        if (
            use.path.startswith("cyc/codegen/")
            and use.symbol not in CURRENT_ALLOWED_PRODUCER_CODEGEN_IR_SYMBOLS
        ):
            return False
    return True


def producer_ir_shim_import_boundary_allowed(
    imports: Iterable[ProducerIRShimImport],
) -> bool:
    """Return whether any remaining shim imports are explicitly allowlisted."""

    for item in imports:
        if item.path in CURRENT_ALLOWED_PRODUCER_CODEGEN_IR_IMPORTS:
            continue
        return False
    return True
