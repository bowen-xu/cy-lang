"""Command-line orchestration for the Cy LLJIT backend audit."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from pathlib import Path

from tools.cy_lljit_audit_scanning import scan_cy_lljit_backend_migration
from tools.cy_lljit_migration_inventory import (
    current_allowed_inventory,
    external_build_tool_summary_dict,
    external_build_tools_allowed,
    format_migration_summary,
    migration_summary_dict,
)
from tools.cy_lljit_producer_plan import (
    format_producer_ir_migration_plan,
    producer_ir_migration_plan_dict,
    producer_ir_shim_import_summary_dict,
    producer_ir_surface_summary_dict,
)
from tools.cy_lljit_producer_scanning import (
    scan_producer_ir_shim_imports,
    scan_producer_ir_surface,
    scan_support_ir_cache_api_definitions,
    scan_support_ir_file_references,
    scan_support_ir_hot_path,
    support_ir_cache_api_definitions_allowed,
    support_ir_file_references_allowed,
    support_ir_hot_path_allowed,
)
from tools.cy_lljit_status import cy_lljit_migration_status_dict
from tools.cy_lljit_surface_contract import (
    producer_ir_factory_methods,
    producer_ir_factory_migration_groups,
    producer_ir_factory_migration_groups_allowed,
    producer_ir_factory_migration_targets,
    producer_ir_factory_migration_targets_allowed,
    producer_ir_provider_contract_methods,
    producer_ir_provider_migration_groups,
    producer_ir_provider_migration_groups_allowed,
    producer_ir_provider_migration_targets,
    producer_ir_provider_migration_targets_allowed,
    producer_ir_shim_exports,
    producer_ir_shim_exports_allowed,
    producer_ir_shim_import_boundary_allowed,
    producer_ir_shim_migration_groups,
    producer_ir_shim_migration_groups_allowed,
    producer_ir_shim_migration_targets,
    producer_ir_shim_migration_targets_allowed,
    producer_ir_surface_allowed,
    support_ir_cache_api_summary_dict,
    support_ir_file_reference_summary_dict,
    support_ir_hot_path_summary_dict,
)
from tools.json_contracts import object_items, object_map

__all__: list[str] = []


def _run_support_ir_checks(args: argparse.Namespace) -> bool:
    """执行 support IR 热路径、缓存 API 与文件引用门禁。"""

    if (
        args.list_support_ir_hot_path
        or args.support_ir_hot_path_json is not None
        or args.enforce_no_support_ir_hot_path
    ):
        support_ir_hits = scan_support_ir_hot_path(args.root)
        if args.list_support_ir_hot_path:
            for hit in support_ir_hits:
                print(
                    f"{hit.path}:{hit.line}:{hit.column}: {hit.scope}: {hit.call}: {hit.text}"
                )
        if args.support_ir_hot_path_json is not None:
            args.support_ir_hot_path_json.write_text(
                json.dumps(
                    support_ir_hot_path_summary_dict(support_ir_hits),
                    indent=2,
                    sort_keys=True,
                ),
                encoding="utf-8",
            )
        if args.enforce_no_support_ir_hot_path and not support_ir_hot_path_allowed(
            support_ir_hits
        ):
            print(
                "Support IR hot-path check failed: non-test code calls ensure_support_ir()."
            )
            return False
    if (
        args.list_support_ir_cache_api
        or args.support_ir_cache_api_json is not None
        or args.enforce_no_support_ir_cache_api
    ):
        support_ir_api_hits = scan_support_ir_cache_api_definitions(args.root)
        if args.list_support_ir_cache_api:
            for hit in support_ir_api_hits:
                print(
                    f"{hit.path}:{hit.line}:{hit.column}: {hit.scope}: {hit.name}: {hit.text}"
                )
        if args.support_ir_cache_api_json is not None:
            args.support_ir_cache_api_json.write_text(
                json.dumps(
                    support_ir_cache_api_summary_dict(support_ir_api_hits),
                    indent=2,
                    sort_keys=True,
                ),
                encoding="utf-8",
            )
        if (
            args.enforce_no_support_ir_cache_api
            and not support_ir_cache_api_definitions_allowed(support_ir_api_hits)
        ):
            print(
                "Support IR cache API check failed: non-test code defines removed support "
                "IR cache APIs."
            )
            return False
    if (
        args.list_support_ir_file_references
        or args.support_ir_file_reference_json is not None
        or args.enforce_no_support_ir_file_references
    ):
        support_ir_file_hits = scan_support_ir_file_references(args.root)
        if args.list_support_ir_file_references:
            for hit in support_ir_file_hits:
                print(
                    f"{hit.path}:{hit.line}:{hit.column}: {hit.scope}: {hit.function}: "
                    f"{hit.literal}: {hit.text}"
                )
        if args.support_ir_file_reference_json is not None:
            args.support_ir_file_reference_json.write_text(
                json.dumps(
                    support_ir_file_reference_summary_dict(support_ir_file_hits),
                    indent=2,
                    sort_keys=True,
                ),
                encoding="utf-8",
            )
        if (
            args.enforce_no_support_ir_file_references
            and not support_ir_file_references_allowed(support_ir_file_hits)
        ):
            print(
                "Support IR file-reference check failed: non-test code directly references "
                "support/support.ll."
            )
            return False
    return True


def main(
    argv: list[str] | None = None,
    *,
    migration_status_builder: Callable[[Path], dict[str, object]] = (
        cy_lljit_migration_status_dict
    ),
) -> int:
    """执行命令行入口。

    Returns:
        进程退出码。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[1]
    )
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
        help=(
            "fail if runtime code redefines removed support IR cache APIs "
            "such as ensure_support_ir"
        ),
    )
    parser.add_argument(
        "--enforce-complete",
        action="store_true",
        help="fail unless all Cy LLJIT migration status gates prove completion",
    )
    args = parser.parse_args(argv)

    hits = scan_cy_lljit_backend_migration(args.root)
    migration_status: dict[str, object] | None = None
    print(format_migration_summary(hits))
    if args.list_hits:
        for hit in hits:
            print(
                f"{hit.path}:{hit.line}:{hit.column}: {hit.scope}: {hit.kind}: "
                f"{hit.symbol}: {hit.text}"
            )
    if args.summary_json is not None:
        args.summary_json.write_text(
            json.dumps(migration_summary_dict(hits), indent=2, sort_keys=True),
            encoding="utf-8",
        )
    if args.external_build_tools_json is not None:
        args.external_build_tools_json.write_text(
            json.dumps(
                external_build_tool_summary_dict(hits), indent=2, sort_keys=True
            ),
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
                print(
                    f"{use.path}:{use.line}:{use.column}: {use.symbol}: {use.access}: {use.text}"
                )
        if args.producer_ir_surface_json is not None:
            data = producer_ir_surface_summary_dict(producer_ir_uses, root=args.root)
            data["shim_imports"] = producer_ir_shim_import_summary_dict(
                producer_ir_imports
            )
            data["shim_exports"] = list(producer_ir_exports)
            data["shim_migration_targets"] = producer_ir_targets
            data["shim_migration_groups"] = producer_ir_groups
            args.producer_ir_surface_json.write_text(
                json.dumps(data, indent=2, sort_keys=True),
                encoding="utf-8",
            )
        if args.producer_ir_migration_plan_json is not None:
            args.producer_ir_migration_plan_json.write_text(
                json.dumps(
                    producer_ir_migration_plan_dict(producer_ir_uses, root=args.root),
                    indent=2,
                    sort_keys=True,
                ),
                encoding="utf-8",
            )
        if args.print_producer_ir_migration_plan:
            print(
                format_producer_ir_migration_plan(
                    producer_ir_migration_plan_dict(producer_ir_uses, root=args.root),
                    top_files=args.producer_ir_plan_top_files,
                )
            )
        if args.enforce_producer_ir_surface and not producer_ir_surface_allowed(
            producer_ir_uses
        ):
            print(
                "Producer IR surface check failed: unexpected cyc.codegen.ir symbol or star import."
            )
            return 1
        if (
            args.enforce_producer_ir_surface
            and not producer_ir_shim_import_boundary_allowed(producer_ir_imports)
        ):
            print(
                "Producer IR import boundary check failed: cyc.codegen.ir has active "
                "runtime imports; "
                "use provider-backed helpers or source/audit metadata instead."
            )
            return 1
        if args.enforce_producer_ir_surface and not producer_ir_shim_exports_allowed(
            producer_ir_exports
        ):
            print(
                "Producer IR shim export check failed: cyc.codegen.ir __all__ does not "
                "match the allowlist."
            )
            return 1
        if (
            args.enforce_producer_ir_surface
            and not producer_ir_shim_migration_targets_allowed(
                producer_ir_exports,
                producer_ir_targets,
            )
        ):
            print(
                "Producer IR shim migration target check failed: every exported symbol must"
                " map to a C++ LLVM API target."
            )
            return 1
        if (
            args.enforce_producer_ir_surface
            and not producer_ir_shim_migration_groups_allowed(
                producer_ir_exports,
                producer_ir_groups,
            )
        ):
            print(
                "Producer IR shim migration group check failed: every exported symbol must "
                "map to an allowed migration group."
            )
            return 1
        if (
            args.enforce_producer_ir_surface
            and not producer_ir_factory_migration_targets_allowed(
                factory_methods,
                factory_targets,
            )
        ):
            print(
                "Producer IR factory method target check failed: every factory helper must "
                "map to a C++ LLVM API target."
            )
            return 1
        if (
            args.enforce_producer_ir_surface
            and not producer_ir_factory_migration_groups_allowed(
                factory_methods,
                factory_groups,
            )
        ):
            print(
                "Producer IR factory method group check failed: every factory helper must m"
                "ap to an allowed migration group."
            )
            return 1
        if (
            args.enforce_producer_ir_surface
            and not producer_ir_provider_migration_targets_allowed(
                provider_methods,
                provider_targets,
            )
        ):
            print(
                "Producer IR provider contract target check failed: every provider method m"
                "ust map to a C++ LLVM API target."
            )
            return 1
        if (
            args.enforce_producer_ir_surface
            and not producer_ir_provider_migration_groups_allowed(
                provider_methods,
                provider_groups,
            )
        ):
            print(
                "Producer IR provider contract group check failed: every provider method mu"
                "st map to an allowed migration group."
            )
            return 1
    if not _run_support_ir_checks(args):
        return 1
    if (
        args.print_migration_status
        or args.migration_status_json is not None
        or args.enforce_complete
    ):
        migration_status = migration_status_builder(args.root)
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
        print(
            "External build-tool check failed: compiler/linker/archive subprocess use remains."
        )
        return 1
    if args.enforce_complete:
        assert migration_status is not None
        completion = object_map(migration_status["completion"])
        if not bool(completion.get("complete")):
            gaps = ", ".join(
                str(gap) for gap in object_items(completion.get("remaining_major_gaps"))
            )
            print(f"Cy LLJIT migration is incomplete: {gaps}")
            for blocker_value in object_items(completion.get("blockers")):
                blocker = object_map(blocker_value)
                gap = blocker.get("gap", "unknown")
                message = blocker.get("message", "")
                hint = blocker.get("diagnostic_hint", "")
                suffix = f" hint={hint}" if hint else ""
                print(f"  - {gap}: {message}{suffix}")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
