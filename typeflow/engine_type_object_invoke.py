"""TypeFlow type-object invoke responsibilities."""

from __future__ import annotations

__all__ = ["TypeObjectInvoke"]

from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.model import Expr
from typeflow.types import TypeKind


class TypeObjectInvoke:
    """处理 type-object invoke 的候选成员和构造调用。"""

    def _infer_mixed_type_object_invoke_members(
        self,
        callable_value: AbstractValue,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        arg_exprs: tuple[Expr, ...] | None,
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        *,
        call_site: str | None = None,
    ) -> AbstractValue:
        result = AbstractValue.bottom()
        for typ in self._callable_signature_members(callable_value):
            if typ.kind != TypeKind.TYPE_OBJECT:
                continue
            narrowed = callable_value.with_type_set(
                TypeSet.of(typ), origin=f"invoke type object {typ}"
            )
            result = result.join(
                self._infer_type_object_call_named(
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
