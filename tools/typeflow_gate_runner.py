"""Display and execute selected TypeFlow verification gates."""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Sequence

from .typeflow_gate_models import (
    TypeFlowGate,
    TypeFlowGatePreset,
    TypeFlowGateRunRecord,
)

__all__: list[str] = []


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def format_command(command: Sequence[str]) -> str:
    """Provides the format_command operation in the tools layer."""
    return " ".join(_shell_quote(part) for part in command)


def _shell_quote(part: str) -> str:
    if part and all(ch.isalnum() or ch in "._-/=:" for ch in part):
        return part
    return "'" + part.replace("'", "'\\''") + "'"


def list_gates(gates: Sequence[TypeFlowGate]) -> None:
    """Provides the list_gates operation in the tools layer."""
    for gate in gates:
        print(f"{gate.name}\t{gate.category}\t{gate.description}")


def list_presets(presets: Sequence[TypeFlowGatePreset]) -> None:
    """Provides the list_presets operation in the tools layer."""
    for preset in presets:
        gate_part = ",".join(preset.gates)
        category_part = ",".join(preset.categories)
        selectors = ",".join(part for part in (gate_part, category_part) if part)
        print(f"{preset.name}\t{selectors}\t{preset.description}")


def run_gates(gates: Sequence[TypeFlowGate], *, dry_run: bool, keep_going: bool) -> int:
    """Provides the run_gates operation in the tools layer."""
    status = 0
    for gate in gates:
        print(f"== {gate.name} [{gate.category}]", flush=True)
        print(format_command(gate.command), flush=True)
        if dry_run:
            continue
        result = subprocess.run(gate.command, cwd=ROOT, check=False)
        if result.returncode != 0:
            status = result.returncode if status == 0 else status
            if not keep_going:
                return status
    return status


def run_gates_json(gates: Sequence[TypeFlowGate], *, dry_run: bool, keep_going: bool) -> int:
    """Provides the run_gates_json operation in the tools layer."""
    status = 0
    records: list[TypeFlowGateRunRecord] = []
    for gate in gates:
        if dry_run:
            records.append(
                TypeFlowGateRunRecord(
                    gate.name,
                    gate.category,
                    gate.description,
                    gate.command,
                    None,
                    True,
                    "",
                    "",
                )
            )
            continue
        result = subprocess.run(gate.command, cwd=ROOT, check=False, capture_output=True, text=True)
        records.append(
            TypeFlowGateRunRecord(
                gate.name,
                gate.category,
                gate.description,
                gate.command,
                result.returncode,
                False,
                result.stdout,
                result.stderr,
            )
        )
        if result.returncode != 0:
            status = result.returncode if status == 0 else status
            if not keep_going:
                break
    payload = {
        "ok": status == 0,
        "status": status,
        "dry_run": dry_run,
        "gates": [
            {
                "name": record.name,
                "category": record.category,
                "description": record.description,
                "command": list(record.command),
                "returncode": record.returncode,
                "skipped": record.skipped,
                "stdout": record.stdout,
                "stderr": record.stderr,
            }
            for record in records
        ],
    }
    print(json.dumps(payload, indent=2, sort_keys=True))
    return status
