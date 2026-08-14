"""TypeFlow fixture runner 的中性结果模型。"""

from __future__ import annotations

from dataclasses import dataclass

__all__: list[str] = ["FixtureOutcome"]


@dataclass(frozen=True)
class FixtureOutcome:
    """描述一个 JSON fixture 的稳定输出。"""

    name: str
    return_type: str | None
    bindings: dict[str, str]
    diagnostics: tuple[str, ...]
