"""AbstractValue 的第 1 个有界方法分片。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

import typeflow.domain as _domain

if TYPE_CHECKING:
    from typeflow.domain import AbstractValue

__all__: list[str] = [
    "AbstractValuePart01",
]

from typeflow.diagnostics import Origin
from typeflow.domain import UNKNOWN_CONST, LazyIteratorEffect, TypeCertainty, TypeSet
from typeflow.domain_operations import (
    join_lazy_iterator_effects,
    join_origins,
    join_storage_type,
    normalize_storage_type,
    origin_tuple,
    top_bound_from_joined_values,
    type_set_may_be_iterator,
    variant_fact_for_storage,
)
from typeflow.types import TypeKey, parse_type


class AbstractValuePart01:
    """保留原值对象方法契约的内部实现。"""

    @classmethod
    def bottom(cls) -> AbstractValue:
        """创建表示不可达值的 bottom abstract value。"""
        return cls(TypeSet.bottom(), certainty=TypeCertainty.UNKNOWN)

    @classmethod
    def unknown(
        cls,
        *,
        origin: str | Origin | None = None,
        bound: TypeKey | str | None = None,
    ) -> AbstractValue:
        """创建带可选上界和来源说明的未知值。"""
        return cls(
            TypeSet.top(bound),
            storage_type="unknown",
            current_type=None,
            certainty=TypeCertainty.UNKNOWN,
            origins=origin_tuple(origin),
        )

    @classmethod
    def of_type(
        cls,
        typ: TypeKey | str,
        *,
        object_ids: Iterable[str] = (),
        contained_object_ids: Iterable[str] = (),
        ref_targets: Iterable[str] = (),
        borrow_targets: Iterable[str] = (),
        lvalue_targets: Iterable[tuple[object, ...]] = (),
        local_ref_targets: Iterable[str] = (),
        param_ref_targets: Iterable[str] = (),
        callable_ids: Iterable[str] = (),
        lazy_iterator_effects: Iterable[LazyIteratorEffect] = (),
        const_value: object = UNKNOWN_CONST,
        origin: str | Origin | None = None,
    ) -> AbstractValue:
        """根据类型键构造精确的 abstract value。"""
        type_key = parse_type(typ)
        return cls(
            TypeSet.of(type_key),
            storage_type=str(type_key),
            current_type=type_key,
            object_ids=frozenset(object_ids),
            contained_object_ids=frozenset(contained_object_ids),
            ref_targets=frozenset(ref_targets),
            borrow_targets=frozenset(borrow_targets),
            lvalue_targets=frozenset(lvalue_targets),
            local_ref_targets=frozenset(local_ref_targets),
            param_ref_targets=frozenset(param_ref_targets),
            callable_ids=frozenset(callable_ids),
            lazy_iterator_effects=tuple(lazy_iterator_effects),
            const_value=const_value,
            certainty=TypeCertainty.EXACT,
            origins=origin_tuple(origin),
        )

    @classmethod
    def from_type_set(
        cls,
        type_set: TypeSet,
        *,
        storage_type: str | None = None,
        object_ids: Iterable[str] = (),
        contained_object_ids: Iterable[str] = (),
        ref_targets: Iterable[str] = (),
        borrow_targets: Iterable[str] = (),
        lvalue_targets: Iterable[tuple[object, ...]] = (),
        local_ref_targets: Iterable[str] = (),
        param_ref_targets: Iterable[str] = (),
        callable_ids: Iterable[str] = (),
        lazy_iterator_effects: Iterable[LazyIteratorEffect] = (),
        origin: str | Origin | None = None,
    ) -> AbstractValue:
        """根据类型集合构造并保留 ownership/ref 元数据的值。"""
        storage_type = (
            normalize_storage_type(storage_type)
            if storage_type
            else type_set.to_storage_type()
        )
        current_type = type_set.singleton
        variant = variant_fact_for_storage(storage_type, type_set)
        certainty = (
            TypeCertainty.EXACT if type_set.is_singleton else TypeCertainty.UNION_EXACT
        )
        if type_set.is_top:
            certainty = TypeCertainty.UNKNOWN
        return cls(
            type_set=type_set,
            storage_type=storage_type,
            current_type=current_type,
            object_ids=frozenset(object_ids),
            contained_object_ids=frozenset(contained_object_ids),
            ref_targets=frozenset(ref_targets),
            borrow_targets=frozenset(borrow_targets),
            lvalue_targets=frozenset(lvalue_targets),
            local_ref_targets=frozenset(local_ref_targets),
            param_ref_targets=frozenset(param_ref_targets),
            callable_ids=frozenset(callable_ids),
            lazy_iterator_effects=tuple(lazy_iterator_effects),
            variant=variant,
            certainty=certainty,
            origins=origin_tuple(origin),
        )

    def join(
        self, other: AbstractValue, *, max_members: int | None = None
    ) -> AbstractValue:
        """合并两个值的类型、所有权、引用和常量事实。"""
        if self.type_set.is_bottom:
            return other
        if other.type_set.is_bottom:
            return self
        joined_set = self.type_set.join(other.type_set, max_members=max_members)
        if joined_set.is_top and joined_set.top_bound is None:
            bound = top_bound_from_joined_values(self, other)
            if bound is not None:
                joined_set = TypeSet.top(bound)
        if joined_set.is_top:
            storage_type = join_storage_type(
                self.storage_type, other.storage_type, joined_set
            )
            return _domain.AbstractValue(
                type_set=joined_set,
                storage_type=storage_type or "unknown",
                object_ids=self.object_ids | other.object_ids,
                contained_object_ids=self.contained_object_ids
                | other.contained_object_ids,
                ref_targets=self.ref_targets | other.ref_targets,
                borrow_targets=self.borrow_targets | other.borrow_targets,
                lvalue_targets=self.lvalue_targets | other.lvalue_targets,
                local_ref_targets=self.local_ref_targets | other.local_ref_targets,
                param_ref_targets=self.param_ref_targets | other.param_ref_targets,
                callable_ids=self.callable_ids | other.callable_ids,
                lazy_iterator_effects=join_lazy_iterator_effects(
                    self.lazy_iterator_effects,
                    other.lazy_iterator_effects,
                ),
                certainty=TypeCertainty.UNKNOWN,
                origins=tuple(
                    dict.fromkeys(
                        (
                            *self.origins,
                            *other.origins,
                            *origin_tuple(join_origins(self, other)),
                        )
                    )
                ),
            )
        storage_type = join_storage_type(
            self.storage_type, other.storage_type, joined_set
        )
        variant = None
        if self.variant and other.variant:
            variant = self.variant.join(other.variant)
        if variant is None:
            variant = variant_fact_for_storage(storage_type, joined_set)
        const_value = (
            self.const_value if self.const_value == other.const_value else UNKNOWN_CONST
        )
        certainty = (
            TypeCertainty.EXACT
            if joined_set.is_singleton
            else TypeCertainty.UNION_EXACT
        )
        return _domain.AbstractValue(
            type_set=joined_set,
            storage_type=storage_type,
            current_type=joined_set.singleton,
            object_ids=self.object_ids | other.object_ids,
            contained_object_ids=self.contained_object_ids | other.contained_object_ids,
            ref_targets=self.ref_targets | other.ref_targets,
            borrow_targets=self.borrow_targets | other.borrow_targets,
            lvalue_targets=self.lvalue_targets | other.lvalue_targets,
            local_ref_targets=self.local_ref_targets | other.local_ref_targets,
            param_ref_targets=self.param_ref_targets | other.param_ref_targets,
            callable_ids=self.callable_ids | other.callable_ids,
            lazy_iterator_effects=join_lazy_iterator_effects(
                self.lazy_iterator_effects,
                other.lazy_iterator_effects,
            ),
            const_value=const_value,
            variant=variant,
            certainty=certainty,
            origins=tuple(dict.fromkeys((*self.origins, *other.origins))),
        )

    def with_type_set(
        self, type_set: TypeSet, *, origin: str | Origin | None = None
    ) -> AbstractValue:
        """以新类型集合复制当前值并更新相关派生事实。"""
        if type_set.is_bottom:
            return _domain.AbstractValue.bottom()
        storage_type = self.storage_type
        variant = variant_fact_for_storage(storage_type, type_set)
        certainty = (
            TypeCertainty.UNKNOWN
            if type_set.is_top
            else (
                TypeCertainty.EXACT
                if type_set.is_singleton
                else TypeCertainty.UNION_EXACT
            )
        )
        return _domain.AbstractValue(
            type_set=type_set,
            storage_type=storage_type,
            current_type=type_set.singleton,
            object_ids=self.object_ids,
            contained_object_ids=self.contained_object_ids,
            ref_targets=self.ref_targets,
            borrow_targets=self.borrow_targets,
            lvalue_targets=self.lvalue_targets,
            local_ref_targets=self.local_ref_targets,
            param_ref_targets=self.param_ref_targets,
            callable_ids=self.callable_ids,
            lazy_iterator_effects=(
                self.lazy_iterator_effects if type_set_may_be_iterator(type_set) else ()
            ),
            const_value=self.const_value
            if type_set == self.type_set
            else UNKNOWN_CONST,
            variant=variant,
            certainty=certainty,
            origins=tuple(dict.fromkeys((*self.origins, *origin_tuple(origin)))),
        )
