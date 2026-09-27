"""TypeFlow summary effect join responsibilities."""

from __future__ import annotations

__all__ = ["SummaryJoins"]

from typeflow.domain import AbstractValue


class SummaryJoins:
    """合并多条 summary 路径的 field/index/return writes。"""

    def _join_field_writes(
        self,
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
        self,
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
        self,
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
        self,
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
        self,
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
        self,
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
