"""Compatibility shim for the former private CLI option module."""

from cyc.main_options import parse_common_args, usage_error

__all__: list[str] = ["parse_common_args", "usage_error"]


def __getattr__(name: str) -> object:
    """Forward legacy private CLI option helpers on demand."""

    if name == "_parse_common_args":
        return parse_common_args
    if name == "_usage_error":
        return usage_error
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
