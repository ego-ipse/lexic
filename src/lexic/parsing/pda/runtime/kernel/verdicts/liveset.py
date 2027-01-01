"""The live set — the readings a boundary carries forward, pruned, merged and ranked.

A both-viable boundary in the live drive is settled by carrying every way it can
go forward at once, as a flat set of READINGS (:class:`Strand`): each a side
(a structural copy of the live stack with the boundary decided, :mod:`.sides`)
and the path of decisions that made it. A boundary met INSIDE a reading's drive does not nest a
verdict of its own and is not guessed: the reading SPLITS (:class:`Split`), one
child per way that boundary can go, built where it stood. So nothing in a set
guesses, and every death and every convergence in it is certain.

The set settles its boundary by three rules, each the answer the gated engine
gives:

- **a reading that dies is pruned** — it derives nothing;
- **readings that meet merge** — at one position, in one control state, with
  the same sub-runs still to settle, they share their whole future. Equal values
  keep one; different values are ranked by the decider at the split where they
  parted, on ledgers carried through every split since (:class:`Level`); a tie
  the decider does not separate is the ambiguity it is, and forks;
- **the boundary is decided** once every survivor descends from one of its
  ways, and the live drive goes on from there.

Readings advance in step: the ones furthest behind are driven to where the next
one stands, so readings that can meet do, the smallest way's first, and a step
ends once one way is left. At a loop boundary the reading AHEAD — the one that
took an iteration — leads one step first, so a take that dies a character
later costs the stop nothing.

What a set found out is kept: a decided set's survivors are the live parse's own
continuation, so the splits they all came through the same way are the
boundaries the live drive meets next, already answered (:func:`planned`).

The set is bounded, at :data:`SET_MAX` readings, :data:`SET_STEPS` steps and
:data:`~...admission.NESTING_DEPTH` splits. Past any of them its last way is
driven to the end of the text once, and kept if it gets there and outlasts the
others (:mod:`.witness`). Otherwise it raises a :class:`ProbeFork` that says so,
and the gated engine decides: the one place a boundary is left undecided.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, NamedTuple

from lexic.parsing.earley.kernel.forest.support.ambiguity import same_value
from lexic.parsing.pda.core.errors import ProbeFork
from lexic.parsing.pda.runtime.admission import (
    NESTING_DEPTH,
    Boundary,
    Side,
    control_signature,
    forks_deep,
)
from lexic.parsing.pda.runtime.build import Frame
from lexic.parsing.pda.runtime.kernel.verdicts.floors import PENDING, UNSEEN
from lexic.parsing.pda.runtime.kernel.verdicts.sides import Sides
from lexic.parsing.pda.runtime.kernel.verdicts.witness import (
    WITNESS_FROM,
    WITNESS_TEXTS,
    Last,
    Witnessed,
    bearing,
    longest,
    witnessed,
)

__all__ = [
    "FORKED",
    "LEAD_STEP",
    "SET_MAX",
    "SET_STEPS",
    "STEP",
    "STOP_FORCED",
    "TAKE",
    "Level",
    "LiveSet",
    "Strand",
    "Split",
    "built_since",
    "meeting",
    "planned",
    "ranked_level",
    "split_children",
]

TAKE, STOP_FORCED, FORKED = 0, 1, 2
"""A both-viable boundary's resolutions, as a rank answers them too: keep the
later way, keep the earlier, or a tie the decider does not separate."""

SET_MAX = 16
"""Most readings a set holds. A split past it is the bound: the boundary forks.
A rule that carves a run many ways (``[a]* "a"``) grows its set with the run:
measured, ``;aaaa!`` under ``end ::= [a;] | [a]* "a"`` peaks at 9 readings and
a run of six at 13, both rejected here; a longer one is the gated engine's."""

SET_STEPS = 128
"""Most steps a set takes before its boundary is decided. Past it: the bound."""

STEP = 8
"""Characters every reading advances by when they all stand at one position in
different control states — small, since a meeting is usually one element off."""

LEAD_STEP = 2
"""Characters the reading ahead steps first at a loop boundary, to see it die."""


class Split(BaseException):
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
        stack: list[Frame[Any]],
        pos: int,
        key: tuple[Any, ...] = (),
    ) -> None:
        """Hold the children and where they were split from."""
        super().__init__(f"live set: split at {pos}")
        self.children = children
        self.stack = stack
        self.pos = pos
        self.key = key


class Level(NamedTuple):
    """One split a reading came through, and the frames of it that completed.

    :ivar stack: The stack the split was taken on — what a rank there reads.
    :ivar pos: Where the boundary stood.
    :ivar done: Each of the split's copied frames that completed before a later
        split, by depth: where it completed, and its copy.
    :ivar key: The split's boundary: its control state and number of ways.
    """

    stack: list[Frame[Any]]
    pos: int
    done: dict[int, tuple[int, Frame[Any]]]
    key: tuple[Any, ...] = ()


class Strand(NamedTuple):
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
    levels: tuple[Level, ...]


class LiveSet[Carry](Sides[Carry]):
    """The set driver, hosted for :class:`~.verdicts.Verdicts` to inherit; the
    rank it reads is declared here, beside the lane it is asked through."""

    __slots__ = ()

    pos: int
    stack: list[Frame[Carry]]

    def _rank(self, stop: Side, take: Side) -> int:
        """Provided by ``Verdicts`` — two sides, ranked by their ledgers."""
        raise NotImplementedError

    def _split(self, children: list[Side], pos: int) -> Split:
        """The signal a boundary inside a reading raises, its children built.

        :raises ProbeFork: When the reading already came through
            :data:`~...admission.NESTING_DEPTH` splits — the bound.
        """
        if forks_deep(self.stack) >= NESTING_DEPTH:
            raise ProbeFork(
                f"live set at {pos}: a reading split {NESTING_DEPTH} times;"
                " the gated engine decides",
                pos,
            )
        key = (*control_signature(self.stack, pos), len(children))
        return Split(children, list(self.stack), pos, key)

    def _decide(self, roots: Sequence[Callable[[], Side]], ahead_first: bool) -> int:
        """The way the boundary goes: an index into ``roots``. A way is left
        whichever die, since a step stops as soon as one is (:meth:`_driven`):
        if that one dies too, the live drive finds out.

        :param roots: Each way the boundary can go, as a builder of its side.
        :param ahead_first: A loop boundary, whose reading ahead steps first.
        :raises ProbeFork: On a decider tie, an undecidable reading, or the bound.
        """
        kept = self._caches.scope.ahead.answered(self.stack, self.pos, len(roots))
        return kept if kept >= 0 else self._settled(roots, ahead_first)

    def _settled(self, roots: Sequence[Callable[[], Side]], ahead_first: bool) -> int:
        """The set itself, from its own split; a decided set leaves the live
        drive the choices its survivors share past it (:func:`planned`). One
        that holds :data:`WITNESS_FROM` readings asks whether its last way can
        be witnessed (:meth:`_outlasting`), while the run affords it, and one
        that passes a bound, or that no rank decides, once more. It settles on
        that at once, but for a witness that made choices for an audit only if
        it cannot decide: what it finds out itself answers those too."""
        level = Level(self.stack, self.pos, {})
        readings = [
            Strand(side, (j,), (side[7],), (level,))
            for j, side in enumerate(build() for build in roots)
        ]
        before, ahead = readings, self._caches.scope.ahead
        last = (roots[-1], [(one.side[1], one.side[7]) for one in readings])
        early, asked = True, False
        found: Witnessed | None = None
        try:
            for step in range(SET_STEPS):
                readings = self._merged(readings)
                ways = _ways(readings)
                if len(ways) <= 1:
                    ahead.answers = planned(readings)
                    return next(iter(ways))
                before = readings
                readings = self._stepped(readings, ahead_first and not step)
                if len(readings) < WITNESS_FROM:
                    continue
                past = len(readings) > SET_MAX
                if past and not asked and found is None:
                    found = self._outlasting(last, before)
                elif early:
                    found = self._early(last, before)
                early, asked = False, asked or past
                if found is not None and found.sole:
                    ahead.answers = found.answers
                    return found.way
                if not past:
                    continue
                readings = self._relieved(readings)
                if len(readings) > SET_MAX and len(_ways(readings)) > 1:
                    raise _past(self.pos, f"{len(readings)} readings exceed {SET_MAX}")
            raise _past(self.pos, f"undecided after {SET_STEPS} steps")
        except ProbeFork:
            if found is None and not asked:
                found = self._outlasting(last, before)
            if found is None:
                raise
            ahead.answers = found.answers
            return found.way

    def _early(self, last: Last, readings: list[Strand]) -> Witnessed | None:
        """A witness before the set needs one, while the run affords its failing."""
        ahead, size = self._caches.scope.ahead, len(self.text)
        if not ahead.affords(WITNESS_TEXTS * size):
            return None
        found = self._outlasting(last, readings)
        if found is None:
            ahead.failed += size - self.pos
        return found

    def _outlasting(self, last: Last, readings: list[Strand]) -> Witnessed | None:
        """The last way, if a witness of it outlasts every other way's
        ``readings`` (:meth:`_witnessed`)."""
        others = [
            _at(reading, 0)[5]
            for reading in readings
            if reading.path[0] != len(last[1]) - 1
        ]
        return self._witnessed(last, readings[0].levels[0].stack, others)

    def _stepped(self, readings: list[Strand], ahead_first: bool) -> list[Strand]:
        """One step: the readings furthest behind driven to where the next one
        stands (all of them a :data:`STEP` on where they stand together); at a
        loop boundary, the readings ahead a :data:`LEAD_STEP` first."""
        places = sorted({reading.side[1] for reading in readings})
        if ahead_first and len(places) > 1:
            lead = places[-1]
            readings = self._driven(readings, lambda at: at == lead, lead + LEAD_STEP)
            if len({reading.path[0] for reading in readings}) <= 1:
                return readings
        places = sorted({reading.side[1] for reading in readings})
        behind = places[0]
        target = places[1] if len(places) > 1 else behind + STEP
        return self._driven(readings, lambda at: at == behind, target)

    def _takes_longest(self) -> bool:
        """Provided by ``Verdicts`` — whether the decider is leftmost-longest."""
        raise NotImplementedError

    def _untried(self) -> bool:
        """Whether the kernel holds a stop nobody has tried, so that where a
        frame can end is not known. Only a deferring one can."""
        return False

    def _all_shown(self) -> bool:
        """Whether no way or value can be missing from what a set is shown: a
        loop's stops no one holds, a stop not tried yet, or an empty match the
        program has one value for and the grammar two."""
        deferral = self.tables.program.deferral
        held = deferral is None or deferral.complete
        return held and not self.tables.empty_twice and not self._untried()

    def _witnessed(
        self,
        last: Last,
        stack: list[Frame[Carry]],
        others: list[list[int]],
    ) -> Witnessed | None:
        """A witness of a boundary's last way (:func:`~.witness.witnessed`),
        asked for only over the whole text under leftmost-longest, and where the
        set is shown everything (:meth:`_all_shown`)."""
        scope = self._caches.scope
        if not (scope.asks() and self._takes_longest() and self._all_shown()):
            return None
        audits = len(self._caches.audits)
        return witnessed(
            self.text,
            (last[1], stack),
            others,
            lambda: longest(last[0], self._advance, scope, audits),
        )

    def _chosen(self, item: int, ways: int) -> int:
        """The way a witness takes at a boundary of ``item`` of the top frame
        that can go ``ways`` ways, or ``-1`` where none is being driven and the
        reading splits. One made for an audit or a cut text proves nothing."""
        caches = self._caches
        witness, side = caches.scope.witness, caches.side
        if witness is None:
            return -1
        depth = under = -1
        if len(caches.audits) != witness.audits:
            witness.audited = True
        elif side is not None and caches.scope.whole():
            depth, under = bearing(self.stack, item, side[5])
        key = (*control_signature(self.stack, self.pos), ways)
        return witness.choose(key, depth, under)

    def _relieved(self, readings: list[Strand]) -> list[Strand]:
        """A set past its bound, before it forks: the readings that stand
        together ahead without meeting, each place's driven one character on,
        where they can meet, and merged — round after round while the set is
        past its bound, holds two ways and has a crowded place ahead. The step
        keeps them waiting for the readings behind, and a run of island ends
        grows the set by two a place: a round's readings, driven on, split
        into pairs of their own further ahead. Merged once more on the way out,
        so the meetings the step just made are merged before the bound is read,
        a round or none."""
        for _round in range(SET_STEPS):
            if len(readings) <= SET_MAX or len(_ways(readings)) <= 1:
                break
            behind = min(reading.side[1] for reading in readings)
            crowded = _crowded(readings, behind)
            if not crowded:
                break
            for place in crowded:
                readings = self._driven(
                    readings, lambda at, at_=place: at == at_, place + 1
                )
            readings = self._merged(readings)
        return self._merged(readings)

    def _driven(
        self, readings: list[Strand], chosen: Callable[[int], bool], target: int
    ) -> list[Strand]:
        """``readings`` with each one standing where ``chosen`` holds driven to
        ``target``: advanced, pruned where it dies, or replaced by its children
        where it splits.

        The readings of the smallest ways are driven first, and the step ends
        as soon as one way is left: a way's last reading dying decides the
        set, and the rest need not move for it. Readings keep their order.
        """
        ways: dict[int, int] = {}
        for reading in readings:
            ways[reading.path[0]] = ways.get(reading.path[0], 0) + 1
        live = len(ways)
        chosen_ones = [
            index
            for index, reading in enumerate(readings)
            if chosen(reading.side[1]) and reading.side[0]
        ]
        chosen_ones.sort(key=lambda index: ways[readings[index].path[0]])
        results: list[list[Strand]] = [[reading] for reading in readings]
        for index in chosen_ones:
            if live <= 1:
                break
            reading = readings[index]
            try:
                driven = self._advance(reading.side, target)
            except Split as split:
                results[index] = split_children(reading, split)
                continue
            if driven is None:
                results[index] = []
                ways[reading.path[0]] -= 1
                live -= not ways[reading.path[0]]
            else:
                results[index] = [
                    Strand(driven, reading.path, reading.forks, reading.levels)
                ]
        return [reading for result in results for reading in result]

    def _merged(self, readings: list[Strand]) -> list[Strand]:
        """``readings`` with every two that meet merged into one. A cheap key
        goes first — where it stands, the sub-runs it still has to settle, its
        depth and top frame — and only readings sharing it pay the full
        control state (:func:`meeting`)."""
        if len({reading.side[1] for reading in readings}) == len(readings):
            return readings  # no two stand together
        cheap: dict[tuple[Any, ...], int] = {}
        for reading in readings:
            near = _near(reading.side)
            cheap[near] = cheap.get(near, 0) + 1
        groups: dict[Any, list[Strand]] = {}
        for index, reading in enumerate(readings):
            alone = cheap[_near(reading.side)] == 1
            key = index if alone else meeting(reading.side)
            groups.setdefault(key, []).append(reading)
        out: list[Strand] = []
        for group in groups.values():
            kept = group[0]
            for other in group[1:]:
                kept = self._met(kept, other)
            out.append(kept)
        return out

    def _met(self, one: Strand, other: Strand) -> Strand:
        """Two readings that met, as one: equal values keep the later way (the
        take); different values are ranked at the split where they parted —
        the first whose choice both did not roll back (:func:`ranked_level`).

        :raises ProbeFork: On a tie the decider does not separate.
        """
        at = _parted(one, other)
        stop, take = (one, other) if one.path[at] < other.path[at] else (other, one)
        if _agree(stop, take):
            return take
        at = ranked_level(stop, take, at)
        if at < 0:
            raise ProbeFork(
                f"live set at {self.pos}: two readings parted only where they"
                " cannot be ranked; the gated engine decides",
                self.pos,
            )
        if (stop.path[at], stop.forks[at]) > (take.path[at], take.forks[at]):
            stop, take = take, stop
        level = stop.levels[at]
        saved_stack, saved_pos = self.stack, self.pos
        self.stack, self.pos = level.stack, level.pos
        try:
            verdict = self._rank(_at(stop, at), _at(take, at))
        finally:
            self.stack, self.pos = saved_stack, saved_pos
        if verdict == FORKED:
            raise ProbeFork(
                f"live set at {level.pos}: two readings the decider does not"
                " separate; the gated engine decides",
                level.pos,
            )
        return take if verdict == TAKE else stop


def _past(pos: int, bound: str) -> ProbeFork:
    """The refusal of a set at ``pos`` that passed ``bound``."""
    return ProbeFork(f"live set at {pos}: {bound}; the gated engine decides", pos)


def planned(survivors: list[Strand]) -> list[tuple[Boundary, int]]:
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


def _ways(readings: list[Strand]) -> set[int]:
    """The ways of the set's own boundary its readings still stand for."""
    return {reading.path[0] for reading in readings}


def _crowded(readings: list[Strand], behind: int) -> list[int]:
    """The places ahead of ``behind`` where readings that did not merge stand
    together."""
    count: dict[int, int] = {}
    for reading in readings:
        count[reading.side[1]] = count.get(reading.side[1], 0) + 1
    return sorted(at for at, n in count.items() if n > 1 and at != behind)


def _near(side: Side) -> tuple[Any, ...]:
    """What two sides that meet must share, cheaply read: their position, the
    sub-runs left to settle, and their stack's depth and top frame."""
    stack = side[0]
    if not stack:
        return (side[1], -1)
    top = stack[-1]
    return (side[1], len(side[4]), len(stack), id(top.arm), top.i)


def meeting(side: Side) -> tuple[Any, ...]:
    """What two sides must share to have one future: a completed side its
    position alone; any other its position, the sub-runs it still has to
    settle — each with the entry it stands in and, for an entry under audit,
    where the winner ends and how many rivals it has met — and its control
    state."""
    if not side[0]:
        return (side[1], "done")
    return (side[1], _settling(side), control_signature(side[0], side[1]))


def _settling(side: Side) -> tuple[tuple[int, ...], ...]:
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


def _agree(one: Strand, other: Strand) -> bool:
    """Whether two readings that meet built the same values since they parted."""
    at = _parted(one, other)
    return same_value(built_since(one, at), built_since(other, at))


def built_since(reading: Strand, at: int) -> Any:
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


def _chain_values(frame: Frame[Any], base: Frame[Any] | None) -> tuple[Any, ...]:
    """``frame``'s sink values, oldest first, down its fork chain to ``base``."""
    links: list[list[Any]] = []
    link: Frame[Any] | None = frame
    while link is not None and link is not base:
        links.append(link.sinks or [])
        link = link.inherited
    width = max((len(sinks) for sinks in links), default=0)
    return tuple(
        tuple(
            value
            for sinks in reversed(links)
            if k < len(sinks) and sinks[k]
            for value in sinks[k]
        )
        for k in range(width)
    )


def _parted(one: Strand, other: Strand) -> int:
    """The split where two readings parted: the first where they went another
    way, or one way to another end. A resumed stop asks its boundary again with
    ends of its own, where the same way ends elsewhere."""
    mine, theirs = one.forks, other.forks
    for at, (way, other_way) in enumerate(zip(one.path, other.path)):
        if way != other_way or mine[at] != theirs[at]:
            return at
    return min(len(one.path), len(other.path)) - 1


def ranked_level(one: Strand, other: Strand, first: int) -> int:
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


def _rolled_back(one: Strand, other: Strand, at: int) -> bool:
    """Whether both readings dropped split ``at``'s frames from one depth on:
    equal completions below it, and that depth's unreadable on both."""
    for left, right in zip(_at(one, at)[5], _at(other, at)[5]):
        if left != right or left == UNSEEN:
            return left == right == UNSEEN
    return False


def _at(reading: Strand, at: int) -> Side:
    """``reading`` as a side of split ``at``: its ledger and copies relative to
    the stack that split was taken on — the completions frozen since, and the
    reading's own for the frames still open — and its own step there."""
    level = reading.levels[at]
    ledger, copies = reading.side[5], reading.side[6]
    ends: list[int] = []
    frames: list[Frame[Any]] = []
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


def split_children(reading: Strand, split: Split) -> list[Strand]:
    """The readings a split replaces ``reading`` with: each level it came
    through freezing what completed before the split, and a level of its own."""
    ledger, copies = reading.side[5], reading.side[6]
    levels = tuple(
        level._replace(
            done={
                **level.done,
                **{
                    depth: (ledger[depth], copies[depth])
                    for depth in range(len(level.stack))
                    if depth not in level.done and ledger[depth] != PENDING
                },
            }
        )
        for level in reading.levels
    )
    levels += (Level(split.stack, split.pos, {}, split.key),)
    return [
        Strand(child, reading.path + (index,), reading.forks + (child[7],), levels)
        for index, child in enumerate(split.children)
    ]
