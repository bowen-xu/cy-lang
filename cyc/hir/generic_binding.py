"""泛型实参与当前实例副本中的词法形参声明映射。"""

from __future__ import annotations

from collections.abc import Sequence

from cyc.hir.declaration_nodes import HirGenericParam
from cyc.hir.type_nodes import HirType

__all__: list[str] = ["ResolvedGenericBindings"]


class ResolvedGenericBindings(dict[str, HirType]):
    """将替换类型与其拥有者副本中的形参一一对应。"""

    def __init__(
        self, values: dict[str, HirType], parameters: Sequence[HirGenericParam]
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
        original = self._parameters.get(parameter.name)
        if original is None or parameter.name not in self:
            return False
        if original is parameter:
            return True
        return (
            original.source_identity is not None
            and original.source_identity == parameter.source_identity
        )
