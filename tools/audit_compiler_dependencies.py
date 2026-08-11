"""审计 Cy 编译器阶段依赖与 import 强连通分量。"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast

ROOT: Final[Path] = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    # 直接执行 tools/ 脚本时显式恢复仓库包导入根。
    sys.path.insert(0, str(ROOT))

from tools.compiler_dependency_audit import (
    audit_compiler_dependencies,
    dependency_policy_from_json,
)

__all__: list[str] = ["main"]


DEFAULT_POLICY: Final[Path] = ROOT / "tools" / "compiler_dependency_policy.json"


@dataclass(frozen=True, slots=True)
class _Arguments:
    """保存经过类型收窄的命令行参数。"""

    root: Path
    policy: Path
    no_policy: bool
    as_json: bool


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit compiler stage imports and import SCC residuals.",
    )
    _ = parser.add_argument("--root", type=Path, default=ROOT)
    _ = parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    _ = parser.add_argument("--no-policy", action="store_true")
    _ = parser.add_argument("--json", action="store_true", dest="as_json")
    return parser


def _parse_args(argv: Sequence[str] | None) -> _Arguments:
    values = cast(Mapping[str, object], vars(_parser().parse_args(argv)))
    root = values.get("root")
    policy = values.get("policy")
    no_policy = values.get("no_policy")
    as_json = values.get("as_json")
    if not isinstance(root, Path) or not isinstance(policy, Path):
        raise TypeError("dependency audit paths must be pathlib.Path values")
    if not isinstance(no_policy, bool) or not isinstance(as_json, bool):
        raise TypeError("dependency audit flags must be bool values")
    return _Arguments(root=root, policy=policy, no_policy=no_policy, as_json=as_json)


def main(argv: Sequence[str] | None = None) -> int:
    """运行只读依赖审计，并在 residual 增长时返回非零状态。

    Args:
        argv: 可选命令行参数；为 `None` 时读取当前进程参数。

    Returns:
        审计通过时返回 0，否则返回 1。
    """

    args = _parse_args(argv)
    policy = None
    if not args.no_policy:
        payload = cast(object, json.loads(args.policy.read_text(encoding="utf-8")))
        policy = dependency_policy_from_json(payload)
    result = audit_compiler_dependencies(args.root.resolve(), policy=policy)
    if args.as_json:
        print(
            json.dumps(result.as_json(), ensure_ascii=False, indent=2, sort_keys=True)
        )
    else:
        print(f"Compiler dependency audit: {'passed' if result.passed else 'failed'}")
        print(f"  modules: {result.module_count}")
        print(f"  import edges: {result.edge_count}")
        for edge in result.forbidden_stage_edges:
            print(f"  stage residual: {edge.source} -> {edge.target}")
        for scc in result.sccs:
            print(
                f"  {scc.stage}/{scc.category} SCC ({len(scc.members)}): "
                + ", ".join(scc.members)
            )
        for violation in result.violations:
            print(f"  violation: {violation}")
    return 0 if result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
