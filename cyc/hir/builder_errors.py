"""HIR 构造阶段可区分的源程序诊断。"""

from __future__ import annotations

__all__: list[str] = ["DuplicateKeywordArgumentError"]


class DuplicateKeywordArgumentError(ValueError):
    """同一调用中显式关键字重复，不能将其覆盖为后一个实参。"""
