"""Build stamp model: what a target depended on and what it produced.

A stamp is a small versioned JSON document written after a successful build. The next
build of the same target reads it and verifies every recorded input, import resolution,
and artifact against the current state of the filesystem. Any mismatch means the target
must be rebuilt; a stamp that cannot be parsed is treated as absent.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, cast

from cyc.compilation_inputs import CompilationInputs

__all__: list[str] = [
    "BUILD_KIND",
    "DEPENDENCY_KIND",
    "RUN_KIND",
    "STAMP_SCHEMA",
    "ArtifactDigest",
    "BuildStamp",
    "StampFormatError",
    "TargetIdentity",
    "changed_key_factors",
    "compute_target_key",
    "decode_stamp",
    "encode_stamp",
]

STAMP_SCHEMA: Final[int] = 1
BUILD_KIND: Final[str] = "build"
RUN_KIND: Final[str] = "run"
DEPENDENCY_KIND: Final[str] = "dependency"


class StampFormatError(ValueError):
    """Raised when a build stamp does not have the documented shape."""


@dataclass(frozen=True, slots=True)
class TargetIdentity:
    """Identify one build target.

    The same identity always addresses the same stamp, so rebuilding a target replaces
    its previous stamp instead of accumulating history.
    """

    kind: str
    entry_path: str
    output_path: str
    working_directory: str

    def stamp_id(self) -> str:
        """Return the stable identifier under which the target's stamp is stored."""

        digest = hashlib.sha256()
        field_values = (
            self.kind,
            self.entry_path,
            self.output_path,
            self.working_directory,
        )
        for field_value in field_values:
            digest.update(field_value.encode("utf-8"))
            digest.update(b"\0")
        return digest.hexdigest()[:32]


@dataclass(frozen=True, slots=True)
class ArtifactDigest:
    """One file produced by a build, verified by content on every freshness check."""

    path: str
    sha256: str


@dataclass(frozen=True, slots=True)
class BuildStamp:
    """Record of one successful build.

    Attributes:
        schema: Stamp format version; a different version is never considered fresh.
        identity: Target the stamp belongs to.
        key: Digest of every non-content factor (options, compiler, toolchain).
        key_factors: The factors behind ``key``, kept so staleness can be explained.
        inputs: Files and import resolutions the compiler reported consuming.
        artifacts: Files the build produced, including debug sidecars and cached images.
    """

    schema: int
    identity: TargetIdentity
    key: str
    key_factors: Mapping[str, str]
    inputs: CompilationInputs
    artifacts: tuple[ArtifactDigest, ...]


def compute_target_key(factors: Mapping[str, str]) -> str:
    """Return a digest over every factor that changes a target's output besides file content.

    Args:
        factors: Named factors; both names and values take part in the digest.

    Returns:
        Hexadecimal SHA-256 digest.
    """

    digest = hashlib.sha256()
    for name in sorted(factors):
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(factors[name].encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


def changed_key_factors(
    recorded: Mapping[str, str], current: Mapping[str, str]
) -> list[str]:
    """Return the names of key factors whose values differ between two builds."""

    names = set(recorded) | set(current)
    return sorted(name for name in names if recorded.get(name) != current.get(name))


def encode_stamp(stamp: BuildStamp) -> bytes:
    """Return the JSON encoding of a build stamp."""

    payload = {
        "schema": stamp.schema,
        "identity": {
            "kind": stamp.identity.kind,
            "entry": stamp.identity.entry_path,
            "output": stamp.identity.output_path,
            "cwd": stamp.identity.working_directory,
        },
        "key": stamp.key,
        "key_factors": dict(stamp.key_factors),
        "inputs": stamp.inputs.to_json(),
        "artifacts": [
            {"path": artifact.path, "sha256": artifact.sha256}
            for artifact in stamp.artifacts
        ],
    }
    return json.dumps(payload, indent=1, sort_keys=True).encode("utf-8")


def decode_stamp(data: bytes) -> BuildStamp:
    """Rebuild a stamp from its JSON encoding.

    Args:
        data: Bytes previously produced by ``encode_stamp``.

    Returns:
        The decoded stamp.

    Raises:
        StampFormatError: If the data is not valid JSON or does not match the schema.
    """

    try:
        payload = cast(object, json.loads(data.decode("utf-8")))
    except (UnicodeDecodeError, ValueError) as error:
        raise StampFormatError(f"build stamp is not valid JSON: {error}") from error
    report = _object(payload, "build stamp")
    try:
        inputs = CompilationInputs.from_json(report.get("inputs"))
    except ValueError as error:
        raise StampFormatError(f"build stamp inputs are malformed: {error}") from error
    identity_report = _object(report.get("identity"), "build stamp identity")
    artifact_reports = _list(report.get("artifacts"), "build stamp artifacts")
    artifacts: list[ArtifactDigest] = []
    for item in artifact_reports:
        artifact = _object(item, "build stamp artifact")
        artifacts.append(
            ArtifactDigest(
                path=_str(artifact.get("path"), "artifact path"),
                sha256=_str(artifact.get("sha256"), "artifact sha256"),
            )
        )
    key_factors: dict[str, str] = {}
    for name, value in _object(
        report.get("key_factors"), "build stamp key factors"
    ).items():
        key_factors[_str(name, "key factor name")] = _str(value, "key factor value")
    schema = report.get("schema")
    if not isinstance(schema, int) or isinstance(schema, bool):
        raise StampFormatError("build stamp schema must be an integer")
    return BuildStamp(
        schema=schema,
        identity=TargetIdentity(
            kind=_str(identity_report.get("kind"), "identity kind"),
            entry_path=_str(identity_report.get("entry"), "identity entry"),
            output_path=_str(identity_report.get("output"), "identity output"),
            working_directory=_str(identity_report.get("cwd"), "identity cwd"),
        ),
        key=_str(report.get("key"), "build stamp key"),
        key_factors=key_factors,
        inputs=inputs,
        artifacts=tuple(artifacts),
    )


def _object(value: object, context: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise StampFormatError(f"{context} must be a JSON object")
    return cast(dict[str, object], value)


def _list(value: object, context: str) -> list[object]:
    if not isinstance(value, list):
        raise StampFormatError(f"{context} must be a JSON list")
    return cast(list[object], value)


def _str(value: object, context: str) -> str:
    if not isinstance(value, str):
        raise StampFormatError(f"{context} must be a string")
    return value
