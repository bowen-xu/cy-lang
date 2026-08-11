"""声明 payload 借用分析的运行时空宿主类型。"""

__all__: list[str] = ["PayloadAliasQueryHost", "PayloadBorrowHost"]


class PayloadAliasQueryHost:
    """作为 alias query 能力的运行时空类型。"""


class PayloadBorrowHost:
    """作为 payload 借用分析宿主能力的运行时空类型。"""
