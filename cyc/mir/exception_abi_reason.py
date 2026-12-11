"""Structured reason codes and diagnostic payloads for exception ABI fallback."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import override

__all__: list[str] = [
    "ExceptionAbiFallbackCode",
    "ExceptionAbiFallbackReason",
]


class ExceptionAbiFallbackCode(Enum):
    """Stable reason codes for exception ABI eligibility."""

    LEGACY_CALLABLE_STORAGE_TARGET = "legacy_callable_storage_target"
    RUNTIME_VREF_METHOD_BOUNDARY = "runtime_vref_method_boundary"
    METHOD_OWNER_STORAGE_BOUNDARY = "method_owner_storage_boundary"
    MODULE_LIFECYCLE_BOUNDARY = "module_lifecycle_boundary"
    GENERIC_FUNCTION_TEMPLATE = "generic_function_template"
    CAPTURED_VALUE_STORAGE_BOUNDARY = "captured_value_storage_boundary"
    DECORATOR_BOUNDARY = "decorator_boundary"
    VARARGS_TEMPLATE = "varargs_template"
    KWARGS_TEMPLATE = "kwargs_template"
    UNSUPPORTED_PARAM_TYPE = "unsupported_param_type"
    UNSUPPORTED_RETURN_TYPE = "unsupported_return_type"
    UNSUPPORTED_CATCH_BINDING_PAYLOAD_ACCESS = (
        "unsupported_catch_binding_payload_access"
    )
    UNSUPPORTED_USER_EXCEPTION_PAYLOAD_REF_ESCAPE = (
        "unsupported_user_exception_payload_ref_escape"
    )
    UNSUPPORTED_BODY_OR_DYNAMIC_ABI_BOUNDARY = (
        "unsupported_body_or_dynamic_abi_boundary"
    )
    UNSUPPORTED_ZERO_COST_BOUNDARY = "unsupported_zero_cost_boundary"


@dataclass(frozen=True, slots=True)
class ExceptionAbiFallbackReason:
    """Reason code and optional arguments; strings are formatted only at diagnostic boundaries."""

    code: ExceptionAbiFallbackCode
    parameter_name: str | None = None

    def __post_init__(self) -> None:
        expects_parameter = self.code is ExceptionAbiFallbackCode.UNSUPPORTED_PARAM_TYPE
        if expects_parameter != (self.parameter_name is not None):
            raise ValueError("仅 UNSUPPORTED_PARAM_TYPE 必须携带 parameter_name")

    @override
    def __str__(self) -> str:
        if self.parameter_name is None:
            return self.code.value
        return f"{self.code.value}:{self.parameter_name}"
