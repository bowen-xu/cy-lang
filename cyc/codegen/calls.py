"""Compose LLVM lowering capabilities for Cy function calls, callables, and string builtins."""

from __future__ import annotations

from typing import TYPE_CHECKING

from cyc.codegen.call_codegen_callable_lifecycle import (
    CallCodegenCallableLifecycleMixin,
)
from cyc.codegen.call_codegen_callable_thunks import CallCodegenCallableThunksMixin
from cyc.codegen.call_codegen_closure_capture_lifecycle import (
    CallCodegenClosureCaptureLifecycleMixin,
)
from cyc.codegen.call_codegen_closure_capture_release import (
    CallCodegenClosureCaptureReleaseMixin,
)
from cyc.codegen.call_codegen_closure_environment import (
    CallCodegenClosureEnvironmentMixin,
)
from cyc.codegen.call_codegen_closure_metadata import (
    CallCodegenClosureMetadataMixin,
)
from cyc.codegen.call_codegen_direct_invocation import CallCodegenDirectInvocationMixin
from cyc.codegen.call_codegen_dispatch_and_string_builtins import (
    CallCodegenDispatchAndStringBuiltinsMixin,
)
from cyc.codegen.call_codegen_host import CallCodegenHost
from cyc.codegen.call_codegen_string_builtins import CallCodegenStringBuiltinsMixin
from cyc.codegen.call_codegen_unicode_operations import (
    CallCodegenUnicodeOperationsMixin,
)
from cyc.codegen.call_codegen_union_thunk_dispatch import (
    CallCodegenUnionThunkDispatchMixin,
)
from cyc.codegen.call_codegen_utf8_operations import CallCodegenUtf8OperationsMixin

if TYPE_CHECKING:
    class _CallCodegenHostBase:
        pass
else:
    _CallCodegenHostBase = CallCodegenHost

__all__: list[str] = ["CallCodegenMixin"]


# Host for the composed facade is provided by the composition root.
class CallCodegenMixin(  # pyright: ignore[reportImplicitAbstractClass]
    CallCodegenDispatchAndStringBuiltinsMixin,
    CallCodegenUtf8OperationsMixin,
    CallCodegenStringBuiltinsMixin,
    CallCodegenUnicodeOperationsMixin,
    CallCodegenDirectInvocationMixin,
    CallCodegenCallableThunksMixin,
    CallCodegenUnionThunkDispatchMixin,
    CallCodegenClosureEnvironmentMixin,
    CallCodegenClosureMetadataMixin,
    CallCodegenClosureCaptureReleaseMixin,
    CallCodegenCallableLifecycleMixin,
    CallCodegenClosureCaptureLifecycleMixin,
    _CallCodegenHostBase,
):
    """Compose call dispatch, thunk, closure metadata, and lifetime generation responsibilities."""
