"""Build and format the producer IR migration plan."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict
from pathlib import Path

from tools.cy_lljit_audit_models import (
    PRODUCER_IR_MIGRATION_GROUP_ORDER,
    ProducerIRShimImport,
    ProducerIRSurfaceUse,
)
from tools.cy_lljit_audit_scanning import scope_for_path
from tools.cy_lljit_surface_contract import (
    producer_ir_factory_methods,
    producer_ir_factory_migration_groups,
    producer_ir_factory_migration_targets,
    producer_ir_provider_contract_methods,
    producer_ir_provider_migration_groups,
    producer_ir_provider_migration_targets,
    producer_ir_shim_exports,
    producer_ir_shim_factory_surface_only,
    producer_ir_shim_migration_groups,
    producer_ir_shim_migration_targets,
)
from tools.json_contracts import object_items, object_map

__all__: list[str] = []


def producer_ir_surface_summary_dict(
    uses: Iterable[ProducerIRSurfaceUse], *, root: Path | None = None
) -> dict[str, object]:
    """Provide the tooling-layer producer_ir_surface_summary_dict operation."""
    use_tuple = tuple(uses)
    by_symbol = Counter(use.symbol for use in use_tuple)
    by_access = Counter(use.access for use in use_tuple)
    group_map = producer_ir_shim_migration_groups(root) if root is not None else {}
    by_group = Counter(group_map.get(use.symbol, "<unmapped>") for use in use_tuple)
    data: dict[str, object] = {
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


def producer_ir_shim_import_summary_dict(
    imports: Iterable[ProducerIRShimImport],
) -> dict[str, object]:
    """Provide the tooling-layer producer_ir_shim_import_summary_dict operation."""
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


def producer_ir_migration_plan_dict(
    uses: Iterable[ProducerIRSurfaceUse], *, root: Path
) -> dict[str, object]:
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
    by_scope = Counter(scope_for_path(use.path) for use in use_tuple)
    by_scope_group = Counter(
        (scope_for_path(use.path), groups.get(use.symbol, "<unmapped>")) for use in use_tuple
    )
    files_by_group: dict[str, Counter[str]] = {}
    files_by_symbol: dict[str, Counter[str]] = {}
    scopes_by_group: dict[str, Counter[str]] = {}
    scopes_by_symbol: dict[str, Counter[str]] = {}
    for use in use_tuple:
        group = groups.get(use.symbol, "<unmapped>")
        scope = scope_for_path(use.path)
        files_by_group.setdefault(group, Counter())[use.path] += 1
        files_by_symbol.setdefault(use.symbol, Counter())[use.path] += 1
        scopes_by_group.setdefault(group, Counter())[scope] += 1
        scopes_by_symbol.setdefault(use.symbol, Counter())[scope] += 1

    remaining_groups = sorted(
        group for group in by_group if group not in PRODUCER_IR_MIGRATION_GROUP_ORDER
    )
    group_order = [
        group for group in PRODUCER_IR_MIGRATION_GROUP_ORDER if group in by_group
    ] + remaining_groups
    grouped_plan: list[dict[str, object]] = []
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

    scoped_plan: list[dict[str, object]] = []
    for scope, scope_uses in sorted(by_scope.items()):
        scope_uses_tuple = tuple(use for use in use_tuple if scope_for_path(use.path) == scope)
        scope_files = Counter(use.path for use in scope_uses_tuple)
        scope_file_groups: dict[str, Counter[str]] = {}
        scope_file_symbols: dict[str, Counter[str]] = {}
        for use in scope_uses_tuple:
            group = groups.get(use.symbol, "<unmapped>")
            scope_file_groups.setdefault(use.path, Counter())[group] += 1
            scope_file_symbols.setdefault(use.path, Counter())[use.symbol] += 1
        file_batches: list[dict[str, object]] = []
        for path, uses_in_file in sorted(scope_files.items(), key=lambda item: (-item[1], item[0])):
            group_counts = scope_file_groups.get(path, Counter())
            symbol_counts = scope_file_symbols.get(path, Counter())
            primary_group = ""
            if group_counts:
                primary_group = min(group_counts.items(), key=lambda item: (-item[1], item[0]))[0]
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
            f"{scope}:{group}": count for (scope, group), count in sorted(by_scope_group.items())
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


def format_producer_ir_migration_plan(plan: dict[str, object], *, top_files: int = 10) -> str:
    """Return a concise human-readable producer IR migration plan summary."""

    lines = [
        "Producer IR shim migration plan:",
        f"Total uses: {plan.get('total', 0)}",
        f"Files: {plan.get('file_count', 0)}",
        "By scope:",
    ]
    plan_map = object_map(plan)
    for scope, count in object_map(plan_map.get("by_scope")).items():
        lines.append(f"  {scope}: {count}")
    lines.append("By migration group:")
    migration_groups = object_map(plan_map.get("by_migration_group"))
    group_order = [str(group) for group in object_items(plan_map.get("group_order"))]
    for group in group_order or sorted(migration_groups):
        count = migration_groups.get(group, 0)
        lines.append(f"  {group}: {count}")
    factory_methods = [str(method) for method in object_items(plan_map.get("factory_methods"))]
    if factory_methods:
        lines.append(f"Factory boundary methods: {len(factory_methods)}")
        factory_groups = {
            str(key): str(value)
            for key, value in object_map(plan_map.get("factory_method_migration_groups")).items()
        }
        factory_targets = {
            str(key): str(value)
            for key, value in object_map(plan_map.get("factory_method_migration_targets")).items()
        }
        if factory_groups:
            lines.append("Factory boundary methods by migration group:")
            remaining_factory_groups = sorted(
                group
                for group in set(factory_groups.values())
                if group not in PRODUCER_IR_MIGRATION_GROUP_ORDER
            )
            for group in [
                *PRODUCER_IR_MIGRATION_GROUP_ORDER,
                *remaining_factory_groups,
            ]:
                methods = sorted(
                    method for method in factory_methods if factory_groups.get(method) == group
                )
                if methods:
                    lines.append(f"  {group}: {len(methods)} ({', '.join(methods)})")
        if factory_targets:
            lines.append("Factory boundary C++ targets:")
            for method in sorted(factory_methods):
                target = factory_targets.get(method, "")
                lines.append(f"  {method}: {target}")
    provider_methods = [
        str(method) for method in object_items(plan_map.get("provider_contract_methods"))
    ]
    if provider_methods:
        lines.append(f"Provider contract methods: {len(provider_methods)}")
        provider_groups = {
            str(key): str(value)
            for key, value in object_map(plan_map.get("provider_contract_migration_groups")).items()
        }
        provider_targets = {
            str(key): str(value)
            for key, value in object_map(
                plan_map.get("provider_contract_migration_targets")
            ).items()
        }
        if provider_groups:
            lines.append("Provider contract methods by migration group:")
            remaining_provider_groups = sorted(
                group
                for group in set(provider_groups.values())
                if group not in PRODUCER_IR_MIGRATION_GROUP_ORDER
            )
            for group in [
                *PRODUCER_IR_MIGRATION_GROUP_ORDER,
                *remaining_provider_groups,
            ]:
                methods = sorted(
                    method for method in provider_methods if provider_groups.get(method) == group
                )
                if methods:
                    lines.append(f"  {group}: {len(methods)} ({', '.join(methods)})")
        if provider_targets:
            lines.append("Provider contract C++ targets:")
            for method in sorted(provider_methods):
                target = provider_targets.get(method, "")
                lines.append(f"  {method}: {target}")

    scopes = {
        object_map(scope_plan).get("scope"): object_map(scope_plan)
        for scope_plan in object_items(plan_map.get("scopes"))
        if object_map(scope_plan).get("scope") is not None
    }
    production = scopes.get("producer_codegen")
    if production:
        lines.append("Top producer codegen files:")
        for batch_value in object_items(production.get("file_batches"))[: max(top_files, 0)]:
            batch = object_map(batch_value)
            path = batch.get("path", "")
            uses = batch.get("uses", 0)
            primary_group = batch.get("primary_group", "")
            lines.append(f"  {path}: {uses} uses, primary_group={primary_group}")
    return "\n".join(lines)
