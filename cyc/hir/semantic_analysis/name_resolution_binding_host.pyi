"""Declare static host capabilities consumed by the top-level name binding responsibility."""

from cyc.hir.nodes import HirFunction, HirScope

__all__: list[str] = ["TopLevelNameBindingHost"]


class TopLevelNameBindingHost:
    """Aggregate narrow capability requirements of top-level name binding on NameResolver."""

    @property
    def _current_scope(self) -> HirScope: ...
    @_current_scope.setter
    def _current_scope(self, value: HirScope) -> None: ...

    def _name_error(self, message: str) -> Exception: ...
    def _validate_function_decorators(
        self, function: HirFunction, *, context: str
    ) -> None: ...
