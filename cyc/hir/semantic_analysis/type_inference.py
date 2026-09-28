"""HIR type inference and type checking."""

from typing import ClassVar

from cyc.grounding.grounding_space import GroundingSpace, grounding_for_module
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
from cyc.hir.semantic_analysis.operator_calls import OperatorInferenceMixin
from cyc.hir.semantic_analysis.protocol import ProtocolInferenceMixin
from cyc.hir.semantic_analysis.refs import CrefTypeSupportMixin
from cyc.hir.semantic_analysis.statements import StatementInferenceMixin
from cyc.hir.semantic_analysis.tuple_types import TupleTypeSupportMixin
from cyc.hir.semantic_analysis.type_alias_inference import (
    attach_type_alias_constructor_metadata,
    collect_class_bindings,
    collect_protocol_bindings,
    collect_type_alias_bindings,
    resolve_type_alias,
)
from cyc.hir.semantic_analysis.type_checks import TypeCheckSupportMixin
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

    def __init__(self) -> None:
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
        self._classes: dict[str, HirClass] = {}
        self._class_aliases: dict[str, HirClass] = {}
        self._type_aliases: dict[str, HirType] = {}
        self._resolving_type_aliases: set[str] = set()
        self._grounding: GroundingSpace = grounding_for_module(None)
        self._module: HirModule | None = None
        self._module_assigned: set[str] = set()
        self._current_class: HirClass | None = None
        self._current_function: HirFunction | None = None
        self._const_method_self: bool = False
        self._protocols: dict[str, HirProtocol] = {}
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
        self._prepare_module_bindings(module)
        self._infer_module_declarations(module)
        self._cache_protocol_runtime_classes()
        self._append_monomorphized_functions(module)
        return module

    def _infer_module_declarations(self, module: HirModule) -> None:
        """按声明顺序完成模块级别的类型别名、声明和协议检查。"""

        for decl in module.declarations:
            if isinstance(decl, HirVarDecl):
                self._assigned.add(decl.name)
            elif isinstance(decl, HirTypeAlias):
                self._resolve_type_alias(decl)
        for decl in module.declarations:
            self._infer_decl(decl)
        for decl in module.declarations:
            if isinstance(decl, HirClass):
                self._check_explicit_protocol_impls(decl)

    def _append_monomorphized_functions(self, module: HirModule) -> None:
        """推断新增单态化函数并按稳定顺序追加到模块声明。"""

        # Register and infer monomorphized instances. Some instances are created
        # for callable runtime dispatch rather than direct call sites, so no
        # caller inference pass will otherwise force their bodies.
        index = 0
        while index < len(self._mono_instances):
            func = self._mono_instances[index]
            self._infer_function(func)
            if func.name not in [
                d.name
                for d in module.declarations
                if isinstance(
                    d,
                    (HirClass, HirFunction, HirProtocol, HirTypeAlias, HirVarDecl),
                )
            ]:
                module.declarations.append(func)
            index += 1

    def _reset_inference_session(self, module: HirModule) -> None:
        """重置一次模块推断的可变 session 状态。"""

        self._assigned = set()
        self._deleted_refs = set()
        self._destructor_local_constructor_receivers = set()
        self._destructor_self_ref_receivers = set()
        self._mono_instances = []
        self._generic_class_instances = {}
        self._module = module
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

    def _prepare_module_bindings(self, module: HirModule) -> None:
        """收集模块级类型、协议、别名和已初始化名称。"""

        self._classes = collect_class_bindings(module)
        self._class_aliases = {}
        self._type_aliases = collect_type_alias_bindings(module)
        self._resolving_type_aliases = set()
        self._protocols = collect_protocol_bindings(module)
        self._grounding = grounding_for_module(module.name)
        self._module_assigned = {
            decl.name for decl in module.declarations if isinstance(decl, HirVarDecl)
        }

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
