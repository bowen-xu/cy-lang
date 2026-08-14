"""JSON fixture runner for TypeFlow golden tests."""

from __future__ import annotations

from typeflow.fixture_models import FixtureOutcome

from ._fixtures_part_05 import run_fixture

__all__: list[str] = ["FixtureOutcome", "run_fixture"]

# 保持结果模型的历史限定名，兼容诊断与序列化调用方。
FixtureOutcome.__module__ = __name__
