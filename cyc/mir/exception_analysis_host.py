"""Null runtime host boundary for pure exception analysis."""

__all__: list[str] = ["ExceptionAnalysisHost"]


class ExceptionAnalysisHost:
    """Used only to satisfy static type declarations; provides no runtime lowering capabilities."""
