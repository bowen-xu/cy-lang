"""Compatibility shim for the former private CLI models module."""

from cyc.main_models import (
    CommonCompilerOptions,
    DependencySourceArtifacts,
    LinkInputPaths,
)

__all__ = ["CommonCompilerOptions", "DependencySourceArtifacts", "LinkInputPaths"]
