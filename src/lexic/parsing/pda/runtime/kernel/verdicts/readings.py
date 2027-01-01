"""Readings — one way a boundary can go, as far as it has been driven, and how
two of them compare.

A reading (:class:`Strand`) is a side and the splits it came through
(:class:`Level`), each with the frames of it that completed since, so it can be
read as a side of any of them (:func:`at_split`). Two readings MEET where they
share their whole future (:func:`meeting`); what they built since they parted
(:func:`built_since`) says whether they are one, and the split they are ranked
at (:func:`ranked_level`) which is kept. What the survivors of a decided set
share past it is the live drive's plan (:func:`planned`).

Which readings a set holds, and when they are driven, is :mod:`.liveset`'s.
"""

from __future__ import annotations

from typing import NamedTuple

from lexic.parsing.earley.kernel.forest.support.ambiguity import same_value
from lexic.parsing.pda.runtime.admission import (
    Boundary,
    Control,
    Side,
    control_signature,
)
from lexic.parsing.pda.runtime.build import Frame
from lexic.parsing.pda.runtime.kernel.verdicts.floors import PENDING, UNSEEN

__all__ = [
    "UNKEYED",
    "Meeting",
    "Near",
    "Level",
    "Split",
    "Strand",
    "agree",
    "at_split",
    "built_since",
    "meeting",
    "near",
    "parted",
    "planned",
    "ranked_level",
    "split_children",
]


type Near = tuple[int, ...]
"""What two sides that meet share, cheaply read (:func:`near`)."""

type Settling = tuple[tuple[int, ...], ...]
"""The sub-runs a side has still to settle, as its future reads them."""

type Meeting = tuple[int, str] | tuple[int, Settling, Control]
"""What two sides must share to have one future (:func:`meeting`)."""

type Sunk[Carry] = tuple[tuple[Carry, ...], ...]
"""One frame's sink values, per sink, oldest first."""

type Won[Carry] = tuple[int, list[Carry]]
"""An attempt entry that settled: its end, and its values."""

type Built[Carry] = (
    list[Carry]
    | tuple[
        tuple[Sunk[Carry], ...], tuple[tuple[list[Carry], list[Won[Carry]] | None], ...]
    ]
)
"""What a reading built (:func:`built_since`): a completed side's root output,
else its frames' values and the winners and rivals of its audited entries."""

UNKEYED: Boundary = (-1, 0, (), 0)
"""The key of a set's own split, which no plan names."""


class Split[Carry](BaseException):
    """A both-viable boundary inside a reading: the reading is replaced by its
    children, built where it stood.

    A :class:`BaseException`, so no handler between the boundary and the set
    reads it as a failure: it passes every ``except`` on its way out, and every
    ``finally`` restores what it holds.

    :ivar children: One side per way the boundary can go, in the decider's order.
    :ivar stack: The stack the split was taken on, as it stood.
    :ivar pos: Where the boundary stands.
    :ivar key: The boundary's control state and its number of ways.
    """

    def __init__(
        self,
        children: list[Side],
        stack: list[Frame[Carry]],
        pos: int,
        key: Boundary = UNKEYED,
    ) -> None:
        """Hold the children and where they were split from."""
        super().__init__(f"live set: split at {pos}")
        self.children = children
        self.stack = stack
        self.pos = pos
        self.key = key


class Level[Carry](NamedTuple):
    """One split a reading came through, and the frames of it that completed.

    :ivar stack: The stack the split was taken on — what a rank there reads.
    :ivar pos: Where the boundary stood.
    :ivar done: Each of the split's copied frames that completed before a later
        split, by depth: where it completed, and its copy.
    :ivar key: The split's boundary: its control state and number of ways.
    """

    stack: list[Frame[Carry]]
    pos: int
    done: dict[int, tuple[int, Frame[Carry]]]
    key: Boundary = UNKEYED


class Strand[Carry](NamedTuple):
    """One reading of the set: a way its boundary can go, as far as it has
    been driven.

    :ivar side: The reading's side, keeping its ledger.
    :ivar path: The child taken at each split, the set's own boundary first.
    :ivar forks: That child's own step at each split (``Side[7]``).
    :ivar levels: The splits it came through, the set's own first.
    """

    side: Side
    path: tuple[int, ...]
    forks: tuple[tuple[int, int] | tuple[()], ...]
    levels: tuple[Level[Carry], ...]


def planned[Carry](
    survivors: list[Strand[Carry]],
) -> list[tuple[Boundary, int]]:
    """The choices every survivor of a decided set made at the splits past its
    own, in the order the live drive meets them, as ``(boundary key, way)`` —
    last first, for popping.

    The survivors ARE the live parse's continuation with the set's way taken,
    so a split they all came through, the same way, is the next boundary the
    live drive asks, and its answer is already known: the other ways died, or
    met these and were ranked below them, exactly as a set asked there would
    settle them. The plan stops at the first split some survivor has not
    reached, or where two part.
    """
    plan: list[tuple[Boundary, int]] = []
    at = 1
    while survivors and all(len(reading.path) > at for reading in survivors):
        choices = {(reading.levels[at].key, reading.path[at]) for reading in survivors}
        if len(choices) != 1:
            break
        plan.append(choices.pop())
        at += 1
    plan.reverse()
    return plan


def near(side: Side) -> Near:
    """What two sides that meet must share, cheaply read: their position, the
    sub-runs left to settle, and their stack's depth and top frame."""
    stack = side[0]
    if not stack:
        return (side[1], -1)
    top = stack[-1]
    return (side[1], len(side[4]), len(stack), id(top.arm), top.i)


def meeting(side: Side) -> Meeting:
    """What two sides must share to have one future: a completed side its
    position alone; any other its position, the sub-runs it still has to
    settle — each with the entry it stands in and, for an entry under audit,
    where the winner ends and how many rivals it has met — and its control
    state."""
    if not side[0]:
        return (side[1], "done")
    return (side[1], _settling(side), control_signature(side[0], side[1]))


def _settling(side: Side) -> Settling:
    """Each sub-run ``side`` has still to settle, as its future reads it."""
    return tuple(
        (depth, start)
        if entry is None
        else (
            depth,
            start,
            entry[2],
            -1 if entry[3] is None else entry[3][0],
            len(entry[4] or ()),
        )
        for depth, start, _holder, _live, _loop, entry in side[4]
    )


def agree[Carry](one: Strand[Carry], other: Strand[Carry]) -> bool:
    """Whether two readings that meet built the same values since they parted."""
    at = parted(one, other)
    return same_value(built_since(one, at), built_since(other, at))


def built_since[Carry](reading: Strand[Carry], at: int) -> Built[Carry]:
    """What ``reading`` built since split ``at`` and still holds: a completed
    side's root output, else each frame's values down its fork chain to the
    frame split ``at`` was taken on. A copy's containers start empty, so a
    reading that came through later splits holds what it built before them in
    the frames it was forked from; frames it settled away hold nothing it
    keeps. An attempt entry under audit holds its winner's values and the
    rivals met so far, which the attempt settles with."""
    side = reading.side
    if not side[0]:
        return side[3]
    base = reading.levels[at].stack
    held = tuple(
        _chain_values(frame, base[depth] if depth < len(base) else None)
        for depth, frame in enumerate(side[0])
    )
    audited = tuple(
        (entry[3][1], entry[4])
        for *_floor, entry in side[4]
        if entry is not None and entry[3] is not None
    )
    return held, audited


def _chain_values[Carry](frame: Frame[Carry], base: Frame[Carry] | None) -> Sunk[Carry]:
    """``frame``'s sink values, oldest first, down its fork chain to ``base``."""
    links: list[list[list[Carry] | None]] = []
    link: Frame[Carry] | None = frame
    while link is not None and link is not base:
        links.append(link.sinks or [])
        link = link.inherited
    width = max((len(sinks) for sinks in links), default=0)
    return tuple(
        tuple(
            value
            for sinks in reversed(links)
            if k < len(sinks)
            for held in (sinks[k],)
            if held
            for value in held
        )
        for k in range(width)
    )


def parted[Carry](one: Strand[Carry], other: Strand[Carry]) -> int:
    """The split where two readings parted: the first where they went another
    way, or one way to another end. A resumed stop asks its boundary again with
    ends of its own, where the same way ends elsewhere."""
    mine, theirs = one.forks, other.forks
    for at, (way, other_way) in enumerate(zip(one.path, other.path)):
        if way != other_way or mine[at] != theirs[at]:
            return at
    return min(len(one.path), len(other.path)) - 1


def ranked_level[Carry](one: Strand[Carry], other: Strand[Carry], first: int) -> int:
    """The split two readings that parted at ``first`` are ranked at, or ``-1``.

    A split whose choice both readings rolled back — its frames dropped from
    the same depth on, by the same caller settling the same sub-run on
    something else (:func:`_rolled_back`) — left them in one state, so its
    choice decided nothing and the next split they part at is ranked instead.
    That split must be the same one on both: taken in one control state at one
    position, as every split between the two must be — and as ``first`` must be
    where the readings went one way there, each its own asking of the boundary.
    """
    for at in range(first, min(len(one.path), len(other.path))):
        mine, theirs = one.levels[at], other.levels[at]
        one_way = one.path[at] == other.path[at]
        if (at > first or one_way) and control_signature(
            mine.stack, mine.pos
        ) != control_signature(theirs.stack, theirs.pos):
            return -1
        if one_way and one.forks[at] == other.forks[at]:
            continue
        if not _rolled_back(one, other, at):
            return at
    return -1


def _rolled_back[Carry](one: Strand[Carry], other: Strand[Carry], at: int) -> bool:
    """Whether both readings dropped split ``at``'s frames from one depth on:
    equal completions below it, and that depth's unreadable on both."""
    for left, right in zip(at_split(one, at)[5], at_split(other, at)[5]):
        if left != right or left == UNSEEN:
            return left == right == UNSEEN
    return False


def at_split[Carry](reading: Strand[Carry], at: int) -> Side:
    """``reading`` as a side of split ``at``: its ledger and copies relative to
    the stack that split was taken on — the completions frozen since, and the
    reading's own for the frames still open — and its own step there."""
    level = reading.levels[at]
    ledger, copies = reading.side[5], reading.side[6]
    ends: list[int] = []
    frames: list[Frame[Carry]] = []
    for depth in range(len(level.stack)):
        done = level.done.get(depth)
        end, frame = (ledger[depth], copies[depth]) if done is None else done
        ends.append(end)
        frames.append(frame)
    side = reading.side
    return (
        side[0],
        side[1],
        side[2],
        side[3],
        side[4],
        ends,
        frames,
        reading.forks[at],
    )


def split_children[Carry](
    reading: Strand[Carry], split: Split[Carry]
) -> list[Strand[Carry]]:
    """The readings a split replaces ``reading`` with: each level it came
    through freezing what completed before the split, and a level of its own."""
    ledger, copies = reading.side[5], reading.side[6]
    levels = [_frozen(level, ledger, copies) for level in reading.levels]
    through = (*levels, Level(split.stack, split.pos, {}, split.key))
    return [
        Strand(child, reading.path + (index,), reading.forks + (child[7],), through)
        for index, child in enumerate(split.children)
    ]


def _frozen[Carry](
    level: Level[Carry], ledger: list[int], copies: list[Frame[Carry]]
) -> Level[Carry]:
    """``level`` with its frames that completed since, as the reading holds them."""
    done = level.done
    new = {
        depth: (ledger[depth], copies[depth])
        for depth in range(len(level.stack))
        if depth not in done and ledger[depth] != PENDING
    }
    return level._replace(done=done | new) if new else level
