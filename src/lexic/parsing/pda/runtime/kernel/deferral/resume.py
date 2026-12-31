"""Resuming — a death takes the parks its scope owns, youngest first, and re-runs each stop.

The root of the deferring kernel's chain, over the kernel itself: the
deferral's state, the machinery every death site calls
(:meth:`Resuming._try_parks`), and the LANES the live set's readings carry.
A park is taken at its latest candidate stop first: the snapshot is copied,
the owner re-run against the text cut there (:meth:`Resuming._rerun_bounded`),
the sub-runs the copies stand inside read back as floors
(:meth:`Resuming._floors_for`), and the drive goes on from the commit — live,
or as a side of the live set the park was made inside.

Two memos keep a resume from paying twice: a park whose control state every
cut of has died is dead at its take (:func:`~.parks.park_key`), and a DRAINED
state — the control state right after a resumed owner commits and its finished
frames pop — proven dead by one resume is a lookup for the next cut that
drains to it.

A park made inside a side's drive belongs to that reading: its lane, the parks
list while the side drives. The lane follows the driven side, merges with the
lane of a reading it meets, passes to a split's children as their lineage, and
revives a reading that dies with parks left, after the step (:meth:`Deferring._driven`). An
attempt's arms, ranked as sides, each carry their own sub-run's parks; a loop
boundary's TAKE side carries those the taken iteration's sub-run made.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import NamedTuple, Never

from lexic.exceptions import EngineInvariantError, LexicError
from lexic.parsing.earley.kernel.forest.support.ambiguity import (
    DEFAULT_CONFIG,
    ParseConfig,
)
from lexic.parsing.pda.compiler.program.flatten import FlatClone
from lexic.parsing.pda.compiler.tables import PdaTables
from lexic.parsing.pda.core.errors import PdaFail, ProbeFork, Suspended
from lexic.parsing.pda.runtime.admission import Audit, Floor, Side
from lexic.parsing.pda.runtime.build import Frame
from lexic.parsing.pda.runtime.islands import claim_ends
from lexic.parsing.pda.runtime.kernel.decisions import FRAMES_PER_LEVEL
from lexic.parsing.pda.runtime.kernel.deferral.parks import (
    DeferralState,
    DrainedKey,
    Life,
    Park,
    SideContext,
    copies,
    drained_prefix,
    names,
    park_key,
    rolled_back,
)
from lexic.parsing.pda.runtime.kernel.driver import PdaKernel
from lexic.parsing.pda.runtime.kernel.verdicts.floors import PENDING, UNSEEN
from lexic.parsing.pda.runtime.kernel.verdicts.liveset import (
    Split,
    Strand,
    split_children,
)
from lexic.parsing.pda.runtime.kernel.verdicts.sides import auditing, entered
from lexic.parsing.product import ProductExecutor

__all__ = [
    "FLOOR",
    "RANKED",
    "RESUME_FRAMES",
    "RUN",
    "SIDE",
    "SUB",
    "Reentered",
    "Resumed",
    "Revived",
    "Resuming",
]

RANKED: list[tuple[int, list[Never]]] = []
"""The rivals of a floor whose arm the live set ranks: none to audit — the
set's sides ARE the arms, so the floor settles its arm bare."""

RESUME_FRAMES = 7
"""The Python frames a sub-run's death adds to its level when it resumes a
park, at most: the death site, the scope's try, the parks' loop, the memo, the
resume, the drive gone on, and the drive. The in-place depth is read with them
(:data:`~...decisions.FRAMES_PER_LEVEL` alone is the plain kernel's level)."""

RUN, SUB, SIDE, FLOOR = "run", "sub", "side", "floor"
"""Where a death resumes from: the whole run, an attempt sub-run, a reading of
the live set, or a sub-run left on the stack for a floor drive to settle."""


class Reentered[Carry](NamedTuple):
    """A floor's resume: the latest stop installed and committed, the floor
    drive to go on over it.

    :ivar floors: The sub-runs the installed snapshot holds above the floor.
    :ivar root: The list the floor's sub-run reports into.
    """

    floors: list[Floor]
    root: list[Carry]


class Revived(NamedTuple):
    """A side's resume: the readings it goes on as.

    :ivar strands: The one reading, or the children of its split.
    :ivar split: Whether a boundary split it.
    """

    strands: list[Strand]
    split: bool


type Resumed[Carry] = tuple[int, list[Carry]] | Revived | Reentered[Carry] | None
"""What a resume yields: the live scope's ``(end, values)``; a side's
:class:`Revived`; a floor's :class:`Reentered`; ``None`` for a stop that dies."""

type Accept = Callable[[int], bool] | None
"""A test on a resumed end, where the scope needs one."""


def ranked_lanes[Carry](
    ctx: SideContext[Carry], forked: list[Frame[Carry]]
) -> tuple[list[int] | None, list[Frame[Carry]]]:
    """A resumed side's ledger and rank copies from the context it resumes
    into: the context's own, every frame pushed since the set fork pending."""
    if ctx.ledger is None:
        return None, []
    ledger, old = list(ctx.ledger), ctx.copies
    rank_copies = [forked[d] if d < len(forked) else old[d] for d in range(len(ledger))]
    if len(forked) > len(ledger):  # pushed since the set fork: pending
        ledger += [PENDING] * (len(forked) - len(ledger))
        rank_copies += forked[len(rank_copies) :]
    return ledger, rank_copies


class Resuming[Carry](PdaKernel[Carry]):
    """The kernel with the deferral's state and its resume machinery; the park
    points, death sites and the live set's lanes are
    :class:`~.deferring.Deferring`'s."""

    __slots__ = ()

    _deferral: DeferralState[Carry]

    def __init__(
        self,
        tables: PdaTables,
        text: str,
        executor: ProductExecutor[Carry] | None = None,
        *,
        config: ParseConfig = DEFAULT_CONFIG,
        delegate: bool = False,
    ) -> None:
        """Prepare the parse (the kernel's construction) and the deferral's
        state: the candidate stops of ``text`` are found once, here."""
        super().__init__(tables, text, executor, config=config, delegate=delegate)
        deferral = tables.program.deferral
        if deferral is None:
            raise EngineInvariantError("a program that defers nothing has no stops")
        positions = deferral.positions(text)
        self._deferral = DeferralState(positions, len(text), deferral.shared)
        scope = self._caches.scope
        scope.bound = (
            scope.bound * FRAMES_PER_LEVEL // (FRAMES_PER_LEVEL + RESUME_FRAMES)
        )

    def _sub_died(
        self, sub: FlatClone[Carry], holder: list[Carry]
    ) -> tuple[int, list[Carry]] | None:
        """A sub-run that missed, unwound, resumes the parks made inside it,
        if any: the stop one resumed reached stands as the sub-run's own, its
        values in ``holder``, the cursor left where the caller had it.

        :raises ProbeFork: Where the resumed stops fork, as the sub-run would.
        """
        if id(holder) not in self._deferral.owned.named:
            return None
        if not any(names(p.chain, holder) for p in self._deferral.parks):
            return None
        pos = self.pos
        try:
            got = self._try_scope(
                lambda p: names(p.chain, holder), SUB, len(self.stack)
            )
        except ProbeFork as fork:
            claim_ends(fork, holder, sub)
            raise
        except PdaFail:
            return None
        finally:
            self.pos = pos
        if got is None:
            return None
        holder[:] = got[1]  # the stop's values, as the sub-run's own
        return got[0], holder

    def _maybe_owned(self, holder: list[Carry]) -> bool:
        """Whether any park CAN be owned by ``holder``'s sub-run: the named index."""
        owned = self._deferral.owned
        if id(holder) in owned.named:
            return True
        alias = owned.alias.get(id(holder))
        return alias is not None and id(alias) in owned.named

    def _owned_by(self, park: Park[Carry], holder: list[Carry]) -> bool:
        """Whether ``park`` was made inside ``holder``'s sub-run: by the holder,
        or by the floor holder a reached floor's outcome list stands for."""
        if names(park.chain, holder):
            return True
        alias = self._deferral.owned.alias.get(id(holder))
        return alias is not None and names(park.chain, alias)

    def _parks_gone(self, parks: Sequence[Park[Carry]]) -> None:
        """Parks leaving every lane for good: each drained state they kept
        alive loses one holder, and one whose resume died with none left is dead."""
        drained = self._deferral.drained
        for park in parks:
            for key in park.carries:
                entry = drained.live[key]
                entry.alive -= 1
                if entry.alive == 0 and entry.died:
                    drained.dead.add(key)

    # ── taking parks ──────────────────────────────────────────────────

    def _try_parks(
        self,
        owned: Callable[[Park[Carry]], bool],
        scope: str,
        floor: int,
        limit: int = -1,
        accept: Accept = None,
    ) -> Resumed[Carry]:
        """Resume the parks ``owned`` holds, youngest first and each at its
        latest candidate first, until one yields; ``None`` when none does. An
        exhausted park is dropped and its key recorded dead.

        :param scope: :data:`RUN`, :data:`SUB` or :data:`SIDE`.
        :param floor: The depth the resumed scope stands on.
        :param limit: A side's drive limit.
        """
        parks = self._deferral.parks
        while True:
            park = self._next_park(parks, owned)
            if park is None:
                return None
            memo = park.memo
            cut = memo.candidates.pop(0) if memo.candidates else -1
            if self._came_through(park, cut):
                continue
            if memo.prefix is None:
                memo.prefix = drained_prefix(park)  # once per park
            drained = (cut, memo.prefix)  # one control state, one future
            if drained in self._deferral.drained.dead:
                continue
            got = self._resumed(park, drained, scope, floor, limit)
            if got is None:
                continue
            if isinstance(got, Reentered):
                self._owning(park, got.root)
                return got
            if isinstance(got, Revived):
                self._deferral.set.lineages.revived(park_key(park), cut, got.strands)
                return got
            if accept is not None and not accept(got[0]):
                del self.stack[floor:]
                continue
            if scope == SUB:  # the entry's new outcome owns the park
                self._owning(park, got[1])
                self._deferral.owned.resumed_at = (floor, got[0])
            return got

    def _owning(self, park: Park[Carry], root: list[Carry]) -> None:
        """The list a resumed sub-run reports into owns ``park`` from here."""
        park.chain.append(root)
        self._deferral.owned.named[id(root)] = root

    def _try_scope(
        self,
        owned: Callable[[Park[Carry]], bool],
        scope: str,
        floor: int,
        accept: Accept = None,
    ) -> tuple[int, list[Carry]] | None:
        """:meth:`_try_parks` for the run or a sub-run: its ``(end, values)``."""
        got = self._try_parks(owned, scope, floor, accept=accept)
        return None if isinstance(got, (Revived, Reentered)) else got

    def _next_park(
        self, parks: list[Park[Carry]], owned: Callable[[Park[Carry]], bool]
    ) -> Park[Carry] | None:
        """The youngest owned park with a candidate left and a live key;
        owned parks without one are exhausted on the way."""
        idx = len(parks) - 1
        while idx >= 0:
            park = parks[idx]
            if owned(park):
                if park.memo.candidates is None:
                    park.memo.candidates = self._cands(park)
                if park.memo.candidates and not self._dead_park(park):
                    return park
                self._deferral.owned.dead.add(park_key(park))
                self._parks_gone((park,))
                del parks[idx]
            idx -= 1
        return None

    def _cands(self, park: Park[Carry]) -> list[int]:
        """The window positions inside the park's span, latest first, tested
        against the owner's loopback where the program's owners carry several."""
        wins, text = self._deferral.wins, self.text
        lo = park.pos + 1
        at = self._deferral.wi
        while at and wins[at - 1] >= lo:
            at -= 1
        while wins[at] < lo:
            at += 1
        found: list[int] = []
        while wins[at] < park.end:
            found.append(wins[at])
            at += 1
        found.reverse()
        if self._deferral.owned.shared:
            return found
        return [i for i in found if park.loopback.at(text, i)]

    def _dead_park(self, park: Park[Carry]) -> bool:
        """The dead-key test at the park's take: one made in a state every cut
        of which has died is exhausted on the spot."""
        dead = self._deferral.owned.dead
        return bool(dead) and park_key(park) in dead

    def _came_through(self, park: Park[Carry], cut: int) -> bool:
        """Whether the park's reading, its maker or the dying one, came through
        this cut of this state already."""
        state = self._deferral.set
        maker = park.memo.side or state.reading
        if maker is None or not state.lineages.taken:
            return False
        return state.lineages.came_through(park_key(park), cut, maker.path)

    def _resumed(
        self, park: Park[Carry], drained: DrainedKey, scope: str, floor: int, limit: int
    ) -> Resumed[Carry]:
        """One cut taken under its drained state: the state is carried while
        the resume runs, and recorded dead when the resume dies with no park
        made under it still alive."""
        memo = self._deferral.drained
        if drained not in memo.live:  # the park's own state: its records pinned
            memo.pins.append(park.snap.audits)
            memo.live[drained] = Life()
        entry = memo.live[drained]
        memo.ctx.append(drained)
        sites, memo.sites = memo.sites, []
        try:
            got = self._resume(park, drained[0], scope, floor, limit)
        finally:
            here, memo.sites = memo.sites, sites
            del memo.ctx[len(memo.ctx) - 1 - len(here) :]
        if got is None:
            for key in (drained, *here):
                life = memo.live[key] if key is not drained else entry
                life.died = True
                if life.alive == 0:
                    memo.dead.add(key)
        return got

    # ── one resume ────────────────────────────────────────────────────

    def _resume(
        self, park: Park[Carry], cut: int, scope: str, floor: int, limit: int
    ) -> Resumed[Carry]:
        """The park taken at ``cut``: the snapshot installed, the owner re-run
        to the cut, the floors read, and the drive gone on from the commit.

        :raises ProbeFork: A boundary inside a live resume's re-run goes both
            ways, and no set stands to carry them: undecidable, not a death.
        """
        if scope == SIDE:
            return self._resume_side(park, cut, limit)
        ctx = park.memo.side
        forked = copies(park, ctx is not None and ctx.ledger is not None, {})
        self._install(park, forked, scope, floor)
        try:
            ok = self._rerun_bounded(park, cut, forked)
            found = self._floors_for(park, floor, scope) if ok else None
        except PdaFail, LexicError:
            found = None
        except Split as split:
            if self._caches.probing:  # the reading being driven splits
                raise
            raise ProbeFork(
                f"resume at {cut}: the stop's own run goes two ways at {split.pos};"
                " the gated engine decides",
                split.pos,
            ) from None
        if found is None:  # the live stack cut to the floor
            del self.stack[floor:]
            return None
        floors, root = found
        if scope == FLOOR:
            return Reentered(floors, root)
        return self._drive_live(scope, floor, floors, root)

    def _resume_side(self, park: Park[Carry], cut: int, limit: int) -> Resumed[Carry]:
        """The park taken at ``cut`` inside the live set: a side of the set,
        built whole before its owner is re-run and the side being driven while
        it is, so a split inside the re-run forks THIS side — its floors, and
        a ledger where it keeps one."""
        ctx = rolled_back(self._side_context(park), park, cut)
        forked = copies(park, ctx.ledger is not None, {})
        saved = (self.stack, self.pos, self._routes)
        self._install(park, forked, SIDE, 0)
        side = self._reopened_side(ctx, park, forked)
        if side is None:
            self.stack, self.pos, self._routes = saved
            return None
        caches = self._caches
        outer, caches.side = caches.side, side
        caches.probing += 1
        try:
            if not self._rerun_bounded(park, cut, forked):
                return None
            side = self._resumed_side(ctx, forked, side[4], side[3])
        except Split as split:
            reading = Strand(side, ctx.path, ctx.forks, ctx.levels)
            return Revived(self._split_children(reading, split), True)
        except ProbeFork:  # undecidable, not a death: another stop must not win
            raise
        except PdaFail, LexicError:
            return None
        finally:
            caches.probing -= 1
            caches.side = outer
            self.stack, self.pos, self._routes = saved
        return self._drive_side(ctx, side, limit)

    def _reopened_side(
        self, ctx: SideContext[Carry], park: Park[Carry], forked: list[Frame[Carry]]
    ) -> Side | None:
        """The side as the park left it, its owner still to run; ``None``
        where the stack does not say how to settle a sub-run it sits inside."""
        try:
            floors, root = self._floors_for(park, 0, SIDE)
        except ProbeFork:
            return None
        return self._resumed_side(ctx, forked, floors, root)

    def _install(
        self, park: Park[Carry], forked: list[Frame[Carry]], scope: str, floor: int
    ) -> None:
        """The park's copies installed as the live stack: whole for a side,
        above ``floor`` otherwise, the root frame holding its values from
        before the park (the stop's own come after)."""
        if scope == SIDE:
            self.stack = forked
        else:
            del self.stack[floor:]
            self.stack.extend(forked[floor:])
        self.pos, self._routes = park.pos, park.snap.routes
        if scope != RUN:
            forked[floor].out[:0] = park.snap.frames[floor].out[: park.snap.outs[floor]]

    def _drive_live(
        self, scope: str, floor: int, floors: list[Floor], root: list[Carry]
    ) -> Resumed[Carry]:
        """The live drive gone on from a resumed commit, to its scope's end. A
        sub-run's past the in-place depth takes the depth's discipline
        (``Floors._catch``): where a drive below settles the suspended
        sub-runs it is left to that drive with its floors, else it settles the
        ones past it itself.

        :raises Suspended: A sub-run's drive a drive below settles.
        """
        caches, state = self._caches, self._caches.scope
        level = caches.probing + 1
        deep = (
            scope == SUB and self.tables.program.nests and state.nested >= state.bound
        )
        if deep and state.catching == level:
            up = Suspended()
            up.floors.extend(reversed(floors))
            raise up
        held = state.catching
        if deep:
            state.catching = level
        try:
            if floors or deep:
                self._drive_floors(floors, None, -1, floor, True)
            else:
                self._drive(floor)
            if scope == RUN and self.pos != len(self.text):
                raise PdaFail(f"trailing input at {self.pos}", self.pos)
        except ProbeFork:
            raise
        except PdaFail:
            del self.stack[floor:]
            return None
        finally:
            state.catching = held
            while floors:  # abandoned with the drive, their audit records too
                self._taken(floors)
        return self.pos, root

    def _drive_side(
        self, ctx: SideContext[Carry], side: Side, limit: int
    ) -> Resumed[Carry]:
        """A resumed commit inside the live set, as a side of the set driven
        to the step's limit: one strand, its split's children, or nothing."""
        self._deferral.lanes[id(side)] = (side, self._deferral.parks)
        strand = Strand(side, ctx.path, ctx.forks, ctx.levels)
        state = self._deferral.set
        was, state.reading = state.reading, strand  # parks made inside name it
        try:
            driven = self._advance(side, limit)
        except Split as split:
            self._deferral.lanes.pop(id(side), None)
            return Revived(self._split_children(strand, split), True)
        finally:
            state.reading = was
        if driven is None:
            return None
        self._deferral.lanes.pop(id(driven), None)
        return Revived([Strand(driven, ctx.path, ctx.forks, ctx.levels)], False)

    def _side_context(self, park: Park[Carry]) -> SideContext[Carry]:
        """The reading a side resume builds into: the park's own, or the dying
        reading's for a live-drive park revived inside a set, kept on the park.
        A split of that reading can stand deeper than the park did: the frames
        past the park's are none of this reading's, so they read as unseen."""
        ctx = park.memo.side
        if ctx is not None:
            return ctx
        reading = self._deferral.set.reading
        if reading is None:
            ctx = SideContext([], None, (), None, (), (), (), ())
        else:
            ledger, frames = None, ()
            if reading.side[5] is not None:
                frames = max((level.stack for level in reading.levels), key=len)
                held = len(park.snap.frames)
                ledger = [PENDING] * held + [UNSEEN] * (len(frames) - held)
            ctx = SideContext(
                [],
                ledger,
                (),
                None,
                frames,
                reading.path,
                reading.forks,
                reading.levels,
            )
        park.memo.side = ctx
        return ctx

    def _resumed_side(
        self,
        ctx: SideContext[Carry],
        forked: list[Frame[Carry]],
        floors: list[Floor],
        root: list[Carry],
    ) -> Side:
        """The side a resumed commit stands as, on the installed copies: its
        ledger and the copies a rank reads always together, both reaching
        every frame on the stack (:func:`ranked_lanes`)."""
        ledger, rank_copies = ranked_lanes(ctx, forked)
        return (
            forked,
            self.pos,
            self._routes,
            root,
            floors,
            ledger,
            rank_copies,
            ctx.step,
        )

    def _split_children(self, reading: Strand, split: Split) -> list[Strand]:
        """The readings a split replaces ``reading`` with, the dying lane's
        parks passed to the children's lineage; a revived reading's children too."""
        children = split_children(reading, split)
        state = self._deferral.set
        lane = state.split_lane
        if lane:
            state.lineages.waiting.append((reading, lane))
        if id(reading.side) in state.revived:
            state.revived.update((id(child.side), child.side) for child in children)
        state.split_lane = None
        return children

    def _rerun_bounded(
        self, park: Park[Carry], cut: int, forked: list[Frame[Carry]]
    ) -> bool:
        """The owner re-run against the text cut at ``cut``, as the stop:
        whether the item's span, or the iteration's sub-run, ends exactly there
        and is committed. A bounded re-run is never a carving of its own."""
        frame = forked[park.depth]
        arm, i = frame.arm, park.item
        whole, scope = self.text, self._caches.scope
        was_cut, scope.cut = scope.cut, True
        catching, scope.catching = scope.catching, 0  # driven in place
        self.text = whole[:cut]
        try:
            if not park.iteration:
                end = super()._match_span(frame, arm, i, park.pos)
                if end != cut:
                    return False
                if frame.ends is not None:
                    frame.ends[i + 1] = cut
                frame.i = i + 1
                self.pos = cut
                return True
            got = super()._attempt_run(arm.payloads[i], park.pos, park.pos)
            if got is None or got[0] != cut:
                return False
            self.text, scope.cut = whole, was_cut
            frame.i = i
            super()._attempt_settle(frame, arm, i, park.pos, got)
            return frame.i == i and self.pos == cut
        finally:
            self.text, scope.cut = whole, was_cut
            scope.catching = catching

    def _floors_for(
        self, park: Park[Carry], floor: int, scope: str
    ) -> tuple[list[Floor], list[Carry]]:
        """The floors the installed snapshot must settle above ``floor``, and
        the list the resumed scope's values land in: the floor frame's holder,
        or the fresh root an entry of the start clone splices into.

        :raises ProbeFork: A sub-run the stack does not say how to settle.
        """
        floors: list[Floor] = []
        stack = self.stack
        root = stack[floor].out
        # a sub-run's own root is its CALLER's to settle: only the frames above it
        for depth in range(floor + (scope != RUN), len(stack)):
            frame = stack[depth]
            start = getattr(frame, "start", None)
            if start is None:
                continue
            start, audit = self._marked_start(park, depth, start)
            holder = park.snap.frames[depth].out
            live = holder[: park.snap.outs[depth]]
            if depth > 0:
                found = self._floors_at(depth, start, frame.out, live, stack[depth - 1])
                if holder is park.memo.ranked:
                    found = ranked(found)
            else:
                found, root = self._root_floor(frame, start, live)
            floors += found if audit is None else auditing(found, audit)
        floors.sort(key=lambda f: f[0])
        return floors, root

    def _marked_start(
        self, park: Park[Carry], depth: int, start: int
    ) -> tuple[int, Audit | None]:
        """A sub-run root's mark as its attempt position: an audited rival's
        record, kept on the snapshot, names its entry and the position.

        :raises ProbeFork: A span check's root, or an audit with no record.
        """
        if start >= 0:
            return start, None
        audit = next((a for a in park.snap.audits if a[0] == depth), None)
        if start != -1 or audit is None:
            raise ProbeFork(f"resume: an unowned sub-run at depth {depth}", self.pos)
        return audit[3], audit

    def _root_floor(
        self, frame: Frame[Carry], start: int, live: list[Carry]
    ) -> tuple[list[Floor], list[Carry]]:
        """The floor of a sub-run at the bottom of the stack — an entry of the
        start clone — and the fresh root its winner splices into.

        :raises ProbeFork: No entry of the start clone owns it.
        """
        owner = entered(self.tables.program.start, frame.clone, self.text, start)
        if owner is None:
            raise ProbeFork(f"resume: an unowned sub-run at {start}", start)
        root: list[Carry] = []
        caller = (owner[0], root, owner[1], None, None)
        return [(0, start, frame.out, live, None, caller)], root


def ranked(found: list[Floor]) -> list[Floor]:
    """``found`` with its innermost floor's entry caller carrying
    :data:`RANKED`: the arm the set ranks, settled bare."""
    *outer, innermost = found
    entry = innermost[5]
    if entry is None:
        return found
    return [*outer, (*innermost[:5], (*entry[:3], None, RANKED))]
