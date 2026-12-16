"""Define callable storage metadata shared across expression helpers."""

from __future__ import annotations

from typing import TypedDict

from cyc.mir.callable_storage_abi import CallableStorageAbi

__all__: list[str] = [
    "CallableStorageMetadata",
    "OptionalCallableAbis",
    "callable_storage_metadata_for_abi",
]


OptionalCallableAbis = tuple[str | None, ...]


class CallableStorageMetadata(TypedDict, total=False):
    """Describe the recursive callable ABI projection of a storage node."""

    callable_storage_abi: CallableStorageAbi | None
    callable_abi: str | None
    legacy_callable_boundary: bool
    ref_inner_callable_abi: str | None
    ref_inner_callable_storage_abi: CallableStorageAbi | None


def callable_storage_metadata_for_abi(
    abi: CallableStorageAbi | None,
) -> CallableStorageMetadata:
    """Build minimal MIR storage metadata directly from a recursive ABI node.

    Args:
        abi: Authoritative recursive callable storage ABI.

    Returns:
        Minimal metadata carrying the recursive ABI and direct callable/ref flags.
    """

    if abi is None:
        return {}
    metadata: CallableStorageMetadata = {"callable_storage_abi": abi}
    if abi.kind == "callable":
        metadata["callable_abi"] = "clean"
    elif abi.kind == "ref":
        inner = abi.child("ref")
        if inner is not None:
            metadata["ref_inner_callable_storage_abi"] = inner
            if inner.kind == "callable":
                metadata["ref_inner_callable_abi"] = "clean"
    return metadata
