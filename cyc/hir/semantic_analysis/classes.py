"""Class-level HIR type inference helpers."""

from __future__ import annotations

from cyc.hir.nodes import HirAssign, HirAttr, HirClass, HirFunction, HirNameRef, HirType


class ClassInferenceMixin:
    """Infer class metadata shared by field access and method resolution."""

    def _infer_class(self, cls: HirClass):
        """Infer field types from ``__init__`` overloads and record methods."""
        prev_class = self._current_class
        self._current_class = cls
        fields: dict[str, HirType] = {}
        methods: dict[str, HirFunction] = {}
        functions = [member for member in cls.members if isinstance(member, HirFunction)]
        for member in functions:
            methods[member.source_name or member.name] = member

        init_members = self._class_init_functions(cls, functions)
        for member in init_members:
            self._infer_function(member)
            self._collect_init_field_types(member, fields)

        cls._field_types = fields
        cls._method_defs = methods
        for member in functions:
            if member not in init_members:
                self._infer_function(member)
        self._current_class = prev_class

    def _collect_init_field_types(self, member: HirFunction, fields: dict[str, HirType]) -> None:
        for stmt in member.body:
            if not isinstance(stmt, HirAssign):
                continue
            target = stmt.target
            if isinstance(target, HirAttr) and isinstance(target.obj, HirNameRef) and target.obj.name == "self":
                fields[target.name] = stmt.value.resolved_type

    def _class_init_functions(self, cls: HirClass, functions: list[HirFunction]) -> list[HirFunction]:
        overloads = cls.scope.lookup_overloads("__init__") if cls.scope else None
        if overloads is not None:
            return list(overloads.funcs)
        return [
            member for member in functions
            if member.name == "__init__" or member.name.endswith("__init__")
        ]
