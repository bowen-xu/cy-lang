"""声明 cref 类型支持职责消费的类绑定能力。"""

from cyc.hir.nodes import HirClass

__all__: list[str] = ["CrefTypeSupportHost"]


class CrefTypeSupportHost:
    """声明 cref 类型支持所需的可写类索引。"""

    @property
    def _classes(self) -> dict[str, HirClass]: ...
    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None: ...
