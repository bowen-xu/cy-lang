"""TypeInferrer 的模块级输入与当前模块生命周期状态。"""

from __future__ import annotations

from dataclasses import dataclass, field

from cyc.grounding.grounding_space import GroundingSpace, grounding_for_module
from cyc.hir.nodes import HirClass, HirModule, HirProtocol, HirType

__all__: list[str] = ["TypeInferenceModuleSession"]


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
