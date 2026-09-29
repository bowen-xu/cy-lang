"""TypeFlow type-object invoke responsibilities."""

from __future__ import annotations

from typing import Protocol

__all__ = ["TypeObjectInvoke"]

from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.model import Expr
from typeflow.types import TypeKey, TypeKind


class _TypeObjectInvokeHost(Protocol):
    """type-object invoke 所需的最小宿主协作契约。"""

    max_variant_members: int

    def _callable_signature_members(
        self, value: AbstractValue
    ) -> tuple[TypeKey, ...]: ...

    def _infer_type_object_call_named(
        self,
        type_name: str,
        callable_value: AbstractValue,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        arg_exprs: tuple[Expr, ...] | None,
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        *,
        call_site: str | None = None,
    ) -> AbstractValue: ...


class TypeObjectInvoke:
    """处理 type-object invoke 的候选成员和构造调用。"""

    def _infer_mixed_type_object_invoke_members(
        self: _TypeObjectInvokeHost,
        callable_value: AbstractValue,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        arg_exprs: tuple[Expr, ...] | None,
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        *,
        call_site: str | None = None,
    ) -> AbstractValue:
        callable_signature_members = (
            # 私有签名协作者通过 Protocol 暴露。
            self._callable_signature_members  # pyright: ignore[reportPrivateUsage]
        )
        infer_type_object_call_named = (
            # 私有构造协作者通过 Protocol 暴露。
            self._infer_type_object_call_named  # pyright: ignore[reportPrivateUsage]
        )
        result = AbstractValue.bottom()
        for typ in callable_signature_members(callable_value):
            if typ.kind != TypeKind.TYPE_OBJECT:
                continue
            narrowed = callable_value.with_type_set(
                TypeSet.of(typ), origin=f"invoke type object {typ}"
            )
            result = result.join(
                infer_type_object_call_named(
                    str(typ),
                    narrowed,
                    args,
                    kwargs,
                    env,
                    arg_exprs,
                    kwarg_exprs,
                    call_site=call_site,
                ),
                max_members=self.max_variant_members,
            )
        return result
