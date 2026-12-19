"""The modes of the TypeFlow return gate, resolved without loading the TypeFlow engine.

Every compile resolves its gate mode, and under the default ``off`` the engine is never used.
Importing anything from the ``typeflow`` package runs its whole engine, an import that every
compile would otherwise pay for, so these definitions live with the compiler instead of in that
package. ``typeflow.cy_bridge`` re-exports them under the names the bridge publishes.
"""

from __future__ import annotations

import os
from typing import Final

__all__: list[str] = [
    "CY_TYPEFLOW_RETURN_GATE_ENV",
    "CY_TYPEFLOW_RETURN_GATE_MODES",
    "CyTypeFlowBridgeError",
    "normalize_cy_typeflow_return_gate_mode",
]

CY_TYPEFLOW_RETURN_GATE_ENV: Final[str] = "CY_TYPEFLOW_RETURN_GATE"
CY_TYPEFLOW_RETURN_GATE_MODES: Final = ("off", "audit", "enforce", "apply")


class CyTypeFlowBridgeError(Exception):
    """Base error for Cy-to-TypeFlow bridge failures."""


def normalize_cy_typeflow_return_gate_mode(mode: str | None) -> str:
    """Normalize the Cy TypeFlow return gate mode.

    Args:
        mode: Mode requested by the caller, or ``None`` to read the environment variable
            ``CY_TYPEFLOW_RETURN_GATE``, which is ``off`` when it is not set.

    Returns:
        The mode in lower case, without surrounding whitespace.

    Raises:
        CyTypeFlowBridgeError: If the mode is not one of ``CY_TYPEFLOW_RETURN_GATE_MODES``.
    """
    if mode is None:
        mode = os.environ.get(CY_TYPEFLOW_RETURN_GATE_ENV, "off")
    normalized = str(mode).strip().lower()
    if normalized not in CY_TYPEFLOW_RETURN_GATE_MODES:
        known = ", ".join(CY_TYPEFLOW_RETURN_GATE_MODES)
        raise CyTypeFlowBridgeError(
            f"unknown Cy TypeFlow return gate mode {mode!r}; expected one of: {known}"
        )
    return normalized
