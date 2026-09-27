"""Class and interface summaries for TypeFlow."""

from __future__ import annotations

from dataclasses import dataclass

from typeflow.functions import FunctionDef

__all__: list[str] = ["ClassDef", "FieldDef", "InterfaceDef"]


@dataclass(frozen=True)
class FieldDef:
    """表示 TypeFlow 的 FieldDef 领域对象或协作职责。"""

    name: str
    annotation: str


@dataclass(frozen=True)
class ClassDef:
    """表示 TypeFlow 的 ClassDef 领域对象或协作职责。"""

    name: str
    fields: tuple[FieldDef, ...] = ()
    methods: tuple[FunctionDef, ...] = ()
    bases: tuple[str, ...] = ()
    implements: tuple[str, ...] = ()
    associated_types: dict[str, str | None] | None = None
    type_params: tuple[str, ...] = ()
    module: str | None = None
    type_param_defaults: dict[str, str] | None = None
    type_param_bounds: dict[str, str] | None = None


@dataclass(frozen=True)
class InterfaceDef:
    """表示 TypeFlow 的 InterfaceDef 领域对象或协作职责。"""

    name: str
    methods: tuple[FunctionDef, ...] = ()
    associated_types: dict[str, str | None] | None = None
    bases: tuple[str, ...] = ()
    module: str | None = None
