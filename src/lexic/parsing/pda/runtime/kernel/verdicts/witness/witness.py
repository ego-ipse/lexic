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
settles on another outcome, would go on as some other reading, and ends there.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import NamedTuple

from lexic.parsing.pda.core.errors import ProbeFork
from lexic.parsing.pda.runtime.admission import Boundary, RunScope, Side, Witness
from lexic.parsing.pda.runtime.build import Frame
from lexic.parsing.pda.runtime.kernel.verdicts.floors import PENDING
from lexic.parsing.pda.runtime.kernel.verdicts.witness.endings import (
    Endings,
    carried,
    ends_longest,
)

__all__ = [
    "Last",
    "WITNESS_DRIVES",
    "WITNESS_FROM",
    "WITNESS_TEXTS",
    "Witnessed",
    "bearing",
    "longest",
    "witnessed",
]

WITNESS_DRIVES = 2
"""Drives a way gets to reach the end of the text: one that takes the most
everywhere, and one with its last choice taken back. The second is for a run
that reads its own closer: ``x\\nx >`` under a class that holds the space and
the ``>``. More were measured and found nothing: over 50,244 random texts and
466 long ones, three, four and nine drives answered what two do."""

WITNESS_FROM = 4
"""Readings a set holds when it first asks for a witness. A set that grows that
far mostly grows on, and the drive costs less than its next steps. Measured in
bytecodes on the benchmark's vyx packets, plain and lexical: asked past the set's
bound only, 51.5 and 20.1 million; from 4 on, 24.5 and 16.8; from 3 on, 23.0 and
17.4. Short packets whose sets settle a step later pay more the sooner it is."""

WITNESS_TEXTS = 4
"""How many times the text the early witnesses of a run that fail may have had
before them: what they cost in vain is in line with the text, not with its
square. Past it a set asks at its own bound. One that is found is not counted:
it takes the place of the set that asked, which would ask at its bound anyway."""


class Witnessed(NamedTuple):
    """A way of a boundary a witness was found for.

    :ivar way: The way, in the decider's order.
    :ivar answers: The choices past it that the witness proves, as a decided
        set leaves them (``Ahead.answers``).
    :ivar sole: Whether it made none for an audit, where another arm is run to
        see if it composes too: the longest way there answers for that way only.
    """

    way: int
    answers: list[tuple[Boundary, int]]
    sole: bool


type Build = Callable[[], Side]
"""One way a boundary can go, as a builder of its side."""

type Start = tuple[int, tuple[int, int] | tuple[()]]
"""Where one way begins, and its own step at the boundary (``Side[7]``)."""

type Last = tuple[Build, Sequence[Start]]
"""A boundary's last way, and where each of its ways begins."""


def witnessed[Carry](
    text: str,
    boundary: tuple[Sequence[Start], list[Frame[Carry]]],
    others: list[list[int]],
    drive: Callable[[], tuple[list[int], Witness] | None],
) -> Witnessed | None:
    """The last way of a boundary, if a drive of it reaches the end of the
    text and is kept over every other reading; ``None`` otherwise.

    :param boundary: How each way it can go begins, and the stack it stands on.
    :param others: Where each reading of another way ended its frames.
    :param drive: Where the last way's longest reading ends (:func:`longest`).
    """
    starts, stack = boundary
    at, step = starts[-1]
    if any(start[0] >= at for start in starts[:-1]):
        return None
    found = drive()
    if found is None:
        return None
    ends, witness = found
    item = step[0] if step else stack[-1].i
    endings = Endings.read(text, stack, item, ends)
    if not all(endings.outlast(other) for other in others):
        return None
    answers = endings.proved(witness.choices)
    return Witnessed(len(starts) - 1, answers, not witness.audited)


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
