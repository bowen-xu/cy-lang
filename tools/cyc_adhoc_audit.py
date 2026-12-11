"""AST inventory and baseline validation for Cy compiler ad hoc contracts."""

from __future__ import annotations

import ast
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast, override

from tools.python_source_inventory import (
    default_generated_source_manifest,
    iter_python_sources,
    load_generated_source_manifest,
)

__all__: list[str] = [
    "AdhocAuditBaseline",
    "AdhocAuditFinding",
    "AdhocAuditResult",
    "audit_cyc_adhoc_contracts",
    "baseline_from_json",
]


_TYPE_IDENTITY_HINTS: Final[tuple[str, ...]] = (
    "actual",
    "annotation",
    "binding",
    "declared",
    "expected",
    "func_type",
    "hir_type",
    "inferred",
    "member",
    "required",
    "target_type",
    "type",
    "typ",
)
_DYNAMIC_HIR_METADATA: Final[frozenset[str]] = frozenset(
    {
        "_builtin_module",
        "_call_fallback",
        "_class_member_order",
        "_imported_dependency",
        "_module_order",
        "_origin_module_name",
        "_resolved_import_modules",
        "_resolved_imports",
        "_resolved_modules",
        "_typeflow_report_modules",
        "_typeflow_return_bootstrap_result",
        "_variant_method_cases",
    }
)
_REPOSITORY_ROOT: Final[Path] = Path(__file__).resolve().parents[1]
_REPOSITORY_MANIFEST = default_generated_source_manifest(_REPOSITORY_ROOT)
_SAFETY_CRITICAL_CAPABILITIES: Final[frozenset[str]] = frozenset(
    {
        "_assignment_targets_with_resolved_setitem",
        "_call_has_runtime_kwargs_unpack",
        "_callable_storage_abi_for_clean_signature",
        "_canonical_type",
        "_cleanup_range_has_effect",
        "_complete_call_args",
        "_expr_is_legacy_callable_boundary_source",
        "_expr_lowers_to_clean_callable",
        "_function_is_unsupported_exception_abi_boundary",
        "_function_may_unwind_in_zero_cost_context",
        "_function_supports_zero_cost_fast_path",
        "_lowered_function_name",
        "_type_needs_cleanup",
        "_type_object_constructor_call_needs_owned_arg_cleanup",
        "_uses_zero_cost_exceptions",
        "_zero_cost_function_needs_cleanup",
        "_zero_cost_remaining_cleanup_unwind_label",
    }
)
_SEMANTIC_EXCEPTION_ROOTS: Final[tuple[str, ...]] = (
    "cyc/hir/_overload_resolution.py",
    "cyc/hir/semantic_analysis/",
)


@dataclass(frozen=True, slots=True)
class AdhocAuditFinding:
    """A locatable, classifiable ad hoc contract inventory entry."""

    rule: str
    path: str
    line: int
    scope: str
    snippet: str

    def as_json(self) -> dict[str, object]:
        """Return a stable JSON representation."""

        return {
            "rule": self.rule,
            "path": self.path,
            "line": self.line,
            "scope": self.scope,
            "snippet": self.snippet,
        }


@dataclass(frozen=True, slots=True)
class AdhocAuditBaseline:
    """Allowed inventory upper bounds keyed by rule/path."""

    schema_version: int
    reasons: Mapping[str, str]
    path_counts: Mapping[str, Mapping[str, int]]


@dataclass(frozen=True, slots=True)
class AdhocAuditResult:
    """Inventory scan results and new entries relative to the baseline."""

    findings: tuple[AdhocAuditFinding, ...]
    violations: tuple[str, ...]
    resolved_counts: Mapping[str, int]

    @property
    def passed(self) -> bool:
        """Return whether the current inventory does not exceed the baseline."""

        return not self.violations

    def rule_counts(self) -> dict[str, int]:
        """Summarize the current count for each rule."""

        return dict(sorted(Counter(item.rule for item in self.findings).items()))

    def path_counts(self) -> dict[str, dict[str, int]]:
        """Summarize current counts by rule and file."""

        grouped: dict[str, Counter[str]] = defaultdict(Counter)
        for finding in self.findings:
            grouped[finding.rule][finding.path] += 1
        return {rule: dict(sorted(counts.items())) for rule, counts in sorted(grouped.items())}


class _AdhocContractVisitor(ast.NodeVisitor):
    """Identify fragile contracts listed in the plan within a single Python module."""

    def __init__(self, *, path: str, source: str) -> None:
        self._path: str = path
        self._source: str = source
        self._parents: dict[ast.AST, ast.AST] = {}
        self._scope: list[str] = ["<module>"]
        self.findings: list[AdhocAuditFinding] = []

    def scan(self, tree: ast.AST) -> tuple[AdhocAuditFinding, ...]:
        """Scan the syntax tree after establishing parent relationships."""

        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                self._parents[child] = parent
        self.visit(tree)
        return tuple(self.findings)

    @override
    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        """Provide the tool-layer visit_ClassDef operation."""
        self._scope.append(node.name)
        self.generic_visit(node)
        _ = self._scope.pop()

    @override
    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        """Provide the tool-layer visit_FunctionDef operation."""
        self._record_known_special_case(node)
        self._scope.append(node.name)
        self.generic_visit(node)
        _ = self._scope.pop()

    @override
    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        """Provide the tool-layer visit_AsyncFunctionDef operation."""
        self._scope.append(node.name)
        self.generic_visit(node)
        _ = self._scope.pop()

    @override
    def visit_Call(self, node: ast.Call) -> None:
        """Provide the tool-layer visit_Call operation."""
        self._record_repr_contract(node)
        self._record_llvm_type_string_contract(node)
        self._record_dynamic_metadata_lookup(node)
        self._record_capability_fallback(node)
        self._record_mangled_name_parse(node)
        self._record_native_error_text(node)
        self.generic_visit(node)

    @override
    def visit_Attribute(self, node: ast.Attribute) -> None:
        """Provide the tool-layer visit_Attribute operation."""
        if node.attr in _DYNAMIC_HIR_METADATA and isinstance(node.ctx, ast.Load):
            self._record("dynamic_hir_metadata_read", node)
        self.generic_visit(node)

    @override
    def visit_Assign(self, node: ast.Assign) -> None:
        """Provide the tool-layer visit_Assign operation."""
        for target in node.targets:
            self._record_metadata_target(target, node)
        self.generic_visit(node)

    @override
    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        """Provide the tool-layer visit_AnnAssign operation."""
        self._record_metadata_target(node.target, node)
        self.generic_visit(node)

    @override
    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        """Provide the tool-layer visit_ExceptHandler operation."""
        if self._is_semantic_exception_path() and _exception_name(node.type) == "Exception":
            self._record("broad_semantic_exception", node)
        self.generic_visit(node)

    def _record_repr_contract(self, node: ast.Call) -> None:
        if not _is_name_call(node, "repr") or not node.args:
            return
        argument_text = ast.unparse(node.args[0]).lower()
        if not any(hint in argument_text for hint in _TYPE_IDENTITY_HINTS):
            return
        ancestors = tuple(self._ancestors(node, limit=4))
        if any(isinstance(ancestor, ast.Compare) for ancestor in ancestors):
            rule = "repr_type_semantic_decision"
        elif any(_is_named_call(ancestor, {"abi_identity_hash", "hash"}) for ancestor in ancestors):
            rule = "repr_type_abi_identity"
        else:
            rule = "repr_type_diagnostic_or_key"
        self._record(rule, node)

    def _record_llvm_type_string_contract(self, node: ast.Call) -> None:
        if not _is_name_call(node, "str") or not node.args:
            return
        argument_text = ast.unparse(node.args[0]).lower()
        is_explicit_llvm_type = "llvm" in argument_text and "type" in argument_text
        is_codegen_type = self._path.startswith("cyc/codegen/") and (
            "type" in argument_text or "typ" in argument_text
        )
        if not is_explicit_llvm_type and not is_codegen_type:
            return
        ancestors = tuple(self._ancestors(node, limit=4))
        rule = (
            "str_llvm_type_semantic_decision"
            if any(isinstance(ancestor, ast.Compare) for ancestor in ancestors)
            else "str_llvm_type_diagnostic_or_key"
        )
        self._record(rule, node)

    def _record_dynamic_metadata_lookup(self, node: ast.Call) -> None:
        if not (_is_name_call(node, "getattr") or _is_name_call(node, "hasattr")):
            return
        if len(node.args) < 2:
            return
        attribute = node.args[1]
        if (
            isinstance(attribute, ast.Constant)
            and isinstance(attribute.value, str)
            and attribute.value in _DYNAMIC_HIR_METADATA
        ):
            self._record("dynamic_hir_metadata_read", node)

    def _record_capability_fallback(self, node: ast.Call) -> None:
        if not _is_name_call(node, "getattr") or len(node.args) < 3:
            return
        receiver, attribute, fallback = node.args[:3]
        if not isinstance(receiver, ast.Name) or receiver.id != "self":
            return
        if not isinstance(attribute, ast.Constant) or not isinstance(attribute.value, str):
            return
        is_lambda_fallback = isinstance(fallback, ast.Lambda)
        is_critical_default = (
            attribute.value in _SAFETY_CRITICAL_CAPABILITIES
            and isinstance(fallback, ast.Constant)
            and fallback.value in {None, False}
        )
        if not attribute.value.startswith("_") or not (is_lambda_fallback or is_critical_default):
            return
        self._record("silent_capability_fallback", node)

    def _record_mangled_name_parse(self, node: ast.Call) -> None:
        if not isinstance(node.func, ast.Attribute) or node.func.attr not in {
            "startswith",
            "endswith",
        }:
            return
        if not node.args:
            return
        argument = ast.unparse(node.args[0])
        if "__" not in argument and "print__va_" not in argument:
            return
        if self._path == "cyc/support_runtime_policy.py":
            self._record("raw_abi_symbol_namespace_boundary", node)
            return
        if self._path == "cyc/mir/globals.py":
            self._record("reserved_source_name_policy", node)
            return
        self._record("mangled_name_semantic_parse", node)

    def _record_native_error_text(self, node: ast.Call) -> None:
        if self._path != "cyc/codegen/native_ir_provider.py":
            return
        if not _is_name_call(node, "str") or not node.args:
            return
        parent = self._parents.get(node)
        if isinstance(parent, ast.Compare) and any(
            isinstance(comparator, ast.Constant) and isinstance(comparator.value, str)
            for comparator in (parent.left, *parent.comparators)
        ):
            self._record("native_error_message_parse", parent)

    def _record_metadata_target(self, target: ast.AST, owner: ast.AST) -> None:
        for child in ast.walk(target):
            if isinstance(child, ast.Attribute) and child.attr in _DYNAMIC_HIR_METADATA:
                self._record("dynamic_hir_metadata_write", owner)

    def _record_known_special_case(self, node: ast.FunctionDef) -> None:
        if (
            self._path == "cyc/hir/canonicalize.py"
            and node.name == "_try_rewrite_identity_base_cases"
        ):
            self._record("benchmark_shape_canonicalization", node)
        if self._path == "cyc/codegen/eh.py" and node.name == "_inject_function_personality":
            self._record("llvm_text_personality_fallback", node)

    def _record(self, rule: str, node: ast.AST) -> None:
        snippet = ast.get_source_segment(self._source, node) or ast.unparse(node)
        self.findings.append(
            AdhocAuditFinding(
                rule=rule,
                path=self._path,
                line=_ast_node_line(node),
                scope=".".join(self._scope),
                snippet=" ".join(snippet.split())[:240],
            )
        )

    def _ancestors(self, node: ast.AST, *, limit: int) -> Iterator[ast.AST]:
        current = node
        for _ in range(limit):
            parent = self._parents.get(current)
            if parent is None:
                return
            yield parent
            current = parent

    def _is_semantic_exception_path(self) -> bool:
        return any(
            self._path == root or self._path.startswith(root) for root in _SEMANTIC_EXCEPTION_ROOTS
        )


def _ast_node_line(node: ast.AST) -> int:
    """Read the source line number of an ad hoc audit node."""
    if isinstance(node, ast.Module):
        return 1
    return cast(ast.expr | ast.stmt, node).lineno


def audit_cyc_adhoc_contracts(
    root: Path,
    *,
    baseline: AdhocAuditBaseline | None = None,
) -> AdhocAuditResult:
    """Scan hand-written Python under `cyc/` and optionally validate the inventory baseline."""

    findings: list[AdhocAuditFinding] = []
    for path in _python_sources(root):
        relative = path.relative_to(root).as_posix()
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=relative)
        findings.extend(_AdhocContractVisitor(path=relative, source=source).scan(tree))
    ordered = tuple(
        sorted(findings, key=lambda item: (item.rule, item.path, item.line, item.scope))
    )
    if baseline is None:
        return AdhocAuditResult(ordered, (), {})
    violations, resolved = _compare_with_baseline(ordered, baseline)
    return AdhocAuditResult(ordered, violations, resolved)


def baseline_from_json(payload: Mapping[str, object]) -> AdhocAuditBaseline:
    """Parse a versioned JSON baseline."""

    schema_version = payload.get("schema_version")
    if not isinstance(schema_version, int):
        raise TypeError("ad hoc audit baseline schema_version must be an integer")
    if schema_version != 1:
        raise ValueError(f"unsupported ad hoc audit baseline schema: {schema_version}")
    raw_rules = payload.get("rules")
    if not isinstance(raw_rules, Mapping):
        raise TypeError("ad hoc audit baseline requires a rules mapping")
    reasons: dict[str, str] = {}
    path_counts: dict[str, dict[str, int]] = {}
    typed_rules = cast(Mapping[object, object], raw_rules)
    for rule, raw_entry in typed_rules.items():
        if not isinstance(rule, str) or not isinstance(raw_entry, Mapping):
            raise TypeError("ad hoc audit rule entries must be mappings")
        typed_entry = cast(Mapping[object, object], raw_entry)
        reason = typed_entry.get("reason")
        raw_counts = typed_entry.get("path_counts")
        if not isinstance(reason, str) or not isinstance(raw_counts, Mapping):
            raise TypeError(f"invalid ad hoc audit baseline entry: {rule}")
        reasons[rule] = reason
        typed_counts = cast(Mapping[object, object], raw_counts)
        rule_counts: dict[str, int] = {}
        for path, count in typed_counts.items():
            if not isinstance(path, str) or not isinstance(count, int):
                raise TypeError(f"invalid ad hoc audit path count: {rule}")
            rule_counts[path] = count
        path_counts[rule] = rule_counts
    return AdhocAuditBaseline(schema_version, reasons, path_counts)


def _python_sources(root: Path) -> Iterable[Path]:
    manifest_path = root / "tools" / "generated_source_manifest.json"
    manifest = (
        load_generated_source_manifest(manifest_path)
        if manifest_path.is_file()
        else _REPOSITORY_MANIFEST
    )
    yield from iter_python_sources(
        root,
        source_roots=("cyc",),
        manifest=manifest,
    )


def _compare_with_baseline(
    findings: tuple[AdhocAuditFinding, ...],
    baseline: AdhocAuditBaseline,
) -> tuple[tuple[str, ...], dict[str, int]]:
    current: dict[str, Counter[str]] = defaultdict(Counter)
    for finding in findings:
        current[finding.rule][finding.path] += 1

    violations: list[str] = []
    resolved: dict[str, int] = {}
    all_rules = set(current) | set(baseline.path_counts)
    for rule in sorted(all_rules):
        allowed = baseline.path_counts.get(rule, {})
        observed = current.get(rule, Counter())
        if rule not in baseline.path_counts and observed:
            violations.append(f"new rule without baseline: {rule}")
        for path, count in sorted(observed.items()):
            limit = allowed.get(path)
            if limit is None:
                violations.append(f"{rule}: new path {path} has {count} finding(s)")
            elif count > limit:
                violations.append(f"{rule}: {path} grew from {limit} to {count}")
        resolved_count = sum(allowed.values()) - sum(
            min(count, allowed.get(path, 0)) for path, count in observed.items()
        )
        if resolved_count > 0:
            resolved[rule] = resolved_count
    return tuple(violations), dict(sorted(resolved.items()))


def _is_name_call(node: ast.Call, name: str) -> bool:
    return isinstance(node.func, ast.Name) and node.func.id == name


def _is_named_call(node: ast.AST, names: set[str]) -> bool:
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in names


def _exception_name(node: ast.expr | None) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None
