"""Structured value model and composition rules for HIR exception effects."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum, auto

__all__: list[str] = [
    "CatchExitEffect",
    "CleanupEffect",
    "ExceptionEffectReason",
    "ExceptionEffectSummary",
    "ExceptionTypeSet",
    "PayloadBorrowEffect",
]


class CatchExitEffect(Enum):
    """Control flow that may exit the current catch/finally region."""

    BREAK = auto()
    CONTINUE = auto()
    RETURN = auto()
    RETHROW = auto()


class CleanupEffect(Enum):
    """Ownership cleanup categories required along exception paths."""

    TEMPORARY = auto()
    LOCAL = auto()
    ASSIGNMENT = auto()
    RETURN_VALUE = auto()
    EXCEPTION_PAYLOAD = auto()


class PayloadBorrowEffect(Enum):
    """Borrowing and escape behavior of a catch payload."""

    BORROW = auto()
    ESCAPE = auto()


class ExceptionEffectReason(Enum):
    """Stable reason codes for conservative or unsupported effect states."""

    UNKNOWN_HIR_NODE = auto()
    UNKNOWN_THROWN_TYPE = auto()
    DYNAMIC_CALL_BOUNDARY = auto()
    UNSUPPORTED_EXCEPTION_ABI = auto()
    CLEANUP_MAY_UNWIND = auto()
    PAYLOAD_ESCAPE = auto()
    CONSERVATIVE_UNWIND_BOUNDARY = auto()


@dataclass(frozen=True, slots=True)
class ExceptionTypeSet:
    """Set of exception types that may be thrown; ``includes_unknown`` is not implicitly represented by ``None``."""

    known: frozenset[str] = frozenset()
    includes_unknown: bool = False

    @classmethod
    def of(cls, *names: str) -> ExceptionTypeSet:
        """Construct a set from known exception type names."""

        return cls(frozenset(names))

    @classmethod
    def unknown(cls) -> ExceptionTypeSet:
        """Construct a set containing unknown exception types."""

        return cls(includes_unknown=True)

    def union(self, *others: ExceptionTypeSet) -> ExceptionTypeSet:
        """Merge exception types that may arise from branches or sequential execution."""

        known = set(self.known)
        includes_unknown = self.includes_unknown
        for other in others:
            known.update(other.known)
            includes_unknown = includes_unknown or other.includes_unknown
        return ExceptionTypeSet(frozenset(known), includes_unknown)

    def without_caught(
        self,
        caught_names: Iterable[str],
        *,
        catches_all: bool,
    ) -> ExceptionTypeSet:
        """Remove exception types consumed by the current try handler."""

        if catches_all:
            return ExceptionTypeSet()
        return ExceptionTypeSet(
            self.known.difference(caught_names),
            self.includes_unknown,
        )

    @property
    def may_unwind(self) -> bool:
        """Check whether the set contains any known or unknown exception."""

        return self.includes_unknown or bool(self.known)


@dataclass(frozen=True, slots=True)
class ExceptionEffectSummary:
    """Post-semantic-analysis effect summary consumed by both EH eligibility and lowering."""

    may_unwind: bool = False
    thrown_types: ExceptionTypeSet = ExceptionTypeSet()
    catch_exit_effects: frozenset[CatchExitEffect] = frozenset()
    cleanup_effects: frozenset[CleanupEffect] = frozenset()
    payload_borrow_effects: frozenset[PayloadBorrowEffect] = frozenset()
    dynamic_call_boundary: bool = False
    reasons: frozenset[ExceptionEffectReason] = frozenset()
    unknown_node_types: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if self.thrown_types.may_unwind and not self.may_unwind:
            raise ValueError("thrown_types 非空时 may_unwind 必须为 True")
        if self.unknown_node_types and ExceptionEffectReason.UNKNOWN_HIR_NODE not in self.reasons:
            raise ValueError("未知 HIR 节点必须携带 UNKNOWN_HIR_NODE reason")

    @classmethod
    def no_effect(cls) -> ExceptionEffectSummary:
        """Construct a summary with no exceptions, no cleanup, and no control-flow exits."""

        return cls()

    @classmethod
    def throwing(cls, *type_names: str) -> ExceptionEffectSummary:
        """Construct a summary that throws a set of known exception types."""

        thrown_types = ExceptionTypeSet.of(*type_names)
        return cls(may_unwind=True, thrown_types=thrown_types)

    @classmethod
    def unknown_node(cls, node: object) -> ExceptionEffectSummary:
        """Unknown nodes must fail-closed and cannot be treated as no-unwind."""

        return cls(
            may_unwind=True,
            thrown_types=ExceptionTypeSet.unknown(),
            reasons=frozenset(
                {
                    ExceptionEffectReason.UNKNOWN_HIR_NODE,
                    ExceptionEffectReason.UNKNOWN_THROWN_TYPE,
                }
            ),
            unknown_node_types=frozenset({type(node).__name__}),
        )

    @classmethod
    def dynamic_call(cls) -> ExceptionEffectSummary:
        """Construct a summary for a dynamic call boundary whose target cannot be resolved statically."""

        return cls(
            may_unwind=True,
            thrown_types=ExceptionTypeSet.unknown(),
            dynamic_call_boundary=True,
            reasons=frozenset(
                {
                    ExceptionEffectReason.DYNAMIC_CALL_BOUNDARY,
                    ExceptionEffectReason.UNKNOWN_THROWN_TYPE,
                }
            ),
        )

    @classmethod
    def exit(cls, effect: CatchExitEffect) -> ExceptionEffectSummary:
        """Construct a control-flow summary for break, continue, return, or rethrow."""

        if effect is CatchExitEffect.RETHROW:
            return cls(
                may_unwind=True,
                thrown_types=ExceptionTypeSet.unknown(),
                catch_exit_effects=frozenset({effect}),
                reasons=frozenset({ExceptionEffectReason.UNKNOWN_THROWN_TYPE}),
            )
        return cls(catch_exit_effects=frozenset({effect}))

    @classmethod
    def join(cls, *summaries: ExceptionEffectSummary) -> ExceptionEffectSummary:
        """Conservatively merge all effects occurring in a branch or sequence."""

        if not summaries:
            return cls.no_effect()
        thrown_types = ExceptionTypeSet()
        exits: set[CatchExitEffect] = set()
        cleanups: set[CleanupEffect] = set()
        payloads: set[PayloadBorrowEffect] = set()
        reasons: set[ExceptionEffectReason] = set()
        unknown_nodes: set[str] = set()
        for summary in summaries:
            thrown_types = thrown_types.union(summary.thrown_types)
            exits.update(summary.catch_exit_effects)
            cleanups.update(summary.cleanup_effects)
            payloads.update(summary.payload_borrow_effects)
            reasons.update(summary.reasons)
            unknown_nodes.update(summary.unknown_node_types)
        return cls(
            may_unwind=any(summary.may_unwind for summary in summaries),
            thrown_types=thrown_types,
            catch_exit_effects=frozenset(exits),
            cleanup_effects=frozenset(cleanups),
            payload_borrow_effects=frozenset(payloads),
            dynamic_call_boundary=any(
                summary.dynamic_call_boundary for summary in summaries
            ),
            reasons=frozenset(reasons),
            unknown_node_types=frozenset(unknown_nodes),
        )

    @classmethod
    def sequence(cls, *summaries: ExceptionEffectSummary) -> ExceptionEffectSummary:
        """Sequentially compose effects; currently uses a conservative union without ignoring unreachable tails."""

        return cls.join(*summaries)

    @classmethod
    def branch(
        cls,
        condition: ExceptionEffectSummary,
        *branches: ExceptionEffectSummary,
    ) -> ExceptionEffectSummary:
        """Compose a condition expression and all reachable branches."""

        return cls.join(condition, *branches)

    def within_loop(self) -> ExceptionEffectSummary:
        """A loop consumes local break/continue while propagating return/rethrow outward."""

        return ExceptionEffectSummary(
            may_unwind=self.may_unwind,
            thrown_types=self.thrown_types,
            catch_exit_effects=self.catch_exit_effects.difference(
                {CatchExitEffect.BREAK, CatchExitEffect.CONTINUE}
            ),
            cleanup_effects=self.cleanup_effects,
            payload_borrow_effects=self.payload_borrow_effects,
            dynamic_call_boundary=self.dynamic_call_boundary,
            reasons=self.reasons,
            unknown_node_types=self.unknown_node_types,
        )

    @classmethod
    def try_region(
        cls,
        body: ExceptionEffectSummary,
        handlers: Iterable[ExceptionEffectSummary],
        finally_body: ExceptionEffectSummary,
        *,
        caught_names: Iterable[str] = (),
        catches_all: bool = False,
    ) -> ExceptionEffectSummary:
        """Compose try/except/finally, allowing only uncaught exceptions to exit the current region."""

        handler_summary = cls.branch(cls.no_effect(), *tuple(handlers))
        combined = cls.join(body, handler_summary, finally_body)
        escaping_types = body.thrown_types.without_caught(
            caught_names,
            catches_all=catches_all,
        ).union(handler_summary.thrown_types, finally_body.thrown_types)
        return cls(
            may_unwind=escaping_types.may_unwind,
            thrown_types=escaping_types,
            catch_exit_effects=combined.catch_exit_effects,
            cleanup_effects=combined.cleanup_effects,
            payload_borrow_effects=combined.payload_borrow_effects,
            dynamic_call_boundary=combined.dynamic_call_boundary,
            reasons=combined.reasons,
            unknown_node_types=combined.unknown_node_types,
        )
