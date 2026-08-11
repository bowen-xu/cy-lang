"""声明 payload 借用分析的最小静态宿主能力。"""

from collections.abc import Iterator
from typing import Protocol, overload

from cyc.hir.nodes import (
    HirCall,
    HirExpression,
    HirFunction,
    HirParam,
    HirStatement,
    HirType,
)

__all__: list[str] = ["PayloadAliasQueryHost", "PayloadBorrowHost"]

class PayloadAliasQueryHost(Protocol):
    """声明 solver 消费的 payload alias 查询能力。"""

    @property
    def class_fields(self) -> dict[str, dict[str, int]]: ...
    def canonical_type(self, typ: HirType | None) -> HirType | None: ...
    def call_target_functions(self, call: HirCall) -> list[HirFunction]: ...
    def complete_call_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> list[HirExpression]: ...
    def expression_is_payload_ref_container_literal(
        self, expr: HirExpression | None, payload_ref_names: set[str]
    ) -> bool: ...
    def expression_references_names(
        self, expr: HirExpression | None, names: set[str]
    ) -> bool: ...
    def statement_expressions(self, stmt: HirStatement) -> list[HirExpression]: ...
    def type_contains_ref_to_user_exception_class(
        self, typ: HirType | None, class_name: str, visiting: set[int] | None = None
    ) -> bool: ...
    def walk_expressions(self, expr: HirExpression) -> Iterator[HirExpression]: ...
    def walk_statements(self, body: list[HirStatement]) -> Iterator[HirStatement]: ...
    def global_payload_ref_mutation_value(
        self, stmt: HirStatement, *, persistent_alias_names: set[str] | None = None
    ) -> HirExpression | None: ...
    def persistent_storage_alias_names(
        self, body: list[HirStatement], *, until_stmt: HirStatement | None = None
    ) -> set[str]: ...
    def payload_ref_method_receiver(self, call: HirCall) -> HirExpression | None: ...
    def payload_ref_call_arg_is_safe_builtin_container_len(
        self, call: HirCall, arg: HirExpression, caught_name: str
    ) -> bool: ...
    def payload_ref_call_param_for_arg(
        self, call: HirCall, target: HirFunction, arg: HirExpression
    ) -> HirParam | None: ...
    def type_is_user_exception_payload_ref_container(
        self, typ: HirType | None, caught_name: str
    ) -> bool: ...
    def return_syntactically_escapes_user_exception_payload_ref(
        self,
        expr: HirExpression | None,
        ref_alias_names: set[str],
        container_alias_names: set[str],
        caught_name: str,
    ) -> bool: ...
    def assignment_targets_user_exception_record_field_shadow(
        self, target: HirExpression, ref_alias_names: set[str], caught_name: str | None
    ) -> bool: ...
    def expression_targets_global_storage(self, expr: HirExpression | None) -> bool: ...
    def expression_targets_persistent_storage(
        self, expr: HirExpression | None, aliases: set[str]
    ) -> bool: ...
    def payload_ref_mutated_container_name(
        self, expr: HirExpression | None
    ) -> str | None: ...
    def payload_ref_container_mutation(
        self, expr: HirExpression | None
    ) -> tuple[str, HirExpression] | None: ...
    def expression_is_payload_ref_alias(
        self, expr: HirExpression | None, payload_ref_names: set[str]
    ) -> bool: ...
    def expression_is_payload_ref_container_alias(
        self, expr: HirExpression | None, container_names: set[str]
    ) -> bool: ...
    def expression_yields_payload_ref_container_alias(
        self, expr: HirExpression | None, container_names: set[str]
    ) -> bool: ...
    def expression_yields_payload_ref_alias(
        self,
        expr: HirExpression | None,
        payload_ref_names: set[str],
        container_names: set[str],
        caught_name: str,
    ) -> bool: ...

class PayloadBorrowHost(Protocol):
    """声明 alias query 与 coordinator 消费的 lowerer 能力。"""

    _class_fields: dict[str, dict[str, int]]

    @overload
    def _canonical_type(self, typ: None) -> None: ...
    @overload
    def _canonical_type(self, typ: HirType) -> HirType: ...
    def _canonical_type(self, typ: HirType | None) -> HirType | None: ...
    def _call_target_functions(self, call: HirCall) -> list[HirFunction]: ...
    def _complete_call_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> list[HirExpression]: ...
    def _expr_is_payload_ref_container_literal(
        self,
        expr: HirExpression | None,
        payload_ref_names: set[str],
    ) -> bool: ...
    def _expr_references_names(
        self,
        expr: HirExpression | None,
        names: set[str],
    ) -> bool: ...
    def _stmt_expressions(self, stmt: HirStatement) -> list[HirExpression]: ...
    def _type_contains_ref_to_user_exception_class(
        self,
        typ: HirType | None,
        class_name: str,
        visiting: set[int] | None = None,
    ) -> bool: ...
    def _walk_expressions(self, expr: HirExpression) -> Iterator[HirExpression]: ...
    def _walk_statements(
        self,
        body: list[HirStatement],
    ) -> Iterator[HirStatement]: ...
    def _zero_cost_catch_binding_needs_dynamic_payload(
        self,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement],
        thrown_names: set[str] | None = None,
    ) -> bool: ...
    def _zero_cost_catch_payload_class_name(
        self,
        caught_name: str | None,
    ) -> str | None: ...
