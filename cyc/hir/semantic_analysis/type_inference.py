"""HIR type inference and type checking."""

from collections.abc import Mapping, Sequence
from typing import TypeVar, cast, overload, override

from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.call_resolution import (
    lookup_method_overloads,
    resolve_call_overload,
)
from cyc.hir.candidate_outcomes import CandidateMismatch
from cyc.hir.decorators import (
    decorators_mark_const_method,
    decorators_mark_staticmethod,
)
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
    HirNameRef,
    HirNewExpr,
    HirNode,
    HirParam,
    HirProtocol,
    HirPtrType,
    HirRaise,
    HirRefExpr,
    HirRefType,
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
    HirVrefType,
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
from cyc.hir.semantic_analysis.function_context import (
    origin_module_type_bindings_scope,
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
    """Represent a failure in HIR type inference or constraint checking."""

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
        """Return the compatibility inference state object held by the semantic session."""

        return self._semantic_session.inference

    @_session.setter
    def _session(self, value: TypeInferenceSession) -> None:
        self._semantic_session.inference = value

    @property
    def _module_orchestrator(self) -> ModuleInferenceOrchestrator:
        """Return the module orchestrator held by the semantic session."""

        return self._semantic_session.module_orchestrator

    @property
    def _declaration_orchestrator(self) -> TypeInferenceDeclarationOrchestrator:
        """Return the declaration orchestrator held by the semantic session."""

        return self._semantic_session.declaration_orchestrator

    @property
    @override
    def _module_session(self) -> TypeInferenceModuleSession:
        """Return the module-level state of the current semantic session."""

        return self._session.module

    @_module_session.setter
    @override
    def _module_session(self, value: TypeInferenceModuleSession) -> None:
        self._session.module = value

    @property
    @override
    def _state(self) -> TypeInferenceState:
        """Return the function-level state of the current semantic session."""

        return self._session.state

    @_state.setter
    @override
    def _state(self, value: TypeInferenceState) -> None:
        self._session.state = value

    def infer(self, module: HirModule) -> HirModule:
        """After name resolution, `TypeInferrer().infer(hir_module)` performs type inference.
        This step relies on name resolution results. For example, a function call must first know which function or overload set the callee may refer to before selecting the concrete candidate and return type from argument types.
        Failures are wrapped as:
        ```
        ModuleLoadError("Type error in ...")
        ```
        """
        self._reset_inference_session(module)
        return self._semantic_session.run(module)

    def cache_protocol_runtime_classes(self) -> None:
        """Cache protocol runtime classes for the current module for use by module orchestration collaborators."""

        self._cache_protocol_runtime_classes()

    def configure_module_bindings(
        self,
        classes: dict[str, HirClass],
        type_aliases: dict[str, HirType],
        protocols: dict[str, HirProtocol],
        grounding: GroundingSpace,
        module_assigned: set[str],
    ) -> None:
        """Accept module-level type bindings and centrally maintain input indices for the inference session."""

        self._module_session.configure_bindings(
            classes,
            type_aliases,
            protocols,
            grounding,
            module_assigned,
        )

    def mark_module_variable_assigned(self, name: str) -> None:
        """Register definite-assignment facts for module-level variables."""

        self._assigned.add(name)

    def resolve_module_type_alias(self, alias: HirTypeAlias) -> None:
        """Resolve module-level type aliases."""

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
        """Infer a module-level declaration."""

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
        """Provide function inference capabilities to the declaration dispatcher."""

        self._infer_function(func)

    def infer_class_declaration(self, cls: HirClass) -> None:
        """Provide class inference capabilities to the declaration dispatcher."""

        self._infer_class(cls)

    def infer_protocol_declaration(self, protocol: HirProtocol) -> None:
        """Provide protocol inference capabilities to the declaration dispatcher."""

        self._infer_protocol(protocol)

    def infer_variable_declaration(self, decl: HirVarDecl) -> None:
        """Provide variable inference capabilities to the declaration dispatcher."""

        self._infer_var_decl(decl)

    @property
    def type_error_cls(self) -> type[Exception]:
        """Return the type error class used by the tuple analyzer."""

        return self._type_error_cls

    # Type-checking host contract.  These named adapters keep the type-check
    # responsibility closure independent from the composition root while
    # preserving the existing semantic collaborators' compatibility methods.
    def type_check_classes(self) -> dict[str, HirClass]:
        """Return the class index of the current module."""

        return self._classes

    def type_check_replace_classes(self, value: dict[str, HirClass]) -> None:
        """Replace the class index of the current module."""

        self._module_session.classes = value

    def type_check_class_aliases(self) -> dict[str, HirClass]:
        """Return the class alias index of the current module."""

        return self._class_aliases

    def type_check_replace_class_aliases(self, value: dict[str, HirClass]) -> None:
        """Replace the class alias index for the current module."""

        self._module_session.class_aliases = value

    def type_check_type_aliases(self) -> dict[str, HirType]:
        """Return the type alias index for the current module."""

        return self._type_aliases

    def type_check_replace_type_aliases(self, value: dict[str, HirType]) -> None:
        """Replace the type alias index for the current module."""

        self._module_session.type_aliases = value

    def type_check_resolving_type_aliases(self) -> set[str]:
        """Return the set of alias names currently being resolved."""

        return self._resolving_type_aliases

    def type_check_replace_resolving_type_aliases(self, value: set[str]) -> None:
        """Replace the set of alias names currently being resolved."""

        self._module_session.resolving_type_aliases = value

    def type_check_mono_instances(self) -> list[HirFunction]:
        """Return the list of monomorphized functions to append."""

        return self._mono_instances

    def type_check_replace_mono_instances(self, value: list[HirFunction]) -> None:
        """Replace the session-owned list of monomorphized functions."""

        self._state.mono_instances = value

    def type_check_error_cls(self) -> type[Exception]:
        """Return the exception class used when type checking fails."""

        return self._type_error_cls

    def type_check_ensure_class_interface_can_be_runtime_vref(
        self, interface_type: HirType
    ) -> None:
        """Validate whether a class interface can be used for a runtime vref."""

        self._ensure_class_interface_can_be_runtime_vref(interface_type)

    def type_check_ensure_protocol_can_be_runtime_vref(
        self, protocol_type: HirType
    ) -> None:
        """Validate whether a protocol can be used for a runtime vref."""

        self._ensure_protocol_can_be_runtime_vref(protocol_type)

    def type_check_is_class_interface_type(self, typ: HirType | None) -> bool:
        """Determine whether a type is a class interface."""

        return self._is_class_interface_type(typ)

    def type_check_normalize_class_interface_target_type(self, typ: HirType) -> HirType:
        """Normalize the class interface target type."""

        return self._normalize_class_interface_target_type(typ)

    def type_check_infer_class(self, cls: HirClass) -> None:
        """Infer the class required for type checking."""

        self._infer_class(cls)

    def type_check_class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """Return the required methods of a hard protocol."""

        return self._class_hard_requirement_methods_for_type(interface_type)

    def type_check_class_static_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """Return the required methods of a static interface."""

        return self._class_static_interface_methods_for_type(interface_type)

    def type_check_class_concrete_method_for_requirement(
        self, cls: HirClass, requirement: HirFunction
    ) -> HirFunction | None:
        """Look up the concrete class implementation for an interface requirement."""

        return self._class_concrete_method_for_requirement(cls, requirement)

    def type_check_class_interface_type_name(self, typ: HirType | None) -> str | None:
        """Return the interface type name."""

        return self._class_interface_type_name(typ)

    def type_check_class_interface_target_has_surface(
        self, interface_type: HirType
    ) -> bool:
        """Determine whether a class interface has a checkable method surface."""

        return self._protocol_inference_analyzer.class_interface_target_has_surface(
            interface_type
        )

    def type_check_class_satisfies_class_interface(
        self, actual_type: HirType, interface_type: HirType
    ) -> bool | None:
        """Determine whether the actual class satisfies the class interface."""

        return self._class_satisfies_class_interface(actual_type, interface_type)

    def type_check_class_satisfies_protocol(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        """Determine whether a class satisfies a protocol."""

        return self._class_satisfies_protocol(cls_type, protocol_type)

    def type_check_is_protocol_type(self, typ: HirType) -> bool:
        """Determine whether a type is a protocol."""

        return self._is_protocol_type(typ)

    def type_check_kind_name(self, typ: HirType) -> str:
        """Return the diagnostic name of a type."""

        return self._kind_name(typ)

    def type_check_select_variant_member(
        self, variant_type: HirVariantType, value_type: HirType
    ) -> int | None:
        """Select the variant member matching the value type."""

        return self._select_variant_member(variant_type, value_type)

    def type_check_variant_target_type(self, typ: HirType) -> HirVariantType:
        """Normalize the variant target type."""

        return self._variant_target_type(typ)

    def type_check_callable_params(
        self, func: HirFunction, *, param_offset: int = 0
    ) -> list[HirParam]:
        """Return the effective parameter list of a callable."""

        return self._callable_params(func, param_offset=param_offset)

    def type_check_ensure_function_inferred(self, func: HirFunction) -> None:
        """Ensure the function has completed inference before callable specialization."""

        self._ensure_function_inferred(func)

    def type_check_clear_inferred_function(self, func: HirFunction) -> None:
        """Clear the inference flag on a specialized function."""

        for param in func.params:
            if param.declaration is not None:
                param.declaration.resolved_type = param.type_annotation
            self._clear_inference_state(param)
        self._clear_inference_state(func.body)

    def type_check_type_key(self, typ: HirType | None) -> str:
        """Generate a stable type specialization key."""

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
        """Compatibility entry point: delegate clearing specialization state to the type-check analyzer."""

        self._type_check_analyzer.clear_inferred_function(func)

    @override
    def _type_key(self, typ: HirType | None) -> str:
        """Compatibility entry point: delegate type key generation to the type-check analyzer."""

        return self._type_check_analyzer.type_key(typ)

    @override
    def _class_interface_target_has_surface(self, interface_type: HirType) -> bool:
        """Compatibility entry point: delegate interface surface lookup to the type-check analyzer."""

        return self._type_check_analyzer.class_interface_target_has_surface(
            interface_type
        )

    def type_check_resolve_generic_class_type(
        self, typ: HirGenericClassType
    ) -> HirUnresolvedType:
        """Provide generic class type resolution for the type-check analyzer."""

        return self._call_expression_analyzer.resolve_generic_class_type(typ)

    # Class-inference host contract.  The analyzer owns the class field,
    # associated-type and interface-default closure; these adapters expose
    # only the surrounding semantic services it is allowed to consume.
    def class_inference_classes(self) -> dict[str, HirClass]:
        """Return the class index used by class inference."""

        return self._classes

    def class_inference_replace_classes(self, value: dict[str, HirClass]) -> None:
        """Replace the class index used by class inference."""

        self._module_session.classes = value

    def class_inference_state(self) -> TypeInferenceState:
        """Return the function-level state used by class inference."""

        return self._state

    def class_inference_type_error_cls(self) -> type[Exception]:
        """Return the type error class used by class inference."""

        return self._type_error_cls

    def class_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve a type for class inference."""

        return self._type_check_analyzer.resolve_type(typ)

    def class_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check assignability for class inference."""

        self._type_check_analyzer.check_assignable(declared, inferred)

    def class_inference_associated_type_decls(
        self, cls: HirClass
    ) -> list[HirAssociatedTypeDecl]:
        """Return the associated type declarations of a class."""

        return self._class_associated_type_decls(cls)

    def class_inference_associated_type_defaults(
        self, cls: HirClass
    ) -> dict[str, HirType]:
        """Return the default associated type bindings of a class."""

        return self._class_associated_type_defaults(cls)

    def class_inference_associated_type_base_bindings(
        self, cls: HirClass
    ) -> dict[str, HirType]:
        """Return associated type bindings inherited by the class."""

        return self._class_associated_type_base_bindings(cls)

    def class_inference_coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Convert an argument expression for class inference."""

        return self._coerce_argument_expr(expr, expected_type)

    def class_inference_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """Convert a protocol value for class inference."""

        return self._coerce_protocol_value(expected_type, expr)

    def class_inference_infer_expr(self, expr: HirExpression) -> None:
        """Infer a default argument expression for class inference."""

        self._infer_expr(expr)

    def class_inference_infer_function(self, func: HirFunction) -> None:
        """Infer a member function for class inference."""

        self._infer_function(func)

    def class_inference_is_protocol_type(self, typ: HirType) -> bool:
        """Check whether a type is a protocol type for class inference."""

        return self._is_protocol_type(typ)

    def class_inference_normalize_protocol_impls(self, cls: HirClass) -> None:
        """Normalize a protocol implementation declaration for class inference."""

        self._protocol_inference_analyzer.normalize_class_protocol_impls(cls)

    def class_inference_protocol_storage_type(self, typ: HirType) -> HirType:
        """Return the protocol storage type for class inference."""

        return self._protocol_inference_analyzer.protocol_storage_type(typ)

    def class_inference_storage_type_context(self, typ: HirType) -> HirType:
        """Return the storage context type for class inference."""

        return self._storage_type_context(typ)

    def class_inference_substitute_associated_types(
        self, typ: HirType, bindings: dict[str, HirType]
    ) -> HirType:
        """Substitute associated types for class inference."""

        return self._protocol_inference_analyzer.substitute_associated_types(
            typ, bindings
        )

    def class_inference_type_associated_type_ref_names(
        self, typ: HirType | None
    ) -> set[str]:
        """Collect associated type references for class inference."""

        return self._protocol_inference_analyzer.type_associated_type_ref_names(typ)

    def class_inference_type_unresolved_associated_names(
        self, typ: HirType | None, associated_names: set[str]
    ) -> set[str]:
        """Collect unresolved associated type names for class inference."""

        return self._protocol_inference_analyzer.type_unresolved_associated_names(
            typ, associated_names
        )

    @override
    def _infer_class(self, cls: HirClass) -> None:
        """Compatibility entry point: delegate to the class inference analyzer."""

        origin_name = cls.provenance.origin_module_name
        if origin_name is None and cls.generic_class_template is not None:
            origin_name = cls.generic_class_template.provenance.origin_module_name
        with origin_module_type_bindings_scope(
            self._module_session, self._module, origin_name
        ):
            self._class_inference_analyzer.infer_class(cls)

    def _close_concrete_class_method_associated_types(
        self, cls: HirClass, bindings: dict[str, HirType]
    ) -> None:
        """Compatibility entry point for class associated-type closure."""

        self._class_inference_analyzer.close_concrete_class_method_associated_types(
            cls, bindings
        )

    def _close_type_with_class_associated_bindings(
        self, typ: HirType, associated_names: set[str], bindings: dict[str, HirType]
    ) -> HirType:
        """Compatibility entry point for class associated-type substitution."""

        return self._class_inference_analyzer.close_type_with_class_associated_bindings(
            typ, associated_names, bindings
        )

    def _validate_hard_protocol_class(
        self, cls: HirClass, base_classes: list[HirClass]
    ) -> None:
        """Compatibility entry point for hard protocol class validation."""

        self._class_inference_analyzer.validate_hard_protocol_class(cls, base_classes)

    def _validate_interface_signature_defaults(
        self, cls: HirClass, method: HirFunction
    ) -> None:
        """Compatibility entry point for interface default parameter validation."""

        self._class_inference_analyzer.validate_interface_signature_defaults(
            cls, method
        )

    def _validate_interface_default_against_type(
        self, param: HirParam, param_type: HirType
    ) -> None:
        """Compatibility entry point for interface default value type validation."""

        self._class_inference_analyzer.validate_interface_default_against_type(
            param, param_type
        )

    def _validate_closed_interface_signature_defaults(
        self, method: HirFunction
    ) -> None:
        """Compatibility entry point for closed interface default value validation."""

        self._class_inference_analyzer.validate_closed_interface_signature_defaults(
            method
        )

    @override
    def _record_external_class_field(
        self, cls: HirClass, name: str, typ: HirType
    ) -> HirType:
        """Compatibility entry point for recording external class fields."""

        return self._class_inference_analyzer.record_external_class_field(
            cls, name, typ
        )

    # Function-inference host contract.  Function body traversal owns its
    # return-ABI and temporary state transitions; the root supplies only
    # session/state access and semantic collaborators.
    def function_inference_state(self) -> TypeInferenceState:
        """Return the function-level state used by function inference."""

        return self._state

    def function_inference_module_session(self) -> TypeInferenceModuleSession:
        """Return the module-level state used by function inference."""

        return self._module_session

    def function_inference_module(self) -> HirModule | None:
        """Return the root module used by function inference."""

        return self._module

    def function_inference_module_assigned(self) -> set[str]:
        """Return module-level definitely assigned names."""

        return self._module_assigned

    def function_inference_inferred_functions(self) -> set[int]:
        """Return the set of completed function inferences."""

        return self._inferred_functions

    def function_inference_replace_inferred_functions(self, value: set[int]) -> None:
        """Replace the set of completed function inferences."""

        self._state.inferred_functions = value

    def function_inference_inferring_functions(self) -> set[int]:
        """Return the set of in-progress function inferences."""

        return self._inferring_functions

    def function_inference_replace_inferring_functions(self, value: set[int]) -> None:
        """Replace the set of in-progress function inferences."""

        self._state.inferring_functions = value

    def function_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve a type for function inference."""

        return self._type_check_analyzer.resolve_type(typ)

    def function_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check assignability for function inference."""

        self._type_check_analyzer.check_assignable(declared, inferred)

    def function_inference_coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Convert an argument expression for function inference."""

        return self._coerce_argument_expr(expr, expected_type)

    def function_inference_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """Convert a protocol value for function inference."""

        return self._coerce_protocol_value(expected_type, expr)

    def function_inference_has_class_constraints(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Check whether a function has class constraint parameters."""

        return self._function_has_class_constraint_params(func, skip_self=skip_self)

    def function_inference_has_duck_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Check whether a function has duck parameters."""

        return self._function_has_duck_params(func, skip_self=skip_self)

    def function_inference_has_kwargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Check whether a function has kwargs parameters."""

        return self._function_has_kwargs(func, skip_self=skip_self)

    def function_inference_has_union_params(self, func: HirFunction) -> bool:
        """Check whether a function has union parameters."""

        return self._function_has_union_params(func)

    def function_inference_has_varargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Check whether a function has varargs parameters."""

        return self._function_has_varargs(func, skip_self=skip_self)

    def function_inference_infer_expr(self, expr: HirExpression) -> None:
        """Infer an expression for function inference."""

        self._infer_expr(expr)

    def function_inference_infer_stmt(self, stmt: HirStatement) -> None:
        """Infer a statement for function inference."""

        self._infer_stmt(stmt)

    def function_inference_is_protocol_type(self, typ: HirType) -> bool:
        """Check whether a type is a protocol type for function inference."""

        return self._is_protocol_type(typ)

    def function_inference_protocol_storage_type(self, typ: HirType) -> HirType:
        """Return the protocol storage type for function inference."""

        return self._protocol_storage_type(typ)

    def function_inference_resolve_class_value_param_assign(
        self, func: HirFunction
    ) -> None:
        """Resolve class-value parameter assignments for function inference."""

        self._resolve_class_value_param_assign(func)

    def function_inference_stmt_stops_current_flow(self, stmt: HirStatement) -> bool:
        """Determine whether flow terminates for function inference."""

        return self._stmt_stops_current_flow(stmt)

    def function_inference_storage_type_context(self, typ: HirType) -> HirType:
        """Return the storage context type for function inference."""

        return self._storage_type_context(typ)

    def function_inference_type_error_cls(self) -> type[Exception]:
        """Return the type error class for function inference."""

        return self._type_error_cls

    @override
    def _infer_function(self, func: HirFunction) -> None:
        """Compatibility entry point: delegate to the function inference analyzer."""

        self._function_inference_analyzer.infer_function(func)

    @override
    def _ensure_function_inferred(self, func: HirFunction) -> None:
        """Compatibility entry point: delegate the function inference completion check."""

        self._function_inference_analyzer.ensure_function_inferred(func)

    def _function_effective_return_type(self, func: HirFunction) -> HirType | None:
        """Compatibility entry point: delegate the effective return type query."""

        return self._function_inference_analyzer.function_effective_return_type(func)

    # Loop-inference host contract.  Iterable-family recognition and loop
    # target metadata stay together in the analyzer; state and protocol
    # queries cross the root only through these named adapters.
    def loop_inference_state(self) -> TypeInferenceState:
        """Return the function-level state used by loop inference."""

        return self._state

    def loop_inference_type_error_cls(self) -> type[Exception]:
        """Return the type error class for loop inference."""

        return self._type_error_cls

    def loop_inference_assigned(self) -> set[str]:
        """Return the definite-assignment set for loop inference."""

        return self._state.assigned

    def loop_inference_replace_assigned(self, value: set[str]) -> None:
        """Replace the definite-assignment set for loop inference."""

        self._state.assigned = value

    def loop_inference_deleted_refs(self) -> set[str]:
        """Return the deleted-ref set for loop inference."""

        return self._state.deleted_refs

    def loop_inference_replace_deleted_refs(self, value: set[str]) -> None:
        """Replace the deleted-ref set for loop inference."""

        self._state.deleted_refs = value

    def loop_inference_destructor_local_receivers(self) -> set[str]:
        """Return the local constructor destructor receiver set."""

        return self._state.destructor_local_constructor_receivers

    def loop_inference_replace_destructor_local_receivers(
        self, value: set[str]
    ) -> None:
        """Replace the local constructor destructor receiver set."""

        self._state.destructor_local_constructor_receivers = value

    def loop_inference_destructor_self_receivers(self) -> set[str]:
        """Return the self-ref destructor receiver set."""

        return self._state.destructor_self_ref_receivers

    def loop_inference_replace_destructor_self_receivers(self, value: set[str]) -> None:
        """Replace the self-ref destructor receiver set."""

        self._state.destructor_self_ref_receivers = value

    def loop_inference_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """Convert a cref rvalue for loop inference."""

        return self._coerce_cref_rvalue(expr, expected_type)

    def loop_inference_infer_expr(self, expr: HirExpression) -> None:
        """Infer the iterable expression for loop inference."""

        self._infer_expr(expr)

    def loop_inference_infer_stmt(self, stmt: HirStatement) -> None:
        """Infer body statements for loop inference."""

        self._infer_stmt(stmt)

    def loop_inference_mark_ref_reassigned(self, name: str) -> None:
        """Mark ref reassignment for loop inference."""

        self._mark_ref_reassigned(name)

    def loop_inference_sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """Return the sequence protocol method for loop inference."""

        return self._sequence_protocol_methods(typ)

    def loop_inference_iterator_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """Return the iterator protocol method for loop inference."""

        return self._iterator_protocol_methods(typ)

    def loop_inference_iterator_protocol_for_dispatch(
        self, typ: HirType, iter_method: HirFunction, next_method: HirFunction
    ) -> tuple[HirFunction, HirFunction | None]:
        """Return effective (iter_fn, next_opt_fn) for zero-EH for-loop lowering."""

        return self._iterator_protocol_for_dispatch(typ, iter_method, next_method)

    def loop_inference_sequence_item_type(self, return_type: HirType | None) -> HirType:
        """Return the sequence item type for loop inference."""

        return self._sequence_item_type(return_type)

    def loop_inference_tuple_iter_value_type(self, typ: HirTupleType) -> HirType:
        """Return the tuple iterator value type for loop inference."""

        return self._tuple_iter_value_type(typ)

    def loop_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve the iterable type for loop inference."""

        return self._type_check_analyzer.resolve_type(typ)

    def loop_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Validate type assignability when a for target redefines an existing variable for loop inference."""

        self._check_assignable(declared, inferred)

    def _infer_for_stmt(self, stmt: HirFor) -> None:
        """Compatibility entry point: delegate to the loop inference analyzer."""

        self._loop_inference_analyzer.infer_for_stmt(stmt)

    def _is_dict_view_type(self, typ: HirType | None) -> bool:
        """Compatibility entry point: delegate dict view detection to the loop analyzer."""

        return self._loop_inference_analyzer.is_dict_view_type(typ)

    # Protocol-inference host contract.  Protocol declaration, class
    # interface and runtime surface recursion stay inside the analyzer.
    @property
    def protocol_inference_module(self) -> HirModule | None:
        """Return the current module used by protocol inference."""

        return self._module_session.module

    @protocol_inference_module.setter
    def protocol_inference_module(self, value: HirModule | None) -> None:
        """Replace the current module used by protocol inference."""

        self._module_session.module = value

    @property
    def protocol_inference_classes(self) -> dict[str, HirClass]:
        """Return the class index used by protocol inference."""

        return self._module_session.classes

    @protocol_inference_classes.setter
    def protocol_inference_classes(self, value: dict[str, HirClass]) -> None:
        """Replace the class index used by protocol inference."""

        self._module_session.classes = value

    @property
    def protocol_inference_class_aliases(self) -> dict[str, HirClass]:
        """Return the class alias index used by protocol inference."""

        return self._module_session.class_aliases

    @protocol_inference_class_aliases.setter
    def protocol_inference_class_aliases(self, value: dict[str, HirClass]) -> None:
        """Replace the class alias index used by protocol inference."""

        self._module_session.class_aliases = value

    @property
    def protocol_inference_type_aliases(self) -> dict[str, HirType]:
        """Return the type alias index used by protocol inference."""

        return self._module_session.type_aliases

    @protocol_inference_type_aliases.setter
    def protocol_inference_type_aliases(self, value: dict[str, HirType]) -> None:
        """Replace the type alias index used by protocol inference."""

        self._module_session.type_aliases = value

    @property
    def protocol_inference_protocols(self) -> dict[str, HirProtocol]:
        """Return the protocol index used by protocol inference."""

        return self._module_session.protocols

    @protocol_inference_protocols.setter
    def protocol_inference_protocols(self, value: dict[str, HirProtocol]) -> None:
        """Replace the protocol index used by protocol inference."""

        self._module_session.protocols = value

    @property
    def protocol_inference_resolving_type_aliases(self) -> set[str]:
        """Return the type alias currently being resolved by protocol inference."""

        return self._module_session.resolving_type_aliases

    @protocol_inference_resolving_type_aliases.setter
    def protocol_inference_resolving_type_aliases(self, value: set[str]) -> None:
        """Replace the type alias currently being resolved by protocol inference."""

        self._module_session.resolving_type_aliases = value

    @property
    def protocol_inference_module_assigned(self) -> set[str]:
        """Return the module-level definite assignment set used by protocol inference."""

        return self._module_session.module_assigned

    @protocol_inference_module_assigned.setter
    def protocol_inference_module_assigned(self, value: set[str]) -> None:
        """Replace the module-level definite assignment set used by protocol inference."""

        self._module_session.module_assigned = value

    @property
    def protocol_inference_grounding(self) -> GroundingSpace:
        """Return the grounding space used by protocol inference."""

        return self._module_session.grounding

    @protocol_inference_grounding.setter
    def protocol_inference_grounding(self, value: GroundingSpace) -> None:
        """Replace the grounding space used by protocol inference."""

        self._module_session.grounding = value

    @property
    def protocol_inference_inferred_protocols(self) -> set[int]:
        """Return the protocol identifiers whose inference is complete."""

        return self._state.inferred_protocols

    @protocol_inference_inferred_protocols.setter
    def protocol_inference_inferred_protocols(self, value: set[int]) -> None:
        """Replace the protocol identifiers whose inference is complete."""

        self._state.inferred_protocols = value

    @property
    def protocol_inference_inferring_protocols(self) -> set[int]:
        """Return the protocol identifiers currently being inferred."""

        return self._state.inferring_protocols

    @protocol_inference_inferring_protocols.setter
    def protocol_inference_inferring_protocols(self, value: set[int]) -> None:
        """Replace the protocol identifiers currently being inferred."""

        self._state.inferring_protocols = value

    def protocol_inference_type_error_cls(self) -> type[Exception]:
        """Return the type error class used by protocol inference."""

        return self._type_error_cls

    def protocol_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check type assignability for protocol inference."""

        self._check_assignable(declared, inferred)

    def protocol_inference_replace_class_bindings(
        self, classes: dict[str, HirClass]
    ) -> dict[str, HirClass]:
        """Temporarily replace class bindings for protocol inference."""

        return self._replace_class_bindings(classes)

    def protocol_inference_infer_expr(self, expr: HirExpression) -> None:
        """Infer subexpressions for protocol inference."""

        self._infer_expr(expr)

    def protocol_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve types for protocol inference."""

        return self._resolve_type(typ)

    def protocol_inference_bind_generic_arg_types(
        self,
        annotation: HirType,
        actual: HirType,
        generic_names: set[str],
        type_args: dict[str, HirType],
    ) -> None:
        """Bind generic argument types for protocol inference."""

        self._bind_generic_arg_types(annotation, actual, generic_names, type_args)

    def protocol_inference_clear_inferred_function(self, func: HirFunction) -> None:
        """Clean up function inference state for protocol inference."""

        self._clear_inferred_function(func)

    def protocol_inference_closed_interface_value_mismatch(
        self, expected: HirType, actual: HirType
    ) -> str | None:
        """Return a closed-interface mismatch diagnostic for protocol inference."""

        return self._closed_interface_value_mismatch(expected, actual)

    def protocol_inference_complete_generic_class_type_args(
        self, target: HirClass, type_args: list[HirType]
    ) -> list[HirType]:
        """Fill in generic class default parameters for protocol inference."""

        return self._complete_generic_class_type_args(target, type_args)

    def protocol_inference_generic_class_instance_for_type(
        self,
        typ: HirGenericClassType,
        target: HirClass | None = None,
    ) -> HirClass:
        """Return a concrete instance of a generic class for protocol inference."""

        return self._generic_class_instance_for_type(typ, target)

    def protocol_inference_infer_class(self, cls: HirClass) -> None:
        """Infer a class for protocol inference."""

        self._infer_class(cls)

    def protocol_inference_infer_function(self, func: HirFunction) -> None:
        """Infer a function for protocol inference."""

        self._infer_function(func)

    def protocol_inference_infer_function_with_owner_class(
        self, func: HirFunction, owner_class: HirClass | None = None
    ) -> None:
        """Infer a function in an owner class context for protocol inference."""

        self._infer_function_with_owner_class(func, owner_class)

    def protocol_inference_infer_vref_expr(self, expr: HirVrefExpr) -> None:
        """Infer a vref expression for protocol inference."""

        self._infer_vref_expr(expr)

    def protocol_inference_is_subclass(self, cls_name: str, base_name: str) -> bool:
        """Check class inheritance relationship for protocol inference."""

        return self._is_subclass(cls_name, base_name)

    def protocol_inference_resolve_method_by_call(
        self, cls: HirClass, method_name: str, call: HirCall
    ) -> HirFunction | None:
        """Resolve a method from call arguments for protocol inference."""

        return self._resolve_method_by_call(cls, method_name, call)

    def protocol_inference_substitute_type_args(
        self, typ: HirType, type_args: Mapping[str, HirType]
    ) -> HirType:
        """Substitute generic type parameters for protocol inference."""

        return self._substitute_type_args(typ, type_args)

    def protocol_inference_substitute_type_object_exprs[
        NodeT: (HirExpression, HirStatement)
    ](self, node: NodeT, type_args: Mapping[str, HirType]) -> NodeT:
        """Substitute a type-object expression for protocol inference."""

        return self._substitute_type_object_exprs(node, type_args)

    def protocol_inference_validate_closed_interface_signature_defaults(
        self, method: HirFunction
    ) -> None:
        """Validate closed-interface signature defaults for protocol inference."""

        self._validate_closed_interface_signature_defaults(method)

    def _cache_protocol_runtime_classes(self) -> None:
        """Compatibility entry point: cache the protocol runtime class mapping."""

        self._protocol_inference_analyzer.cache_protocol_runtime_classes()

    def _check_explicit_protocol_impls(self, cls: HirClass) -> None:
        """Compatibility entry point: validate explicit protocol implementation on a class."""

        self._protocol_inference_analyzer.check_explicit_protocol_impls(cls)

    @override
    def _check_protocol_return_value(
        self, protocol_type: HirType, expr: HirExpression
    ) -> None:
        """Compatibility entry point: validate a protocol return value."""

        self._protocol_inference_analyzer.check_protocol_return_value(
            protocol_type, expr
        )

    def _class_associated_type_base_bindings(self, cls: HirClass) -> dict[str, HirType]:
        """Compatibility entry point: return base class associated type bindings for a class."""

        return self._protocol_inference_analyzer.class_associated_type_base_bindings(
            cls
        )

    def _class_associated_type_decls(
        self, cls: HirClass
    ) -> list[HirAssociatedTypeDecl]:
        """Compatibility entry point: return associated type declarations for a class."""

        return self._protocol_inference_analyzer.class_associated_type_decls(cls)

    def _class_associated_type_defaults(self, cls: HirClass) -> dict[str, HirType]:
        """Compatibility entry point: return default values for class associated types."""

        return self._protocol_inference_analyzer.class_associated_type_defaults(cls)

    @override
    def _class_concrete_method_for_requirement(
        self, cls: HirClass, requirement: HirFunction
    ) -> HirFunction | None:
        """Compatibility entry point: return the concrete class method for a requirement."""

        return self._protocol_inference_analyzer.class_concrete_method_for_requirement(
            cls, requirement
        )

    @override
    def _class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """Compatibility entry point: return class interface hard requirements."""

        return (
            self._protocol_inference_analyzer.class_hard_requirement_methods_for_type(
                interface_type
            )
        )

    def _class_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """Compatibility entry point: return the class interface method surface."""

        return self._protocol_inference_analyzer.class_interface_methods_for_type(
            interface_type
        )

    def _class_interface_runtime_bindings(
        self, interface_type: HirType
    ) -> dict[str, HirType]:
        """Compatibility entry point: return class interface runtime bindings."""

        return self._protocol_inference_analyzer.class_interface_runtime_bindings(
            interface_type
        )

    @override
    def _class_interface_type_name(self, typ: HirType | None) -> str | None:
        """Compatibility entry point: return the class interface type name."""

        return self._protocol_inference_analyzer.class_interface_type_name(typ)

    def _class_missing_associated_type_bindings_for_interface(
        self, interface_type: HirType, actual_cls: HirClass
    ) -> list[str]:
        """Compatibility entry point: return missing associated type bindings for a class interface."""

        analyzer = self._protocol_inference_analyzer
        return analyzer.class_missing_associated_type_bindings_for_interface(
            interface_type, actual_cls
        )

    def _class_missing_interface_methods_for_type(
        self, interface_type: HirType, actual_cls: HirClass
    ) -> list[HirFunction]:
        """Compatibility entry point: return missing methods for a class interface."""

        return (
            self._protocol_inference_analyzer.class_missing_interface_methods_for_type(
                interface_type, actual_cls
            )
        )

    def _class_requirement_key(self, method: HirFunction) -> tuple[object, ...]:
        """Compatibility entry point: return the class requirement key."""

        return self._protocol_inference_analyzer.class_requirement_key(method)

    def _class_runtime_interface_method(
        self,
        method: HirFunction,
        bindings: dict[str, HirType],
        interface_key: str,
        owner_base_name: str,
    ) -> HirFunction:
        """Compatibility entry point: materialize class runtime interface methods."""

        return self._protocol_inference_analyzer.class_runtime_interface_method(
            method, bindings, interface_key, owner_base_name
        )

    @override
    def _class_satisfies_class_interface(
        self, actual_type: HirType, interface_type: HirType
    ) -> bool | None:
        """Compatibility entry point: check whether a class satisfies a class interface."""

        return self._protocol_inference_analyzer.class_satisfies_class_interface(
            actual_type, interface_type
        )

    @override
    def _class_satisfies_protocol(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        """Compatibility entry point: check whether a class structurally satisfies a protocol."""

        return self._protocol_inference_analyzer.class_satisfies_protocol(
            cls_type, protocol_type
        )

    def _class_satisfies_protocol_runtime(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        """Compatibility entry point: check whether a class satisfies a runtime protocol."""

        return self._protocol_inference_analyzer.class_satisfies_protocol_runtime(
            cls_type, protocol_type
        )

    @override
    def _coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """Compatibility entry point: convert a protocol value."""

        return self._protocol_inference_analyzer.coerce_protocol_value(
            expected_type, expr
        )

    @override
    def _ensure_class_interface_can_be_runtime_vref(
        self, interface_type: HirType
    ) -> None:
        """Compatibility entry point: validate that a class interface can be used for a runtime vref."""

        self._protocol_inference_analyzer.ensure_class_interface_can_be_runtime_vref(
            interface_type
        )

    def _ensure_concrete_class(self, cls: HirClass, context: str) -> None:
        """Compatibility entry point: validate that a class is concretely instantiable."""

        self._protocol_inference_analyzer.ensure_concrete_class(cls, context)

    @override
    def _ensure_protocol_can_be_runtime_vref(self, protocol_type: HirType) -> None:
        """Compatibility entry point: validate that a protocol can be used for a runtime vref."""

        self._protocol_inference_analyzer.ensure_protocol_can_be_runtime_vref(
            protocol_type
        )

    def _infer_protocol(self, protocol: HirProtocol) -> None:
        """Compatibility entry point: infer a protocol declaration."""

        self._protocol_inference_analyzer.infer_protocol(protocol)

    @override
    def _is_class_interface_type(self, typ: HirType | None) -> bool:
        """Compatibility entry point: check whether a type is a class interface type."""

        return self._protocol_inference_analyzer.is_class_interface_type(typ)

    @override
    def _is_protocol_type(self, typ: HirType) -> bool:
        """Compatibility entry point: check whether a type is a protocol type."""

        return self._protocol_inference_analyzer.is_protocol_type(typ)

    def _iterator_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """Compatibility entry point: return the iterator protocol method pair."""

        return self._protocol_inference_analyzer.iterator_protocol_methods(typ)

    def _iterator_protocol_for_dispatch(
        self, typ: HirType, iter_method: HirFunction, next_method: HirFunction
    ) -> tuple[HirFunction, HirFunction | None]:
        """Compatibility entry point: return effective (iter_fn, next_opt_fn) for loops."""

        return self._protocol_inference_analyzer.iterator_protocol_for_dispatch(
            typ, iter_method, next_method
        )

    @override
    def _normalize_class_interface_target_type(self, typ: HirType) -> HirType:
        """Compatibility entry point: normalize a class interface target type."""

        return self._protocol_inference_analyzer.normalize_class_interface_target_type(
            typ
        )

    def _protocol_interface_methods(self, protocol_type: HirType) -> list[HirFunction]:
        """Compatibility entry point: return protocol interface methods."""

        return self._protocol_inference_analyzer.protocol_interface_methods(
            protocol_type
        )

    def _protocol_runtime_key(self, protocol_type: HirType) -> str:
        """Compatibility entry point: return the protocol runtime key."""

        return self._protocol_inference_analyzer.protocol_runtime_key(protocol_type)

    @override
    def _protocol_storage_type(self, typ: HirType) -> HirType:
        """Compatibility entry point: return the protocol storage type."""

        return self._protocol_inference_analyzer.protocol_storage_type(typ)

    def _record_class_interface_runtime_target(self, interface_type: HirType) -> None:
        """Compatibility entry point: record a class interface runtime target."""

        self._protocol_inference_analyzer.record_class_interface_runtime_target(
            interface_type
        )

    def _resolve_sequence_getitem(
        self, obj_type: HirType, expr: HirSubscript
    ) -> HirFunction | None:
        """Compatibility entry point: resolve the sequence getitem method."""

        effective_type = (
            HirCrefType(inner=obj_type)
            if not isinstance(obj_type, HirCrefType)
            and self._is_readonly_expr(expr.obj)
            else obj_type
        )
        method = self._protocol_inference_analyzer.resolve_sequence_getitem(
            effective_type, expr
        )
        if method is not None:
            owner_type = self._resolve_type(effective_type)
            if isinstance(
                owner_type, (HirRefType, HirCrefType, HirVrefType)
            ) and not isinstance(owner_type, HirPtrType):
                owner_type = self._resolve_type(owner_type.inner)
            cls = (
                self._classes.get(owner_type.name)
                if isinstance(owner_type, HirUnresolvedType)
                else None
            )
            if cls is not None:
                call = HirCall(
                    callee=HirNameRef(name="__getitem__"),
                    args=[expr.index],
                )
                method = (
                    self._call_expression_analyzer.monomorphize_class_method_call(
                        method, call, cls, skip_self=True
                    )
                )
        return method

    @override
    def _resolve_sequence_setitem(
        self, obj_type: HirType, expr: HirSubscript, value: HirExpression
    ) -> HirFunction | None:
        """Compatibility entry point: resolve the sequence setitem method."""

        effective_type = (
            HirCrefType(inner=obj_type)
            if not isinstance(obj_type, HirCrefType)
            and self._is_readonly_expr(expr.obj)
            else obj_type
        )
        return self._protocol_inference_analyzer.resolve_sequence_setitem(
            effective_type, expr, value
        )

    def _sequence_item_type(self, return_type: HirType | None) -> HirType:
        """Compatibility entry point: return the sequence protocol element type."""

        return self._protocol_inference_analyzer.sequence_item_type(return_type)

    def _sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """Compatibility entry point: return the sequence protocol method pair."""

        return self._protocol_inference_analyzer.sequence_protocol_methods(typ)

    # Call-expression host contract.  The analyzer owns the call-family
    # recursion; only named cross-feature services pass through the root.
    @property
    def call_expression_module(self) -> HirModule | None:
        """Return the current module used by call-expression handling."""

        return self._module_session.module

    @call_expression_module.setter
    def call_expression_module(self, value: HirModule | None) -> None:
        """Replace the current module used by call-expression handling."""

        self._module_session.module = value

    @property
    def call_expression_classes(self) -> dict[str, HirClass]:
        """Return the class index used by call-expression handling."""

        return self._module_session.classes

    @call_expression_classes.setter
    def call_expression_classes(self, value: dict[str, HirClass]) -> None:
        """Replace the class index used by call-expression handling."""

        self._module_session.classes = value

    @property
    def call_expression_class_aliases(self) -> dict[str, HirClass]:
        """Return the class alias index used by call-expression handling."""

        return self._module_session.class_aliases

    @call_expression_class_aliases.setter
    def call_expression_class_aliases(self, value: dict[str, HirClass]) -> None:
        """Replace the class alias index used by call-expression handling."""

        self._module_session.class_aliases = value

    @property
    def call_expression_type_aliases(self) -> dict[str, HirType]:
        """Return the type alias index used by call-expression handling."""

        return self._module_session.type_aliases

    @call_expression_type_aliases.setter
    def call_expression_type_aliases(self, value: dict[str, HirType]) -> None:
        """Replace the type alias index used by call-expression handling."""

        self._module_session.type_aliases = value

    @property
    def call_expression_protocols(self) -> dict[str, HirProtocol]:
        """Return the protocol index used by call-expression handling."""

        return self._module_session.protocols

    @call_expression_protocols.setter
    def call_expression_protocols(self, value: dict[str, HirProtocol]) -> None:
        """Replace the protocol index used by call-expression handling."""

        self._module_session.protocols = value

    @property
    def call_expression_resolving_type_aliases(self) -> set[str]:
        """Return the type alias currently being resolved for call-expression handling."""

        return self._module_session.resolving_type_aliases

    @call_expression_resolving_type_aliases.setter
    def call_expression_resolving_type_aliases(self, value: set[str]) -> None:
        """Replace the type alias currently being resolved for call-expression handling."""

        self._module_session.resolving_type_aliases = value

    @property
    def call_expression_module_assigned(self) -> set[str]:
        """Return the module-level definite assignment set used by call-expression handling."""

        return self._module_session.module_assigned

    @call_expression_module_assigned.setter
    def call_expression_module_assigned(self, value: set[str]) -> None:
        """Replace the module-level definite assignment set used by call-expression handling."""

        self._module_session.module_assigned = value

    @property
    def call_expression_grounding(self) -> GroundingSpace:
        """Return the grounding space used by call-expression handling."""

        return self._module_session.grounding

    @call_expression_grounding.setter
    def call_expression_grounding(self, value: GroundingSpace) -> None:
        """Replace the grounding space used by call-expression handling."""

        self._module_session.grounding = value

    def call_expression_type_error_cls(self) -> type[Exception]:
        """Return the type error class used by call-expression."""

        return self._type_error_cls

    def call_expression_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check type assignability for call-expression."""

        self._check_assignable(declared, inferred)

    def call_expression_replace_class_bindings(
        self, classes: dict[str, HirClass]
    ) -> dict[str, HirClass]:
        """Temporarily replace class bindings for call-expression."""

        return self._replace_class_bindings(classes)

    def call_expression_infer_expr(self, expr: HirExpression) -> None:
        """Infer subexpressions for call-expression."""

        self._infer_expr(expr)

    def call_expression_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve types for call-expression."""

        return self._resolve_type(typ)

    @property
    def call_expression_allow_builtin_exception_constructor_call(self) -> bool:
        """Provide the allow builtin exception constructor call capability for call-expression collaborators."""
        return self._state.allow_builtin_exception_constructor_call

    @call_expression_allow_builtin_exception_constructor_call.setter
    def call_expression_allow_builtin_exception_constructor_call(
        self, value: bool
    ) -> None:
        """Provide the allow builtin exception constructor call capability for call-expression collaborators."""
        self._state.allow_builtin_exception_constructor_call = value

    @property
    def call_expression_allow_destructor_exception_constructor_call(self) -> bool:
        """Provide the allow destructor exception constructor call capability for call-expression collaborators."""
        return self._state.allow_destructor_exception_constructor_call

    @call_expression_allow_destructor_exception_constructor_call.setter
    def call_expression_allow_destructor_exception_constructor_call(
        self, value: bool
    ) -> None:
        """Provide the allow destructor exception constructor call capability for call-expression collaborators."""
        self._state.allow_destructor_exception_constructor_call = value

    @property
    def call_expression_assigned(self) -> set[str]:
        """Provide the assigned capability for call-expression collaborators."""
        return self._state.assigned

    @call_expression_assigned.setter
    def call_expression_assigned(self, value: set[str]) -> None:
        """Provide the assigned capability for call-expression collaborators."""
        self._state.assigned = value

    @property
    def call_expression_current_generic_params(self) -> list[HirGenericParam]:
        """Provide the current generic params capability for call-expression collaborators."""
        return self._state.current_generic_params

    @call_expression_current_generic_params.setter
    def call_expression_current_generic_params(
        self, value: list[HirGenericParam]
    ) -> None:
        """Provide the current generic params capability for call-expression collaborators."""
        self._state.current_generic_params = value

    @property
    def call_expression_destructor_local_constructor_receivers(self) -> set[str]:
        """Provide the destructor local constructor receivers capability for call-expression collaborators."""
        return self._state.destructor_local_constructor_receivers

    @call_expression_destructor_local_constructor_receivers.setter
    def call_expression_destructor_local_constructor_receivers(
        self, value: set[str]
    ) -> None:
        """Provide the destructor local constructor receivers capability for call-expression collaborators."""
        self._state.destructor_local_constructor_receivers = value

    @property
    def call_expression_destructor_self_ref_receivers(self) -> set[str]:
        """Provide the destructor self ref receivers capability for call-expression collaborators."""
        return self._state.destructor_self_ref_receivers

    @call_expression_destructor_self_ref_receivers.setter
    def call_expression_destructor_self_ref_receivers(self, value: set[str]) -> None:
        """Provide the destructor self ref receivers capability for call-expression collaborators."""
        self._state.destructor_self_ref_receivers = value

    @property
    def call_expression_generic_class_instances(
        self,
    ) -> dict[GenericClassInstanceKey, HirClass]:
        """Provide the generic class instances capability for call-expression collaborators."""
        return self._state.generic_class_instances

    @call_expression_generic_class_instances.setter
    def call_expression_generic_class_instances(
        self, value: dict[GenericClassInstanceKey, HirClass]
    ) -> None:
        """Provide the generic class instances capability for call-expression collaborators."""
        self._state.generic_class_instances = value

    @property
    def call_expression_mono_instances(self) -> list[HirFunction]:
        """Provide the mono instances capability for call-expression collaborators."""
        return self._state.mono_instances

    @call_expression_mono_instances.setter
    def call_expression_mono_instances(self, value: list[HirFunction]) -> None:
        """Provide the mono instances capability for call-expression collaborators."""
        self._state.mono_instances = value

    @property
    def call_expression_unpack_temp_counter(self) -> int:
        """Provide the unpack temp counter capability for call-expression collaborators."""
        return self._state.unpack_temp_counter

    @call_expression_unpack_temp_counter.setter
    def call_expression_unpack_temp_counter(self, value: int) -> None:
        """Provide the unpack temp counter capability for call-expression collaborators."""
        self._state.unpack_temp_counter = value

    def call_expression_next_unpack_temp_counter(self) -> int:
        """Provide the next unpack temp counter capability for call-expression collaborators."""
        return self._next_unpack_temp_counter()

    def call_expression_callable_runtime_param_type(
        self, param_type: HirType
    ) -> HirType:
        """Provide the callable runtime param type capability for call-expression collaborators."""
        return self._callable_runtime_param_type(param_type)

    def call_expression_callable_params(
        self, func: HirFunction, *, param_offset: int = 0
    ) -> list[HirParam]:
        """Provide the callable params capability for call-expression collaborators."""
        return self._callable_params(func, param_offset=param_offset)

    def call_expression_check_call_kwargs(
        self, func: HirFunction, call: HirCall
    ) -> None:
        """Provide the check call kwargs capability for call-expression collaborators."""
        self._check_call_kwargs(func, call)

    def call_expression_check_explicit_numeric_conversion_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Provide the check explicit numeric conversion assignable capability for call-expression collaborators."""
        self._check_explicit_numeric_conversion_assignable(declared, inferred)

    def call_expression_class_concrete_method_for_requirement(
        self, cls: HirClass, requirement: HirFunction
    ) -> HirFunction | None:
        """Provide the class concrete method for requirement capability for call-expression collaborators."""
        return self._class_concrete_method_for_requirement(cls, requirement)

    def call_expression_class_field_types_for_attr_object(
        self, obj_type: HirType
    ) -> dict[str, HirType]:
        """Provide the class field types for attr object capability for call-expression collaborators."""
        return self._expression_form_analyzer.class_field_types_for_attr_object(
            cast(HirUnresolvedType, obj_type)
        )

    def call_expression_class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """Provide the class hard requirement methods for type capability for call-expression collaborators."""
        return self._class_hard_requirement_methods_for_type(interface_type)

    def call_expression_class_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """Provide the class interface methods for type capability for call-expression collaborators."""
        return self._class_interface_methods_for_type(interface_type)

    def call_expression_class_interface_runtime_bindings(
        self, interface_type: HirType
    ) -> dict[str, HirType]:
        """Provide the class interface runtime bindings capability for call-expression collaborators."""
        return self._class_interface_runtime_bindings(interface_type)

    def call_expression_class_interface_type_name(
        self, typ: HirType | None
    ) -> str | None:
        """Provide the class interface type name capability for call-expression collaborators."""
        return self._class_interface_type_name(typ)

    def call_expression_class_requirement_key(
        self, method: HirFunction
    ) -> tuple[object, ...]:
        """Provide the class requirement key capability for call-expression collaborators."""
        return self._class_requirement_key(method)

    def call_expression_class_runtime_interface_method(
        self,
        method: HirFunction,
        bindings: dict[str, HirType],
        interface_key: str,
        owner_base_name: str,
    ) -> HirFunction:
        """Provide the class runtime interface method capability for call-expression collaborators."""
        return self._class_runtime_interface_method(
            method, bindings, interface_key, owner_base_name
        )

    def call_expression_coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Provide the coerce argument expr capability for call-expression collaborators."""
        return self._coerce_argument_expr(expr, expected_type)

    def call_expression_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """Provide the coerce protocol value capability for call-expression collaborators."""
        return self._coerce_protocol_value(expected_type, expr)

    def call_expression_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """Provide the coerce cref rvalue capability for call-expression collaborators."""
        return self._coerce_cref_rvalue(expr, expected_type)

    def call_expression_complete_and_coerce_call_args(
        self,
        call: HirCall,
        func: HirFunction,
        *,
        skip_self: bool = False,
        closed_interface: bool = False,
    ) -> None:
        """Provide the complete and coerce call args capability for call-expression collaborators."""
        self._complete_and_coerce_call_args(
            call, func, skip_self=skip_self, closed_interface=closed_interface
        )

    def call_expression_current_function_is_destructor(self) -> bool:
        """Provide current function is destructor capability for the call-expression collaborator."""
        return self._current_function_is_destructor()

    def call_expression_check_function_value_runtime_escape(
        self, declared: HirType, value: HirExpression, *, context: str = "assignment"
    ) -> None:
        """Provide check function value runtime escape capability for the call-expression collaborator."""
        self._check_function_value_runtime_escape(declared, value, context=context)

    def call_expression_check_hashable_runtime_type(
        self, typ: HirType, role: str
    ) -> None:
        """Provide hashable runtime type check capability for the call-expression collaborator."""
        self._type_check_analyzer.check_hashable_runtime_type(typ, role)

    def call_expression_ensure_concrete_class(
        self, cls: HirClass, context: str
    ) -> None:
        """Provide ensure concrete class capability for the call-expression collaborator."""
        self._ensure_concrete_class(cls, context)

    def call_expression_function_effective_return_type(
        self, func: HirFunction
    ) -> HirType | None:
        """Provide function effective return type capability for the call-expression collaborator."""
        return self._function_effective_return_type(func)

    def call_expression_function_has_class_constraint_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Provide function has class constraint params capability for the call-expression collaborator."""
        return self._function_has_class_constraint_params(func, skip_self=skip_self)

    def call_expression_function_has_duck_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Provide function has duck params capability for the call-expression collaborator."""
        return self._function_has_duck_params(func, skip_self=skip_self)

    def call_expression_function_has_kwargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Provide function has kwargs capability for the call-expression collaborator."""
        return self._function_has_kwargs(func, skip_self=skip_self)

    def call_expression_function_has_union_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Provide function has union params capability for the call-expression collaborator."""
        return self._function_has_union_params(func, skip_self=skip_self)

    def call_expression_function_has_varargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Provide function has varargs capability for the call-expression collaborator."""
        return self._function_has_varargs(func, skip_self=skip_self)

    def call_expression_infer_attr_expr(self, expr: HirExpression) -> None:
        """Provide infer attr expr capability for the call-expression collaborator."""
        self._infer_attr_expr(expr)

    def call_expression_infer_builtin_attr_call(self, expr: HirCall) -> bool:
        """Provide infer builtin attr call capability for the call-expression collaborator."""
        return self._infer_builtin_attr_call(expr)

    def call_expression_infer_builtin_name_call(self, expr: HirCall) -> bool:
        """Provide infer builtin name call capability for the call-expression collaborator."""
        return self._infer_builtin_name_call(expr)

    def call_expression_infer_class(self, cls: HirClass) -> None:
        """Provide infer class capability for the call-expression collaborator."""
        self._infer_class(cls)

    def call_expression_infer_function(self, func: HirFunction) -> None:
        """Provide infer function capability for the call-expression collaborator."""
        self._infer_function(func)

    def call_expression_infer_function_with_owner_class(
        self, func: HirFunction, owner_class: HirClass | None = None
    ) -> None:
        """Provide infer function with owner class capability for the call-expression collaborator."""
        self._infer_function_with_owner_class(func, owner_class)

    def call_expression_infer_generic_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> dict[str, HirType] | None:
        """Provide infer generic args capability for the call-expression collaborator."""
        return self._infer_generic_args(func, args, kwargs, skip_self=skip_self)

    def call_expression_is_class_interface_type(self, typ: HirType | None) -> bool:
        """Provide is class interface type capability for the call-expression collaborator."""
        return self._is_class_interface_type(typ)

    def call_expression_is_exception_class(self, cls: HirClass) -> bool:
        """Provide is exception class capability for the call-expression collaborator."""
        return self._is_exception_class(cls)

    def call_expression_is_protocol_type(self, typ: HirType) -> bool:
        """Provide is protocol type capability for the call-expression collaborator."""
        return self._is_protocol_type(typ)

    def call_expression_is_readonly_expr(self, expr: HirExpression) -> bool:
        """Provide is readonly expr capability for the call-expression collaborator."""
        return self._is_readonly_expr(expr)

    def call_expression_monomorphize(
        self, func: HirFunction, type_args: Mapping[str, HirType]
    ) -> HirFunction | None:
        """Provide monomorphize capability for the call-expression collaborator."""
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
        """Provide monomorphize class constraint params capability for the call-expression collaborator."""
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
        """Provide monomorphize duck params capability for the call-expression collaborator."""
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
        """Provide monomorphize kwargs capability for the call-expression collaborator."""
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
        """Provide monomorphize union params capability for the call-expression collaborator."""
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
        """Provide monomorphize varargs capability for the call-expression collaborator."""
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
        """Provide box variant expr capability for the call-expression collaborator."""
        return self._box_variant_expr(target_type, value)

    def call_expression_coerce_selected_ref_like_variant_member(
        self, expr: HirVariantConsExpr
    ) -> None:
        """Provide coerce selected ref like variant member capability for the call-expression collaborator."""
        self._coerce_selected_ref_like_variant_member(expr)

    def call_expression_protocol_interface_methods(
        self, protocol_type: HirType
    ) -> list[HirFunction]:
        """Provide protocol interface methods capability for the call-expression collaborator."""
        return self._protocol_interface_methods(protocol_type)

    def call_expression_protocol_runtime_key(self, protocol_type: HirType) -> str:
        """Provide protocol runtime key capability for the call-expression collaborator."""
        return self._protocol_runtime_key(protocol_type)

    def call_expression_resolve_constructor(
        self, cls: HirClass, class_name: str, expr: HirCall | HirNewExpr
    ) -> HirFunction | None:
        """Provide resolve constructor capability for the call-expression collaborator."""
        return self._resolve_constructor(cls, class_name, expr)

    def call_expression_resolve_function_call(
        self, expr: HirCall
    ) -> HirFunction | None:
        """Provide resolve function call capability for the call-expression collaborator."""
        return self._resolve_function_call(expr)

    def call_expression_resolve_module_attr_call(self, expr: HirCall) -> bool:
        """Provide resolve module attr call capability for the call-expression collaborator."""
        return self._resolve_module_attr_call(expr)

    def call_expression_resolve_variant_method_call(
        self, expr: HirCall, obj_type: HirType | None
    ) -> list[tuple[int, HirType, HirFunction]] | None:
        """Provide resolve variant method call capability for the call-expression collaborator."""
        return self._resolve_variant_method_call(expr, obj_type)

    def call_expression_select_variant_member(
        self, variant_type: HirType, value_type: HirType
    ) -> int | None:
        """Provide select variant member capability for the call-expression collaborator."""
        return self._select_variant_member(variant_type, value_type)

    def call_expression_substitute_type_args(
        self, typ: HirType, type_args: Mapping[str, HirType]
    ) -> HirType:
        """Provide substitute type args capability for the call-expression collaborator."""
        return self._substitute_type_args(typ, type_args)

    def call_expression_substitute_type_object_exprs[
        NodeT: (HirExpression, HirStatement)
    ](self, node: NodeT, type_args: Mapping[str, HirType]) -> NodeT:
        """Provide substitute type object exprs capability for the call-expression collaborator."""
        return self._substitute_type_object_exprs(node, type_args)

    def _infer_call_expr(self, expr: HirCall) -> None:
        """Compatibility entry point: delegate to the call-expression analyzer."""

        self._call_expression_analyzer.infer_call_expr(expr)

    def _destructor_bound_names_in_match_case(self, case: HirMatchCase) -> set[str]:
        """Compatibility entry point: collect destructor match case binding names."""

        return self._call_expression_analyzer.destructor_bound_names_in_match_case(case)

    def _complete_generic_class_type_args(
        self, target: HirClass, type_args: list[HirType]
    ) -> list[HirType]:
        """Compatibility entry point: fill in default type arguments for a generic class."""

        return self._call_expression_analyzer.complete_generic_class_type_args(
            target, type_args
        )

    def _generic_class_instance_for_type(
        self,
        typ: HirGenericClassType,
        target: HirClass | None = None,
    ) -> HirClass:
        """Compatibility entry point: return a concrete instance of a generic class."""

        return self._call_expression_analyzer.generic_class_instance_for_type(
            typ, target
        )

    def _destructor_class_has_cleanup_risk(
        self, cls: HirClass, visiting: set[int]
    ) -> bool:
        """Compatibility entry point: determine whether a class has cleanup risk."""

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
        """Compatibility entry point: determine whether a destructor or constructor call is statically unwind-free."""

        return self._call_expression_analyzer.destructor_constructor_call_is_static_no_unwind(
            target,
            ctor,
            require_current_destructor=require_current_destructor,
        )

    def _destructor_constructor_expr_class(self, expr: HirCall) -> HirClass | None:
        """Compatibility entry point: return the class of a destructor or constructor expression."""

        return self._call_expression_analyzer.destructor_constructor_expr_class(expr)

    def _destructor_expr_is_safe_local_constructor_field_receiver(
        self,
        expr: HirExpression | None,
        local_receivers: set[str],
    ) -> bool:
        """Compatibility entry point: check for a safe local-construction field receiver."""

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
        """Compatibility entry point: validate destructor call boundaries."""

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
        """Compatibility entry point: convert closed-interface arguments."""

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
        """Compatibility entry point: select a runtime keyword-unpack overload."""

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
        """Compatibility entry point: expand runtime keyword-star parameters for a function."""

        self._call_expression_analyzer.expand_runtime_kw_star_call_args_for_function(
            expr, target, skip_self=skip_self
        )

    def _infer_generic_class_cons_expr(self, expr: HirGenericClassConsExpr) -> None:
        """Compatibility entry point: infer a generic class construction expression."""

        self._call_expression_analyzer.infer_generic_class_cons_expr(expr)

    def _infer_generic_class_type_object_expr(
        self, expr: HirGenericClassTypeObjectExpr
    ) -> None:
        """Compatibility entry point: infer a generic class type-object expression."""

        self._call_expression_analyzer.infer_generic_class_type_object_expr(expr)

    def _expand_kw_star_call_args(
        self, expr: HirCall | HirGenericClassConsExpr
    ) -> None:
        """Compatibility entry point: expand static keyword-star parameters."""

        self._call_expression_analyzer.expand_kw_star_call_args(expr)

    def _single_constructor_candidate(self, target: HirClass) -> HirFunction | None:
        """Compatibility entry point: return the unique constructor candidate."""

        return self._call_expression_analyzer.single_constructor_candidate(target)

    def _check_interface_call_args_closed_abi(
        self,
        call: HirCall,
        func: HirFunction,
        *,
        skip_self: bool = False,
    ) -> None:
        """Compatibility entry point: validate the closed ABI for interface call arguments."""

        self._call_expression_analyzer.check_interface_call_args_closed_abi(
            call, func, skip_self=skip_self
        )

    @override
    def _interface_callable_label(self, func: HirFunction | None) -> str:
        """Compatibility entry point: return the diagnostic label for an interface callable."""

        return self._call_expression_analyzer.interface_callable_label(func)

    @override
    def _box_closed_interface_variant_expr(
        self, expected: HirVariantType, arg: HirExpression
    ) -> HirExpression:
        """Compatibility entry point: box variant arguments for a closed interface."""

        return self._call_expression_analyzer.box_closed_interface_variant_expr(
            expected, arg
        )

    @override
    def _closed_interface_value_mismatch(
        self, expected: HirType, actual: HirType
    ) -> str | None:
        """Compatibility entry point: return the diagnostic for a closed-interface value mismatch."""

        return self._call_expression_analyzer.closed_interface_value_mismatch(
            expected, actual
        )

    @override
    def _class_static_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """Compatibility entry point: return the static method set of a class interface."""

        return self._call_expression_analyzer.class_static_interface_methods_for_type(
            interface_type
        )

    # Flow-inference host contract.  Branch, loop and try state transitions
    # stay inside the analyzer; the root only exposes named collaborators and
    # compatibility entry points used by statement/match/function analyzers.
    @property
    def flow_inference_assigned(self) -> set[str]:
        """Return the definite-assignment set for flow inference."""

        return self._state.assigned

    @flow_inference_assigned.setter
    def flow_inference_assigned(self, value: set[str]) -> None:
        """Replace the definite-assignment set for flow inference."""

        self._state.assigned = value

    @property
    def flow_inference_classes(self) -> dict[str, HirClass]:
        """Return the class index for flow inference."""

        return self._module_session.classes

    @flow_inference_classes.setter
    def flow_inference_classes(self, value: dict[str, HirClass]) -> None:
        """Replace the class index for flow inference."""

        self._module_session.classes = value

    @property
    def flow_inference_deleted_refs(self) -> set[str]:
        """Return the deleted-ref set for flow inference."""

        return self._state.deleted_refs

    @flow_inference_deleted_refs.setter
    def flow_inference_deleted_refs(self, value: set[str]) -> None:
        """Replace the deleted-ref set for flow inference."""

        self._state.deleted_refs = value

    @property
    def flow_inference_local_constructor_receivers(self) -> set[str]:
        """Return the local-constructor destructor receiver for flow inference."""

        return self._state.destructor_local_constructor_receivers

    @flow_inference_local_constructor_receivers.setter
    def flow_inference_local_constructor_receivers(self, value: set[str]) -> None:
        """Replace the local-constructor destructor receiver for flow inference."""

        self._state.destructor_local_constructor_receivers = value

    @property
    def flow_inference_self_ref_receivers(self) -> set[str]:
        """Return the self-ref destructor receiver for flow inference."""

        return self._state.destructor_self_ref_receivers

    @flow_inference_self_ref_receivers.setter
    def flow_inference_self_ref_receivers(self, value: set[str]) -> None:
        """Replace the self-ref destructor receiver for flow inference."""

        self._state.destructor_self_ref_receivers = value

    @property
    def flow_inference_except_depth(self) -> int:
        """Return the current except nesting depth."""

        return self._state.except_depth

    @flow_inference_except_depth.setter
    def flow_inference_except_depth(self, value: int) -> None:
        """Update the current except nesting depth."""

        self._state.except_depth = value

    @property
    def flow_inference_match_narrowing_stack(self) -> list[dict[str, HirType]]:
        """Return the narrowing stack for flow inference."""

        return self._state.match_narrowing_stack

    @flow_inference_match_narrowing_stack.setter
    def flow_inference_match_narrowing_stack(
        self, value: list[dict[str, HirType]]
    ) -> None:
        """Replace the narrowing stack for flow inference."""

        self._state.match_narrowing_stack = value

    def flow_inference_type_error_cls(self) -> type[Exception]:
        """Return the type-error class used by flow inference."""

        return self._type_error_cls

    def flow_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check assignment compatibility for flow inference."""

        self._type_check_analyzer.check_assignable(declared, inferred)

    def flow_inference_binop_type(self, expr: HirBinOp) -> HirType:
        """Infer the binary expression type for flow inference."""

        return self._expression_inference_analyzer.binop_type(expr)

    def flow_inference_destructor_bound_names_in_match_case(
        self, case: HirMatchCase
    ) -> set[str]:
        """Return the binding names in a match case tracked by destructor analysis."""

        return self._match_flow_inference_analyzer.destructor_bound_names_in_match_case(
            case
        )

    def flow_inference_class_interface_target_has_surface(
        self, interface_type: HirType
    ) -> bool:
        """Determine whether a class interface has a static method surface."""

        return self._protocol_inference_analyzer.class_interface_target_has_surface(
            interface_type
        )

    def flow_inference_class_satisfies_class_interface(
        self, actual_type: HirType, interface_type: HirType
    ) -> bool | None:
        """Determine whether a class satisfies a class interface."""

        return self._class_satisfies_class_interface(actual_type, interface_type)

    def flow_inference_class_satisfies_protocol(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        """Determine whether a class satisfies a protocol."""

        return self._class_satisfies_protocol(cls_type, protocol_type)

    def flow_inference_infer_expr(self, expr: HirExpression) -> None:
        """Infer an expression for flow inference."""

        self._expression_inference_analyzer.infer_expr(expr)

    def flow_inference_infer_for_stmt(self, stmt: HirFor) -> None:
        """Infer a for body for flow inference."""

        self._loop_inference_analyzer.infer_for_stmt(stmt)

    def flow_inference_infer_stmt(self, stmt: HirStatement) -> None:
        """Infer a statement for flow inference."""

        self._statement_inference_analyzer.infer_stmt(stmt)

    def flow_inference_is_class_interface_type(self, typ: HirType | None) -> bool:
        """Check whether a type is a class interface."""

        return self._is_class_interface_type(typ)

    def flow_inference_is_exception_class_name(self, name: str) -> bool:
        """Check whether a name is an exception class."""

        return self._semantic_session.exception_analyzer.is_exception_class_name(name)

    def flow_inference_is_none_type(self, typ: HirType) -> bool:
        """Check whether a type is None."""

        return self._is_none_type(typ)

    def flow_inference_is_protocol_type(self, typ: HirType) -> bool:
        """Check whether a type is a protocol."""

        return self._is_protocol_type(typ)

    def flow_inference_is_subclass(self, cls_name: str, base_name: str) -> bool:
        """Check whether a class is a subclass of the specified base class."""

        return self._is_subclass(cls_name, base_name)

    def flow_inference_mark_match_pattern_bindings_assigned(
        self, case: HirMatchCase
    ) -> None:
        """Register definite-assignment facts for match pattern bindings."""

        self._match_flow_inference_analyzer.mark_match_pattern_bindings_assigned(case)

    def flow_inference_match_can_fallthrough(self, stmt: HirMatch) -> bool:
        """Check whether a match statement can fall through."""

        return self._match_flow_inference_analyzer.match_can_fallthrough(stmt)

    def flow_inference_match_case_is_statically_unreachable(
        self, stmt: HirMatch, *, case: HirMatchCase
    ) -> bool:
        """Check whether a match case is statically unreachable."""

        return self._match_flow_inference_analyzer.match_case_is_statically_unreachable(
            stmt, case
        )

    def flow_inference_match_case_narrowed_type(
        self, stmt: HirMatch, *, case: HirMatchCase
    ) -> HirType | None:
        """Return the narrowed type for a match case."""

        return self._match_flow_inference_analyzer.match_case_narrowed_type(stmt, case)

    def flow_inference_match_narrowed_expr_type(
        self, expr: HirExpression
    ) -> HirType | None:
        """Return the match narrowing type for an expression."""

        return self._expression_form_analyzer.match_narrowed_expr_type(expr)

    def flow_inference_push_match_case_narrowing(
        self, stmt: HirMatch, case: HirMatchCase
    ) -> None:
        """Push match case narrowing."""

        self._match_flow_inference_analyzer.push_match_case_narrowing(stmt, case)

    def flow_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve a type for flow inference."""

        return self._type_check_analyzer.resolve_type(typ)

    def _flow_snapshot(self) -> FlowState:
        """Compatibility entry point: save the current flow state."""

        return self._flow_inference_analyzer.flow_snapshot()

    def _flow_restore(self, snapshot: FlowState) -> None:
        """Compatibility entry point: restore flow state."""

        self._flow_inference_analyzer.flow_restore(snapshot)

    def _flow_intersection(self, snapshots: Sequence[FlowState]) -> FlowState:
        """Compatibility entry point: merge flow states."""

        return self._flow_inference_analyzer.flow_intersection(snapshots)

    def _infer_flow_body(self, body: list[HirStatement]) -> FlowState:
        """Compatibility entry point: infer a flow body."""

        return self._flow_inference_analyzer.infer_flow_body(body)

    @override
    def _infer_for_stmt_flow(self, stmt: HirFor) -> None:
        """Compatibility entry point: infer for control flow."""

        self._flow_inference_analyzer.infer_for_stmt_flow(stmt)

    @override
    def _infer_if_stmt(self, stmt: HirIf) -> None:
        """Compatibility entry point: infer if control flow."""

        self._flow_inference_analyzer.infer_if_stmt(stmt)

    @override
    def _infer_try_stmt(self, stmt: HirTry) -> None:
        """Compatibility entry point: infer try control flow."""

        self._flow_inference_analyzer.infer_try_stmt(stmt)

    @override
    def _infer_while_stmt(self, stmt: HirWhile) -> None:
        """Compatibility entry point: infer while control flow."""

        self._flow_inference_analyzer.infer_while_stmt(stmt)

    def _block_can_fallthrough(self, body: list[HirStatement]) -> bool:
        """Compatibility entry point: check whether a statement block can fall through."""

        return self._flow_inference_analyzer.block_can_fallthrough(body)

    def _stmt_stops_current_flow(self, stmt: HirStatement) -> bool:
        """Compatibility entry point: check whether a statement terminates the current flow."""

        return self._flow_inference_analyzer.stmt_stops_current_flow(stmt)

    def _infer_predeclared_variant_unions(self, stmt: HirStatement) -> None:
        """Compatibility entry point: resolve a predeclared variant union."""

        self._flow_inference_analyzer.infer_predeclared_variant_unions(stmt)

    def _isinstance_narrowed_type(
        self,
        subject_type: HirType | None,
        target_type: HirType,
        *,
        truthy: bool = True,
    ) -> HirType | None:
        """Compatibility entry point: compute the isinstance narrowing type."""

        return self._flow_inference_analyzer.isinstance_narrowed_type(
            subject_type, target_type, truthy=truthy
        )

    def _check_except_exception_type(self, exc_type: str) -> None:
        """Compatibility entry point: validate an except type."""

        self._flow_inference_analyzer.check_except_exception_type(exc_type)

    def _except_binding_inferred_type(
        self, exc_type: str, except_decl: HirVarDecl
    ) -> HirType:
        """Compatibility entry point: infer an except binding type."""

        return self._flow_inference_analyzer.except_binding_inferred_type(
            exc_type, except_decl
        )

    def _try_can_fallthrough(self, stmt: HirTry) -> bool:
        """Compatibility entry point: check whether a try statement can fall through."""

        return self._flow_inference_analyzer.try_can_fallthrough(stmt)

    # Match-flow host contract.  Pattern matching owns case narrowing and
    # branch-state joins; the root supplies expression/flow services and
    # keeps compatibility wrappers for the statement and flow fragments.
    def match_inference_assigned(self) -> set[str]:
        """Return the definite-assignment set for match inference."""

        return self._state.assigned

    def match_inference_replace_assigned(self, value: set[str]) -> None:
        """Replace the definite-assignment set for match inference."""

        self._state.assigned = value

    def match_inference_destructor_local_receivers(self) -> set[str]:
        """Return the match local-destructuring receiver set."""

        return self._state.destructor_local_constructor_receivers

    def match_inference_replace_destructor_local_receivers(
        self, value: set[str]
    ) -> None:
        """Replace the match local-destructuring receiver set."""

        self._state.destructor_local_constructor_receivers = value

    def match_inference_destructor_self_receivers(self) -> set[str]:
        """Return the match self-ref destructuring receiver set."""

        return self._state.destructor_self_ref_receivers

    def match_inference_replace_destructor_self_receivers(
        self, value: set[str]
    ) -> None:
        """Replace the match self-ref destructuring receiver set."""

        self._state.destructor_self_ref_receivers = value

    def match_inference_narrowing_stack(self) -> list[dict[str, HirType]]:
        """Return the match narrowing stack."""

        return self._state.match_narrowing_stack

    def match_inference_replace_narrowing_stack(
        self, value: list[dict[str, HirType]]
    ) -> None:
        """Replace the match narrowing stack."""

        self._state.match_narrowing_stack = value

    def match_inference_classes(self) -> dict[str, HirClass]:
        """Return the class index used by match patterns."""

        return self._classes

    def match_inference_replace_classes(self, value: dict[str, HirClass]) -> None:
        """Replace the class index used by match patterns."""

        self._module_session.classes = value

    def match_inference_type_error_cls(self) -> type[Exception]:
        """Return the type error class for match inference."""

        return self._type_error_cls

    def match_inference_binop_type(self, expr: HirBinOp) -> HirType:
        """Infer a binary expression for a match guard."""

        return self._binop_type(expr)

    def match_inference_block_can_fallthrough(self, body: list[HirStatement]) -> bool:
        """Determine whether a match branch body can fallthrough."""

        return self._block_can_fallthrough(body)

    def match_inference_destructor_bound_names(self, case: HirMatchCase) -> set[str]:
        """Return destructuring binding names for a match case."""

        return self._destructor_bound_names_in_match_case(case)

    def match_inference_flow_intersection(
        self, snapshots: Sequence[FlowState]
    ) -> FlowState:
        """Merge match branch flow snapshots."""

        return self._flow_intersection(snapshots)

    def match_inference_flow_restore(self, snapshot: FlowState) -> None:
        """Restore a match branch flow snapshot."""

        self._flow_restore(snapshot)

    def match_inference_flow_snapshot(self) -> FlowState:
        """Save a match branch flow snapshot."""

        return self._flow_snapshot()

    def match_inference_infer_expr(self, expr: HirExpression) -> None:
        """Infer an expression for match inference."""

        self._infer_expr(expr)

    def match_inference_infer_flow_body(self, body: list[HirStatement]) -> FlowState:
        """Infer a flow body for match inference."""

        return self._infer_flow_body(body)

    def match_inference_infer_predeclared_variant_unions(self, stmt: HirMatch) -> None:
        """Predeclare a variant union for match inference."""

        self._infer_predeclared_variant_unions(stmt)

    def match_inference_is_subclass(self, cls_name: str, base_name: str) -> bool:
        """Check nominal subclassing for match inference."""

        return self._is_subclass(cls_name, base_name)

    def match_inference_isinstance_narrowed_type(
        self,
        subject_type: HirType | None,
        target_type: HirType,
        *,
        truthy: bool = True,
    ) -> HirType | None:
        """Perform isinstance narrowing for match inference."""

        return self._isinstance_narrowed_type(subject_type, target_type, truthy=truthy)

    def match_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check assignability for match inference."""

        self._type_check_analyzer.check_assignable(declared, inferred)

    def match_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve a type for match inference."""

        return self._type_check_analyzer.resolve_type(typ)

    @override
    def _infer_match_stmt(self, stmt: HirMatch) -> None:
        """Compatibility entrypoint: delegate to the match-flow analyzer."""

        self._match_flow_inference_analyzer.infer_match_stmt(stmt)

    def _class_field_types(self, class_name: str) -> dict[str, HirType]:
        """Compatibility entrypoint: delegate to the match class-pattern field query."""

        return self._match_flow_inference_analyzer.class_field_types(class_name)

    def _match_case_is_statically_unreachable(
        self, stmt: HirMatch, case: HirMatchCase
    ) -> bool:
        """Compatibility entrypoint: delegate to the match case reachability query."""

        return self._match_flow_inference_analyzer.match_case_is_statically_unreachable(
            stmt, case
        )

    def _match_can_fallthrough(self, stmt: HirMatch) -> bool:
        """Compatibility entrypoint: delegate to the match fallthrough query."""

        return self._match_flow_inference_analyzer.match_can_fallthrough(stmt)

    def _push_match_case_narrowing(self, stmt: HirMatch, case: HirMatchCase) -> None:
        """Compatibility entrypoint: delegate to match narrowing stack push."""

        self._match_flow_inference_analyzer.push_match_case_narrowing(stmt, case)

    def _match_case_narrowed_type(
        self, stmt: HirMatch, case: HirMatchCase
    ) -> HirType | None:
        """Compatibility entrypoint: delegate to match case type narrowing."""

        return self._match_flow_inference_analyzer.match_case_narrowed_type(stmt, case)

    def _mark_match_pattern_bindings_assigned(self, case: HirMatchCase) -> None:
        """Compatibility entrypoint: delegate to match pattern binding marking."""

        self._match_flow_inference_analyzer.mark_match_pattern_bindings_assigned(case)

    # Variable-inference host contract.  Variable declarations own storage
    # coercion, alias metadata and destructor-receiver analysis; the root only
    # exposes the state and semantic services explicitly named here.
    def variable_inference_assigned(self) -> set[str]:
        """Return the definite assignment set for variable inference."""

        return self._state.assigned

    def variable_inference_replace_assigned(self, value: set[str]) -> None:
        """Replace the definite assignment set for variable inference."""

        self._state.assigned = value

    def variable_inference_deleted_refs(self) -> set[str]:
        """Return the deleted-ref set for variable inference."""

        return self._state.deleted_refs

    def variable_inference_replace_deleted_refs(self, value: set[str]) -> None:
        """Replace the deleted-ref set for variable inference."""

        self._state.deleted_refs = value

    def variable_inference_destructor_local_receivers(self) -> set[str]:
        """Return the local destructor receiver set for variable inference."""

        return self._state.destructor_local_constructor_receivers

    def variable_inference_replace_destructor_local_receivers(
        self, value: set[str]
    ) -> None:
        """Replace the local destructor receiver set for variable inference."""

        self._state.destructor_local_constructor_receivers = value

    def variable_inference_destructor_self_receivers(self) -> set[str]:
        """Return the self-ref destructor receiver set for variable inference."""

        return self._state.destructor_self_ref_receivers

    def variable_inference_replace_destructor_self_receivers(
        self, value: set[str]
    ) -> None:
        """Replace the self-ref destructor receiver set for variable inference."""

        self._state.destructor_self_ref_receivers = value

    def variable_inference_match_narrowing_stack(
        self,
    ) -> list[dict[str, HirType]]:
        """Return the match narrowing stack for variable inference."""

        return self._state.match_narrowing_stack

    def variable_inference_replace_match_narrowing_stack(
        self, value: list[dict[str, HirType]]
    ) -> None:
        """Replace the match narrowing stack for variable inference."""

        self._state.match_narrowing_stack = value

    def variable_inference_classes(self) -> dict[str, HirClass]:
        """Return the class index for variable inference."""

        return self._classes

    def variable_inference_class_aliases(self) -> dict[str, HirClass]:
        """Return the class alias index for variable inference."""

        return self._class_aliases

    def variable_inference_type_aliases(self) -> dict[str, HirType]:
        """Return the type alias index for variable inference."""

        return self._type_aliases

    def variable_inference_type_error_cls(self) -> type[Exception]:
        """Return the type error class for variable inference."""

        return self._type_error_cls

    def variable_inference_attach_type_alias_metadata(
        self, alias: HirTypeAlias
    ) -> None:
        """Attach type alias metadata for variable inference."""

        self._attach_type_alias_constructor_metadata(alias)

    def variable_inference_bind_cref_argument(
        self, expr: HirExpression, expected_type: HirCrefType
    ) -> HirExpression:
        """Bind a cref parameter for variable inference."""

        return self._bind_cref_argument(expr, expected_type)

    def variable_inference_box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        """Box a variant value for variable inference."""

        return self._box_variant_expr(target_type, value)

    def variable_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check assignability for variable inference."""

        self._type_check_analyzer.check_assignable(declared, inferred)

    def variable_inference_check_numeric_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check explicit numeric conversion for variable inference."""

        self._check_explicit_numeric_conversion_assignable(declared, inferred)

    def variable_inference_check_function_value_escape(
        self,
        declared: HirType,
        value: HirExpression,
        *,
        context: str = "assignment",
    ) -> None:
        """Check callable runtime escape for variable inference."""

        self._check_function_value_runtime_escape(declared, value, context=context)

    def variable_inference_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """Convert a protocol value for variable inference."""

        return self._coerce_protocol_value(expected_type, expr)

    def variable_inference_coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Convert a storage value for variable inference."""

        return self._coerce_storage_value(expr, expected_type)

    def variable_inference_current_function_is_destructor(self) -> bool:
        """Determine whether the current function is a destructor."""

        return self._current_function_is_destructor()

    def variable_inference_destructor_class_has_cleanup_risk(
        self, cls: HirClass, visiting: set[int]
    ) -> bool:
        """Determine whether a destructor class has cleanup risk."""

        return self._destructor_class_has_cleanup_risk(cls, visiting)

    def variable_inference_destructor_constructor_call_is_static_no_unwind(
        self,
        target: HirClass,
        ctor: HirFunction | None,
        *,
        require_current_destructor: bool = True,
    ) -> bool:
        """Determine whether a constructor call is static and does not unwind."""

        return self._destructor_constructor_call_is_static_no_unwind(
            target, ctor, require_current_destructor=require_current_destructor
        )

    def variable_inference_destructor_constructor_expr_class(
        self, expr: HirCall
    ) -> HirClass | None:
        """Return the class of a constructor expression."""

        return self._destructor_constructor_expr_class(expr)

    def variable_inference_destructor_expr_is_safe_local_constructor_field_receiver(
        self, expr: HirExpression | None, local_receivers: set[str]
    ) -> bool:
        """Determine whether a destructor receiver is a safe locally constructed field."""

        return self._destructor_expr_is_safe_local_constructor_field_receiver(
            expr, local_receivers
        )

    def variable_inference_ensure_function_inferred(self, func: HirFunction) -> None:
        """Ensure functions used by variable inference have completed inference."""

        self._ensure_function_inferred(func)

    def variable_inference_infer_expr(self, expr: HirExpression) -> None:
        """Infer an expression for variable inference."""

        self._infer_expr(expr)

    def variable_inference_infer_storage_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Infer a storage expression for variable inference."""

        return self._infer_storage_expr(expr, expected_type)

    def variable_inference_is_protocol_type(self, typ: HirType) -> bool:
        """Determine whether a type is a protocol type for variable inference."""

        return self._is_protocol_type(typ)

    def variable_inference_is_variant_target(self, typ: HirType) -> bool:
        """Determine whether a target is a variant target for variable inference."""

        return self._is_variant_target(typ)

    def variable_inference_protocol_storage_type(self, typ: HirType) -> HirType:
        """Return the protocol storage type for variable inference."""

        return self._protocol_storage_type(typ)

    def variable_inference_resolve_class_assign_initializer(
        self, decl: HirVarDecl
    ) -> None:
        """Resolve a class assignment initializer for variable inference."""

        self._resolve_class_assign_initializer(decl)

    def variable_inference_specialize_function_value(
        self, target: HirFunction, declared: HirType
    ) -> HirFunction:
        """Specialize a callable function value for variable inference."""

        return self._specialize_function_value_for_callable_type(target, declared)

    def variable_inference_storage_type_context(self, typ: HirType) -> HirType:
        """Return the storage context type for variable inference."""

        return self._storage_type_context(typ)

    def variable_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve a type for variable inference."""

        return self._type_check_analyzer.resolve_type(typ)

    @override
    def _infer_var_decl(self, decl: HirVarDecl) -> None:
        """Compatibility entry point: delegate to the variable inference analyzer."""

        self._variable_inference_analyzer.infer_var_decl(decl)

    def _coerce_type_object_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Compatibility entry point: delegate type-object value coercion."""

        return self._variable_inference_analyzer.coerce_type_object_value(
            expr, expected_type
        )

    @override
    def _mark_ref_reassigned(self, name: str) -> None:
        """Compatibility entry point: delegate ref reassignment marking."""

        self._variable_inference_analyzer.mark_ref_reassigned(name)

    @override
    def _mark_deleted_ref_name(self, target: HirExpression) -> None:
        """Compatibility entry point: delegate deleted-ref marking."""

        self._variable_inference_analyzer.mark_deleted_ref_name(target)

    # Call-inference host contract.  Call selection, generic specialization and
    # argument coercion stay inside the analyzer; the root only exposes the
    # semantic capabilities that cross a real responsibility boundary.
    def call_inference_classes(self) -> dict[str, HirClass]:
        """Return the class index for call inference."""

        return self._classes

    def call_inference_replace_classes(self, value: dict[str, HirClass]) -> None:
        """Replace the class index for call inference."""

        self._module_session.classes = value

    def call_inference_current_generic_params(self) -> list[HirGenericParam]:
        """Return the current generic parameters for call inference."""

        return self._current_generic_params

    def call_inference_replace_current_generic_params(
        self, value: list[HirGenericParam]
    ) -> None:
        """Replace the current generic parameters for call inference."""

        self._state.current_generic_params = value

    def call_inference_current_class(self) -> HirClass | None:
        """Return the current class for call inference."""

        return self._current_class

    def call_inference_replace_current_class(self, value: HirClass | None) -> None:
        """Replace the current class for call inference."""

        self._state.current_class = value

    def call_inference_mono_instances(self) -> list[HirFunction]:
        """Return generated function specialization instances for call inference."""

        return self._mono_instances

    def call_inference_replace_mono_instances(self, value: list[HirFunction]) -> None:
        """Replace the function specialization instance list for call inference."""

        self._state.mono_instances = value

    def call_inference_type_error_cls(self) -> type[Exception]:
        """Return the type error class for call inference."""

        return self._type_error_cls

    def call_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check type assignability for call inference."""

        self._type_check_analyzer.check_assignable(declared, inferred)

    def call_inference_infer_expr(self, expr: HirExpression) -> None:
        """Infer an expression for call inference."""

        self._infer_expr(expr)

    def call_inference_bind_cref_argument(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Bind a cref parameter for call inference."""

        return self._bind_cref_argument(expr, expected_type)

    def call_inference_box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        """Box a variant argument for call inference."""

        return self._box_variant_expr(target_type, value)

    def call_inference_check_destructor_call_boundary(
        self,
        target: HirFunction | None,
        *,
        allow_self_method: bool = False,
        allow_self_field_method: bool = False,
        allow_local_constructor_method: bool = False,
    ) -> None:
        """Check destructor call boundaries for call inference."""

        self._check_destructor_call_boundary(
            target,
            allow_self_method=allow_self_method,
            allow_self_field_method=allow_self_field_method,
            allow_local_constructor_method=allow_local_constructor_method,
        )

    def call_inference_check_numeric_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check explicit numeric conversion assignability for call inference."""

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
        """Convert a closed interface argument for call inference."""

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
        """Convert a cref rvalue for call inference."""

        return self._coerce_cref_rvalue(expr, expected_type)

    def call_inference_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """Convert a protocol argument value for call inference."""

        return self._coerce_protocol_value(expected_type, expr)

    def call_inference_coerce_type_object_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Convert a type-object argument value for call inference."""

        return self._coerce_type_object_value(expr, expected_type)

    def call_inference_current_function_is_destructor(self) -> bool:
        """Return whether the current function is a destructor."""

        return self._current_function_is_destructor()

    def call_inference_function_effective_return_type(
        self, func: HirFunction
    ) -> HirType | None:
        """Return the effective return type of a function for call inference."""

        return self._function_inference_analyzer.function_effective_return_type(func)

    def call_inference_check_function_value_escape(
        self,
        declared: HirType,
        value: HirExpression,
        *,
        context: str = "assignment",
    ) -> None:
        """Check runtime escape of a callable value for call inference."""

        self._type_check_analyzer.check_function_value_runtime_escape(
            declared, value, context=context
        )

    def call_inference_class_interface_target_has_surface(
        self, interface_type: HirType
    ) -> bool:
        """Query the class interface surface for call inference."""

        return self._type_check_analyzer.class_interface_target_has_surface(
            interface_type
        )

    def call_inference_infer_function(self, func: HirFunction) -> None:
        """Infer the selected function for call inference."""

        self._function_inference_analyzer.infer_function(func)

    def call_inference_infer_storage_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Infer a storage expression for call inference."""

        return self._infer_storage_expr(expr, expected_type)

    def call_inference_interface_callable_label(self, func: HirFunction | None) -> str:
        """Return the interface callable tag for call inference."""

        return self._interface_callable_label(func)

    def call_inference_is_protocol_type(self, typ: HirType) -> bool:
        """Check whether a type is a protocol type for call inference."""

        return self._is_protocol_type(typ)

    def call_inference_is_variant_target(self, typ: HirType) -> bool:
        """Check whether a target is a variant target for call inference."""

        return self._is_variant_target(typ)

    def call_inference_mark_deleted_ref_name(self, target: HirExpression) -> None:
        """Mark a deleted reference for call inference."""

        self._variable_inference_analyzer.mark_deleted_ref_name(target)

    def call_inference_resolve_constructor(
        self, cls: HirClass, class_name: str, expr: HirCall | HirNewExpr
    ) -> HirFunction | None:
        """Resolve a constructor for call inference."""

        return self._semantic_session.constructor_analyzer.resolve_constructor_for_expr(
            cls, class_name, expr
        )

    def call_inference_runtime_kw_unpack_overload_target(
        self,
        expr: HirCall,
        overloads: OverloadSetView[HirFunction] | OverloadSetView[HirNode] | None,
        display_name: str,
    ) -> HirFunction | None:
        """Resolve a runtime keyword-unpack overload for call inference."""

        return self._runtime_kw_unpack_overload_target(expr, overloads, display_name)

    def call_inference_expand_runtime_kw_star_call_args(
        self, expr: HirCall, target: HirFunction, *, skip_self: bool = False
    ) -> None:
        """Expand runtime keyword-star arguments for call inference."""

        self._expand_runtime_kw_star_call_args_for_function(
            expr, target, skip_self=skip_self
        )

    def call_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve a type for call inference."""

        return self._type_check_analyzer.resolve_type(typ)

    def _resolve_function_call(self, expr: HirCall) -> HirFunction | None:
        """Compatibility entry point: delegate to the call inference analyzer to resolve a name call."""

        return self._call_inference_analyzer.resolve_function_call(expr)

    def _resolve_module_attr_call(self, expr: HirCall) -> bool:
        """Compatibility entry point: delegate to the call inference analyzer to resolve a module attribute call."""

        return self._call_inference_analyzer.resolve_module_attr_call(expr)

    def _resolve_method_by_call(
        self, cls: HirClass, method_name: str, call: HirCall
    ) -> HirFunction | None:
        """Compatibility entry point: delegate to the call inference analyzer to resolve a member method."""

        method = self._call_inference_analyzer.resolve_method_by_call(
            cls, method_name, call
        )
        if method is not None:
            method = self._call_expression_analyzer.monomorphize_class_method_call(
                method, call, cls, skip_self=True
            )
        return method

    def _check_call_kwargs(self, func: HirFunction, call: HirCall) -> None:
        """Compatibility entry point: delegate to the call inference analyzer to validate keyword arguments."""

        self._call_inference_analyzer.check_call_kwargs(func, call)

    def _coerce_call_args(
        self, call: HirCall, func: HirFunction, *, skip_self: bool = False
    ) -> None:
        """Compatibility entry point: delegate to the call inference analyzer to convert positional arguments."""

        self._call_inference_analyzer.coerce_call_args(call, func, skip_self=skip_self)

    def _complete_and_coerce_call_args(
        self,
        call: HirCall,
        func: HirFunction,
        *,
        skip_self: bool = False,
        closed_interface: bool = False,
    ) -> None:
        """Compatibility entry point: delegate to the call inference analyzer to complete and convert arguments."""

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
        """Compatibility entry point: delegate to the call inference analyzer to return effective parameters."""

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
        """Compatibility entry point: delegate to the call inference analyzer to convert a single argument."""

        return self._call_inference_analyzer.coerce_argument_for_param(
            arg, param, generic_params=generic_params
        )

    def _coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Compatibility entry point: delegate to the call inference analyzer to convert an argument expression."""

        return self._call_inference_analyzer.coerce_argument_expr(expr, expected_type)

    def _function_has_duck_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Compatibility entry point: query duck parameters for call inference."""

        return self._call_inference_analyzer.function_has_duck_params(
            func, skip_self=skip_self
        )

    def _function_has_class_constraint_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Compatibility entry point: query class constraint parameters for call inference."""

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
        """Compatibility entry point: delegate to call inference to specialize duck parameters."""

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
        """Compatibility entry point: delegate to call inference to specialize union parameters."""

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
        """Compatibility entry point: delegate to call inference to specialize varargs parameters."""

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
        """Compatibility entry point: delegate to call inference to specialize kwargs parameters."""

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
        """Compatibility entry point: delegate to call inference to infer a function with a class owner."""

        self._call_inference_analyzer.infer_function_with_owner_class(func, owner_class)

    def _substitute_type_args(
        self, typ: HirType, type_args: Mapping[str, HirType]
    ) -> HirType:
        """Compatibility entry point: delegate to call inference to substitute generic type parameters."""

        return self._call_inference_analyzer.substitute_type_args(typ, type_args)

    def _bind_generic_arg_types(
        self,
        annotation: HirType,
        actual: HirType,
        generic_names: set[str],
        type_args: dict[str, HirType],
    ) -> None:
        """Compatibility entry point: delegate to call inference to bind generic parameters."""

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
        """Compatibility entry point: delegate to call inference to infer generic arguments."""

        return self._call_inference_analyzer.infer_generic_args(
            func, args, kwargs, skip_self=skip_self
        )

    def _monomorphize(
        self, func: HirFunction, type_args: Mapping[str, HirType]
    ) -> HirFunction | None:
        """Compatibility entry point: delegate to call inference to create a monomorphized copy."""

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
        """Compatibility entry point: delegate to call inference to substitute type-object expressions."""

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
        """Compatibility entry point: delegate to call inference to specialize class constraint parameters."""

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
        """Compatibility entry point: query kwargs parameters for call inference."""

        return self._call_inference_analyzer.function_has_kwargs(
            func, skip_self=skip_self
        )

    def _function_has_union_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Compatibility entry point: query union parameters for call inference."""

        return self._call_inference_analyzer.function_has_union_params(
            func, skip_self=skip_self
        )

    def _function_has_varargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Compatibility entry point: query varargs parameters for call inference."""

        return self._call_inference_analyzer.function_has_varargs(
            func, skip_self=skip_self
        )

    def _clear_inference_state(self, node: HirNode | Sequence[HirNode] | None) -> None:
        """Compatibility entry point: clear specialization state for call inference."""

        self._call_inference_analyzer.clear_inference_state(node)

    # Expression inference host contract.  Name/literal/operator/reflection
    # dispatch lives in the explicit analyzer; delegated expression families
    # cross the root only through named adapters.
    @property
    def expression_inference_assigned(self) -> set[str]:
        """Return the definite-assignment state for expression inference."""

        return self._state.assigned

    @expression_inference_assigned.setter
    def expression_inference_assigned(self, value: set[str]) -> None:
        """Provide assigned support for expression inference collaborators."""

        self._state.assigned = value

    @property
    def expression_inference_current_class(self) -> HirClass | None:
        """Return the current class for expression inference."""

        return self._state.current_class

    @expression_inference_current_class.setter
    def expression_inference_current_class(self, value: HirClass | None) -> None:
        """Provide current class support for expression inference collaborators."""

        self._state.current_class = value

    @property
    def expression_inference_classes(self) -> dict[str, HirClass]:
        """Return the class table for expression inference."""

        return self._classes

    @expression_inference_classes.setter
    def expression_inference_classes(self, value: dict[str, HirClass]) -> None:
        """Update the class table for expression inference."""

        self._module_session.classes = value

    @property
    def expression_inference_grounding(self) -> GroundingSpace:
        """Return the grounding for expression inference."""

        return self._module_session.grounding

    @expression_inference_grounding.setter
    def expression_inference_grounding(self, value: GroundingSpace) -> None:
        """Provide grounding support for expression inference collaborators."""

        self._module_session.grounding = value

    def expression_inference_type_error_cls(self) -> type[Exception]:
        """Return the exception type for expression inference."""

        return self._type_error_cls

    def expression_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check assignability for expression inference."""

        self._check_assignable(declared, inferred)

    def expression_inference_check_hashable_runtime_type(
        self, typ: HirType, role: str
    ) -> None:
        """Check runtime hashability for expression inference."""

        self._check_hashable_runtime_type(typ, role)

    def expression_inference_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """Convert a cref rvalue for expression inference."""

        return self._coerce_cref_rvalue(expr, expected_type)

    def expression_inference_coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Convert a storage value for expression inference."""

        return self._coerce_storage_value(expr, expected_type)

    def expression_inference_infer_expr(self, expr: HirExpression) -> None:
        """Delegate expression inference to infer an expression."""

        self._expression_inference_analyzer.infer_expr(expr)

    def expression_inference_infer_call_expr(self, expr: HirExpression) -> None:
        """Delegate call expression inference."""

        self._infer_call_expr(cast(HirCall, expr))

    def expression_inference_infer_array_cons_expr(self, expr: HirExpression) -> None:
        """Provide infer array cons expr support for expression inference collaborators."""

        self._infer_array_cons_expr(cast(HirArrayConsExpr, expr))

    def expression_inference_infer_attr_expr(self, expr: HirExpression) -> None:
        """Provide infer attr expr support for expression inference collaborators."""

        self._infer_attr_expr(expr)

    def expression_inference_infer_cref_expr(self, expr: HirExpression) -> None:
        """Provide infer cref expr support for expression inference collaborators."""

        self._infer_cref_expr(cast(HirCrefExpr, expr))

    def expression_inference_infer_cref_load_expr(self, expr: HirExpression) -> None:
        """Provide infer cref load expr support for expression inference collaborators."""

        self._infer_cref_load_expr(cast(HirCrefLoadExpr, expr))

    def expression_inference_infer_dict_literal(self, expr: HirExpression) -> None:
        """Provide infer dict literal support for expression inference collaborators."""

        self._infer_dict_literal(cast(HirDictLiteral, expr))

    def expression_inference_infer_generic_class_cons_expr(
        self, expr: HirExpression
    ) -> None:
        """Provide infer generic class cons expr support for expression inference collaborators."""

        self._infer_generic_class_cons_expr(cast(HirGenericClassConsExpr, expr))

    def expression_inference_infer_generic_class_type_object_expr(
        self, expr: HirExpression
    ) -> None:
        """Provide infer generic class type object expr support for expression inference collaborators."""

        self._infer_generic_class_type_object_expr(
            cast(HirGenericClassTypeObjectExpr, expr)
        )

    def expression_inference_infer_list_literal(self, expr: HirExpression) -> None:
        """Provide infer list literal support for expression inference collaborators."""

        self._infer_list_literal(cast(HirListLiteral, expr))

    def expression_inference_infer_new_expr(self, expr: HirExpression) -> None:
        """Provide infer new expr support for expression inference collaborators."""

        self._infer_new_expr(cast(HirNewExpr, expr))

    def expression_inference_infer_ref_expr(self, expr: HirExpression) -> None:
        """Provide infer ref expr support for expression inference collaborators."""

        self._infer_ref_expr(cast(HirRefExpr, expr))

    def expression_inference_infer_set_literal(self, expr: HirExpression) -> None:
        """Provide infer set literal support for expression inference collaborators."""

        self._infer_set_literal(cast(HirSetLiteral, expr))

    def expression_inference_infer_subscript_expr(self, expr: HirExpression) -> None:
        """Provide infer subscript expr support for expression inference collaborators."""

        self._infer_subscript_expr(cast(HirSubscript, expr))

    def expression_inference_infer_tuple_literal(self, expr: HirExpression) -> None:
        """Provide infer tuple literal support for expression inference collaborators."""

        self._infer_tuple_literal(cast(HirTupleLiteral, expr))

    def expression_inference_infer_unsafe_cast_expr(self, expr: HirExpression) -> None:
        """Provide infer unsafe cast expr support for expression inference collaborators."""

        self._infer_unsafe_cast_expr(cast(HirUnsafeCastExpr, expr))

    def expression_inference_infer_var_decl(self, expr: HirExpression) -> None:
        """Provide infer var decl support for expression inference collaborators."""

        self._infer_var_decl(cast(HirVarDecl, expr))

    def expression_inference_infer_variant_cons_expr(self, expr: HirExpression) -> None:
        """Provide infer variant cons expr support for expression inference collaborators."""

        self._infer_variant_cons_expr(cast(HirVariantConsExpr, expr))

    def expression_inference_infer_vref_expr(self, expr: HirExpression) -> None:
        """Provide infer vref expr support for expression inference collaborators."""

        self._infer_vref_expr(cast(HirVrefExpr, expr))

    def expression_inference_ensure_function_inferred(self, func: HirFunction) -> None:
        """Ensure the function used by expression inference has been inferred."""

        self._ensure_function_inferred(func)

    def expression_inference_function_effective_return_type(
        self, func: HirFunction
    ) -> HirType | None:
        """Return the effective return type used by expression inference."""

        return self._function_effective_return_type(func)

    def expression_inference_is_class_interface_type(self, typ: HirType | None) -> bool:
        """Provide is class interface type support for expression inference collaborators."""

        return self._is_class_interface_type(typ)

    def expression_inference_is_dict_view_type(self, typ: HirType | None) -> bool:
        """Provide is dict view type support for expression inference collaborators."""

        return self._is_dict_view_type(typ)

    def expression_inference_match_narrowed_expr_type(
        self, expr: HirExpression
    ) -> HirType | None:
        """Provide match narrowed expr type support for expression inference collaborators."""

        return self._match_narrowed_expr_type(expr)

    def expression_inference_record_class_interface_runtime_target(
        self, interface_type: HirType
    ) -> None:
        """Provide record class interface runtime target support for expression inference collaborators."""

        self._record_class_interface_runtime_target(interface_type)

    def expression_inference_resolve_operator_overload(
        self, expr: HirBinOp
    ) -> HirFunction | None:
        """Provide resolve operator overload support for expression inference collaborators."""

        return self._resolve_operator_overload(expr)

    def expression_inference_sequence_item_type(
        self, return_type: HirType | None
    ) -> HirType:
        """Provide sequence item type support for expression inference collaborators."""

        return self._sequence_item_type(return_type)

    def expression_inference_sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """Provide sequence protocol methods support for expression inference collaborators."""

        return self._sequence_protocol_methods(typ)

    @overload
    def expression_inference_resolve_type(self, typ: HirType) -> HirType:
        """Provide resolve type support for expression inference collaborators."""

    @overload
    def expression_inference_resolve_type(self, typ: None) -> None:
        """Provide resolve type for the expression inference collaborator."""

    def expression_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Provide resolve type for the expression inference collaborator."""

        return self._resolve_type(typ)

    def expression_inference_operator_method_name(self, op: str) -> str | None:
        """Provide operator method name for the expression inference collaborator."""

        return self._operator_method_name(op)

    def expression_inference_monomorphize_class_method_call(
        self,
        method: HirFunction,
        call: HirCall,
        owner_class: HirClass,
    ) -> HirFunction:
        """Specialize a protocol method resolved during expression inference."""

        return self._call_expression_analyzer.monomorphize_class_method_call(
            method, call, owner_class, skip_self=True
        )

    @override
    def _infer_expr(self, expr: HirExpression) -> None:
        """Compatibility entry point: delegate to expression inference to infer an expression."""

        self._expression_inference_analyzer.infer_expr(expr)

    def _literal_type(self, expr: HirExpression) -> HirType:
        """Compatibility entry point: delegate to expression inference to infer a literal type."""

        return self._expression_inference_analyzer.literal_type(cast(HirLiteral, expr))

    def _unary_type(self, expr: HirExpression) -> HirType:
        """Compatibility entry point: delegate to expression inference to infer a unary type."""

        return self._expression_inference_analyzer.unary_type(cast(HirUnaryOp, expr))

    def _binop_type(self, expr: HirBinOp) -> HirType:
        """Compatibility entry point: delegate to expression inference to infer a binary type."""

        return self._expression_inference_analyzer.binop_type(expr)

    def _pointer_binop_type(
        self, expr: HirBinOp, left_type: HirType, right_type: HirType
    ) -> HirType | None:
        """Compatibility entry point: delegate to expression inference to infer a pointer binary type."""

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
        """Compatibility entry point: delegate to expression inference to infer a comparison type."""

        return self._expression_inference_analyzer.comparison_binop_type(
            expr, left_type, right_type, left_kind, right_kind
        )

    def _is_exception_record_type(self, typ: HirType | None) -> bool:
        """Compatibility entry point: delegate to expression inference to determine an exception record."""

        return self._expression_inference_analyzer.is_exception_record_type(typ)

    def _check_tuple_comparable(self, left: HirType, right: HirType) -> None:
        """Compatibility entry point: delegate to expression inference to check tuple comparison."""

        self._expression_inference_analyzer.check_tuple_comparable(left, right)

    def _check_tuple_membership_comparable(
        self, value_type: HirType, tuple_type: HirTupleType
    ) -> None:
        """Compatibility entry point: delegate to expression inference to check tuple membership."""

        self._expression_inference_analyzer.check_tuple_membership_comparable(
            value_type, tuple_type
        )

    @override
    def _kind_name(self, t: HirType) -> str:
        """Compatibility entry point: delegate to expression inference to query a type name."""

        return self._expression_inference_analyzer.kind_name(t)

    def _redefined_var_type(self, decl: HirVarDecl) -> HirType | None:
        """Compatibility entry point: delegate to expression inference to query a redefined variable type."""

        return self._expression_inference_analyzer.redefined_var_type(decl)

    def _primitive_mod_result_kind(
        self, left: PrimitiveKind, right: PrimitiveKind
    ) -> PrimitiveKind | None:
        """Compatibility entry point: delegate to expression inference to query a modulo result type."""

        return self._expression_inference_analyzer.primitive_mod_result_kind(
            left, right
        )

    @override
    def _infer_slice(self, expr: HirSlice) -> None:
        """Compatibility entry point: delegate to expression inference to infer a slice."""

        self._expression_inference_analyzer.infer_slice(expr)

    @override
    def _check_simple_slice_assignment(self, expr: HirSlice) -> None:
        """Compatibility entry point: delegate to expression inference to check slice assignment."""

        self._expression_inference_analyzer.check_simple_slice_assignment(expr)

    # Statement inference host contract.  Return/assignment/delete dispatch
    # lives in the explicit analyzer; control-flow collaborators cross the
    # root only through named adapters.
    @property
    def statement_inference_assigned(self) -> set[str]:
        """Provide assigned for the statement inference collaborator."""

        return self._state.assigned

    @statement_inference_assigned.setter
    def statement_inference_assigned(self, value: set[str]) -> None:
        """Provide assigned for the statement inference collaborator."""

        self._state.assigned = value

    @property
    def statement_inference_classes(self) -> dict[str, HirClass]:
        """Provide classes for the statement inference collaborator."""

        return self._module_session.classes

    @statement_inference_classes.setter
    def statement_inference_classes(self, value: dict[str, HirClass]) -> None:
        """Provide classes for the statement inference collaborator."""

        self._module_session.classes = value

    @property
    def statement_inference_current_function(self) -> HirFunction | None:
        """Provide current function for the statement inference collaborator."""

        return self._state.current_function

    @statement_inference_current_function.setter
    def statement_inference_current_function(self, value: HirFunction | None) -> None:
        """Provide current function for the statement inference collaborator."""

        self._state.current_function = value

    @property
    def statement_inference_current_return_closed_abi(self) -> bool:
        """Provide current return closed abi for the statement inference collaborator."""

        return self._state.current_return_closed_abi

    @statement_inference_current_return_closed_abi.setter
    def statement_inference_current_return_closed_abi(self, value: bool) -> None:
        """Provide current return closed abi for the statement inference collaborator."""

        self._state.current_return_closed_abi = value

    @property
    def statement_inference_current_return_constraint_type(self) -> HirType | None:
        """Provide current return constraint type for the statement inference collaborator."""

        return self._state.current_return_constraint_type

    @statement_inference_current_return_constraint_type.setter
    def statement_inference_current_return_constraint_type(
        self, value: HirType | None
    ) -> None:
        """Provide current return constraint type for the statement inference collaborator."""

        self._state.current_return_constraint_type = value

    @property
    def statement_inference_current_return_type(self) -> HirType | None:
        """Provide current return type for the statement inference collaborator."""

        return self._state.current_return_type

    @statement_inference_current_return_type.setter
    def statement_inference_current_return_type(self, value: HirType | None) -> None:
        """Provide current return type for the statement inference collaborator."""

        self._state.current_return_type = value

    @property
    def statement_inference_infer_current_return_type(self) -> bool:
        """Provide infer current return type for the statement inference collaborator."""

        return self._state.infer_current_return_type

    @statement_inference_infer_current_return_type.setter
    def statement_inference_infer_current_return_type(self, value: bool) -> None:
        """Provide infer current return type for the statement inference collaborator."""

        self._state.infer_current_return_type = value

    @property
    def statement_inference_infer_current_return_none_seen(self) -> bool:
        """Provide infer current return none seen for the statement inference collaborator."""

        return self._state.infer_current_return_none_seen

    @statement_inference_infer_current_return_none_seen.setter
    def statement_inference_infer_current_return_none_seen(self, value: bool) -> None:
        """Provide infer current return none seen for the statement inference collaborator."""

        self._state.infer_current_return_none_seen = value

    @property
    def statement_inference_match_narrowing_stack(self) -> list[dict[str, HirType]]:
        """Provide match narrowing stack for the statement inference collaborator."""

        return self._state.match_narrowing_stack

    @statement_inference_match_narrowing_stack.setter
    def statement_inference_match_narrowing_stack(
        self, value: list[dict[str, HirType]]
    ) -> None:
        """Provide match narrowing stack for the statement inference collaborator."""

        self._state.match_narrowing_stack = value

    def statement_inference_type_error_cls(self) -> type[Exception]:
        """Provide type error cls for the statement inference collaborator."""

        return self._type_error_cls

    def statement_inference_box_closed_interface_variant_expr(
        self, expected: HirVariantType, arg: HirExpression
    ) -> HirExpression:
        """Provide box closed interface variant expr for the statement inference collaborator."""

        return self._box_closed_interface_variant_expr(expected, arg)

    def statement_inference_box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        """Provide box variant expr for the statement inference collaborator."""

        return self._box_variant_expr(target_type, value)

    def statement_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Provide check assignable for the statement inference collaborator."""

        self._check_assignable(declared, inferred)

    def statement_inference_check_explicit_numeric_conversion_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Provide check explicit numeric conversion assignable for the statement inference collaborator."""

        self._check_explicit_numeric_conversion_assignable(declared, inferred)

    def statement_inference_check_function_value_runtime_escape(
        self,
        declared: HirType,
        value: HirExpression,
        *,
        context: str = "assignment",
    ) -> None:
        """Provide check function value runtime escape support for statement inference collaborators."""

        self._check_function_value_runtime_escape(declared, value, context=context)

    def statement_inference_check_protocol_return_value(
        self, protocol_type: HirType, expr: HirExpression
    ) -> None:
        """Provide check protocol return value support for statement inference collaborators."""

        self._check_protocol_return_value(protocol_type, expr)

    def statement_inference_check_simple_slice_assignment(self, expr: HirSlice) -> None:
        """Provide check simple slice assignment support for statement inference collaborators."""

        self._check_simple_slice_assignment(expr)

    def statement_inference_check_writable_target(self, target: HirExpression) -> None:
        """Provide check writable target support for statement inference collaborators."""

        self._check_writable_target(target)

    def statement_inference_closed_interface_value_mismatch(
        self, expected: HirType, actual: HirType
    ) -> str | None:
        """Provide closed interface value mismatch support for statement inference collaborators."""

        return self._closed_interface_value_mismatch(expected, actual)

    def statement_inference_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """Provide coerce protocol value support for statement inference collaborators."""

        return self._coerce_protocol_value(expected_type, expr)

    def statement_inference_coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Provide coerce storage value support for statement inference collaborators."""

        return self._coerce_storage_value(expr, expected_type)

    def statement_inference_infer_expr(self, expr: HirExpression) -> None:
        """Provide infer expr support for statement inference collaborators."""

        self._infer_expr(expr)

    def statement_inference_infer_for_stmt_flow(self, stmt: HirFor) -> None:
        """Provide infer for stmt flow support for statement inference collaborators."""

        self._infer_for_stmt_flow(stmt)

    def statement_inference_infer_function(self, func: HirFunction) -> None:
        """Provide infer function support for statement inference collaborators."""

        self._infer_function(func)

    def statement_inference_infer_if_stmt(self, stmt: HirIf) -> None:
        """Provide infer if stmt support for statement inference collaborators."""

        self._infer_if_stmt(stmt)

    def statement_inference_infer_match_stmt(self, stmt: HirMatch) -> None:
        """Provide infer match stmt support for statement inference collaborators."""

        self._infer_match_stmt(stmt)

    def statement_inference_infer_raise_stmt(self, stmt: HirRaise) -> None:
        """Provide infer raise stmt support for statement inference collaborators."""

        self._infer_raise_stmt(stmt)

    def statement_inference_infer_slice(self, expr: HirSlice) -> None:
        """Provide infer slice support for statement inference collaborators."""

        self._infer_slice(expr)

    def statement_inference_infer_storage_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Provide infer storage expr support for statement inference collaborators."""

        return self._infer_storage_expr(expr, expected_type)

    def statement_inference_infer_try_stmt(self, stmt: HirTry) -> None:
        """Provide infer try stmt support for statement inference collaborators."""

        self._infer_try_stmt(stmt)

    def statement_inference_infer_var_decl(self, decl: HirVarDecl) -> None:
        """Provide infer var decl support for statement inference collaborators."""

        self._infer_var_decl(decl)

    def statement_inference_infer_while_stmt(self, stmt: HirWhile) -> None:
        """Provide infer while stmt support for statement inference collaborators."""

        self._infer_while_stmt(stmt)

    def statement_inference_interface_callable_label(
        self, func: HirFunction | None
    ) -> str:
        """Provide interface callable label support for statement inference collaborators."""

        return self._interface_callable_label(func)

    def statement_inference_is_none_type(self, typ: HirType) -> bool:
        """Provide is none type support for statement inference collaborators."""

        return self._is_none_type(typ)

    def statement_inference_is_numeric_primitive_type(
        self, typ: HirType | None
    ) -> bool:
        """Provide is numeric primitive type support for statement inference collaborators."""

        return self._is_numeric_primitive_type(typ)

    def statement_inference_is_protocol_type(self, typ: HirType) -> bool:
        """Provide is protocol type support for statement inference collaborators."""

        return self._is_protocol_type(typ)

    def statement_inference_is_slice_type(self, typ: HirType | None) -> bool:
        """Provide is slice type support for statement inference collaborators."""

        return self._is_slice_type(typ)

    def statement_inference_is_variant_target(self, typ: HirType) -> bool:
        """Provide is variant target support for statement inference collaborators."""

        return self._is_variant_target(typ)

    def statement_inference_mark_deleted_ref_name(self, target: HirExpression) -> None:
        """Provide mark deleted ref name support for statement inference collaborators."""

        self._mark_deleted_ref_name(target)

    def statement_inference_mark_ref_reassigned(self, name: str) -> None:
        """Provide mark ref reassigned support for statement inference collaborators."""

        self._mark_ref_reassigned(name)

    def statement_inference_normalize_lvalue_candidate(
        self, expr: HirExpression
    ) -> HirExpression:
        """Provide normalize lvalue candidate support for statement inference collaborators."""

        return self._normalize_lvalue_candidate(expr)

    def statement_inference_protocol_storage_type(self, typ: HirType) -> HirType:
        """Provide protocol storage type support for statement inference collaborators."""

        return self._protocol_storage_type(typ)

    def statement_inference_record_external_class_field(
        self, cls: HirClass, name: str, typ: HirType
    ) -> HirType:
        """Provide record external class field support for statement inference collaborators."""

        return self._record_external_class_field(cls, name, typ)

    def statement_inference_resolve_class_assignment(self, stmt: HirAssign) -> None:
        """Provide resolve class assignment support for statement inference collaborators."""

        self._resolve_class_assignment(stmt)

    def statement_inference_resolve_sequence_setitem(
        self,
        obj_type: HirType,
        expr: HirSubscript,
        value: HirExpression,
    ) -> HirFunction | None:
        """Provide resolve sequence setitem support for statement inference collaborators."""

        return self._resolve_sequence_setitem(obj_type, expr, value)

    def statement_inference_resolve_type_alias(self, alias: HirTypeAlias) -> None:
        """Provide resolve type alias support for statement inference collaborators."""

        self._resolve_type_alias(alias)

    @overload
    def statement_inference_resolve_type(self, typ: HirType) -> HirType:
        """Provide resolve type support for statement inference collaborators."""

    @overload
    def statement_inference_resolve_type(self, typ: None) -> None:
        """Provide resolve type support for statement inference collaborators."""

    def statement_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Provide resolve type support for statement inference collaborators."""

        return self._resolve_type(typ)

    def statement_inference_set_inferred_return_none_seen(self, value: bool) -> None:
        """Provide set inferred return none seen support for statement inference collaborators."""

        self._state.infer_current_return_none_seen = value

    def statement_inference_storage_type_context(self, typ: HirType) -> HirType:
        """Provide storage type context support for statement inference collaborators."""

        return self._storage_type_context(typ)

    def _infer_stmt(self, stmt: HirStatement) -> None:
        """Compatibility entry point: delegate to statement inference to infer statements."""

        self._statement_inference_analyzer.infer_stmt(stmt)

    # Expression-form host contract.  Concrete ref/cref/vref, attribute,
    # subscript, literal and variant forms live in the explicit analyzer;
    # shared semantic services cross the root through named adapters.
    @property
    def expression_form_classes(self) -> dict[str, HirClass]:
        """Return the expression-form class index."""

        return self._classes

    @expression_form_classes.setter
    def expression_form_classes(self, value: dict[str, HirClass]) -> None:
        """Replace the expression-form class index."""

        self._module_session.classes = value

    @property
    def expression_form_match_narrowing_stack(self) -> list[dict[str, HirType]]:
        """Return the match narrowing stack for expression-form."""

        return self._state.match_narrowing_stack

    @expression_form_match_narrowing_stack.setter
    def expression_form_match_narrowing_stack(
        self, value: list[dict[str, HirType]]
    ) -> None:
        """Replace the match narrowing stack for expression-form."""

        self._state.match_narrowing_stack = value

    def expression_form_type_error_cls(self) -> type[Exception]:
        """Return the type error class for expression-form."""

        return self._type_error_cls

    def expression_form_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check assignability for expression-form."""

        self._type_check_analyzer.check_assignable(declared, inferred)

    def expression_form_check_hashable_runtime_type(
        self, typ: HirType, role: str
    ) -> None:
        """Check hashability for expression-form."""

        self._type_check_analyzer.check_hashable_runtime_type(typ, role)

    def expression_form_class_concrete_method_for_requirement(
        self, cls: HirClass, requirement: HirFunction
    ) -> HirFunction | None:
        """Look up the class requirement implementation for expression-form."""

        return self._class_concrete_method_for_requirement(cls, requirement)

    def expression_form_class_hard_requirement_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """Return hard interface requirements for expression-form."""

        return self._class_hard_requirement_methods_for_type(interface_type)

    def expression_form_class_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        """Return the interface method surface for expression-form."""

        return self._class_interface_methods_for_type(interface_type)

    def expression_form_class_missing_associated_type_bindings(
        self, interface_type: HirType, actual_cls: HirClass
    ) -> list[str]:
        """Return missing associated type bindings for expression-form."""

        return self._class_missing_associated_type_bindings_for_interface(
            interface_type, actual_cls
        )

    def expression_form_class_missing_interface_methods(
        self, interface_type: HirType, actual_cls: HirClass
    ) -> list[HirFunction]:
        """Return missing interface methods for expression-form."""

        return self._class_missing_interface_methods_for_type(
            interface_type, actual_cls
        )

    def expression_form_class_satisfies_protocol_runtime(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        """Determine runtime protocol satisfaction for expression-form."""

        return self._class_satisfies_protocol_runtime(cls_type, protocol_type)

    def expression_form_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """Convert a cref rvalue for expression-form."""

        return self._coerce_cref_rvalue(expr, expected_type)

    def expression_form_coerce_selected_ref_like_variant_member(
        self, expr: HirVariantConsExpr
    ) -> None:
        """Adjust a variant ref-like member for expression-form."""

        self._coerce_selected_ref_like_variant_member(expr)

    def expression_form_coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Convert a storage value for expression-form."""

        return self._coerce_storage_value(expr, expected_type)

    def expression_form_ensure_class_interface_can_be_runtime_vref(
        self, interface_type: HirType
    ) -> None:
        """Validate a class interface vref for expression-form."""

        self._ensure_class_interface_can_be_runtime_vref(interface_type)

    def expression_form_ensure_concrete_class(
        self, cls: HirClass, context: str
    ) -> None:
        """Validate that a class is instantiable for expression-form."""

        self._ensure_concrete_class(cls, context)

    def expression_form_ensure_function_inferred(self, func: HirFunction) -> None:
        """Ensure function inference is complete for expression-form."""

        self._ensure_function_inferred(func)

    def expression_form_ensure_protocol_can_be_runtime_vref(
        self, protocol_type: HirType
    ) -> None:
        """Validate a protocol vref for expression-form."""

        self._ensure_protocol_can_be_runtime_vref(protocol_type)

    def expression_form_function_effective_return_type(
        self, func: HirFunction
    ) -> HirType | None:
        """Return the effective return type of a function for expression-form."""

        return self._function_effective_return_type(func)

    def expression_form_infer_class(self, cls: HirClass) -> None:
        """Infer a class for expression-form."""

        self._infer_class(cls)

    def expression_form_infer_expr(self, expr: HirExpression) -> None:
        """Infer a subexpression for expression-form."""

        self._infer_expr(expr)

    def expression_form_infer_slice(self, expr: HirSlice) -> None:
        """Infer a slice for expression-form."""

        self._infer_slice(expr)

    def expression_form_is_class_interface_type(self, typ: HirType | None) -> bool:
        """Check whether a type is a class interface type for expression-form."""

        return self._is_class_interface_type(typ)

    def expression_form_is_except_binding_state_view_attr(self, expr: HirAttr) -> bool:
        """Check exception binding view properties for expression-form."""

        return self._is_except_binding_state_view_attr(expr)

    def expression_form_is_lvalue_expr(self, expr: HirExpression) -> bool:
        """Check whether an expression is an lvalue for expression-form."""

        return self._is_lvalue_expr(expr)

    def expression_form_is_protocol_type(self, typ: HirType) -> bool:
        """Check whether a type is a protocol type for expression-form."""

        return self._is_protocol_type(typ)

    def expression_form_is_slice_subscript(self, expr: HirSubscript) -> bool:
        """Check whether a subscript is a slice subscript for expression-form."""

        return self._is_slice_subscript(expr)

    def expression_form_is_slice_type(self, typ: HirType | None) -> bool:
        """Check whether a type is a slice type for expression-form."""

        return self._is_slice_type(typ)

    def expression_form_match_narrowed_expr_type(
        self, expr: HirExpression
    ) -> HirType | None:
        """Look up the match narrowing type for expression-form."""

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
        """Normalize a class interface target for expression-form."""

        return self._normalize_class_interface_target_type(typ)

    def expression_form_normalize_lvalue_candidate(
        self, expr: HirExpression
    ) -> HirExpression:
        """Normalize an lvalue candidate for expression-form."""

        return self._normalize_lvalue_candidate(expr)

    def expression_form_resolve_array_size(self, size: object) -> int | str | None:
        """Resolve array size for expression-form."""

        return self._resolve_array_size(size)

    def expression_form_resolve_sequence_getitem(
        self, obj_type: HirType, expr: HirSubscript
    ) -> HirFunction | None:
        """Resolve sequence getitem for expression-form."""

        return self._resolve_sequence_getitem(obj_type, expr)

    @overload
    def expression_form_resolve_type(self, typ: HirType) -> HirType:
        """Provide resolve type capability for expression-form collaborators."""

    @overload
    def expression_form_resolve_type(self, typ: None) -> None:
        """Provide resolve type capability for expression-form collaborators."""

    def expression_form_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve a type for expression-form."""

        return self._resolve_type(typ)

    def expression_form_select_variant_member(
        self, variant_type: HirType, value_type: HirType
    ) -> int | None:
        """Select a variant member for expression-form."""

        return self._select_variant_member(variant_type, value_type)

    def expression_form_sequence_item_type(
        self, return_type: HirType | None
    ) -> HirType:
        """Resolve the sequence item type for expression-form."""

        return self._sequence_item_type(return_type)

    def expression_form_tuple_homogeneous_lvalue_type(
        self, typ: HirTupleType
    ) -> HirType | None:
        """Resolve the tuple homogeneous lvalue type for expression-form."""

        return self._tuple_homogeneous_lvalue_type(typ)

    def expression_form_tuple_iter_value_type(self, typ: HirTupleType) -> HirType:
        """Resolve the tuple iterator value type for expression-form."""

        return self._tuple_iter_value_type(typ)

    def _infer_ref_expr(self, expr: HirRefExpr) -> None:
        """Compatibility entry point: delegate ref inference to expression-form analyzer."""

        self._expression_form_analyzer.infer_ref_expr(expr)

    def _infer_cref_expr(self, expr: HirCrefExpr) -> None:
        """Compatibility entry point: delegate cref inference to expression-form analyzer."""

        self._expression_form_analyzer.infer_cref_expr(expr)

    def _infer_cref_load_expr(self, expr: HirCrefLoadExpr) -> None:
        """Compatibility entry point: delegate cref load inference to expression-form analyzer."""

        self._expression_form_analyzer.infer_cref_load_expr(expr)

    def _infer_vref_expr(self, expr: HirVrefExpr) -> None:
        """Compatibility entry point: delegate vref inference to expression-form analyzer."""

        self._expression_form_analyzer.infer_vref_expr(expr)

    def _infer_unsafe_cast_expr(self, expr: HirUnsafeCastExpr) -> None:
        """Compatibility entry point: delegate unsafe cast inference to expression-form analyzer."""

        self._expression_form_analyzer.infer_unsafe_cast_expr(expr)

    def _infer_attr_expr(self, expr: HirExpression) -> None:
        """Compatibility entry point: delegate attribute inference to expression-form analyzer."""

        self._expression_form_analyzer.infer_attr_expr(cast(HirAttr, expr))

    def _infer_subscript_expr(self, expr: HirSubscript) -> None:
        """Compatibility entry point: delegate subscript inference to expression-form analyzer."""

        self._expression_form_analyzer.infer_subscript_expr(expr)

    def _infer_array_cons_expr(self, expr: HirArrayConsExpr) -> None:
        """Compatibility entry point: delegate array construction inference to expression-form analyzer."""

        self._expression_form_analyzer.infer_array_cons_expr(expr)

    def _infer_variant_cons_expr(self, expr: HirVariantConsExpr) -> None:
        """Compatibility entry point: delegate variant construction inference to expression-form analyzer."""

        self._expression_form_analyzer.infer_variant_cons_expr(expr)

    def _infer_list_literal(self, expr: HirListLiteral) -> None:
        """Compatibility entry point: delegate list literal inference to expression-form analyzer."""

        self._expression_form_analyzer.infer_list_literal(expr)

    def _infer_tuple_literal(self, expr: HirTupleLiteral) -> None:
        """Compatibility entry point: delegate tuple literal inference to expression-form analyzer."""

        self._expression_form_analyzer.infer_tuple_literal(expr)

    def _infer_dict_literal(self, expr: HirDictLiteral) -> None:
        """Compatibility entry point: delegate dict literal inference to expression-form analyzer."""

        self._expression_form_analyzer.infer_dict_literal(expr)

    def _infer_set_literal(self, expr: HirSetLiteral) -> None:
        """Compatibility entry point: delegate set literal inference to expression-form analyzer."""

        self._expression_form_analyzer.infer_set_literal(expr)

    def _match_narrowed_expr_type(self, expr: HirExpression) -> HirType | None:
        """Compatibility entry point: delegate narrowing lookup to expression-form analyzer."""

        return self._expression_form_analyzer.match_narrowed_expr_type(expr)

    def builtin_grounding(self) -> GroundingSpace:
        """Return the grounding used by the builtin call analyzer."""

        return self._grounding

    def builtin_error_cls(self) -> type[Exception]:
        """Return the exception class for the builtin call analyzer."""

        return self._type_error_cls

    def builtin_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve a type for the builtin call analyzer."""

        return self._type_check_analyzer.resolve_type(typ)

    def builtin_check_assignable(self, declared: HirType, inferred: HirType) -> None:
        """Check assignability for the builtin call analyzer."""

        self._type_check_analyzer.check_assignable(declared, inferred)

    def builtin_check_hashable_runtime_type(self, typ: HirType, role: str) -> None:
        """Check hashable type for the builtin call analyzer."""

        self._type_check_analyzer.check_hashable_runtime_type(typ, role)

    def builtin_check_tuple_membership_comparable(
        self, value_type: HirType, tuple_type: HirTupleType
    ) -> None:
        """Check tuple membership for the builtin call analyzer."""

        self._check_tuple_membership_comparable(value_type, tuple_type)

    def builtin_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """Convert a cref rvalue for the builtin call analyzer."""

        return self._coerce_cref_rvalue(expr, expected_type)

    def builtin_coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Convert a storage value for the builtin call analyzer."""

        return self._coerce_storage_value(expr, expected_type)

    def builtin_array_iterator_type(self, typ: HirArrayType) -> HirUnresolvedType:
        """Return the array iterator type."""

        return self._loop_inference_analyzer.array_iterator_type(typ)

    def builtin_dict_iterator_type(self, typ: HirDictType) -> HirUnresolvedType:
        """Return the dict iterator type."""

        return self._loop_inference_analyzer.dict_iterator_type(typ)

    def builtin_dict_view_iterator_type(
        self, typ: HirUnresolvedType
    ) -> HirUnresolvedType:
        """Return the dict-view iterator type."""

        return self._loop_inference_analyzer.dict_view_iterator_type(typ)

    def builtin_dict_view_type(
        self, typ: HirDictType, view_name: str
    ) -> HirUnresolvedType:
        """Return the dict view type."""

        return self._loop_inference_analyzer.dict_view_type(typ, view_name)

    def builtin_list_iterator_type(self, typ: HirListType) -> HirUnresolvedType:
        """Return the list iterator type."""

        return self._loop_inference_analyzer.list_iterator_type(typ)

    def builtin_set_iterator_type(self, typ: HirSetType) -> HirUnresolvedType:
        """Return the set iterator type."""

        return self._loop_inference_analyzer.set_iterator_type(typ)

    def builtin_tuple_iterator_type(self, typ: HirTupleType) -> HirUnresolvedType:
        """Return the tuple iterator type."""

        return self._loop_inference_analyzer.tuple_iterator_type(typ)

    def builtin_is_dict_view_type(self, typ: HirType | None) -> bool:
        """Determine whether a type is a dict view."""

        return self._loop_inference_analyzer.is_dict_view_type(typ)

    def builtin_is_supported_for_iterable_type(self, typ: HirType) -> bool:
        """Determine whether a type supports builtin iterable."""

        return self._loop_inference_analyzer.is_supported_for_iterable_type(typ)

    def builtin_iterator_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """Return the iterator protocol method."""

        return self._iterator_protocol_methods(typ)

    def builtin_sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """Return the sequence protocol method."""

        return self._sequence_protocol_methods(typ)

    def builtin_len_protocol_method(
        self, expr: HirExpression, typ: HirType
    ) -> HirFunction | None:
        """Resolve standalone ``__len__`` on a class/ref/cref/vref receiver."""

        resolved = self._resolve_type(typ)
        is_vref = isinstance(resolved, HirVrefType)
        if isinstance(
            resolved, (HirRefType, HirCrefType, HirVrefType)
        ) and not isinstance(resolved, HirPtrType):
            resolved = self._resolve_type(resolved.inner)
        if is_vref and self._is_protocol_type(resolved):
            for method in self._protocol_interface_methods(resolved):
                if (method.source_name or method.name) == "__len__" and len(
                    method.params
                ) == 1:
                    return method
            return None
        if not isinstance(resolved, HirUnresolvedType):
            return None
        cls = self._classes.get(resolved.name)
        if cls is None:
            return None
        const_receiver = self._is_readonly_expr(expr)
        overloads = lookup_method_overloads(
            cls,
            "__len__",
            self._classes,
            predicate=(
                lambda func: (
                    decorators_mark_const_method(func.decorator_calls)
                    or decorators_mark_staticmethod(func.decorator_calls)
                )
            )
            if const_receiver
            else None,
        )
        if overloads is None and const_receiver:
            overloads = lookup_method_overloads(cls, "__len__", self._classes)
        if overloads is None:
            return None
        call = HirCall(callee=HirNameRef(name="__len__"), args=[])
        return resolve_call_overload(
            overloads,
            f"{cls.name}.__len__",
            call,
            resolve_type=self._resolve_type,
            check_assignable=self._check_assignable,
            skip_self=True,
            prefer_mutable_method=not const_receiver,
            error_type=self._type_error_cls,
        )

    def _infer_builtin_name_call(self, expr: HirCall) -> bool:
        """Compatibility entry point: delegate builtin name call inference."""

        return self._builtin_call_analyzer.infer_builtin_name_call(expr)

    def _infer_builtin_attr_call(self, expr: HirCall) -> bool:
        """Compatibility entry point: delegate builtin attribute call inference."""

        return self._builtin_call_analyzer.infer_builtin_attr_call(expr)

    @overload
    def _resolve_type(self, typ: HirType) -> HirType: ...

    @overload
    def _resolve_type(self, typ: None) -> None: ...

    @override
    def _resolve_type(self, typ: HirType | None) -> HirType | None:
        """Compatibility entry point: delegate type resolution to the type-check analyzer."""

        return self._type_check_analyzer.resolve_type(typ)

    @override
    def _check_assignable(self, declared: HirType, inferred: HirType) -> None:
        """Compatibility entry point: delegate assignability check to the type-check analyzer."""

        self._type_check_analyzer.check_assignable(declared, inferred)

    @override
    def _check_explicit_numeric_conversion_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Compatibility entry point: delegate explicit numeric conversion check."""

        self._type_check_analyzer.check_explicit_numeric_conversion_assignable(
            declared, inferred
        )

    @override
    def _check_callable_param_compatible(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Compatibility entry point: delegate callable parameter assignment check."""

        self._type_check_analyzer.check_callable_param_compatible(declared, inferred)

    @override
    def _check_callable_argument_assignable(
        self, parameter_type: HirType, argument_type: HirType
    ) -> None:
        """Compatibility entry point: delegate callable parameter direction check."""

        self._type_check_analyzer.check_callable_argument_assignable(
            parameter_type, argument_type
        )

    @override
    def _check_hashable_runtime_type(self, t: HirType, role: str) -> None:
        """Compatibility entry: delegates runtime hashable check."""

        self._type_check_analyzer.check_hashable_runtime_type(t, role)

    @override
    def _type_object_static_interface_assignable(
        self, declared_inner: HirType, inferred_inner: HirType
    ) -> bool:
        """Compatibility entry: delegates static interface type object check."""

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
        """Compatibility entry: delegates callable runtime escape check."""

        self._type_check_analyzer.check_function_value_runtime_escape(
            declared, value, context=context
        )

    @override
    def _is_subclass(self, cls_name: str, base_name: str) -> bool:
        """Compatibility entry: delegates nominal subclass check."""

        return self._type_check_analyzer.is_subclass(cls_name, base_name)

    @override
    def _is_numeric_primitive_type(self, typ: HirType | None) -> bool:
        """Compatibility entry: delegates numeric primitive check."""

        return self._type_check_analyzer.is_numeric_primitive_type(typ)

    @override
    def _is_slice_type(self, typ: HirType | None) -> bool:
        """Compatibility entry: delegates slice type check."""

        return self._type_check_analyzer.is_slice_type(typ)

    @override
    def _resolve_array_size(self, size: object) -> int | str | None:
        """Compatibility entry: delegates fixed-size array length resolution."""

        return self._type_check_analyzer.resolve_array_size(size)

    @override
    def _resolve_generic_class_type(
        self, typ: HirGenericClassType
    ) -> HirUnresolvedType:
        """Compatibility entry: delegates generic class type resolution."""

        return self._type_check_analyzer.resolve_generic_class_type(typ)

    @override
    def _callable_runtime_param_type(self, param_type: HirType) -> HirType:
        """Compatibility entry: delegates callable runtime parameter type resolution."""

        return self._type_check_analyzer.callable_runtime_param_type(param_type)

    @override
    def _callable_duck_instance(
        self, target: HirFunction, concrete_types: dict[str, HirType]
    ) -> HirFunction:
        """Compatibility entry: delegates duck callable specialization."""

        return self._type_check_analyzer.callable_duck_instance(target, concrete_types)

    @override
    def _callable_union_instance(
        self, target: HirFunction, concrete_types: dict[int, HirType]
    ) -> HirFunction:
        """Compatibility entry: delegates union callable specialization."""

        return self._type_check_analyzer.callable_union_instance(target, concrete_types)

    @override
    def _prepare_callable_union_dispatch(
        self, declared: HirType, target: HirFunction
    ) -> None:
        """Compatibility entry: delegates callable union dispatch preparation."""

        self._type_check_analyzer.prepare_callable_union_dispatch(declared, target)

    def _specialize_function_value_for_callable_type(
        self, target: HirFunction, declared: HirType
    ) -> HirFunction:
        """Compatibility entry: delegates function value specialization."""

        return self._type_check_analyzer.specialize_function_value_for_callable_type(
            target, declared
        )

    @override
    def _function_value_target(self, value: HirExpression) -> HirFunction | None:
        """Compatibility entry: delegates function value target resolution."""

        return self._type_check_analyzer.function_value_target(value)

    @override
    def _is_none_type(self, typ: HirType) -> bool:
        """Retain a unified None type check entry point to eliminate multi-host signature ambiguity."""

        return self._type_check_analyzer.is_none_type(typ)

    @property
    def cref_classes(self) -> dict[str, HirClass]:
        """Provide the current module's class index for the cref analyzer."""

        return self._classes

    @property
    def const_method_self(self) -> bool:
        """Provide the current method's const self state for the cref analyzer."""

        return self._const_method_self

    def resolve_cref_type(self, typ: HirType | None) -> HirType | None:
        """Resolve type aliases and wrappers for the cref analyzer."""

        return self._resolve_type(typ)

    def infer_cref_expr(self, expr: HirExpression) -> None:
        """Infer expression types for the cref analyzer."""

        self._infer_expr(expr)

    def is_none_cref_type(self, typ: HirType) -> bool:
        """Check None type for the cref analyzer."""

        return self._is_none_type(typ)

    def tuple_homogeneous_lvalue_type(self, typ: HirTupleType) -> HirType | None:
        """Query tuple lvalue homogeneity for the cref analyzer."""

        return self._tuple_homogeneous_lvalue_type(typ)

    def is_cref_slice_type(self, typ: HirType | None) -> bool:
        """Check slice type for the cref analyzer."""

        return self._is_slice_type(typ)

    def _value_type(self, typ: HirType | None) -> HirType | None:
        """Delegate value type resolution to the session-owned cref analyzer."""

        return self._semantic_session.cref_analyzer.value_type(typ)

    def _coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """Delegate rvalue loading to the session-owned cref analyzer."""

        return self._semantic_session.cref_analyzer.coerce_rvalue(expr, expected_type)

    def _bind_cref_argument(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Delegate parameter binding to the session-owned cref analyzer."""

        if not isinstance(expected_type, HirCrefType):
            raise self._type_error_cls("cref parameter requires a cref type")
        return self._semantic_session.cref_analyzer.bind_argument(expr, expected_type)

    @override
    def _check_writable_target(self, target: HirExpression) -> None:
        """Delegate writable target validation to the session-owned cref analyzer."""

        self._semantic_session.cref_analyzer.check_writable_target(target)

    def _is_readonly_expr(self, expr: HirExpression) -> bool:
        """Delegate read-only path check to the session-owned cref analyzer."""

        return self._semantic_session.cref_analyzer.is_readonly_expr(expr)

    def _is_lvalue_expr(self, expr: HirExpression) -> bool:
        """Delegate lvalue check to the session-owned cref analyzer."""

        return self._semantic_session.cref_analyzer.is_lvalue_expr(expr)

    @override
    def _normalize_lvalue_candidate(self, expr: HirExpression) -> HirExpression:
        """Delegate lvalue normalization to the session-owned cref analyzer."""

        return self._semantic_session.cref_analyzer.normalize_lvalue_candidate(expr)

    def _is_slice_subscript(self, expr: HirSubscript) -> bool:
        """Delegate slice subscript check to the session-owned cref analyzer."""

        return self._semantic_session.cref_analyzer.is_slice_subscript(expr)

    def _is_except_binding_state_view_attr(self, expr: HirAttr) -> bool:
        """Delegate except state view check to the session-owned cref analyzer."""

        return self._semantic_session.cref_analyzer.is_except_binding_state_view_attr(
            expr
        )

    def _except_binding_has_object_field(
        self, except_decl: HirVarDecl, field_name: str
    ) -> bool:
        """Delegate exception object field lookup to the session-owned cref analyzer."""

        return self._semantic_session.cref_analyzer.except_binding_has_object_field(
            except_decl, field_name
        )

    def _is_exception_record_field_attr(self, expr: HirAttr) -> bool:
        """Delegate exception record field check to the session-owned cref analyzer."""

        return self._semantic_session.cref_analyzer.is_exception_record_field_attr(expr)

    @property
    def exception_classes(self) -> dict[str, HirClass]:
        """Provide the current module's class index for the exception analyzer."""

        return self._classes

    @property
    def current_function(self) -> HirFunction | None:
        """Provide the current function for the exception analyzer."""

        return self._current_function

    @property
    def except_depth(self) -> int:
        """Provide the current except nesting depth for the exception analyzer."""

        return self._except_depth

    @property
    def allow_builtin_exception_constructor_call(self) -> bool:
        """Return built-in exception construction permission during raise inference."""

        return self._allow_builtin_exception_constructor_call

    @allow_builtin_exception_constructor_call.setter
    def allow_builtin_exception_constructor_call(self, value: bool) -> None:
        """Set built-in exception construction permission during raise inference."""
        self._state.allow_builtin_exception_constructor_call = value

    @property
    def allow_destructor_exception_constructor_call(self) -> bool:
        """Return destructor exception construction permission."""

        return self._allow_destructor_exception_constructor_call

    @allow_destructor_exception_constructor_call.setter
    def allow_destructor_exception_constructor_call(self, value: bool) -> None:
        """Set destructor exception construction permission."""
        self._state.allow_destructor_exception_constructor_call = value

    def infer_exception_expr(self, expr: HirExpression) -> None:
        """Infer an expression for the exception analyzer."""

        self._infer_expr(expr)

    def resolve_exception_type(self, typ: HirType | None) -> HirType | None:
        """Resolve a type for the exception analyzer."""

        return self._resolve_type(typ)

    def resolve_exception_constructor(
        self, cls: HirClass, class_name: str, expr: HirCall | HirNewExpr
    ) -> HirFunction | None:
        """Resolve an exception constructor for the exception analyzer."""

        return self._resolve_constructor(cls, class_name, expr)

    def check_exception_assignable(self, declared: HirType, inferred: HirType) -> None:
        """Check message type assignability for the exception analyzer."""

        self._check_assignable(declared, inferred)

    def mark_deleted_exception_ref(self, target: HirExpression) -> None:
        """Mark consumed references for the exception analyzer."""

        self._mark_deleted_ref_name(target)

    def destructor_allows_direct_raise(self) -> bool:
        """Preserve the destructor raise policy entry point for the exception analyzer."""

        return (
            self._semantic_session.exception_analyzer.current_function_is_destructor()
        )

    @override
    def _infer_raise_stmt(self, stmt: HirRaise) -> None:
        """Delegate raise inference to the session-owned exception analyzer."""

        self._semantic_session.exception_analyzer.infer_raise_stmt(stmt)

    def _is_builtin_exception_constructor(self, expr: HirExpression) -> bool:
        """Delegate built-in constructor checking to the session-owned exception analyzer."""

        return (
            self._semantic_session.exception_analyzer.is_builtin_exception_constructor(
                expr
            )
        )

    def _is_user_exception_constructor(self, expr: HirExpression) -> bool:
        """Delegate user constructor checking to the session-owned exception analyzer."""

        return self._semantic_session.exception_analyzer.is_user_exception_constructor(
            expr
        )

    def _is_user_exception_name(self, expr: HirExpression) -> bool:
        """Delegate exception class name checking to the session-owned exception analyzer."""

        return self._semantic_session.exception_analyzer.is_user_exception_name(expr)

    def _is_except_exception_binding_raise(self, expr: HirExpression) -> bool:
        """Delegate except binding checking to the session-owned exception analyzer."""

        return (
            self._semantic_session.exception_analyzer.is_except_exception_binding_raise(
                expr
            )
        )

    def _is_exception_record_raise(self, stmt: HirRaise) -> bool:
        """Delegate ExceptionRecord checking to the session-owned exception analyzer."""

        return self._semantic_session.exception_analyzer.is_exception_record_raise(stmt)

    def _is_user_exception_object_raise(self, stmt: HirRaise) -> bool:
        """Delegate exception object checking to the session-owned exception analyzer."""

        return self._semantic_session.exception_analyzer.is_user_exception_object_raise(
            stmt
        )

    def _is_exception_class(self, cls: HirClass) -> bool:
        """Delegate exception class checking to the session-owned exception analyzer."""

        return self._semantic_session.exception_analyzer.is_exception_class(cls)

    def _is_exception_class_name(self, cls_name: str) -> bool:
        """Delegate exception class name checking to the session-owned exception analyzer."""

        return self._semantic_session.exception_analyzer.is_exception_class_name(
            cls_name
        )

    def _check_builtin_exception_constructor(self, expr: HirCall) -> None:
        """Delegate built-in constructor validation to the session-owned exception analyzer."""

        self._semantic_session.exception_analyzer.check_builtin_exception_constructor(
            expr
        )

    def _current_function_is_destructor(self) -> bool:
        """Delegate destructor checking to the session-owned exception analyzer."""

        return (
            self._semantic_session.exception_analyzer.current_function_is_destructor()
        )

    @property
    def assign_classes(self) -> dict[str, HirClass]:
        """Provide the current module's class index for the class assignment analyzer."""

        return self._classes

    def resolve_assign_type(self, typ: HirType | None) -> HirType | None:
        """Resolve the target type for the class assignment analyzer."""

        return self._resolve_type(typ)

    def check_assign_target_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check argument assignability for the class assignment analyzer."""

        self._check_assignable(declared, inferred)

    def complete_assign_call_args(
        self, call: HirCall, func: HirFunction, *, skip_self: bool = False
    ) -> None:
        """Complete and apply coercion to call arguments for the class assignment analyzer."""

        self._complete_and_coerce_call_args(call, func, skip_self=skip_self)

    def _resolve_class_assign_initializer(self, decl: HirVarDecl) -> None:
        """Delegate initialization resolution to the session-owned class assignment analyzer."""

        self._semantic_session.class_assign_analyzer.resolve_initializer(decl)

    @override
    def _resolve_class_assignment(self, stmt: HirAssign) -> None:
        """Delegate assignment resolution to the session-owned class assignment analyzer."""

        self._semantic_session.class_assign_analyzer.resolve_assignment(stmt)

    def _assignment_target_type(self, target: HirExpression) -> HirType | None:
        """Delegate target type lookup to the session-owned class assignment analyzer."""

        return self._semantic_session.class_assign_analyzer.assignment_target_type(
            target
        )

    def _resolve_class_value_param_assign(self, func: HirFunction) -> None:
        """Delegate argument resolution to the session-owned class assignment analyzer."""

        self._semantic_session.class_assign_analyzer.resolve_class_value_param_assign(
            func
        )

    def _is_constructor_initializer(self, expr: HirExpression) -> bool:
        """Delegate constructor initialization checking to the session-owned class assignment analyzer."""

        return self._semantic_session.class_assign_analyzer.is_constructor_initializer(
            expr
        )

    def _is_constructor_for_class(self, expr: HirExpression, cls: HirClass) -> bool:
        """Delegate same-name constructor checking to the session-owned class assignment analyzer."""

        return self._semantic_session.class_assign_analyzer.is_constructor_for_class(
            expr, cls
        )

    def _class_for_assign_target(self, typ: HirType | None) -> HirClass | None:
        """Delegate class resolution to the session-owned class assignment analyzer."""

        return self._semantic_session.class_assign_analyzer.class_for_assign_target(typ)

    @property
    def constructor_classes(self) -> dict[str, HirClass]:
        """Provide the current module's class index for the constructor analyzer."""

        return self._classes

    def storage_constructor_type(self, typ: HirType) -> HirType:
        """Resolve the storage context for the constructor analyzer."""

        return self._storage_type_context(typ)

    def infer_constructor_expr(self, expr: HirExpression) -> None:
        """Infer an expression for the constructor analyzer."""

        self._infer_expr(expr)

    def resolve_constructor_type(self, typ: HirType | None) -> HirType | None:
        """Resolve a type for the constructor analyzer."""

        return self._resolve_type(typ)

    def is_constructor_lvalue(self, expr: HirExpression) -> bool:
        """Check target writability for the constructor analyzer."""

        return self._is_lvalue_expr(expr)

    def is_constructor_readonly(self, expr: HirExpression) -> bool:
        """Check target read-only status for the constructor analyzer."""

        return self._is_readonly_expr(expr)

    def ensure_concrete_constructor_class(self, cls: HirClass, context: str) -> None:
        """Validate class instantiability for the constructor analyzer."""

        self._ensure_concrete_class(cls, context)

    def expand_constructor_kw_star_args(
        self, expr: HirCall | HirGenericClassConsExpr
    ) -> None:
        """Expand static kw-star arguments for the constructor analyzer."""

        self._expand_kw_star_call_args(expr)

    def expand_runtime_constructor_kw_star_args(
        self, expr: HirCall, target: HirFunction, *, skip_self: bool = False
    ) -> None:
        """Expand runtime kw-star arguments for the constructor analyzer."""

        self._expand_runtime_kw_star_call_args_for_function(
            expr, target, skip_self=skip_self
        )

    def infer_and_coerce_constructor_child(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Infer and apply coercion to child elements for the constructor analyzer."""

        return self._infer_and_coerce_storage_child(expr, expected_type)

    def infer_constructor_function(
        self, func: HirFunction, owner_class: HirClass | None = None
    ) -> None:
        """Infer the constructor function for the constructor analyzer."""

        self._infer_function_with_owner_class(func, owner_class)

    def check_constructor_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check the array placement type for the constructor analyzer."""

        self._check_assignable(declared, inferred)

    def check_constructor_kwargs(self, func: HirFunction, call: HirCall) -> None:
        """Validate keyword arguments for the constructor analyzer."""

        self._check_call_kwargs(func, call)

    def check_constructor_numeric_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Validate explicit numeric conversions for the constructor analyzer."""

        self._check_explicit_numeric_conversion_assignable(declared, inferred)

    def coerce_constructor_argument(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None = None,
    ) -> HirExpression:
        """Coerce constructor arguments for the constructor analyzer."""

        return self._coerce_argument_for_param(
            arg, param, generic_params=generic_params
        )

    def function_has_constructor_class_constraints(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Check class constraints for the constructor analyzer."""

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
        """Monomorphize class constraints for the constructor analyzer."""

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
        """Preserve constructor resolution entry point for other HIR features."""

        return self._semantic_session.constructor_analyzer.resolve_constructor_for_expr(
            cls, class_name, expr
        )

    def resolve_constructor_array_size(self, size: object) -> int | str | None:
        """Resolve array sizes for the constructor analyzer."""

        return self._resolve_array_size(size)

    def single_constructor_candidate(self, target: HirClass) -> HirFunction | None:
        """Select a single constructor candidate for the constructor analyzer."""

        return self._single_constructor_candidate(target)

    def _infer_new_expr(self, expr: HirNewExpr) -> None:
        """Delegate new inference to the session-owned constructor analyzer."""

        self._semantic_session.constructor_analyzer.infer_new_expr(expr)

    def _infer_placement_new_expr(self, expr: HirNewExpr, target_type: HirType) -> None:
        """Delegate placement new inference to the session-owned constructor analyzer."""

        self._semantic_session.constructor_analyzer.infer_placement_new_expr(
            expr, target_type
        )

    def _infer_placement_new_array_expr(
        self, expr: HirNewExpr, target_type: HirArrayType
    ) -> None:
        """Delegate array placement new inference to the session-owned constructor analyzer."""

        self._semantic_session.constructor_analyzer.infer_placement_new_array_expr(
            expr, target_type
        )

    def _resolve_constructor(
        self, cls: HirClass, class_name: str, expr: HirCall | HirNewExpr
    ) -> HirFunction | None:
        """Delegate constructor resolution to the session-owned constructor analyzer."""

        return self._semantic_session.constructor_analyzer.resolve_constructor_for_expr(
            cls, class_name, expr
        )

    def _infer_new_array_expr(
        self, expr: HirNewExpr, target_type: HirArrayType
    ) -> None:
        """Delegate array construction inference to the session-owned constructor analyzer."""

        self._semantic_session.constructor_analyzer.infer_new_array_expr(
            expr, target_type
        )

    def resolve_tuple_element_type(self, typ: HirType) -> HirType | None:
        """Resolve element types for the tuple analyzer."""

        return self._resolve_type(typ)

    def check_tuple_element_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check element assignment compatibility for the tuple analyzer."""

        self._check_assignable(declared, inferred)

    def _tuple_homogeneous_lvalue_type(self, typ: HirTupleType) -> HirType | None:
        """Delegate lvalue homogeneity handling to the session-owned tuple analyzer."""

        return self._semantic_session.tuple_type_analyzer.homogeneous_lvalue_type(typ)

    def _homogeneous_tuple_value_type(self, typ: HirTupleType) -> HirType:
        """Delegate tuple value type handling to the session-owned tuple analyzer."""

        return self._semantic_session.tuple_type_analyzer.homogeneous_value_type(typ)

    def _tuple_iter_value_type(self, typ: HirTupleType) -> HirType:
        """Delegate iterator value type handling to the session-owned tuple analyzer."""

        return self._semantic_session.tuple_type_analyzer.iter_value_type(typ)

    def _make_tuple_variant_type(self, typ: HirTupleType) -> HirType:
        """Preserve compatibility entry point for tuple variant types."""

        return HirVariantType(members=list(typ.elements))

    def resolve_variant_target_type(self, typ: HirType) -> HirType | None:
        """Resolve target types for the variant target analyzer."""

        return self._resolve_type(typ)

    @override
    def _is_variant_target(self, typ: HirType) -> bool:
        """Delegate variant target checking to the session-owned analyzer."""

        return self._semantic_session.variant_target_analyzer.is_variant_target(typ)

    @override
    def _variant_target_type(self, typ: HirType) -> HirVariantType:
        """Delegate variant target normalization to the session-owned analyzer."""

        return self._semantic_session.variant_target_analyzer.target_type(typ)

    def check_variant_member_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check member assignability for the variant target analyzer."""

        self._check_assignable(declared, inferred)

    @override
    def _select_variant_member(
        self, variant_type: HirType, value_type: HirType
    ) -> int | None:
        """Delegate variant member selection to the session-owned analyzer."""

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
        """Delegate recursive storage context conversion to the session-owned analyzer."""

        return self._semantic_session.variant_target_analyzer.storage_type_context(typ)

    def coerce_variant_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Provide argument coercion for the variant target analyzer."""

        return self._coerce_argument_expr(expr, expected_type)

    def resolve_variant_array_size(self, size: object) -> int | str | None:
        """Resolve array sizes for the variant target analyzer."""

        return self._resolve_array_size(size)

    def check_variant_hashable_runtime_type(self, typ: HirType, role: str) -> None:
        """Check container key/element hashability for the variant target analyzer."""

        self._check_hashable_runtime_type(typ, role)

    def infer_variant_expr(self, expr: HirExpression) -> None:
        """Provide expression inference for the variant target analyzer."""

        self._infer_expr(expr)

    def coerce_variant_type_object_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Preserve narrow host entry point for subsequent variant type-object coercion."""

        return self._coerce_type_object_value(expr, expected_type)

    def coerce_variant_member_type_object_value(
        self, expr: HirExpression, expected_type: HirTypeObjectType
    ) -> HirExpression:
        """Convert a class alias value by a single variant type-object member."""

        return self._coerce_type_object_value(expr, expected_type)

    def bind_variant_cref_argument(
        self, expr: HirExpression, expected_type: HirCrefType
    ) -> HirExpression:
        """Preserve narrow host entry point for subsequent variant cref coercion."""

        return self._bind_cref_argument(expr, expected_type)

    def check_variant_assignable(self, declared: HirType, inferred: HirType) -> None:
        """Check full target assignability for the variant box analyzer."""

        self._check_assignable(declared, inferred)

    @property
    def variant_classes(self) -> dict[str, HirClass]:
        """Provide the current module class index for the variant method analyzer."""

        return self._classes

    def coerce_variant_call_args(
        self, call: HirCall, func: HirFunction, *, skip_self: bool = False
    ) -> None:
        """Provide call argument coercion for the variant method analyzer."""

        self._coerce_call_args(call, func, skip_self=skip_self)

    def check_variant_call_kwargs(self, func: HirFunction, call: HirCall) -> None:
        """Validate call kwargs for the variant method analyzer."""

        self._check_call_kwargs(func, call)

    def check_variant_interface_call_args(
        self, call: HirCall, func: HirFunction
    ) -> None:
        """Validate closed interface ABI parameters for the variant method analyzer."""

        self._check_interface_call_args_closed_abi(call, func)

    def resolve_variant_method_by_call(
        self, cls: HirClass, method_name: str, call: HirCall
    ) -> HirFunction | None:
        """Resolve regular member methods for the variant method analyzer."""

        return self._resolve_method_by_call(cls, method_name, call)

    @override
    def _coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Delegate recursive storage value coercion to the session-owned analyzer."""

        return self._semantic_session.variant_target_analyzer.coerce_storage_value(
            expr, expected_type
        )

    @override
    def _infer_storage_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Delegate storage expression inference and coercion to the session-owned analyzer."""

        return self._semantic_session.variant_target_analyzer.infer_storage_expr(
            expr, expected_type
        )

    def _infer_and_coerce_storage_child(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Delegate handling of a storage child to the session-owned analyzer."""

        return self._semantic_session.variant_target_analyzer.infer_and_coerce_storage_child(
            expr, expected_type
        )

    @override
    def _box_variant_expr(
        self, target_type: HirType, value: HirExpression
    ) -> HirVariantConsExpr:
        """Delegate wrapping of a variant expression to the session-owned analyzer."""

        return self._semantic_session.variant_target_analyzer.box_expr(
            target_type, value
        )

    def _coerce_selected_ref_like_variant_member(
        self, expr: HirVariantConsExpr
    ) -> None:
        """Delegate adjusting a ref-like variant member to the session-owned analyzer."""

        self._semantic_session.variant_target_analyzer.coerce_selected_ref_like_variant_member(
            expr
        )

    def _resolve_variant_method_call(
        self, expr: HirCall, obj_type: HirType | None
    ) -> list[tuple[int, HirType, HirFunction]] | None:
        """Delegate resolving a variant method call to the session-owned analyzer."""

        return self._semantic_session.variant_target_analyzer.resolve_method_call(
            expr, obj_type
        )

    @property
    def operator_classes(self) -> dict[str, HirClass]:
        """Provide the current module class index for the operator analyzer."""

        return self._classes

    def resolve_operator_type(self, typ: HirType | None) -> HirType | None:
        """Resolve operand types for the operator analyzer."""

        return self._resolve_type(typ)

    def infer_operator_expr(self, expr: HirExpression) -> None:
        """Provide expression inference for the operator analyzer."""

        self._infer_expr(expr)

    def check_operator_assignable(self, declared: HirType, inferred: HirType) -> None:
        """Provide assignment compatibility checking for the operator analyzer."""

        self._check_assignable(declared, inferred)

    def callable_params(
        self, func: HirFunction, *, param_offset: int = 0
    ) -> list[HirParam]:
        """Provide a parameter list view for the operator analyzer."""

        return self._callable_params(func, param_offset=param_offset)

    def coerce_operator_argument_for_param(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: Sequence[HirGenericParam] | None = None,
    ) -> HirExpression:
        """Provide argument coercion for the operator analyzer."""

        return self._coerce_argument_for_param(
            arg,
            param,
            generic_params=list(generic_params) if generic_params is not None else None,
        )

    def function_has_class_constraint_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Query generic class constraints for the operator analyzer."""

        return self._function_has_class_constraint_params(func, skip_self=skip_self)

    def infer_operator_function_with_owner(
        self, func: HirFunction, owner_class: HirClass | None = None
    ) -> None:
        """Infer the selected operator function for the operator analyzer."""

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
        """Provide class constraint specialization for the operator analyzer."""

        return self._monomorphize_class_constraint_params(
            func,
            args,
            kwargs,
            skip_self=skip_self,
            owner_class=owner_class,
        )

    def class_interface_target_has_surface(self, typ: HirType) -> bool:
        """Query the interface surface for the operator analyzer."""

        return self._class_interface_target_has_surface(typ)

    def _resolve_operator_overload(self, expr: HirBinOp) -> HirFunction | None:
        """Delegate operator overload resolution to the session-owned analyzer."""

        return self._semantic_session.operator_analyzer.resolve_overload(expr)

    def _complete_operator_args(
        self, expr: HirBinOp, func: HirFunction
    ) -> list[HirExpression]:
        """Delegate filling in operator arguments to the session-owned analyzer."""

        return self._semantic_session.operator_analyzer.complete_args(expr, func)

    def _operator_overload_has_closed_class_params(
        self, func: HirFunction, args: list[HirExpression]
    ) -> bool:
        """Delegate checking closed class parameters to the session-owned analyzer."""

        return (
            self._semantic_session.operator_analyzer.overload_has_closed_class_params(
                func, args
            )
        )

    def _class_for_operator_receiver(self, typ: HirType | None) -> HirClass | None:
        """Delegate looking up the operator receiver class to the session-owned analyzer."""

        return self._semantic_session.operator_analyzer.class_for_receiver(typ)

    def _operator_method_name(self, op: str) -> str | None:
        """Delegate looking up the operator method name to the session-owned analyzer."""

        return self._semantic_session.operator_analyzer.method_name(op)

    def check_explicit_protocol_impls(self, cls: HirClass) -> None:
        """Check protocols explicitly implemented by a class declaration."""

        self._check_explicit_protocol_impls(cls)

    def monomorphized_function_count(self) -> int:
        """Return the number of pending monomorphized functions to append."""

        return len(self._mono_instances)

    def monomorphized_function_at(self, index: int) -> HirFunction:
        """Return the pending monomorphized function at the specified index."""

        return self._mono_instances[index]

    def infer_monomorphized_function(self, func: HirFunction) -> None:
        """Infer a newly added monomorphized function."""

        self._infer_function(func)

    def _reset_inference_session(self, module: HirModule) -> None:
        """Reset the mutable session state for a module inference pass."""

        self._semantic_session.reset(module)

    def _infer_decl(self, node: HirNode) -> None:
        self._semantic_session.run_declaration(node)

    @override
    def _resolve_type_alias(self, alias: HirTypeAlias) -> None:
        self._semantic_session.type_alias_analyzer.resolve(alias)

    def _resolve_required_type(self, typ: HirType) -> HirType:
        """Resolve a type node already confirmed non-null in the semantic phase."""

        resolved = self._type_check_analyzer.resolve_type(typ)
        if resolved is None:
            raise TypeError("required HIR type resolved to None")
        return resolved

    def _attach_type_alias_constructor_metadata(self, alias: HirTypeAlias) -> None:
        """Preserve generic class constructor template metadata for type aliases."""

        attach_type_alias_constructor_metadata(alias, self._classes)
