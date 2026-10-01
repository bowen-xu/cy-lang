"""声明异常推导职责消费的静态宿主能力。"""

from cyc.hir.nodes import HirCall, HirClass, HirExpression, HirFunction, HirNewExpr
from cyc.hir.semantic_analysis.function_context_host import FunctionInferenceHost

__all__: list[str] = ["ExceptionInferenceHost"]


class ExceptionInferenceHost(FunctionInferenceHost):
    """汇总异常推导对函数上下文、构造器与删除标记的窄能力需求。"""

    _type_error_cls: type[Exception]

    @property
    def _allow_builtin_exception_constructor_call(self) -> bool: ...
    @_allow_builtin_exception_constructor_call.setter
    def _allow_builtin_exception_constructor_call(self, value: bool) -> None: ...
    @property
    def _allow_destructor_exception_constructor_call(self) -> bool: ...
    @_allow_destructor_exception_constructor_call.setter
    def _allow_destructor_exception_constructor_call(self, value: bool) -> None: ...

    def _destructor_allows_direct_raise(self) -> bool: ...
    def _mark_deleted_ref_name(self, target: HirExpression) -> None: ...
    def _resolve_constructor(
        self, cls: HirClass, class_name: str, expr: HirCall | HirNewExpr
    ) -> HirFunction | None: ...
