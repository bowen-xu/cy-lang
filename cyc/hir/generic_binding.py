"""泛型实参与当前实例副本中的词法形参声明映射。"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from types import MappingProxyType
from typing import override

from cyc.hir.declaration_nodes import HirGenericParam
from cyc.hir.type_nodes import HirNode, HirType

__all__: list[str] = [
    "ResolvedGenericBindingView",
    "ResolvedGenericBindings",
    "TypeSubstitutionSession",
    "resolved_generic_bindings",
]


def _contains_parameter(
    values: Mapping[str, HirType],
    parameters: Mapping[str, HirGenericParam],
    parameter: HirGenericParam,
) -> bool:
    original = parameters.get(parameter.name)
    if original is None or parameter.name not in values:
        return False
    if original is parameter:
        return True
    return (
        original.source_identity is not None
        and original.source_identity == parameter.source_identity
    )


class ResolvedGenericBindings(dict[str, HirType]):
    """将替换类型与其拥有者副本中的形参一一对应。"""

    def __init__(
        self, values: Mapping[str, HirType], parameters: Sequence[HirGenericParam]
    ) -> None:
        super().__init__(values)
        self._parameters: dict[str, HirGenericParam] = {
            param.name: param for param in parameters
        }

    def deepcopy_memo(self) -> dict[int, object]:
        """复制关联类型时保持当前词法形参声明的身份。"""
        return {id(param): param for param in self._parameters.values()}

    def contains_parameter(self, parameter: HirGenericParam) -> bool:
        """仅匹配同一实例副本内的已解析词法形参。"""
        return _contains_parameter(self, self._parameters, parameter)

    def new_session(self) -> TypeSubstitutionSession:
        """为一次特化创建不与其他轮次共享访问状态的会话。"""
        return TypeSubstitutionSession(self)

    def snapshot(self, values: Mapping[str, HirType]) -> ResolvedGenericBindingView:
        """以相同词法形参和新的实参映射创建只读快照。"""
        return ResolvedGenericBindingView(values, list(self._parameters.values()))


class ResolvedGenericBindingView(Mapping[str, HirType]):
    """一个不可变实参映射及其词法形参身份。"""

    def __init__(
        self, values: Mapping[str, HirType], parameters: Sequence[HirGenericParam]
    ) -> None:
        self._values: Mapping[str, HirType] = MappingProxyType(dict(values))
        self._parameters: Mapping[str, HirGenericParam] = MappingProxyType(
            {param.name: param for param in parameters}
        )

    @override
    def __getitem__(self, key: str) -> HirType:
        return self._values[key]

    @override
    def __iter__(self) -> Iterator[str]:
        return iter(self._values)

    @override
    def __len__(self) -> int:
        return len(self._values)

    def deepcopy_memo(self) -> dict[int, object]:
        """复制关联类型时保持当前词法形参声明的身份。"""
        return {id(param): param for param in self._parameters.values()}

    def contains_parameter(self, parameter: HirGenericParam) -> bool:
        """仅匹配同一实例副本内的已解析词法形参。"""
        return _contains_parameter(self, self._parameters, parameter)

    def snapshot(self, values: Mapping[str, HirType]) -> ResolvedGenericBindingView:
        """以相同词法形参和新的实参映射创建只读快照。"""
        return ResolvedGenericBindingView(values, list(self._parameters.values()))


class TypeSubstitutionSession(Mapping[str, HirType]):
    """一次类型替换的只读实参快照、词法绑定与语法图访问状态。"""

    def __init__(self, values: Mapping[str, HirType]) -> None:
        self._values: Mapping[str, HirType] = MappingProxyType(dict(values))
        scoped = resolved_generic_bindings(values)
        self._resolved_bindings: ResolvedGenericBindingView | None = (
            scoped.snapshot(self._values) if scoped is not None else None
        )
        self._visited_syntax: dict[int, HirNode] = {}
        self._visited_storage: dict[int, HirNode] = {}
        self._rewritten_nodes: dict[int, tuple[HirNode, HirNode]] = {}

    @override
    def __getitem__(self, key: str) -> HirType:
        return self._values[key]

    @override
    def __iter__(self) -> Iterator[str]:
        return iter(self._values)

    @override
    def __len__(self) -> int:
        return len(self._values)

    @property
    def resolved_bindings(self) -> ResolvedGenericBindingView | None:
        """返回保留词法参数身份的只读映射。"""
        return self._resolved_bindings

    def claim_syntax(self, node: HirNode) -> bool:
        """仅首次访问当前语法节点时返回真。"""
        marker = id(node)
        if marker in self._visited_syntax:
            return False
        self._visited_syntax[marker] = node
        return True

    def claim_storage(self, node: HirNode) -> bool:
        """仅首次处理当前语义声明时返回真。"""
        marker = id(node)
        if marker in self._visited_storage:
            return False
        self._visited_storage[marker] = node
        return True

    def rewritten_node(self, node: HirNode) -> HirNode | None:
        """返回同一源节点在本轮已经产生的替换结果。"""
        pair = self._rewritten_nodes.get(id(node))
        return pair[1] if pair is not None else None

    def remember_rewrite(self, node: HirNode, result: HirNode) -> None:
        """按源节点身份保存结果，同时保持源对象在本轮存活。"""
        self._rewritten_nodes[id(node)] = (node, result)


def resolved_generic_bindings(
    values: Mapping[str, HirType],
) -> ResolvedGenericBindings | ResolvedGenericBindingView | None:
    """从单轮会话、只读视图或原映射读取词法形参声明。"""
    if isinstance(values, TypeSubstitutionSession):
        return values.resolved_bindings
    if isinstance(values, (ResolvedGenericBindings, ResolvedGenericBindingView)):
        return values
    return None
