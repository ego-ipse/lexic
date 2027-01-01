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

from lexic.parsing.pda.core.errors import ProbeFork
from lexic.parsing.pda.runtime.admission import (
    NESTING_DEPTH,
    Side,
    Witness,
    control_signature,
    forks_deep,
)
from lexic.parsing.pda.runtime.build import Frame
from lexic.parsing.pda.runtime.kernel.verdicts.floors import PENDING
from lexic.parsing.pda.runtime.kernel.verdicts.readings import (
    Level,
    Meeting,
    Split,
    Strand,
    agree,
    at_split,
    meeting,
    near,
    parted,
    planned,
    ranked_level,
    split_children,
)
from lexic.parsing.pda.runtime.kernel.verdicts.sides import Sides
from lexic.parsing.pda.runtime.kernel.verdicts.witness.witness import (
    NO_BEARING,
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
    "LiveSet",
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


class LiveSet[Carry](Sides[Carry]):
    """The set driver, hosted for :class:`~.verdicts.Verdicts` to inherit; the
    rank it reads is declared here, beside the lane it is asked through."""

    __slots__ = ()

    pos: int
    stack: list[Frame[Carry]]

    def _rank(self, stop: Side, take: Side) -> int:
        """Provided by ``Verdicts`` — two sides, ranked by their ledgers."""
        raise NotImplementedError

    def _split(self, children: list[Side], pos: int) -> Split[Carry]:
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
                readings = self._relieved(readings, found is not None)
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

    def _early(self, last: Last, readings: list[Strand[Carry]]) -> Witnessed | None:
        """A witness before the set needs one, while the run affords its failing."""
        ahead, size = self._caches.scope.ahead, len(self.text)
        if not ahead.affords(WITNESS_TEXTS * size):
            return None
        found = self._outlasting(last, readings)
        if found is None:
            ahead.failed += size - self.pos
        return found

    def _outlasting(
        self, last: Last, readings: list[Strand[Carry]]
    ) -> Witnessed | None:
        """The last way, if a witness of it outlasts every other way's
        ``readings`` (:meth:`_witnessed`)."""
        others = [
            at_split(reading, 0)[5]
            for reading in readings
            if reading.path[0] != len(last[1]) - 1
        ]
        return self._witnessed(last, readings[0].levels[0].stack, others)

    def _stepped(
        self, readings: list[Strand[Carry]], ahead_first: bool
    ) -> list[Strand[Carry]]:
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
        """A witness of a boundary's last way (:func:`~.witness.witness.witnessed`),
        asked for only over the whole text under leftmost-longest, and where the
        set is shown everything (:meth:`_all_shown`)."""
        scope = self._caches.scope
        if not (scope.asks() and self._takes_longest() and self._all_shown()):
            return None
        audits = len(self._caches.audits)
        return witnessed(
            self.text,
            (last[1], stack, self.pos),
            others,
            lambda: longest((last[0], stack), self._advance, scope, audits),
        )

    def _chosen(self, item: int, ways: int, forks: bool = True) -> int:
        """The way a witness takes at a boundary of ``item`` of the top frame
        that can go ``ways`` ways, or ``-1`` where the reading splits: none is
        being driven, or it goes on from that way's side (:func:`longest`),
        whose ledger holds the frames that began since. One made for an audit
        or a cut text proves nothing.

        :param forks: Whether it may go on from a fork: not where a split has
            more sides than these ways.
        """
        caches = self._caches
        witness, side = caches.scope.witness, caches.side
        if witness is None:
            return -1
        bears, forked = NO_BEARING, False
        if len(caches.audits) != witness.audits:
            witness.audited = True
        elif side is not None and caches.scope.whole():
            bears = bearing(self.stack, item, side[5])
            if bears == NO_BEARING and forks and self._may_fork(witness):
                bears = bearing(self.stack, item, [PENDING] * len(self.stack))
                forked = bears != NO_BEARING
        key = (*control_signature(self.stack, self.pos), ways)
        way = witness.choose(key, *bears)
        if not forked or witness.choices[-1].depth < 0:
            return way
        witness.forks += 1
        return -1

    def _may_fork(self, witness: Witness) -> bool:
        """Whether ``witness`` may go on from a fork of the stack here. Its leg is
        read from the fork on, so not past a stop nobody has tried: the reading
        that takes that stop never comes here. From the boundary on, every way
        is read, and such a stop is one.
        """
        return (
            witness.forks >= 0
            and witness.unbroken()
            and not self._untried()
            and forks_deep(self.stack) < NESTING_DEPTH
        )

    def _relieved(
        self, readings: list[Strand[Carry]], proved: bool
    ) -> list[Strand[Carry]]:
        """A set past its bound, before it forks: the readings that stand
        together ahead without meeting, each place's driven one character on,
        where they can meet, and merged — round after round while the set is
        past its bound, holds two ways and has a crowded place ahead. The step
        keeps them waiting for the readings behind, and a run of island ends
        grows the set by two a place: a round's readings, driven on, split
        into pairs of their own further ahead. What reached a place from the
        ones before it is merged before it is driven on, or a round would
        double the readings at every place. Merged once more on the way out, so
        the meetings the step just made are merged before the bound is read, a
        round or none.

        :param proved: Whether a witness has settled the boundary already, so
            that the set is driven on only for what it can hand on: it is given
            up once more than :data:`SET_MAX` stay at one place after they
            were merged, since a set no larger than that is what it is for.
            How many a round holds over all its places says nothing: that
            grows with the text.
        """
        for _round in range(SET_STEPS):
            if len(readings) <= SET_MAX or len(_ways(readings)) <= 1:
                break
            behind = min(reading.side[1] for reading in readings)
            crowded = _crowded(readings, behind)
            if not crowded:
                break
            for place in crowded:
                here = [one for one in readings if one.side[1] == place]
                there = [one for one in readings if one.side[1] != place]
                here = self._merged(here, ties=True)
                if proved and len(here) > SET_MAX:
                    return there + here
                readings = self._driven(
                    there + here, lambda at, at_=place: at == at_, place + 1
                )
            readings = self._merged(readings)
        return self._merged(readings)

    def _driven(
        self, readings: list[Strand[Carry]], chosen: Callable[[int], bool], target: int
    ) -> list[Strand[Carry]]:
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
        results: list[list[Strand[Carry]]] = [[reading] for reading in readings]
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

    def _merged(
        self, readings: list[Strand[Carry]], ties: bool = False
    ) -> list[Strand[Carry]]:
        """``readings`` with every two that meet merged into one. A cheap key
        goes first — where it stands, the sub-runs it still has to settle, its
        depth and top frame — and only readings sharing it pay the full
        control state (:func:`meeting`).

        :param ties: Whether two that no rank separates both stay, for a third
            that is ranked above them.
        :raises ProbeFork: On such a tie, without ``ties``.
        """
        if len({reading.side[1] for reading in readings}) == len(readings):
            return readings  # no two stand together
        places = [near(reading.side) for reading in readings]
        if len(set(places)) == len(places):
            return readings  # no two can meet
        groups: dict[int | Meeting, list[Strand[Carry]]] = {}
        for index, reading in enumerate(readings):
            alone = places.count(places[index]) == 1
            key = index if alone else meeting(reading.side)
            groups.setdefault(key, []).append(reading)
        out: list[Strand[Carry]] = []
        for group in groups.values():
            out += self._unbeaten(group, ties) if len(group) > 1 else group
        return out

    def _unbeaten(self, group: list[Strand[Carry]], ties: bool) -> list[Strand[Carry]]:
        """What is left of readings that all met: one, or those that no rank
        separates from each other. One that is ranked above every other is left
        alone, whichever of them comes first; where the ranks go in a circle,
        what is left depends on the order."""
        kept = group[:1]
        tie: ProbeFork | None = None
        for one in group[1:]:
            level: list[Strand[Carry]] = []
            for held in kept:
                try:
                    one = self._met(held, one)
                except ProbeFork as fork:
                    tie = fork.with_traceback(None)
                    level.append(held)
            kept = [*level, one]
        if tie is not None and len(kept) > 1 and not ties:
            raise tie
        return kept

    def _met(self, one: Strand[Carry], other: Strand[Carry]) -> Strand[Carry]:
        """Two readings that met, as one: equal values keep the later way (the
        take); different values are ranked at the split where they parted —
        the first whose choice both did not roll back (:func:`ranked_level`).

        :raises ProbeFork: On a tie the decider does not separate.
        """
        at = parted(one, other)
        stop, take = (one, other) if one.path[at] < other.path[at] else (other, one)
        if agree(stop, take):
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
            verdict = self._rank(at_split(stop, at), at_split(take, at))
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


def _ways[Carry](readings: list[Strand[Carry]]) -> set[int]:
    """The ways of the set's own boundary its readings still stand for."""
    return {reading.path[0] for reading in readings}


def _crowded[Carry](readings: list[Strand[Carry]], behind: int) -> list[int]:
    """The places ahead of ``behind`` where readings that did not merge stand
    together."""
    count: dict[int, int] = {}
    for reading in readings:
        count[reading.side[1]] = count.get(reading.side[1], 0) + 1
    return sorted(at for at, n in count.items() if n > 1 and at != behind)
