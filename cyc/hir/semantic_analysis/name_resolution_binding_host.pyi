"""声明顶层名称绑定职责消费的静态宿主能力。"""

from cyc.hir.nodes import HirFunction, HirScope

__all__: list[str] = ["TopLevelNameBindingHost"]


class TopLevelNameBindingHost:
    """汇总顶层名称绑定对 NameResolver 的窄能力需求。"""

    @property
    def _current_scope(self) -> HirScope: ...
    @_current_scope.setter
    def _current_scope(self, value: HirScope) -> None: ...

    def _name_error(self, message: str) -> Exception: ...
    def _validate_function_decorators(
        self, function: HirFunction, *, context: str
    ) -> None: ...
