"""HIR 函数模板、实例与 interface slot 的显式特化元数据。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Generic, TypeVar

__all__: list[str] = [
    "FunctionSpecializationKind",
    "FunctionSpecializationMetadata",
    "InterfaceSlotSpecialization",
]

_FunctionT = TypeVar("_FunctionT")


class FunctionSpecializationKind(Enum):
    """函数模板或编译期实例所属的特化类别。"""

    GENERIC = auto()
    VARARGS = auto()
    KWARGS = auto()
    DUCK_PARAMETER = auto()
    CLASS_CONSTRAINT_PARAMETER = auto()
    UNION_PARAMETER = auto()


@dataclass(frozen=True, slots=True)
class InterfaceSlotSpecialization(Generic[_FunctionT]):
    """class interface 的封闭 slot 实例信息。"""

    template: _FunctionT
    requires_wrapper: bool


@dataclass(slots=True)
class FunctionSpecializationMetadata(Generic[_FunctionT]):
    """维护一个 HIR 函数的模板和实例化状态。

    模板类别与实例类别互斥；登记实例时会清除同类别的模板标记。
    实例来源使用显式函数引用，不再把布尔标记与模板对象混存在
    同一字段。
    """

    _template_kinds: set[FunctionSpecializationKind] = field(default_factory=set)
    _instance_templates: dict[
        FunctionSpecializationKind,
        _FunctionT | None,
    ] = field(default_factory=dict)
    interface_slot: InterfaceSlotSpecialization[_FunctionT] | None = None

    def mark_template(self, kind: FunctionSpecializationKind) -> None:
        """把函数登记为指定类别的模板。

        Args:
            kind: 待登记的特化类别。
        """

        _ = self._instance_templates.pop(kind, None)
        self._template_kinds.add(kind)

    def mark_instance(
        self,
        kind: FunctionSpecializationKind,
        *,
        template: _FunctionT | None = None,
    ) -> None:
        """把函数登记为指定类别的实例。

        Args:
            kind: 实例所属的特化类别。
            template: 生成当前实例的源模板；遗留路径没有来源时可为空。
        """

        self._template_kinds.discard(kind)
        self._instance_templates[kind] = template

    def clear_templates(self) -> None:
        """清除深拷贝继承的全部模板类别。"""

        self._template_kinds.clear()

    def is_template(self, kind: FunctionSpecializationKind) -> bool:
        """判断函数是否为指定类别的模板。"""

        return kind in self._template_kinds

    def is_instance(self, kind: FunctionSpecializationKind) -> bool:
        """判断函数是否为指定类别的实例。"""

        return kind in self._instance_templates

    def template_for(
        self,
        kind: FunctionSpecializationKind,
    ) -> _FunctionT | None:
        """返回指定实例类别的源模板；未登记或无来源时返回 ``None``。"""

        return self._instance_templates.get(kind)

    def bind_interface_slot(
        self,
        template: _FunctionT,
        *,
        requires_wrapper: bool,
    ) -> None:
        """登记 class interface 的封闭 slot 实例。

        Args:
            template: 生成封闭 slot 的候选方法。
            requires_wrapper: slot 是否必须保留专用 wrapper。
        """

        self.interface_slot = InterfaceSlotSpecialization(
            template=template,
            requires_wrapper=requires_wrapper,
        )

    def is_generated_instance(self) -> bool:
        """判断函数是否由任一参数或泛型特化路径生成。"""

        return bool(self._instance_templates)
