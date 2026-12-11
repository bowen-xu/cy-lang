"""Emit an audit of TypeFlow engine method dependencies and recursive responsibility closures."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from tools.typeflow_method_dependency_audit import audit_typeflow_method_dependencies

__all__: list[str] = ["main"]


class _Arguments(argparse.Namespace):
    """Declare command-line parsing results."""

    def __init__(self) -> None:
        super().__init__()
        self.root: Path = Path()
        self.as_json: bool = False


def main(argv: list[str] | None = None) -> int:
    """Run the TypeFlow method dependency audit."""

    parser = argparse.ArgumentParser(description=__doc__)
    _ = parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    _ = parser.add_argument("--json", action="store_true", dest="as_json")
    namespace = parser.parse_args(argv, namespace=_Arguments())
    result = audit_typeflow_method_dependencies(namespace.root.resolve())
    if namespace.as_json:
        print(json.dumps(result.as_json(), ensure_ascii=False, indent=2, sort_keys=True))
    else:
        summary = result.as_json()["summary"]
        print(f"TypeFlow method dependency audit: {summary}")
        for members in result.recursive_sccs:
            print(f"  recursive SCC ({len(members)}): {', '.join(members)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
