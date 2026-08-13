"""HIR 异常 effect 的结构化值模型与组合规则。"""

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
    """可能离开当前 catch/finally region 的控制流。"""

    BREAK = auto()
    CONTINUE = auto()
    RETURN = auto()
    RETHROW = auto()


class CleanupEffect(Enum):
    """异常路径需要覆盖的 ownership cleanup 类别。"""

    TEMPORARY = auto()
    LOCAL = auto()
    ASSIGNMENT = auto()
    RETURN_VALUE = auto()
    EXCEPTION_PAYLOAD = auto()


class PayloadBorrowEffect(Enum):
    """catch payload 的借用与逃逸行为。"""

    BORROW = auto()
    ESCAPE = auto()


class ExceptionEffectReason(Enum):
    """effect 为保守或不支持状态的稳定原因码。"""

    UNKNOWN_HIR_NODE = auto()
    UNKNOWN_THROWN_TYPE = auto()
    DYNAMIC_CALL_BOUNDARY = auto()
    UNSUPPORTED_EXCEPTION_ABI = auto()
    CLEANUP_MAY_UNWIND = auto()
    PAYLOAD_ESCAPE = auto()
    CONSERVATIVE_UNWIND_BOUNDARY = auto()


@dataclass(frozen=True, slots=True)
class ExceptionTypeSet:
    """可能抛出的异常类型集合；``includes_unknown`` 不用 ``None`` 隐式表达。"""

    known: frozenset[str] = frozenset()
    includes_unknown: bool = False

    @classmethod
    def of(cls, *names: str) -> ExceptionTypeSet:
        """由已知异常类型名构造集合。"""

        return cls(frozenset(names))

    @classmethod
    def unknown(cls) -> ExceptionTypeSet:
        """构造包含未知异常类型的集合。"""

        return cls(includes_unknown=True)

    def union(self, *others: ExceptionTypeSet) -> ExceptionTypeSet:
        """合并分支或顺序执行可能产生的异常类型。"""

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
        """移除被当前 try handler 消费的异常类型。"""

        if catches_all:
            return ExceptionTypeSet()
        return ExceptionTypeSet(
            self.known.difference(caught_names),
            self.includes_unknown,
        )

    @property
    def may_unwind(self) -> bool:
        """集合是否包含任意已知或未知异常。"""

        return self.includes_unknown or bool(self.known)


@dataclass(frozen=True, slots=True)
class ExceptionEffectSummary:
    """语义分析后供 EH eligibility 与 lowering 共同消费的 effect 摘要。"""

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
        """构造无异常、无 cleanup、无控制流退出的摘要。"""

        return cls()

    @classmethod
    def throwing(cls, *type_names: str) -> ExceptionEffectSummary:
        """构造抛出一组已知异常类型的摘要。"""

        thrown_types = ExceptionTypeSet.of(*type_names)
        return cls(may_unwind=True, thrown_types=thrown_types)

    @classmethod
    def unknown_node(cls, node: object) -> ExceptionEffectSummary:
        """未知节点必须 fail-closed，不能被当作 no-unwind。"""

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
        """构造无法静态解析目标的动态调用边界摘要。"""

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
        """构造 break、continue、return 或 rethrow 控制流摘要。"""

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
        """保守合并 branch 或 sequence 中出现的全部 effect。"""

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
        """顺序组合 effect；当前采用保守并集，不忽略不可达尾部。"""

        return cls.join(*summaries)

    @classmethod
    def branch(
        cls,
        condition: ExceptionEffectSummary,
        *branches: ExceptionEffectSummary,
    ) -> ExceptionEffectSummary:
        """组合条件表达式和所有可达分支。"""

        return cls.join(condition, *branches)

    def within_loop(self) -> ExceptionEffectSummary:
        """循环消费本层 break/continue，但向外保留 return/rethrow。"""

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
        """组合 try/except/finally，并只让未捕获异常离开当前 region。"""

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
