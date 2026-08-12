"""HIR type inference and type checking."""

import copy
from typing import ClassVar

from cyc.grounding.grounding_space import GroundingSpace, grounding_for_module
from cyc.hir.candidate_outcomes import CandidateMismatch
from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFunction,
    HirFuncType,
    HirGenericClassType,
    HirGenericParam,
    HirIListType,
    HirListType,
    HirModule,
    HirNode,
    HirProtocol,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirTypeObjectType,
    HirUnionType,
    HirVarDecl,
    HirVariantType,
    HirVrefType,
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
    _type_error_cls: ClassVar[type[TypeInferError]] = TypeInferError

    def __init__(self) -> None:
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
        self._current_return_closed_abi = False
        self._infer_current_return_type = False
        self._infer_current_return_none_seen = False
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
        self._except_depth = 0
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
        self._classes = self._collect_class_bindings(module)
        self._class_aliases = {}
        self._type_aliases = self._collect_type_alias_bindings(module)
        self._resolving_type_aliases = set()
        self._protocols = self._collect_protocol_bindings(module)
        self._grounding = grounding_for_module(module.name)
        self._module_assigned = {
            decl.name for decl in module.declarations if isinstance(decl, HirVarDecl)
        }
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
        self._cache_protocol_runtime_classes()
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
        return module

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

    def _collect_class_bindings(self, module: HirModule) -> dict[str, HirClass]:
        bindings = {
            decl.name: decl
            for decl in module.declarations
            if isinstance(decl, HirClass)
        }
        scope = module.scope
        if scope is not None:
            for name, decl in scope.symbols.items():
                if isinstance(decl, HirClass):
                    bindings.setdefault(name, decl)
        return bindings

    def _collect_protocol_bindings(self, module: HirModule) -> dict[str, HirProtocol]:
        bindings = {
            decl.name: decl
            for decl in module.declarations
            if isinstance(decl, HirProtocol)
        }
        scope = module.scope
        if scope is not None:
            for name, decl in scope.symbols.items():
                if isinstance(decl, HirProtocol):
                    bindings.setdefault(name, decl)
        return bindings

    def _collect_type_alias_bindings(self, module: HirModule) -> dict[str, HirType]:
        scope = module.scope
        if scope is None:
            return {
                decl.name: decl.target_type
                for decl in module.declarations
                if isinstance(decl, HirTypeAlias)
            }
        return {
            name: decl.target_type
            for name, decl in scope.symbols.items()
            if isinstance(decl, HirTypeAlias)
        }

    def _resolve_type_alias(self, alias: HirTypeAlias) -> None:
        if alias.name in self._classes or alias.name in self._protocols:
            raise self._type_error_cls(
                f"type alias {alias.name} redefines an existing type"
            )
        if self._type_contains_ilist(alias.target_type):
            raise self._type_error_cls(
                "ilist[T] is only valid as a callable parameter type"
            )
        alias.declared_target_type = copy.deepcopy(alias.target_type)
        self._attach_type_alias_constructor_metadata(alias)
        alias.target_type = self._storage_type_context(alias.target_type)
        if alias.provenance.origin_module_name is not None:
            self._type_aliases[alias.name] = alias.target_type
        alias.resolved_type = self._resolve_type(alias.target_type)

    def _attach_type_alias_constructor_metadata(self, alias: HirTypeAlias) -> None:
        declared_type = alias.declared_target_type or alias.target_type
        if not isinstance(declared_type, HirGenericClassType):
            return
        template = alias.generic_class_template
        if isinstance(template, HirClass):
            return
        scope = declared_type.scope
        target = scope.lookup(declared_type.name) if scope is not None else None
        if not isinstance(target, HirClass):
            target = self._classes.get(declared_type.name)
        if isinstance(target, HirClass):
            alias.generic_class_template = target

    def _type_contains_ilist(self, typ: HirType | None) -> bool:
        if typ is None:
            return False
        if isinstance(typ, HirIListType):
            return True
        if isinstance(typ, HirGenericClassType):
            return any(
                self._type_contains_ilist(type_arg) for type_arg in typ.type_args
            )
        if isinstance(
            typ,
            (
                HirRefType,
                HirCrefType,
                HirVrefType,
                HirConstType,
                HirTypeObjectType,
                HirListType,
                HirSetType,
            ),
        ):
            return self._type_contains_ilist(typ.inner)
        if isinstance(typ, HirDictType):
            return self._type_contains_ilist(typ.key) or self._type_contains_ilist(
                typ.value
            )
        if isinstance(typ, HirTupleType):
            return any(self._type_contains_ilist(element) for element in typ.elements)
        if isinstance(typ, HirArrayType):
            return self._type_contains_ilist(typ.inner)
        if isinstance(typ, HirFuncType):
            return any(
                self._type_contains_ilist(param) for param in typ.params
            ) or self._type_contains_ilist(typ.return_type)
        if isinstance(typ, (HirVariantType, HirUnionType)):
            return any(self._type_contains_ilist(member) for member in typ.members)
        return False
