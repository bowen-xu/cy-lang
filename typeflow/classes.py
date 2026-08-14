"""Class and interface summaries for TypeFlow."""

from __future__ import annotations

from dataclasses import dataclass

from typeflow.functions import FunctionDef

__all__: list[str] = ["ClassDef", "FieldDef", "InterfaceDef"]


@dataclass(frozen=True)
class FieldDef:
    name: str
    annotation: str


@dataclass(frozen=True)
class ClassDef:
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
    name: str
    methods: tuple[FunctionDef, ...] = ()
    associated_types: dict[str, str | None] | None = None
    bases: tuple[str, ...] = ()
    module: str | None = None
