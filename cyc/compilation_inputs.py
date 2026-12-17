"""Recorder for the inputs a Cy compilation consumes.

The compiler core reports what it actually read and how each import resolved; the
build driver in ``cyc.cache`` compares that report with the current state of the
filesystem to decide whether a previously built artifact is still current. Recording
happens at the places that open files or resolve imports, so the report cannot drift
away from the real input set.

Files that ship with the compiler distribution (``cyc/``, ``stdlib/``, ``builtins/``,
``support/``) are not recorded here; ``cyc.cache.compiler_identity`` fingerprints them
as a whole because they change only when the compiler itself changes.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Final, TypedDict, cast

__all__: list[str] = [
    "CompilationInputs",
    "FileDigest",
    "ImportResolution",
    "InputsJson",
    "file_sha256",
    "source_text_sha256",
]

_SOURCE_TEXT: Final[str] = "source-text"
_RAW_BYTES: Final[str] = "raw-bytes"


def file_sha256(path: str) -> str | None:
    """Return the SHA-256 of a file's raw bytes, or ``None`` when it cannot be read."""

    try:
        with open(path, "rb") as handle:
            return hashlib.sha256(handle.read()).hexdigest()
    except OSError:
        return None


def source_text_sha256(path: str) -> str | None:
    """Return the SHA-256 of a source file's decoded text, exactly as the frontend reads it.

    The digest covers the text after UTF-8 decoding and universal-newline translation,
    which is what the parser consumes, so a line-ending-only difference is not an edit.

    Args:
        path: Source file to digest.

    Returns:
        The hexadecimal digest, or ``None`` when the file cannot be read or decoded.
    """

    try:
        with open(path, encoding="utf-8") as handle:
            return hashlib.sha256(handle.read().encode("utf-8")).hexdigest()
    except (OSError, UnicodeDecodeError):
        return None


@dataclass(frozen=True, slots=True)
class FileDigest:
    """Describe one consumed file and how its digest was taken."""

    sha256: str
    is_source_text: bool


@dataclass(frozen=True, slots=True)
class ImportResolution:
    """Record how one import name resolved against a fixed search path list.

    The driver re-runs the resolution with the same search paths; a different result
    means a new candidate now shadows the previously imported module.
    """

    module: str
    search_paths: tuple[str, ...]
    resolved_path: str


class _FileJson(TypedDict):
    """JSON shape of one recorded file."""

    path: str
    sha256: str
    kind: str


class _ImportJson(TypedDict):
    """JSON shape of one recorded import resolution."""

    module: str
    search_paths: list[str]
    resolved: str


class InputsJson(TypedDict):
    """JSON shape of a complete input report."""

    files: list[_FileJson]
    imports: list[_ImportJson]
    incomplete: list[str]


@dataclass(slots=True)
class CompilationInputs:
    """Collect every file a compilation read and every import it resolved.

    The recorder is passed down the frontend as ``input_sink``. Absent a sink, no
    recording takes place and compilation behaves exactly as before.
    """

    files: dict[str, FileDigest] = field(default_factory=dict)
    imports: list[ImportResolution] = field(default_factory=list)
    incomplete_reasons: list[str] = field(default_factory=list)
    _import_keys: set[tuple[str, tuple[str, ...]]] = field(default_factory=set)

    @property
    def is_complete(self) -> bool:
        """Return whether the report covers every input of the compilation."""

        return not self.incomplete_reasons

    def record_file(
        self, path: str, sha256: str, *, is_source_text: bool = False
    ) -> None:
        """Record a consumed file.

        Args:
            path: Absolute file path.
            sha256: Digest of the file, taken with the same reader the compiler used.
            is_source_text: Whether ``sha256`` covers decoded source text rather than
                raw bytes (see ``source_text_sha256``).
        """

        key = os.path.abspath(path)
        recorded = self.files.get(key)
        if recorded is not None and recorded.sha256 != sha256:
            # The file changed while it was being consumed, so no single digest
            # describes what this compilation read.
            self.mark_incomplete(f"file changed during compilation: {key}")
            return
        self.files[key] = FileDigest(sha256=sha256, is_source_text=is_source_text)

    def record_import(
        self, module: str, search_paths: Sequence[str], resolved_path: str
    ) -> None:
        """Record where an import name resolved.

        Args:
            module: Dotted import name.
            search_paths: Search paths the resolution ran against.
            resolved_path: File the import resolved to, as returned by the resolver.
        """

        absolute_paths = tuple(os.path.abspath(path) for path in search_paths)
        key = (module, absolute_paths)
        if key in self._import_keys:
            return
        self._import_keys.add(key)
        self.imports.append(
            ImportResolution(
                module=module,
                search_paths=absolute_paths,
                resolved_path=os.path.abspath(resolved_path),
            )
        )

    def mark_incomplete(self, reason: str) -> None:
        """Flag the report as not covering every input; the driver must not cache it."""

        self.incomplete_reasons.append(reason)

    def merge(self, other: CompilationInputs) -> None:
        """Absorb another report, for builds that run several compilations."""

        for path, digest in other.files.items():
            self.record_file(path, digest.sha256, is_source_text=digest.is_source_text)
        for resolution in other.imports:
            self.record_import(
                resolution.module, resolution.search_paths, resolution.resolved_path
            )
        self.incomplete_reasons.extend(other.incomplete_reasons)

    def to_json(self) -> InputsJson:
        """Return the JSON representation stored in a build stamp."""

        return InputsJson(
            files=[
                _FileJson(
                    path=path,
                    sha256=digest.sha256,
                    kind=_SOURCE_TEXT if digest.is_source_text else _RAW_BYTES,
                )
                for path, digest in self.files.items()
            ],
            imports=[
                _ImportJson(
                    module=resolution.module,
                    search_paths=list(resolution.search_paths),
                    resolved=resolution.resolved_path,
                )
                for resolution in self.imports
            ],
            incomplete=list(self.incomplete_reasons),
        )

    @classmethod
    def from_json(cls, payload: object) -> CompilationInputs:
        """Rebuild a report from its JSON representation.

        Args:
            payload: Decoded JSON value produced by ``to_json``.

        Returns:
            The recorded inputs.

        Raises:
            ValueError: If the payload does not have the expected shape.
        """

        report = _json_object(payload, "compilation inputs")
        inputs = cls()
        for item in _json_list(report.get("files"), "files"):
            entry = _json_object(item, "file input")
            path = _json_str(entry.get("path"), "file path")
            kind = _json_str(entry.get("kind"), "file digest kind")
            if kind not in {_SOURCE_TEXT, _RAW_BYTES}:
                raise ValueError(f"unknown file digest kind: {kind}")
            inputs.files[path] = FileDigest(
                sha256=_json_str(entry.get("sha256"), "file sha256"),
                is_source_text=kind == _SOURCE_TEXT,
            )
        for item in _json_list(report.get("imports"), "imports"):
            entry = _json_object(item, "import resolution")
            inputs.record_import(
                _json_str(entry.get("module"), "import module"),
                _json_string_list(entry.get("search_paths"), "import search paths"),
                _json_str(entry.get("resolved"), "import resolved path"),
            )
        inputs.incomplete_reasons.extend(
            _json_string_list(report.get("incomplete"), "incomplete reasons")
        )
        return inputs


def _json_object(value: object, context: str) -> dict[str, object]:
    if isinstance(value, dict):
        return cast(dict[str, object], value)
    raise ValueError(f"{context} must be a JSON object")


def _json_list(value: object, context: str) -> list[object]:
    if isinstance(value, list):
        return cast(list[object], value)
    raise ValueError(f"{context} must be a JSON list")


def _json_str(value: object, context: str) -> str:
    if isinstance(value, str):
        return value
    raise ValueError(f"{context} must be a string")


def _json_string_list(value: object, context: str) -> list[str]:
    items = _json_list(value, context)
    for item in items:
        _ = _json_str(item, f"{context} item")
    return cast(list[str], items)
