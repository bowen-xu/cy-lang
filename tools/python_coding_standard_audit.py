"""Structured style and standard audit for hand-written compiler Python code."""

from __future__ import annotations

import ast
import io
import re
import tokenize
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast, override

from tools.python_source_inventory import (
    COMPILER_SOURCE_ROOTS,
    GeneratedSourceManifest,
    iter_python_sources,
    module_name_for_path,
)

__all__: list[str] = [
    "CodingStandardAuditResult",
    "CodingStandardFinding",
    "CodingStandardPolicy",
    "audit_python_coding_standard",
    "coding_standard_policy_from_json",
]


_COMPILER_SOURCE_ROOTS: Final[tuple[str, ...]] = COMPILER_SOURCE_ROOTS
_DYNAMIC_CALL_NAMES: Final[frozenset[str]] = frozenset({"getattr", "hasattr", "setattr"})
_BROAD_EXCEPTION_NAMES: Final[frozenset[str]] = frozenset({"BaseException", "Exception"})
_MUTABLE_DEFAULT_CONSTRUCTORS: Final[frozenset[str]] = frozenset({"dict", "list", "set"})
_TOOL_IGNORE_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"(?:type\s*:\s*ignore|pyright\s*:\s*(?:ignore|report\w+\s*=)|" + r"ruff\s*:\s*noqa|noqa\b)",
    re.IGNORECASE,
)
_CHINESE_CHARACTER_PATTERN: Final[re.Pattern[str]] = re.compile(r"[\u3400-\u9fff]")


@dataclass(frozen=True, order=True, slots=True)
class CodingStandardFinding:
    """Represent a Python standard violation with stable location semantics."""

    code: str
    module: str
    scope: str
    detail: str

    def as_json(self, *, count: int) -> dict[str, object]:
        """Return a stable JSON object with occurrence counts."""

        return {
            "code": self.code,
            "module": self.module,
            "scope": self.scope,
            "detail": self.detail,
            "count": count,
        }


@dataclass(frozen=True, slots=True)
class CodingStandardPolicy:
    """Record coding-standard issues allowed during migration and their maximum occurrence counts."""

    schema_version: int
    allowed: Mapping[CodingStandardFinding, int]


@dataclass(frozen=True, slots=True)
class CodingStandardAuditResult:
    """Summarize the current standard-issue inventory and new issues relative to policy."""

    module_count: int
    findings: Mapping[CodingStandardFinding, int]
    violations: tuple[str, ...]

    @property
    def passed(self) -> bool:
        """Report whether the current code does not increase coding-standard debt."""

        return not self.violations

    def as_json(self) -> dict[str, object]:
        """Return a stable, machine-readable full audit report."""

        ordered_findings = sorted(self.findings.items())
        return {
            "passed": self.passed,
            "summary": {
                "module_count": self.module_count,
                "finding_kind_count": len(ordered_findings),
                "finding_count": sum(self.findings.values()),
            },
            "findings": [finding.as_json(count=count) for finding, count in ordered_findings],
            "violations": list(self.violations),
        }


def coding_standard_policy_from_json(payload: object) -> CodingStandardPolicy:
    """Construct a Python coding-standard policy from parsed JSON.

    Args:
        payload: Root policy object returned by `json.loads()`.

    Returns:
        Structurally validated coding-standard policy.

    Raises:
        TypeError: If the policy root object or a finding field has an invalid type.
        ValueError: If the policy structure or schema version is unsupported.
    """

    if not isinstance(payload, dict):
        raise TypeError("Python coding standard policy root must be an object")
    policy_mapping = cast(Mapping[str, object], payload)
    schema_version = policy_mapping.get("schema_version")
    if schema_version != 1:
        raise ValueError(f"unsupported Python coding standard policy schema: {schema_version!r}")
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
    source_roots: Sequence[str] = _COMPILER_SOURCE_ROOTS,
    manifest: GeneratedSourceManifest | None = None,
) -> CodingStandardAuditResult:
    """Scan hand-written compiler Python modules and check against the coding-standard debt baseline.

    Args:
        root: Repository root directory.
        policy: Issues allowed during migration; generates an inventory only when `None`.

    Returns:
        Report of current issue counts and violations relative to policy.
    """

    active_manifest = manifest
    module_paths = {
        module_name_for_path(root, path): path
        for path in iter_python_sources(
            root,
            source_roots=source_roots,
            manifest=active_manifest,
        )
    }
    findings: Counter[CodingStandardFinding] = Counter()
    for module, path in module_paths.items():
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        visitor = _CodingStandardVisitor(module=module, source=source)
        visitor.visit(tree)
        findings.update(visitor.findings)
        findings.update(_line_width_findings(module, source))
        findings.update(_tool_ignore_findings(module, source))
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
            raise ValueError("compact Python coding standard findings require five values")
        code, module, scope, detail, count = finding_values
        return _validated_finding(code, module, scope, detail, count)
    if not isinstance(payload, dict):
        raise TypeError("Python coding standard finding entries must be objects or lists")
    finding_mapping = cast(Mapping[str, object], payload)
    fields = tuple(finding_mapping.get(name) for name in ("code", "module", "scope", "detail"))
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
        raise ValueError("Python coding standard finding count must be a positive integer")
    typed_fields = cast(tuple[str, str, str, str], fields)
    return CodingStandardFinding(*typed_fields), count


def _line_width_findings(
    module: str,
    source: str,
) -> Counter[CodingStandardFinding]:
    source_lines = source.splitlines()
    tool_directive_exemptions = _tool_directive_width_exemptions(
        source,
        source_lines,
    )
    count = sum(
        len(line) > 100 and line_number not in tool_directive_exemptions
        for line_number, line in enumerate(source_lines, start=1)
    )
    if not count:
        return Counter()
    return Counter({CodingStandardFinding("line-too-long", module, "<module>", ">100"): count})


def _tool_directive_width_exemptions(
    source: str,
    source_lines: Sequence[str],
) -> frozenset[int]:
    """Return line numbers that exceed the line-length limit solely due to compliance tool directives."""

    exemptions: set[int] = set()
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    for token in tokens:
        if token.type != tokenize.COMMENT:
            continue
        match = _TOOL_IGNORE_PATTERN.search(token.string)
        if match is None:
            continue
        line_number = token.start[0]
        marker = _normalized_ignore_marker(match.group(0))
        code_prefix = source_lines[line_number - 1][: token.start[1]].rstrip()
        if (
            len(code_prefix) <= 100
            and not _tool_ignore_is_broad(marker, token.string)
            and _tool_ignore_has_chinese_reason(
                source_lines,
                line_number=line_number,
                comment=token.string,
            )
        ):
            exemptions.add(line_number)
    return frozenset(exemptions)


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
    """Extract stably comparable Python structural standard issues."""

    def __init__(self, *, module: str, source: str) -> None:
        self._module: str = module
        self._source: str = source
        self._scope: list[str] = []
        self._scope_kinds: list[str] = []
        self._exception_handler_depth: int = 0
        self.findings: Counter[CodingStandardFinding] = Counter()

    # ast.NodeVisitor relies on fixed method names for type dispatch and cannot use plain snake_case.
    @override
    def visit_Module(self, node: ast.Module) -> None:
        """Audit module-level exports, docstrings, and child nodes."""
        all_assignments = tuple(
            statement for statement in node.body if _is_all_assignment(statement)
        )
        if not all_assignments:
            self._add("missing-all", "__all__")
        for assignment in all_assignments:
            exports = _all_export_names(assignment)
            if exports is None:
                self._add("nonliteral-all", "__all__")
                continue
            for export in exports:
                if _is_private_name(export):
                    self._add("private-name-in-all", export)
        if ast.get_docstring(node, clean=False) is None:
            self._add("missing-public-docstring", "<module>")
        self._check_docstring_style(node, "<module>")
        self._visit_body(node.body)

    @override
    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        """Audit class docstrings and continue traversal within the class scope."""
        self._scope.append(node.name)
        self._scope_kinds.append("class")
        if _is_public_name(node.name) and ast.get_docstring(node, clean=False) is None:
            self._add("missing-public-docstring", node.name)
        self._check_docstring_style(node, node.name)
        exception_handler_depth = self._exception_handler_depth
        self._exception_handler_depth = 0
        self._visit_body(node.body)
        self._exception_handler_depth = exception_handler_depth
        _ = self._scope_kinds.pop()
        _ = self._scope.pop()

    @override
    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        """Audit the signature, docstring, and body of a synchronous function."""
        self._visit_function(node)

    @override
    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        """Audit the signature, docstring, and body of an asynchronous function."""
        self._visit_function(node)

    @override
    def visit_Call(self, node: ast.Call) -> None:
        """Record dynamic attribute calls and continue checking call arguments."""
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
        """Record direct access to dynamic object dictionaries."""
        if node.attr == "__dict__":
            self._add("dynamic-dunder-dict", "__dict__")
        self.generic_visit(node)

    @override
    def visit_Assign(self, node: ast.Assign) -> None:
        """Check whether a plain assignment writes to an external object's private field."""
        for target in node.targets:
            self._check_external_private_attribute_write(target)
        self.generic_visit(node)

    @override
    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        """Check whether an annotated assignment writes to an external object's private field."""
        self._check_external_private_attribute_write(node.target)
        self.generic_visit(node)

    @override
    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        """Check whether an augmented assignment writes to an external object's private field."""
        self._check_external_private_attribute_write(node.target)
        self.generic_visit(node)

    @override
    def visit_Import(self, node: ast.Import) -> None:
        """Record cross-module dependencies that import private module paths."""
        for alias in node.names:
            if _module_path_has_private_segment(alias.name):
                self._add("cross-module-private-module-import", alias.name)

    @override
    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        """Check private modules, star imports, and Any boundaries in from-imports."""
        imported_module = node.module or "." * node.level
        if node.module is not None and _module_path_has_private_segment(node.module):
            self._add("cross-module-private-module-import", node.module)
        for alias in node.names:
            if alias.name == "*":
                self._add("star-import", imported_module)
                continue
            if node.module == "typing" and alias.name == "Any":
                self._add("typing-any-import", "typing.Any")
            if _is_private_name(alias.name):
                self._add(
                    "cross-module-private-import",
                    f"{imported_module}:{alias.name}",
                )

    @override
    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        """Check caught exception types and traverse controlled exception handler bodies."""
        if node.type is None:
            self._add("bare-except", "except:")
        elif _exception_type_names(node.type) & _BROAD_EXCEPTION_NAMES:
            self._add("broad-exception-catch", _exception_type_detail(node.type))
        if _exception_handler_is_silent(node):
            self._add("silent-exception-handler", "pass")
        self._exception_handler_depth += 1
        self._visit_body(node.body)
        self._exception_handler_depth -= 1

    @override
    def visit_Raise(self, node: ast.Raise) -> None:
        """Continue checking dynamic access within raise expressions."""
        if self._exception_handler_depth and node.exc is not None and node.cause is None:
            self._add("unlinked-exception-raise", "raise-without-from")
        self.generic_visit(node)

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        is_public_api = _is_public_name(node.name) and (
            not self._scope_kinds or self._scope_kinds[-1] == "class"
        )
        self._scope.append(node.name)
        self._scope_kinds.append("function")
        missing_parameters = _missing_parameter_annotations(node.args)
        if missing_parameters:
            self._add("missing-parameter-annotation", ",".join(missing_parameters))
        mutable_defaults = _mutable_default_parameter_names(node.args)
        if mutable_defaults:
            self._add("mutable-default-argument", ",".join(mutable_defaults))
        if node.returns is None:
            self._add("missing-return-annotation", node.name)
        if is_public_api and ast.get_docstring(node, clean=False) is None:
            self._add("missing-public-docstring", node.name)
        self._check_docstring_style(node, node.name)
        exception_handler_depth = self._exception_handler_depth
        self._exception_handler_depth = 0
        self._visit_body(node.body)
        self._exception_handler_depth = exception_handler_depth
        _ = self._scope_kinds.pop()
        _ = self._scope.pop()

    def _visit_body(self, body: Sequence[ast.stmt]) -> None:
        docstring_statement = body[0] if body and _is_string_expression(body[0]) else None
        for statement in body:
            if _is_string_expression(statement) and statement is not docstring_statement:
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
            if not _is_private_name(attribute.attr):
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
            attribute for element in target.elts for attribute in _attribute_store_targets(element)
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
            isinstance(target, ast.Name) and target.id == "__all__" for target in statement.targets
        )
    return (
        isinstance(statement, ast.AnnAssign)
        and isinstance(statement.target, ast.Name)
        and statement.target.id == "__all__"
    )


def _all_export_names(statement: ast.stmt) -> tuple[str, ...] | None:
    value: ast.expr | None = None
    if isinstance(statement, (ast.AnnAssign, ast.Assign)):
        value = statement.value
    if not isinstance(value, (ast.List, ast.Tuple)):
        return None
    exports: list[str] = []
    for element in value.elts:
        if not isinstance(element, ast.Constant) or not isinstance(element.value, str):
            return None
        exports.append(element.value)
    return tuple(exports)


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


def _module_path_has_private_segment(module: str) -> bool:
    return any(_is_private_name(segment) for segment in module.split("."))


def _is_private_name(name: str) -> bool:
    return name.startswith("_") and not name.startswith("__")


def _mutable_default_parameter_names(arguments: ast.arguments) -> tuple[str, ...]:
    positional = [*arguments.posonlyargs, *arguments.args]
    positional_with_defaults = positional[len(positional) - len(arguments.defaults) :]
    mutable = [
        parameter.arg
        for parameter, default in zip(
            positional_with_defaults,
            arguments.defaults,
            strict=True,
        )
        if _is_mutable_default(default)
    ]
    mutable.extend(
        parameter.arg
        for parameter, default in zip(
            arguments.kwonlyargs,
            arguments.kw_defaults,
            strict=True,
        )
        if default is not None and _is_mutable_default(default)
    )
    return tuple(mutable)


def _is_mutable_default(expression: ast.expr) -> bool:
    if isinstance(
        expression,
        (ast.Dict, ast.DictComp, ast.List, ast.ListComp, ast.Set, ast.SetComp),
    ):
        return True
    return (
        isinstance(expression, ast.Call)
        and isinstance(expression.func, ast.Name)
        and expression.func.id in _MUTABLE_DEFAULT_CONSTRUCTORS
    )


def _exception_type_names(expression: ast.expr) -> frozenset[str]:
    if isinstance(expression, ast.Name):
        return frozenset({expression.id})
    if isinstance(expression, ast.Attribute):
        return frozenset({expression.attr})
    if isinstance(expression, ast.Tuple):
        return frozenset(
            name for element in expression.elts for name in _exception_type_names(element)
        )
    return frozenset()


def _exception_type_detail(expression: ast.expr) -> str:
    names = sorted(_exception_type_names(expression) & _BROAD_EXCEPTION_NAMES)
    return ",".join(names) or "broad-exception"


def _exception_handler_is_silent(node: ast.ExceptHandler) -> bool:
    if len(node.body) != 1:
        return False
    statement = node.body[0]
    return isinstance(statement, ast.Pass) or (
        isinstance(statement, ast.Expr)
        and isinstance(statement.value, ast.Constant)
        and statement.value.value is Ellipsis
    )


def _tool_ignore_findings(
    module: str,
    source: str,
) -> Counter[CodingStandardFinding]:
    findings: Counter[CodingStandardFinding] = Counter()
    source_lines = source.splitlines()
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    for token in tokens:
        if token.type != tokenize.COMMENT:
            continue
        match = _TOOL_IGNORE_PATTERN.search(token.string)
        if match is None:
            continue
        marker = _normalized_ignore_marker(match.group(0))
        if not _tool_ignore_has_chinese_reason(
            source_lines,
            line_number=token.start[0],
            comment=token.string,
        ):
            findings[
                CodingStandardFinding(
                    "unexplained-tool-ignore",
                    module,
                    "<module>",
                    marker,
                )
            ] += 1
        if _tool_ignore_is_broad(marker, token.string):
            findings[
                CodingStandardFinding(
                    "broad-tool-ignore",
                    module,
                    "<module>",
                    marker,
                )
            ] += 1
    return findings


def _tool_ignore_has_chinese_reason(
    source_lines: Sequence[str],
    *,
    line_number: int,
    comment: str,
) -> bool:
    if _CHINESE_CHARACTER_PATTERN.search(comment) is not None:
        return True
    previous_index = line_number - 2
    while previous_index >= 0:
        previous = source_lines[previous_index].strip()
        if not previous.startswith("#"):
            return False
        if _CHINESE_CHARACTER_PATTERN.search(previous) is not None:
            return True
        previous_index -= 1
    return False


def _normalized_ignore_marker(marker: str) -> str:
    lowered = " ".join(marker.lower().split())
    if lowered.startswith("type"):
        return "type: ignore"
    if lowered.startswith("pyright"):
        return "pyright"
    if lowered.startswith("ruff"):
        return "ruff: noqa"
    return "noqa"


def _tool_ignore_is_broad(marker: str, comment: str) -> bool:
    compact = comment.lower().replace(" ", "")
    if marker == "type: ignore":
        return "type:ignore[" not in compact
    if marker == "pyright":
        return "pyright:ignore[" not in compact
    if marker == "ruff: noqa":
        return True
    return re.search(r"noqa\s*:\s*[a-z]\d", comment, re.IGNORECASE) is None
