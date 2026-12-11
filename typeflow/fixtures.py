"""JSON fixture runner for TypeFlow golden tests."""

from __future__ import annotations

from typeflow.fixture_models import FixtureOutcome

from .fixture_runner import run_fixture

__all__: list[str] = ["FixtureOutcome", "run_fixture"]

# Preserve the legacy qualified name of the result model for diagnostic and serialization callers.
FixtureOutcome.__module__ = __name__
