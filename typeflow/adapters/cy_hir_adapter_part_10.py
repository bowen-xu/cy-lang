"""CyHIRAdapter 的第 10 个有界职责分片。"""

from __future__ import annotations

__all__: list[str] = ["CyHIRAdapterPart10"]

from typeflow.adapters.cy_hir import cy
from typeflow.adapters.hir import UnsupportedHIRNode
from typeflow.adapters.metadata import optional_attribute
from typeflow.model import Expr, KwStarArg, StarArg


class CyHIRAdapterPart10:
    """保留原协作类方法契约的内部实现分片。"""

    def _adapt_call_args_for_call(self, node: object) -> tuple[Expr, ...]:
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
            temp_name, position = self._call_unpack_temp_index(node.args[index])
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

    def _call_unpack_temp_index(self, node: object) -> tuple[str | None, int | None]:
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

    def _adapt_call_kwargs(
        self, kwargs: dict[str, object]
    ) -> tuple[tuple[str, Expr], ...]:
        adapted: list[tuple[str, Expr]] = []
        seen: set[str] = set()
        for name, value in kwargs.items():
            if name in seen:
                raise UnsupportedHIRNode(value)
            seen.add(name)
            adapted.append((name, self.adapt_expr(value)))
        return tuple(adapted)

    def _adapt_kwarg_unpacks(
        self, kw_unpack_args: list[object]
    ) -> tuple[KwStarArg, ...]:
        adapted: list[KwStarArg] = []
        for kw_unpack in kw_unpack_args:
            value = (
                kw_unpack.value if isinstance(kw_unpack, cy.HirKwStarArg) else kw_unpack
            )
            adapted.append(KwStarArg(self.adapt_expr(value)))
        return tuple(adapted)

    def _generic_class_name(self, name: str, type_args: list[object]) -> str:
        if not type_args:
            return name
        return f"{name}[{', '.join(self._adapt_type_name(arg) for arg in type_args)}]"

    def _adapt_binop_name(self, op: str) -> str:
        if op == "notin":
            return "not in"
        return op

    def _array_size(self, size: object) -> int | str | None:
        if size is None or size == "...":
            return size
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
