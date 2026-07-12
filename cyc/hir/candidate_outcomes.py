"""语义候选探测的类型化失败边界。"""

from __future__ import annotations

__all__: list[str] = ["CandidateMismatch"]


class CandidateMismatch(Exception):
    """表示当前候选不满足用户程序约束，而非编译器内部故障。"""
