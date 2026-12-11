"""Audit MIR write boundaries for HIR semantic fields."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
from typing import override

__all__: list[str] = ["HIR_SEMANTIC_FIELDS", "HIRWriteFinding", "audit_mir_hir_writes"]

HIR_SEMANTIC_FIELDS = frozenset({"resolved_type", "resolved_def"})
_ALLOWED_SYNTHETIC_WRITES: dict[tuple[str, str], frozenset[str]] = {
    ("cyc/mir/match_control_flow.py", "_lower_match_case_condition"): frozenset(
        {"resolved_type", "resolved_def"}
    ),
    (
        "cyc/mir/match_pattern_literal_and_tuple_conditions.py",
        "_lower_literal_pattern_condition",
    ): frozenset({"resolved_type"}),
    ("cyc/mir/lvalues.py", "_lower_slice_field"): frozenset({"resolved_type"}),
    ("cyc/mir/lvalues.py", "_lower_slice_bool_field"): frozenset({"resolved_type"}),
    (
        "cyc/mir/exception_raise_object_construction.py",
        "_zero_cost_builtin_throw_helper_message",
    ): frozenset({"resolved_type"}),
    (
        "cyc/mir/call_ordered_args.py",
        "_emit_raise_type_error",
    ): frozenset({"resolved_type"}),
}


@dataclass(frozen=True, slots=True)
class HIRWriteFinding:
    """Describe an unregistered write to an HIR semantic field."""

    path: str
    line: int
    function: str
    field: str


def audit_mir_hir_writes(root: Path) -> tuple[HIRWriteFinding, ...]:
    """Scan MIR/codegen and allow only registered synthetic-node initializations."""

    findings: list[HIRWriteFinding] = []
    for stage in (root / "cyc/mir", root / "cyc/codegen"):
        for path in sorted(stage.rglob("*.py")):
            relative = path.relative_to(root).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

            class Visitor(ast.NodeVisitor):
                """Represent tooling-layer Visitor data or behavior."""

                def __init__(self, module_path: str) -> None:
                    self.module_path: str = module_path
                    self.function_stack: list[str] = []

                def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
                    self.function_stack.append(node.name)
                    self.generic_visit(node)
                    _ = self.function_stack.pop()

                @override
                def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
                    """Visit a synchronous function and record its semantic field writes."""
                    self._visit_function(node)

                @override
                def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
                    """Visit an async function and record its semantic field writes."""
                    self._visit_function(node)

                @override
                def visit_Assign(self, node: ast.Assign) -> None:
                    """Provide the tooling-layer visit_Assign operation."""
                    self._record_targets(node.targets, node.lineno)
                    self.generic_visit(node)

                @override
                def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
                    """Provide the tooling-layer visit_AnnAssign operation."""
                    self._record_targets([node.target], node.lineno)
                    self.generic_visit(node)

                def _record_targets(self, targets: list[ast.expr], line: int) -> None:
                    function = self.function_stack[-1] if self.function_stack else "<module>"
                    allowed = _ALLOWED_SYNTHETIC_WRITES.get(
                        (self.module_path, function), frozenset()
                    )
                    for target in targets:
                        if (
                            not isinstance(target, ast.Attribute)
                            or target.attr not in HIR_SEMANTIC_FIELDS
                        ):
                            continue
                        if target.attr not in allowed:
                            findings.append(
                                HIRWriteFinding(self.module_path, line, function, target.attr)
                            )

            Visitor(relative).visit(tree)
    return tuple(sorted(findings, key=lambda item: (item.path, item.line, item.field)))
