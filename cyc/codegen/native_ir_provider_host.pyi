"""Static host contracts shared by native IR provider modules."""

from cyc.codegen.native_ir_provider_contracts import (
    NativeIRClassNames,
    NativeIRKind,
    NativeIRSymbol,
)
from cyc.codegen.native_ir_provider_handles import NativeIRHandle

class NativeIRProviderHost:
    def native_call_handle(
        self,
        symbol: NativeIRSymbol,
        *arguments: object,
        kind: NativeIRKind,
        class_names: NativeIRClassNames | None = ...,
        supports_add_incoming: bool = ...,
        supports_add_clause: bool = ...,
        supports_add_case: bool = ...,
        constant: object = ...,
    ) -> NativeIRHandle: ...
    def native_call_status(
        self,
        symbol: NativeIRSymbol,
        *arguments: object,
    ) -> None: ...
    def native_call_u64(
        self,
        symbol: NativeIRSymbol,
        *arguments: object,
    ) -> int: ...
    def native_call_predicate(
        self,
        symbol: NativeIRSymbol,
        *arguments: object,
    ) -> bool: ...
    def native_call_string(
        self,
        symbol: NativeIRSymbol,
        *arguments: object,
    ) -> str: ...
    def native_call_raw(
        self,
        symbol: NativeIRSymbol,
        *arguments: object,
    ) -> object: ...
    def native_context_address(self) -> int: ...
    def native_error_message(self, error: object) -> str: ...
    def track_native_result(
        self,
        result: object,
        *,
        kind: NativeIRKind,
        class_names: NativeIRClassNames | None = ...,
    ) -> NativeIRHandle: ...
    def cached_global(self, module: object, name: str) -> NativeIRHandle | None: ...
    def remember_global(
        self,
        module: object,
        name: str,
        value: NativeIRHandle,
    ) -> None: ...
