"""Answers a walk over types keeps for a class, for every path that reaches none of its classes.

A walk that descends into the fields of a class stops where it meets a class that is already
on its path, which is what makes a recursive class terminate. The answer for a class
therefore depends on the path, but only where the walk stopped on a class of that path. A
walk that stopped on none of them answers the same for every path that reaches none of the
classes the walk came to.

A nested generic instantiation reaches each of its classes once per level above it, each
time on a path of its own. Without this the walk entered a class once per path, which made
lowering grow faster than linearly with the nesting depth.
"""

from __future__ import annotations

from dataclasses import dataclass, field

__all__: list[str] = ["ClassWalkEntries"]


@dataclass(slots=True)
class ClassWalkEntries[ResultT]:
    """The answer one walk keeps per class, for every path that reaches none of its classes.

    Attributes:
        answers: For each class, the answer of a walk that entered it and the classes that
            walk came to.
    """

    answers: dict[str, tuple[ResultT, frozenset[str]]] = field(default_factory=dict)

    def answer(
        self, class_name: str, path: frozenset[str]
    ) -> tuple[ResultT, frozenset[str]] | None:
        """Return the answer kept for ``class_name``, when it holds on ``path``.

        Args:
            class_name: Class a walk is about to enter.
            path: Classes already entered on the way to it.

        Returns:
            The answer and the classes its walk came to, or ``None`` when no answer was
            kept for the class or its walk came to a class of ``path``. Such a class
            would be stopped now where the kept walk entered it.
        """

        kept = self.answers.get(class_name)
        if kept is not None and kept[1].isdisjoint(path):
            return kept
        return None

    def keep(
        self,
        class_name: str,
        result: ResultT,
        reached: frozenset[str],
        blocked: frozenset[str],
        path: frozenset[str],
    ) -> None:
        """Keep the answer of a walk that entered ``class_name`` on ``path``.

        The answer holds for another path exactly when the walk stopped on no class of
        ``path``, so a walk that stopped on one is not kept. A class of the walk's own
        recursion was stopped although it is not on ``path``; it is on ``reached``, which
        keeps the answer from being used on a path that holds it.

        Args:
            class_name: Class the walk entered.
            result: What the walk answered for the class.
            reached: Every class the walk came to, entered or stopped.
            blocked: Those it stopped at because they were on its path.
            path: Classes already entered when the walk started.
        """

        if blocked.isdisjoint(path):
            self.answers[class_name] = (result, reached)
