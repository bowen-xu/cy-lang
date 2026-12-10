"""前端词法、语法与语义分析共享的结构化诊断收集模型。"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable

from cyc.hir.source_location import SourceSpan

__all__: list[str] = [
    "CompilerDiagnostic",
    "DiagnosticSeverity",
    "DiagnosticSink",
    "DiagnosticStage",
    "SemanticDiagnosticError",
]


class SemanticDiagnosticError(Exception):
    """表示携带可选源码区间与路径的前端名称或类型语义错误基类。"""

    span: SourceSpan | None
    source_path: str | None

    def __init__(
        self,
        message: str,
        *,
        span: SourceSpan | None = None,
        source_path: str | None = None,
    ) -> None:
        self.span = span
        self.source_path = source_path
        super().__init__(message)

type DiagnosticSeverity = Literal["error", "warning", "information", "hint"]
type DiagnosticStage = Literal[
    "lexer",
    "parser",
    "import",
    "name_resolution",
    "type_inference",
    "const_eval",
]


@runtime_checkable
class _SpannedException(Protocol):
    """声明携带可选源码区间与路径的前端异常最小协议。"""

    span: SourceSpan | None
    source_path: str | None


@dataclass(frozen=True, slots=True)
class CompilerDiagnostic:
    """表示编译器前端产出的单条结构化诊断信息。"""

    message: str
    stage: DiagnosticStage
    severity: DiagnosticSeverity = "error"
    source_path: str | None = None
    span: SourceSpan | None = None


@dataclass(slots=True)
class DiagnosticSink:
    """按源码遍历顺序收集多条编译诊断，并维护当前活跃语法节点的区间栈。"""

    default_source_path: str | None = None
    _items: list[CompilerDiagnostic] = field(default_factory=list)
    _seen_keys: set[tuple[str, str, str | None, SourceSpan | None]] = field(
        default_factory=set
    )
    _span_stack: list[SourceSpan] = field(default_factory=list)

    @property
    def diagnostics(self) -> tuple[CompilerDiagnostic, ...]:
        """返回已收集且去重后的只读诊断序列。"""
        return tuple(self._items)

    @property
    def has_errors(self) -> bool:
        """报告当前是否已记录至少一条 error 级别诊断。"""
        return any(item.severity == "error" for item in self._items)

    @property
    def current_span(self) -> SourceSpan | None:
        """返回当前正在分析的最内层有效非合成源码区间。"""
        return self._span_stack[-1] if self._span_stack else None

    @contextmanager
    def push_span(self, span: SourceSpan | None) -> Generator[None]:
        """在分析子树期间压入当前节点的源码区间。

        Args:
            span: 节点携带的源码区间；为 ``None`` 或合成区间时不压栈。
        """
        pushed = span is not None and not span.is_synthetic
        if pushed and span is not None:
            self._span_stack.append(span)
        try:
            yield
        finally:
            if pushed:
                _ = self._span_stack.pop()

    def add(
        self,
        message: str,
        *,
        stage: DiagnosticStage,
        severity: DiagnosticSeverity = "error",
        source_path: str | None = None,
        span: SourceSpan | None = None,
    ) -> None:
        """记录一条结构化诊断并避免同一位置与消息重复追加。

        Args:
            message: 用户可读的错误或提示文本。
            stage: 产生该诊断的编译阶段。
            severity: 诊断严重级别。
            source_path: 关联的源文件路径；省略时使用 ``default_source_path``。
            span: 关联的源码区间；省略时回退至 ``current_span``。
        """
        effective_path = (
            source_path if source_path is not None else self.default_source_path
        )
        effective_span = span if span is not None else self.current_span
        dedup_key = (stage, message, effective_path, effective_span)
        if dedup_key in self._seen_keys:
            return
        self._seen_keys.add(dedup_key)
        self._items.append(
            CompilerDiagnostic(
                message=message,
                stage=stage,
                severity=severity,
                source_path=effective_path,
                span=effective_span,
            )
        )

    def record_exception(
        self,
        error: Exception,
        *,
        stage: DiagnosticStage,
        source_path: str | None = None,
        fallback_span: SourceSpan | None = None,
    ) -> None:
        """从前端异常对象提取可读消息与区间并写入当前收集器。

        Args:
            error: 捕获到的词法、语法或语义异常。
            stage: 产生该异常的编译阶段。
            source_path: 显式源文件路径。
            fallback_span: 当异常与活跃栈均无区间时使用的兜底声明/语句区间。
        """
        err_span: SourceSpan | None = None
        err_path: str | None = None
        if isinstance(error, _SpannedException):
            err_span = error.span
            err_path = error.source_path
        chosen_span = err_span or self.current_span or fallback_span
        chosen_path = source_path or err_path or self.default_source_path
        raw_msg = _strip_stage_prefix(str(error))
        self.add(
            raw_msg,
            stage=stage,
            severity="error",
            source_path=chosen_path,
            span=chosen_span,
        )


def _strip_stage_prefix(message: str) -> str:
    """剥离内部异常类名附带的固定前缀，保留简洁的编辑器诊断文本。"""
    for prefix in (
        "Name resolution error: ",
        "Type error: ",
        "Const eval error: ",
    ):
        if message.startswith(prefix):
            return message[len(prefix) :]
    return message
