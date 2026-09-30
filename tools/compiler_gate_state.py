"""Compiler gate phase state contract.

Gate phases intentionally build their state incrementally: each ordered phase
publishes evidence consumed by later phases.  The runtime object therefore
uses ``SimpleNamespace`` rather than pretending that every phase shares one
large eager record.  Naming the boundary keeps the dynamic hand-off explicit
and prevents phase implementations from falling back to an untyped ``object``
parameter.
"""

from __future__ import annotations

from types import SimpleNamespace

__all__ = ["CompilerGateState"]


class CompilerGateState(SimpleNamespace):
    """Incrementally populated state shared by ordered compiler-gate phases."""
