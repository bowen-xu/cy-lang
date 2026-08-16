"""提供语义推断职责共享且不遮蔽 MRO 的运行时基类。"""

from __future__ import annotations

__all__: list[str] = ["SemanticInferenceHostBase"]


class SemanticInferenceHostBase:
    """承载表达式推断、类型解析与赋值检查的共享静态契约。"""
