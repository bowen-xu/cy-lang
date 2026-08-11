"""声明异常纯分析职责消费的 lowerer 能力。"""

from collections.abc import Iterator
from typing import Protocol, overload

from cyc.hir.nodes import (
    HirExpression,
    HirFunction,
    HirReturn,
    HirStatement,
    HirType,
)

__all__: list[str] = ["ExceptionAnalysisHost"]

class ExceptionAnalysisHost(Protocol):
    """为静态检查提供异常纯分析所需的宿主能力。"""

    _class_fields: dict[str, dict[str, int]]

    @overload
    def _canonical_type(self, typ: None) -> None: ...
    @overload
    def _canonical_type(self, typ: HirType) -> HirType: ...
    def _canonical_type(self, typ: HirType | None) -> HirType | None: ...
    def _expr_is_exception_record_view_expr(
        self,
        expr: HirExpression | None,
        record_names: set[str],
        container_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_references_names(
        self,
        expr: HirExpression | None,
        names: set[str],
    ) -> bool: ...
    def _expr_contains_record_payload_field(
        self,
        expr: HirExpression,
        names: set[str],
        *,
        container_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_record_payload_attr(
        self,
        names: set[str],
        expr: HirExpression,
        *,
        container_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_none_literal(self, expr: HirExpression) -> bool: ...
    def _expr_is_except_binding_type_id_view(
        self,
        names: set[str],
        expr: HirExpression,
    ) -> bool: ...
    def _expr_is_payload_ref_container_literal(
        self,
        expr: HirExpression | None,
        payload_ref_names: set[str],
    ) -> bool: ...
    def _type_contains_ref_to_user_exception_class(
        self,
        typ: HirType | None,
        class_name: str,
        visiting: set[int] | None = None,
    ) -> bool: ...
    def _walk_statements(
        self,
        statements: list[HirStatement],
    ) -> Iterator[HirStatement]: ...
    def _except_binding_record_view_alias_info(
        self,
        name: str,
        body: list[HirStatement],
        *,
        payload_field_allowed: bool = False,
        direct_alias_payload_field_allowed: bool = False,
    ) -> tuple[set[str], set[str]]: ...
    def _stmt_mutates_user_exception_payload_ref(
        self,
        stmt: HirStatement,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
        visiting: set[tuple[int, str, str]] | None = None,
    ) -> bool: ...
    def _stmt_stores_user_exception_payload_ref_to_persistent_storage(
        self,
        stmt: HirStatement,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
    ) -> bool: ...
    def _stmt_passes_user_exception_payload_ref_to_call(
        self,
        stmt: HirStatement,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
        visiting: set[tuple[int, str, str]] | None = None,
    ) -> bool: ...
    def _return_escapes_user_exception_payload_ref(
        self,
        stmt: HirReturn,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
    ) -> bool: ...
    def _thrown_names_may_include_user_payload(
        self,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> bool: ...
    def _function_has_unsupported_user_exception_payload_ref_escape(
        self,
        func: HirFunction,
    ) -> bool: ...
    def _catch_body_has_unsupported_payload_ref_escape(
        self,
        caught_name: str,
        binding_name: str,
        body: list[HirStatement],
        aliases: set[str],
    ) -> bool: ...
    def _zero_cost_catch_payload_class_name(
        self,
        caught_name: str | None,
    ) -> str | None: ...
    def _zero_cost_catch_cleanup_class_name(
        self,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> str | None: ...
