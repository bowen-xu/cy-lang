"""执行编译器 Python 结构规范的迁移期门禁。"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast

_ROOT: Final[Path] = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    # 直接执行 tools/ 脚本时显式恢复仓库包导入根。
    sys.path.insert(0, str(_ROOT))

from tools.python_coding_standard_audit import (
    CodingStandardAuditResult,
    CodingStandardPolicy,
    audit_python_coding_standard,
    coding_standard_policy_from_json,
)
from tools.python_source_inventory import DEFAULT_SOURCE_ROOTS

__all__: list[str] = ["main"]


_DEFAULT_POLICY: Final[Path] = _ROOT / "tools" / "python_coding_standard_policy.json"


@dataclass(frozen=True, slots=True)
class _Arguments:
    """保存 CLI 已校验的参数。"""

    policy: Path
    json_output: bool
    no_policy: bool
    write_policy: Path | None
    scope: str
    strict: bool


class _ParsedNamespace(argparse.Namespace):
    """声明 argparse 写入的字段类型。"""

    def __init__(self) -> None:
        super().__init__()
        self.policy: Path = _DEFAULT_POLICY
        self.json_output: bool = False
        self.no_policy: bool = False
        self.write_policy: Path | None = None
        self.scope: str = "compiler"
        self.strict: bool = False


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="审计 HIR/MIR/codegen 的 Python 结构规范债务",
    )
    _ = parser.add_argument("--policy", type=Path, default=_DEFAULT_POLICY)
    _ = parser.add_argument("--json", action="store_true", dest="json_output")
    _ = parser.add_argument("--no-policy", action="store_true")
    _ = parser.add_argument("--write-policy", type=Path)
    _ = parser.add_argument(
        "--scope",
        choices=("compiler", "all"),
        default="compiler",
        help="审计编译器目录，或全部 cyc/typeflow/tools 手写 Python",
    )
    _ = parser.add_argument(
        "--strict",
        action="store_true",
        help="将范围内仍存在的 finding 视为失败，而不只检查 policy 是否增长",
    )
    return parser


def _parse_args(argv: Sequence[str] | None) -> _Arguments:
    namespace = _parser().parse_args(argv, namespace=_ParsedNamespace())
    return _Arguments(
        policy=namespace.policy,
        json_output=namespace.json_output,
        no_policy=namespace.no_policy,
        write_policy=namespace.write_policy,
        scope=namespace.scope,
        strict=namespace.strict,
    )


def _load_policy(path: Path) -> CodingStandardPolicy:
    payload = cast(object, json.loads(path.read_text(encoding="utf-8")))
    return coding_standard_policy_from_json(payload)


def _text_report(result: CodingStandardAuditResult, *, passed: bool) -> str:
    code_counts: Counter[str] = Counter()
    for finding, count in result.findings.items():
        code_counts[finding.code] += count
    lines = [
        "Python coding standard audit: " + ("passed" if passed else "failed"),
        f"modules={result.module_count} findings={sum(result.findings.values())}",
    ]
    lines.extend(f"  {code}: {count}" for code, count in sorted(code_counts.items()))
    if result.violations:
        lines.append("violations:")
        lines.extend(f"  - {violation}" for violation in result.violations)
    return "\n".join(lines)


def _policy_json(result: CodingStandardAuditResult) -> str:
    rows = (
        [finding.code, finding.module, finding.scope, finding.detail, count]
        for finding, count in sorted(result.findings.items())
    )
    encoded_rows = ",\n".join(
        "    " + json.dumps(row, ensure_ascii=False, separators=(",", ":"))
        for row in rows
    )
    return f'{{\n  "schema_version": 1,\n  "findings": [\n{encoded_rows}\n  ]\n}}\n'


def main(argv: Sequence[str] | None = None) -> int:
    """运行 Python 结构规范审计并返回进程退出码。

    Args:
        argv: 可选命令行参数；为空时读取当前进程参数。

    Returns:
        未扩大规范债务时返回 0，否则返回 1。
    """

    arguments = _parse_args(argv)
    if arguments.write_policy is not None and not arguments.no_policy:
        _parser().error("--write-policy requires --no-policy")
    policy = None if arguments.no_policy else _load_policy(arguments.policy)
    source_roots = (
        DEFAULT_SOURCE_ROOTS
        if arguments.scope == "all"
        else ("cyc/hir", "cyc/mir", "cyc/codegen")
    )
    result = audit_python_coding_standard(
        _ROOT,
        policy=policy,
        source_roots=source_roots,
    )
    passed = result.passed and (not arguments.strict or not result.findings)
    if arguments.write_policy is not None:
        _ = arguments.write_policy.write_text(
            _policy_json(result),
            encoding="utf-8",
        )
    if arguments.json_output:
        report = result.as_json()
        report["passed"] = passed
        report["scope"] = arguments.scope
        _ = print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        _ = print(_text_report(result, passed=passed))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
