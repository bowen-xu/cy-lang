"""执行编译器 Python 结构规范的迁移期门禁。"""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
import json
from pathlib import Path
import sys
from typing import Final, cast

_ROOT: Final[Path] = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    # 直接执行 tools/ 脚本时显式恢复仓库包导入根。
    sys.path.insert(0, str(_ROOT))

from tools._python_coding_standard_audit import (
    CodingStandardAuditResult,
    CodingStandardPolicy,
    audit_python_coding_standard,
    coding_standard_policy_from_json,
)

__all__: list[str] = ["main"]


_DEFAULT_POLICY: Final[Path] = (
    _ROOT / "tools" / "python_coding_standard_policy.json"
)


@dataclass(frozen=True, slots=True)
class _Arguments:
    """保存 CLI 已校验的参数。"""

    policy: Path
    json_output: bool
    no_policy: bool
    write_policy: Path | None


class _ParsedNamespace(argparse.Namespace):
    """声明 argparse 写入的字段类型。"""

    def __init__(self) -> None:
        super().__init__()
        self.policy: Path = _DEFAULT_POLICY
        self.json_output: bool = False
        self.no_policy: bool = False
        self.write_policy: Path | None = None


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="审计 HIR/MIR/codegen 的 Python 结构规范债务",
    )
    _ = parser.add_argument("--policy", type=Path, default=_DEFAULT_POLICY)
    _ = parser.add_argument("--json", action="store_true", dest="json_output")
    _ = parser.add_argument("--no-policy", action="store_true")
    _ = parser.add_argument("--write-policy", type=Path)
    return parser


def _parse_args(argv: Sequence[str] | None) -> _Arguments:
    namespace = _parser().parse_args(argv, namespace=_ParsedNamespace())
    return _Arguments(
        policy=namespace.policy,
        json_output=namespace.json_output,
        no_policy=namespace.no_policy,
        write_policy=namespace.write_policy,
    )


def _load_policy(path: Path) -> CodingStandardPolicy:
    payload = cast(object, json.loads(path.read_text(encoding="utf-8")))
    return coding_standard_policy_from_json(payload)


def _text_report(result: CodingStandardAuditResult) -> str:
    code_counts: Counter[str] = Counter()
    for finding, count in result.findings.items():
        code_counts[finding.code] += count
    lines = [
        "Python coding standard audit: " + ("passed" if result.passed else "failed"),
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
    return (
        "{\n"
        '  "schema_version": 1,\n'
        '  "findings": [\n'
        f"{encoded_rows}\n"
        "  ]\n"
        "}\n"
    )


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
    result = audit_python_coding_standard(_ROOT, policy=policy)
    if arguments.write_policy is not None:
        _ = arguments.write_policy.write_text(
            _policy_json(result),
            encoding="utf-8",
        )
    if arguments.json_output:
        _ = print(
            json.dumps(result.as_json(), ensure_ascii=False, indent=2, sort_keys=True)
        )
    else:
        _ = print(_text_report(result))
    return 0 if result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
