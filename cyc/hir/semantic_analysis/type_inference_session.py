"""TypeInferrer 的模块级输入与当前模块生命周期状态。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from cyc.grounding.grounding_space import GroundingSpace, grounding_for_module
from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirGenericParam,
    HirModule,
    HirNode,
    HirProtocol,
    HirType,
)
from cyc.hir.semantic_analysis.call_contract import GenericClassInstanceKey
from cyc.hir.semantic_analysis.class_assign_analyzer import (
    ClassAssignInferenceAnalyzer,
    ClassAssignInferenceHost,
)
from cyc.hir.semantic_analysis.constructor_analyzer import (
    ConstructorInferenceAnalyzer,
    ConstructorInferenceHost,
)
from cyc.hir.semantic_analysis.cref_analyzer import (
    CrefInferenceAnalyzer,
    CrefInferenceHost,
)
from cyc.hir.semantic_analysis.exception_analyzer import (
    ExceptionInferenceAnalyzer,
    ExceptionInferenceHost,
)
from cyc.hir.semantic_analysis.module_binding_analyzer import (
    ModuleBindingAnalyzer,
)
from cyc.hir.semantic_analysis.module_inference import (
    ModuleInferenceHost,
    ModuleInferenceOrchestrator,
)
from cyc.hir.semantic_analysis.operator_analyzer import (
    OperatorInferenceAnalyzer,
    OperatorInferenceHost,
)
from cyc.hir.semantic_analysis.tuple_type_analyzer import (
    TupleTypeInferenceAnalyzer,
    TupleTypeInferenceHost,
)
from cyc.hir.semantic_analysis.type_alias_analyzer import (
    TypeAliasInferenceAnalyzer,
    TypeAliasInferenceHost,
)
from cyc.hir.semantic_analysis.type_inference_declarations import (
    TypeInferenceDeclarationHost,
    TypeInferenceDeclarationOrchestrator,
)
from cyc.hir.semantic_analysis.variant_target_analyzer import (
    VariantTargetAnalyzer,
    VariantTargetAnalyzerHost,
)

__all__: list[str] = [
    "TypeInferenceModuleSession",
    "TypeInferenceSemanticSession",
    "TypeInferenceSession",
    "TypeInferenceState",
]


class TypeInferenceSemanticHost(
    ModuleInferenceHost,
    TypeInferenceDeclarationHost,
    TypeAliasInferenceHost,
    TupleTypeInferenceHost,
    VariantTargetAnalyzerHost,
    OperatorInferenceHost,
    CrefInferenceHost,
    ExceptionInferenceHost,
    ClassAssignInferenceHost,
    ConstructorInferenceHost,
    Protocol,
):
    """semantic session 所需的模块与声明编排能力。"""


@dataclass(slots=True)
class TypeInferenceState:
    """拥有函数级语义推断的可变状态，避免由 composition root 散落持有。"""

    assigned: set[str] = field(default_factory=set)
    deleted_refs: set[str] = field(default_factory=set)
    destructor_local_constructor_receivers: set[str] = field(default_factory=set)
    destructor_self_ref_receivers: set[str] = field(default_factory=set)
    allow_builtin_exception_constructor_call: bool = False
    allow_destructor_exception_constructor_call: bool = False
    generic_class_instances: dict[GenericClassInstanceKey, HirClass] = field(
        default_factory=dict
    )
    mono_instances: list[HirFunction] = field(default_factory=list)
    current_return_type: HirType | None = None
    current_return_constraint_type: HirType | None = None
    current_return_closed_abi: bool = False
    infer_current_return_type: bool = False
    infer_current_return_none_seen: bool = False
    current_class: HirClass | None = None
    current_function: HirFunction | None = None
    const_method_self: bool = False
    current_generic_params: list[HirGenericParam] = field(default_factory=list)
    inferred_functions: set[int] = field(default_factory=set)
    inferring_functions: set[int] = field(default_factory=set)
    inferred_classes: set[int] = field(default_factory=set)
    inferring_classes: set[int] = field(default_factory=set)
    inferred_protocols: set[int] = field(default_factory=set)
    inferring_protocols: set[int] = field(default_factory=set)
    except_depth: int = 0
    match_narrowing_stack: list[dict[str, HirType]] = field(default_factory=list)
    unpack_temp_counter: int = 0

    def reset(self) -> None:
        """清空一次模块推断后残留的函数级状态。"""

        self.assigned = set()
        self.deleted_refs = set()
        self.destructor_local_constructor_receivers = set()
        self.destructor_self_ref_receivers = set()
        self.allow_builtin_exception_constructor_call = False
        self.allow_destructor_exception_constructor_call = False
        self.generic_class_instances = {}
        self.mono_instances = []
        self.current_return_type = None
        self.current_return_constraint_type = None
        self.current_return_closed_abi = False
        self.infer_current_return_type = False
        self.infer_current_return_none_seen = False
        self.current_class = None
        self.current_function = None
        self.const_method_self = False
        self.current_generic_params = []
        self.inferred_functions = set()
        self.inferring_functions = set()
        self.inferred_classes = set()
        self.inferring_classes = set()
        self.inferred_protocols = set()
        self.inferring_protocols = set()
        self.except_depth = 0
        self.match_narrowing_stack = []
        self.unpack_temp_counter = 0


@dataclass(slots=True)
class TypeInferenceModuleSession:
    """拥有一次 HIR 类型推断的模块绑定索引和生命周期状态。"""

    module: HirModule | None = None
    classes: dict[str, HirClass] = field(default_factory=dict)
    class_aliases: dict[str, HirClass] = field(default_factory=dict)
    type_aliases: dict[str, HirType] = field(default_factory=dict)
    protocols: dict[str, HirProtocol] = field(default_factory=dict)
    resolving_type_aliases: set[str] = field(default_factory=set)
    module_assigned: set[str] = field(default_factory=set)
    grounding: GroundingSpace = field(default_factory=lambda: grounding_for_module(None))

    def reset(self, module: HirModule) -> None:
        """开始新的模块推断，清除上一次模块的绑定缓存。"""

        self.module = module
        self.classes = {}
        self.class_aliases = {}
        self.type_aliases = {}
        self.protocols = {}
        self.resolving_type_aliases = set()
        self.module_assigned = set()
        self.grounding = grounding_for_module(module.name)

    def configure_bindings(
        self,
        classes: dict[str, HirClass],
        type_aliases: dict[str, HirType],
        protocols: dict[str, HirProtocol],
        grounding: GroundingSpace,
        module_assigned: set[str],
    ) -> None:
        """安装模块级类型索引和初始赋值集合。"""

        self.classes = classes
        self.class_aliases = {}
        self.type_aliases = type_aliases
        self.protocols = protocols
        self.grounding = grounding
        self.module_assigned = module_assigned
        self.resolving_type_aliases = set()


@dataclass(slots=True)
class TypeInferenceSession:
    """统一拥有一次类型推断的模块输入与函数级可变状态。"""

    module: TypeInferenceModuleSession = field(
        default_factory=TypeInferenceModuleSession
    )
    state: TypeInferenceState = field(default_factory=TypeInferenceState)

    def reset(self, module: HirModule) -> None:
        """开始新的模块推断并清空上一轮状态。"""

        self.state.reset()
        self.module.reset(module)


class TypeInferenceSemanticSession:
    """统一拥有 TypeInferrer 的 session 与职责编排器。"""

    inference: TypeInferenceSession
    module_orchestrator: ModuleInferenceOrchestrator
    declaration_orchestrator: TypeInferenceDeclarationOrchestrator
    type_alias_analyzer: TypeAliasInferenceAnalyzer
    binding_analyzer: ModuleBindingAnalyzer
    tuple_type_analyzer: TupleTypeInferenceAnalyzer
    variant_target_analyzer: VariantTargetAnalyzer
    operator_analyzer: OperatorInferenceAnalyzer
    cref_analyzer: CrefInferenceAnalyzer
    exception_analyzer: ExceptionInferenceAnalyzer
    class_assign_analyzer: ClassAssignInferenceAnalyzer
    constructor_analyzer: ConstructorInferenceAnalyzer

    def __init__(self, host: TypeInferenceSemanticHost) -> None:
        self.inference = TypeInferenceSession()
        self.binding_analyzer = ModuleBindingAnalyzer()
        self.module_orchestrator = ModuleInferenceOrchestrator(
            host,
            self.binding_analyzer,
        )
        self.declaration_orchestrator = TypeInferenceDeclarationOrchestrator(host)
        self.type_alias_analyzer = TypeAliasInferenceAnalyzer(host)
        self.tuple_type_analyzer = TupleTypeInferenceAnalyzer(host)
        self.variant_target_analyzer = VariantTargetAnalyzer(host)
        self.operator_analyzer = OperatorInferenceAnalyzer(host)
        self.cref_analyzer = CrefInferenceAnalyzer(host)
        self.exception_analyzer = ExceptionInferenceAnalyzer(host)
        self.class_assign_analyzer = ClassAssignInferenceAnalyzer(host)
        self.constructor_analyzer = ConstructorInferenceAnalyzer(host)

    def reset(self, module: HirModule) -> None:
        """重置当前模块，同时保留 session 与编排器身份。"""

        self.inference.reset(module)

    def run(self, module: HirModule) -> HirModule:
        """运行一次模块级语义推断。"""

        return self.module_orchestrator.run(module)

    def run_declaration(self, node: HirNode) -> None:
        """运行一个声明级语义分派。"""

        self.declaration_orchestrator.run(node)
