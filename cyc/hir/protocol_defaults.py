"""HIR function materialization for protocol default methods."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirFunction,
    HirParam,
    HirProtocol,
    HirProtocolMethod,
    HirUnresolvedType,
    HirVrefType,
)
from cyc.hir.symbol_identity import set_function_source_name

__all__: list[str] = ["protocol_default_function"]


def protocol_default_function(
    protocol: HirProtocol, method: HirProtocolMethod
) -> HirFunction | None:
    """Return the internal function hosting a protocol default method body.

    Args:
        protocol: Protocol declaring the default method.
        method: Protocol method to materialize.

    Returns:
        Default method function, or ``None`` if it has no body.
    """
    if not method.body:
        return None
    existing = method.default_function
    if isinstance(existing, HirFunction):
        return existing

    owner_name = method.declaring_protocol_name or protocol.name
    params = [_clone_param(param) for param in method.params]
    if params and params[0].name == "self":
        params[0].type_annotation = HirVrefType(
            inner=HirUnresolvedType(name=owner_name)
        )

    func = HirFunction(
        name=f"cy_protocol_default_{owner_name}_{_safe_method_name(method.name)}",
        generic_params=list(method.generic_params),
        params=params,
        return_type=method.return_type,
        body=list(method.body),
    )
    set_function_source_name(func, method.name)
    func.owner_protocol_name = owner_name
    func.is_protocol_default_method = True
    method.default_function = func
    return func


def _clone_param(param: HirParam) -> HirParam:
    return HirParam(
        name=param.name,
        type_annotation=param.type_annotation,
        default=param.default,
        is_args=param.is_args,
        is_kwargs=param.is_kwargs,
        literal_list_only=param.literal_list_only,
    )


def _safe_method_name(name: str) -> str:
    return name.replace("__", "_dunder_")
