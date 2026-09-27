"""统一发现手写 Python 与生成 Python 源文件。"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal, cast

__all__: list[str] = [
    "COMPILER_SOURCE_ROOTS",
    "DEFAULT_SOURCE_ROOTS",
    "GeneratedSource",
    "GeneratedSourceManifest",
    "default_generated_source_manifest",
    "iter_python_sources",
    "load_generated_source_manifest",
    "module_name_for_path",
]


_MANIFEST_NAME: Final[str] = "generated_source_manifest.json"
_MANIFEST_SCHEMA_VERSION: Final[int] = 1
DEFAULT_SOURCE_ROOTS: Final[tuple[str, ...]] = ("cyc", "typeflow", "tools")
COMPILER_SOURCE_ROOTS: Final[tuple[str, ...]] = (
    "cyc/hir",
    "cyc/mir",
    "cyc/codegen",
)
_GENERATED_KINDS: Final[frozenset[str]] = frozenset({"file", "directory"})


@dataclass(frozen=True, slots=True)
class GeneratedSource:
    """描述一个由权威来源维护的生成文件或目录。"""

    path: str
    kind: Literal["file", "directory"]
    authority: tuple[str, ...]
    generator: str
    verification: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class GeneratedSourceManifest:
    """保存生成源清单及其版本。"""

    schema_version: int
    generated_sources: tuple[GeneratedSource, ...]

    def is_generated(self, relative_path: str) -> bool:
        """判断仓库相对路径是否由清单中的生成器维护。"""

        normalized = relative_path.replace("\\", "/").strip("/")
        for source in self.generated_sources:
            if source.kind == "file" and normalized == source.path:
                return True
            if source.kind == "directory" and (
                normalized == source.path or normalized.startswith(source.path + "/")
            ):
                return True
        return False


def default_generated_source_manifest(root: Path) -> GeneratedSourceManifest:
    """从仓库根目录加载默认生成源清单。"""

    path = root / "tools" / _MANIFEST_NAME
    if not path.is_file():
        return GeneratedSourceManifest(schema_version=1, generated_sources=())
    return load_generated_source_manifest(path)


def load_generated_source_manifest(path: Path) -> GeneratedSourceManifest:
    """解析并校验生成源清单。"""

    payload = cast(object, json.loads(path.read_text(encoding="utf-8")))
    if not isinstance(payload, dict):
        raise TypeError("generated source manifest root must be an object")
    mapping = cast(Mapping[str, object], payload)
    schema_version = mapping.get("schema_version")
    if schema_version != _MANIFEST_SCHEMA_VERSION:
        raise ValueError(f"unsupported generated source schema: {schema_version!r}")
    raw_sources = mapping.get("generated_sources")
    if not isinstance(raw_sources, list):
        raise TypeError("generated source manifest requires generated_sources")
    raw_source_items = cast(list[object], raw_sources)
    sources = tuple(_generated_source_from_json(item) for item in raw_source_items)
    paths = [source.path for source in sources]
    if len(paths) != len(set(paths)):
        raise ValueError("generated source manifest contains duplicate paths")
    return GeneratedSourceManifest(schema_version=1, generated_sources=sources)


def iter_python_sources(
    root: Path,
    *,
    source_roots: Iterable[str] = DEFAULT_SOURCE_ROOTS,
    include_generated: bool = False,
    manifest: GeneratedSourceManifest | None = None,
) -> tuple[Path, ...]:
    """返回指定源码根下稳定排序的 Python 文件。"""

    active_manifest = manifest or default_generated_source_manifest(root)
    paths: list[Path] = []
    for source_root in source_roots:
        package_root = root / source_root
        if not package_root.is_dir():
            continue
        for path in sorted(package_root.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            relative = path.relative_to(root).as_posix()
            if not include_generated and active_manifest.is_generated(relative):
                continue
            paths.append(path)
    return tuple(paths)


def module_name_for_path(root: Path, path: Path) -> str:
    """将仓库内 Python 路径转换为点分模块名。"""

    relative = path.relative_to(root).with_suffix("")
    parts = list(relative.parts)
    if parts and parts[-1] == "__init__":
        _ = parts.pop()
    return ".".join(parts)


def _generated_source_from_json(payload: object) -> GeneratedSource:
    if not isinstance(payload, dict):
        raise TypeError("generated source entries must be objects")
    mapping = cast(Mapping[str, object], payload)
    path = mapping.get("path")
    kind = mapping.get("kind")
    authority = mapping.get("authority")
    generator = mapping.get("generator")
    verification = mapping.get("verification")
    if (
        not isinstance(path, str)
        or not path
        or Path(path).is_absolute()
        or ".." in Path(path).parts
    ):
        raise ValueError("generated source path must be a relative repository path")
    if kind not in _GENERATED_KINDS:
        raise ValueError(f"unsupported generated source kind: {kind!r}")
    if not isinstance(authority, list) or not isinstance(verification, list):
        raise TypeError("generated source authority and verification require lists")
    if not isinstance(generator, str) or not generator:
        raise TypeError("generated source generator must be a non-empty string")
    authority_values = _string_tuple(cast(list[object], authority), "authority")
    verification_values = _string_tuple(
        cast(list[object], verification), "verification"
    )
    typed_kind = cast(Literal["file", "directory"], kind)
    return GeneratedSource(
        path=path.replace("\\", "/").strip("/"),
        kind=typed_kind,
        authority=authority_values,
        generator=generator,
        verification=verification_values,
    )


def _string_tuple(values: Sequence[object], field_name: str) -> tuple[str, ...]:
    if not all(isinstance(value, str) and value for value in values):
        raise TypeError(f"generated source {field_name} entries must be strings")
    return tuple(cast(str, value) for value in values)
