"""Adapt Cy HIR call arguments, unpacked arguments, and generic class names."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, override

from cyc.hir.nodes import HirCall

if TYPE_CHECKING:
    from typeflow.adapters.cy_hir_contract import (
        CyHIRAdapterContract as _CyHIRAdapterHost,
    )
else:
    _CyHIRAdapterHost = object
__all__: list[str] = ["CyHIRCallArgumentAdapter"]

from typeflow.adapters.cy_hir_context import cy
from typeflow.adapters.hir import UnsupportedHIRNode
from typeflow.adapters.metadata import optional_attribute
from typeflow.model import Expr, KwStarArg, StarArg


# Statically inherit host contract only
class CyHIRCallArgumentAdapter(  # pyright: ignore[reportImplicitAbstractClass]
    _CyHIRAdapterHost
):
    """Internal implementation slice preserving the original collaborator method contract."""

    @override
    def _adapt_call_args_for_call(
        self: _CyHIRAdapterHost, node: HirCall
    ) -> tuple[Expr, ...]:
        unpack_temps = tuple(node.unpack_temporaries)
        if not unpack_temps:
            return self._adapt_call_args(node.args)
        temp_by_name = {
            temp.name: temp
            for temp in unpack_temps
            if isinstance(temp, cy.HirVarDecl)
            and temp.is_synthetic_call_unpack_temp
            and temp.initializer is not None
        }
        if not temp_by_name:
            return self._adapt_call_args(node.args)
        adapted: list[Expr] = []
        index = 0
        while index < len(node.args):
            arg_node = node.args[index]
            if isinstance(arg_node, cy.HirNameRef):
                direct_temp = temp_by_name.get(arg_node.name)
                if direct_temp is not None and direct_temp.initializer is not None:
                    adapted.append(self.adapt_expr(direct_temp.initializer))
                    index += 1
                    continue
            temp_name, position = self._call_unpack_temp_index(arg_node)
            if temp_name is None or position != 0:
                adapted.append(self.adapt_expr(node.args[index]))
                index += 1
                continue
            temp = temp_by_name.get(temp_name)
            if temp is None:
                adapted.append(self.adapt_expr(node.args[index]))
                index += 1
                continue
            end = index
            expected = 0
            while end < len(node.args):
                next_name, next_position = self._call_unpack_temp_index(node.args[end])
                if next_name != temp_name or next_position != expected:
                    break
                end += 1
                expected += 1
            adapted.append(StarArg(self.adapt_expr(temp.initializer)))
            index = end
        return tuple(adapted)

    @override
    def _call_unpack_temp_index(
        self: _CyHIRAdapterHost, node: object
    ) -> tuple[str | None, int | None]:
        if not isinstance(node, cy.HirSubscript):
            return None, None
        obj = node.obj
        if not isinstance(obj, cy.HirNameRef):
            return None, None
        target = optional_attribute(obj, "resolved_def", None)
        if (
            not isinstance(target, cy.HirVarDecl)
            or not target.is_synthetic_call_unpack_temp
        ):
            return None, None
        index = node.index
        if not isinstance(index, cy.HirLiteral) or not isinstance(index.value, int):
            return None, None
        return obj.name, int(index.value)

    @override
    def _adapt_call_kwargs(
        self: _CyHIRAdapterHost, kwargs: Mapping[str, object]
    ) -> tuple[tuple[str, Expr], ...]:
        adapted: list[tuple[str, Expr]] = []
        seen: set[str] = set()
        for name, value in kwargs.items():
            if name in seen:
                raise UnsupportedHIRNode(value)
            seen.add(name)
            actual_value = value
            if isinstance(actual_value, cy.HirNameRef):
                target = optional_attribute(actual_value, "resolved_def", None)
                if (
                    isinstance(target, cy.HirVarDecl)
                    and target.is_synthetic_call_unpack_temp
                    and target.initializer is not None
                ):
                    actual_value = target.initializer
            elif isinstance(actual_value, cy.HirSubscript) and isinstance(
                actual_value.obj, cy.HirNameRef
            ):
                target = optional_attribute(actual_value.obj, "resolved_def", None)
                if (
                    isinstance(target, cy.HirVarDecl)
                    and target.is_synthetic_call_unpack_temp
                    and target.initializer is not None
                ):
                    rewritten = cy.HirSubscript(
                        obj=target.initializer,
                        index=actual_value.index,
                    )
                    rewritten.resolved_type = actual_value.resolved_type
                    actual_value = rewritten
            adapted.append((name, self.adapt_expr(actual_value)))
        return tuple(adapted)

    @override
    def _adapt_kwarg_unpacks(
        self: _CyHIRAdapterHost, kw_unpack_args: Sequence[object]
    ) -> tuple[KwStarArg, ...]:
        adapted: list[KwStarArg] = []
        for kw_unpack in kw_unpack_args:
            value = (
                kw_unpack.value if isinstance(kw_unpack, cy.HirKwStarArg) else kw_unpack
            )
            adapted.append(KwStarArg(self.adapt_expr(value)))
        return tuple(adapted)

    @override
    def _generic_class_name(
        self: _CyHIRAdapterHost, name: str, type_args: Sequence[object]
    ) -> str:
        if not type_args:
            return name
        return f"{name}[{', '.join(self._adapt_type_name(arg) for arg in type_args)}]"

    @override
    def _adapt_binop_name(self: _CyHIRAdapterHost, op: str) -> str:
        if op == "notin":
            return "not in"
        return op

    @override
    def _array_size(self: _CyHIRAdapterHost, size: object) -> int | str | None:
        if size is None:
            return size
        if size == "...":
            return "..."
        if isinstance(size, int):
            return size
        if isinstance(size, cy.HirLiteral) and isinstance(size.value, int):
            return int(size.value)
        if isinstance(size, cy.HirNameRef):
            resolved = optional_attribute(size, "resolved_def", None)
            initializer = optional_attribute(resolved, "initializer", None)
            if isinstance(initializer, cy.HirLiteral) and isinstance(
                initializer.value, int
            ):
                return int(initializer.value)
            return size.name
        raise UnsupportedHIRNode(size)
