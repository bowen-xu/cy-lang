"""HIR type inference and type checking."""

from typing import ClassVar, override

from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.candidate_outcomes import CandidateMismatch
from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirGenericParam,
    HirModule,
    HirNode,
    HirProtocol,
    HirType,
    HirTypeAlias,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.builtin_calls import BuiltinCallInferenceMixin
from cyc.hir.semantic_analysis.call_contract import GenericClassInstanceKey
from cyc.hir.semantic_analysis.call_expressions import CallExpressionInferenceMixin
from cyc.hir.semantic_analysis.calls import CallInferenceMixin
from cyc.hir.semantic_analysis.class_assign import ClassAssignInferenceMixin
from cyc.hir.semantic_analysis.classes import ClassInferenceMixin
from cyc.hir.semantic_analysis.constructors import ConstructorInferenceMixin
from cyc.hir.semantic_analysis.exceptions import ExceptionInferenceMixin
from cyc.hir.semantic_analysis.expression_forms import ExpressionFormInferenceMixin
from cyc.hir.semantic_analysis.expressions import ExpressionInferenceMixin
from cyc.hir.semantic_analysis.flow import FlowInferenceMixin
from cyc.hir.semantic_analysis.function_context import FunctionInferenceMixin
from cyc.hir.semantic_analysis.loops import LoopInferenceMixin
from cyc.hir.semantic_analysis.match_flow import MatchFlowInferenceMixin
from cyc.hir.semantic_analysis.module_inference import (
    ModuleInferenceOrchestrator,
)
from cyc.hir.semantic_analysis.operator_calls import OperatorInferenceMixin
from cyc.hir.semantic_analysis.protocol import ProtocolInferenceMixin
from cyc.hir.semantic_analysis.refs import CrefTypeSupportMixin
from cyc.hir.semantic_analysis.statements import StatementInferenceMixin
from cyc.hir.semantic_analysis.tuple_types import TupleTypeSupportMixin
from cyc.hir.semantic_analysis.type_alias_inference import (
    attach_type_alias_constructor_metadata,
    resolve_type_alias,
)
from cyc.hir.semantic_analysis.type_checks import TypeCheckSupportMixin
from cyc.hir.semantic_analysis.type_inference_session import (
    TypeInferenceModuleSession,
    TypeInferenceSession,
    TypeInferenceState,
)
from cyc.hir.semantic_analysis.variables import VariableInferenceMixin
from cyc.hir.semantic_analysis.variant import VariantTypeSupportMixin

__all__: list[str] = ["TypeInferError", "TypeInferrer"]


class TypeInferError(CandidateMismatch):
    """表示 HIR 类型推断或约束检查失败。"""

    def __init__(self, msg: str) -> None:
        super().__init__(f"Type error: {msg}")


class TypeInferrer(
    BuiltinCallInferenceMixin,
    CallExpressionInferenceMixin,
    CallInferenceMixin,
    ClassAssignInferenceMixin,
    ClassInferenceMixin,
    ConstructorInferenceMixin,
    CrefTypeSupportMixin,
    ExceptionInferenceMixin,
    ExpressionFormInferenceMixin,
    ExpressionInferenceMixin,
    FlowInferenceMixin,
    MatchFlowInferenceMixin,
    FunctionInferenceMixin,
    LoopInferenceMixin,
    OperatorInferenceMixin,
    ProtocolInferenceMixin,
    StatementInferenceMixin,
    TupleTypeSupportMixin,
    VariantTypeSupportMixin,
    VariableInferenceMixin,
    TypeCheckSupportMixin,
):
    """Infers types for all expressions and validates type constraints.

    Walks the HIR in post-order, computing types bottom-up.
    Also performs definite assignment analysis.
    """

    # Type promotion for binary ops (simplified)
    _BINOP_RESULT: ClassVar[dict[tuple[str, str], PrimitiveKind]] = {
        ("int64", "int64"): PrimitiveKind.INT64,
        ("int64", "float64"): PrimitiveKind.FLOAT64,
        ("float64", "int64"): PrimitiveKind.FLOAT64,
        ("float64", "float64"): PrimitiveKind.FLOAT64,
        ("bool", "bool"): PrimitiveKind.BOOL,
        ("str", "str"): PrimitiveKind.STR,
    }

    _COMPARE_RESULT: ClassVar[PrimitiveKind] = PrimitiveKind.BOOL
    _session: TypeInferenceSession
    _module_orchestrator: ModuleInferenceOrchestrator

    def __init__(self) -> None:
        self._session = TypeInferenceSession()
        self._module_orchestrator = ModuleInferenceOrchestrator(self)
        self._type_error_cls: type[Exception] = TypeInferError

    @property
    def _module_session(self) -> TypeInferenceModuleSession:
        """返回当前 semantic session 的模块级状态。"""

        return self._session.module

    @_module_session.setter
    def _module_session(self, value: TypeInferenceModuleSession) -> None:
        self._session.module = value

    @property
    def _state(self) -> TypeInferenceState:
        """返回当前 semantic session 的函数级状态。"""

        return self._session.state

    @_state.setter
    def _state(self, value: TypeInferenceState) -> None:
        self._session.state = value

    @property
    @override
    def _assigned(self) -> set[str]:
        return self._state.assigned

    @_assigned.setter
    def _assigned(self, value: set[str]) -> None:
        self._state.assigned = value

    @property
    @override
    def _deleted_refs(self) -> set[str]:
        return self._state.deleted_refs

    @_deleted_refs.setter
    def _deleted_refs(self, value: set[str]) -> None:
        self._state.deleted_refs = value

    @property
    @override
    def _destructor_local_constructor_receivers(self) -> set[str]:
        return self._state.destructor_local_constructor_receivers

    @_destructor_local_constructor_receivers.setter
    def _destructor_local_constructor_receivers(self, value: set[str]) -> None:
        self._state.destructor_local_constructor_receivers = value

    @property
    @override
    def _destructor_self_ref_receivers(self) -> set[str]:
        return self._state.destructor_self_ref_receivers

    @_destructor_self_ref_receivers.setter
    def _destructor_self_ref_receivers(self, value: set[str]) -> None:
        self._state.destructor_self_ref_receivers = value

    @property
    @override
    def _allow_builtin_exception_constructor_call(self) -> bool:
        return self._state.allow_builtin_exception_constructor_call

    @_allow_builtin_exception_constructor_call.setter
    def _allow_builtin_exception_constructor_call(self, value: bool) -> None:
        self._state.allow_builtin_exception_constructor_call = value

    @property
    @override
    def _allow_destructor_exception_constructor_call(self) -> bool:
        return self._state.allow_destructor_exception_constructor_call

    @_allow_destructor_exception_constructor_call.setter
    def _allow_destructor_exception_constructor_call(self, value: bool) -> None:
        self._state.allow_destructor_exception_constructor_call = value

    @property
    @override
    def _generic_class_instances(self) -> dict[GenericClassInstanceKey, HirClass]:
        return self._state.generic_class_instances

    @_generic_class_instances.setter
    def _generic_class_instances(
        self, value: dict[GenericClassInstanceKey, HirClass]
    ) -> None:
        self._state.generic_class_instances = value

    @property
    @override
    def _mono_instances(self) -> list[HirFunction]:
        return self._state.mono_instances

    @_mono_instances.setter
    def _mono_instances(self, value: list[HirFunction]) -> None:
        self._state.mono_instances = value

    @property
    @override
    def _current_return_type(self) -> HirType | None:
        return self._state.current_return_type

    @_current_return_type.setter
    def _current_return_type(self, value: HirType | None) -> None:
        self._state.current_return_type = value

    @property
    @override
    def _current_return_constraint_type(self) -> HirType | None:
        return self._state.current_return_constraint_type

    @_current_return_constraint_type.setter
    def _current_return_constraint_type(self, value: HirType | None) -> None:
        self._state.current_return_constraint_type = value

    @property
    @override
    def _current_return_closed_abi(self) -> bool:
        return self._state.current_return_closed_abi

    @_current_return_closed_abi.setter
    def _current_return_closed_abi(self, value: bool) -> None:
        self._state.current_return_closed_abi = value

    @property
    @override
    def _infer_current_return_type(self) -> bool:
        return self._state.infer_current_return_type

    @_infer_current_return_type.setter
    def _infer_current_return_type(self, value: bool) -> None:
        self._state.infer_current_return_type = value

    @property
    @override
    def _infer_current_return_none_seen(self) -> bool:
        return self._state.infer_current_return_none_seen

    @_infer_current_return_none_seen.setter
    def _infer_current_return_none_seen(self, value: bool) -> None:
        self._state.infer_current_return_none_seen = value

    @property
    @override
    def _current_class(self) -> HirClass | None:
        return self._state.current_class

    @_current_class.setter
    def _current_class(self, value: HirClass | None) -> None:
        self._state.current_class = value

    @property
    @override
    def _current_function(self) -> HirFunction | None:
        return self._state.current_function

    @_current_function.setter
    def _current_function(self, value: HirFunction | None) -> None:
        self._state.current_function = value

    @property
    @override
    def _const_method_self(self) -> bool:
        return self._state.const_method_self

    @_const_method_self.setter
    def _const_method_self(self, value: bool) -> None:
        self._state.const_method_self = value

    @property
    @override
    def _current_generic_params(self) -> list[HirGenericParam]:
        return self._state.current_generic_params

    @_current_generic_params.setter
    def _current_generic_params(self, value: list[HirGenericParam]) -> None:
        self._state.current_generic_params = value

    @property
    @override
    def _inferred_functions(self) -> set[int]:
        return self._state.inferred_functions

    @_inferred_functions.setter
    def _inferred_functions(self, value: set[int]) -> None:
        self._state.inferred_functions = value

    @property
    @override
    def _inferring_functions(self) -> set[int]:
        return self._state.inferring_functions

    @_inferring_functions.setter
    def _inferring_functions(self, value: set[int]) -> None:
        self._state.inferring_functions = value

    @property
    @override
    def _inferred_classes(self) -> set[int]:
        return self._state.inferred_classes

    @_inferred_classes.setter
    def _inferred_classes(self, value: set[int]) -> None:
        self._state.inferred_classes = value

    @property
    @override
    def _inferring_classes(self) -> set[int]:
        return self._state.inferring_classes

    @_inferring_classes.setter
    def _inferring_classes(self, value: set[int]) -> None:
        self._state.inferring_classes = value

    @property
    @override
    def _inferred_protocols(self) -> set[int]:
        return self._state.inferred_protocols

    @_inferred_protocols.setter
    def _inferred_protocols(self, value: set[int]) -> None:
        self._state.inferred_protocols = value

    @property
    @override
    def _inferring_protocols(self) -> set[int]:
        return self._state.inferring_protocols

    @_inferring_protocols.setter
    def _inferring_protocols(self, value: set[int]) -> None:
        self._state.inferring_protocols = value

    @property
    @override
    def _except_depth(self) -> int:
        return self._state.except_depth

    @_except_depth.setter
    def _except_depth(self, value: int) -> None:
        self._state.except_depth = value

    @property
    @override
    def _match_narrowing_stack(self) -> list[dict[str, HirType]]:
        return self._state.match_narrowing_stack

    @_match_narrowing_stack.setter
    def _match_narrowing_stack(self, value: list[dict[str, HirType]]) -> None:
        self._state.match_narrowing_stack = value

    @property
    @override
    def _unpack_temp_counter(self) -> int:
        return self._state.unpack_temp_counter

    @_unpack_temp_counter.setter
    def _unpack_temp_counter(self, value: int) -> None:
        self._state.unpack_temp_counter = value

    # 属性实现静态 host 的可写字段契约，避免 session owner 被 MRO 字段遮蔽。
    @property
    @override
    def _module(self) -> HirModule | None:
        """返回当前模块。"""

        return self._module_session.module

    @_module.setter
    def _module(self, value: HirModule | None) -> None:
        self._module_session.module = value

    @property
    @override
    def _classes(self) -> dict[str, HirClass]:
        """返回当前模块的类索引。"""

        return self._module_session.classes

    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None:
        self._module_session.classes = value

    @override
    def _replace_class_bindings(
        self, classes: dict[str, HirClass]
    ) -> dict[str, HirClass]:
        """替换当前类索引并返回旧值，用于受控的 witness lookup。"""

        original = self._module_session.classes
        self._module_session.classes = classes
        return original

    @property
    @override
    def _class_aliases(self) -> dict[str, HirClass]:
        """返回当前模块的类别名索引。"""

        return self._module_session.class_aliases

    @_class_aliases.setter
    def _class_aliases(self, value: dict[str, HirClass]) -> None:
        self._module_session.class_aliases = value

    @property
    @override
    def _type_aliases(self) -> dict[str, HirType]:
        """返回当前模块的类型别名索引。"""

        return self._module_session.type_aliases

    @_type_aliases.setter
    def _type_aliases(self, value: dict[str, HirType]) -> None:
        self._module_session.type_aliases = value

    @property
    @override
    def _protocols(self) -> dict[str, HirProtocol]:
        """返回当前模块的协议索引。"""

        return self._module_session.protocols

    @_protocols.setter
    def _protocols(self, value: dict[str, HirProtocol]) -> None:
        self._module_session.protocols = value

    @property
    @override
    def _resolving_type_aliases(self) -> set[str]:
        """返回正在解析的类型别名集合。"""

        return self._module_session.resolving_type_aliases

    @_resolving_type_aliases.setter
    def _resolving_type_aliases(self, value: set[str]) -> None:
        self._module_session.resolving_type_aliases = value

    @property
    @override
    def _module_assigned(self) -> set[str]:
        """返回模块级确定赋值名称集合。"""

        return self._module_session.module_assigned

    @_module_assigned.setter
    def _module_assigned(self, value: set[str]) -> None:
        self._module_session.module_assigned = value

    @property
    @override
    def _grounding(self) -> GroundingSpace:
        """返回当前模块的 grounding 空间。"""

        return self._module_session.grounding

    @_grounding.setter
    def _grounding(self, value: GroundingSpace) -> None:
        self._module_session.grounding = value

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
        return self._module_orchestrator.run(module)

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

        self._resolve_type_alias(alias)

    def infer_module_declaration(self, node: HirNode) -> None:
        """推断一个模块级声明。"""

        self._infer_decl(node)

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

        self._session.reset(module)

    def _infer_decl(self, node: HirNode) -> None:
        if isinstance(node, HirFunction):
            self._infer_function(node)
        elif isinstance(node, HirClass):
            self._infer_class(node)
        elif isinstance(node, HirProtocol):
            self._infer_protocol(node)
        elif isinstance(node, HirVarDecl):
            self._infer_var_decl(node)
        elif isinstance(node, HirTypeAlias):
            pass

    @override
    def _resolve_type_alias(self, alias: HirTypeAlias) -> None:
        resolve_type_alias(
            alias,
            classes=self._classes,
            protocols=self._protocols,
            type_aliases=self._type_aliases,
            type_error_cls=self._type_error_cls,
            storage_type_context=self._storage_type_context,
            resolve_type=self._resolve_required_type,
        )

    def _resolve_required_type(self, typ: HirType) -> HirType:
        """解析语义阶段已经确认非空的类型节点。"""

        resolved = self._resolve_type(typ)
        if resolved is None:
            raise TypeError("required HIR type resolved to None")
        return resolved

    @override
    def _attach_type_alias_constructor_metadata(self, alias: HirTypeAlias) -> None:
        """为类型别名保留泛型类构造器模板元数据。"""

        attach_type_alias_constructor_metadata(alias, self._classes)
