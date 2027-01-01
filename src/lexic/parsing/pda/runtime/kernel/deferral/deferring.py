"""Deferring — the kernel that parks a deferred take, and resumes its stops where the drive dies.

The hot path is the kernel's own: a deferred loop runs longest where it is
matched, and the plain kernel carries none of this. This kernel's span match
and iteration settle ask on every owner's take (:meth:`_deferred_span`,
:meth:`_deferred_iteration`) — the span is tested against the next candidate
window position, found once per parse, and PARKED where one lies inside.
Every site that reads a failure as its scope's death resumes the
parks that scope owns — the whole run, an attempt sub-run, an entry whose take
does not compose — and the live set's readings resume theirs through their
lanes. A park is
owned by the sub-runs in flight when it was made and by the outcomes that took
them on; when an attempt settles, the kept arm's parks pass to the attempt's
list and the rest are dropped, and a closed iteration drops the parks it made.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from lexic.parsing.pda.compiler.program.flatten import FlatArm, FlatClone
from lexic.parsing.pda.compiler.program.opcodes import (
    BUILD_TRANSPARENT,
    OP_CC,
    OP_LIT,
)
from lexic.parsing.pda.compiler.specs import IslandPayload
from lexic.parsing.pda.core.charsets import CharSet
from lexic.parsing.pda.core.errors import (
    PdaFail,
    ProbeFork,
)
from lexic.parsing.pda.core.loopback import Loopback
from lexic.parsing.pda.runtime.admission import Floor, Side, composes
from lexic.parsing.pda.runtime.build import Frame
from lexic.parsing.pda.runtime.kernel.deferral.parks import (
    DEFERRING_SLOTS,
    Lineages,
    Park,
    ParkMemo,
    Snapshot,
    before_take,
    side_context,
    snapshot,
    standing,
)
from lexic.parsing.pda.runtime.kernel.deferral.resume import (
    FLOOR,
    RANKED,
    RUN,
    SIDE,
    SUB,
    Reentered,
    Resuming,
    Revived,
)
from lexic.parsing.pda.runtime.kernel.driver import PdaKernel
from lexic.parsing.pda.runtime.kernel.verdicts.floors import UNSEEN, next_stop, reopen
from lexic.parsing.pda.runtime.kernel.verdicts.readings import Split, Strand

__all__ = ["Deferring", "DeferringKernel", "DeferringNestingKernel"]

type Loopbacks = tuple[Loopback | None, ...]
"""An arm's owner marks: per item, the loopback of the take it commits."""

type Where = tuple[bool, int, int]
"""An owner: whether it is an attempted iteration, its frame's depth, its item."""


class Deferring[Carry](Resuming[Carry]):
    """The deferring kernel: the park points and the death sites, over the
    resume machinery and lanes of :class:`Resuming`."""

    __slots__ = ()

    # ── park points ───────────────────────────────────────────────────

    def _has_candidate(self, end: int, loopback: Loopback) -> bool:
        """Whether a window position before ``end`` heads ``loopback`` — asked
        only where the program's owners carry more than one, and never in a
        run over a cut text, whose take is no carving of its own: the
        positions are the whole text's, past where that run's text ends."""
        if self._caches.scope.cut:
            return False
        if self._deferral.owned.shared:
            return True
        return self._deferral.candidate_before(self.text, end, loopback)

    def _deferred_span(
        self, frame: Frame[Carry], marks: Loopbacks, i: int, pos: int, end: int
    ) -> None:
        """Park the item's take where a candidate stop lies inside it: the
        kernel's span match asks on every owner's span, and the window test
        comes first."""
        state = self._deferral
        if not (
            end > state.wins[state.wi] or (state.wi and state.wins[state.wi - 1] > pos)
        ):
            return
        loopback = marks[i]
        if loopback is None or end <= pos + 1 or not state.spans_window(pos, end):
            return
        if not self._has_candidate(end, loopback):
            return
        where: Where = (False, len(self.stack) - 1, i)
        self._park(
            where, (pos, end), loopback, self._lengths_before(frame, frame.arm, i)
        )

    def _deferred_iteration(
        self,
        frame: Frame[Carry],
        marks: Loopbacks,
        i: int,
        pos: int,
        got: tuple[int, list[Carry]],
    ) -> None:
        """Park the iteration's take where a candidate stop lies inside it:
        the kernel's iteration settle asks on every owner's take, and the
        window test comes first."""
        state, end = self._deferral, got[0]
        if not (
            end > state.wins[state.wi] or (state.wi and state.wins[state.wi - 1] > pos)
        ):
            return
        loopback = marks[i]
        if loopback is None or end <= pos + 1 or not state.spans_window(pos, end):
            return
        if not self._has_candidate(end, loopback):
            return
        stack = self.stack
        depth = len(stack) - 1  # the iterating frame: the loop decision is its own
        if stack[depth] is not frame:
            depth = next(d for d, f in enumerate(stack) if f is frame)
        self._park((True, depth, i), (pos, end), loopback, None)

    def _dropped_iteration(self, holder: list[Carry]) -> None:
        """A closed iteration's parks go with it: the ones its sub-run made."""
        state = self._deferral
        if state.parks and id(holder) in state.owned.named:
            self._prune_chain(holder)

    def _park(
        self,
        where: Where,
        span: tuple[int, int],
        loopback: Loopback,
        taken: tuple[Snapshot[Carry], list[list[Carry]]] | None,
    ) -> None:
        """Park the take ``span`` of the owner ``where``: the stack by
        reference (:func:`~.parks.snapshot`, or ``taken`` as read before the
        take's value was appended), owned by the sub-runs in flight, keeping
        the drained states of the resumes in flight alive."""
        snap, chain = self._snapshot() if taken is None else taken
        state = self._deferral
        for holder in chain:
            state.owned.named[id(holder)] = holder
        carries = tuple(state.drained.ctx)
        for key in carries:
            state.drained.live[key].alive += 1
        memo = ParkMemo(side_context(self._caches, state.set.reading))
        state.parks.append(
            Park(snap, *span, *where, loopback, list(chain), carries, memo)
        )

    def _snapshot(self) -> tuple[Snapshot[Carry], list[list[Carry]]]:
        """The stack as it stands, with the side's floors where one drives."""
        caches = self._caches
        floors = caches.side[4] if caches.probing and caches.side is not None else None
        return snapshot(self.stack, floors, tuple(caches.audits), self._routes)

    def _lengths_before(
        self, frame: Frame[Carry], arm: FlatArm, i: int
    ) -> tuple[Snapshot[Carry], list[list[Carry]]]:
        """The snapshot as it stood before the matcher appended this item's
        take value (:func:`~.parks.before_take`): a text-only item appended nothing."""
        snap, chain = self._snapshot()
        if arm.kinds[i] in (OP_CC, OP_LIT):
            return snap, chain
        transparent = frame.clone.mode == BUILD_TRANSPARENT
        return before_take(snap, len(self.stack) - 1, transparent, i), chain

    # ── ownership ─────────────────────────────────────────────────────

    def _prune_chain(self, holder: list[Carry]) -> None:
        """Drop every park the sub-run that reported ``holder`` made."""
        parks = self._deferral.parks
        if not parks or not self._maybe_owned(holder):
            return
        kept = [p for p in parks if not self._owned_by(p, holder)]
        if len(kept) != len(parks):
            self._parks_gone([p for p in parks if self._owned_by(p, holder)])
            parks[:] = kept

    def _settle_floor(self, floor: Floor, got: tuple[int, list[Carry]] | None) -> bool:
        """The floor's holder stands for the outcome list while it settles, so
        the parks it owns are found through either. The arm a live set ranks
        settles bare (:data:`~.resume.RANKED`): the set's sides are the arms,
        so no entry is tried or audited again — the outcome stands, or the
        side dies with it."""
        entry = floor[5]
        if entry is not None and entry[4] is RANKED:
            del self.stack[floor[0] :]
            self.pos = floor[1]
            if got is None or not composes(entry[0].attempt[0], self.text, got[0]):
                raise PdaFail(
                    f"attempt: the ranked arm ends nowhere at {floor[1]}", floor[1]
                )
            self._settle_arm(got, None, entry[1])
            return True
        alias = self._deferral.owned.alias
        if got is not None:
            alias[id(got[1])] = floor[2]
        try:
            return super()._settle_floor(floor, got)
        finally:
            if got is not None:
                alias.pop(id(got[1]), None)

    def attempt(
        self,
        clone: FlatClone[Carry],
        out: list[Carry],
        ran: int = -1,
        got: tuple[int, list[Carry]] | None = None,
    ) -> None:
        """The attempt, its parks kept to the kept arm's: an attempt no entry
        matches drops the parks its entries made, and one that settles keeps
        the kept arm's, owned from here on by ``out`` — the list the attempt
        run settles into, whose death or carrying side owns them."""
        parks = self._deferral.parks
        mark0 = len(parks)
        try:
            super().attempt(clone, out, ran, got)
        except PdaFail as fail:
            if len(parks) > mark0 and not isinstance(fail, ProbeFork):
                self._parks_gone(parks[mark0:])
                del parks[mark0:]
            raise
        if len(parks) > mark0:
            kept = self._deferral.owned.kept
            tail = [
                p for p in parks[mark0:] if kept is not None and self._owned_by(p, kept)
            ]
            self._parks_gone([p for p in parks[mark0:] if p not in tail])
            parks[mark0:] = tail
            if tail:
                self._deferral.owned.named[id(out)] = out
                for park in tail:
                    park.chain.append(out)

    def _match_span(self, frame: Frame[Carry], arm: FlatArm, i: int, pos: int) -> int:
        """An owner item's span is the deferral's park point
        (:meth:`_deferred_span`); every other span is the kernel's own."""
        end = super()._match_span(frame, arm, i, pos)
        if arm.deferred is not None:
            self._deferred_span(frame, arm.deferred, i, pos, end)
        return end

    def _attempt_settle(
        self,
        frame: Frame[Carry],
        arm: FlatArm,
        i: int,
        pos: int,
        got: tuple[int, list[Carry]] | None,
    ) -> int:
        """An owner's taken iteration is the deferral's park point
        (:meth:`_deferred_iteration`); one the settle does not keep drops the
        parks its sub-run made (:meth:`_dropped_iteration`)."""
        if arm.deferred is None or got is None:
            return super()._attempt_settle(frame, arm, i, pos, got)
        self._deferred_iteration(frame, arm.deferred, i, pos, got)
        step = super()._attempt_settle(frame, arm, i, pos, got)
        if step != i:  # the loop closed: the iteration was not kept
            self._dropped_iteration(got[1])
        return step

    def _settle_arm(
        self,
        won: tuple[int, list[Carry]],
        rivals: list[tuple[int, list[Carry]]] | None,
        out: list[Carry],
    ) -> None:
        """The kept arm's holder is noted for the park prune: the winner's where
        no rival is ranked against it (:meth:`_kept_arm` notes the ranked one)."""
        if rivals is None:
            self._deferral.owned.kept = won[1]
        super()._settle_arm(won, rivals, out)

    def _other_ends(
        self, got: tuple[int, list[Carry]], follow: CharSet
    ) -> tuple[tuple[int, list[Carry]], ...]:
        """An entry whose greedy take does not compose answers with the latest
        stop of its own parks that does, before it is dropped: the take's
        death inside the entry."""
        holder = got[1]
        if not self._maybe_owned(holder) or not any(
            self._owned_by(p, holder) for p in self._deferral.parks
        ):
            return ()
        pos, text, scope = self.pos, self.text, self._caches.scope
        catching, scope.catching = scope.catching, 0  # driven in place
        try:
            resumed = self._try_scope(
                lambda p: self._owned_by(p, holder),
                SUB,
                len(self.stack),
                accept=lambda end: composes(follow, text, end),
            )
        finally:
            scope.catching = catching
        self.pos = pos  # the resumed sub-run left the cursor at its end
        return () if resumed is None else (resumed,)

    # ── death sites ───────────────────────────────────────────────────

    def run(self) -> Carry:
        """The parse; where it dies with parks left, the latest stop that
        derives the whole input. A fork is the gated engine's question, not a
        death: a stop must not replace the carving that asked it."""
        try:
            return super().run()
        except ProbeFork:
            raise
        except PdaFail:
            if not self._deferral.parks:
                raise
            got = self._try_scope(lambda p: True, RUN, 0)
            if got is None or not got[1]:
                raise
            return got[1][0]

    def _missed(
        self,
        island: IslandPayload | None,
        pos: int,
        sub: FlatClone[Carry],
        holder: list[Carry],
    ) -> tuple[int, list[Carry]] | None:
        """The death site of the parks a sub-run made: one that missed resumes
        them (:meth:`~.resume.Resuming._sub_died`) before an island is asked.
        The resume stands where the sub-run stood in the nesting count: a
        stop's drive that dies in a sub-run of its own resumes again, and the
        chain is caught at the depth as nested sub-runs are."""
        scope = self._caches.scope
        scope.nested += 1
        try:
            got = self._sub_died(sub, holder)
        finally:
            scope.nested -= 1
        return got if got is not None else super()._missed(island, pos, sub, holder)

    def _settle_failed(
        self,
        floors: list[Floor],
        ledger: list[int] | None,
        failure: Exception,
        live: bool,
    ) -> int:
        """A failed floor's settle. A sub-run that died above its floor first
        resumes the parks made inside it (:meth:`_floor_died`): the stop
        installed and committed, and the floor drive re-entered over it — the
        floor's record names the installed root's list, the snapshot's
        sub-runs are floors of its own, the ledger is pending again from the
        floor. Else the miss, its replacing entry's end made readable."""
        depth = floors[-1][0] if floors else -1
        if (
            floors
            and isinstance(failure, PdaFail)
            and not isinstance(failure, ProbeFork)
        ):
            reentered = self._floor_died(floors[-1])
            if reentered is not None:
                side = self._caches.side
                if ledger is not None and side is not None:
                    reopen(ledger, side[6], self.stack, depth)
                start, _holder, _live, loop, entry = floors[-1][1:]
                floors[-1] = (depth, start, reentered.root, [], loop, entry)
                floors.extend(reentered.floors)
                return next_stop(floors, ledger, depth)
        self._deferral.owned.resumed_at = None
        nxt = super()._settle_failed(floors, ledger, failure, live)
        self._ledger_resumed(ledger, depth)
        return nxt

    def _floor_died(self, floor: Floor) -> Reentered[Carry] | None:
        """The floor's parks resumed at their latest stop that commits, or
        ``None`` where none does — the death site of a sub-run no Python call
        waits on (``Floors._catch``), as :meth:`~.resume.Resuming._sub_died`
        is of one that has."""
        holder = floor[2]
        if not self._maybe_owned(holder) or not any(
            self._owned_by(p, holder) for p in self._deferral.parks
        ):
            return None
        got = self._try_parks(lambda p: self._owned_by(p, holder), FLOOR, floor[0])
        return got if isinstance(got, Reentered) else None

    def _reached(
        self, depth: int, floors: list[Floor], ledger: list[int] | None, live: bool
    ) -> int:
        """A floor reached and settled, then the deferral's two reads: a
        replacing entry's readable end, and the drained state at the settle."""
        self._deferral.owned.resumed_at = None
        settling = bool(floors) and floors[-1][0] == depth
        nxt = super()._reached(depth, floors, ledger, live)
        if settling:
            if self._deferral.owned.resumed_at is not None:
                self._ledger_resumed(ledger, depth)
            if self._deferral.drained.ctx:
                self._drained_here()
        return nxt

    def _drained_here(self) -> None:
        """A resumed drive just settled a marked root — the point the drained
        prefix cannot predict past — and stands in a drained state read off
        the live stack (:meth:`~.parks.Drained.arrive`).

        :raises PdaFail: The state is proven dead.
        """
        caches = self._caches
        floors = caches.side[4] if caches.probing and caches.side is not None else None
        key = (self.pos, standing(self.stack, floors, caches.audits))
        if self._deferral.drained.arrive(key, tuple(caches.audits)):
            raise PdaFail(f"deferred: drained state at {self.pos} is dead", self.pos)

    def _ledger_resumed(self, ledger: list[int] | None, depth: int) -> None:
        """A floor's entry replaced by a rival whose run a sub-scope resume
        produced ends where the attempt committed: that end is the parent
        item's span end on this side, a position the rank compares against
        the other side's, not unseen."""
        at = self._deferral.owned.resumed_at
        if ledger is None or at is None or at[0] != depth or depth >= len(ledger):
            return
        if ledger[depth] == UNSEEN and self.pos == at[1]:
            ledger[depth] = self.pos

    # ── seeding ───────────────────────────────────────────────────────

    def _seed(
        self, side: Side, seeds: list[Park[Carry]], ranked: list[Carry] | None = None
    ) -> None:
        """``side`` given a lane of its own copies of ``seeds``, each over its
        own candidate list; ``ranked`` is the arm's holder in an arm's lane."""
        lane = [
            park._replace(memo=park.memo.fork(list(self._candidates_of(park)), ranked))
            for park in seeds
        ]
        self._deferral.lanes[id(side)] = (side, lane)

    def _untried(self) -> bool:
        """Whether a park, its own or a side's, has a stop to resume at."""
        lanes = [lane for _side, lane in self._deferral.lanes.values()]
        return any(
            self._candidates_of(park)
            for parks in (self._deferral.parks, *lanes)
            for park in parks
        )

    def _candidates_of(self, park: Park[Carry]) -> list[int]:
        """The park's candidates, listed on first need."""
        memo = park.memo
        if memo.candidates is None:
            memo.candidates = self._cands(park)
        return memo.candidates

    def _kept_arm(
        self,
        won: tuple[int, list[Carry]],
        rivals: list[tuple[int, list[Carry]]],
        out: list[Carry],
    ) -> tuple[int, list[Carry]]:
        """Each arm's side carries the parks its sub-run made, so a dying arm
        side revives on its latest stop before the arms are ranked; the kept
        arm's holder is noted for the park prune."""
        parks, owned = self._deferral.parks, self._deferral.owned
        held, owned.arm_parks = (
            owned.arm_parks,
            {
                id(values): [p for p in parks if self._owned_by(p, values)]
                for _end, values in (won, *rivals)
            },
        )
        try:
            kept = super()._kept_arm(won, rivals, out)
        except Split:  # one child per arm, seeded with its arm's parks
            self._deferral.set.seeded = {
                id(p): p for lst in owned.arm_parks.values() for p in lst
            }
            raise
        finally:
            owned.arm_parks = held
        owned.kept = kept[1]
        return kept

    def _extent_side(self, k: int, end: int, values: list[Carry]) -> Side:
        """An arm's side, seeded with the arm's parks while arms are ranked."""
        side = super()._extent_side(k, end, values)
        arm_parks = self._deferral.owned.arm_parks
        seeds = arm_parks.get(id(values)) if arm_parks else None
        if seeds:
            self._seed(side, seeds, values)
        return side

    def _side(
        self,
        arm: FlatArm,
        i: int,
        pos: int,
        taken: tuple[int, list[Carry]] | None,
    ) -> Side:
        """A loop boundary's side; the TAKE side carries the parks the taken
        iteration's sub-run made, tested only where a park exists."""
        side = super()._side(arm, i, pos, taken)
        parks = self._deferral.parks
        if taken is not None and parks:
            seeds = [p for p in parks if self._owned_by(p, taken[1])]
            if seeds:
                self._seed(side, seeds)
                self._deferral.set.seeded.update((id(p), p) for p in seeds)
        return side

    # ── driving ───────────────────────────────────────────────────────

    def _advance(self, side: Side, limit: int) -> Side | None:
        """The side's lane is the parks list while it drives, and the reading
        of the step the side belongs to (:attr:`SetState.readings`) is the one
        the parks made inside name. The lane follows the result; of a side that
        dies or splits it goes to the reading's lineage (:meth:`_driven`). A
        witness files none: its stops would stand as untried."""
        lanes, state = self._deferral.lanes, self._deferral.set
        entry = lanes.pop(id(side), None) if lanes else None
        lane = entry[1] if entry is not None and entry[0] is side else []
        reading = state.readings.get(id(side))
        saved, self._deferral.parks = self._deferral.parks, lane
        was, revived = state.in_revived, state.revived
        if revived:
            state.in_revived = id(side) in revived
        was_reading = state.reading
        if reading is not None:
            state.reading = reading
        try:
            result = super()._advance(side, limit)
        except Split as split:
            self._split_lane(reading, lane, split.children)
            raise
        finally:
            self._deferral.parks = saved
            state.in_revived, state.reading = was, was_reading
        if result is not None:
            if revived and id(side) in revived:
                revived[id(result)] = result
            if lane and self._caches.scope.witness is None:
                lanes[id(result)] = (result, lane)
        elif lane and reading is not None:
            self._lineage(reading, lane)
        return result

    def _lineage(self, reading: Strand, lane: list[Park[Carry]]) -> None:
        """``lane`` recorded under ``reading`` for the step's revival, once:
        a revived reading dying again brings the same lane back."""
        waiting = self._deferral.set.lineages.waiting
        if not any(parks is lane for _reading, parks in waiting):
            waiting.append((reading, lane))

    def _split_lane(
        self, reading: Strand | None, lane: list[Park[Carry]], children: Sequence[Side]
    ) -> None:
        """A split side's lane, less the parks already seeded into the
        children: a step reading's go to its lineage, and a revived reading's
        children are revived ones; a side driven outside a step leaves them
        for its own split (:attr:`SetState.split_lane`)."""
        state = self._deferral.set
        seeded, state.seeded = state.seeded, {}
        rest = [p for p in lane if id(p) not in seeded]
        if reading is None:
            state.split_lane = rest
            return
        if rest:
            state.lineages.waiting.append((reading, rest))
        if id(reading.side) in state.revived:
            state.revived.update((id(child), child) for child in children)

    def _revive(
        self, lane: list[Park[Carry]], target: int, reading: Strand
    ) -> list[Strand]:
        """The readings a dead reading's lane revives: one, a split's
        children, or none. ``reading`` is the one the lane belonged to: a
        live-drive park revived here takes its path and levels."""
        state = self._deferral.set
        saved, self._deferral.parks = self._deferral.parks, lane
        was, state.reading = state.reading, reading
        try:
            got = self._try_parks(lambda p: True, SIDE, 0, limit=target)
        finally:
            self._deferral.parks = saved
            state.reading = was
        if not isinstance(got, Revived):
            return []
        strands = got.strands
        state.revived.update((id(strand.side), strand.side) for strand in strands)
        if not got.split:
            self._deferral.lanes[id(strands[0].side)] = (strands[0].side, lane)
        else:
            state.lineages.waiting.append((reading, lane))
        return strands

    def _driven(
        self, readings: list[Strand], chosen: Callable[[int], bool], target: int
    ) -> list[Strand]:
        """The step, its readings known by their sides to the drives it
        makes, then every lineage no reading descends from any more revived
        from its parks — a dead reading's, on its own way."""
        state = self._deferral.set
        saved, state.readings = state.readings, {id(r.side): r for r in readings}
        try:
            flat = super()._driven(readings, chosen, target)
        finally:
            state.readings = saved
        lineages = state.lineages
        living = lineages.living(flat, len(self.text)) if lineages.waiting else ()
        for lineage in list(lineages.waiting):
            reading, parks = lineage
            if parks and reading.path not in living:
                revived = self._revive(parks, target, reading)
                flat.extend(revived)
                lineages.met += [(reading.path, one.path) for one in revived]
                living = lineages.living(flat, len(self.text))
            if not parks:
                lineages.waiting.remove(lineage)
        return flat

    def _settled(self, roots: Sequence[Callable[[], Side]], ahead_first: bool) -> int:
        """The set, its lineages its own."""
        state = self._deferral.set
        saved, state.lineages = state.lineages, Lineages()
        try:
            return super()._settled(roots, ahead_first)
        finally:
            state.lineages = saved

    def _met(self, one: Strand, other: Strand) -> Strand:
        """Two readings that met, as one: the loser's lane joins the kept's,
        and the lanes waiting on the loser's path wait on the kept's too."""
        kept = super()._met(one, other)
        lineages = self._deferral.set.lineages
        if lineages.waiting:
            gone = other if kept is one else one
            lineages.met.append((gone.path, kept.path))
        lanes = self._deferral.lanes
        if not lanes:
            return kept
        loser = other if kept is one else one
        lk = lanes.pop(id(kept.side), None)
        ll = lanes.pop(id(loser.side), None)
        merged = (ll[1] if ll and ll[0] is loser.side else []) + (
            lk[1] if lk and lk[0] is kept.side else []
        )
        if merged:
            lanes[id(kept.side)] = (kept.side, merged)
        return kept

    def _contest(
        self,
        sub: FlatClone[Carry],
        won: tuple[int, list[Carry]],
        got: tuple[int, list[Carry]],
        clone: FlatClone,
    ) -> bool:
        """A value question inside a REVIVED reading is held, not raised: the
        winner stands and the reading goes on to be ranked. Kept, the live
        drive re-asks the question and refuses; pruned, it was never the gated
        engine's. An original side keeps the base behaviour."""
        try:
            return super()._contest(sub, won, got, clone)
        except ProbeFork as fork:
            state = self._deferral.set
            if (
                not state.in_revived
                or not self._caches.probing
                or "two arms span" not in fork.args[0]
            ):
                raise
            return False


class DeferringKernel[M](Deferring[M]):
    """The kernel of a program that defers a loop's stops, on a text that
    holds a candidate stop."""

    __slots__ = DEFERRING_SLOTS


class DeferringNestingKernel[M](Deferring[M]):
    """The deferring kernel of a program whose sub-runs nest past the
    in-place depth: the counted drive, parking and resuming."""

    __slots__ = DEFERRING_SLOTS
    _sub_drive = PdaKernel.counted_drive
