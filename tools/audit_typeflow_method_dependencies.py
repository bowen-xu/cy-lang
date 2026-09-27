"""输出 TypeFlow engine 方法依赖与递归职责闭包审计。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from tools.typeflow_method_dependency_audit import audit_typeflow_method_dependencies

__all__: list[str] = ["main"]


class _Arguments(argparse.Namespace):
    """声明命令行解析结果。"""

    def __init__(self) -> None:
        super().__init__()
        self.root: Path = Path()
        self.as_json: bool = False


def main(argv: list[str] | None = None) -> int:
    """运行 TypeFlow 方法依赖审计。"""

    parser = argparse.ArgumentParser(description=__doc__)
    _ = parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[1]
    )
    _ = parser.add_argument("--json", action="store_true", dest="as_json")
    namespace = parser.parse_args(argv, namespace=_Arguments())
    result = audit_typeflow_method_dependencies(namespace.root.resolve())
    if namespace.as_json:
        print(
            json.dumps(result.as_json(), ensure_ascii=False, indent=2, sort_keys=True)
        )
    else:
        summary = result.as_json()["summary"]
        print(f"TypeFlow method dependency audit: {summary}")
        for members in result.recursive_sccs:
            print(f"  recursive SCC ({len(members)}): {', '.join(members)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
