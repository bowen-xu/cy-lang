"""Backend-agnostic text matching helpers for LLVM IR tests."""

from __future__ import annotations

import re


_QUOTED_IDENTIFIER_PATTERN = re.compile(r'([%@])"([^"]+)"')


def normalize_ir_identifiers(ir: str) -> str:
    """Strip optional quotes from LLVM identifiers without altering types, instructions, or ABI text."""

    return _QUOTED_IDENTIFIER_PATTERN.sub(r"\1\2", ir)


def ir_symbol_pattern(name: str) -> str:
    """Return a regex pattern matching both quoted and bare LLVM global symbols."""

    return rf'@"?{re.escape(name)}"?'


def ir_define_pattern(
    name: str,
    return_type: str = "i64",
    *,
    internal: bool = False,
) -> str:
    """Return a regex pattern matching an LLVM function definition header."""

    linkage = r"internal\s+" if internal else ""
    return rf"define\s+{linkage}{re.escape(return_type)}\s+{ir_symbol_pattern(name)}\b"


def ir_call_pattern(
    name: str,
    return_type: str = "i64",
    *,
    invoke: bool = False,
) -> str:
    """Return a regex pattern matching an LLVM ``call`` (or ``call``/``invoke``) instruction."""

    operation = r"(?:call|invoke)" if invoke else "call"
    return rf"{operation}\s+{re.escape(return_type)}\s+{ir_symbol_pattern(name)}\("


def extract_ir_function(ir: str, name: str) -> str:
    """Extract a single LLVM function definition by its stable symbol name.

    Args:
        ir: Full LLVM module text.
        name: Function name without ``@`` or quotes.

    Returns:
        Text from the target ``define`` up to the next function definition.

    Raises:
        ValueError: If the target function definition does not exist in the module.
    """

    header_pattern = re.compile(
        rf"^define\b[^\n]*{ir_symbol_pattern(name)}\s*\(",
        re.MULTILINE,
    )
    match = header_pattern.search(ir)
    if match is None:
        raise ValueError(f"missing LLVM function definition: {name}")
    next_definition = re.search(r"^define\b", ir[match.end() :], re.MULTILINE)
    if next_definition is None:
        return ir[match.start() :]
    end = match.end() + next_definition.start()
    return ir[match.start() : end]
