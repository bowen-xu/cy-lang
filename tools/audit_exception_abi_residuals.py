"""Audit remaining explicit exception ABI references in compiler sources.

This compatibility entry point delegates policy, scanning, summarization,
compiled-Cy inspection, and CLI orchestration to focused modules.
"""

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import _exception_abi_audit_cli as _cli
from tools import _exception_abi_audit_models as _models
from tools import _exception_abi_audit_policy as _policy
from tools import _exception_abi_audit_scanning as _scanning
from tools import _exception_abi_audit_summary as _summary
from tools import _exception_abi_cy_audit as _cy_audit
from tools import _exception_payload_guard_policy as _payload_policy


for _implementation in (
    _models,
    _policy,
    _payload_policy,
    _scanning,
    _summary,
    _cy_audit,
    _cli,
):
    for _name, _value in vars(_implementation).items():
        if not _name.startswith("__"):
            globals().setdefault(_name, _value)

main = _cli.main


if __name__ == "__main__":
    raise SystemExit(main())
