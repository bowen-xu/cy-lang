"""Pinned policy and value objects for the Cy LLJIT backend audit."""

from __future__ import annotations

from dataclasses import dataclass

__all__: list[str] = []


SCAN_ROOTS: tuple[str, ...] = ("cyc", "tools", "tests")
COMPILER_TOOLS: frozenset[str] = frozenset({"clang", "clang++", "c++"})
LINKER_AND_ARCHIVE_TOOLS: frozenset[str] = frozenset(
    {
        "ar",
        "ld",
        "ld.lld",
        "ld64",
        "ld64.lld",
        "lld",
        "llvm-ar",
        "ranlib",
        "wasm-ld",
    }
)
EXTERNAL_BUILD_TOOLS: frozenset[str] = COMPILER_TOOLS | LINKER_AND_ARCHIVE_TOOLS
COMPILER_TOOL_WRAPPERS: frozenset[str] = frozenset({"env", "xcrun"})
CURRENT_ALLOWED_HITS: tuple[tuple[str, str, str, str], ...] = (
    (
        "tests/unit/codegen_ir_helpers.py",
        "llvmlite_ir_import",
        "llvmlite.ir",
        "tests",
    ),
    (
        "tools/codegen_ir_helpers.py",
        "llvmlite_ir_import",
        "llvmlite.ir",
        "tooling",
    ),
)
CURRENT_ALLOWED_PRODUCER_IR_SYMBOLS: frozenset[str] = frozenset(
    {
        "create_array_type",
        "create_constant",
        "create_double_type",
        "create_float_type",
        "create_function",
        "create_function_type",
        "create_global_variable",
        "create_int_type",
        "create_ir_builder_at",
        "create_literal_struct_type",
        "create_module",
        "create_pointer_type",
        "create_void_type",
    }
)
CURRENT_ALLOWED_PRODUCER_CODEGEN_IR_SYMBOLS: frozenset[str] = frozenset(
    {
        "create_array_type",
        "create_constant",
        "create_double_type",
        "create_float_type",
        "create_function",
        "create_function_type",
        "create_global_variable",
        "create_int_type",
        "create_ir_builder_at",
        "create_literal_struct_type",
        "create_module",
        "create_pointer_type",
        "create_void_type",
    }
)
CURRENT_ALLOWED_PRODUCER_CODEGEN_IR_IMPORTS: frozenset[str] = frozenset()
CURRENT_ALLOWED_PRODUCER_IR_GROUPS: frozenset[str] = frozenset(
    {
        "builder",
        "constant",
        "debug_info",
        "eh",
        "module_function",
        "provider",
        "type",
    }
)
PRODUCER_IR_MIGRATION_GROUP_ORDER: tuple[str, ...] = (
    "type",
    "provider",
    "constant",
    "module_function",
    "builder",
    "eh",
    "debug_info",
)
PRODUCER_IR_FACTORY_CLASS_NAMES: frozenset[str] = frozenset(
    {
        "IRFactoryProviderMixin",
        "LLVMIRTypeFactoryMixin",
        "LLVMIRModuleFactoryMixin",
        "LLVMIRBuilderFactoryMixin",
        "LLVMIRNumericBuilderFactoryMixin",
        "LLVMIRConstantFactoryMixin",
        "LLVMIREHFactoryMixin",
        "LLVMIRFactoryMixin",
    }
)
PRODUCER_IR_PROVIDER_PROTOCOL_CLASS_NAME = "IRBackendProvider"
PRODUCER_IR_IMPORT_TIME_TARGETS: tuple[str, ...] = (
    "cyc.compiler",
    "cyc.codegen.llvm_gen",
    "cyc.codegen.ir_factory",
    "cyc.codegen.ir_backend_registry",
)
PRODUCER_IR_IMPORT_TIME_FORBIDDEN_MODULES: tuple[str, ...] = (
    "cyc.codegen.ir",
    "cyc.codegen.llvmlite_ir_provider",
    "llvmlite.ir",
)


@dataclass(frozen=True)
class BackendMigrationHit:
    """Represent tooling-layer BackendMigrationHit data or behavior."""

    path: str
    line: int
    column: int
    kind: str
    symbol: str
    scope: str
    text: str


@dataclass(frozen=True)
class ProducerIRSurfaceUse:
    """Represent tooling-layer ProducerIRSurfaceUse data or behavior."""

    path: str
    line: int
    column: int
    symbol: str
    access: str
    text: str


@dataclass(frozen=True)
class ProducerIRShimImport:
    """Represent tooling-layer ProducerIRShimImport data or behavior."""

    path: str
    line: int
    column: int
    scope: str
    import_form: str
    text: str


@dataclass(frozen=True)
class SupportIRHotPathHit:
    """Represent tooling-layer SupportIRHotPathHit data or behavior."""

    path: str
    line: int
    column: int
    scope: str
    call: str
    text: str


@dataclass(frozen=True)
class SupportIRFileReferenceHit:
    """Represent tooling-layer SupportIRFileReferenceHit data or behavior."""

    path: str
    line: int
    column: int
    scope: str
    function: str
    literal: str
    text: str


@dataclass(frozen=True)
class SupportIRCacheAPIHit:
    """Represent tooling-layer SupportIRCacheAPIHit data or behavior."""

    path: str
    line: int
    column: int
    scope: str
    name: str
    text: str
