"""Scoped caller-forced dynamic truncation state shared with MIR lowering.

When a caller passes ``--cylib-dynamic MODULE``, MIR lowering externalizes
compile-time generic specializations originating from ``MODULE`` instead of
emitting local template bodies, and records their structured type bindings here
so the link plan can request the matching `.cyd` chunks without reverse-parsing
mangled symbol names.
"""

from __future__ import annotations

from collections.abc import Generator, Iterable, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.nodes import HirClass, HirFunction, HirNode, HirVarDecl
from cyc.hir.type_identity import format_cy_source_type
from cyc.hir.type_nodes import (
    HirArrayType,
    HirConstType,
    HirCrefType,
    HirFuncType,
    HirGenericClassType,
    HirPtrType,
    HirRefType,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
    HirVrefType,
)

__all__: list[str] = [
    "ForcedSpecialization",
    "ForcedTruncationSession",
    "forced_dynamic_session",
    "is_forced_dynamic_module",
    "record_forced_specialization",
]


@dataclass(frozen=True, slots=True)
class ForcedSpecialization:
    """Structured generic specialization truncated to a `.cyd` dynamic entry."""

    provider_module: str
    template: str
    is_class: bool
    type_names: tuple[str, ...]
    primary_symbol: str


@dataclass(slots=True)
class ForcedTruncationSession:
    """Mutable per-compilation collector of truncated generic specializations."""

    modules: frozenset[str]
    specializations: list[ForcedSpecialization] = field(default_factory=list[ForcedSpecialization])

    def add(self, spec: ForcedSpecialization) -> None:
        """Record ``spec`` once, preserving first-seen order."""

        if spec not in self.specializations:
            self.specializations.append(spec)

    def for_module(self, module_name: str) -> tuple[ForcedSpecialization, ...]:
        """Return every truncated specialization belonging to ``module_name``."""

        return tuple(spec for spec in self.specializations if spec.provider_module == module_name)


_ACTIVE_SESSION: ContextVar[ForcedTruncationSession | None] = ContextVar(
    "cyc_cylib_forced_truncation_session",
    default=None,
)


@contextmanager
def forced_dynamic_session(
    modules: Iterable[str],
) -> Generator[ForcedTruncationSession]:
    """Activate caller-forced dynamic truncation for ``modules`` in the current context."""

    session = ForcedTruncationSession(modules=frozenset(modules))
    token = _ACTIVE_SESSION.set(session)
    try:
        yield session
    finally:
        _ACTIVE_SESSION.reset(token)


def is_forced_dynamic_module(module_name: str) -> bool:
    """Return whether ``module_name`` is currently forced onto the `.cyd` dynamic rail."""

    session = _ACTIVE_SESSION.get()
    return session is not None and module_name in session.modules


def record_forced_specialization(
    decl: HirNode,
    classes: Mapping[str, HirClass],
    *,
    abi_symbol: str | None = None,
) -> bool:
    """Record a truncated generic specialization if eligible for `.cyd` compilation.

    Returns:
        ``True`` when ``decl`` was recorded and should be externalized by MIR
        lowering; ``False`` for non-generic specializations (such as variadics)
        that must remain local.
    """

    session = _ACTIVE_SESSION.get()
    if session is None:
        return False
    origin = decl.provenance.origin_module_name
    if origin is None or origin not in session.modules:
        return False
    if isinstance(decl, HirFunction):
        return _record_generic_function(session, decl, origin, classes, abi_symbol)
    if isinstance(decl, HirClass):
        return _record_generic_class(session, decl, origin, classes)
    return False


def _record_generic_function(
    session: ForcedTruncationSession,
    decl: HirFunction,
    origin: str,
    classes: Mapping[str, HirClass],
    abi_symbol: str | None,
) -> bool:
    if not decl.specialization.is_instance(FunctionSpecializationKind.GENERIC):
        return False
    template = decl.specialization.template_for(FunctionSpecializationKind.GENERIC)
    if template is None or not template.generic_params:
        return False
    if (template.source_name or decl.source_name).startswith("_"):
        return False
    generic_names = tuple(param.name for param in template.generic_params)
    bindings: dict[str, HirType] = {}
    name_set = frozenset(generic_names)
    for t_param, i_param in zip(template.params, decl.params, strict=False):
        concrete_param_type = (
            i_param.surface_type_annotation or i_param.type_annotation or i_param.resolved_type
        )
        _unify(
            t_param.type_annotation,
            concrete_param_type,
            name_set,
            bindings,
            classes,
        )
    _unify(template.return_type, decl.return_type, name_set, bindings, classes)
    if not all(name in bindings for name in generic_names):
        return False
    if not all(
        _type_is_visible_to_provider(bindings[name], origin, classes)
        for name in generic_names
    ):
        return False
    type_names = tuple(_format_surface_type(bindings[name], classes) for name in generic_names)
    session.add(
        ForcedSpecialization(
            provider_module=origin,
            template=template.source_name or decl.source_name,
            is_class=False,
            type_names=type_names,
            primary_symbol=abi_symbol or decl.name,
        )
    )
    return True


def _record_generic_class(
    session: ForcedTruncationSession,
    decl: HirClass,
    origin: str,
    classes: Mapping[str, HirClass],
) -> bool:
    template = decl.generic_class_template
    if not decl.is_generic_class_instance or template is None or not template.generic_params:
        return False
    if template.name.startswith("_"):
        return False
    generic_names = tuple(param.name for param in template.generic_params)
    bindings: dict[str, HirType] = {}
    name_set = frozenset(generic_names)
    for member in template.members:
        if isinstance(member, HirVarDecl):
            concrete = decl.field_types.get(member.name) or decl.direct_field_types.get(member.name)
            _unify(member.type_annotation, concrete, name_set, bindings, classes)
    if not all(name in bindings for name in generic_names):
        t_methods = {m.source_name: m for m in template.members if isinstance(m, HirFunction)}
        for member in decl.members:
            if not isinstance(member, HirFunction):
                continue
            t_method = t_methods.get(member.source_name)
            if t_method is None:
                continue
            for t_param, i_param in zip(t_method.params, member.params, strict=False):
                concrete_param_type = (
                    i_param.surface_type_annotation
                    or i_param.type_annotation
                    or i_param.resolved_type
                )
                _unify(
                    t_param.type_annotation,
                    concrete_param_type,
                    name_set,
                    bindings,
                    classes,
                )
            _unify(t_method.return_type, member.return_type, name_set, bindings, classes)
    if not all(name in bindings for name in generic_names):
        return False
    if not all(
        _type_is_visible_to_provider(bindings[name], origin, classes)
        for name in generic_names
    ):
        return False
    type_names = tuple(_format_surface_type(bindings[name], classes) for name in generic_names)
    first_method = next(
        (m.name for m in decl.members if isinstance(m, HirFunction)),
        "__init__",
    )
    session.add(
        ForcedSpecialization(
            provider_module=origin,
            template=template.name,
            is_class=True,
            type_names=type_names,
            primary_symbol=f"{origin}__{decl.name}__{first_method}",
        )
    )
    return True


def _unify(
    pattern: HirType | None,
    concrete: HirType | None,
    generic_names: frozenset[str],
    bindings: dict[str, HirType],
    classes: Mapping[str, HirClass],
) -> None:
    if pattern is None or concrete is None:
        return
    if isinstance(pattern, HirUnresolvedType) and pattern.name in generic_names:
        _ = bindings.setdefault(pattern.name, concrete)
        return
    single_inner_types = (
        HirRefType,
        HirCrefType,
        HirPtrType,
        HirVrefType,
        HirConstType,
        HirTypeObjectType,
        HirArrayType,
    )
    if (
        isinstance(pattern, single_inner_types)
        and isinstance(concrete, single_inner_types)
        and type(pattern) is type(concrete)
    ):
        _unify(pattern.inner, concrete.inner, generic_names, bindings, classes)
        return
    if isinstance(pattern, HirTupleType) and isinstance(concrete, HirTupleType):
        for p_elem, c_elem in zip(pattern.elements, concrete.elements, strict=False):
            _unify(p_elem, c_elem, generic_names, bindings, classes)
        return
    if (
        isinstance(pattern, (HirVariantType, HirUnionType))
        and isinstance(concrete, (HirVariantType, HirUnionType))
        and type(pattern) is type(concrete)
    ):
        for p_item, c_item in zip(pattern.members, concrete.members, strict=False):
            _unify(p_item, c_item, generic_names, bindings, classes)
        return
    if isinstance(pattern, HirFuncType) and isinstance(concrete, HirFuncType):
        for p_arg, c_arg in zip(pattern.params, concrete.params, strict=False):
            _unify(p_arg, c_arg, generic_names, bindings, classes)
        _unify(pattern.return_type, concrete.return_type, generic_names, bindings, classes)
        return
    if isinstance(pattern, HirGenericClassType):
        if isinstance(concrete, HirCrefType):
            concrete = concrete.inner
        if isinstance(concrete, HirGenericClassType) and pattern.name == concrete.name:
            for p_arg, c_arg in zip(pattern.type_args, concrete.type_args, strict=False):
                _unify(p_arg, c_arg, generic_names, bindings, classes)
            return
        if isinstance(concrete, HirUnresolvedType):
            cls = classes.get(concrete.name)
            if (
                cls is not None
                and cls.is_generic_class_instance
                and cls.generic_class_template is not None
                and cls.generic_class_template.name == pattern.name
                and cls.generic_type_args
            ):
                for p_arg, c_arg in zip(
                    pattern.type_args, cls.generic_type_args, strict=False
                ):
                    _unify(p_arg, c_arg, generic_names, bindings, classes)


def _type_is_visible_to_provider(
    typ: HirType,
    provider_module: str,
    classes: Mapping[str, HirClass],
) -> bool:
    """Return whether ``typ`` is visible inside a standalone `.cyd` chunk for ``provider_module``."""

    single_inner_types = (
        HirRefType,
        HirCrefType,
        HirPtrType,
        HirVrefType,
        HirConstType,
        HirTypeObjectType,
        HirArrayType,
    )
    if isinstance(typ, single_inner_types):
        return _type_is_visible_to_provider(typ.inner, provider_module, classes)
    if isinstance(typ, HirTupleType):
        return all(
            _type_is_visible_to_provider(elem, provider_module, classes)
            for elem in typ.elements
        )
    if isinstance(typ, (HirVariantType, HirUnionType)):
        return all(
            _type_is_visible_to_provider(member, provider_module, classes)
            for member in typ.members
        )
    if isinstance(typ, HirFuncType):
        return all(
            _type_is_visible_to_provider(param, provider_module, classes)
            for param in typ.params
        ) and (
            typ.return_type is None
            or _type_is_visible_to_provider(typ.return_type, provider_module, classes)
        )
    if isinstance(typ, HirGenericClassType):
        cls = classes.get(typ.name)
        if cls is not None and cls.provenance.origin_module_name != provider_module:
            return False
        return all(
            _type_is_visible_to_provider(arg, provider_module, classes)
            for arg in typ.type_args
        )
    if isinstance(typ, HirUnresolvedType):
        cls = classes.get(typ.name)
        if cls is None:
            return True
        if cls.provenance.builtin_module is not None:
            return True
        origin = cls.provenance.origin_module_name
        if origin is None and cls.generic_class_template is not None:
            origin = cls.generic_class_template.provenance.origin_module_name
        if origin != provider_module:
            return False
        if cls.is_generic_class_instance and cls.generic_class_template is not None:
            tpl = cls.generic_class_template
            names = tuple(p.name for p in tpl.generic_params)
            bindings: dict[str, HirType] = {}
            for member in tpl.members:
                if isinstance(member, HirVarDecl):
                    concrete = cls.field_types.get(member.name) or cls.direct_field_types.get(
                        member.name
                    )
                    _unify(member.type_annotation, concrete, frozenset(names), bindings, classes)
            return all(
                name in bindings
                and _type_is_visible_to_provider(bindings[name], provider_module, classes)
                for name in names
            )
    return True


def _format_surface_type(typ: HirType, classes: Mapping[str, HirClass]) -> str:
    """Format a concrete HIR type back into surface Cy syntax for shim generation."""

    if isinstance(typ, HirUnresolvedType):
        cls = classes.get(typ.name)
        if cls is not None and cls.is_generic_class_instance and cls.generic_class_template:
            tpl = cls.generic_class_template
            names = tuple(p.name for p in tpl.generic_params)
            bindings: dict[str, HirType] = {}
            for member in tpl.members:
                if isinstance(member, HirVarDecl):
                    concrete = cls.field_types.get(member.name) or cls.direct_field_types.get(
                        member.name
                    )
                    _unify(member.type_annotation, concrete, frozenset(names), bindings, classes)
            if all(name in bindings for name in names):
                args = ", ".join(_format_surface_type(bindings[n], classes) for n in names)
                return f"{tpl.name}[{args}]"
    return format_cy_source_type(typ)
