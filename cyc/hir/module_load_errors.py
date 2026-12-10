"""HIR 模块加载阶段的公共错误类型。"""

from __future__ import annotations

from cyc.hir.source_location import SourceSpan

__all__: list[str] = ["ModuleLoadError"]


class ModuleLoadError(Exception):
    """表示模块加载或前端语义编排失败。"""

    def __init__(
        self,
        msg: str,
        *,
        span: SourceSpan | None = None,
        source_path: str | None = None,
    ) -> None:
        self.span: SourceSpan | None = span
        self.source_path: str | None = source_path
        super().__init__(msg)

