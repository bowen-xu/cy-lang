"""Declare a runtime-empty host type for payload borrow analysis."""

__all__: list[str] = ["PayloadAliasQueryHost", "PayloadBorrowHost"]


class PayloadAliasQueryHost:
    """Serve as a runtime-empty type for alias query capabilities."""


class PayloadBorrowHost:
    """Empty runtime type serving as the host capability for payload borrow analysis."""
