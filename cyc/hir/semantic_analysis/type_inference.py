"""HIR type inference and type checking."""

from collections.abc import Mapping, Sequence
from typing import TypeVar, cast, overload, override

from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.candidate_outcomes import CandidateMismatch
from cyc.hir.diagnostics import DiagnosticSink
from cyc.hir.match_narrowing import match_expr_key
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirArrayType,
    HirAssign,
    HirAssociatedTypeDecl,
    HirAttr,
    HirBinOp,
    HirCall,
    HirClass,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirCrefType,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirFor,
    HirFunction,
    HirGenericClassConsExpr,
    HirGenericClassType,
    HirGenericClassTypeObjectExpr,
    HirGenericParam,
    HirIf,
    HirListLiteral,
    HirListType,
    HirLiteral,
    HirMatch,
    HirMatchCase,
    HirModule,
    HirNewExpr,
    HirNode,
    HirParam,
    HirProtocol,
    HirRaise,
    HirRefExpr,
    HirSetLiteral,
    HirSetType,
    HirSlice,
    HirStatement,
    HirSubscript,
    HirTry,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirTypeObjectType,
    HirUnaryOp,
    HirUnresolvedType,
    HirUnsafeCastExpr,
    HirVarDecl,
    HirVariantConsExpr,
    HirVariantType,
    HirVrefExpr,
    HirWhile,
    PrimitiveKind,
)
from cyc.hir.scope_contract import OverloadSetView
from cyc.hir.semantic_analysis.builtin_call_orchestration import (
    BuiltinCallAnalyzer,
    BuiltinCallHost,
)
from cyc.hir.semantic_analysis.call_contract import GenericClassInstanceKey
from cyc.hir.semantic_analysis.call_expression_orchestration import (
    CallExpressionAnalyzer,
    CallExpressionHost,
)
from cyc.hir.semantic_analysis.call_inference_orchestration import (
    CallInferenceAnalyzer,
    CallInferenceHost,
)
from cyc.hir.semantic_analysis.class_inference_orchestration import (
    ClassInferenceAnalyzer,
    ClassInferenceHost,
)
from cyc.hir.semantic_analysis.expression_form_orchestration import (
    ExpressionFormAnalyzer,
    ExpressionFormHost,
)
from cyc.hir.semantic_analysis.expression_inference_orchestration import (
    ExpressionInferenceAnalyzer,
    ExpressionInferenceHost,
)
from cyc.hir.semantic_analysis.flow_contract import FlowState
from cyc.hir.semantic_analysis.flow_inference_orchestration import (
    FlowInferenceAnalyzer,
    FlowInferenceHost,
)
from cyc.hir.semantic_analysis.function_inference_orchestration import (
    FunctionInferenceAnalyzer,
    FunctionInferenceHost,
)
from cyc.hir.semantic_analysis.loop_inference_orchestration import (
    LoopInferenceAnalyzer,
    LoopInferenceHost,
)
from cyc.hir.semantic_analysis.match_flow_orchestration import (
    MatchFlowInferenceAnalyzer,
    MatchFlowInferenceHost,
)
from cyc.hir.semantic_analysis.module_inference import (
    ModuleInferenceOrchestrator,
)
from cyc.hir.semantic_analysis.protocol_orchestration import (
    ProtocolInferenceAnalyzer,
    ProtocolInferenceHost,
)
from cyc.hir.semantic_analysis.statement_host import (
    StatementInferenceHost as StatementInferenceHostContract,
)
from cyc.hir.semantic_analysis.statement_inference_orchestration import (
    StatementInferenceAnalyzer,
    StatementInferenceHost,
)
from cyc.hir.semantic_analysis.type_alias_inference import (
    attach_type_alias_constructor_metadata,
)
from cyc.hir.semantic_analysis.type_check_orchestration import (
    TypeCheckAnalyzer,
    TypeCheckHost,
)
from cyc.hir.semantic_analysis.type_inference_declarations import (
    TypeInferenceDeclarationOrchestrator,
)
from cyc.hir.semantic_analysis.type_inference_module_facade import (
    TypeInferenceModuleSessionFacade,
)
from cyc.hir.semantic_analysis.type_inference_session import (
    TypeInferenceModuleSession,
    TypeInferenceSemanticSession,
    TypeInferenceSession,
    TypeInferenceState,
)
from cyc.hir.semantic_analysis.type_inference_state_facade import (
    TypeInferenceStateFacade,
)
from cyc.hir.semantic_analysis.variable_inference_orchestration import (
    VariableInferenceAnalyzer,
    VariableInferenceHost,
)
from cyc.hir.source_location import SourceSpan
from cyc.hir.type_identity import semantic_type_spelling

__all__: list[str] = ["TypeInferError", "TypeInferrer"]

_TransformNodeT = TypeVar("_TransformNodeT", HirExpression, HirStatement)


class TypeInferError(CandidateMismatch):
    """表示 HIR 类型推断或约束检查失败。"""

    def __init__(
        self,
        msg: str,
        *,
        span: SourceSpan | None = None,
        source_path: str | None = None,
    ) -> None:
        self.span: SourceSpan | None = span
        self.source_path: str | None = source_path
        super().__init__(f"Type error: {msg}")


class TypeInferrer(
    TypeInferenceStateFacade,
    TypeInferenceModuleSessionFacade,
    StatementInferenceHostContract,
):
    """Infers types for all expressions and validates type constraints.

    Walks the HIR in post-order, computing types bottom-up.
    Also performs definite assignment analysis.
    """

    _semantic_session: TypeInferenceSemanticSession
    _type_check_analyzer: TypeCheckAnalyzer
    _builtin_call_analyzer: BuiltinCallAnalyzer
    _call_inference_analyzer: CallInferenceAnalyzer
    _expression_form_analyzer: ExpressionFormAnalyzer
    _expression_inference_analyzer: ExpressionInferenceAnalyzer
    _class_inference_analyzer: ClassInferenceAnalyzer
    _function_inference_analyzer: FunctionInferenceAnalyzer
    _loop_inference_analyzer: LoopInferenceAnalyzer
    _match_flow_inference_analyzer: MatchFlowInferenceAnalyzer
    _variable_inference_analyzer: VariableInferenceAnalyzer
    _statement_inference_analyzer: StatementInferenceAnalyzer
    _flow_inference_analyzer: FlowInferenceAnalyzer
    _call_expression_analyzer: CallExpressionAnalyzer
    _protocol_inference_analyzer: ProtocolInferenceAnalyzer
    _diagnostic_sink: DiagnosticSink | None

    def __init__(self, *, diagnostic_sink: DiagnosticSink | None = None) -> None:
        self._diagnostic_sink = diagnostic_sink
        self._semantic_session = TypeInferenceSemanticSession(self)
        self._type_error_cls: type[Exception] = TypeInferError
        self._type_check_analyzer = TypeCheckAnalyzer(
            cast(TypeCheckHost, cast(object, self))
        )
        self._builtin_call_analyzer = BuiltinCallAnalyzer(
            cast(BuiltinCallHost, cast(object, self))
        )
        self._call_inference_analyzer = CallInferenceAnalyzer(
            cast(CallInferenceHost, cast(object, self))
        )
        self._expression_form_analyzer = ExpressionFormAnalyzer(
            cast(ExpressionFormHost, cast(object, self))
        )
        self._expression_inference_analyzer = ExpressionInferenceAnalyzer(
            cast(ExpressionInferenceHost, cast(object, self)),
            diagnostic_sink=diagnostic_sink,
        )
        self._statement_inference_analyzer = StatementInferenceAnalyzer(
            cast(StatementInferenceHost, cast(object, self)),
            diagnostic_sink=diagnostic_sink,
        )
        self._flow_inference_analyzer = FlowInferenceAnalyzer(
            cast(FlowInferenceHost, cast(object, self))
        )
        self._call_expression_analyzer = CallExpressionAnalyzer(
            cast(CallExpressionHost, cast(object, self))
        )
        self._protocol_inference_analyzer = ProtocolInferenceAnalyzer(
            cast(ProtocolInferenceHost, cast(object, self))
        )
        self._class_inference_analyzer = ClassInferenceAnalyzer(
            cast(ClassInferenceHost, cast(object, self))
        )
        self._function_inference_analyzer = FunctionInferenceAnalyzer(
            cast(FunctionInferenceHost, cast(object, self))
        )
        self._loop_inference_analyzer = LoopInferenceAnalyzer(
            cast(LoopInferenceHost, cast(object, self))
        )
        self._match_flow_inference_analyzer = MatchFlowInferenceAnalyzer(
            cast(MatchFlowInferenceHost, cast(object, self))
        )
        self._variable_inference_analyzer = VariableInferenceAnalyzer(
            cast(VariableInferenceHost, cast(object, self))
        )

    @property
    def _session(self) -> TypeInferenceSession:
        """返回语义 session 持有的兼容推断状态对象。"""

        return self._semantic_session.inference

    @_session.setter
    def _session(self, value: TypeInferenceSession) -> None:
        self._semantic_session.inference = value

    @property
    def _module_orchestrator(self) -> ModuleInferenceOrchestrator:
        """返回语义 session 持有的模块编排器。"""

        return self._semantic_session.module_orchestrator

    @property
    def _declaration_orchestrator(self) -> TypeInferenceDeclarationOrchestrator:
        """返回语义 session 持有的声明编排器。"""

        return self._semantic_session.declaration_orchestrator

    @property
    @override
    def _module_session(self) -> TypeInferenceModuleSession:
        """返回当前 semantic session 的模块级状态。"""

        return self._session.module

    @_module_session.setter
    @override
    def _module_session(self, value: TypeInferenceModuleSession) -> None:
        self._session.module = value

    @property
    @override
    def _state(self) -> TypeInferenceState:
        """返回当前 semantic session 的函数级状态。"""

        return self._session.state

    @_state.setter
    @override
    def _state(self, value: TypeInferenceState) -> None:
        self._session.state = value

    def infer(self, module: HirModule) -> HirModule:
        """
        名称解析之后，`TypeInferrer().infer(hir_module)` 进行类型推断。
        这一步依赖名称解析结果。例如函数调用必须先知道 callee 可能对应哪个函数或 overload set，才能根据参数类型决定具体候选和返回类型。
        失败时会包装成：
        ```
        ModuleLoadError("Type error in ...")
        ```
        """
        self._reset_inference_session(module)
        return self._semantic_session.run(module)

    def cache_protocol_runtime_classes(self) -> None:
        """缓存当前模块的协议运行时类，供模块编排协作者调用。"""

        self._cache_protocol_runtime_classes()

    def configure_module_bindings(
        self,
        classes: dict[str, HirClass],
        type_aliases: dict[str, HirType],
        protocols: dict[str, HirProtocol],
        grounding: GroundingSpace,
        module_assigned: set[str],
    ) -> None:
        """接收模块级类型绑定，集中维护推断 session 的输入索引。"""

        self._module_session.configure_bindings(
            classes,
            type_aliases,
            protocols,
            grounding,
            module_assigned,
        )

    def mark_module_variable_assigned(self, name: str) -> None:
        """登记模块级变量的确定赋值事实。"""

        self._assigned.add(name)

    def resolve_module_type_alias(self, alias: HirTypeAlias) -> None:
        """解析模块级类型别名。"""

        if self._diagnostic_sink is None:
            self._resolve_type_alias(alias)
            return
        with self._diagnostic_sink.push_span(alias.span):
            try:
                self._resolve_type_alias(alias)
            except TypeInferError as error:
                self._diagnostic_sink.record_exception(
                    error,
                    stage="type_inference",
                    source_path=self._module_source_path_for_diagnostics(),
                    fallback_span=alias.name_span or alias.span,
                )

    def infer_module_declaration(self, node: HirNode) -> None:
        """推断一个模块级声明。"""

        if self._diagnostic_sink is None:
            self._infer_decl(node)
            return
        with self._diagnostic_sink.push_span(node.span):
            try:
                self._infer_decl(node)
            except TypeInferError as error:
                self._diagnostic_sink.record_exception(
                    error,
                    stage="type_inference",
                    source_path=self._module_source_path_for_diagnostics(),
                    fallback_span=node.name_span or node.span,
                )

    def _module_source_path_for_diagnostics(self) -> str | None:
        module = self._module_session.module
        return module.source_path if module is not None else None

    def infer_function_declaration(self, func: HirFunction) -> None:
        """为声明分派器提供函数推断能力。"""

        self._infer_function(func)

    def infer_class_declaration(self, cls: HirClass) -> None:
        """为声明分派器提供类推断能力。"""

        self._infer_class(cls)

    def infer_protocol_declaration(self, protocol: HirProtocol) -> None:
        """为声明分派器提供协议推断能力。"""

        self._infer_protocol(protocol)

    def infer_variable_declaration(self, decl: HirVarDecl) -> None:
        """为声明分派器提供变量推断能力。"""

        self._infer_var_decl(decl)

    @property
    def type_error_cls(self) -> type[Exception]:
        """返回 tuple analyzer 使用的类型错误类。"""

        return self._type_error_cls

    # Type-checking host contract.  These named adapters keep the type-check
    # responsibility closure independent from the composition root while
    # preserving the existing semantic collaborators' compatibility methods.
    def type_check_classes(self) -> dict[str, HirClass]:
        """返回当前模块的 class 索引。"""

        return self._classes

    def type_check_replace_classes(self, value: dict[str, HirClass]) -> None:
        """替换当前模块的 class 索引。"""

        self._module_session.classes = value

    def type_check_class_aliases(self) -> dict[str, HirClass]:
        """返回当前模块的 class alias 索引。"""

        return self._class_aliases

    def type_check_replace_class_aliases(self, value: dict[str, HirClass]) -> None:
        """替换当前模块的 class alias 索引。"""

        self._module_session.class_aliases = value

    def type_check_type_aliases(self) -> dict[str, HirType]:
        """返回当前模块的 type alias 索引。"""

        return self._type_aliases

    def type_check_replace_type_aliases(self, value: dict[str, HirType]) -> None:
        """替换当前模块的 type alias 索引。"""

        self._module_session.type_aliases = value

    def type_check_resolving_type_aliases(self) -> set[str]:
        """返回当前正在解析的 alias 名称集合。"""

        return self._resolving_type_aliases

    def type_check_replace_resolving_type_aliases(self, value: set[str]) -> None:
        """替换当前正在解析的 alias 名称集合。"""

        self._module_session.resolving_type_aliases = value

    def type_check_mono_instances(self) -> list[HirFunction]:
        """返回待追加的单态化函数列表。"""

        return self._mono_instances

    def type_check_replace_mono_instances(self, value: list[HirFunction]) -> None:
        """替换 session-owned 单态化函数列表。"""

        self._state.mono_instances = value

    def type_check_error_cls(self) -> type[Exception]:
        """返回类型检查失败时使用的异常类。"""

        return self._type_error_cls

    def type_check_ensure_class_interface_can_be_runtime_vref(
        self, interface_type: HirType
    ) -> None:
        """校验 class interface 是否可用于运行时 vref。"""

        self._ensure_class_interface_can_be_runtime_vref(interface_type)

    def type_check_ensure_protocol_can_be_runtime_vref(
        self, protocol_type: HirType
    ) -> None:
        """校验 protocol 是否可用于运行时 vref。"""

        self._ensure_protocol_can_be_runtime_vref(protocol_type)

    def type_check_is_class_interface_type(self, typ: HirType | None) -> bool:
        """判断类型是否为 class interface。"""

        return self._is_class_interface_type(typ)

    def type_check_normalize_class_interface_target_type(self, typ: HirType) -> HirType:
        """规范化 class interface 目标类型。"""

        return self._normalize_class_interface_target_type(typ)

    def type_check_infer_class(self, cls: HirClass) -> None:
        """推断类型检查需要的 class。"""

        self._infer_class(cls)

    def type_check_class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """返回 hard protocol 的要求方法。"""

        return self._class_hard_requirement_methods_for_type(interface_type)

    def type_check_class_static_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """返回静态 interface 的要求方法。"""

        return self._class_static_interface_methods_for_type(interface_type)

    def type_check_class_concrete_method_for_requirement(
        self, cls: HirClass, requirement: HirFunction
    ) -> HirFunction | None:
        """查找 class 对 interface requirement 的具体实现。"""

        return self._class_concrete_method_for_requirement(cls, requirement)

    def type_check_class_interface_type_name(self, typ: HirType | None) -> str | None:
        """返回 interface 类型名称。"""

        return self._class_interface_type_name(typ)

    def type_check_class_interface_target_has_surface(
        self, interface_type: HirType
    ) -> bool:
        """判断 class interface 是否有可检查的 method surface。"""

        return self._protocol_inference_analyzer.class_interface_target_has_surface(
            interface_type
        )

    def type_check_class_satisfies_class_interface(
        self, actual_type: HirType, interface_type: HirType
    ) -> bool | None:
        """判断实际 class 是否满足 class interface。"""

        return self._class_satisfies_class_interface(actual_type, interface_type)

    def type_check_class_satisfies_protocol(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        """判断 class 是否满足 protocol。"""

        return self._class_satisfies_protocol(cls_type, protocol_type)

    def type_check_is_protocol_type(self, typ: HirType) -> bool:
        """判断类型是否为 protocol。"""

        return self._is_protocol_type(typ)

    def type_check_kind_name(self, typ: HirType) -> str:
        """返回类型的诊断名称。"""

        return self._kind_name(typ)

    def type_check_select_variant_member(
        self, variant_type: HirVariantType, value_type: HirType
    ) -> int | None:
        """选择 variant 中与值类型匹配的成员。"""

        return self._select_variant_member(variant_type, value_type)

    def type_check_variant_target_type(self, typ: HirType) -> HirVariantType:
        """规范化 variant 目标类型。"""

        return self._variant_target_type(typ)

    def type_check_callable_params(
        self, func: HirFunction, *, param_offset: int = 0
    ) -> list[HirParam]:
        """返回 callable 的有效参数列表。"""

        return self._callable_params(func, param_offset=param_offset)

    def type_check_ensure_function_inferred(self, func: HirFunction) -> None:
        """确保 callable 特化前函数已完成推断。"""

        self._ensure_function_inferred(func)

    def type_check_clear_inferred_function(self, func: HirFunction) -> None:
        """清除特化函数的推断标记。"""

        for param in func.params:
            if param.declaration is not None:
                param.declaration.resolved_type = param.type_annotation
            self._clear_inference_state(param)
        self._clear_inference_state(func.body)

    def type_check_type_key(self, typ: HirType | None) -> str:
        """生成稳定的类型 specialization key。"""

        if typ is None:
            return "unknown"
        text = semantic_type_spelling(self._resolve_type(typ))
        for old, new in (
            ("Unresolved(", ""),
            ("(", "_"),
            (")", ""),
            ("[", "_"),
            ("]", "_"),
            (", ", "_"),
            (" ", ""),
            ("|", "_or_"),
            (".", "_"),
        ):
            text = text.replace(old, new)
        return text

    @override
    def _clear_inferred_function(self, func: HirFunction) -> None:
        """兼容入口：委托 type-check analyzer 清理特化状态。"""

        self._type_check_analyzer.clear_inferred_function(func)

    @override
    def _type_key(self, typ: HirType | None) -> str:
        """兼容入口：委托 type-check analyzer 生成类型键。"""

        return self._type_check_analyzer.type_key(typ)

    @override
    def _class_interface_target_has_surface(self, interface_type: HirType) -> bool:
        """兼容入口：委托 type-check analyzer 查询 interface surface。"""

        return self._type_check_analyzer.class_interface_target_has_surface(
            interface_type
        )

    def type_check_resolve_generic_class_type(
        self, typ: HirGenericClassType
    ) -> HirUnresolvedType:
        """为 type-check analyzer 提供 generic class 类型解析。"""

        return self._call_expression_analyzer.resolve_generic_class_type(typ)

    # Class-inference host contract.  The analyzer owns the class field,
    # associated-type and interface-default closure; these adapters expose
    # only the surrounding semantic services it is allowed to consume.
    def class_inference_classes(self) -> dict[str, HirClass]:
        """返回 class inference 使用的 class 索引。"""

        return self._classes

    def class_inference_replace_classes(self, value: dict[str, HirClass]) -> None:
        """替换 class inference 使用的 class 索引。"""

        self._module_session.classes = value

    def class_inference_state(self) -> TypeInferenceState:
        """返回 class inference 使用的函数级状态。"""

        return self._state

    def class_inference_type_error_cls(self) -> type[Exception]:
        """返回 class inference 使用的类型错误类。"""

        return self._type_error_cls

    def class_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """为 class inference 解析类型。"""

        return self._type_check_analyzer.resolve_type(typ)

    def class_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 class inference 检查赋值性。"""

        self._type_check_analyzer.check_assignable(declared, inferred)

    def class_inference_associated_type_decls(
        self, cls: HirClass
    ) -> list[HirAssociatedTypeDecl]:
        """返回 class 的 associated type 声明。"""

        return self._class_associated_type_decls(cls)

    def class_inference_associated_type_defaults(
        self, cls: HirClass
    ) -> dict[str, HirType]:
        """返回 class 的 associated type 默认绑定。"""

        return self._class_associated_type_defaults(cls)

    def class_inference_associated_type_base_bindings(
        self, cls: HirClass
    ) -> dict[str, HirType]:
        """返回 class 继承的 associated type 绑定。"""

        return self._class_associated_type_base_bindings(cls)

    def class_inference_coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """为 class inference 转换参数表达式。"""

        return self._coerce_argument_expr(expr, expected_type)

    def class_inference_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """为 class inference 转换 protocol 值。"""

        return self._coerce_protocol_value(expected_type, expr)

    def class_inference_infer_expr(self, expr: HirExpression) -> None:
        """为 class inference 推断默认参数表达式。"""

        self._infer_expr(expr)

    def class_inference_infer_function(self, func: HirFunction) -> None:
        """为 class inference 推断成员函数。"""

        self._infer_function(func)

    def class_inference_is_protocol_type(self, typ: HirType) -> bool:
        """为 class inference 判断 protocol 类型。"""

        return self._is_protocol_type(typ)

    def class_inference_normalize_protocol_impls(self, cls: HirClass) -> None:
        """为 class inference 规范化 protocol 实现声明。"""

        self._protocol_inference_analyzer.normalize_class_protocol_impls(cls)

    def class_inference_protocol_storage_type(self, typ: HirType) -> HirType:
        """为 class inference 返回 protocol storage 类型。"""

        return self._protocol_inference_analyzer.protocol_storage_type(typ)

    def class_inference_storage_type_context(self, typ: HirType) -> HirType:
        """为 class inference 返回 storage context 类型。"""

        return self._storage_type_context(typ)

    def class_inference_substitute_associated_types(
        self, typ: HirType, bindings: dict[str, HirType]
    ) -> HirType:
        """为 class inference 替换 associated type。"""

        return self._protocol_inference_analyzer.substitute_associated_types(
            typ, bindings
        )

    def class_inference_type_associated_type_ref_names(
        self, typ: HirType | None
    ) -> set[str]:
        """为 class inference 收集 associated type 引用。"""

        return self._protocol_inference_analyzer.type_associated_type_ref_names(typ)

    def class_inference_type_unresolved_associated_names(
        self, typ: HirType | None, associated_names: set[str]
    ) -> set[str]:
        """为 class inference 收集未解析 associated type 名称。"""

        return self._protocol_inference_analyzer.type_unresolved_associated_names(
            typ, associated_names
        )

    @override
    def _infer_class(self, cls: HirClass) -> None:
        """兼容入口：委托 class inference analyzer。"""

        self._class_inference_analyzer.infer_class(cls)

    def _close_concrete_class_method_associated_types(
        self, cls: HirClass, bindings: dict[str, HirType]
    ) -> None:
        """兼容 class associated-type 闭包入口。"""

        self._class_inference_analyzer.close_concrete_class_method_associated_types(
            cls, bindings
        )

    def _close_type_with_class_associated_bindings(
        self, typ: HirType, associated_names: set[str], bindings: dict[str, HirType]
    ) -> HirType:
        """兼容 class associated-type 替换入口。"""

        return self._class_inference_analyzer.close_type_with_class_associated_bindings(
            typ, associated_names, bindings
        )

    def _validate_hard_protocol_class(
        self, cls: HirClass, base_classes: list[HirClass]
    ) -> None:
        """兼容 hard protocol class 校验入口。"""

        self._class_inference_analyzer.validate_hard_protocol_class(cls, base_classes)

    def _validate_interface_signature_defaults(
        self, cls: HirClass, method: HirFunction
    ) -> None:
        """兼容 interface 默认参数校验入口。"""

        self._class_inference_analyzer.validate_interface_signature_defaults(
            cls, method
        )

    def _validate_interface_default_against_type(
        self, param: HirParam, param_type: HirType
    ) -> None:
        """兼容 interface 默认值类型校验入口。"""

        self._class_inference_analyzer.validate_interface_default_against_type(
            param, param_type
        )

    def _validate_closed_interface_signature_defaults(
        self, method: HirFunction
    ) -> None:
        """兼容闭合 interface 默认值校验入口。"""

        self._class_inference_analyzer.validate_closed_interface_signature_defaults(
            method
        )

    @override
    def _record_external_class_field(
        self, cls: HirClass, name: str, typ: HirType
    ) -> HirType:
        """兼容外部 class 字段记录入口。"""

        return self._class_inference_analyzer.record_external_class_field(
            cls, name, typ
        )

    # Function-inference host contract.  Function body traversal owns its
    # return-ABI and temporary state transitions; the root supplies only
    # session/state access and semantic collaborators.
    def function_inference_state(self) -> TypeInferenceState:
        """返回 function inference 使用的函数级状态。"""

        return self._state

    def function_inference_module_session(self) -> TypeInferenceModuleSession:
        """返回 function inference 使用的模块级状态。"""

        return self._module_session

    def function_inference_module(self) -> HirModule | None:
        """返回 function inference 使用的根模块。"""

        return self._module

    def function_inference_module_assigned(self) -> set[str]:
        """返回模块级确定赋值名称。"""

        return self._module_assigned

    def function_inference_inferred_functions(self) -> set[int]:
        """返回已完成函数推断集合。"""

        return self._inferred_functions

    def function_inference_replace_inferred_functions(self, value: set[int]) -> None:
        """替换已完成函数推断集合。"""

        self._state.inferred_functions = value

    def function_inference_inferring_functions(self) -> set[int]:
        """返回正在进行函数推断集合。"""

        return self._inferring_functions

    def function_inference_replace_inferring_functions(self, value: set[int]) -> None:
        """替换正在进行函数推断集合。"""

        self._state.inferring_functions = value

    def function_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """为 function inference 解析类型。"""

        return self._type_check_analyzer.resolve_type(typ)

    def function_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 function inference 检查赋值性。"""

        self._type_check_analyzer.check_assignable(declared, inferred)

    def function_inference_coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """为 function inference 转换参数表达式。"""

        return self._coerce_argument_expr(expr, expected_type)

    def function_inference_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """为 function inference 转换 protocol 值。"""

        return self._coerce_protocol_value(expected_type, expr)

    def function_inference_has_class_constraints(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """判断函数是否含 class constraint 参数。"""

        return self._function_has_class_constraint_params(func, skip_self=skip_self)

    def function_inference_has_duck_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """判断函数是否含 duck 参数。"""

        return self._function_has_duck_params(func, skip_self=skip_self)

    def function_inference_has_kwargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """判断函数是否含 kwargs 参数。"""

        return self._function_has_kwargs(func, skip_self=skip_self)

    def function_inference_has_union_params(self, func: HirFunction) -> bool:
        """判断函数是否含 union 参数。"""

        return self._function_has_union_params(func)

    def function_inference_has_varargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """判断函数是否含 varargs 参数。"""

        return self._function_has_varargs(func, skip_self=skip_self)

    def function_inference_infer_expr(self, expr: HirExpression) -> None:
        """为 function inference 推断表达式。"""

        self._infer_expr(expr)

    def function_inference_infer_stmt(self, stmt: HirStatement) -> None:
        """为 function inference 推断语句。"""

        self._infer_stmt(stmt)

    def function_inference_is_protocol_type(self, typ: HirType) -> bool:
        """为 function inference 判断 protocol 类型。"""

        return self._is_protocol_type(typ)

    def function_inference_protocol_storage_type(self, typ: HirType) -> HirType:
        """为 function inference 返回 protocol storage 类型。"""

        return self._protocol_storage_type(typ)

    def function_inference_resolve_class_value_param_assign(
        self, func: HirFunction
    ) -> None:
        """为 function inference 解析 class-value 参数赋值。"""

        self._resolve_class_value_param_assign(func)

    def function_inference_stmt_stops_current_flow(self, stmt: HirStatement) -> bool:
        """为 function inference 判断 flow 是否终止。"""

        return self._stmt_stops_current_flow(stmt)

    def function_inference_storage_type_context(self, typ: HirType) -> HirType:
        """为 function inference 返回 storage context 类型。"""

        return self._storage_type_context(typ)

    def function_inference_type_error_cls(self) -> type[Exception]:
        """返回 function inference 类型错误类。"""

        return self._type_error_cls

    @override
    def _infer_function(self, func: HirFunction) -> None:
        """兼容入口：委托 function inference analyzer。"""

        self._function_inference_analyzer.infer_function(func)

    @override
    def _ensure_function_inferred(self, func: HirFunction) -> None:
        """兼容入口：委托函数推断完成检查。"""

        self._function_inference_analyzer.ensure_function_inferred(func)

    def _function_effective_return_type(self, func: HirFunction) -> HirType | None:
        """兼容入口：委托有效返回类型查询。"""

        return self._function_inference_analyzer.function_effective_return_type(func)

    # Loop-inference host contract.  Iterable-family recognition and loop
    # target metadata stay together in the analyzer; state and protocol
    # queries cross the root only through these named adapters.
    def loop_inference_state(self) -> TypeInferenceState:
        """返回 loop inference 使用的函数级状态。"""

        return self._state

    def loop_inference_type_error_cls(self) -> type[Exception]:
        """返回 loop inference 类型错误类。"""

        return self._type_error_cls

    def loop_inference_assigned(self) -> set[str]:
        """返回 loop inference 的确定赋值集合。"""

        return self._state.assigned

    def loop_inference_replace_assigned(self, value: set[str]) -> None:
        """替换 loop inference 的确定赋值集合。"""

        self._state.assigned = value

    def loop_inference_deleted_refs(self) -> set[str]:
        """返回 loop inference 的 deleted-ref 集合。"""

        return self._state.deleted_refs

    def loop_inference_replace_deleted_refs(self, value: set[str]) -> None:
        """替换 loop inference 的 deleted-ref 集合。"""

        self._state.deleted_refs = value

    def loop_inference_destructor_local_receivers(self) -> set[str]:
        """返回局部构造器析构 receiver 集合。"""

        return self._state.destructor_local_constructor_receivers

    def loop_inference_replace_destructor_local_receivers(
        self, value: set[str]
    ) -> None:
        """替换局部构造器析构 receiver 集合。"""

        self._state.destructor_local_constructor_receivers = value

    def loop_inference_destructor_self_receivers(self) -> set[str]:
        """返回 self-ref 析构 receiver 集合。"""

        return self._state.destructor_self_ref_receivers

    def loop_inference_replace_destructor_self_receivers(self, value: set[str]) -> None:
        """替换 self-ref 析构 receiver 集合。"""

        self._state.destructor_self_ref_receivers = value

    def loop_inference_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """为 loop inference 转换 cref rvalue。"""

        return self._coerce_cref_rvalue(expr, expected_type)

    def loop_inference_infer_expr(self, expr: HirExpression) -> None:
        """为 loop inference 推断 iterable 表达式。"""

        self._infer_expr(expr)

    def loop_inference_infer_stmt(self, stmt: HirStatement) -> None:
        """为 loop inference 推断 body 语句。"""

        self._infer_stmt(stmt)

    def loop_inference_mark_ref_reassigned(self, name: str) -> None:
        """为 loop inference 标记 ref 重新赋值。"""

        self._mark_ref_reassigned(name)

    def loop_inference_sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """为 loop inference 返回 sequence protocol 方法。"""

        return self._sequence_protocol_methods(typ)

    def loop_inference_iterator_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """为 loop inference 返回 iterator protocol 方法。"""

        return self._iterator_protocol_methods(typ)

    def loop_inference_sequence_item_type(self, return_type: HirType | None) -> HirType:
        """为 loop inference 返回 sequence item 类型。"""

        return self._sequence_item_type(return_type)

    def loop_inference_tuple_iter_value_type(self, typ: HirTupleType) -> HirType:
        """为 loop inference 返回 tuple iterator value 类型。"""

        return self._tuple_iter_value_type(typ)

    def loop_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """为 loop inference 解析 iterable 类型。"""

        return self._type_check_analyzer.resolve_type(typ)

    def loop_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 loop inference 校验 for 目标重定义已有变量时的类型可赋值性。"""

        self._check_assignable(declared, inferred)

    def _infer_for_stmt(self, stmt: HirFor) -> None:
        """兼容入口：委托 loop inference analyzer。"""

        self._loop_inference_analyzer.infer_for_stmt(stmt)

    def _is_dict_view_type(self, typ: HirType | None) -> bool:
        """兼容入口：委托 loop analyzer 判断 dict view。"""

        return self._loop_inference_analyzer.is_dict_view_type(typ)

    # Protocol-inference host contract.  Protocol declaration, class
    # interface and runtime surface recursion stay inside the analyzer.
    @property
    def protocol_inference_module(self) -> HirModule | None:
        """返回 protocol inference 使用的当前模块。"""

        return self._module_session.module

    @protocol_inference_module.setter
    def protocol_inference_module(self, value: HirModule | None) -> None:
        """替换 protocol inference 使用的当前模块。"""

        self._module_session.module = value

    @property
    def protocol_inference_classes(self) -> dict[str, HirClass]:
        """返回 protocol inference 使用的 class 索引。"""

        return self._module_session.classes

    @protocol_inference_classes.setter
    def protocol_inference_classes(self, value: dict[str, HirClass]) -> None:
        """替换 protocol inference 使用的 class 索引。"""

        self._module_session.classes = value

    @property
    def protocol_inference_class_aliases(self) -> dict[str, HirClass]:
        """返回 protocol inference 使用的 class alias 索引。"""

        return self._module_session.class_aliases

    @protocol_inference_class_aliases.setter
    def protocol_inference_class_aliases(self, value: dict[str, HirClass]) -> None:
        """替换 protocol inference 使用的 class alias 索引。"""

        self._module_session.class_aliases = value

    @property
    def protocol_inference_type_aliases(self) -> dict[str, HirType]:
        """返回 protocol inference 使用的 type alias 索引。"""

        return self._module_session.type_aliases

    @protocol_inference_type_aliases.setter
    def protocol_inference_type_aliases(self, value: dict[str, HirType]) -> None:
        """替换 protocol inference 使用的 type alias 索引。"""

        self._module_session.type_aliases = value

    @property
    def protocol_inference_protocols(self) -> dict[str, HirProtocol]:
        """返回 protocol inference 使用的 protocol 索引。"""

        return self._module_session.protocols

    @protocol_inference_protocols.setter
    def protocol_inference_protocols(self, value: dict[str, HirProtocol]) -> None:
        """替换 protocol inference 使用的 protocol 索引。"""

        self._module_session.protocols = value

    @property
    def protocol_inference_resolving_type_aliases(self) -> set[str]:
        """返回 protocol inference 正在解析的 type alias。"""

        return self._module_session.resolving_type_aliases

    @protocol_inference_resolving_type_aliases.setter
    def protocol_inference_resolving_type_aliases(self, value: set[str]) -> None:
        """替换 protocol inference 正在解析的 type alias。"""

        self._module_session.resolving_type_aliases = value

    @property
    def protocol_inference_module_assigned(self) -> set[str]:
        """返回 protocol inference 使用的模块级确定赋值集合。"""

        return self._module_session.module_assigned

    @protocol_inference_module_assigned.setter
    def protocol_inference_module_assigned(self, value: set[str]) -> None:
        """替换 protocol inference 使用的模块级确定赋值集合。"""

        self._module_session.module_assigned = value

    @property
    def protocol_inference_grounding(self) -> GroundingSpace:
        """返回 protocol inference 使用的 grounding space。"""

        return self._module_session.grounding

    @protocol_inference_grounding.setter
    def protocol_inference_grounding(self, value: GroundingSpace) -> None:
        """替换 protocol inference 使用的 grounding space。"""

        self._module_session.grounding = value

    @property
    def protocol_inference_inferred_protocols(self) -> set[int]:
        """返回已完成推断的 protocol 标识。"""

        return self._state.inferred_protocols

    @protocol_inference_inferred_protocols.setter
    def protocol_inference_inferred_protocols(self, value: set[int]) -> None:
        """替换已完成推断的 protocol 标识。"""

        self._state.inferred_protocols = value

    @property
    def protocol_inference_inferring_protocols(self) -> set[int]:
        """返回正在推断的 protocol 标识。"""

        return self._state.inferring_protocols

    @protocol_inference_inferring_protocols.setter
    def protocol_inference_inferring_protocols(self, value: set[int]) -> None:
        """替换正在推断的 protocol 标识。"""

        self._state.inferring_protocols = value

    def protocol_inference_type_error_cls(self) -> type[Exception]:
        """返回 protocol inference 使用的类型错误类。"""

        return self._type_error_cls

    def protocol_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 protocol inference 检查类型赋值性。"""

        self._check_assignable(declared, inferred)

    def protocol_inference_replace_class_bindings(
        self, classes: dict[str, HirClass]
    ) -> dict[str, HirClass]:
        """为 protocol inference 临时替换 class 绑定。"""

        return self._replace_class_bindings(classes)

    def protocol_inference_infer_expr(self, expr: HirExpression) -> None:
        """为 protocol inference 推断子表达式。"""

        self._infer_expr(expr)

    def protocol_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """为 protocol inference 解析类型。"""

        return self._resolve_type(typ)

    def protocol_inference_bind_generic_arg_types(
        self,
        annotation: HirType,
        actual: HirType,
        generic_names: set[str],
        type_args: dict[str, HirType],
    ) -> None:
        """为 protocol inference 绑定 generic 实参类型。"""

        self._bind_generic_arg_types(annotation, actual, generic_names, type_args)

    def protocol_inference_clear_inferred_function(self, func: HirFunction) -> None:
        """为 protocol inference 清理函数推断状态。"""

        self._clear_inferred_function(func)

    def protocol_inference_closed_interface_value_mismatch(
        self, expected: HirType, actual: HirType
    ) -> str | None:
        """为 protocol inference 返回 closed-interface 不匹配诊断。"""

        return self._closed_interface_value_mismatch(expected, actual)

    def protocol_inference_complete_generic_class_type_args(
        self, target: HirClass, type_args: list[HirType]
    ) -> list[HirType]:
        """为 protocol inference 补全 generic class 默认参数。"""

        return self._complete_generic_class_type_args(target, type_args)

    def protocol_inference_generic_class_instance_for_type(
        self,
        typ: HirGenericClassType,
        target: HirClass | None = None,
    ) -> HirClass:
        """为 protocol inference 返回 generic class 具体实例。"""

        return self._generic_class_instance_for_type(typ, target)

    def protocol_inference_infer_class(self, cls: HirClass) -> None:
        """为 protocol inference 推断 class。"""

        self._infer_class(cls)

    def protocol_inference_infer_function(self, func: HirFunction) -> None:
        """为 protocol inference 推断函数。"""

        self._infer_function(func)

    def protocol_inference_infer_function_with_owner_class(
        self, func: HirFunction, owner_class: HirClass | None = None
    ) -> None:
        """为 protocol inference 在 owner class 上下文中推断函数。"""

        self._infer_function_with_owner_class(func, owner_class)

    def protocol_inference_infer_vref_expr(self, expr: HirVrefExpr) -> None:
        """为 protocol inference 推断 vref 表达式。"""

        self._infer_vref_expr(expr)

    def protocol_inference_is_subclass(self, cls_name: str, base_name: str) -> bool:
        """为 protocol inference 判断 class 继承关系。"""

        return self._is_subclass(cls_name, base_name)

    def protocol_inference_resolve_method_by_call(
        self, cls: HirClass, method_name: str, call: HirCall
    ) -> HirFunction | None:
        """为 protocol inference 按调用实参解析方法。"""

        return self._resolve_method_by_call(cls, method_name, call)

    def protocol_inference_substitute_type_args(
        self, typ: HirType, type_args: Mapping[str, HirType]
    ) -> HirType:
        """为 protocol inference 替换 generic 类型参数。"""

        return self._substitute_type_args(typ, type_args)

    def protocol_inference_substitute_type_object_exprs[
        NodeT: (HirExpression, HirStatement)
    ](self, node: NodeT, type_args: Mapping[str, HirType]) -> NodeT:
        """为 protocol inference 替换 type-object 表达式。"""

        return self._substitute_type_object_exprs(node, type_args)

    def protocol_inference_validate_closed_interface_signature_defaults(
        self, method: HirFunction
    ) -> None:
        """为 protocol inference 校验 closed-interface 签名默认值。"""

        self._validate_closed_interface_signature_defaults(method)

    def _cache_protocol_runtime_classes(self) -> None:
        """兼容入口：缓存 protocol runtime class 映射。"""

        self._protocol_inference_analyzer.cache_protocol_runtime_classes()

    def _check_explicit_protocol_impls(self, cls: HirClass) -> None:
        """兼容入口：校验 class 的显式 protocol 实现。"""

        self._protocol_inference_analyzer.check_explicit_protocol_impls(cls)

    @override
    def _check_protocol_return_value(
        self, protocol_type: HirType, expr: HirExpression
    ) -> None:
        """兼容入口：校验 protocol 返回值。"""

        self._protocol_inference_analyzer.check_protocol_return_value(
            protocol_type, expr
        )

    def _class_associated_type_base_bindings(self, cls: HirClass) -> dict[str, HirType]:
        """兼容入口：返回 class 基类 associated type 绑定。"""

        return self._protocol_inference_analyzer.class_associated_type_base_bindings(
            cls
        )

    def _class_associated_type_decls(
        self, cls: HirClass
    ) -> list[HirAssociatedTypeDecl]:
        """兼容入口：返回 class associated type 声明。"""

        return self._protocol_inference_analyzer.class_associated_type_decls(cls)

    def _class_associated_type_defaults(self, cls: HirClass) -> dict[str, HirType]:
        """兼容入口：返回 class associated type 默认值。"""

        return self._protocol_inference_analyzer.class_associated_type_defaults(cls)

    @override
    def _class_concrete_method_for_requirement(
        self, cls: HirClass, requirement: HirFunction
    ) -> HirFunction | None:
        """兼容入口：返回 requirement 的 concrete class 方法。"""

        return self._protocol_inference_analyzer.class_concrete_method_for_requirement(
            cls, requirement
        )

    @override
    def _class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """兼容入口：返回 class interface hard requirements。"""

        return (
            self._protocol_inference_analyzer.class_hard_requirement_methods_for_type(
                interface_type
            )
        )

    def _class_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """兼容入口：返回 class interface method surface。"""

        return self._protocol_inference_analyzer.class_interface_methods_for_type(
            interface_type
        )

    def _class_interface_runtime_bindings(
        self, interface_type: HirType
    ) -> dict[str, HirType]:
        """兼容入口：返回 class interface runtime 绑定。"""

        return self._protocol_inference_analyzer.class_interface_runtime_bindings(
            interface_type
        )

    @override
    def _class_interface_type_name(self, typ: HirType | None) -> str | None:
        """兼容入口：返回 class interface 类型名称。"""

        return self._protocol_inference_analyzer.class_interface_type_name(typ)

    def _class_missing_associated_type_bindings_for_interface(
        self, interface_type: HirType, actual_cls: HirClass
    ) -> list[str]:
        """兼容入口：返回 class interface 缺失的 associated type 绑定。"""

        analyzer = self._protocol_inference_analyzer
        return analyzer.class_missing_associated_type_bindings_for_interface(
            interface_type, actual_cls
        )

    def _class_missing_interface_methods_for_type(
        self, interface_type: HirType, actual_cls: HirClass
    ) -> list[HirFunction]:
        """兼容入口：返回 class interface 缺失的方法。"""

        return (
            self._protocol_inference_analyzer.class_missing_interface_methods_for_type(
                interface_type, actual_cls
            )
        )

    def _class_requirement_key(self, method: HirFunction) -> tuple[object, ...]:
        """兼容入口：返回 class requirement 键。"""

        return self._protocol_inference_analyzer.class_requirement_key(method)

    def _class_runtime_interface_method(
        self,
        method: HirFunction,
        bindings: dict[str, HirType],
        interface_key: str,
        owner_base_name: str,
    ) -> HirFunction:
        """兼容入口：物化 class runtime interface 方法。"""

        return self._protocol_inference_analyzer.class_runtime_interface_method(
            method, bindings, interface_key, owner_base_name
        )

    @override
    def _class_satisfies_class_interface(
        self, actual_type: HirType, interface_type: HirType
    ) -> bool | None:
        """兼容入口：判断 class 是否满足 class interface。"""

        return self._protocol_inference_analyzer.class_satisfies_class_interface(
            actual_type, interface_type
        )

    @override
    def _class_satisfies_protocol(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        """兼容入口：判断 class 是否结构满足 protocol。"""

        return self._protocol_inference_analyzer.class_satisfies_protocol(
            cls_type, protocol_type
        )

    def _class_satisfies_protocol_runtime(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        """兼容入口：判断 class 是否满足 runtime protocol。"""

        return self._protocol_inference_analyzer.class_satisfies_protocol_runtime(
            cls_type, protocol_type
        )

    @override
    def _coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """兼容入口：转换 protocol 值。"""

        return self._protocol_inference_analyzer.coerce_protocol_value(
            expected_type, expr
        )

    @override
    def _ensure_class_interface_can_be_runtime_vref(
        self, interface_type: HirType
    ) -> None:
        """兼容入口：校验 class interface 可用于 runtime vref。"""

        self._protocol_inference_analyzer.ensure_class_interface_can_be_runtime_vref(
            interface_type
        )

    def _ensure_concrete_class(self, cls: HirClass, context: str) -> None:
        """兼容入口：校验 class 可具体实例化。"""

        self._protocol_inference_analyzer.ensure_concrete_class(cls, context)

    @override
    def _ensure_protocol_can_be_runtime_vref(self, protocol_type: HirType) -> None:
        """兼容入口：校验 protocol 可用于 runtime vref。"""

        self._protocol_inference_analyzer.ensure_protocol_can_be_runtime_vref(
            protocol_type
        )

    def _infer_protocol(self, protocol: HirProtocol) -> None:
        """兼容入口：推断 protocol 声明。"""

        self._protocol_inference_analyzer.infer_protocol(protocol)

    @override
    def _is_class_interface_type(self, typ: HirType | None) -> bool:
        """兼容入口：判断 class interface 类型。"""

        return self._protocol_inference_analyzer.is_class_interface_type(typ)

    @override
    def _is_protocol_type(self, typ: HirType) -> bool:
        """兼容入口：判断 protocol 类型。"""

        return self._protocol_inference_analyzer.is_protocol_type(typ)

    def _iterator_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """兼容入口：返回 iterator protocol 方法对。"""

        return self._protocol_inference_analyzer.iterator_protocol_methods(typ)

    @override
    def _normalize_class_interface_target_type(self, typ: HirType) -> HirType:
        """兼容入口：规范化 class interface target 类型。"""

        return self._protocol_inference_analyzer.normalize_class_interface_target_type(
            typ
        )

    def _protocol_interface_methods(self, protocol_type: HirType) -> list[HirFunction]:
        """兼容入口：返回 protocol interface 方法。"""

        return self._protocol_inference_analyzer.protocol_interface_methods(
            protocol_type
        )

    def _protocol_runtime_key(self, protocol_type: HirType) -> str:
        """兼容入口：返回 protocol runtime 键。"""

        return self._protocol_inference_analyzer.protocol_runtime_key(protocol_type)

    @override
    def _protocol_storage_type(self, typ: HirType) -> HirType:
        """兼容入口：返回 protocol storage 类型。"""

        return self._protocol_inference_analyzer.protocol_storage_type(typ)

    def _record_class_interface_runtime_target(self, interface_type: HirType) -> None:
        """兼容入口：记录 class interface runtime target。"""

        self._protocol_inference_analyzer.record_class_interface_runtime_target(
            interface_type
        )

    def _resolve_sequence_getitem(
        self, obj_type: HirType, expr: HirSubscript
    ) -> HirFunction | None:
        """兼容入口：解析 sequence getitem 方法。"""

        return self._protocol_inference_analyzer.resolve_sequence_getitem(
            obj_type, expr
        )

    @override
    def _resolve_sequence_setitem(
        self, obj_type: HirType, expr: HirSubscript, value: HirExpression
    ) -> HirFunction | None:
        """兼容入口：解析 sequence setitem 方法。"""

        return self._protocol_inference_analyzer.resolve_sequence_setitem(
            obj_type, expr, value
        )

    def _sequence_item_type(self, return_type: HirType | None) -> HirType:
        """兼容入口：返回 sequence 协议元素类型。"""

        return self._protocol_inference_analyzer.sequence_item_type(return_type)

    def _sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """兼容入口：返回 sequence protocol 方法对。"""

        return self._protocol_inference_analyzer.sequence_protocol_methods(typ)

    # Call-expression host contract.  The analyzer owns the call-family
    # recursion; only named cross-feature services pass through the root.
    @property
    def call_expression_module(self) -> HirModule | None:
        """返回 call-expression 使用的当前模块。"""

        return self._module_session.module

    @call_expression_module.setter
    def call_expression_module(self, value: HirModule | None) -> None:
        """替换 call-expression 使用的当前模块。"""

        self._module_session.module = value

    @property
    def call_expression_classes(self) -> dict[str, HirClass]:
        """返回 call-expression 使用的 class 索引。"""

        return self._module_session.classes

    @call_expression_classes.setter
    def call_expression_classes(self, value: dict[str, HirClass]) -> None:
        """替换 call-expression 使用的 class 索引。"""

        self._module_session.classes = value

    @property
    def call_expression_class_aliases(self) -> dict[str, HirClass]:
        """返回 call-expression 使用的 class alias 索引。"""

        return self._module_session.class_aliases

    @call_expression_class_aliases.setter
    def call_expression_class_aliases(self, value: dict[str, HirClass]) -> None:
        """替换 call-expression 使用的 class alias 索引。"""

        self._module_session.class_aliases = value

    @property
    def call_expression_type_aliases(self) -> dict[str, HirType]:
        """返回 call-expression 使用的 type alias 索引。"""

        return self._module_session.type_aliases

    @call_expression_type_aliases.setter
    def call_expression_type_aliases(self, value: dict[str, HirType]) -> None:
        """替换 call-expression 使用的 type alias 索引。"""

        self._module_session.type_aliases = value

    @property
    def call_expression_protocols(self) -> dict[str, HirProtocol]:
        """返回 call-expression 使用的 protocol 索引。"""

        return self._module_session.protocols

    @call_expression_protocols.setter
    def call_expression_protocols(self, value: dict[str, HirProtocol]) -> None:
        """替换 call-expression 使用的 protocol 索引。"""

        self._module_session.protocols = value

    @property
    def call_expression_resolving_type_aliases(self) -> set[str]:
        """返回 call-expression 正在解析的 type alias。"""

        return self._module_session.resolving_type_aliases

    @call_expression_resolving_type_aliases.setter
    def call_expression_resolving_type_aliases(self, value: set[str]) -> None:
        """替换 call-expression 正在解析的 type alias。"""

        self._module_session.resolving_type_aliases = value

    @property
    def call_expression_module_assigned(self) -> set[str]:
        """返回 call-expression 使用的模块级确定赋值集合。"""

        return self._module_session.module_assigned

    @call_expression_module_assigned.setter
    def call_expression_module_assigned(self, value: set[str]) -> None:
        """替换 call-expression 使用的模块级确定赋值集合。"""

        self._module_session.module_assigned = value

    @property
    def call_expression_grounding(self) -> GroundingSpace:
        """返回 call-expression 使用的 grounding space。"""

        return self._module_session.grounding

    @call_expression_grounding.setter
    def call_expression_grounding(self, value: GroundingSpace) -> None:
        """替换 call-expression 使用的 grounding space。"""

        self._module_session.grounding = value

    def call_expression_type_error_cls(self) -> type[Exception]:
        """返回 call-expression 使用的类型错误类。"""

        return self._type_error_cls

    def call_expression_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 call-expression 检查类型赋值性。"""

        self._check_assignable(declared, inferred)

    def call_expression_replace_class_bindings(
        self, classes: dict[str, HirClass]
    ) -> dict[str, HirClass]:
        """为 call-expression 临时替换 class 绑定。"""

        return self._replace_class_bindings(classes)

    def call_expression_infer_expr(self, expr: HirExpression) -> None:
        """为 call-expression 推断子表达式。"""

        self._infer_expr(expr)

    def call_expression_resolve_type(self, typ: HirType | None) -> HirType | None:
        """为 call-expression 解析类型。"""

        return self._resolve_type(typ)

    @property
    def call_expression_allow_builtin_exception_constructor_call(self) -> bool:
        """为 call-expression 协作者提供 allow builtin exception constructor call 能力。"""
        return self._state.allow_builtin_exception_constructor_call

    @call_expression_allow_builtin_exception_constructor_call.setter
    def call_expression_allow_builtin_exception_constructor_call(
        self, value: bool
    ) -> None:
        """为 call-expression 协作者提供 allow builtin exception constructor call 能力。"""
        self._state.allow_builtin_exception_constructor_call = value

    @property
    def call_expression_allow_destructor_exception_constructor_call(self) -> bool:
        """为 call-expression 协作者提供 allow destructor exception constructor call 能力。"""
        return self._state.allow_destructor_exception_constructor_call

    @call_expression_allow_destructor_exception_constructor_call.setter
    def call_expression_allow_destructor_exception_constructor_call(
        self, value: bool
    ) -> None:
        """为 call-expression 协作者提供 allow destructor exception constructor call 能力。"""
        self._state.allow_destructor_exception_constructor_call = value

    @property
    def call_expression_assigned(self) -> set[str]:
        """为 call-expression 协作者提供 assigned 能力。"""
        return self._state.assigned

    @call_expression_assigned.setter
    def call_expression_assigned(self, value: set[str]) -> None:
        """为 call-expression 协作者提供 assigned 能力。"""
        self._state.assigned = value

    @property
    def call_expression_current_generic_params(self) -> list[HirGenericParam]:
        """为 call-expression 协作者提供 current generic params 能力。"""
        return self._state.current_generic_params

    @call_expression_current_generic_params.setter
    def call_expression_current_generic_params(
        self, value: list[HirGenericParam]
    ) -> None:
        """为 call-expression 协作者提供 current generic params 能力。"""
        self._state.current_generic_params = value

    @property
    def call_expression_destructor_local_constructor_receivers(self) -> set[str]:
        """为 call-expression 协作者提供 destructor local constructor receivers 能力。"""
        return self._state.destructor_local_constructor_receivers

    @call_expression_destructor_local_constructor_receivers.setter
    def call_expression_destructor_local_constructor_receivers(
        self, value: set[str]
    ) -> None:
        """为 call-expression 协作者提供 destructor local constructor receivers 能力。"""
        self._state.destructor_local_constructor_receivers = value

    @property
    def call_expression_destructor_self_ref_receivers(self) -> set[str]:
        """为 call-expression 协作者提供 destructor self ref receivers 能力。"""
        return self._state.destructor_self_ref_receivers

    @call_expression_destructor_self_ref_receivers.setter
    def call_expression_destructor_self_ref_receivers(self, value: set[str]) -> None:
        """为 call-expression 协作者提供 destructor self ref receivers 能力。"""
        self._state.destructor_self_ref_receivers = value

    @property
    def call_expression_generic_class_instances(
        self,
    ) -> dict[GenericClassInstanceKey, HirClass]:
        """为 call-expression 协作者提供 generic class instances 能力。"""
        return self._state.generic_class_instances

    @call_expression_generic_class_instances.setter
    def call_expression_generic_class_instances(
        self, value: dict[GenericClassInstanceKey, HirClass]
    ) -> None:
        """为 call-expression 协作者提供 generic class instances 能力。"""
        self._state.generic_class_instances = value

    @property
    def call_expression_mono_instances(self) -> list[HirFunction]:
        """为 call-expression 协作者提供 mono instances 能力。"""
        return self._state.mono_instances

    @call_expression_mono_instances.setter
    def call_expression_mono_instances(self, value: list[HirFunction]) -> None:
        """为 call-expression 协作者提供 mono instances 能力。"""
        self._state.mono_instances = value

    @property
    def call_expression_unpack_temp_counter(self) -> int:
        """为 call-expression 协作者提供 unpack temp counter 能力。"""
        return self._state.unpack_temp_counter

    @call_expression_unpack_temp_counter.setter
    def call_expression_unpack_temp_counter(self, value: int) -> None:
        """为 call-expression 协作者提供 unpack temp counter 能力。"""
        self._state.unpack_temp_counter = value

    def call_expression_next_unpack_temp_counter(self) -> int:
        """为 call-expression 协作者提供 next unpack temp counter 能力。"""
        return self._next_unpack_temp_counter()

    def call_expression_callable_runtime_param_type(
        self, param_type: HirType
    ) -> HirType:
        """为 call-expression 协作者提供 callable runtime param type 能力。"""
        return self._callable_runtime_param_type(param_type)

    def call_expression_callable_params(
        self, func: HirFunction, *, param_offset: int = 0
    ) -> list[HirParam]:
        """为 call-expression 协作者提供 callable params 能力。"""
        return self._callable_params(func, param_offset=param_offset)

    def call_expression_check_call_kwargs(
        self, func: HirFunction, call: HirCall
    ) -> None:
        """为 call-expression 协作者提供 check call kwargs 能力。"""
        self._check_call_kwargs(func, call)

    def call_expression_check_explicit_numeric_conversion_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 call-expression 协作者提供 check explicit numeric conversion assignable 能力。"""
        self._check_explicit_numeric_conversion_assignable(declared, inferred)

    def call_expression_class_concrete_method_for_requirement(
        self, cls: HirClass, requirement: HirFunction
    ) -> HirFunction | None:
        """为 call-expression 协作者提供 class concrete method for requirement 能力。"""
        return self._class_concrete_method_for_requirement(cls, requirement)

    def call_expression_class_field_types_for_attr_object(
        self, obj_type: HirType
    ) -> dict[str, HirType]:
        """为 call-expression 协作者提供 class field types for attr object 能力。"""
        return self._expression_form_analyzer.class_field_types_for_attr_object(
            cast(HirUnresolvedType, obj_type)
        )

    def call_expression_class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """为 call-expression 协作者提供 class hard requirement methods for type 能力。"""
        return self._class_hard_requirement_methods_for_type(interface_type)

    def call_expression_class_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """为 call-expression 协作者提供 class interface methods for type 能力。"""
        return self._class_interface_methods_for_type(interface_type)

    def call_expression_class_interface_runtime_bindings(
        self, interface_type: HirType
    ) -> dict[str, HirType]:
        """为 call-expression 协作者提供 class interface runtime bindings 能力。"""
        return self._class_interface_runtime_bindings(interface_type)

    def call_expression_class_interface_type_name(
        self, typ: HirType | None
    ) -> str | None:
        """为 call-expression 协作者提供 class interface type name 能力。"""
        return self._class_interface_type_name(typ)

    def call_expression_class_requirement_key(
        self, method: HirFunction
    ) -> tuple[object, ...]:
        """为 call-expression 协作者提供 class requirement key 能力。"""
        return self._class_requirement_key(method)

    def call_expression_class_runtime_interface_method(
        self,
        method: HirFunction,
        bindings: dict[str, HirType],
        interface_key: str,
        owner_base_name: str,
    ) -> HirFunction:
        """为 call-expression 协作者提供 class runtime interface method 能力。"""
        return self._class_runtime_interface_method(
            method, bindings, interface_key, owner_base_name
        )

    def call_expression_coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """为 call-expression 协作者提供 coerce argument expr 能力。"""
        return self._coerce_argument_expr(expr, expected_type)

    def call_expression_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """为 call-expression 协作者提供 coerce protocol value 能力。"""
        return self._coerce_protocol_value(expected_type, expr)

    def call_expression_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """为 call-expression 协作者提供 coerce cref rvalue 能力。"""
        return self._coerce_cref_rvalue(expr, expected_type)

    def call_expression_complete_and_coerce_call_args(
        self,
        call: HirCall,
        func: HirFunction,
        *,
        skip_self: bool = False,
        closed_interface: bool = False,
    ) -> None:
        """为 call-expression 协作者提供 complete and coerce call args 能力。"""
        self._complete_and_coerce_call_args(
            call, func, skip_self=skip_self, closed_interface=closed_interface
        )

    def call_expression_current_function_is_destructor(self) -> bool:
        """为 call-expression 协作者提供 current function is destructor 能力。"""
        return self._current_function_is_destructor()

    def call_expression_check_function_value_runtime_escape(
        self, declared: HirType, value: HirExpression, *, context: str = "assignment"
    ) -> None:
        """为 call-expression 协作者提供 check function value runtime escape 能力。"""
        self._check_function_value_runtime_escape(declared, value, context=context)

    def call_expression_ensure_concrete_class(
        self, cls: HirClass, context: str
    ) -> None:
        """为 call-expression 协作者提供 ensure concrete class 能力。"""
        self._ensure_concrete_class(cls, context)

    def call_expression_function_effective_return_type(
        self, func: HirFunction
    ) -> HirType | None:
        """为 call-expression 协作者提供 function effective return type 能力。"""
        return self._function_effective_return_type(func)

    def call_expression_function_has_class_constraint_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """为 call-expression 协作者提供 function has class constraint params 能力。"""
        return self._function_has_class_constraint_params(func, skip_self=skip_self)

    def call_expression_function_has_duck_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """为 call-expression 协作者提供 function has duck params 能力。"""
        return self._function_has_duck_params(func, skip_self=skip_self)

    def call_expression_function_has_kwargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """为 call-expression 协作者提供 function has kwargs 能力。"""
        return self._function_has_kwargs(func, skip_self=skip_self)

    def call_expression_function_has_union_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """为 call-expression 协作者提供 function has union params 能力。"""
        return self._function_has_union_params(func, skip_self=skip_self)

    def call_expression_function_has_varargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """为 call-expression 协作者提供 function has varargs 能力。"""
        return self._function_has_varargs(func, skip_self=skip_self)

    def call_expression_infer_attr_expr(self, expr: HirExpression) -> None:
        """为 call-expression 协作者提供 infer attr expr 能力。"""
        self._infer_attr_expr(expr)

    def call_expression_infer_builtin_attr_call(self, expr: HirCall) -> bool:
        """为 call-expression 协作者提供 infer builtin attr call 能力。"""
        return self._infer_builtin_attr_call(expr)

    def call_expression_infer_builtin_name_call(self, expr: HirCall) -> bool:
        """为 call-expression 协作者提供 infer builtin name call 能力。"""
        return self._infer_builtin_name_call(expr)

    def call_expression_infer_class(self, cls: HirClass) -> None:
        """为 call-expression 协作者提供 infer class 能力。"""
        self._infer_class(cls)

    def call_expression_infer_function(self, func: HirFunction) -> None:
        """为 call-expression 协作者提供 infer function 能力。"""
        self._infer_function(func)

    def call_expression_infer_function_with_owner_class(
        self, func: HirFunction, owner_class: HirClass | None = None
    ) -> None:
        """为 call-expression 协作者提供 infer function with owner class 能力。"""
        self._infer_function_with_owner_class(func, owner_class)

    def call_expression_infer_generic_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> dict[str, HirType] | None:
        """为 call-expression 协作者提供 infer generic args 能力。"""
        return self._infer_generic_args(func, args, kwargs, skip_self=skip_self)

    def call_expression_is_class_interface_type(self, typ: HirType | None) -> bool:
        """为 call-expression 协作者提供 is class interface type 能力。"""
        return self._is_class_interface_type(typ)

    def call_expression_is_exception_class(self, cls: HirClass) -> bool:
        """为 call-expression 协作者提供 is exception class 能力。"""
        return self._is_exception_class(cls)

    def call_expression_is_protocol_type(self, typ: HirType) -> bool:
        """为 call-expression 协作者提供 is protocol type 能力。"""
        return self._is_protocol_type(typ)

    def call_expression_is_readonly_expr(self, expr: HirExpression) -> bool:
        """为 call-expression 协作者提供 is readonly expr 能力。"""
        return self._is_readonly_expr(expr)

    def call_expression_monomorphize(
        self, func: HirFunction, type_args: Mapping[str, HirType]
    ) -> HirFunction | None:
        """为 call-expression 协作者提供 monomorphize 能力。"""
        return self._monomorphize(func, type_args)

    def call_expression_monomorphize_class_constraint_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        """为 call-expression 协作者提供 monomorphize class constraint params 能力。"""
        return self._monomorphize_class_constraint_params(
            func, args, kwargs, skip_self=skip_self, owner_class=owner_class
        )

    def call_expression_monomorphize_duck_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        """为 call-expression 协作者提供 monomorphize duck params 能力。"""
        return self._monomorphize_duck_params(
            func, args, kwargs, skip_self=skip_self, owner_class=owner_class
        )

    def call_expression_monomorphize_kwargs(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
        call_expr: HirCall | None = None,
    ) -> HirFunction | None:
        """为 call-expression 协作者提供 monomorphize kwargs 能力。"""
        return self._monomorphize_kwargs(
            func,
            args,
            kwargs,
            skip_self=skip_self,
            owner_class=owner_class,
            call_expr=call_expr,
        )

    def call_expression_monomorphize_union_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        """为 call-expression 协作者提供 monomorphize union params 能力。"""
        return self._monomorphize_union_params(
            func, args, kwargs, skip_self=skip_self, owner_class=owner_class
        )

    def call_expression_monomorphize_varargs(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
        call_expr: HirCall | None = None,
    ) -> HirFunction | None:
        """为 call-expression 协作者提供 monomorphize varargs 能力。"""
        return self._monomorphize_varargs(
            func,
            args,
            kwargs,
            skip_self=skip_self,
            owner_class=owner_class,
            call_expr=call_expr,
        )

    def call_expression_box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        """为 call-expression 协作者提供 box variant expr 能力。"""
        return self._box_variant_expr(target_type, value)

    def call_expression_coerce_selected_ref_like_variant_member(
        self, expr: HirVariantConsExpr
    ) -> None:
        """为 call-expression 协作者提供 coerce selected ref like variant member 能力。"""
        self._coerce_selected_ref_like_variant_member(expr)

    def call_expression_protocol_interface_methods(
        self, protocol_type: HirType
    ) -> list[HirFunction]:
        """为 call-expression 协作者提供 protocol interface methods 能力。"""
        return self._protocol_interface_methods(protocol_type)

    def call_expression_protocol_runtime_key(self, protocol_type: HirType) -> str:
        """为 call-expression 协作者提供 protocol runtime key 能力。"""
        return self._protocol_runtime_key(protocol_type)

    def call_expression_resolve_constructor(
        self, cls: HirClass, class_name: str, expr: HirCall | HirNewExpr
    ) -> HirFunction | None:
        """为 call-expression 协作者提供 resolve constructor 能力。"""
        return self._resolve_constructor(cls, class_name, expr)

    def call_expression_resolve_function_call(
        self, expr: HirCall
    ) -> HirFunction | None:
        """为 call-expression 协作者提供 resolve function call 能力。"""
        return self._resolve_function_call(expr)

    def call_expression_resolve_module_attr_call(self, expr: HirCall) -> bool:
        """为 call-expression 协作者提供 resolve module attr call 能力。"""
        return self._resolve_module_attr_call(expr)

    def call_expression_resolve_variant_method_call(
        self, expr: HirCall, obj_type: HirType | None
    ) -> list[tuple[int, HirType, HirFunction]] | None:
        """为 call-expression 协作者提供 resolve variant method call 能力。"""
        return self._resolve_variant_method_call(expr, obj_type)

    def call_expression_select_variant_member(
        self, variant_type: HirType, value_type: HirType
    ) -> int | None:
        """为 call-expression 协作者提供 select variant member 能力。"""
        return self._select_variant_member(variant_type, value_type)

    def call_expression_substitute_type_args(
        self, typ: HirType, type_args: Mapping[str, HirType]
    ) -> HirType:
        """为 call-expression 协作者提供 substitute type args 能力。"""
        return self._substitute_type_args(typ, type_args)

    def call_expression_substitute_type_object_exprs[
        NodeT: (HirExpression, HirStatement)
    ](self, node: NodeT, type_args: Mapping[str, HirType]) -> NodeT:
        """为 call-expression 协作者提供 substitute type object exprs 能力。"""
        return self._substitute_type_object_exprs(node, type_args)

    def _infer_call_expr(self, expr: HirCall) -> None:
        """兼容入口：委托 call-expression analyzer。"""

        self._call_expression_analyzer.infer_call_expr(expr)

    def _destructor_bound_names_in_match_case(self, case: HirMatchCase) -> set[str]:
        """兼容入口：收集析构函数 match case 绑定名称。"""

        return self._call_expression_analyzer.destructor_bound_names_in_match_case(case)

    def _complete_generic_class_type_args(
        self, target: HirClass, type_args: list[HirType]
    ) -> list[HirType]:
        """兼容入口：补全泛型 class 的默认类型参数。"""

        return self._call_expression_analyzer.complete_generic_class_type_args(
            target, type_args
        )

    def _generic_class_instance_for_type(
        self,
        typ: HirGenericClassType,
        target: HirClass | None = None,
    ) -> HirClass:
        """兼容入口：返回泛型 class 的具体实例。"""

        return self._call_expression_analyzer.generic_class_instance_for_type(
            typ, target
        )

    def _destructor_class_has_cleanup_risk(
        self, cls: HirClass, visiting: set[int]
    ) -> bool:
        """兼容入口：判断 class 的 cleanup 风险。"""

        return self._call_expression_analyzer.destructor_class_has_cleanup_risk(
            cls, visiting
        )

    def _destructor_constructor_call_is_static_no_unwind(
        self,
        target: HirClass,
        ctor: HirFunction | None,
        *,
        require_current_destructor: bool = True,
    ) -> bool:
        """兼容入口：判断析构构造调用是否静态无 unwind。"""

        return self._call_expression_analyzer.destructor_constructor_call_is_static_no_unwind(
            target,
            ctor,
            require_current_destructor=require_current_destructor,
        )

    def _destructor_constructor_expr_class(self, expr: HirCall) -> HirClass | None:
        """兼容入口：返回析构构造表达式的 class。"""

        return self._call_expression_analyzer.destructor_constructor_expr_class(expr)

    def _destructor_expr_is_safe_local_constructor_field_receiver(
        self,
        expr: HirExpression | None,
        local_receivers: set[str],
    ) -> bool:
        """兼容入口：判断安全的局部构造字段 receiver。"""

        analyzer = self._call_expression_analyzer
        return analyzer.destructor_expr_is_safe_local_constructor_field_receiver(
            expr, local_receivers
        )

    def _check_destructor_call_boundary(
        self,
        target: HirFunction | None,
        *,
        allow_self_method: bool = False,
        allow_self_field_method: bool = False,
        allow_local_constructor_method: bool = False,
    ) -> None:
        """兼容入口：校验析构函数调用边界。"""

        self._call_expression_analyzer.check_destructor_call_boundary(
            target,
            allow_self_method=allow_self_method,
            allow_self_field_method=allow_self_field_method,
            allow_local_constructor_method=allow_local_constructor_method,
        )

    def _coerce_closed_interface_argument_for_param(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None = None,
        source_name: str,
        source_label: str,
    ) -> HirExpression:
        """兼容入口：转换 closed-interface 实参。"""

        return (
            self._call_expression_analyzer.coerce_closed_interface_argument_for_param(
                arg,
                param,
                generic_params=generic_params,
                source_name=source_name,
                source_label=source_label,
            )
        )

    def _runtime_kw_unpack_overload_target(
        self,
        expr: HirCall,
        overloads: OverloadSetView[HirFunction] | OverloadSetView[HirNode] | None,
        display_name: str,
    ) -> HirFunction | None:
        """兼容入口：选择 runtime keyword-unpack overload。"""

        return self._call_expression_analyzer.runtime_kw_unpack_overload_target(
            expr, overloads, display_name
        )

    def _expand_runtime_kw_star_call_args_for_function(
        self,
        expr: HirCall,
        target: HirFunction,
        *,
        skip_self: bool = False,
    ) -> None:
        """兼容入口：展开函数 runtime keyword-star 参数。"""

        self._call_expression_analyzer.expand_runtime_kw_star_call_args_for_function(
            expr, target, skip_self=skip_self
        )

    def _infer_generic_class_cons_expr(self, expr: HirGenericClassConsExpr) -> None:
        """兼容入口：推断泛型 class 构造表达式。"""

        self._call_expression_analyzer.infer_generic_class_cons_expr(expr)

    def _infer_generic_class_type_object_expr(
        self, expr: HirGenericClassTypeObjectExpr
    ) -> None:
        """兼容入口：推断泛型 class type-object 表达式。"""

        self._call_expression_analyzer.infer_generic_class_type_object_expr(expr)

    def _expand_kw_star_call_args(
        self, expr: HirCall | HirGenericClassConsExpr
    ) -> None:
        """兼容入口：展开静态 keyword-star 参数。"""

        self._call_expression_analyzer.expand_kw_star_call_args(expr)

    def _single_constructor_candidate(self, target: HirClass) -> HirFunction | None:
        """兼容入口：返回唯一构造函数候选。"""

        return self._call_expression_analyzer.single_constructor_candidate(target)

    def _check_interface_call_args_closed_abi(
        self,
        call: HirCall,
        func: HirFunction,
        *,
        skip_self: bool = False,
    ) -> None:
        """兼容入口：校验 interface 调用实参 closed ABI。"""

        self._call_expression_analyzer.check_interface_call_args_closed_abi(
            call, func, skip_self=skip_self
        )

    @override
    def _interface_callable_label(self, func: HirFunction | None) -> str:
        """兼容入口：返回 interface callable 诊断标签。"""

        return self._call_expression_analyzer.interface_callable_label(func)

    @override
    def _box_closed_interface_variant_expr(
        self, expected: HirVariantType, arg: HirExpression
    ) -> HirExpression:
        """兼容入口：为 closed interface 装箱 variant 实参。"""

        return self._call_expression_analyzer.box_closed_interface_variant_expr(
            expected, arg
        )

    @override
    def _closed_interface_value_mismatch(
        self, expected: HirType, actual: HirType
    ) -> str | None:
        """兼容入口：返回 closed-interface 值不匹配诊断。"""

        return self._call_expression_analyzer.closed_interface_value_mismatch(
            expected, actual
        )

    @override
    def _class_static_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """兼容入口：返回 class interface 静态方法集合。"""

        return self._call_expression_analyzer.class_static_interface_methods_for_type(
            interface_type
        )

    # Flow-inference host contract.  Branch, loop and try state transitions
    # stay inside the analyzer; the root only exposes named collaborators and
    # compatibility entry points used by statement/match/function analyzers.
    @property
    def flow_inference_assigned(self) -> set[str]:
        """返回 flow inference 的确定赋值集合。"""

        return self._state.assigned

    @flow_inference_assigned.setter
    def flow_inference_assigned(self, value: set[str]) -> None:
        """替换 flow inference 的确定赋值集合。"""

        self._state.assigned = value

    @property
    def flow_inference_classes(self) -> dict[str, HirClass]:
        """返回 flow inference 的 class 索引。"""

        return self._module_session.classes

    @flow_inference_classes.setter
    def flow_inference_classes(self, value: dict[str, HirClass]) -> None:
        """替换 flow inference 的 class 索引。"""

        self._module_session.classes = value

    @property
    def flow_inference_deleted_refs(self) -> set[str]:
        """返回 flow inference 的 deleted-ref 集合。"""

        return self._state.deleted_refs

    @flow_inference_deleted_refs.setter
    def flow_inference_deleted_refs(self, value: set[str]) -> None:
        """替换 flow inference 的 deleted-ref 集合。"""

        self._state.deleted_refs = value

    @property
    def flow_inference_local_constructor_receivers(self) -> set[str]:
        """返回 flow inference 的局部构造器析构 receiver。"""

        return self._state.destructor_local_constructor_receivers

    @flow_inference_local_constructor_receivers.setter
    def flow_inference_local_constructor_receivers(self, value: set[str]) -> None:
        """替换 flow inference 的局部构造器析构 receiver。"""

        self._state.destructor_local_constructor_receivers = value

    @property
    def flow_inference_self_ref_receivers(self) -> set[str]:
        """返回 flow inference 的 self-ref 析构 receiver。"""

        return self._state.destructor_self_ref_receivers

    @flow_inference_self_ref_receivers.setter
    def flow_inference_self_ref_receivers(self, value: set[str]) -> None:
        """替换 flow inference 的 self-ref 析构 receiver。"""

        self._state.destructor_self_ref_receivers = value

    @property
    def flow_inference_except_depth(self) -> int:
        """返回当前 except 嵌套深度。"""

        return self._state.except_depth

    @flow_inference_except_depth.setter
    def flow_inference_except_depth(self, value: int) -> None:
        """更新当前 except 嵌套深度。"""

        self._state.except_depth = value

    @property
    def flow_inference_match_narrowing_stack(self) -> list[dict[str, HirType]]:
        """返回 flow inference 的 narrowing 栈。"""

        return self._state.match_narrowing_stack

    @flow_inference_match_narrowing_stack.setter
    def flow_inference_match_narrowing_stack(
        self, value: list[dict[str, HirType]]
    ) -> None:
        """替换 flow inference 的 narrowing 栈。"""

        self._state.match_narrowing_stack = value

    def flow_inference_type_error_cls(self) -> type[Exception]:
        """返回 flow inference 使用的类型错误类。"""

        return self._type_error_cls

    def flow_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 flow inference 检查赋值兼容性。"""

        self._type_check_analyzer.check_assignable(declared, inferred)

    def flow_inference_binop_type(self, expr: HirBinOp) -> HirType:
        """为 flow inference 推断二元表达式类型。"""

        return self._expression_inference_analyzer.binop_type(expr)

    def flow_inference_destructor_bound_names_in_match_case(
        self, case: HirMatchCase
    ) -> set[str]:
        """返回 match case 中由析构分析关注的绑定名称。"""

        return self._match_flow_inference_analyzer.destructor_bound_names_in_match_case(
            case
        )

    def flow_inference_class_interface_target_has_surface(
        self, interface_type: HirType
    ) -> bool:
        """判断 class interface 是否具有静态 method surface。"""

        return self._protocol_inference_analyzer.class_interface_target_has_surface(
            interface_type
        )

    def flow_inference_class_satisfies_class_interface(
        self, actual_type: HirType, interface_type: HirType
    ) -> bool | None:
        """判断 class 是否满足 class interface。"""

        return self._class_satisfies_class_interface(actual_type, interface_type)

    def flow_inference_class_satisfies_protocol(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        """判断 class 是否满足 protocol。"""

        return self._class_satisfies_protocol(cls_type, protocol_type)

    def flow_inference_infer_expr(self, expr: HirExpression) -> None:
        """为 flow inference 推断表达式。"""

        self._expression_inference_analyzer.infer_expr(expr)

    def flow_inference_infer_for_stmt(self, stmt: HirFor) -> None:
        """为 flow inference 推断 for 本体。"""

        self._loop_inference_analyzer.infer_for_stmt(stmt)

    def flow_inference_infer_stmt(self, stmt: HirStatement) -> None:
        """为 flow inference 推断一条语句。"""

        self._statement_inference_analyzer.infer_stmt(stmt)

    def flow_inference_is_class_interface_type(self, typ: HirType | None) -> bool:
        """判断类型是否为 class interface。"""

        return self._is_class_interface_type(typ)

    def flow_inference_is_exception_class_name(self, name: str) -> bool:
        """判断名称是否为异常 class。"""

        return self._semantic_session.exception_analyzer.is_exception_class_name(name)

    def flow_inference_is_none_type(self, typ: HirType) -> bool:
        """判断类型是否为 None。"""

        return self._is_none_type(typ)

    def flow_inference_is_protocol_type(self, typ: HirType) -> bool:
        """判断类型是否为 protocol。"""

        return self._is_protocol_type(typ)

    def flow_inference_is_subclass(self, cls_name: str, base_name: str) -> bool:
        """判断 class 是否为指定基类的子类。"""

        return self._is_subclass(cls_name, base_name)

    def flow_inference_mark_match_pattern_bindings_assigned(
        self, case: HirMatchCase
    ) -> None:
        """登记 match pattern bindings 的确定赋值事实。"""

        self._match_flow_inference_analyzer.mark_match_pattern_bindings_assigned(case)

    def flow_inference_match_can_fallthrough(self, stmt: HirMatch) -> bool:
        """判断 match 是否可能 fallthrough。"""

        return self._match_flow_inference_analyzer.match_can_fallthrough(stmt)

    def flow_inference_match_case_is_statically_unreachable(
        self, stmt: HirMatch, *, case: HirMatchCase
    ) -> bool:
        """判断 match case 是否静态不可达。"""

        return self._match_flow_inference_analyzer.match_case_is_statically_unreachable(
            stmt, case
        )

    def flow_inference_match_case_narrowed_type(
        self, stmt: HirMatch, *, case: HirMatchCase
    ) -> HirType | None:
        """返回 match case 的 narrowed 类型。"""

        return self._match_flow_inference_analyzer.match_case_narrowed_type(stmt, case)

    def flow_inference_match_narrowed_expr_type(
        self, expr: HirExpression
    ) -> HirType | None:
        """返回表达式的 match narrowing 类型。"""

        return self._expression_form_analyzer.match_narrowed_expr_type(expr)

    def flow_inference_push_match_case_narrowing(
        self, stmt: HirMatch, case: HirMatchCase
    ) -> None:
        """压入 match case narrowing。"""

        self._match_flow_inference_analyzer.push_match_case_narrowing(stmt, case)

    def flow_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """为 flow inference 解析类型。"""

        return self._type_check_analyzer.resolve_type(typ)

    def _flow_snapshot(self) -> FlowState:
        """兼容入口：保存当前 flow 状态。"""

        return self._flow_inference_analyzer.flow_snapshot()

    def _flow_restore(self, snapshot: FlowState) -> None:
        """兼容入口：恢复 flow 状态。"""

        self._flow_inference_analyzer.flow_restore(snapshot)

    def _flow_intersection(self, snapshots: Sequence[FlowState]) -> FlowState:
        """兼容入口：合并 flow 状态。"""

        return self._flow_inference_analyzer.flow_intersection(snapshots)

    def _infer_flow_body(self, body: list[HirStatement]) -> FlowState:
        """兼容入口：推断 flow body。"""

        return self._flow_inference_analyzer.infer_flow_body(body)

    @override
    def _infer_for_stmt_flow(self, stmt: HirFor) -> None:
        """兼容入口：推断 for 控制流。"""

        self._flow_inference_analyzer.infer_for_stmt_flow(stmt)

    @override
    def _infer_if_stmt(self, stmt: HirIf) -> None:
        """兼容入口：推断 if 控制流。"""

        self._flow_inference_analyzer.infer_if_stmt(stmt)

    @override
    def _infer_try_stmt(self, stmt: HirTry) -> None:
        """兼容入口：推断 try 控制流。"""

        self._flow_inference_analyzer.infer_try_stmt(stmt)

    @override
    def _infer_while_stmt(self, stmt: HirWhile) -> None:
        """兼容入口：推断 while 控制流。"""

        self._flow_inference_analyzer.infer_while_stmt(stmt)

    def _block_can_fallthrough(self, body: list[HirStatement]) -> bool:
        """兼容入口：判断语句块是否可能 fallthrough。"""

        return self._flow_inference_analyzer.block_can_fallthrough(body)

    def _stmt_stops_current_flow(self, stmt: HirStatement) -> bool:
        """兼容入口：判断语句是否终止当前 flow。"""

        return self._flow_inference_analyzer.stmt_stops_current_flow(stmt)

    def _infer_predeclared_variant_unions(self, stmt: HirStatement) -> None:
        """兼容入口：解析预声明 variant union。"""

        self._flow_inference_analyzer.infer_predeclared_variant_unions(stmt)

    def _isinstance_narrowed_type(
        self,
        subject_type: HirType | None,
        target_type: HirType,
        *,
        truthy: bool = True,
    ) -> HirType | None:
        """兼容入口：计算 isinstance narrowing 类型。"""

        return self._flow_inference_analyzer.isinstance_narrowed_type(
            subject_type, target_type, truthy=truthy
        )

    def _check_except_exception_type(self, exc_type: str) -> None:
        """兼容入口：校验 except 类型。"""

        self._flow_inference_analyzer.check_except_exception_type(exc_type)

    def _except_binding_inferred_type(
        self, exc_type: str, except_decl: HirVarDecl
    ) -> HirType:
        """兼容入口：推导 except 绑定类型。"""

        return self._flow_inference_analyzer.except_binding_inferred_type(
            exc_type, except_decl
        )

    def _try_can_fallthrough(self, stmt: HirTry) -> bool:
        """兼容入口：判断 try 是否可能 fallthrough。"""

        return self._flow_inference_analyzer.try_can_fallthrough(stmt)

    # Match-flow host contract.  Pattern matching owns case narrowing and
    # branch-state joins; the root supplies expression/flow services and
    # keeps compatibility wrappers for the statement and flow fragments.
    def match_inference_assigned(self) -> set[str]:
        """返回 match inference 的确定赋值集合。"""

        return self._state.assigned

    def match_inference_replace_assigned(self, value: set[str]) -> None:
        """替换 match inference 的确定赋值集合。"""

        self._state.assigned = value

    def match_inference_destructor_local_receivers(self) -> set[str]:
        """返回 match 局部析构 receiver 集合。"""

        return self._state.destructor_local_constructor_receivers

    def match_inference_replace_destructor_local_receivers(
        self, value: set[str]
    ) -> None:
        """替换 match 局部析构 receiver 集合。"""

        self._state.destructor_local_constructor_receivers = value

    def match_inference_destructor_self_receivers(self) -> set[str]:
        """返回 match self-ref 析构 receiver 集合。"""

        return self._state.destructor_self_ref_receivers

    def match_inference_replace_destructor_self_receivers(
        self, value: set[str]
    ) -> None:
        """替换 match self-ref 析构 receiver 集合。"""

        self._state.destructor_self_ref_receivers = value

    def match_inference_narrowing_stack(self) -> list[dict[str, HirType]]:
        """返回 match narrowing stack。"""

        return self._state.match_narrowing_stack

    def match_inference_replace_narrowing_stack(
        self, value: list[dict[str, HirType]]
    ) -> None:
        """替换 match narrowing stack。"""

        self._state.match_narrowing_stack = value

    def match_inference_classes(self) -> dict[str, HirClass]:
        """返回 match pattern 使用的 class 索引。"""

        return self._classes

    def match_inference_replace_classes(self, value: dict[str, HirClass]) -> None:
        """替换 match pattern 使用的 class 索引。"""

        self._module_session.classes = value

    def match_inference_type_error_cls(self) -> type[Exception]:
        """返回 match inference 类型错误类。"""

        return self._type_error_cls

    def match_inference_binop_type(self, expr: HirBinOp) -> HirType:
        """为 match guard 推断二元表达式。"""

        return self._binop_type(expr)

    def match_inference_block_can_fallthrough(self, body: list[HirStatement]) -> bool:
        """判断 match 分支 body 是否可 fallthrough。"""

        return self._block_can_fallthrough(body)

    def match_inference_destructor_bound_names(self, case: HirMatchCase) -> set[str]:
        """返回 match case 的析构绑定名称。"""

        return self._destructor_bound_names_in_match_case(case)

    def match_inference_flow_intersection(
        self, snapshots: Sequence[FlowState]
    ) -> FlowState:
        """合并 match 分支 flow snapshot。"""

        return self._flow_intersection(snapshots)

    def match_inference_flow_restore(self, snapshot: FlowState) -> None:
        """恢复 match 分支 flow snapshot。"""

        self._flow_restore(snapshot)

    def match_inference_flow_snapshot(self) -> FlowState:
        """保存 match 分支 flow snapshot。"""

        return self._flow_snapshot()

    def match_inference_infer_expr(self, expr: HirExpression) -> None:
        """为 match inference 推断表达式。"""

        self._infer_expr(expr)

    def match_inference_infer_flow_body(self, body: list[HirStatement]) -> FlowState:
        """为 match inference 推断 flow body。"""

        return self._infer_flow_body(body)

    def match_inference_infer_predeclared_variant_unions(self, stmt: HirMatch) -> None:
        """为 match inference 预声明 variant union。"""

        self._infer_predeclared_variant_unions(stmt)

    def match_inference_is_subclass(self, cls_name: str, base_name: str) -> bool:
        """为 match inference 判断 nominal subclass。"""

        return self._is_subclass(cls_name, base_name)

    def match_inference_isinstance_narrowed_type(
        self,
        subject_type: HirType | None,
        target_type: HirType,
        *,
        truthy: bool = True,
    ) -> HirType | None:
        """为 match inference 执行 isinstance narrowing。"""

        return self._isinstance_narrowed_type(subject_type, target_type, truthy=truthy)

    def match_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 match inference 检查赋值性。"""

        self._type_check_analyzer.check_assignable(declared, inferred)

    def match_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """为 match inference 解析类型。"""

        return self._type_check_analyzer.resolve_type(typ)

    @override
    def _infer_match_stmt(self, stmt: HirMatch) -> None:
        """兼容入口：委托 match-flow analyzer。"""

        self._match_flow_inference_analyzer.infer_match_stmt(stmt)

    def _class_field_types(self, class_name: str) -> dict[str, HirType]:
        """兼容入口：委托 match class-pattern 字段查询。"""

        return self._match_flow_inference_analyzer.class_field_types(class_name)

    def _match_case_is_statically_unreachable(
        self, stmt: HirMatch, case: HirMatchCase
    ) -> bool:
        """兼容入口：委托 match case 可达性查询。"""

        return self._match_flow_inference_analyzer.match_case_is_statically_unreachable(
            stmt, case
        )

    def _match_can_fallthrough(self, stmt: HirMatch) -> bool:
        """兼容入口：委托 match fallthrough 查询。"""

        return self._match_flow_inference_analyzer.match_can_fallthrough(stmt)

    def _push_match_case_narrowing(self, stmt: HirMatch, case: HirMatchCase) -> None:
        """兼容入口：委托 match narrowing 入栈。"""

        self._match_flow_inference_analyzer.push_match_case_narrowing(stmt, case)

    def _match_case_narrowed_type(
        self, stmt: HirMatch, case: HirMatchCase
    ) -> HirType | None:
        """兼容入口：委托 match case 类型 narrowing。"""

        return self._match_flow_inference_analyzer.match_case_narrowed_type(stmt, case)

    def _mark_match_pattern_bindings_assigned(self, case: HirMatchCase) -> None:
        """兼容入口：委托 match pattern binding 标记。"""

        self._match_flow_inference_analyzer.mark_match_pattern_bindings_assigned(case)

    # Variable-inference host contract.  Variable declarations own storage
    # coercion, alias metadata and destructor-receiver analysis; the root only
    # exposes the state and semantic services explicitly named here.
    def variable_inference_assigned(self) -> set[str]:
        """返回 variable inference 的确定赋值集合。"""

        return self._state.assigned

    def variable_inference_replace_assigned(self, value: set[str]) -> None:
        """替换 variable inference 的确定赋值集合。"""

        self._state.assigned = value

    def variable_inference_deleted_refs(self) -> set[str]:
        """返回 variable inference 的 deleted-ref 集合。"""

        return self._state.deleted_refs

    def variable_inference_replace_deleted_refs(self, value: set[str]) -> None:
        """替换 variable inference 的 deleted-ref 集合。"""

        self._state.deleted_refs = value

    def variable_inference_destructor_local_receivers(self) -> set[str]:
        """返回 variable inference 的局部析构 receiver 集合。"""

        return self._state.destructor_local_constructor_receivers

    def variable_inference_replace_destructor_local_receivers(
        self, value: set[str]
    ) -> None:
        """替换 variable inference 的局部析构 receiver 集合。"""

        self._state.destructor_local_constructor_receivers = value

    def variable_inference_destructor_self_receivers(self) -> set[str]:
        """返回 variable inference 的 self-ref 析构 receiver 集合。"""

        return self._state.destructor_self_ref_receivers

    def variable_inference_replace_destructor_self_receivers(
        self, value: set[str]
    ) -> None:
        """替换 variable inference 的 self-ref 析构 receiver 集合。"""

        self._state.destructor_self_ref_receivers = value

    def variable_inference_match_narrowing_stack(
        self,
    ) -> list[dict[str, HirType]]:
        """返回 variable inference 的 match narrowing stack。"""

        return self._state.match_narrowing_stack

    def variable_inference_replace_match_narrowing_stack(
        self, value: list[dict[str, HirType]]
    ) -> None:
        """替换 variable inference 的 match narrowing stack。"""

        self._state.match_narrowing_stack = value

    def variable_inference_classes(self) -> dict[str, HirClass]:
        """返回 variable inference 的 class 索引。"""

        return self._classes

    def variable_inference_class_aliases(self) -> dict[str, HirClass]:
        """返回 variable inference 的 class alias 索引。"""

        return self._class_aliases

    def variable_inference_type_aliases(self) -> dict[str, HirType]:
        """返回 variable inference 的 type alias 索引。"""

        return self._type_aliases

    def variable_inference_type_error_cls(self) -> type[Exception]:
        """返回 variable inference 类型错误类。"""

        return self._type_error_cls

    def variable_inference_attach_type_alias_metadata(
        self, alias: HirTypeAlias
    ) -> None:
        """为 variable inference 附加 type alias metadata。"""

        self._attach_type_alias_constructor_metadata(alias)

    def variable_inference_bind_cref_argument(
        self, expr: HirExpression, expected_type: HirCrefType
    ) -> HirExpression:
        """为 variable inference 绑定 cref 参数。"""

        return self._bind_cref_argument(expr, expected_type)

    def variable_inference_box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        """为 variable inference 装箱 variant 值。"""

        return self._box_variant_expr(target_type, value)

    def variable_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 variable inference 检查赋值性。"""

        self._type_check_analyzer.check_assignable(declared, inferred)

    def variable_inference_check_numeric_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 variable inference 检查显式数值转换。"""

        self._check_explicit_numeric_conversion_assignable(declared, inferred)

    def variable_inference_check_function_value_escape(
        self,
        declared: HirType,
        value: HirExpression,
        *,
        context: str = "assignment",
    ) -> None:
        """为 variable inference 检查 callable runtime escape。"""

        self._check_function_value_runtime_escape(declared, value, context=context)

    def variable_inference_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """为 variable inference 转换 protocol 值。"""

        return self._coerce_protocol_value(expected_type, expr)

    def variable_inference_coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """为 variable inference 转换 storage 值。"""

        return self._coerce_storage_value(expr, expected_type)

    def variable_inference_current_function_is_destructor(self) -> bool:
        """判断当前函数是否为 destructor。"""

        return self._current_function_is_destructor()

    def variable_inference_destructor_class_has_cleanup_risk(
        self, cls: HirClass, visiting: set[int]
    ) -> bool:
        """判断 destructor class 是否有 cleanup 风险。"""

        return self._destructor_class_has_cleanup_risk(cls, visiting)

    def variable_inference_destructor_constructor_call_is_static_no_unwind(
        self,
        target: HirClass,
        ctor: HirFunction | None,
        *,
        require_current_destructor: bool = True,
    ) -> bool:
        """判断 constructor call 是否 static 且不 unwind。"""

        return self._destructor_constructor_call_is_static_no_unwind(
            target, ctor, require_current_destructor=require_current_destructor
        )

    def variable_inference_destructor_constructor_expr_class(
        self, expr: HirCall
    ) -> HirClass | None:
        """返回 constructor expression 的 class。"""

        return self._destructor_constructor_expr_class(expr)

    def variable_inference_destructor_expr_is_safe_local_constructor_field_receiver(
        self, expr: HirExpression | None, local_receivers: set[str]
    ) -> bool:
        """判断 destructor receiver 是否为安全局部构造字段。"""

        return self._destructor_expr_is_safe_local_constructor_field_receiver(
            expr, local_receivers
        )

    def variable_inference_ensure_function_inferred(self, func: HirFunction) -> None:
        """确保 variable inference 使用的函数已完成推断。"""

        self._ensure_function_inferred(func)

    def variable_inference_infer_expr(self, expr: HirExpression) -> None:
        """为 variable inference 推断表达式。"""

        self._infer_expr(expr)

    def variable_inference_infer_storage_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """为 variable inference 推断 storage 表达式。"""

        return self._infer_storage_expr(expr, expected_type)

    def variable_inference_is_protocol_type(self, typ: HirType) -> bool:
        """为 variable inference 判断 protocol 类型。"""

        return self._is_protocol_type(typ)

    def variable_inference_is_variant_target(self, typ: HirType) -> bool:
        """为 variable inference 判断 variant target。"""

        return self._is_variant_target(typ)

    def variable_inference_protocol_storage_type(self, typ: HirType) -> HirType:
        """为 variable inference 返回 protocol storage 类型。"""

        return self._protocol_storage_type(typ)

    def variable_inference_resolve_class_assign_initializer(
        self, decl: HirVarDecl
    ) -> None:
        """为 variable inference 解析 class assignment initializer。"""

        self._resolve_class_assign_initializer(decl)

    def variable_inference_specialize_function_value(
        self, target: HirFunction, declared: HirType
    ) -> HirFunction:
        """为 variable inference 特化 callable 函数值。"""

        return self._specialize_function_value_for_callable_type(target, declared)

    def variable_inference_storage_type_context(self, typ: HirType) -> HirType:
        """为 variable inference 返回 storage context 类型。"""

        return self._storage_type_context(typ)

    def variable_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """为 variable inference 解析类型。"""

        return self._type_check_analyzer.resolve_type(typ)

    @override
    def _infer_var_decl(self, decl: HirVarDecl) -> None:
        """兼容入口：委托 variable inference analyzer。"""

        self._variable_inference_analyzer.infer_var_decl(decl)

    def _coerce_type_object_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """兼容入口：委托 type-object value coercion。"""

        return self._variable_inference_analyzer.coerce_type_object_value(
            expr, expected_type
        )

    @override
    def _mark_ref_reassigned(self, name: str) -> None:
        """兼容入口：委托 ref reassignment 标记。"""

        self._variable_inference_analyzer.mark_ref_reassigned(name)

    @override
    def _mark_deleted_ref_name(self, target: HirExpression) -> None:
        """兼容入口：委托 deleted-ref 标记。"""

        self._variable_inference_analyzer.mark_deleted_ref_name(target)

    # Call-inference host contract.  Call selection, generic specialization and
    # argument coercion stay inside the analyzer; the root only exposes the
    # semantic capabilities that cross a real responsibility boundary.
    def call_inference_classes(self) -> dict[str, HirClass]:
        """返回 call inference 的 class 索引。"""

        return self._classes

    def call_inference_replace_classes(self, value: dict[str, HirClass]) -> None:
        """替换 call inference 的 class 索引。"""

        self._module_session.classes = value

    def call_inference_current_generic_params(self) -> list[HirGenericParam]:
        """返回 call inference 的当前 generic 参数。"""

        return self._current_generic_params

    def call_inference_replace_current_generic_params(
        self, value: list[HirGenericParam]
    ) -> None:
        """替换 call inference 的当前 generic 参数。"""

        self._state.current_generic_params = value

    def call_inference_current_class(self) -> HirClass | None:
        """返回 call inference 的当前 class。"""

        return self._current_class

    def call_inference_replace_current_class(self, value: HirClass | None) -> None:
        """替换 call inference 的当前 class。"""

        self._state.current_class = value

    def call_inference_mono_instances(self) -> list[HirFunction]:
        """返回 call inference 已生成的函数特化实例。"""

        return self._mono_instances

    def call_inference_replace_mono_instances(self, value: list[HirFunction]) -> None:
        """替换 call inference 的函数特化实例列表。"""

        self._state.mono_instances = value

    def call_inference_type_error_cls(self) -> type[Exception]:
        """返回 call inference 类型错误类。"""

        return self._type_error_cls

    def call_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 call inference 检查类型赋值性。"""

        self._type_check_analyzer.check_assignable(declared, inferred)

    def call_inference_infer_expr(self, expr: HirExpression) -> None:
        """为 call inference 推断表达式。"""

        self._infer_expr(expr)

    def call_inference_bind_cref_argument(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """为 call inference 绑定 cref 参数。"""

        return self._bind_cref_argument(expr, expected_type)

    def call_inference_box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        """为 call inference 装箱 variant 参数。"""

        return self._box_variant_expr(target_type, value)

    def call_inference_check_destructor_call_boundary(
        self,
        target: HirFunction | None,
        *,
        allow_self_method: bool = False,
        allow_self_field_method: bool = False,
        allow_local_constructor_method: bool = False,
    ) -> None:
        """为 call inference 检查 destructor call 边界。"""

        self._check_destructor_call_boundary(
            target,
            allow_self_method=allow_self_method,
            allow_self_field_method=allow_self_field_method,
            allow_local_constructor_method=allow_local_constructor_method,
        )

    def call_inference_check_numeric_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 call inference 检查显式数值转换赋值性。"""

        self._type_check_analyzer.check_explicit_numeric_conversion_assignable(
            declared, inferred
        )

    def call_inference_coerce_closed_interface_argument(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None = None,
        source_name: str,
        source_label: str,
    ) -> HirExpression:
        """为 call inference 转换 closed interface 参数。"""

        return self._coerce_closed_interface_argument_for_param(
            arg,
            param,
            generic_params=generic_params,
            source_name=source_name,
            source_label=source_label,
        )

    def call_inference_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """为 call inference 转换 cref rvalue。"""

        return self._coerce_cref_rvalue(expr, expected_type)

    def call_inference_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """为 call inference 转换 protocol 参数值。"""

        return self._coerce_protocol_value(expected_type, expr)

    def call_inference_coerce_type_object_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """为 call inference 转换 type-object 参数值。"""

        return self._coerce_type_object_value(expr, expected_type)

    def call_inference_current_function_is_destructor(self) -> bool:
        """判断当前函数是否为 destructor。"""

        return self._current_function_is_destructor()

    def call_inference_function_effective_return_type(
        self, func: HirFunction
    ) -> HirType | None:
        """为 call inference 返回函数的有效返回类型。"""

        return self._function_inference_analyzer.function_effective_return_type(func)

    def call_inference_check_function_value_escape(
        self,
        declared: HirType,
        value: HirExpression,
        *,
        context: str = "assignment",
    ) -> None:
        """为 call inference 检查 callable value 的 runtime escape。"""

        self._type_check_analyzer.check_function_value_runtime_escape(
            declared, value, context=context
        )

    def call_inference_class_interface_target_has_surface(
        self, interface_type: HirType
    ) -> bool:
        """为 call inference 查询 class interface surface。"""

        return self._type_check_analyzer.class_interface_target_has_surface(
            interface_type
        )

    def call_inference_infer_function(self, func: HirFunction) -> None:
        """为 call inference 推断选中的函数。"""

        self._function_inference_analyzer.infer_function(func)

    def call_inference_infer_storage_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """为 call inference 推断 storage 表达式。"""

        return self._infer_storage_expr(expr, expected_type)

    def call_inference_interface_callable_label(self, func: HirFunction | None) -> str:
        """为 call inference 返回 interface callable 标签。"""

        return self._interface_callable_label(func)

    def call_inference_is_protocol_type(self, typ: HirType) -> bool:
        """为 call inference 判断 protocol 类型。"""

        return self._is_protocol_type(typ)

    def call_inference_is_variant_target(self, typ: HirType) -> bool:
        """为 call inference 判断 variant target。"""

        return self._is_variant_target(typ)

    def call_inference_mark_deleted_ref_name(self, target: HirExpression) -> None:
        """为 call inference 标记已删除引用。"""

        self._variable_inference_analyzer.mark_deleted_ref_name(target)

    def call_inference_resolve_constructor(
        self, cls: HirClass, class_name: str, expr: HirCall | HirNewExpr
    ) -> HirFunction | None:
        """为 call inference 解析 constructor。"""

        return self._semantic_session.constructor_analyzer.resolve_constructor_for_expr(
            cls, class_name, expr
        )

    def call_inference_runtime_kw_unpack_overload_target(
        self,
        expr: HirCall,
        overloads: OverloadSetView[HirFunction] | OverloadSetView[HirNode] | None,
        display_name: str,
    ) -> HirFunction | None:
        """为 call inference 解析 runtime keyword-unpack overload。"""

        return self._runtime_kw_unpack_overload_target(expr, overloads, display_name)

    def call_inference_expand_runtime_kw_star_call_args(
        self, expr: HirCall, target: HirFunction, *, skip_self: bool = False
    ) -> None:
        """为 call inference 展开 runtime keyword-star 参数。"""

        self._expand_runtime_kw_star_call_args_for_function(
            expr, target, skip_self=skip_self
        )

    def call_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """为 call inference 解析类型。"""

        return self._type_check_analyzer.resolve_type(typ)

    def _resolve_function_call(self, expr: HirCall) -> HirFunction | None:
        """兼容入口：委托 call inference analyzer 解析名称调用。"""

        return self._call_inference_analyzer.resolve_function_call(expr)

    def _resolve_module_attr_call(self, expr: HirCall) -> bool:
        """兼容入口：委托 call inference analyzer 解析模块属性调用。"""

        return self._call_inference_analyzer.resolve_module_attr_call(expr)

    def _resolve_method_by_call(
        self, cls: HirClass, method_name: str, call: HirCall
    ) -> HirFunction | None:
        """兼容入口：委托 call inference analyzer 解析成员方法。"""

        return self._call_inference_analyzer.resolve_method_by_call(
            cls, method_name, call
        )

    def _check_call_kwargs(self, func: HirFunction, call: HirCall) -> None:
        """兼容入口：委托 call inference analyzer 校验关键字参数。"""

        self._call_inference_analyzer.check_call_kwargs(func, call)

    def _coerce_call_args(
        self, call: HirCall, func: HirFunction, *, skip_self: bool = False
    ) -> None:
        """兼容入口：委托 call inference analyzer 转换位置参数。"""

        self._call_inference_analyzer.coerce_call_args(call, func, skip_self=skip_self)

    def _complete_and_coerce_call_args(
        self,
        call: HirCall,
        func: HirFunction,
        *,
        skip_self: bool = False,
        closed_interface: bool = False,
    ) -> None:
        """兼容入口：委托 call inference analyzer 补全并转换参数。"""

        self._call_inference_analyzer.complete_and_coerce_call_args(
            call,
            func,
            skip_self=skip_self,
            closed_interface=closed_interface,
        )

    @override
    def _callable_params(
        self, func: HirFunction, *, param_offset: int = 0
    ) -> list[HirParam]:
        """兼容入口：委托 call inference analyzer 返回有效参数。"""

        return self._call_inference_analyzer.callable_params(
            func, param_offset=param_offset
        )

    def _coerce_argument_for_param(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None = None,
    ) -> HirExpression:
        """兼容入口：委托 call inference analyzer 转换单个参数。"""

        return self._call_inference_analyzer.coerce_argument_for_param(
            arg, param, generic_params=generic_params
        )

    def _coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """兼容入口：委托 call inference analyzer 转换参数表达式。"""

        return self._call_inference_analyzer.coerce_argument_expr(expr, expected_type)

    def _function_has_duck_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """兼容入口：查询 call inference 的 duck 参数。"""

        return self._call_inference_analyzer.function_has_duck_params(
            func, skip_self=skip_self
        )

    def _function_has_class_constraint_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """兼容入口：查询 call inference 的 class constraint 参数。"""

        return self._call_inference_analyzer.function_has_class_constraint_params(
            func, skip_self=skip_self
        )

    def _monomorphize_duck_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        """兼容入口：委托 call inference 特化 duck 参数。"""

        return self._call_inference_analyzer.monomorphize_duck_params(
            func, args, kwargs, skip_self=skip_self, owner_class=owner_class
        )

    def _monomorphize_union_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        """兼容入口：委托 call inference 特化 union 参数。"""

        return self._call_inference_analyzer.monomorphize_union_params(
            func, args, kwargs, skip_self=skip_self, owner_class=owner_class
        )

    def _monomorphize_varargs(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
        call_expr: HirCall | None = None,
    ) -> HirFunction | None:
        """兼容入口：委托 call inference 特化 varargs 参数。"""

        return self._call_inference_analyzer.monomorphize_varargs(
            func,
            args,
            kwargs,
            skip_self=skip_self,
            owner_class=owner_class,
            call_expr=call_expr,
        )

    def _monomorphize_kwargs(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
        call_expr: HirCall | None = None,
    ) -> HirFunction | None:
        """兼容入口：委托 call inference 特化 kwargs 参数。"""

        return self._call_inference_analyzer.monomorphize_kwargs(
            func,
            args,
            kwargs,
            skip_self=skip_self,
            owner_class=owner_class,
            call_expr=call_expr,
        )

    def _infer_function_with_owner_class(
        self, func: HirFunction, owner_class: HirClass | None = None
    ) -> None:
        """兼容入口：委托 call inference 推断带 class owner 的函数。"""

        self._call_inference_analyzer.infer_function_with_owner_class(func, owner_class)

    def _substitute_type_args(
        self, typ: HirType, type_args: Mapping[str, HirType]
    ) -> HirType:
        """兼容入口：委托 call inference 替换泛型类型参数。"""

        return self._call_inference_analyzer.substitute_type_args(typ, type_args)

    def _bind_generic_arg_types(
        self,
        annotation: HirType,
        actual: HirType,
        generic_names: set[str],
        type_args: dict[str, HirType],
    ) -> None:
        """兼容入口：委托 call inference 绑定泛型参数。"""

        self._call_inference_analyzer.bind_generic_arg_types(
            annotation, actual, generic_names, type_args
        )

    def _infer_generic_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> dict[str, HirType] | None:
        """兼容入口：委托 call inference 推断泛型实参。"""

        return self._call_inference_analyzer.infer_generic_args(
            func, args, kwargs, skip_self=skip_self
        )

    def _monomorphize(
        self, func: HirFunction, type_args: Mapping[str, HirType]
    ) -> HirFunction | None:
        """兼容入口：委托 call inference 创建单态化副本。"""

        return self._call_inference_analyzer.monomorphize(func, type_args)

    @overload
    def _substitute_type_object_exprs(
        self,
        node: HirExpression,
        type_args: Mapping[str, HirType],
    ) -> HirExpression: ...

    @overload
    def _substitute_type_object_exprs(
        self,
        node: HirStatement,
        type_args: Mapping[str, HirType],
    ) -> HirStatement: ...

    def _substitute_type_object_exprs(
        self,
        node: _TransformNodeT,
        type_args: Mapping[str, HirType],
    ) -> _TransformNodeT:
        """兼容入口：委托 call inference 替换 type-object 表达式。"""

        return self._call_inference_analyzer.substitute_type_object_exprs(
            node, type_args
        )

    def _monomorphize_class_constraint_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        """兼容入口：委托 call inference 特化 class constraint 参数。"""

        return self._call_inference_analyzer.monomorphize_class_constraint_params(
            func,
            args,
            kwargs,
            skip_self=skip_self,
            owner_class=owner_class,
        )

    def _function_has_kwargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """兼容入口：查询 call inference 的 kwargs 参数。"""

        return self._call_inference_analyzer.function_has_kwargs(
            func, skip_self=skip_self
        )

    def _function_has_union_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """兼容入口：查询 call inference 的 union 参数。"""

        return self._call_inference_analyzer.function_has_union_params(
            func, skip_self=skip_self
        )

    def _function_has_varargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """兼容入口：查询 call inference 的 varargs 参数。"""

        return self._call_inference_analyzer.function_has_varargs(
            func, skip_self=skip_self
        )

    def _clear_inference_state(self, node: HirNode | Sequence[HirNode] | None) -> None:
        """兼容入口：清理 call inference 的特化状态。"""

        self._call_inference_analyzer.clear_inference_state(node)

    # Expression inference host contract.  Name/literal/operator/reflection
    # dispatch lives in the explicit analyzer; delegated expression families
    # cross the root only through named adapters.
    @property
    def expression_inference_assigned(self) -> set[str]:
        """返回 expression inference 的 definite-assignment 状态。"""

        return self._state.assigned

    @expression_inference_assigned.setter
    def expression_inference_assigned(self, value: set[str]) -> None:
        """为 expression inference 协作者提供 assigned 能力。"""

        self._state.assigned = value

    @property
    def expression_inference_current_class(self) -> HirClass | None:
        """返回 expression inference 的当前 class。"""

        return self._state.current_class

    @expression_inference_current_class.setter
    def expression_inference_current_class(self, value: HirClass | None) -> None:
        """为 expression inference 协作者提供 current class 能力。"""

        self._state.current_class = value

    @property
    def expression_inference_grounding(self) -> GroundingSpace:
        """返回 expression inference 的 grounding。"""

        return self._module_session.grounding

    @expression_inference_grounding.setter
    def expression_inference_grounding(self, value: GroundingSpace) -> None:
        """为 expression inference 协作者提供 grounding 能力。"""

        self._module_session.grounding = value

    def expression_inference_type_error_cls(self) -> type[Exception]:
        """返回 expression inference 的异常类型。"""

        return self._type_error_cls

    def expression_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 expression inference 检查赋值性。"""

        self._check_assignable(declared, inferred)

    def expression_inference_check_hashable_runtime_type(
        self, typ: HirType, role: str
    ) -> None:
        """为 expression inference 检查运行时可哈希性。"""

        self._check_hashable_runtime_type(typ, role)

    def expression_inference_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """为 expression inference 转换 cref rvalue。"""

        return self._coerce_cref_rvalue(expr, expected_type)

    def expression_inference_coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """为 expression inference 转换 storage value。"""

        return self._coerce_storage_value(expr, expected_type)

    def expression_inference_infer_expr(self, expr: HirExpression) -> None:
        """委托 expression inference 推断表达式。"""

        self._expression_inference_analyzer.infer_expr(expr)

    def expression_inference_infer_call_expr(self, expr: HirExpression) -> None:
        """委托 call expression 推断。"""

        self._infer_call_expr(cast(HirCall, expr))

    def expression_inference_infer_array_cons_expr(self, expr: HirExpression) -> None:
        """为 expression inference 协作者提供 infer array cons expr 能力。"""

        self._infer_array_cons_expr(cast(HirArrayConsExpr, expr))

    def expression_inference_infer_attr_expr(self, expr: HirExpression) -> None:
        """为 expression inference 协作者提供 infer attr expr 能力。"""

        self._infer_attr_expr(expr)

    def expression_inference_infer_cref_expr(self, expr: HirExpression) -> None:
        """为 expression inference 协作者提供 infer cref expr 能力。"""

        self._infer_cref_expr(cast(HirCrefExpr, expr))

    def expression_inference_infer_cref_load_expr(self, expr: HirExpression) -> None:
        """为 expression inference 协作者提供 infer cref load expr 能力。"""

        self._infer_cref_load_expr(cast(HirCrefLoadExpr, expr))

    def expression_inference_infer_dict_literal(self, expr: HirExpression) -> None:
        """为 expression inference 协作者提供 infer dict literal 能力。"""

        self._infer_dict_literal(cast(HirDictLiteral, expr))

    def expression_inference_infer_generic_class_cons_expr(
        self, expr: HirExpression
    ) -> None:
        """为 expression inference 协作者提供 infer generic class cons expr 能力。"""

        self._infer_generic_class_cons_expr(cast(HirGenericClassConsExpr, expr))

    def expression_inference_infer_generic_class_type_object_expr(
        self, expr: HirExpression
    ) -> None:
        """为 expression inference 协作者提供 infer generic class type object expr 能力。"""

        self._infer_generic_class_type_object_expr(
            cast(HirGenericClassTypeObjectExpr, expr)
        )

    def expression_inference_infer_list_literal(self, expr: HirExpression) -> None:
        """为 expression inference 协作者提供 infer list literal 能力。"""

        self._infer_list_literal(cast(HirListLiteral, expr))

    def expression_inference_infer_new_expr(self, expr: HirExpression) -> None:
        """为 expression inference 协作者提供 infer new expr 能力。"""

        self._infer_new_expr(cast(HirNewExpr, expr))

    def expression_inference_infer_ref_expr(self, expr: HirExpression) -> None:
        """为 expression inference 协作者提供 infer ref expr 能力。"""

        self._infer_ref_expr(cast(HirRefExpr, expr))

    def expression_inference_infer_set_literal(self, expr: HirExpression) -> None:
        """为 expression inference 协作者提供 infer set literal 能力。"""

        self._infer_set_literal(cast(HirSetLiteral, expr))

    def expression_inference_infer_subscript_expr(self, expr: HirExpression) -> None:
        """为 expression inference 协作者提供 infer subscript expr 能力。"""

        self._infer_subscript_expr(cast(HirSubscript, expr))

    def expression_inference_infer_tuple_literal(self, expr: HirExpression) -> None:
        """为 expression inference 协作者提供 infer tuple literal 能力。"""

        self._infer_tuple_literal(cast(HirTupleLiteral, expr))

    def expression_inference_infer_unsafe_cast_expr(self, expr: HirExpression) -> None:
        """为 expression inference 协作者提供 infer unsafe cast expr 能力。"""

        self._infer_unsafe_cast_expr(cast(HirUnsafeCastExpr, expr))

    def expression_inference_infer_var_decl(self, expr: HirExpression) -> None:
        """为 expression inference 协作者提供 infer var decl 能力。"""

        self._infer_var_decl(cast(HirVarDecl, expr))

    def expression_inference_infer_variant_cons_expr(self, expr: HirExpression) -> None:
        """为 expression inference 协作者提供 infer variant cons expr 能力。"""

        self._infer_variant_cons_expr(cast(HirVariantConsExpr, expr))

    def expression_inference_infer_vref_expr(self, expr: HirExpression) -> None:
        """为 expression inference 协作者提供 infer vref expr 能力。"""

        self._infer_vref_expr(cast(HirVrefExpr, expr))

    def expression_inference_ensure_function_inferred(self, func: HirFunction) -> None:
        """确保 expression inference 使用的函数已推断。"""

        self._ensure_function_inferred(func)

    def expression_inference_function_effective_return_type(
        self, func: HirFunction
    ) -> HirType | None:
        """返回 expression inference 使用的有效返回类型。"""

        return self._function_effective_return_type(func)

    def expression_inference_is_class_interface_type(self, typ: HirType | None) -> bool:
        """为 expression inference 协作者提供 is class interface type 能力。"""

        return self._is_class_interface_type(typ)

    def expression_inference_is_dict_view_type(self, typ: HirType | None) -> bool:
        """为 expression inference 协作者提供 is dict view type 能力。"""

        return self._is_dict_view_type(typ)

    def expression_inference_match_narrowed_expr_type(
        self, expr: HirExpression
    ) -> HirType | None:
        """为 expression inference 协作者提供 match narrowed expr type 能力。"""

        return self._match_narrowed_expr_type(expr)

    def expression_inference_record_class_interface_runtime_target(
        self, interface_type: HirType
    ) -> None:
        """为 expression inference 协作者提供 record class interface runtime target 能力。"""

        self._record_class_interface_runtime_target(interface_type)

    def expression_inference_resolve_operator_overload(
        self, expr: HirBinOp
    ) -> HirFunction | None:
        """为 expression inference 协作者提供 resolve operator overload 能力。"""

        return self._resolve_operator_overload(expr)

    def expression_inference_sequence_item_type(
        self, return_type: HirType | None
    ) -> HirType:
        """为 expression inference 协作者提供 sequence item type 能力。"""

        return self._sequence_item_type(return_type)

    def expression_inference_sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """为 expression inference 协作者提供 sequence protocol methods 能力。"""

        return self._sequence_protocol_methods(typ)

    @overload
    def expression_inference_resolve_type(self, typ: HirType) -> HirType:
        """为 expression inference 协作者提供 resolve type 能力。"""

    @overload
    def expression_inference_resolve_type(self, typ: None) -> None:
        """为 expression inference 协作者提供 resolve type 能力。"""

    def expression_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """为 expression inference 协作者提供 resolve type 能力。"""

        return self._resolve_type(typ)

    def expression_inference_operator_method_name(self, op: str) -> str | None:
        """为 expression inference 协作者提供 operator method name 能力。"""

        return self._operator_method_name(op)

    @override
    def _infer_expr(self, expr: HirExpression) -> None:
        """兼容入口：委托 expression inference 推断表达式。"""

        self._expression_inference_analyzer.infer_expr(expr)

    def _literal_type(self, expr: HirExpression) -> HirType:
        """兼容入口：委托 expression inference 推断 literal 类型。"""

        return self._expression_inference_analyzer.literal_type(cast(HirLiteral, expr))

    def _unary_type(self, expr: HirExpression) -> HirType:
        """兼容入口：委托 expression inference 推断 unary 类型。"""

        return self._expression_inference_analyzer.unary_type(cast(HirUnaryOp, expr))

    def _binop_type(self, expr: HirBinOp) -> HirType:
        """兼容入口：委托 expression inference 推断 binary 类型。"""

        return self._expression_inference_analyzer.binop_type(expr)

    def _pointer_binop_type(
        self, expr: HirBinOp, left_type: HirType, right_type: HirType
    ) -> HirType | None:
        """兼容入口：委托 expression inference 推断 pointer binary 类型。"""

        return self._expression_inference_analyzer.pointer_binop_type(
            expr, left_type, right_type
        )

    def _comparison_binop_type(
        self,
        expr: HirBinOp,
        left_type: HirType,
        right_type: HirType,
        left_kind: str,
        right_kind: str,
    ) -> HirType | None:
        """兼容入口：委托 expression inference 推断 comparison 类型。"""

        return self._expression_inference_analyzer.comparison_binop_type(
            expr, left_type, right_type, left_kind, right_kind
        )

    def _is_exception_record_type(self, typ: HirType | None) -> bool:
        """兼容入口：委托 expression inference 判断 exception record。"""

        return self._expression_inference_analyzer.is_exception_record_type(typ)

    def _check_tuple_comparable(self, left: HirType, right: HirType) -> None:
        """兼容入口：委托 expression inference 检查 tuple 比较。"""

        self._expression_inference_analyzer.check_tuple_comparable(left, right)

    def _check_tuple_membership_comparable(
        self, value_type: HirType, tuple_type: HirTupleType
    ) -> None:
        """兼容入口：委托 expression inference 检查 tuple membership。"""

        self._expression_inference_analyzer.check_tuple_membership_comparable(
            value_type, tuple_type
        )

    @override
    def _kind_name(self, t: HirType) -> str:
        """兼容入口：委托 expression inference 查询类型名称。"""

        return self._expression_inference_analyzer.kind_name(t)

    def _redefined_var_type(self, decl: HirVarDecl) -> HirType | None:
        """兼容入口：委托 expression inference 查询重定义变量类型。"""

        return self._expression_inference_analyzer.redefined_var_type(decl)

    def _primitive_mod_result_kind(
        self, left: PrimitiveKind, right: PrimitiveKind
    ) -> PrimitiveKind | None:
        """兼容入口：委托 expression inference 查询取模结果类型。"""

        return self._expression_inference_analyzer.primitive_mod_result_kind(
            left, right
        )

    @override
    def _infer_slice(self, expr: HirSlice) -> None:
        """兼容入口：委托 expression inference 推断 slice。"""

        self._expression_inference_analyzer.infer_slice(expr)

    @override
    def _check_simple_slice_assignment(self, expr: HirSlice) -> None:
        """兼容入口：委托 expression inference 检查 slice assignment。"""

        self._expression_inference_analyzer.check_simple_slice_assignment(expr)

    # Statement inference host contract.  Return/assignment/delete dispatch
    # lives in the explicit analyzer; control-flow collaborators cross the
    # root only through named adapters.
    @property
    def statement_inference_assigned(self) -> set[str]:
        """为 statement inference 协作者提供 assigned 能力。"""

        return self._state.assigned

    @statement_inference_assigned.setter
    def statement_inference_assigned(self, value: set[str]) -> None:
        """为 statement inference 协作者提供 assigned 能力。"""

        self._state.assigned = value

    @property
    def statement_inference_classes(self) -> dict[str, HirClass]:
        """为 statement inference 协作者提供 classes 能力。"""

        return self._module_session.classes

    @statement_inference_classes.setter
    def statement_inference_classes(self, value: dict[str, HirClass]) -> None:
        """为 statement inference 协作者提供 classes 能力。"""

        self._module_session.classes = value

    @property
    def statement_inference_current_function(self) -> HirFunction | None:
        """为 statement inference 协作者提供 current function 能力。"""

        return self._state.current_function

    @statement_inference_current_function.setter
    def statement_inference_current_function(self, value: HirFunction | None) -> None:
        """为 statement inference 协作者提供 current function 能力。"""

        self._state.current_function = value

    @property
    def statement_inference_current_return_closed_abi(self) -> bool:
        """为 statement inference 协作者提供 current return closed abi 能力。"""

        return self._state.current_return_closed_abi

    @statement_inference_current_return_closed_abi.setter
    def statement_inference_current_return_closed_abi(self, value: bool) -> None:
        """为 statement inference 协作者提供 current return closed abi 能力。"""

        self._state.current_return_closed_abi = value

    @property
    def statement_inference_current_return_constraint_type(self) -> HirType | None:
        """为 statement inference 协作者提供 current return constraint type 能力。"""

        return self._state.current_return_constraint_type

    @statement_inference_current_return_constraint_type.setter
    def statement_inference_current_return_constraint_type(
        self, value: HirType | None
    ) -> None:
        """为 statement inference 协作者提供 current return constraint type 能力。"""

        self._state.current_return_constraint_type = value

    @property
    def statement_inference_current_return_type(self) -> HirType | None:
        """为 statement inference 协作者提供 current return type 能力。"""

        return self._state.current_return_type

    @statement_inference_current_return_type.setter
    def statement_inference_current_return_type(self, value: HirType | None) -> None:
        """为 statement inference 协作者提供 current return type 能力。"""

        self._state.current_return_type = value

    @property
    def statement_inference_infer_current_return_type(self) -> bool:
        """为 statement inference 协作者提供 infer current return type 能力。"""

        return self._state.infer_current_return_type

    @statement_inference_infer_current_return_type.setter
    def statement_inference_infer_current_return_type(self, value: bool) -> None:
        """为 statement inference 协作者提供 infer current return type 能力。"""

        self._state.infer_current_return_type = value

    @property
    def statement_inference_infer_current_return_none_seen(self) -> bool:
        """为 statement inference 协作者提供 infer current return none seen 能力。"""

        return self._state.infer_current_return_none_seen

    @statement_inference_infer_current_return_none_seen.setter
    def statement_inference_infer_current_return_none_seen(self, value: bool) -> None:
        """为 statement inference 协作者提供 infer current return none seen 能力。"""

        self._state.infer_current_return_none_seen = value

    @property
    def statement_inference_match_narrowing_stack(self) -> list[dict[str, HirType]]:
        """为 statement inference 协作者提供 match narrowing stack 能力。"""

        return self._state.match_narrowing_stack

    @statement_inference_match_narrowing_stack.setter
    def statement_inference_match_narrowing_stack(
        self, value: list[dict[str, HirType]]
    ) -> None:
        """为 statement inference 协作者提供 match narrowing stack 能力。"""

        self._state.match_narrowing_stack = value

    def statement_inference_type_error_cls(self) -> type[Exception]:
        """为 statement inference 协作者提供 type error cls 能力。"""

        return self._type_error_cls

    def statement_inference_box_closed_interface_variant_expr(
        self, expected: HirVariantType, arg: HirExpression
    ) -> HirExpression:
        """为 statement inference 协作者提供 box closed interface variant expr 能力。"""

        return self._box_closed_interface_variant_expr(expected, arg)

    def statement_inference_box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        """为 statement inference 协作者提供 box variant expr 能力。"""

        return self._box_variant_expr(target_type, value)

    def statement_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 statement inference 协作者提供 check assignable 能力。"""

        self._check_assignable(declared, inferred)

    def statement_inference_check_explicit_numeric_conversion_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 statement inference 协作者提供 check explicit numeric conversion assignable 能力。"""

        self._check_explicit_numeric_conversion_assignable(declared, inferred)

    def statement_inference_check_function_value_runtime_escape(
        self,
        declared: HirType,
        value: HirExpression,
        *,
        context: str = "assignment",
    ) -> None:
        """为 statement inference 协作者提供 check function value runtime escape 能力。"""

        self._check_function_value_runtime_escape(declared, value, context=context)

    def statement_inference_check_protocol_return_value(
        self, protocol_type: HirType, expr: HirExpression
    ) -> None:
        """为 statement inference 协作者提供 check protocol return value 能力。"""

        self._check_protocol_return_value(protocol_type, expr)

    def statement_inference_check_simple_slice_assignment(self, expr: HirSlice) -> None:
        """为 statement inference 协作者提供 check simple slice assignment 能力。"""

        self._check_simple_slice_assignment(expr)

    def statement_inference_check_writable_target(self, target: HirExpression) -> None:
        """为 statement inference 协作者提供 check writable target 能力。"""

        self._check_writable_target(target)

    def statement_inference_closed_interface_value_mismatch(
        self, expected: HirType, actual: HirType
    ) -> str | None:
        """为 statement inference 协作者提供 closed interface value mismatch 能力。"""

        return self._closed_interface_value_mismatch(expected, actual)

    def statement_inference_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """为 statement inference 协作者提供 coerce protocol value 能力。"""

        return self._coerce_protocol_value(expected_type, expr)

    def statement_inference_coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """为 statement inference 协作者提供 coerce storage value 能力。"""

        return self._coerce_storage_value(expr, expected_type)

    def statement_inference_infer_expr(self, expr: HirExpression) -> None:
        """为 statement inference 协作者提供 infer expr 能力。"""

        self._infer_expr(expr)

    def statement_inference_infer_for_stmt_flow(self, stmt: HirFor) -> None:
        """为 statement inference 协作者提供 infer for stmt flow 能力。"""

        self._infer_for_stmt_flow(stmt)

    def statement_inference_infer_function(self, func: HirFunction) -> None:
        """为 statement inference 协作者提供 infer function 能力。"""

        self._infer_function(func)

    def statement_inference_infer_if_stmt(self, stmt: HirIf) -> None:
        """为 statement inference 协作者提供 infer if stmt 能力。"""

        self._infer_if_stmt(stmt)

    def statement_inference_infer_match_stmt(self, stmt: HirMatch) -> None:
        """为 statement inference 协作者提供 infer match stmt 能力。"""

        self._infer_match_stmt(stmt)

    def statement_inference_infer_raise_stmt(self, stmt: HirRaise) -> None:
        """为 statement inference 协作者提供 infer raise stmt 能力。"""

        self._infer_raise_stmt(stmt)

    def statement_inference_infer_slice(self, expr: HirSlice) -> None:
        """为 statement inference 协作者提供 infer slice 能力。"""

        self._infer_slice(expr)

    def statement_inference_infer_storage_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """为 statement inference 协作者提供 infer storage expr 能力。"""

        return self._infer_storage_expr(expr, expected_type)

    def statement_inference_infer_try_stmt(self, stmt: HirTry) -> None:
        """为 statement inference 协作者提供 infer try stmt 能力。"""

        self._infer_try_stmt(stmt)

    def statement_inference_infer_var_decl(self, decl: HirVarDecl) -> None:
        """为 statement inference 协作者提供 infer var decl 能力。"""

        self._infer_var_decl(decl)

    def statement_inference_infer_while_stmt(self, stmt: HirWhile) -> None:
        """为 statement inference 协作者提供 infer while stmt 能力。"""

        self._infer_while_stmt(stmt)

    def statement_inference_interface_callable_label(
        self, func: HirFunction | None
    ) -> str:
        """为 statement inference 协作者提供 interface callable label 能力。"""

        return self._interface_callable_label(func)

    def statement_inference_is_none_type(self, typ: HirType) -> bool:
        """为 statement inference 协作者提供 is none type 能力。"""

        return self._is_none_type(typ)

    def statement_inference_is_numeric_primitive_type(
        self, typ: HirType | None
    ) -> bool:
        """为 statement inference 协作者提供 is numeric primitive type 能力。"""

        return self._is_numeric_primitive_type(typ)

    def statement_inference_is_protocol_type(self, typ: HirType) -> bool:
        """为 statement inference 协作者提供 is protocol type 能力。"""

        return self._is_protocol_type(typ)

    def statement_inference_is_slice_type(self, typ: HirType | None) -> bool:
        """为 statement inference 协作者提供 is slice type 能力。"""

        return self._is_slice_type(typ)

    def statement_inference_is_variant_target(self, typ: HirType) -> bool:
        """为 statement inference 协作者提供 is variant target 能力。"""

        return self._is_variant_target(typ)

    def statement_inference_mark_deleted_ref_name(self, target: HirExpression) -> None:
        """为 statement inference 协作者提供 mark deleted ref name 能力。"""

        self._mark_deleted_ref_name(target)

    def statement_inference_mark_ref_reassigned(self, name: str) -> None:
        """为 statement inference 协作者提供 mark ref reassigned 能力。"""

        self._mark_ref_reassigned(name)

    def statement_inference_normalize_lvalue_candidate(
        self, expr: HirExpression
    ) -> HirExpression:
        """为 statement inference 协作者提供 normalize lvalue candidate 能力。"""

        return self._normalize_lvalue_candidate(expr)

    def statement_inference_protocol_storage_type(self, typ: HirType) -> HirType:
        """为 statement inference 协作者提供 protocol storage type 能力。"""

        return self._protocol_storage_type(typ)

    def statement_inference_record_external_class_field(
        self, cls: HirClass, name: str, typ: HirType
    ) -> HirType:
        """为 statement inference 协作者提供 record external class field 能力。"""

        return self._record_external_class_field(cls, name, typ)

    def statement_inference_resolve_class_assignment(self, stmt: HirAssign) -> None:
        """为 statement inference 协作者提供 resolve class assignment 能力。"""

        self._resolve_class_assignment(stmt)

    def statement_inference_resolve_sequence_setitem(
        self,
        obj_type: HirType,
        expr: HirSubscript,
        value: HirExpression,
    ) -> HirFunction | None:
        """为 statement inference 协作者提供 resolve sequence setitem 能力。"""

        return self._resolve_sequence_setitem(obj_type, expr, value)

    def statement_inference_resolve_type_alias(self, alias: HirTypeAlias) -> None:
        """为 statement inference 协作者提供 resolve type alias 能力。"""

        self._resolve_type_alias(alias)

    @overload
    def statement_inference_resolve_type(self, typ: HirType) -> HirType:
        """为 statement inference 协作者提供 resolve type 能力。"""

    @overload
    def statement_inference_resolve_type(self, typ: None) -> None:
        """为 statement inference 协作者提供 resolve type 能力。"""

    def statement_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """为 statement inference 协作者提供 resolve type 能力。"""

        return self._resolve_type(typ)

    def statement_inference_set_inferred_return_none_seen(self, value: bool) -> None:
        """为 statement inference 协作者提供 set inferred return none seen 能力。"""

        self._state.infer_current_return_none_seen = value

    def statement_inference_storage_type_context(self, typ: HirType) -> HirType:
        """为 statement inference 协作者提供 storage type context 能力。"""

        return self._storage_type_context(typ)

    def _infer_stmt(self, stmt: HirStatement) -> None:
        """兼容入口：委托 statement inference 推断 statement。"""

        self._statement_inference_analyzer.infer_stmt(stmt)

    # Expression-form host contract.  Concrete ref/cref/vref, attribute,
    # subscript, literal and variant forms live in the explicit analyzer;
    # shared semantic services cross the root through named adapters.
    @property
    def expression_form_classes(self) -> dict[str, HirClass]:
        """返回 expression-form 的 class 索引。"""

        return self._classes

    @expression_form_classes.setter
    def expression_form_classes(self, value: dict[str, HirClass]) -> None:
        """替换 expression-form 的 class 索引。"""

        self._module_session.classes = value

    @property
    def expression_form_match_narrowing_stack(self) -> list[dict[str, HirType]]:
        """返回 expression-form 的 match narrowing 栈。"""

        return self._state.match_narrowing_stack

    @expression_form_match_narrowing_stack.setter
    def expression_form_match_narrowing_stack(
        self, value: list[dict[str, HirType]]
    ) -> None:
        """替换 expression-form 的 match narrowing 栈。"""

        self._state.match_narrowing_stack = value

    def expression_form_type_error_cls(self) -> type[Exception]:
        """返回 expression-form 类型错误类。"""

        return self._type_error_cls

    def expression_form_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 expression-form 检查赋值性。"""

        self._type_check_analyzer.check_assignable(declared, inferred)

    def expression_form_check_hashable_runtime_type(
        self, typ: HirType, role: str
    ) -> None:
        """为 expression-form 检查可哈希性。"""

        self._type_check_analyzer.check_hashable_runtime_type(typ, role)

    def expression_form_class_concrete_method_for_requirement(
        self, cls: HirClass, requirement: HirFunction
    ) -> HirFunction | None:
        """为 expression-form 查找 class requirement 实现。"""

        return self._class_concrete_method_for_requirement(cls, requirement)

    def expression_form_class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """为 expression-form 返回 hard interface requirements。"""

        return self._class_hard_requirement_methods_for_type(interface_type)

    def expression_form_class_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """为 expression-form 返回 interface method surface。"""

        return self._class_interface_methods_for_type(interface_type)

    def expression_form_class_missing_associated_type_bindings(
        self, interface_type: HirType, actual_cls: HirClass
    ) -> list[str]:
        """为 expression-form 返回缺失 associated type binding。"""

        return self._class_missing_associated_type_bindings_for_interface(
            interface_type, actual_cls
        )

    def expression_form_class_missing_interface_methods(
        self, interface_type: HirType, actual_cls: HirClass
    ) -> list[HirFunction]:
        """为 expression-form 返回缺失 interface methods。"""

        return self._class_missing_interface_methods_for_type(
            interface_type, actual_cls
        )

    def expression_form_class_satisfies_protocol_runtime(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        """为 expression-form 判断运行时 protocol 满足关系。"""

        return self._class_satisfies_protocol_runtime(cls_type, protocol_type)

    def expression_form_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """为 expression-form 转换 cref rvalue。"""

        return self._coerce_cref_rvalue(expr, expected_type)

    def expression_form_coerce_selected_ref_like_variant_member(
        self, expr: HirVariantConsExpr
    ) -> None:
        """为 expression-form 修正 variant ref-like member。"""

        self._coerce_selected_ref_like_variant_member(expr)

    def expression_form_coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """为 expression-form 转换 storage value。"""

        return self._coerce_storage_value(expr, expected_type)

    def expression_form_ensure_class_interface_can_be_runtime_vref(
        self, interface_type: HirType
    ) -> None:
        """为 expression-form 校验 class interface vref。"""

        self._ensure_class_interface_can_be_runtime_vref(interface_type)

    def expression_form_ensure_concrete_class(
        self, cls: HirClass, context: str
    ) -> None:
        """为 expression-form 校验 class 可实例化。"""

        self._ensure_concrete_class(cls, context)

    def expression_form_ensure_function_inferred(self, func: HirFunction) -> None:
        """为 expression-form 确保函数完成推断。"""

        self._ensure_function_inferred(func)

    def expression_form_ensure_protocol_can_be_runtime_vref(
        self, protocol_type: HirType
    ) -> None:
        """为 expression-form 校验 protocol vref。"""

        self._ensure_protocol_can_be_runtime_vref(protocol_type)

    def expression_form_function_effective_return_type(
        self, func: HirFunction
    ) -> HirType | None:
        """为 expression-form 返回函数有效返回类型。"""

        return self._function_effective_return_type(func)

    def expression_form_infer_class(self, cls: HirClass) -> None:
        """为 expression-form 推断 class。"""

        self._infer_class(cls)

    def expression_form_infer_expr(self, expr: HirExpression) -> None:
        """为 expression-form 推断子表达式。"""

        self._infer_expr(expr)

    def expression_form_infer_slice(self, expr: HirSlice) -> None:
        """为 expression-form 推断 slice。"""

        self._infer_slice(expr)

    def expression_form_is_class_interface_type(self, typ: HirType | None) -> bool:
        """为 expression-form 判断 class interface 类型。"""

        return self._is_class_interface_type(typ)

    def expression_form_is_except_binding_state_view_attr(self, expr: HirAttr) -> bool:
        """为 expression-form 判断 exception binding view 属性。"""

        return self._is_except_binding_state_view_attr(expr)

    def expression_form_is_lvalue_expr(self, expr: HirExpression) -> bool:
        """为 expression-form 判断 lvalue。"""

        return self._is_lvalue_expr(expr)

    def expression_form_is_protocol_type(self, typ: HirType) -> bool:
        """为 expression-form 判断 protocol 类型。"""

        return self._is_protocol_type(typ)

    def expression_form_is_slice_subscript(self, expr: HirSubscript) -> bool:
        """为 expression-form 判断 slice subscript。"""

        return self._is_slice_subscript(expr)

    def expression_form_is_slice_type(self, typ: HirType | None) -> bool:
        """为 expression-form 判断 slice 类型。"""

        return self._is_slice_type(typ)

    def expression_form_match_narrowed_expr_type(
        self, expr: HirExpression
    ) -> HirType | None:
        """为 expression-form 查询 match narrowing 类型。"""

        key = match_expr_key(expr)
        if key is None:
            return None
        for mapping in reversed(self._state.match_narrowing_stack):
            if key in mapping:
                return mapping[key]
        return None

    def expression_form_normalize_class_interface_target_type(
        self, typ: HirType
    ) -> HirType:
        """为 expression-form 规范化 class interface target。"""

        return self._normalize_class_interface_target_type(typ)

    def expression_form_normalize_lvalue_candidate(
        self, expr: HirExpression
    ) -> HirExpression:
        """为 expression-form 规范化 lvalue candidate。"""

        return self._normalize_lvalue_candidate(expr)

    def expression_form_resolve_array_size(self, size: object) -> int | str | None:
        """为 expression-form 解析数组尺寸。"""

        return self._resolve_array_size(size)

    def expression_form_resolve_sequence_getitem(
        self, obj_type: HirType, expr: HirSubscript
    ) -> HirFunction | None:
        """为 expression-form 解析 sequence getitem。"""

        return self._resolve_sequence_getitem(obj_type, expr)

    @overload
    def expression_form_resolve_type(self, typ: HirType) -> HirType:
        """为 expression-form 协作者提供 resolve type 能力。"""

    @overload
    def expression_form_resolve_type(self, typ: None) -> None:
        """为 expression-form 协作者提供 resolve type 能力。"""

    def expression_form_resolve_type(self, typ: HirType | None) -> HirType | None:
        """为 expression-form 解析类型。"""

        return self._resolve_type(typ)

    def expression_form_select_variant_member(
        self, variant_type: HirType, value_type: HirType
    ) -> int | None:
        """为 expression-form 选择 variant member。"""

        return self._select_variant_member(variant_type, value_type)

    def expression_form_sequence_item_type(
        self, return_type: HirType | None
    ) -> HirType:
        """为 expression-form 解析 sequence item 类型。"""

        return self._sequence_item_type(return_type)

    def expression_form_tuple_homogeneous_lvalue_type(
        self, typ: HirTupleType
    ) -> HirType | None:
        """为 expression-form 解析 tuple homogeneous lvalue 类型。"""

        return self._tuple_homogeneous_lvalue_type(typ)

    def expression_form_tuple_iter_value_type(self, typ: HirTupleType) -> HirType:
        """为 expression-form 解析 tuple iterator value 类型。"""

        return self._tuple_iter_value_type(typ)

    def _infer_ref_expr(self, expr: HirRefExpr) -> None:
        """兼容入口：委托 expression-form analyzer 推断 ref。"""

        self._expression_form_analyzer.infer_ref_expr(expr)

    def _infer_cref_expr(self, expr: HirCrefExpr) -> None:
        """兼容入口：委托 expression-form analyzer 推断 cref。"""

        self._expression_form_analyzer.infer_cref_expr(expr)

    def _infer_cref_load_expr(self, expr: HirCrefLoadExpr) -> None:
        """兼容入口：委托 expression-form analyzer 推断 cref load。"""

        self._expression_form_analyzer.infer_cref_load_expr(expr)

    def _infer_vref_expr(self, expr: HirVrefExpr) -> None:
        """兼容入口：委托 expression-form analyzer 推断 vref。"""

        self._expression_form_analyzer.infer_vref_expr(expr)

    def _infer_unsafe_cast_expr(self, expr: HirUnsafeCastExpr) -> None:
        """兼容入口：委托 expression-form analyzer 推断 unsafe cast。"""

        self._expression_form_analyzer.infer_unsafe_cast_expr(expr)

    def _infer_attr_expr(self, expr: HirExpression) -> None:
        """兼容入口：委托 expression-form analyzer 推断属性。"""

        self._expression_form_analyzer.infer_attr_expr(cast(HirAttr, expr))

    def _infer_subscript_expr(self, expr: HirSubscript) -> None:
        """兼容入口：委托 expression-form analyzer 推断下标。"""

        self._expression_form_analyzer.infer_subscript_expr(expr)

    def _infer_array_cons_expr(self, expr: HirArrayConsExpr) -> None:
        """兼容入口：委托 expression-form analyzer 推断数组构造。"""

        self._expression_form_analyzer.infer_array_cons_expr(expr)

    def _infer_variant_cons_expr(self, expr: HirVariantConsExpr) -> None:
        """兼容入口：委托 expression-form analyzer 推断 variant 构造。"""

        self._expression_form_analyzer.infer_variant_cons_expr(expr)

    def _infer_list_literal(self, expr: HirListLiteral) -> None:
        """兼容入口：委托 expression-form analyzer 推断 list literal。"""

        self._expression_form_analyzer.infer_list_literal(expr)

    def _infer_tuple_literal(self, expr: HirTupleLiteral) -> None:
        """兼容入口：委托 expression-form analyzer 推断 tuple literal。"""

        self._expression_form_analyzer.infer_tuple_literal(expr)

    def _infer_dict_literal(self, expr: HirDictLiteral) -> None:
        """兼容入口：委托 expression-form analyzer 推断 dict literal。"""

        self._expression_form_analyzer.infer_dict_literal(expr)

    def _infer_set_literal(self, expr: HirSetLiteral) -> None:
        """兼容入口：委托 expression-form analyzer 推断 set literal。"""

        self._expression_form_analyzer.infer_set_literal(expr)

    def _match_narrowed_expr_type(self, expr: HirExpression) -> HirType | None:
        """兼容入口：委托 expression-form analyzer 查询 narrowing。"""

        return self._expression_form_analyzer.match_narrowed_expr_type(expr)

    def builtin_grounding(self) -> GroundingSpace:
        """返回 builtin call analyzer 使用的 grounding。"""

        return self._grounding

    def builtin_error_cls(self) -> type[Exception]:
        """返回 builtin call analyzer 的异常类。"""

        return self._type_error_cls

    def builtin_resolve_type(self, typ: HirType | None) -> HirType | None:
        """为 builtin call analyzer 解析类型。"""

        return self._type_check_analyzer.resolve_type(typ)

    def builtin_check_assignable(self, declared: HirType, inferred: HirType) -> None:
        """为 builtin call analyzer 检查赋值性。"""

        self._type_check_analyzer.check_assignable(declared, inferred)

    def builtin_check_hashable_runtime_type(self, typ: HirType, role: str) -> None:
        """为 builtin call analyzer 检查 hashable 类型。"""

        self._type_check_analyzer.check_hashable_runtime_type(typ, role)

    def builtin_check_tuple_membership_comparable(
        self, value_type: HirType, tuple_type: HirTupleType
    ) -> None:
        """为 builtin call analyzer 检查 tuple membership。"""

        self._check_tuple_membership_comparable(value_type, tuple_type)

    def builtin_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """为 builtin call analyzer 转换 cref rvalue。"""

        return self._coerce_cref_rvalue(expr, expected_type)

    def builtin_coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """为 builtin call analyzer 转换 storage value。"""

        return self._coerce_storage_value(expr, expected_type)

    def builtin_array_iterator_type(self, typ: HirArrayType) -> HirUnresolvedType:
        """返回 array iterator 类型。"""

        return self._loop_inference_analyzer.array_iterator_type(typ)

    def builtin_dict_iterator_type(self, typ: HirDictType) -> HirUnresolvedType:
        """返回 dict iterator 类型。"""

        return self._loop_inference_analyzer.dict_iterator_type(typ)

    def builtin_dict_view_iterator_type(
        self, typ: HirUnresolvedType
    ) -> HirUnresolvedType:
        """返回 dict-view iterator 类型。"""

        return self._loop_inference_analyzer.dict_view_iterator_type(typ)

    def builtin_dict_view_type(
        self, typ: HirDictType, view_name: str
    ) -> HirUnresolvedType:
        """返回 dict view 类型。"""

        return self._loop_inference_analyzer.dict_view_type(typ, view_name)

    def builtin_list_iterator_type(self, typ: HirListType) -> HirUnresolvedType:
        """返回 list iterator 类型。"""

        return self._loop_inference_analyzer.list_iterator_type(typ)

    def builtin_set_iterator_type(self, typ: HirSetType) -> HirUnresolvedType:
        """返回 set iterator 类型。"""

        return self._loop_inference_analyzer.set_iterator_type(typ)

    def builtin_tuple_iterator_type(self, typ: HirTupleType) -> HirUnresolvedType:
        """返回 tuple iterator 类型。"""

        return self._loop_inference_analyzer.tuple_iterator_type(typ)

    def builtin_is_dict_view_type(self, typ: HirType | None) -> bool:
        """判断类型是否为 dict view。"""

        return self._loop_inference_analyzer.is_dict_view_type(typ)

    def builtin_is_supported_for_iterable_type(self, typ: HirType) -> bool:
        """判断类型是否支持 builtin iterable。"""

        return self._loop_inference_analyzer.is_supported_for_iterable_type(typ)

    def builtin_iterator_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """返回 iterator protocol 方法。"""

        return self._iterator_protocol_methods(typ)

    def builtin_sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """返回 sequence protocol 方法。"""

        return self._sequence_protocol_methods(typ)

    def _infer_builtin_name_call(self, expr: HirCall) -> bool:
        """兼容入口：委托 builtin 名称调用推断。"""

        return self._builtin_call_analyzer.infer_builtin_name_call(expr)

    def _infer_builtin_attr_call(self, expr: HirCall) -> bool:
        """兼容入口：委托 builtin 属性调用推断。"""

        return self._builtin_call_analyzer.infer_builtin_attr_call(expr)

    @overload
    def _resolve_type(self, typ: HirType) -> HirType: ...

    @overload
    def _resolve_type(self, typ: None) -> None: ...

    @override
    def _resolve_type(self, typ: HirType | None) -> HirType | None:
        """兼容入口：委托 type-check analyzer 解析类型。"""

        return self._type_check_analyzer.resolve_type(typ)

    @override
    def _check_assignable(self, declared: HirType, inferred: HirType) -> None:
        """兼容入口：委托 type-check analyzer 检查赋值性。"""

        self._type_check_analyzer.check_assignable(declared, inferred)

    @override
    def _check_explicit_numeric_conversion_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """兼容入口：委托显式数值转换检查。"""

        self._type_check_analyzer.check_explicit_numeric_conversion_assignable(
            declared, inferred
        )

    @override
    def _check_callable_param_compatible(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """兼容入口：委托 callable 参数赋值检查。"""

        self._type_check_analyzer.check_callable_param_compatible(declared, inferred)

    @override
    def _check_callable_argument_assignable(
        self, parameter_type: HirType, argument_type: HirType
    ) -> None:
        """兼容入口：委托 callable 参数方向检查。"""

        self._type_check_analyzer.check_callable_argument_assignable(
            parameter_type, argument_type
        )

    @override
    def _check_hashable_runtime_type(self, t: HirType, role: str) -> None:
        """兼容入口：委托运行时 hashable 检查。"""

        self._type_check_analyzer.check_hashable_runtime_type(t, role)

    @override
    def _type_object_static_interface_assignable(
        self, declared_inner: HirType, inferred_inner: HirType
    ) -> bool:
        """兼容入口：委托静态 interface 类型对象检查。"""

        return self._type_check_analyzer.type_object_static_interface_assignable(
            declared_inner, inferred_inner
        )

    @override
    def _check_function_value_runtime_escape(
        self,
        declared: HirType,
        value: HirExpression,
        *,
        context: str = "assignment",
    ) -> None:
        """兼容入口：委托 callable runtime escape 检查。"""

        self._type_check_analyzer.check_function_value_runtime_escape(
            declared, value, context=context
        )

    @override
    def _is_subclass(self, cls_name: str, base_name: str) -> bool:
        """兼容入口：委托 nominal subclass 检查。"""

        return self._type_check_analyzer.is_subclass(cls_name, base_name)

    @override
    def _is_numeric_primitive_type(self, typ: HirType | None) -> bool:
        """兼容入口：委托 numeric primitive 判断。"""

        return self._type_check_analyzer.is_numeric_primitive_type(typ)

    @override
    def _is_slice_type(self, typ: HirType | None) -> bool:
        """兼容入口：委托 slice 类型判断。"""

        return self._type_check_analyzer.is_slice_type(typ)

    @override
    def _resolve_array_size(self, size: object) -> int | str | None:
        """兼容入口：委托固定数组长度解析。"""

        return self._type_check_analyzer.resolve_array_size(size)

    @override
    def _resolve_generic_class_type(
        self, typ: HirGenericClassType
    ) -> HirUnresolvedType:
        """兼容入口：委托泛型 class 类型解析。"""

        return self._type_check_analyzer.resolve_generic_class_type(typ)

    @override
    def _callable_runtime_param_type(self, param_type: HirType) -> HirType:
        """兼容入口：委托 callable runtime 参数类型解析。"""

        return self._type_check_analyzer.callable_runtime_param_type(param_type)

    @override
    def _callable_duck_instance(
        self, target: HirFunction, concrete_types: dict[str, HirType]
    ) -> HirFunction:
        """兼容入口：委托 duck callable 特化。"""

        return self._type_check_analyzer.callable_duck_instance(target, concrete_types)

    @override
    def _callable_union_instance(
        self, target: HirFunction, concrete_types: dict[int, HirType]
    ) -> HirFunction:
        """兼容入口：委托 union callable 特化。"""

        return self._type_check_analyzer.callable_union_instance(target, concrete_types)

    @override
    def _prepare_callable_union_dispatch(
        self, declared: HirType, target: HirFunction
    ) -> None:
        """兼容入口：委托 callable union dispatch 准备。"""

        self._type_check_analyzer.prepare_callable_union_dispatch(declared, target)

    def _specialize_function_value_for_callable_type(
        self, target: HirFunction, declared: HirType
    ) -> HirFunction:
        """兼容入口：委托 function value 特化。"""

        return self._type_check_analyzer.specialize_function_value_for_callable_type(
            target, declared
        )

    @override
    def _function_value_target(self, value: HirExpression) -> HirFunction | None:
        """兼容入口：委托 function value 目标解析。"""

        return self._type_check_analyzer.function_value_target(value)

    @override
    def _is_none_type(self, typ: HirType) -> bool:
        """保留统一的 None 类型判断入口，消除多宿主签名歧义。"""

        return self._type_check_analyzer.is_none_type(typ)

    @property
    def cref_classes(self) -> dict[str, HirClass]:
        """为 cref analyzer 提供当前模块的 class 索引。"""

        return self._classes

    @property
    def const_method_self(self) -> bool:
        """为 cref analyzer 提供当前方法的 const self 状态。"""

        return self._const_method_self

    def resolve_cref_type(self, typ: HirType | None) -> HirType | None:
        """为 cref analyzer 解析类型别名和包装。"""

        return self._resolve_type(typ)

    def infer_cref_expr(self, expr: HirExpression) -> None:
        """为 cref analyzer 推断表达式类型。"""

        self._infer_expr(expr)

    def is_none_cref_type(self, typ: HirType) -> bool:
        """为 cref analyzer 判断 None 类型。"""

        return self._is_none_type(typ)

    def tuple_homogeneous_lvalue_type(self, typ: HirTupleType) -> HirType | None:
        """为 cref analyzer 查询 tuple lvalue 同质性。"""

        return self._tuple_homogeneous_lvalue_type(typ)

    def is_cref_slice_type(self, typ: HirType | None) -> bool:
        """为 cref analyzer 判断 slice 类型。"""

        return self._is_slice_type(typ)

    def _value_type(self, typ: HirType | None) -> HirType | None:
        """委托 session-owned cref analyzer 解析值类型。"""

        return self._semantic_session.cref_analyzer.value_type(typ)

    def _coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """委托 session-owned cref analyzer 加载右值。"""

        return self._semantic_session.cref_analyzer.coerce_rvalue(expr, expected_type)

    def _bind_cref_argument(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """委托 session-owned cref analyzer 绑定参数。"""

        if not isinstance(expected_type, HirCrefType):
            raise self._type_error_cls("cref parameter requires a cref type")
        return self._semantic_session.cref_analyzer.bind_argument(expr, expected_type)

    @override
    def _check_writable_target(self, target: HirExpression) -> None:
        """委托 session-owned cref analyzer 校验可写目标。"""

        self._semantic_session.cref_analyzer.check_writable_target(target)

    def _is_readonly_expr(self, expr: HirExpression) -> bool:
        """委托 session-owned cref analyzer 判断只读路径。"""

        return self._semantic_session.cref_analyzer.is_readonly_expr(expr)

    def _is_lvalue_expr(self, expr: HirExpression) -> bool:
        """委托 session-owned cref analyzer 判断 lvalue。"""

        return self._semantic_session.cref_analyzer.is_lvalue_expr(expr)

    @override
    def _normalize_lvalue_candidate(self, expr: HirExpression) -> HirExpression:
        """委托 session-owned cref analyzer 规范化 lvalue。"""

        return self._semantic_session.cref_analyzer.normalize_lvalue_candidate(expr)

    def _is_slice_subscript(self, expr: HirSubscript) -> bool:
        """委托 session-owned cref analyzer 判断切片下标。"""

        return self._semantic_session.cref_analyzer.is_slice_subscript(expr)

    def _is_except_binding_state_view_attr(self, expr: HirAttr) -> bool:
        """委托 session-owned cref analyzer 判断 except 状态视图。"""

        return self._semantic_session.cref_analyzer.is_except_binding_state_view_attr(
            expr
        )

    def _except_binding_has_object_field(
        self, except_decl: HirVarDecl, field_name: str
    ) -> bool:
        """委托 session-owned cref analyzer 查询异常对象字段。"""

        return self._semantic_session.cref_analyzer.except_binding_has_object_field(
            except_decl, field_name
        )

    def _is_exception_record_field_attr(self, expr: HirAttr) -> bool:
        """委托 session-owned cref analyzer 判断异常 record 字段。"""

        return self._semantic_session.cref_analyzer.is_exception_record_field_attr(expr)

    @property
    def exception_classes(self) -> dict[str, HirClass]:
        """为 exception analyzer 提供当前模块的 class 索引。"""

        return self._classes

    @property
    def current_function(self) -> HirFunction | None:
        """为 exception analyzer 提供当前函数。"""

        return self._current_function

    @property
    def except_depth(self) -> int:
        """为 exception analyzer 提供当前 except 嵌套深度。"""

        return self._except_depth

    @property
    def allow_builtin_exception_constructor_call(self) -> bool:
        """返回 raise 推断期间的内建异常构造许可。"""

        return self._allow_builtin_exception_constructor_call

    @allow_builtin_exception_constructor_call.setter
    def allow_builtin_exception_constructor_call(self, value: bool) -> None:
        """设置 raise 推断期间的内建异常构造许可。"""
        self._state.allow_builtin_exception_constructor_call = value

    @property
    def allow_destructor_exception_constructor_call(self) -> bool:
        """返回析构函数异常构造许可。"""

        return self._allow_destructor_exception_constructor_call

    @allow_destructor_exception_constructor_call.setter
    def allow_destructor_exception_constructor_call(self, value: bool) -> None:
        """设置析构函数异常构造许可。"""
        self._state.allow_destructor_exception_constructor_call = value

    def infer_exception_expr(self, expr: HirExpression) -> None:
        """为 exception analyzer 推断表达式。"""

        self._infer_expr(expr)

    def resolve_exception_type(self, typ: HirType | None) -> HirType | None:
        """为 exception analyzer 解析类型。"""

        return self._resolve_type(typ)

    def resolve_exception_constructor(
        self, cls: HirClass, class_name: str, expr: HirCall | HirNewExpr
    ) -> HirFunction | None:
        """为 exception analyzer 解析异常构造器。"""

        return self._resolve_constructor(cls, class_name, expr)

    def check_exception_assignable(self, declared: HirType, inferred: HirType) -> None:
        """为 exception analyzer 检查消息类型赋值性。"""

        self._check_assignable(declared, inferred)

    def mark_deleted_exception_ref(self, target: HirExpression) -> None:
        """为 exception analyzer 标记已消费的引用。"""

        self._mark_deleted_ref_name(target)

    def destructor_allows_direct_raise(self) -> bool:
        """为 exception analyzer 保留析构 raise 策略入口。"""

        return (
            self._semantic_session.exception_analyzer.current_function_is_destructor()
        )

    @override
    def _infer_raise_stmt(self, stmt: HirRaise) -> None:
        """委托 session-owned exception analyzer 推断 raise。"""

        self._semantic_session.exception_analyzer.infer_raise_stmt(stmt)

    def _is_builtin_exception_constructor(self, expr: HirExpression) -> bool:
        """委托 session-owned exception analyzer 判断内建构造器。"""

        return (
            self._semantic_session.exception_analyzer.is_builtin_exception_constructor(
                expr
            )
        )

    def _is_user_exception_constructor(self, expr: HirExpression) -> bool:
        """委托 session-owned exception analyzer 判断用户构造器。"""

        return self._semantic_session.exception_analyzer.is_user_exception_constructor(
            expr
        )

    def _is_user_exception_name(self, expr: HirExpression) -> bool:
        """委托 session-owned exception analyzer 判断异常类名称。"""

        return self._semantic_session.exception_analyzer.is_user_exception_name(expr)

    def _is_except_exception_binding_raise(self, expr: HirExpression) -> bool:
        """委托 session-owned exception analyzer 判断 except 绑定。"""

        return (
            self._semantic_session.exception_analyzer.is_except_exception_binding_raise(
                expr
            )
        )

    def _is_exception_record_raise(self, stmt: HirRaise) -> bool:
        """委托 session-owned exception analyzer 判断 ExceptionRecord。"""

        return self._semantic_session.exception_analyzer.is_exception_record_raise(stmt)

    def _is_user_exception_object_raise(self, stmt: HirRaise) -> bool:
        """委托 session-owned exception analyzer 判断异常对象。"""

        return self._semantic_session.exception_analyzer.is_user_exception_object_raise(
            stmt
        )

    def _is_exception_class(self, cls: HirClass) -> bool:
        """委托 session-owned exception analyzer 判断异常 class。"""

        return self._semantic_session.exception_analyzer.is_exception_class(cls)

    def _is_exception_class_name(self, cls_name: str) -> bool:
        """委托 session-owned exception analyzer 判断异常 class 名称。"""

        return self._semantic_session.exception_analyzer.is_exception_class_name(
            cls_name
        )

    def _check_builtin_exception_constructor(self, expr: HirCall) -> None:
        """委托 session-owned exception analyzer 校验内建构造器。"""

        self._semantic_session.exception_analyzer.check_builtin_exception_constructor(
            expr
        )

    def _current_function_is_destructor(self) -> bool:
        """委托 session-owned exception analyzer 判断析构函数。"""

        return (
            self._semantic_session.exception_analyzer.current_function_is_destructor()
        )

    @property
    def assign_classes(self) -> dict[str, HirClass]:
        """为 class assignment analyzer 提供当前模块的 class 索引。"""

        return self._classes

    def resolve_assign_type(self, typ: HirType | None) -> HirType | None:
        """为 class assignment analyzer 解析目标类型。"""

        return self._resolve_type(typ)

    def check_assign_target_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 class assignment analyzer 检查参数可赋值性。"""

        self._check_assignable(declared, inferred)

    def complete_assign_call_args(
        self, call: HirCall, func: HirFunction, *, skip_self: bool = False
    ) -> None:
        """为 class assignment analyzer 补全并 coercion 调用参数。"""

        self._complete_and_coerce_call_args(call, func, skip_self=skip_self)

    def _resolve_class_assign_initializer(self, decl: HirVarDecl) -> None:
        """委托 session-owned class assignment analyzer 解析初始化。"""

        self._semantic_session.class_assign_analyzer.resolve_initializer(decl)

    @override
    def _resolve_class_assignment(self, stmt: HirAssign) -> None:
        """委托 session-owned class assignment analyzer 解析赋值。"""

        self._semantic_session.class_assign_analyzer.resolve_assignment(stmt)

    def _assignment_target_type(self, target: HirExpression) -> HirType | None:
        """委托 session-owned class assignment analyzer 获取目标类型。"""

        return self._semantic_session.class_assign_analyzer.assignment_target_type(
            target
        )

    def _resolve_class_value_param_assign(self, func: HirFunction) -> None:
        """委托 session-owned class assignment analyzer 解析参数。"""

        self._semantic_session.class_assign_analyzer.resolve_class_value_param_assign(
            func
        )

    def _is_constructor_initializer(self, expr: HirExpression) -> bool:
        """委托 session-owned class assignment analyzer 判断构造初始化。"""

        return self._semantic_session.class_assign_analyzer.is_constructor_initializer(
            expr
        )

    def _is_constructor_for_class(self, expr: HirExpression, cls: HirClass) -> bool:
        """委托 session-owned class assignment analyzer 判断同名构造。"""

        return self._semantic_session.class_assign_analyzer.is_constructor_for_class(
            expr, cls
        )

    def _class_for_assign_target(self, typ: HirType | None) -> HirClass | None:
        """委托 session-owned class assignment analyzer 解析 class。"""

        return self._semantic_session.class_assign_analyzer.class_for_assign_target(typ)

    @property
    def constructor_classes(self) -> dict[str, HirClass]:
        """为 constructor analyzer 提供当前模块的 class 索引。"""

        return self._classes

    def storage_constructor_type(self, typ: HirType) -> HirType:
        """为 constructor analyzer 解析 storage context。"""

        return self._storage_type_context(typ)

    def infer_constructor_expr(self, expr: HirExpression) -> None:
        """为 constructor analyzer 推断表达式。"""

        self._infer_expr(expr)

    def resolve_constructor_type(self, typ: HirType | None) -> HirType | None:
        """为 constructor analyzer 解析类型。"""

        return self._resolve_type(typ)

    def is_constructor_lvalue(self, expr: HirExpression) -> bool:
        """为 constructor analyzer 判断目标可写性。"""

        return self._is_lvalue_expr(expr)

    def is_constructor_readonly(self, expr: HirExpression) -> bool:
        """为 constructor analyzer 判断目标只读性。"""

        return self._is_readonly_expr(expr)

    def ensure_concrete_constructor_class(self, cls: HirClass, context: str) -> None:
        """为 constructor analyzer 校验 class 可实例化。"""

        self._ensure_concrete_class(cls, context)

    def expand_constructor_kw_star_args(
        self, expr: HirCall | HirGenericClassConsExpr
    ) -> None:
        """为 constructor analyzer 展开静态 kw-star 参数。"""

        self._expand_kw_star_call_args(expr)

    def expand_runtime_constructor_kw_star_args(
        self, expr: HirCall, target: HirFunction, *, skip_self: bool = False
    ) -> None:
        """为 constructor analyzer 展开运行时 kw-star 参数。"""

        self._expand_runtime_kw_star_call_args_for_function(
            expr, target, skip_self=skip_self
        )

    def infer_and_coerce_constructor_child(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """为 constructor analyzer 推断并 coercion 子元素。"""

        return self._infer_and_coerce_storage_child(expr, expected_type)

    def infer_constructor_function(
        self, func: HirFunction, owner_class: HirClass | None = None
    ) -> None:
        """为 constructor analyzer 推断构造器函数。"""

        self._infer_function_with_owner_class(func, owner_class)

    def check_constructor_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 constructor analyzer 检查数组 placement 类型。"""

        self._check_assignable(declared, inferred)

    def check_constructor_kwargs(self, func: HirFunction, call: HirCall) -> None:
        """为 constructor analyzer 校验关键字参数。"""

        self._check_call_kwargs(func, call)

    def check_constructor_numeric_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 constructor analyzer 校验显式数值转换。"""

        self._check_explicit_numeric_conversion_assignable(declared, inferred)

    def coerce_constructor_argument(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None = None,
    ) -> HirExpression:
        """为 constructor analyzer coercion 构造参数。"""

        return self._coerce_argument_for_param(
            arg, param, generic_params=generic_params
        )

    def function_has_constructor_class_constraints(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """为 constructor analyzer 判断 class constraint。"""

        return self._function_has_class_constraint_params(func, skip_self=skip_self)

    def monomorphize_constructor_class_constraints(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        """为 constructor analyzer 单态化 class constraint。"""

        return self._monomorphize_class_constraint_params(
            func,
            args,
            kwargs,
            skip_self=skip_self,
            owner_class=owner_class,
        )

    def resolve_constructor(
        self, cls: HirClass, class_name: str, expr: HirCall | HirNewExpr
    ) -> HirFunction | None:
        """为其它 HIR feature 保留构造器解析入口。"""

        return self._semantic_session.constructor_analyzer.resolve_constructor_for_expr(
            cls, class_name, expr
        )

    def resolve_constructor_array_size(self, size: object) -> int | str | None:
        """为 constructor analyzer 解析数组尺寸。"""

        return self._resolve_array_size(size)

    def single_constructor_candidate(self, target: HirClass) -> HirFunction | None:
        """为 constructor analyzer 选择单一构造器候选。"""

        return self._single_constructor_candidate(target)

    def _infer_new_expr(self, expr: HirNewExpr) -> None:
        """委托 session-owned constructor analyzer 推断 new。"""

        self._semantic_session.constructor_analyzer.infer_new_expr(expr)

    def _infer_placement_new_expr(self, expr: HirNewExpr, target_type: HirType) -> None:
        """委托 session-owned constructor analyzer 推断 placement new。"""

        self._semantic_session.constructor_analyzer.infer_placement_new_expr(
            expr, target_type
        )

    def _infer_placement_new_array_expr(
        self, expr: HirNewExpr, target_type: HirArrayType
    ) -> None:
        """委托 session-owned constructor analyzer 推断数组 placement new。"""

        self._semantic_session.constructor_analyzer.infer_placement_new_array_expr(
            expr, target_type
        )

    def _resolve_constructor(
        self, cls: HirClass, class_name: str, expr: HirCall | HirNewExpr
    ) -> HirFunction | None:
        """委托 session-owned constructor analyzer 解析构造器。"""

        return self._semantic_session.constructor_analyzer.resolve_constructor_for_expr(
            cls, class_name, expr
        )

    def _infer_new_array_expr(
        self, expr: HirNewExpr, target_type: HirArrayType
    ) -> None:
        """委托 session-owned constructor analyzer 推断数组构造。"""

        self._semantic_session.constructor_analyzer.infer_new_array_expr(
            expr, target_type
        )

    def resolve_tuple_element_type(self, typ: HirType) -> HirType | None:
        """为 tuple analyzer 解析元素类型。"""

        return self._resolve_type(typ)

    def check_tuple_element_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 tuple analyzer 检查元素赋值兼容性。"""

        self._check_assignable(declared, inferred)

    def _tuple_homogeneous_lvalue_type(self, typ: HirTupleType) -> HirType | None:
        """委托 session-owned tuple analyzer 处理 lvalue 同质性。"""

        return self._semantic_session.tuple_type_analyzer.homogeneous_lvalue_type(typ)

    def _homogeneous_tuple_value_type(self, typ: HirTupleType) -> HirType:
        """委托 session-owned tuple analyzer 处理 tuple 值类型。"""

        return self._semantic_session.tuple_type_analyzer.homogeneous_value_type(typ)

    def _tuple_iter_value_type(self, typ: HirTupleType) -> HirType:
        """委托 session-owned tuple analyzer 处理 iterator 值类型。"""

        return self._semantic_session.tuple_type_analyzer.iter_value_type(typ)

    def _make_tuple_variant_type(self, typ: HirTupleType) -> HirType:
        """保留 tuple variant 类型的兼容入口。"""

        return HirVariantType(members=list(typ.elements))

    def resolve_variant_target_type(self, typ: HirType) -> HirType | None:
        """为 variant target analyzer 解析目标类型。"""

        return self._resolve_type(typ)

    @override
    def _is_variant_target(self, typ: HirType) -> bool:
        """委托 session-owned analyzer 判断 variant target。"""

        return self._semantic_session.variant_target_analyzer.is_variant_target(typ)

    @override
    def _variant_target_type(self, typ: HirType) -> HirVariantType:
        """委托 session-owned analyzer 规范化 variant target。"""

        return self._semantic_session.variant_target_analyzer.target_type(typ)

    def check_variant_member_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """为 variant target analyzer 检查成员可赋值性。"""

        self._check_assignable(declared, inferred)

    @override
    def _select_variant_member(
        self, variant_type: HirType, value_type: HirType
    ) -> int | None:
        """委托 session-owned analyzer 选择 variant 成员。"""

        resolved = self._resolve_type(variant_type)
        if not isinstance(resolved, HirVariantType):
            raise self._type_error_cls(
                f"Expected variant member selection target, got {resolved}"
            )
        return self._semantic_session.variant_target_analyzer.select_member(
            resolved, value_type
        )

    @override
    def _storage_type_context(self, typ: HirType) -> HirType:
        """委托 session-owned analyzer 递归转换 storage context。"""

        return self._semantic_session.variant_target_analyzer.storage_type_context(typ)

    def coerce_variant_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """为 variant target analyzer 提供参数 coercion 能力。"""

        return self._coerce_argument_expr(expr, expected_type)

    def resolve_variant_array_size(self, size: object) -> int | str | None:
        """为 variant target analyzer 解析数组尺寸。"""

        return self._resolve_array_size(size)

    def check_variant_hashable_runtime_type(self, typ: HirType, role: str) -> None:
        """为 variant target analyzer 检查容器键/元素可哈希性。"""

        self._check_hashable_runtime_type(typ, role)

    def infer_variant_expr(self, expr: HirExpression) -> None:
        """为 variant target analyzer 提供表达式推断能力。"""

        self._infer_expr(expr)

    def coerce_variant_type_object_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """为后续 variant type-object coercion 保留窄宿主入口。"""

        return self._coerce_type_object_value(expr, expected_type)

    def coerce_variant_member_type_object_value(
        self, expr: HirExpression, expected_type: HirTypeObjectType
    ) -> HirExpression:
        """按单个 variant type-object member 转换 class alias 值。"""

        return self._coerce_type_object_value(expr, expected_type)

    def bind_variant_cref_argument(
        self, expr: HirExpression, expected_type: HirCrefType
    ) -> HirExpression:
        """为后续 variant cref coercion 保留窄宿主入口。"""

        return self._bind_cref_argument(expr, expected_type)

    def check_variant_assignable(self, declared: HirType, inferred: HirType) -> None:
        """为 variant box analyzer 检查完整目标赋值性。"""

        self._check_assignable(declared, inferred)

    @property
    def variant_classes(self) -> dict[str, HirClass]:
        """为 variant method analyzer 提供当前模块 class 索引。"""

        return self._classes

    def coerce_variant_call_args(
        self, call: HirCall, func: HirFunction, *, skip_self: bool = False
    ) -> None:
        """为 variant method analyzer 提供 call argument coercion。"""

        self._coerce_call_args(call, func, skip_self=skip_self)

    def check_variant_call_kwargs(self, func: HirFunction, call: HirCall) -> None:
        """为 variant method analyzer 校验 call kwargs。"""

        self._check_call_kwargs(func, call)

    def check_variant_interface_call_args(
        self, call: HirCall, func: HirFunction
    ) -> None:
        """为 variant method analyzer 校验 closed interface ABI 参数。"""

        self._check_interface_call_args_closed_abi(call, func)

    def resolve_variant_method_by_call(
        self, cls: HirClass, method_name: str, call: HirCall
    ) -> HirFunction | None:
        """为 variant method analyzer 解析普通成员方法。"""

        return self._resolve_method_by_call(cls, method_name, call)

    @override
    def _coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """委托 session-owned analyzer 递归 coercion storage value。"""

        return self._semantic_session.variant_target_analyzer.coerce_storage_value(
            expr, expected_type
        )

    @override
    def _infer_storage_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """委托 session-owned analyzer 先推断再 coercion storage expression。"""

        return self._semantic_session.variant_target_analyzer.infer_storage_expr(
            expr, expected_type
        )

    def _infer_and_coerce_storage_child(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """委托 session-owned analyzer 处理 storage child。"""

        return self._semantic_session.variant_target_analyzer.infer_and_coerce_storage_child(
            expr, expected_type
        )

    @override
    def _box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        """委托 session-owned analyzer 包装 variant expression。"""

        return self._semantic_session.variant_target_analyzer.box_expr(
            target_type, value
        )

    def _coerce_selected_ref_like_variant_member(
        self, expr: HirVariantConsExpr
    ) -> None:
        """委托 session-owned analyzer 修正 ref-like variant member。"""

        self._semantic_session.variant_target_analyzer.coerce_selected_ref_like_variant_member(
            expr
        )

    def _resolve_variant_method_call(
        self, expr: HirCall, obj_type: HirType | None
    ) -> list[tuple[int, HirType, HirFunction]] | None:
        """委托 session-owned analyzer 解析 variant method call。"""

        return self._semantic_session.variant_target_analyzer.resolve_method_call(
            expr, obj_type
        )

    @property
    def operator_classes(self) -> dict[str, HirClass]:
        """为 operator analyzer 提供当前模块 class 索引。"""

        return self._classes

    def resolve_operator_type(self, typ: HirType | None) -> HirType | None:
        """为 operator analyzer 解析 operand 类型。"""

        return self._resolve_type(typ)

    def infer_operator_expr(self, expr: HirExpression) -> None:
        """为 operator analyzer 提供表达式推断能力。"""

        self._infer_expr(expr)

    def check_operator_assignable(self, declared: HirType, inferred: HirType) -> None:
        """为 operator analyzer 提供赋值兼容性检查。"""

        self._check_assignable(declared, inferred)

    def callable_params(
        self, func: HirFunction, *, param_offset: int = 0
    ) -> list[HirParam]:
        """为 operator analyzer 提供参数列表视图。"""

        return self._callable_params(func, param_offset=param_offset)

    def coerce_operator_argument_for_param(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: Sequence[HirGenericParam] | None = None,
    ) -> HirExpression:
        """为 operator analyzer 提供参数 coercion。"""

        return self._coerce_argument_for_param(
            arg,
            param,
            generic_params=list(generic_params) if generic_params is not None else None,
        )

    def function_has_class_constraint_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """为 operator analyzer 查询泛型 class constraint。"""

        return self._function_has_class_constraint_params(func, skip_self=skip_self)

    def infer_operator_function_with_owner(
        self, func: HirFunction, owner_class: HirClass | None = None
    ) -> None:
        """为 operator analyzer 推断已选择的 operator function。"""

        self._infer_function_with_owner_class(func, owner_class)

    def monomorphize_operator_class_constraints(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        """为 operator analyzer 提供 class constraint 特化。"""

        return self._monomorphize_class_constraint_params(
            func,
            args,
            kwargs,
            skip_self=skip_self,
            owner_class=owner_class,
        )

    def class_interface_target_has_surface(self, typ: HirType) -> bool:
        """为 operator analyzer 查询 interface surface。"""

        return self._class_interface_target_has_surface(typ)

    def _resolve_operator_overload(self, expr: HirBinOp) -> HirFunction | None:
        """委托 session-owned analyzer 解析 operator overload。"""

        return self._semantic_session.operator_analyzer.resolve_overload(expr)

    def _complete_operator_args(
        self, expr: HirBinOp, func: HirFunction
    ) -> list[HirExpression]:
        """委托 session-owned analyzer 补全 operator 参数。"""

        return self._semantic_session.operator_analyzer.complete_args(expr, func)

    def _operator_overload_has_closed_class_params(
        self, func: HirFunction, args: list[HirExpression]
    ) -> bool:
        """委托 session-owned analyzer 判断闭合 class 参数。"""

        return (
            self._semantic_session.operator_analyzer.overload_has_closed_class_params(
                func, args
            )
        )

    def _class_for_operator_receiver(self, typ: HirType | None) -> HirClass | None:
        """委托 session-owned analyzer 查找 operator receiver class。"""

        return self._semantic_session.operator_analyzer.class_for_receiver(typ)

    def _operator_method_name(self, op: str) -> str | None:
        """委托 session-owned analyzer 查找 operator method 名称。"""

        return self._semantic_session.operator_analyzer.method_name(op)

    def check_explicit_protocol_impls(self, cls: HirClass) -> None:
        """检查类声明显式实现的协议。"""

        self._check_explicit_protocol_impls(cls)

    def monomorphized_function_count(self) -> int:
        """返回待追加的单态化函数数量。"""

        return len(self._mono_instances)

    def monomorphized_function_at(self, index: int) -> HirFunction:
        """返回指定顺序的待追加单态化函数。"""

        return self._mono_instances[index]

    def infer_monomorphized_function(self, func: HirFunction) -> None:
        """推断一个新增的单态化函数。"""

        self._infer_function(func)

    def _reset_inference_session(self, module: HirModule) -> None:
        """重置一次模块推断的可变 session 状态。"""

        self._semantic_session.reset(module)

    def _infer_decl(self, node: HirNode) -> None:
        self._semantic_session.run_declaration(node)

    @override
    def _resolve_type_alias(self, alias: HirTypeAlias) -> None:
        self._semantic_session.type_alias_analyzer.resolve(alias)

    def _resolve_required_type(self, typ: HirType) -> HirType:
        """解析语义阶段已经确认非空的类型节点。"""

        resolved = self._type_check_analyzer.resolve_type(typ)
        if resolved is None:
            raise TypeError("required HIR type resolved to None")
        return resolved

    def _attach_type_alias_constructor_metadata(self, alias: HirTypeAlias) -> None:
        """为类型别名保留泛型类构造器模板元数据。"""

        attach_type_alias_constructor_metadata(alias, self._classes)
