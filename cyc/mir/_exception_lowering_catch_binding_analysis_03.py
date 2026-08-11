"""Exception lowering 的 catch_binding_analysis 职责分片 3。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirAssign,
    HirCrefType,
    HirFunction,
    HirNameRef,
    HirRefType,
    HirUnresolvedType,
    HirVarDecl,
)
from cyc.mir.exception_contract import ExceptBindingUseKind

class _ExceptionLoweringCatchBindingAnalysis03:
    """封装 catch_binding_analysis 相关的 zero-cost EH 行为。"""

    def _exception_record_param_payload_uses_match_type_guard(
        self,
        func: HirFunction,
        param,
        guarded_classes: set[str],
        visiting: set[tuple[int, str, tuple[str, ...]]],
    ) -> bool:
        if not self._is_exception_record_type(param.type_annotation or getattr(param, "resolved_type", None)):
            return False
        key = (id(func), param.name, tuple(sorted(guarded_classes)))
        if key in visiting:
            return True
        visiting.add(key)
        try:
            aliases = self._except_binding_alias_closure(param.name, getattr(func, "body", []) or [])
            record_names = {param.name, *aliases}
            ok, _has_payload, _terminates = self._statements_payload_field_uses_are_type_guarded(
                getattr(func, "body", []) or [],
                param.name,
                aliases,
                record_names,
                container_names=set(),
                guarded_classes=guarded_classes,
            )
            return ok
        finally:
            visiting.remove(key)

    def _expr_is_exception_record_name(self, expr, record_names: set[str]) -> bool:
        return isinstance(expr, HirNameRef) and expr.name in record_names

    def _expr_is_exception_record_view_expr(
        self,
        expr,
        record_names: set[str],
        container_names: set[str] | None = None,
    ) -> bool:
        if self._expr_is_exception_record_name(expr, record_names):
            return True
        source_name = self._exception_record_identity_call_source_name(expr)
        if source_name in record_names:
            return True
        return bool(container_names) and any(
            self._expr_is_exception_record_container_literal_index_path(expr, container_name)
            for container_name in container_names
        )

    def _hir_type_user_exception_class_name(self, typ) -> str | None:
        if isinstance(typ, (HirRefType, HirCrefType)):
            return self._hir_type_user_exception_class_name(typ.inner)
        if isinstance(typ, HirUnresolvedType) and typ.name in getattr(self, "_class_fields", {}):
            return typ.name
        return None

    def _except_binding_use_kind(
        self,
        name: str,
        body,
        caught_name: str | None = None,
        thrown_names: set[str] | None = None,
    ) -> ExceptBindingUseKind:
        payload_field_allowed = self._zero_cost_payload_field_allowed_for_catch_binding(
            caught_name,
            name,
            body,
            thrown_names,
        )
        record_view_aliases, ignored_invalid_aliases = self._except_binding_record_view_alias_info(
            name,
            body,
            payload_field_allowed=payload_field_allowed,
            direct_alias_payload_field_allowed=True,
        )
        use_kind = ExceptBindingUseKind.UNUSED
        statements = list(self._walk_statements(body))
        record_view_container_names: set[str] = set()
        for index, stmt in enumerate(statements):
            for container_name in tuple(record_view_container_names):
                if self._stmt_redefines_name(stmt, container_name):
                    record_view_container_names.discard(container_name)
            if self._stmt_is_except_binding_current_reraise(stmt, name, record_view_aliases):
                use_kind = self._merge_except_binding_use_kinds(
                    use_kind,
                    ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
                )
                continue
            if self._stmt_is_except_binding_record_view_alias_binding(stmt, name, record_view_aliases):
                use_kind = self._merge_except_binding_use_kinds(
                    use_kind,
                    ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
                )
                continue
            if self._stmt_is_record_view_container_alias_binding(
                stmt,
                record_view_aliases,
                record_view_container_names,
            ):
                use_kind = self._merge_except_binding_use_kinds(
                    use_kind,
                    ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
                )
                continue
            if self._stmt_is_ignored_invalid_record_view_alias_binding(
                stmt,
                {name, *record_view_aliases},
                ignored_invalid_aliases,
            ):
                continue
            if self._stmt_is_safe_exception_record_container_view_literal(
                stmt,
                {name, *record_view_aliases},
                statements[index + 1:],
                payload_field_allowed=payload_field_allowed,
                direct_container_payload_field_allowed=True,
            ):
                use_kind = self._merge_except_binding_use_kinds(
                    use_kind,
                    ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
                )
                record_view_container_names.add(stmt.name)
                continue
            if self._stmt_is_record_view_alias_safe_control_flow(
                stmt,
                name,
                record_view_aliases,
                ignored_invalid_aliases,
                payload_field_allowed=payload_field_allowed,
                direct_alias_payload_field_allowed=True,
            ):
                use_kind = self._merge_except_binding_use_kinds(
                    use_kind,
                    ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
                )
                continue
            for expr in self._stmt_expressions(stmt):
                if self._expr_references_names(expr, ignored_invalid_aliases):
                    return ExceptBindingUseKind.DYNAMIC_PAYLOAD
                expr_use_kind = self._expr_except_binding_use_kind(name, expr, record_view_aliases)
                if expr_use_kind is ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                    return ExceptBindingUseKind.DYNAMIC_PAYLOAD
                use_kind = self._merge_except_binding_use_kinds(use_kind, expr_use_kind)
        return use_kind

    def _except_binding_record_view_alias_info(
        self,
        name: str,
        body,
        *,
        payload_field_allowed: bool = False,
        direct_alias_payload_field_allowed: bool = False,
    ) -> tuple[set[str], set[str]]:
        alias_sources, invalid_aliases = self._except_binding_record_view_alias_sources(name, body)
        aliases: set[str] = set()
        while True:
            changed = False
            for alias, source in alias_sources.items():
                if alias == name or alias in aliases:
                    continue
                if source != name and source not in aliases:
                    continue
                aliases.add(alias)
                changed = True
            if not changed:
                return (
                    (aliases, invalid_aliases)
                    if self._except_binding_aliases_are_record_view_only(
                        name,
                        aliases,
                        invalid_aliases,
                        body,
                        payload_field_allowed=payload_field_allowed,
                        direct_alias_payload_field_allowed=direct_alias_payload_field_allowed,
                    )
                    else (set(), aliases | invalid_aliases)
                )

    def _except_binding_record_view_alias_sources(self, name: str, body) -> tuple[dict[str, str], set[str]]:
        sources: dict[str, str] = {}
        invalid: set[str] = set()
        known_names = {name}
        container_names: set[str] = set()
        for stmt in self._walk_statements(body):
            for container_name in tuple(container_names):
                if self._stmt_redefines_name(stmt, container_name):
                    container_names.discard(container_name)
            if (
                isinstance(stmt, HirVarDecl)
                and not stmt.is_global
                and not stmt.is_nonlocal
                and stmt.initializer is not None
                and self._expr_is_exception_record_container_aggregate_literal(stmt.initializer, known_names)
            ):
                container_names.add(stmt.name)
                continue
            alias_name, source_name = self._except_binding_alias_pair(stmt)
            if alias_name is None or source_name is None:
                alias_name = self._except_binding_container_literal_alias_name(stmt, container_names)
                source_name = name if alias_name is not None else None
            if alias_name is None or source_name is None:
                continue
            if source_name not in known_names:
                continue
            if alias_name in sources:
                sources[alias_name] = source_name
                known_names.add(alias_name)
                continue
            sources[alias_name] = source_name
            known_names.add(alias_name)
        for alias_name in invalid:
            sources.pop(alias_name, None)
        return sources, invalid

    def _except_binding_container_literal_alias_name(self, stmt, container_names: set[str]) -> str | None:
        if not container_names:
            return None
        if (
            isinstance(stmt, HirVarDecl)
            and not stmt.is_global
            and not stmt.is_nonlocal
            and stmt.initializer is not None
            and any(
                self._expr_is_exception_record_container_literal_index_path(stmt.initializer, container_name)
                for container_name in container_names
            )
        ):
            return stmt.name
        if isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
            if any(
                self._expr_is_exception_record_container_literal_index_path(stmt.value, container_name)
                for container_name in container_names
            ):
                return stmt.target.name
        return None
