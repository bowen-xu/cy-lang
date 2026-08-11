"""编译器手写 Python 代码的结构化规范审计。"""

from __future__ import annotations

import ast
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast, override

__all__: list[str] = [
    "CodingStandardAuditResult",
    "CodingStandardFinding",
    "CodingStandardPolicy",
    "audit_python_coding_standard",
    "coding_standard_policy_from_json",
]


_COMPILER_PACKAGE_PATHS: Final[tuple[str, ...]] = (
    "cyc/hir",
    "cyc/mir",
    "cyc/codegen",
)
_DYNAMIC_CALL_NAMES: Final[frozenset[str]] = frozenset(
    {"getattr", "hasattr", "setattr"}
)


@dataclass(frozen=True, order=True, slots=True)
class CodingStandardFinding:
    """表示一种具有稳定位置语义的 Python 规范问题。"""

    code: str
    module: str
    scope: str
    detail: str

    def as_json(self, *, count: int) -> dict[str, object]:
        """返回带出现次数的稳定 JSON 对象。"""

        return {
            "code": self.code,
            "module": self.module,
            "scope": self.scope,
            "detail": self.detail,
            "count": count,
        }


@dataclass(frozen=True, slots=True)
class CodingStandardPolicy:
    """记录迁移期允许保留的规范问题及其最大出现次数。"""

    schema_version: int
    allowed: Mapping[CodingStandardFinding, int]


@dataclass(frozen=True, slots=True)
class CodingStandardAuditResult:
    """汇总当前规范库存和相对 policy 的新增问题。"""

    module_count: int
    findings: Mapping[CodingStandardFinding, int]
    violations: tuple[str, ...]

    @property
    def passed(self) -> bool:
        """报告当前代码是否未扩大规范债务。"""

        return not self.violations

    def as_json(self) -> dict[str, object]:
        """返回稳定、可机读的完整审计报告。"""

        ordered_findings = sorted(self.findings.items())
        return {
            "passed": self.passed,
            "summary": {
                "module_count": self.module_count,
                "finding_kind_count": len(ordered_findings),
                "finding_count": sum(self.findings.values()),
            },
            "findings": [
                finding.as_json(count=count) for finding, count in ordered_findings
            ],
            "violations": list(self.violations),
        }


def coding_standard_policy_from_json(payload: object) -> CodingStandardPolicy:
    """从已解析 JSON 构造 Python 规范 policy。

    Args:
        payload: `json.loads()` 返回的 policy 根对象。

    Returns:
        经过结构校验的规范 policy。

    Raises:
        TypeError: policy 根对象或 finding 字段类型错误。
        ValueError: policy 结构或 schema version 不受支持。
    """

    if not isinstance(payload, dict):
        raise TypeError("Python coding standard policy root must be an object")
    policy_mapping = cast(Mapping[str, object], payload)
    schema_version = policy_mapping.get("schema_version")
    if schema_version != 1:
        raise ValueError(
            f"unsupported Python coding standard policy schema: {schema_version!r}"
        )
    raw_findings = policy_mapping.get("findings")
    if not isinstance(raw_findings, list):
        raise TypeError("Python coding standard policy requires a findings list")
    allowed: dict[CodingStandardFinding, int] = {}
    for raw_finding in cast(list[object], raw_findings):
        finding, count = _finding_from_json(raw_finding)
        if finding in allowed:
            raise ValueError(f"duplicate Python coding standard finding: {finding!r}")
        allowed[finding] = count
    return CodingStandardPolicy(schema_version=1, allowed=allowed)


def audit_python_coding_standard(
    root: Path,
    *,
    policy: CodingStandardPolicy | None = None,
) -> CodingStandardAuditResult:
    """扫描编译器手写 Python 模块并核对规范债务基线。

    Args:
        root: 仓库根目录。
        policy: 迁移期允许保留的问题；为 `None` 时只生成库存。

    Returns:
        当前问题计数与相对 policy 的违规报告。
    """

    module_paths = _compiler_module_paths(root)
    findings: Counter[CodingStandardFinding] = Counter()
    for module, path in module_paths.items():
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        visitor = _CodingStandardVisitor(module=module, source=source)
        visitor.visit(tree)
        findings.update(visitor.findings)
        findings.update(_line_width_findings(module, source))
    violations = _policy_violations(findings, policy)
    return CodingStandardAuditResult(
        module_count=len(module_paths),
        findings=dict(findings),
        violations=violations,
    )


def _finding_from_json(payload: object) -> tuple[CodingStandardFinding, int]:
    if isinstance(payload, list):
        finding_values = cast(list[object], payload)
        if len(finding_values) != 5:
            raise ValueError(
                "compact Python coding standard findings require five values"
            )
        code, module, scope, detail, count = finding_values
        return _validated_finding(code, module, scope, detail, count)
    if not isinstance(payload, dict):
        raise TypeError(
            "Python coding standard finding entries must be objects or lists"
        )
    finding_mapping = cast(Mapping[str, object], payload)
    fields = tuple(
        finding_mapping.get(name) for name in ("code", "module", "scope", "detail")
    )
    count = finding_mapping.get("count")
    code, module, scope, detail = fields
    return _validated_finding(code, module, scope, detail, count)


def _validated_finding(
    code: object,
    module: object,
    scope: object,
    detail: object,
    count: object,
) -> tuple[CodingStandardFinding, int]:
    fields = (code, module, scope, detail)
    if not all(isinstance(value, str) for value in fields):
        raise ValueError("Python coding standard finding fields must be strings")
    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        raise ValueError(
            "Python coding standard finding count must be a positive integer"
        )
    typed_fields = cast(tuple[str, str, str, str], fields)
    return CodingStandardFinding(*typed_fields), count


def _compiler_module_paths(root: Path) -> dict[str, Path]:
    module_paths: dict[str, Path] = {}
    for relative_package in _COMPILER_PACKAGE_PATHS:
        package_root = root / relative_package
        if not package_root.is_dir():
            continue
        for path in sorted(package_root.rglob("*.py")):
            if "antlr" in path.parts:
                continue
            relative = path.relative_to(root).with_suffix("")
            parts = list(relative.parts)
            if parts[-1] == "__init__":
                _ = parts.pop()
            module_paths[".".join(parts)] = path
    return module_paths


def _line_width_findings(
    module: str,
    source: str,
) -> Counter[CodingStandardFinding]:
    count = sum(len(line) > 100 for line in source.splitlines())
    if not count:
        return Counter()
    return Counter(
        {CodingStandardFinding("line-too-long", module, "<module>", ">100"): count}
    )


def _policy_violations(
    findings: Mapping[CodingStandardFinding, int],
    policy: CodingStandardPolicy | None,
) -> tuple[str, ...]:
    if policy is None:
        return ()
    violations: list[str] = []
    for finding, current_count in sorted(findings.items()):
        allowed_count = policy.allowed.get(finding, 0)
        if current_count <= allowed_count:
            continue
        location = f"{finding.module}:{finding.scope}"
        message = f"new {finding.code}: {location} {finding.detail}"
        message += f" ({current_count}>{allowed_count})"
        violations.append(message)
    return tuple(violations)


class _CodingStandardVisitor(ast.NodeVisitor):
    """提取可稳定比较的 Python 结构规范问题。"""

    def __init__(self, *, module: str, source: str) -> None:
        self._module: str = module
        self._source: str = source
        self._scope: list[str] = []
        self._scope_kinds: list[str] = []
        self.findings: Counter[CodingStandardFinding] = Counter()

    # ast.NodeVisitor 依赖固定方法名执行类型分派，不能改成普通 snake_case。
    @override
    def visit_Module(self, node: ast.Module) -> None:
        if not any(_is_all_assignment(statement) for statement in node.body):
            self._add("missing-all", "__all__")
        if ast.get_docstring(node, clean=False) is None:
            self._add("missing-public-docstring", "<module>")
        self._check_docstring_style(node, "<module>")
        self._visit_body(node.body)

    @override
    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._scope.append(node.name)
        self._scope_kinds.append("class")
        if _is_public_name(node.name) and ast.get_docstring(node, clean=False) is None:
            self._add("missing-public-docstring", node.name)
        self._check_docstring_style(node, node.name)
        self._visit_body(node.body)
        _ = self._scope_kinds.pop()
        _ = self._scope.pop()

    @override
    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    @override
    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    @override
    def visit_Call(self, node: ast.Call) -> None:
        if (
            isinstance(node.func, ast.Name)
            and node.func.id in _DYNAMIC_CALL_NAMES
            and (node.func.id != "getattr" or len(node.args) >= 3)
        ):
            attribute = _string_literal(node.args[1]) if len(node.args) >= 2 else "*"
            self._add(f"dynamic-{node.func.id}", attribute or "*")
        self.generic_visit(node)

    @override
    def visit_Attribute(self, node: ast.Attribute) -> None:
        if node.attr == "__dict__":
            self._add("dynamic-dunder-dict", "__dict__")
        self.generic_visit(node)

    @override
    def visit_Assign(self, node: ast.Assign) -> None:
        for target in node.targets:
            self._check_external_private_attribute_write(target)
        self.generic_visit(node)

    @override
    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self._check_external_private_attribute_write(node.target)
        self.generic_visit(node)

    @override
    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        self._check_external_private_attribute_write(node.target)
        self.generic_visit(node)

    @override
    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module is None:
            return
        for alias in node.names:
            if node.module == "typing" and alias.name == "Any":
                self._add("typing-any-import", "typing.Any")
            if alias.name.startswith("_") and alias.name != "__all__":
                self._add("cross-module-private-import", f"{node.module}:{alias.name}")

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        is_public_api = _is_public_name(node.name) and (
            not self._scope_kinds or self._scope_kinds[-1] == "class"
        )
        self._scope.append(node.name)
        self._scope_kinds.append("function")
        missing_parameters = _missing_parameter_annotations(node.args)
        if missing_parameters:
            self._add("missing-parameter-annotation", ",".join(missing_parameters))
        if node.returns is None:
            self._add("missing-return-annotation", node.name)
        if is_public_api and ast.get_docstring(node, clean=False) is None:
            self._add("missing-public-docstring", node.name)
        self._check_docstring_style(node, node.name)
        self._visit_body(node.body)
        _ = self._scope_kinds.pop()
        _ = self._scope.pop()

    def _visit_body(self, body: Sequence[ast.stmt]) -> None:
        docstring_statement = (
            body[0] if body and _is_string_expression(body[0]) else None
        )
        for statement in body:
            if (
                _is_string_expression(statement)
                and statement is not docstring_statement
            ):
                self._add("standalone-string-comment", "string-expression")
            self.visit(statement)

    def _check_docstring_style(
        self,
        node: ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef,
        detail: str,
    ) -> None:
        if not node.body or not _is_string_expression(node.body[0]):
            return
        segment = ast.get_source_segment(self._source, node.body[0]) or ""
        stripped = segment.lstrip("rRuUbBfF")
        if stripped.startswith("'''"):
            self._add("triple-single-docstring", detail)

    def _check_external_private_attribute_write(self, target: ast.expr) -> None:
        for attribute in _attribute_store_targets(target):
            if not attribute.attr.startswith("_"):
                continue
            root_name = _attribute_root_name(attribute)
            if root_name in {"self", "cls"}:
                continue
            self._add("external-private-attribute-write", attribute.attr)

    def _add(self, code: str, detail: str) -> None:
        scope = ".".join(self._scope) or "<module>"
        self.findings[CodingStandardFinding(code, self._module, scope, detail)] += 1


def _missing_parameter_annotations(arguments: ast.arguments) -> tuple[str, ...]:
    parameters = [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]
    missing = [
        parameter.arg
        for parameter in parameters
        if parameter.arg not in {"self", "cls"} and parameter.annotation is None
    ]
    if arguments.vararg is not None and arguments.vararg.annotation is None:
        missing.append(f"*{arguments.vararg.arg}")
    if arguments.kwarg is not None and arguments.kwarg.annotation is None:
        missing.append(f"**{arguments.kwarg.arg}")
    return tuple(missing)


def _attribute_store_targets(target: ast.expr) -> tuple[ast.Attribute, ...]:
    if isinstance(target, ast.Attribute):
        return (target,)
    if isinstance(target, (ast.List, ast.Tuple)):
        return tuple(
            attribute
            for element in target.elts
            for attribute in _attribute_store_targets(element)
        )
    return ()


def _attribute_root_name(attribute: ast.Attribute) -> str | None:
    value: ast.expr = attribute.value
    while isinstance(value, ast.Attribute):
        value = value.value
    return value.id if isinstance(value, ast.Name) else None


def _is_all_assignment(statement: ast.stmt) -> bool:
    if isinstance(statement, ast.Assign):
        return any(
            isinstance(target, ast.Name) and target.id == "__all__"
            for target in statement.targets
        )
    return (
        isinstance(statement, ast.AnnAssign)
        and isinstance(statement.target, ast.Name)
        and statement.target.id == "__all__"
    )


def _is_public_name(name: str) -> bool:
    return not name.startswith("_")


def _is_string_expression(statement: ast.stmt) -> bool:
    return (
        isinstance(statement, ast.Expr)
        and isinstance(statement.value, ast.Constant)
        and isinstance(statement.value.value, str)
    )


def _string_literal(expression: ast.expr) -> str | None:
    if isinstance(expression, ast.Constant) and isinstance(expression.value, str):
        return expression.value
    return None
