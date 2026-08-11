"""协调 exception catch binding 的 record、alias 与 payload guard 分析。"""

from __future__ import annotations

from dataclasses import dataclass, field

from cyc.exceptions import BUILTIN_EXCEPTIONS, exception_matches
from cyc.hir.nodes import HirExpression, HirFunction, HirParam, HirStatement
from cyc.hir.type_nodes import HirType
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.exception_contract import ExceptBindingUseKind
from cyc.mir.exception_payload_guard_analyzer import ExceptionPayloadGuardAnalyzer
from cyc.mir.exception_record_alias_queries import ExceptionRecordAliasQueries
from cyc.mir.exception_record_base_queries import ExceptionRecordBaseQueries
from cyc.mir.exception_record_flow_analyzer import ExceptionRecordFlowAnalyzer

__all__: list[str] = [
    "ExceptionCatchBindingAnalysisMixin",
    "ExceptionCatchBindingAnalyzer",
]


@dataclass(slots=True)
class ExceptionCatchBindingAnalyzer:
    """组合单向依赖的 catch binding 分析服务。"""

    host: ExceptionAnalysisHost
    queries: ExceptionRecordBaseQueries = field(init=False)
    flow: ExceptionRecordFlowAnalyzer = field(init=False)
    aliases: ExceptionRecordAliasQueries = field(init=False)
    guard: ExceptionPayloadGuardAnalyzer = field(init=False)

    def __post_init__(self) -> None:
        """按 queries、flow、alias、guard 的单向顺序建立协作者。"""

        self.queries = ExceptionRecordBaseQueries(self.host)
        self.flow = ExceptionRecordFlowAnalyzer(self.host, self.queries)
        self.aliases = ExceptionRecordAliasQueries(self.host, self.queries, self.flow)
        self.guard = ExceptionPayloadGuardAnalyzer(
            self.host,
            self.queries,
            self.flow,
            self.aliases,
        )

    def zero_cost_payload_field_has_unique_user_exception(
        self,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> bool:
        """判断 catch 覆盖的用户异常 payload 类型是否唯一。"""

        if self.thrown_names_have_unknown_user_payload(caught_name, thrown_names):
            return False
        matching_user_exceptions = [
            exact_name
            for exact_name in thrown_names or set()
            if exact_name in self.host._class_fields
            and self.host._exception_class_matches(exact_name, caught_name)
        ]
        return len(matching_user_exceptions) <= 1

    def payload_field_uses_are_type_guarded(
        self,
        name: str,
        body: list[HirStatement],
        thrown_names: set[str] | None,
    ) -> bool:
        """判断 record payload field 的所有使用是否受准确类型保护。"""

        if self.thrown_names_have_unknown_user_payload(None, thrown_names):
            return False
        aliases = self.aliases.except_binding_alias_closure(name, body)
        record_names = {name, *aliases}
        ok, _has_payload, _terminates = (
            self.guard.statements_payload_field_uses_are_type_guarded(
                body,
                name,
                aliases,
                record_names,
                container_names=set(),
                guarded_classes=set(),
            )
        )
        return ok

    def payload_field_allowed_for_catch_binding(
        self,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement],
        thrown_names: set[str] | None,
    ) -> bool:
        """判断 catch binding 是否可静态读取 payload field。"""

        if self.zero_cost_payload_field_has_unique_user_exception(
            caught_name,
            thrown_names,
        ):
            return True
        if not as_name:
            return False
        return self.payload_field_uses_are_type_guarded(as_name, body, thrown_names)

    def binding_use_kind(
        self,
        name: str,
        body: list[HirStatement],
        caught_name: str | None = None,
        thrown_names: set[str] | None = None,
    ) -> ExceptBindingUseKind:
        """分类 catch binding 对 record view 与 payload 的使用方式。"""

        payload_field_allowed = self.payload_field_allowed_for_catch_binding(
            caught_name,
            name,
            body,
            thrown_names,
        )
        return self.aliases.except_binding_use_kind(
            name,
            body,
            payload_field_allowed=payload_field_allowed,
        )

    def binding_needs_dynamic_payload(
        self,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement],
        thrown_names: set[str] | None = None,
    ) -> bool:
        """判断 catch binding 是否必须使用动态 payload 路径。"""

        if not as_name:
            return False
        use_kind = self.binding_use_kind(as_name, body, caught_name, thrown_names)
        if use_kind is ExceptBindingUseKind.UNUSED:
            return False
        if self.host._zero_cost_catch_payload_class_name(caught_name) is not None:
            return False
        if not self.thrown_names_may_include_user_payload(caught_name, thrown_names):
            return False
        if use_kind in {
            ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
            ExceptBindingUseKind.PAYLOAD_FIELD,
        }:
            return False
        return self.thrown_names_may_include_user_payload(caught_name, thrown_names)

    def caught_name_can_match_user_exception(self, caught_name: str | None) -> bool:
        """判断捕获类型是否可能匹配用户异常。"""

        if caught_name is None:
            return True
        if caught_name in self.host._class_fields:
            return True
        return caught_name in BUILTIN_EXCEPTIONS and exception_matches(
            "Exception",
            caught_name,
        )

    def thrown_names_have_unknown_user_payload(
        self,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> bool:
        """判断异常名称集合是否包含未知用户 payload。"""

        return (
            thrown_names is None or "BaseException" in thrown_names
        ) and self.caught_name_can_match_user_exception(caught_name)

    def thrown_names_may_include_user_payload(
        self,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> bool:
        """判断异常名称集合是否可能包含用户 payload。"""

        if self.thrown_names_have_unknown_user_payload(caught_name, thrown_names):
            return True
        return any(
            self.host._exception_class_matches(exact_name, caught_name)
            for exact_name in thrown_names or set()
            if exact_name in self.host._class_fields
        )


def _catch_binding_analyzer(
    host: ExceptionAnalysisHost,
) -> ExceptionCatchBindingAnalyzer:
    """为一次 catch binding 查询建立显式协作对象图。"""

    return ExceptionCatchBindingAnalyzer(host)


class ExceptionCatchBindingAnalysisMixin:
    """向 MIR exception facade 暴露兼容的 catch binding 查询入口。"""

    def _except_binding_use_kind(
        self: ExceptionAnalysisHost,
        name: str,
        body: list[HirStatement],
        caught_name: str | None = None,
        thrown_names: set[str] | None = None,
    ) -> ExceptBindingUseKind:
        """分类 catch binding 的 record 与 payload 使用。"""

        return _catch_binding_analyzer(self).binding_use_kind(
            name,
            body,
            caught_name,
            thrown_names,
        )

    def _except_binding_alias_pair(
        self: ExceptionAnalysisHost,
        statement: HirStatement,
    ) -> tuple[str | None, str | None]:
        """提取 record identity alias 声明中的名称对。"""

        return _catch_binding_analyzer(self).flow.except_binding_alias_pair(statement)

    def _except_binding_record_view_alias_info(
        self: ExceptionAnalysisHost,
        name: str,
        body: list[HirStatement],
        *,
        payload_field_allowed: bool = False,
        direct_alias_payload_field_allowed: bool = False,
    ) -> tuple[set[str], set[str]]:
        """计算 record view 的有效与无效 alias 集合。"""

        return _catch_binding_analyzer(
            self
        ).aliases.except_binding_record_view_alias_info(
            name,
            body,
            payload_field_allowed=payload_field_allowed,
            direct_alias_payload_field_allowed=direct_alias_payload_field_allowed,
        )

    def _exception_record_param_use_kind(
        self: ExceptionAnalysisHost,
        function: HirFunction,
        parameter: HirParam,
        visiting: set[tuple[int, str]] | None = None,
    ) -> ExceptBindingUseKind:
        """分类函数参数中的 exception record 使用。"""

        return _catch_binding_analyzer(self).flow.exception_record_param_use_kind(
            function,
            parameter,
            visiting,
        )

    def _expr_exception_record_view_call_use_kind(
        self: ExceptionAnalysisHost,
        record_names: set[str],
        expression: HirExpression,
        visiting: set[tuple[int, str]] | None = None,
    ) -> ExceptBindingUseKind:
        """分类调用表达式对 exception record view 的使用。"""

        return _catch_binding_analyzer(
            self
        ).flow.expr_exception_record_view_call_use_kind(
            record_names,
            expression,
            visiting,
        )

    def _expr_is_exception_record_container_aggregate_literal(
        self: ExceptionAnalysisHost,
        expression: HirExpression | None,
        record_names: set[str],
    ) -> bool:
        """判断表达式是否为只含 record view 的容器 literal。"""

        return _catch_binding_analyzer(
            self
        ).queries.expr_is_exception_record_container_aggregate_literal(
            expression,
            record_names,
        )

    def _expr_is_exception_record_view_expr(
        self: ExceptionAnalysisHost,
        expression: HirExpression | None,
        record_names: set[str],
        container_names: set[str] | None = None,
    ) -> bool:
        """判断表达式是否保持 exception record view 身份。"""

        return _catch_binding_analyzer(self).flow.expr_is_exception_record_view_expr(
            expression,
            record_names,
            container_names,
        )

    def _function_is_exception_record_identity_return(
        self: ExceptionAnalysisHost,
        function: HirFunction,
        parameter_name: str,
        visiting: set[tuple[int, str]] | None = None,
    ) -> bool:
        """判断函数是否保持参数的 exception record identity 返回。"""

        return _catch_binding_analyzer(
            self
        ).flow.function_is_exception_record_identity_return(
            function,
            parameter_name,
            visiting,
        )

    def _is_exception_record_type(
        self: ExceptionAnalysisHost,
        value_type: HirType | None,
    ) -> bool:
        """判断类型是否为权威 ExceptionRecord 类型。"""

        return _catch_binding_analyzer(self).queries.is_exception_record_type(
            value_type
        )

    def _stmt_is_exception_record_view_reraise(
        self: ExceptionAnalysisHost,
        statement: HirStatement,
        record_names: set[str],
        container_names: set[str] | None = None,
    ) -> bool:
        """判断语句是否重新抛出当前 exception record view。"""

        return _catch_binding_analyzer(self).flow.stmt_is_exception_record_view_reraise(
            statement,
            record_names,
            container_names,
        )

    def _stmt_redefines_name(
        self: ExceptionAnalysisHost,
        statement: HirStatement,
        name: str,
    ) -> bool:
        """判断语句是否重定义指定 record 名称。"""

        return _catch_binding_analyzer(self).flow.stmt_redefines_name(statement, name)

    def _thrown_names_may_include_user_payload(
        self: ExceptionAnalysisHost,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> bool:
        """判断异常名称集合是否可能包含用户 payload。"""

        return _catch_binding_analyzer(self).thrown_names_may_include_user_payload(
            caught_name,
            thrown_names,
        )

    def _zero_cost_catch_binding_needs_dynamic_payload(
        self: ExceptionAnalysisHost,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement],
        thrown_names: set[str] | None = None,
    ) -> bool:
        """判断 catch binding 是否必须进入动态 payload 路径。"""

        return _catch_binding_analyzer(self).binding_needs_dynamic_payload(
            caught_name,
            as_name,
            body,
            thrown_names,
        )

    def _zero_cost_payload_field_allowed_for_catch_binding(
        self: ExceptionAnalysisHost,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement],
        thrown_names: set[str] | None,
    ) -> bool:
        """判断 catch binding 是否可沿 zero-cost 路径读取 payload。"""

        return _catch_binding_analyzer(self).payload_field_allowed_for_catch_binding(
            caught_name,
            as_name,
            body,
            thrown_names,
        )
