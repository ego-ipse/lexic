"""The witness — a boundary's last way driven to the end of the text, for a set past its bounds.

A live set that passes a bound knows its readings only as far as they have
been driven. Its last way, the one that takes the most, often outranks the
others all the same: they have ended a frame it still has open, or the text
leaves that frame one place to end. What the set does not know is whether that
way lives. So the way is driven once more, to the end of the text, taking the
most at every boundary inside it instead of splitting. If it gets there, and
its :class:`~.endings.Endings` outlast every other reading, it is the way
the decider keeps, and the choices it made are answers the live drive reuses.
Those made in frames that began after the boundary are read the same way, each
on the stack of a fork the drive went on from (:class:`Leg`).

A drive only witnesses for the way it was asked about. One in which a parked
stop is resumed, or an attempted sub-run the boundary stands in fails or
settles on another outcome, would go on as some other reading, and ends there.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import NamedTuple

from lexic.parsing.pda.core.errors import ProbeFork
from lexic.parsing.pda.runtime.admission import (
    Boundary,
    Choice,
    RunScope,
    Side,
    Witness,
)
from lexic.parsing.pda.runtime.build import Frame
from lexic.parsing.pda.runtime.kernel.verdicts.floors import PENDING
from lexic.parsing.pda.runtime.kernel.verdicts.readings import Split
from lexic.parsing.pda.runtime.kernel.verdicts.witness.endings import (
    Endings,
    carried,
    ends_longest,
)

__all__ = [
    "Leg",
    "NO_BEARING",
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


NO_BEARING = (-1, -1)
"""What :func:`bearing` says of a choice that proves nothing."""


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


class Leg[Carry](NamedTuple):
    """A stretch of a witness's drive: from the boundary, or from a fork at a
    later choice, to the next fork.

    :ivar stack: The stack it began on; the boundary's own for the first.
    :ivar ends: Where the drive ended each frame of it.
    :ivar first: The first choice made in it, the one it was forked at included.
    :ivar inside: Whether it may have begun in an attempt that began after the
        boundary.
    """

    stack: list[Frame[Carry]]
    ends: list[int]
    first: int
    inside: bool


def witnessed[Carry](
    text: str,
    boundary: tuple[Sequence[Start], list[Frame[Carry]], int],
    others: list[list[int]],
    drive: Callable[[], tuple[list[Leg[Carry]], Witness] | None],
) -> Witnessed | None:
    """The last way of a boundary, if a drive of it reaches the end of the
    text and is kept over every other reading; ``None`` otherwise.

    :param boundary: How each way it can go begins, the stack it stands on, and
        where.
    :param others: Where each reading of another way ended its frames.
    :param drive: Where the last way's longest reading ends (:func:`longest`).
    """
    starts, stack, pos = boundary
    at, step = starts[-1]
    if any(start[0] >= at for start in starts[:-1]):
        return None
    found = drive()
    if found is None:
        return None
    legs, witness = found
    item = step[0] if step else stack[-1].i
    endings = Endings.read(text, (stack, item, pos), legs[0].ends)
    if not all(endings.outlast(other) for other in others):
        return None
    answers = _handed_on(text, endings, legs, witness.choices)
    return Witnessed(len(starts) - 1, answers, not witness.audited)


def _handed_on[Carry](
    text: str, endings: Endings[Carry], legs: list[Leg[Carry]], choices: list[Choice]
) -> list[tuple[Boundary, int]]:
    """The choices the drive proves, last first, up to the first it does not:
    each read on the stack of its own leg, as if the leg's fork were the
    boundary asked about."""
    plan: list[tuple[Boundary, int]] = []
    cuts = [leg.first for leg in legs[1:]] + [len(choices)]
    for leg, cut in zip(legs, cuts):
        made = choices[leg.first : cut]
        if leg is not legs[0]:
            if min(leg.ends) < 0:
                break
            boundary = (leg.stack, leg.stack[-1].suspended(), made[0].key[0])
            endings = Endings.read(text, boundary, leg.ends)
        proved = endings.proved(made)
        plan = proved + plan
        if len(proved) < len(made):
            break
    return plan


def longest[Carry](
    way: tuple[Build, list[Frame[Carry]]],
    advance: Callable[[Side, int], Side | None],
    scope: RunScope,
    audits: int,
) -> tuple[list[Leg[Carry]], Witness] | None:
    """Where the longest reading of one way ends the frames it was forked
    with, leg by leg, and the drive that found it; ``None`` when none is found.

    An attempt that fails in a fork of the stack it began on is no longer told
    from another reading: a drive that could go on ends there. One that forked
    and ends undecided, in building the fork or later, or dies with a fork in
    such an attempt, is made again without forks, which hands on less. It is
    not counted, so a fork costs no way its chance.

    :param way: How its side is built, and the stack the boundary stands on.
    :param advance: The kernel's drive of a side.
    :param audits: How many audit runs are in flight.
    """
    build, stack = way
    forced: list[int] = []
    forks = 0
    drives = 0
    while drives < WITNESS_DRIVES:
        witness = scope.witness = Witness(forced, audits, forks)
        side = build()
        legs = [Leg(stack, side[5], 0, False)]
        try:
            side = _driven(side, advance, witness, legs)
        except ProbeFork:
            if witness.forks < 1:
                return None
            forks = -1
            continue
        finally:
            scope.witness = None
        if side is not None:
            legs = _ended(legs)
            return (legs, witness) if min(legs[0].ends) >= 0 else None
        if any(leg.inside for leg in legs):
            forks = -1
            continue
        forks = 0
        drives += 1
        forced = witness.taken_back()
        if not forced:
            return None
    return None


def _driven[Carry](
    side: Side,
    advance: Callable[[Side, int], Side | None],
    witness: Witness,
    legs: list[Leg[Carry]],
) -> Side | None:
    """``side`` driven to the end, on from the way chosen wherever it splits:
    there a leg begins, with the ledger it fills.

    :raises ProbeFork: Where the fork is of another reading than the leg before,
        or stands in no frame that an attempt could mark: then nothing tells.
    """
    begun = held = _attempts(side)
    while True:
        try:
            return advance(side, -1)
        except Split as split:
            side = split.children[witness.choices[-1].way]
            within = _attempts(side)
            marks = any(frame.clone.sub_root for frame in split.stack)
            if not (marks and _goes_on(held, legs[-1].ends, within)):
                raise ProbeFork(
                    f"witness at {split.pos}: another reading", split.pos
                ) from None
            inside = not within <= begun
            first = len(witness.choices) - 1
            legs.append(Leg(split.stack, side[5], first, inside))
            held = within


def _attempts(side: Side) -> set[tuple[int, int]]:
    """The attempts ``side`` stands in, each by its depth and where it began."""
    return {(floor[0], floor[1]) for floor in side[4]}


def _goes_on(
    held: set[tuple[int, int]], ends: list[int], within: set[tuple[int, int]]
) -> bool:
    """Whether a fork goes on as the leg before it, so that the ends of both are
    one reading's: each attempt that leg began in, which ``held`` names, runs on
    as it was or is settled. One that has ended and is still run is trying
    another arm, and what it ended with is no part of the fork. An arm that
    fails instead never comes to one: the drive ends before the next is tried
    (:meth:`~...floors.Floors._settle_failed`)."""
    return all(ends[depth] == PENDING for depth, _start in held & within)


def _ended[Carry](legs: list[Leg[Carry]]) -> list[Leg[Carry]]:
    """The legs of a finished drive. A frame still open at a fork goes on in
    the fork's copy of it, at the same depth, so its end is in a later leg."""
    out: list[Leg[Carry]] = []
    ends: list[int] = []
    for leg in reversed(legs):
        ends = [
            ends[depth] if end == PENDING and depth < len(ends) else end
            for depth, end in enumerate(leg.ends)
        ]
        out.append(leg._replace(ends=ends))
    out.reverse()
    return out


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
        return NO_BEARING
    if depth < len(stack):
        return depth, stack[depth - 1].suspended()
    open_loop = item != arm.n - 1 and not ends_longest(arm, item)
    return NO_BEARING if open_loop else (depth, -1)
