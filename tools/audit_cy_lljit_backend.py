"""Audit Cy backend dependencies that must move to native LLVM / ORC LLJIT.

The stable facade keeps historical imports and monkeypatch seams while focused
modules own scanning, producer planning, contracts, status, and CLI concerns.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import _cy_lljit_audit_cli as _cli
from tools import _cy_lljit_audit_models as _models
from tools import _cy_lljit_audit_scanning as _scanning
from tools import _cy_lljit_migration_inventory as _inventory
from tools import _cy_lljit_producer_plan as _producer_plan
from tools import _cy_lljit_producer_scanning as _producer_scanning
from tools import _cy_lljit_status as _status
from tools import _cy_lljit_status_blockers as _blockers
from tools import _cy_lljit_surface_contract as _surface

_IMPLEMENTATIONS = (
    _models,
    _scanning,
    _producer_scanning,
    _surface,
    _producer_plan,
    _inventory,
    _blockers,
    _status,
    _cli,
)

for _implementation in _IMPLEMENTATIONS:
    for _name, _value in vars(_implementation).items():
        if not _name.startswith("__"):
            globals().setdefault(_name, _value)

producer_ir_import_time_isolation_dict = (
    _inventory.producer_ir_import_time_isolation_dict
)


def cy_lljit_migration_status_dict(root: Path) -> dict[str, Any]:
    """Return migration status while honoring facade-level patched helpers."""

    return _status.cy_lljit_migration_status_dict(
        root,
        import_time_isolation=producer_ir_import_time_isolation_dict,
    )


def main(argv: list[str] | None = None) -> int:
    """Run the audit CLI while honoring facade-level patched helpers."""

    return _cli.main(argv, migration_status_builder=cy_lljit_migration_status_dict)


if __name__ == "__main__":
    raise SystemExit(main())
