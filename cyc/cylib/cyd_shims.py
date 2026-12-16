"""Specialization shims compiled into `.cyd` chunks.

A shim is a tiny generated Cy module that instantiates provider generic
templates with concrete type descriptors and exports one non-generic entry per
request. It is compiled with the provider externalized, so the chunk only adds
the specialized code and references the provider's base object for everything
else.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Final

from cyc.cylib.errors import CydCacheError
from cyc.cylib.manifest import CylibManifest, FunctionSignature, TypeDescriptor

__all__: list[str] = [
    "DynamicEntryRequest",
    "ShimEntry",
    "SpecializationShim",
    "render_specialization_shim",
]

_IDENTIFIER: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True, slots=True)
class DynamicEntryRequest:
    """One dynamic entrypoint requested by a caller.

    Attributes:
        template: Qualified provider callable (``add`` or ``Counter.bump``) or
            generic class name (``Box``) when ``is_class_template`` is ``True``.
        type_arguments: Type descriptors for concrete-specialized generic
            entrypoints; empty for direct or witness-generic entrypoints.
        witness_driven: Whether to emit a single universal value-witness /
            type-descriptor generic entrypoint shared across arbitrary ``T``.
        is_class_template: Whether ``template`` names a generic class to
            instantiate into a `.cyd` chunk.
        target_symbol: Optional canonical provider symbol exported by the chunk.
    """

    template: str
    type_arguments: tuple[TypeDescriptor, ...] = ()
    witness_driven: bool = False
    is_class_template: bool = False
    target_symbol: str | None = None

    def __post_init__(self) -> None:
        if self.witness_driven and self.type_arguments:
            raise CydCacheError(
                "witness_driven dynamic requests must not fix concrete type_arguments"
            )
        if self.is_class_template and not self.type_arguments:
            raise CydCacheError("generic class dynamic requests require concrete type_arguments")

    @classmethod
    def witness_generic(cls, template: str) -> DynamicEntryRequest:
        """Request a single universal value-witness dynamic entrypoint for ``template``."""

        return cls(template=template, witness_driven=True)

    def key(self) -> str:
        """Return the stable cache key of the request."""

        if self.witness_driven:
            return f"{self.template}[<witness>]"
        if not self.type_arguments:
            return self.template
        prefix = "class:" if self.is_class_template else ""
        return f"{prefix}{self.template}[{';'.join(item.key() for item in self.type_arguments)}]"


@dataclass(frozen=True, slots=True)
class ShimEntry:
    """One exported entry of a shim module."""

    request: DynamicEntryRequest
    function_name: str
    symbol: str


@dataclass(frozen=True, slots=True)
class SpecializationShim:
    """Generated shim source and the entries it exports."""

    module_name: str
    source: str
    entries: tuple[ShimEntry, ...]
    requires_witness_runtime: bool = False


def render_specialization_shim(
    manifest: CylibManifest,
    requests: list[DynamicEntryRequest],
    *,
    shim_module: str,
) -> SpecializationShim:
    """Render a shim module instantiating generic provider functions.

    Args:
        manifest: Provider manifest supplying authoritative signatures.
        requests: Specialized requests (each with type descriptors).
        shim_module: Module name of the shim; prefixes every exported symbol.

    Returns:
        The shim source and its entries.

    Raises:
        CydCacheError: If a request does not name a generic module function or
            supplies the wrong number of type descriptors.
    """

    if not _IDENTIFIER.match(shim_module):
        raise CydCacheError(f"invalid shim module name {shim_module!r}")
    imported: set[str] = set()
    bodies: list[str] = []
    entries: list[ShimEntry] = []
    for request in requests:
        digest = hashlib.sha256(request.key().encode("utf-8")).hexdigest()[:12]
        if request.is_class_template:
            cls_sig = manifest.find_class(request.template)
            if cls_sig is None or not cls_sig.generic_params:
                raise CydCacheError(
                    f"generic class dynamic entry not found in manifest: {request.template!r}"
                )
            if len(cls_sig.generic_params) != len(request.type_arguments):
                raise CydCacheError(
                    f"{request.template!r} expects {len(cls_sig.generic_params)} type descriptors, "
                    + f"got {len(request.type_arguments)}"
                )
            imported.add(cls_sig.name)
            for item in request.type_arguments:
                _collect_manifest_class_imports(manifest, item.name, imported)
            fn_name = f"touch_{digest}"
            type_args = ", ".join(item.name for item in request.type_arguments)
            bodies.append(
                f"def {fn_name}(instance: cref[{cls_sig.name}[{type_args}]]) -> None:\n"
                + "    return None"
            )
            entries.append(
                ShimEntry(
                    request=request,
                    function_name=fn_name,
                    symbol=request.target_symbol or f"{shim_module}__{fn_name}",
                )
            )
            continue
        signature = _generic_signature(manifest, request)
        imported.add(signature.name)
        function_name = f"entry_{digest}"
        bodies.append(_render_entry(signature, request, function_name))
        entries.append(
            ShimEntry(
                request=request,
                function_name=function_name,
                symbol=request.target_symbol or f"{shim_module}__{function_name}",
            )
        )
    header = f"from {manifest.module_name} import {', '.join(sorted(imported))}\n"
    return SpecializationShim(
        module_name=shim_module,
        source=header + "\n" + "\n\n".join(bodies) + "\n",
        entries=tuple(entries),
    )


def _generic_signature(manifest: CylibManifest, request: DynamicEntryRequest) -> FunctionSignature:
    """Validate that ``request`` names a generic module-level function."""

    signature = manifest.find_function(request.template)
    if signature is None or "." in signature.qualified_name:
        raise CydCacheError(
            f"specialized dynamic entries must name a generic module function: {request.template!r}"
        )
    if not signature.generic_params:
        raise CydCacheError(f"{request.template!r} is not generic; request it without types")
    if len(signature.generic_params) != len(request.type_arguments):
        raise CydCacheError(
            f"{request.template!r} expects {len(signature.generic_params)} type descriptors, "
            + f"got {len(request.type_arguments)}"
        )
    if any(param.kind != "positional" for param in signature.params):
        raise CydCacheError(f"{request.template!r}: variadic templates have no dynamic entry")
    return signature


def _render_entry(
    signature: FunctionSignature, request: DynamicEntryRequest, function_name: str
) -> str:
    """Render one exported entry forwarding to the instantiated template."""

    names = [_generic_name(param) for param in signature.generic_params]
    substitution = {
        name: item.name for name, item in zip(names, request.type_arguments, strict=True)
    }
    params = ", ".join(
        f"{param.name}: {_substitute(param.annotation, substitution)}"
        if param.annotation
        else param.name
        for param in signature.params
    )
    arguments = ", ".join(param.name for param in signature.params)
    returns = (
        f" -> {_substitute(signature.return_type, substitution)}" if signature.return_type else ""
    )
    call = f"{signature.name}({arguments})"
    statement = f"return {call}" if signature.return_type else call
    return f"def {function_name}({params}){returns}:\n    {statement}"


def _generic_name(declaration: str) -> str:
    """Return the parameter name of ``T``, ``T: Proto``, or ``T = Default``."""

    return declaration.split(":", 1)[0].split("=", 1)[0].strip()


def _collect_manifest_class_imports(
    manifest: CylibManifest,
    type_name: str,
    imported: set[str],
) -> None:
    """Import any provider-defined class referenced inside a type argument expression."""

    for match in re.finditer(r"\b[A-Za-z_][A-Za-z0-9_]*\b", type_name):
        token = match.group(0)
        if manifest.find_class(token) is not None:
            imported.add(token)


def _substitute(annotation: str, substitution: dict[str, str]) -> str:
    """Replace generic parameter names with concrete type names on word boundaries."""

    result = annotation
    for name, concrete in substitution.items():
        result = re.sub(rf"\b{re.escape(name)}\b", concrete, result)
    return result
