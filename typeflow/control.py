"""Control-flow transfer results for TypeFlow abstract execution."""

from __future__ import annotations

from dataclasses import dataclass, field

from typeflow.domain import AbstractValue, TypeEnv

__all__: list[str] = ["AbruptFlow", "FlowResult"]


@dataclass(frozen=True)
class AbruptFlow:
    """Represent one non-normal control-flow transfer and its abstract value."""

    env: TypeEnv
    value: AbstractValue = field(default_factory=AbstractValue.bottom)
    target: str | None = None

    def join(self, other: AbruptFlow, *, max_members: int) -> AbruptFlow:
        """Join two transfers while preserving a common target when possible."""

        return AbruptFlow(
            env=self.env.join(other.env, max_members=max_members),
            value=self.value.join(other.value, max_members=max_members),
            target=self.target if self.target == other.target else None,
        )


@dataclass(frozen=True)
class FlowResult:
    """Aggregate normal, return, loop, and exception control-flow outcomes."""

    normal: TypeEnv
    returns: tuple[AbruptFlow, ...] = ()
    breaks: tuple[AbruptFlow, ...] = ()
    continues: tuple[AbruptFlow, ...] = ()
    raises: tuple[AbruptFlow, ...] = ()

    @classmethod
    def normal_flow(cls, env: TypeEnv) -> FlowResult:
        """Create a result with only a reachable normal environment."""

        return cls(normal=env)

    @classmethod
    def unreachable(cls) -> FlowResult:
        """Create a result whose normal path is unreachable."""

        return cls(normal=TypeEnv.unreachable())

    def join(self, other: FlowResult, *, max_members: int) -> FlowResult:
        """Join all control-flow channels from two analysis results."""

        return FlowResult(
            normal=self.normal.join(other.normal, max_members=max_members),
            returns=_join_abrupt(self.returns, other.returns, max_members=max_members),
            breaks=_join_abrupt(self.breaks, other.breaks, max_members=max_members),
            continues=_join_abrupt(
                self.continues, other.continues, max_members=max_members
            ),
            raises=_join_abrupt(self.raises, other.raises, max_members=max_members),
        )

    def with_normal(self, env: TypeEnv) -> FlowResult:
        """Replace the normal environment while retaining abrupt channels."""

        return FlowResult(
            normal=env,
            returns=self.returns,
            breaks=self.breaks,
            continues=self.continues,
            raises=self.raises,
        )

    @property
    def return_value(self) -> AbstractValue:
        """Return the joined abstract value of all explicit returns."""

        value = AbstractValue.bottom()
        for flow in self.returns:
            value = value.join(flow.value)
        return value


def _join_abrupt(
    left: tuple[AbruptFlow, ...],
    right: tuple[AbruptFlow, ...],
    *,
    max_members: int,
) -> tuple[AbruptFlow, ...]:
    if not left:
        return right
    if not right:
        return left
    result = list(left)
    for candidate in right:
        for index, existing in enumerate(result):
            if existing.target == candidate.target:
                result[index] = existing.join(candidate, max_members=max_members)
                break
        else:
            result.append(candidate)
    return tuple(result)
