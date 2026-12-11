"""TypeFlow summary effect join responsibilities."""

from __future__ import annotations

from typing import Protocol

__all__ = ["SummaryJoins", "SummaryJoinsHost"]

from typeflow.domain import AbstractValue


class _SummaryJoinsHost(Protocol):
    """Minimal host policy contract required for summary join operations."""

    max_variant_members: int


SummaryJoinsHost = _SummaryJoinsHost


class SummaryJoins:
    """Merge field/index/return writes across multiple summary paths."""

    def _join_field_writes(
        self: _SummaryJoinsHost,
        left: dict[tuple[int, str], AbstractValue],
        right: dict[tuple[int, str], AbstractValue],
    ) -> dict[tuple[int, str], AbstractValue]:
        result = dict(left)
        for key, value in right.items():
            existing = result.get(key)
            result[key] = (
                value
                if existing is None
                else existing.join(value, max_members=self.max_variant_members)
            )
        return result

    def _join_index_writes(
        self: _SummaryJoinsHost,
        left: dict[tuple[int, object], AbstractValue],
        right: dict[tuple[int, object], AbstractValue],
    ) -> dict[tuple[int, object], AbstractValue]:
        result = dict(left)
        for key, value in right.items():
            existing = result.get(key)
            result[key] = (
                value
                if existing is None
                else existing.join(value, max_members=self.max_variant_members)
            )
        return result

    def _join_field_index_writes(
        self: _SummaryJoinsHost,
        left: dict[tuple[int, tuple[str, ...], object], AbstractValue],
        right: dict[tuple[int, tuple[str, ...], object], AbstractValue],
    ) -> dict[tuple[int, tuple[str, ...], object], AbstractValue]:
        result = dict(left)
        for key, value in right.items():
            existing = result.get(key)
            result[key] = (
                value
                if existing is None
                else existing.join(value, max_members=self.max_variant_members)
            )
        return result

    def _join_index_field_writes(
        self: _SummaryJoinsHost,
        left: dict[tuple[int, object, tuple[str, ...]], AbstractValue],
        right: dict[tuple[int, object, tuple[str, ...]], AbstractValue],
    ) -> dict[tuple[int, object, tuple[str, ...]], AbstractValue]:
        result = dict(left)
        for key, value in right.items():
            existing = result.get(key)
            result[key] = (
                value
                if existing is None
                else existing.join(value, max_members=self.max_variant_members)
            )
        return result

    def _join_field_index_field_writes(
        self: _SummaryJoinsHost,
        left: dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue],
        right: dict[
            tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue
        ],
    ) -> dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue]:
        result = dict(left)
        for key, value in right.items():
            existing = result.get(key)
            result[key] = (
                value
                if existing is None
                else existing.join(value, max_members=self.max_variant_members)
            )
        return result

    def _join_return_field_writes(
        self: _SummaryJoinsHost,
        left: dict[tuple[str, str], AbstractValue],
        right: dict[tuple[str, str], AbstractValue],
    ) -> dict[tuple[str, str], AbstractValue]:
        result = dict(left)
        for key, value in right.items():
            existing = result.get(key)
            result[key] = (
                value
                if existing is None
                else existing.join(value, max_members=self.max_variant_members)
            )
        return result
