"""The witness — a boundary's last way driven to the end of the text, for a set past its bounds.

A live set that passes a bound knows its readings only as far as they have
been driven. Its last way, the one that takes the most, often outranks the
others all the same: they have ended a frame it still has open, or the text
leaves that frame one place to end. What the set does not know is whether that
way lives. So the way is driven once more, to the end of the text, taking the
most at every boundary inside it instead of splitting. If it gets there, and
its :class:`~.endings.Endings` outlast every other reading, it is the way
the decider keeps, and the choices it made are answers the live drive reuses.

A drive only witnesses for the way it was asked about. One in which a parked
stop is resumed, or an attempted sub-run the boundary stands in fails or
settles on another outcome, went on as some other reading (``Witness.strayed``).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import NamedTuple

from lexic.parsing.pda.core.errors import ProbeFork
from lexic.parsing.pda.runtime.admission import Boundary, RunScope, Side, Witness
from lexic.parsing.pda.runtime.build import Frame
from lexic.parsing.pda.runtime.kernel.verdicts.endings import (
    Endings,
    carried,
    ends_longest,
)
from lexic.parsing.pda.runtime.kernel.verdicts.floors import PENDING

__all__ = ["WITNESS_DRIVES", "Witnessed", "bearing", "longest", "witnessed"]

WITNESS_DRIVES = 2
"""Drives a way gets to reach the end of the text: one that takes the most
everywhere, and one with its last choice taken back. The second is for a run
that reads its own closer: ``x\\nx >`` under a class that holds the space and
the ``>``. More were measured and found nothing: over 50,244 random texts and
466 long ones, three, four and nine drives answered what two do."""


class Witnessed(NamedTuple):
    """A way of a boundary a witness was found for.

    :ivar way: The way, in the decider's order.
    :ivar answers: The choices past it that the witness proves, as a decided
        set leaves them (``RunScope.answers``).
    :ivar sole: Whether it made none for an audit, where another arm is run to
        see if it composes too: the longest way there answers for that way only.
    """

    way: int
    answers: list[tuple[Boundary, int]]
    sole: bool


type Build = Callable[[], Side]
"""One way a boundary can go, as a builder of its side."""


def witnessed[Carry](
    text: str,
    boundary: tuple[Sequence[Build], list[Frame[Carry]]],
    others: list[list[int]],
    drive: Callable[[Build], tuple[list[int], Witness] | None],
) -> Witnessed | None:
    """The last way of a boundary, if a drive of it reaches the end of the
    text and is kept over every other reading; ``None`` otherwise.

    :param boundary: Each way it can go, and the stack it stands on.
    :param others: Where each reading of another way ended its frames.
    :param drive: Where the longest reading of a way ends (:func:`longest`).
    """
    roots, stack = boundary
    sides = [build() for build in roots]
    last = sides[-1]
    if any(side[1] >= last[1] for side in sides[:-1]):
        return None
    found = drive(roots[-1])
    if found is None:
        return None
    ends, witness = found
    item = last[7][0] if last[7] else stack[-1].i
    endings = Endings.read(text, stack, item, ends)
    if not all(endings.outlast(other) for other in others):
        return None
    answers = endings.proved(witness.choices)
    return Witnessed(len(roots) - 1, answers, not witness.audited)


def longest(
    build: Build,
    advance: Callable[[Side, int], Side | None],
    scope: RunScope,
    audits: int,
) -> tuple[list[int], Witness] | None:
    """Where the longest reading of one way ends the frames it was forked
    with, and the drive that found it; ``None`` when none is found.

    :param advance: The kernel's drive of a side.
    :param audits: How many audit runs are in flight.
    """
    forced: list[int] = []
    for _drive in range(WITNESS_DRIVES):
        witness = scope.witness = Witness(forced, audits)
        try:
            side = advance(build(), -1)
        except ProbeFork:
            return None
        finally:
            scope.witness = None
        if witness.strayed:
            return None
        if side is not None:
            return (side[5], witness) if min(side[5]) >= 0 else None
        forced = witness.taken_back()
        if not forced:
            return None
    return None


def bearing[Carry](
    stack: list[Frame[Carry]], item: int, ledger: list[int]
) -> tuple[int, int]:
    """The least depth from which the frames of ``stack`` end where a choice at
    ``item`` of the top one does, and the item they were pushed under
    (``Choice.under``). The depth is ``-1`` where the choice proves nothing: in
    a frame the witnessed boundary did not stand in (no ``PENDING`` entry of
    ``ledger``), or in a loop whose longest iteration need not be its longest
    reach."""
    depth, arm = carried(stack, item), stack[-1].arm
    if not 0 < depth <= len(ledger) or ledger[depth - 1] != PENDING:
        return -1, -1
    if depth < len(stack):
        return depth, stack[depth - 1].suspended()
    open_loop = item != arm.n - 1 and not ends_longest(arm, item)
    return -1 if open_loop else depth, -1
