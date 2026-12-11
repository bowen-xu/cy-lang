"""Audit Cy compiler ad hoc contracts against the version-controlled baseline."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import cast

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    # Python only adds tools/ to sys.path by default when invoked directly via CLI.
    sys.path.insert(0, str(ROOT))

from tools.cyc_adhoc_audit import audit_cyc_adhoc_contracts, baseline_from_json

__all__: list[str] = ["main"]


DEFAULT_BASELINE = ROOT / "tools" / "cyc_adhoc_contracts_baseline.json"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit Cy compiler ad hoc contracts without modifying sources.",
    )
    _ = parser.add_argument("--root", type=Path, default=ROOT)
    _ = parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    _ = parser.add_argument("--no-baseline", action="store_true")
    _ = parser.add_argument("--json", action="store_true", dest="as_json")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the inventory scan and return a non-zero status on baseline growth."""

    args = _parser().parse_args(argv)
    root = cast(Path, args.root)
    baseline_path = cast(Path, args.baseline)
    no_baseline = cast(bool, args.no_baseline)
    as_json = cast(bool, args.as_json)
    baseline = None
    if not no_baseline:
        payload = cast(
            Mapping[str, object],
            json.loads(baseline_path.read_text(encoding="utf-8")),
        )
        baseline = baseline_from_json(payload)
    result = audit_cyc_adhoc_contracts(root.resolve(), baseline=baseline)
    report = {
        "passed": result.passed,
        "counts": result.rule_counts(),
        "path_counts": result.path_counts(),
        "resolved_counts": dict(result.resolved_counts),
        "violations": list(result.violations),
        "findings": [finding.as_json() for finding in result.findings],
    }
    if as_json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(f"Cy ad hoc contract audit: {'passed' if result.passed else 'failed'}")
        for rule, count in result.rule_counts().items():
            print(f"  {rule}: {count}")
        for violation in result.violations:
            print(f"  violation: {violation}")
        for rule, count in result.resolved_counts.items():
            print(f"  resolved since baseline: {rule}={count}")
    return 0 if result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
