"""A deferring kernel that says what it did — the deferral tests' one witness.

A park and a resume leave nothing in the model they produce, so a test that
only compared models could pass with the deferral never running. The
:class:`Watching` kernel is the real deferring kernel, with each park point,
resume and prune noted as it happens; a test asserts on those notes to prove
the path it pins ran.
"""

from __future__ import annotations

import random
import weakref
from collections import Counter
from collections.abc import Callable, Sequence
from typing import Any, NamedTuple

from lexic.compile import CompiledGrammar, compile_text
from lexic.model import GrammarModel
from lexic.parsing.earley.kernel.forest.support.ambiguity import DEFAULT_CONFIG
from lexic.parsing.pda.compiler.program.flatten import FlatClone
from lexic.parsing.pda.compiler.tables import PdaTables
from lexic.parsing.pda.core.errors import PdaFail
from lexic.parsing.pda.core.loopback import Loopback
from lexic.parsing.pda.runtime.admission import Audit, Floor, Side
from lexic.parsing.pda.runtime.build import Frame
from lexic.parsing.pda.runtime.kernel.deferral.deferring import Deferring
from lexic.parsing.pda.runtime.kernel.deferral.parks import (
    DEFERRING_SLOTS,
    DeferralState,
    Park,
    SideContext,
    Snapshot,
)
from lexic.parsing.pda.runtime.kernel.deferral.resume import RANKED, RUN, Resumed
from lexic.parsing.pda.runtime.kernel.kernel import PdaKernel
from lexic.parsing.pda.runtime.kernel.verdicts.readings import Strand
from lexic.parsing.product import ProductExecutor
from lexic.parsing.products import ModelProduct, earley_model, model_product
from tests.unit.lexic.parsing.pda.runtime.flat_support import flat_clone
from tools.fuzz_census import VARIANTS, grammar

__all__ = [
    "AUDITED",
    "Dying",
    "Resume",
    "Splitting",
    "Values",
    "Watching",
    "WatchingNesting",
    "audit",
    "built",
    "cuts",
    "earley",
    "fuzz_grammar",
    "watched",
]


class Resume(NamedTuple):
    """One stop taken.

    :ivar park: The park, by identity.
    :ivar pos: Where its span began.
    :ivar end: Where its take ended.
    :ivar cut: The stop it was resumed at.
    :ivar scope: The death site's scope — ``"run"``, ``"sub"`` or ``"side"``.
    :ivar ok: Whether the resumed drive went on to its scope's end.
    :ivar lost: Whether a settled attempt had already dropped the park.
    :ivar after_loss: Whether a settled attempt had dropped any park before.
    """

    park: int
    pos: int
    end: int
    cut: int
    scope: str
    ok: bool
    lost: bool
    after_loss: bool


class Values(list[Any]):
    """An audit's value list a weak reference can watch: a plain list takes
    none, and a tuple neither, so this is how a test sees a record freed."""


AUDITED = flat_clone()
"""The attempt clone every fake audit record names, so two records built
alike are equal in content and distinct only by identity."""


def audit(
    depth: int = 1,
    pos: int = 0,
    end: int | None = None,
    rivals: list[tuple[int, list[Any]]] | None = None,
) -> tuple[Audit, weakref.ref[Values]]:
    """A fake audit record ``(depth, clone, entry, pos, (end, values),
    rivals)`` — the winner ending at ``end``, two past ``pos`` unless named —
    whose winner's values are :class:`Values`, and a weak reference to that
    list: it reads ``None`` once nothing holds the record."""
    values = Values(["won"])
    won = (pos + 2 if end is None else end, values)
    return (depth, AUDITED, 0, pos, won, rivals), weakref.ref(values)


class Watching(Deferring):
    """The deferring kernel as the family's ``DeferringKernel`` is built —
    the deferral's chain plus its one slot — noting its parks, resumes,
    prunes, drained states, merges, the sub-runs it drove past the in-place
    depth, the ranked arms' lanes and floors, and the parks made inside
    revived sides."""

    __slots__ = (
        *DEFERRING_SLOTS,
        "parks_made",
        "resumes",
        "lost",
        "drained_keys",
        "met_losers",
        "ranked_settles",
        "counts",
    )

    def __init__(
        self,
        tables: PdaTables,
        text: str,
        executor: ProductExecutor[Any] | None = None,
    ) -> None:
        """The kernel over ``text``, with nothing noted yet."""
        super().__init__(tables, text, executor, config=DEFAULT_CONFIG)
        self.parks_made: list[Park] = []
        self.resumes: list[Resume] = []
        self.lost: list[Park] = []
        self.drained_keys: list[tuple[Any, ...]] = []
        self.met_losers: set[int] = set()
        self.ranked_settles: list[bool] = []
        self.counts: Counter[str] = Counter()

    @property
    def in_place(self) -> int:
        """The in-place depth this kernel drives sub-runs to."""
        return self._caches.scope.bound

    @property
    def state(self) -> DeferralState:
        """The deferral's state, as the run left it."""
        return self._deferral

    def next_park(
        self, parks: list[Park], owned: Callable[[Park], bool]
    ) -> Park | None:
        """The youngest owned park still worth taking, exhausting the rest on
        the way, as a death site asks for it."""
        return self._next_park(parks, owned)

    def has_candidate(self, end: int, loopback: Loopback) -> bool:
        """Whether a stop before ``end`` heads ``loopback``, as a take asks."""
        return self._has_candidate(end, loopback)

    def in_cut_text(self) -> None:
        """The run marked as one over a cut text, as a bounded re-run is."""
        self._caches.scope.cut = True

    def side_context(self, park: Park) -> SideContext:
        """The reading a side resume of ``park`` builds into."""
        return self._side_context(park)

    def resumed(self, park: Park, drained: tuple[Any, ...]) -> Resumed:
        """``park`` taken at its drained state ``drained``, at the run's scope."""
        return self._resumed(park, drained, RUN, 0, -1)

    def _dropped_iteration(self, holder: list[Any]) -> None:
        """An owner's iteration closed unkept; counted."""
        self.counts["dropped iteration"] += 1
        super()._dropped_iteration(holder)

    def _other_ends(
        self, got: tuple[int, list[Any]], follow: Any
    ) -> tuple[tuple[int, list[Any]], ...]:
        """An entry's other ends where its take does not compose; an entry
        answered from its own parks is counted."""
        ends = super()._other_ends(got, follow)
        self.counts["other end"] += bool(ends)
        return ends

    def _advance(self, side: Side, limit: int) -> Side | None:
        """A side's drive; one driven outside a step that dies carrying a
        lane is counted, with whether it left a lineage."""
        state, lanes = self._deferral.set, self._deferral.lanes
        entry = lanes.get(id(side)) if lanes else None
        laned = entry is not None and entry[0] is side and bool(entry[1])
        outside, lineages = id(side) not in state.readings, state.lineages.waiting
        before = len(lineages)
        result = super()._advance(side, limit)
        if result is None and outside and laned:
            self.counts["outside death"] += 1
            self.counts["outside death, lineage"] += len(lineages) != before
        return result

    def _lineage(self, reading: Strand, lane: list[Park]) -> None:
        """A dead step reading's lane recorded; a lane already held counted."""
        held = any(
            parks is lane for _reading, parks in self._deferral.set.lineages.waiting
        )
        self.counts["lineage"] += 1
        self.counts["lineage, held already"] += held
        super()._lineage(reading, lane)

    def _revive(self, lane: list[Park], target: int, reading: Strand) -> list[Strand]:
        """A lineage revived after its step; one that revived a reading counted."""
        strands = super()._revive(lane, target, reading)
        self.counts["revived after step"] += bool(strands)
        return strands

    def _driven(
        self, readings: list[Strand], chosen: Callable[[int], bool], target: int
    ) -> list[Strand]:
        """A step; one leaving its readings registered is counted."""
        flat = super()._driven(readings, chosen, target)
        self.counts["steps"] += 1
        self.counts["readings left"] += bool(self._deferral.set.readings)
        return flat

    def _catch(self, floor: int) -> None:
        """A sub-run at the in-place depth, settling the ones past it; counted."""
        self.counts["catch"] += 1
        super()._catch(floor)

    def _seed(
        self, side: Side, seeds: list[Park], ranked: list[Any] | None = None
    ) -> None:
        """Seed a side's lane; a lane seeded for a ranked arm is counted."""
        self.counts["ranked seed"] += ranked is not None
        super()._seed(side, seeds, ranked)

    def _settle_floor(self, floor: Floor, got: tuple[int, list[Any]] | None) -> bool:
        """Settle a floor; a ranked arm's floor is noted, with whether it stood."""
        entry = floor[5]
        if entry is None or entry[4] is not RANKED:
            return super()._settle_floor(floor, got)
        try:
            settled = super()._settle_floor(floor, got)
        except PdaFail:
            self.ranked_settles.append(False)
            raise
        self.ranked_settles.append(True)
        return settled

    def _park(
        self,
        where: tuple[bool, int, int],
        span: tuple[int, int],
        loopback: Loopback,
        taken: tuple[Snapshot, list[list[Any]]] | None,
    ) -> None:
        """Park, and note the park if one was made — inside a revived side,
        whether it carries the driven reading's levels and a ledger covering
        every level's stack."""
        before = len(self._deferral.parks)
        super()._park(where, span, loopback, taken)
        if len(self._deferral.parks) == before:
            return
        park = self._deferral.parks[-1]
        self.parks_made.append(park)
        state, side = self._deferral.set, park.memo.side
        revived = state.in_revived or self.counts["reviving"] > 0
        if side is None or not revived or state.reading is None:
            return
        self.counts["revived park"] += 1
        self.counts["revived park, reading's levels"] += (
            side.levels is state.reading.levels
        )
        ledger = side.ledger
        self.counts["revived park, ledger covers"] += ledger is None or all(
            len(ledger) >= len(level.stack) for level in side.levels
        )

    def _drive_side(self, ctx: SideContext, side: Side, limit: int) -> Resumed:
        """A resumed side's drive, the park points inside it noted as revived."""
        self.counts["reviving"] += 1
        try:
            return super()._drive_side(ctx, side, limit)
        finally:
            self.counts["reviving"] -= 1

    def attempt(
        self,
        clone: FlatClone[Any],
        out: list[Any],
        ran: int = -1,
        got: tuple[int, list[Any]] | None = None,
    ) -> None:
        """The attempt; where it settles, the parks its entries made that the
        kept arm does not own are noted as lost."""
        made = len(self.parks_made)
        super().attempt(clone, out, ran, got)
        alive = {id(park) for park in self._deferral.parks}
        self.lost.extend(p for p in self.parks_made[made:] if id(p) not in alive)

    def _met(self, one: Strand, other: Strand) -> Strand:
        """Two readings met; the parks of the one not kept are noted."""
        before = {key: lane for key, (_side, lane) in self._deferral.lanes.items()}
        kept = super()._met(one, other)
        loser = other if kept is one else one
        self.met_losers.update(id(park) for park in before.get(id(loser.side), ()))
        return kept

    def _resumed(
        self, park: Park, drained: tuple[Any, ...], scope: str, floor: int, limit: int
    ) -> Resumed:
        """One cut taken; its drained state noted."""
        self.drained_keys.append(drained)
        return super()._resumed(park, drained, scope, floor, limit)

    def _resume(
        self, park: Park, cut: int, scope: str, floor: int, limit: int
    ) -> Resumed:
        """The park taken at ``cut``, and whether its drive went on."""
        got = super()._resume(park, cut, scope, floor, limit)
        lost = any(p is park for p in self.lost)
        self.resumes.append(
            Resume(
                id(park),
                park.pos,
                park.end,
                cut,
                scope,
                got is not None,
                lost,
                bool(self.lost),
            )
        )
        return got


class Dying(Watching):
    """:class:`Watching` whose every resumed cut dies at once, so what a
    resume records about its drained state is read with nothing driven."""

    __slots__ = ()

    def _resume(
        self, park: Park, cut: int, scope: str, floor: int, limit: int
    ) -> Resumed:
        """The cut dies."""
        return None


class Splitting(Watching):
    """:class:`Watching` whose every stop's own run comes to a boundary that
    goes two ways, as a boundary over a cut text can outside any reading."""

    __slots__ = ()

    def _rerun_bounded(self, park: Park, cut: int, forked: list[Frame]) -> bool:
        """The re-run splits where the park began."""
        raise self._split([], park.pos)


class WatchingNesting(Watching):
    """:class:`Watching` for a program whose sub-runs nest: the counted
    drive, as the deferring nesting kernel runs it."""

    __slots__ = ()

    _sub_drive = PdaKernel.counted_drive


def built(source: str, key: str) -> tuple[CompiledGrammar, ModelProduct]:
    """``source`` compiled, with the model product to parse with."""
    compiled = compile_text(source, cache_key=f"deferral-{key}")
    return compiled, model_product(compiled.codegen_grammar, compiled.product)


def watched(
    compiled: CompiledGrammar, product: ModelProduct, text: str
) -> tuple[Watching, GrammarModel | PdaFail]:
    """One deferring parse of ``text`` — counted where the program nests, as
    the parse picks — the kernel, and the model or the :class:`PdaFail` it
    declined with."""
    kind = WatchingNesting if product.pda.program.nests else Watching
    kernel = kind(product.pda, text, compiled.product.executor)
    try:
        return kernel, kernel.run()
    except PdaFail as fail:
        return kernel, fail


def earley(compiled: CompiledGrammar, product: ModelProduct, text: str) -> GrammarModel:
    """Earley's model of ``text``."""
    return earley_model(
        product.instance_grammar, text, compiled.product, product.tables
    )


def cuts(resumes: Sequence[Resume]) -> list[int]:
    """The stops taken, in order."""
    return [resume.cut for resume in resumes]


def fuzz_grammar(seed: int, index: int) -> str:
    """The fuzz census's grammar ``index`` of variant D under ``seed`` — the
    census's own naming, ``D-<seed>-<index>``."""
    rng = random.Random(seed)
    source = ""
    for _ in range(index + 1):
        source = grammar(VARIANTS["D"], rng)
    return source
