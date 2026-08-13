"""根据受版本控制的 baseline 审计 Cy 编译器 ad hoc 契约。"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    # CLI 直接执行时，Python 默认只把 tools/ 放入搜索路径。
    sys.path.insert(0, str(ROOT))

from tools._cyc_adhoc_audit import audit_cyc_adhoc_contracts, baseline_from_json

__all__: list[str] = ["main"]


DEFAULT_BASELINE = ROOT / "tools" / "cyc_adhoc_contracts_baseline.json"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit Cy compiler ad hoc contracts without modifying sources.",
    )
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    parser.add_argument("--no-baseline", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """运行库存扫描，并在出现 baseline 增长时返回非零状态。"""

    args = _parser().parse_args(argv)
    baseline = None
    if not args.no_baseline:
        payload = json.loads(args.baseline.read_text(encoding="utf-8"))
        baseline = baseline_from_json(payload)
    result = audit_cyc_adhoc_contracts(args.root.resolve(), baseline=baseline)
    report = {
        "passed": result.passed,
        "counts": result.rule_counts(),
        "path_counts": result.path_counts(),
        "resolved_counts": dict(result.resolved_counts),
        "violations": list(result.violations),
        "findings": [finding.as_json() for finding in result.findings],
    }
    if args.as_json:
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
