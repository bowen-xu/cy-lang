"""Class-level HIR type inference helpers."""

from __future__ import annotations

from cyc.hir.class_layout import class_init_functions, ordered_class_field_types
from cyc.hir.nodes import HirAssign, HirAttr, HirClass, HirFunction, HirNameRef, HirType


class ClassInferenceMixin:
    """Infer class metadata shared by field access and method resolution."""

    def _infer_class(self, cls: HirClass):
        """Infer field types from ``__init__`` overloads and record methods."""
        if id(cls) in self._inferred_classes:
            return
        if id(cls) in self._inferring_classes:
            return
        self._inferring_classes.add(id(cls))
        self._normalize_class_protocol_impls(cls)
        prev_class = self._current_class
        self._current_class = cls
        fields: dict[str, HirType] = {}
        methods: dict[str, HirFunction] = {}
        functions = [member for member in cls.members if isinstance(member, HirFunction)]
        for member in functions:
            methods[member.source_name or member.name] = member

        base_type = self._resolve_type(getattr(cls, "base_type", None))
        if isinstance(base_type, HirType):
            cls.base_type = base_type
        base_name = getattr(base_type, "name", None)
        base_cls = self._classes.get(base_name) if base_name else None
        if base_cls is not None:
            self._infer_class(base_cls)

        init_members = class_init_functions(cls)
        for member in init_members:
            self._infer_function(member)
            self._collect_init_field_types(member, fields)

        cls._direct_field_types = fields
        cls._field_types = ordered_class_field_types(cls, self._classes)
        cls._method_defs = methods
        for member in functions:
            if member not in init_members:
                self._infer_function(member)
        self._current_class = prev_class
        self._inferring_classes.discard(id(cls))
        self._inferred_classes.add(id(cls))

    def _collect_init_field_types(self, member: HirFunction, fields: dict[str, HirType]) -> None:
        for stmt in member.body:
            if not isinstance(stmt, HirAssign):
                continue
            target = stmt.target
            if isinstance(target, HirAttr) and isinstance(target.obj, HirNameRef) and target.obj.name == "self":
                fields[target.name] = stmt.value.resolved_type
