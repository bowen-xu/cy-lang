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
    append_monomorphized_functions,
    infer_module_declarations,
    prepare_module_bindings,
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
from cyc.hir.semantic_analysis.type_inference_session import TypeInferenceModuleSession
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
    _module_session: TypeInferenceModuleSession

    def __init__(self) -> None:
        self._module_session = TypeInferenceModuleSession()
        self._type_error_cls: type[Exception] = TypeInferError
        self._assigned: set[str] = set()  # definitely assigned variables
        self._deleted_refs: set[str] = set()  # definitely deleted ref variables
        self._destructor_local_constructor_receivers: set[str] = set()
        self._destructor_self_ref_receivers: set[str] = set()
        self._allow_builtin_exception_constructor_call: bool = False
        self._allow_destructor_exception_constructor_call: bool = False
        self._generic_class_instances: dict[GenericClassInstanceKey, HirClass] = {}
        self._mono_instances: list[
            HirFunction
        ] = []  # monomorphized functions to register
        self._current_return_type: HirType | None = None
        self._current_return_constraint_type: HirType | None = None
        self._current_return_closed_abi: bool = False
        self._infer_current_return_type: bool = False
        self._infer_current_return_none_seen: bool = False
        self._current_class: HirClass | None = None
        self._current_function: HirFunction | None = None
        self._const_method_self: bool = False
        self._current_generic_params: list[HirGenericParam] = []
        self._inferred_functions: set[int] = set()
        self._inferring_functions: set[int] = set()
        self._inferred_classes: set[int] = set()
        self._inferring_classes: set[int] = set()
        self._inferred_protocols: set[int] = set()
        self._inferring_protocols: set[int] = set()
        self._except_depth: int = 0
        self._match_narrowing_stack: list[dict[str, HirType]] = []
        self._unpack_temp_counter: int = 0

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
        prepare_module_bindings(self, module)
        infer_module_declarations(self, module)
        self._cache_protocol_runtime_classes()
        append_monomorphized_functions(self, module)
        return module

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

        self._assigned = set()
        self._deleted_refs = set()
        self._destructor_local_constructor_receivers = set()
        self._destructor_self_ref_receivers = set()
        self._mono_instances = []
        self._generic_class_instances = {}
        self._module_session.reset(module)
        self._current_function = None
        self._const_method_self = False
        self._inferred_functions = set()
        self._inferring_functions = set()
        self._inferred_classes = set()
        self._inferring_classes = set()
        self._inferred_protocols = set()
        self._inferring_protocols = set()
        self._except_depth = 0
        self._match_narrowing_stack = []
        self._unpack_temp_counter = 0
        self._infer_current_return_none_seen = False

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

    def _attach_type_alias_constructor_metadata(self, alias: HirTypeAlias) -> None:
        """为类型别名保留泛型类构造器模板元数据。"""

        attach_type_alias_constructor_metadata(alias, self._classes)
