"""Compatibility shim for the former private support artifact module."""

from cyc.support_artifacts import (
    compile_to_exe,
    compile_to_object,
    compile_to_shared_library,
    compile_to_static_archive,
    emit_object,
)

__all__: list[str] = [
    "compile_to_exe",
    "compile_to_object",
    "compile_to_shared_library",
    "compile_to_static_archive",
    "emit_object",
]


def __getattr__(name: str) -> object:
    """按需转发旧私有 artifact helper，保持历史导入路径。"""

    compatibility = {
        "_compile_to_exe": compile_to_exe,
        "_compile_to_object": compile_to_object,
        "_compile_to_shared_library": compile_to_shared_library,
        "_compile_to_static_archive": compile_to_static_archive,
        "_emit_object": emit_object,
    }
    if name in compatibility:
        return compatibility[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
