"""Parks — the state a deferred take commits, kept to resume a stop inside it.

A deferred loop runs longest where it is matched, and its OWNER — the item
whose frame-less descent reaches it — commits the take. Where the span holds a
candidate stop, the kernel parks: the originals of the frames in flight, their
scalars and the lengths of their sinks, as they stood at the commit. Nothing
is copied then. A death later TAKES a park: the frames are copied, the saved
state put back, and the owner re-run against the text cut at a stop
(:mod:`~lexic.parsing.pda.runtime.kernel.deferral.resume`).

The records here are the park, its snapshot, the keys that prove a park or
a resumed state dead — the control signature over saved scalars, and the
DRAINED state a cut leads to right after the owner commits — and the deferring
kernel's three cold state records.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Sequence
from typing import NamedTuple

from lexic.ir import IrLeaf, IrSelf
from lexic.parsing.pda.core.loopback import Loopback
from lexic.parsing.pda.runtime.admission import (
    Audit,
    Floor,
    KernelCaches,
    RouteLane,
    Side,
    count_key,
    frames_copy,
)
from lexic.parsing.pda.runtime.build import Frame
from lexic.parsing.pda.runtime.kernel.verdicts.readings import Level, Strand

__all__ = [
    "DEFERRING_SLOTS",
    "DeferralState",
    "Drained",
    "DrainedKey",
    "DrainedPrefix",
    "Life",
    "Lineages",
    "Owned",
    "Park",
    "ParkKey",
    "ParkMemo",
    "SetState",
    "SideContext",
    "Snapshot",
    "ancestry",
    "audit_state",
    "copies",
    "drained_prefix",
    "inflight",
    "names",
    "park_key",
    "rolled_back",
    "side_context",
    "signature",
    "snapshot",
    "standing",
]

DEFERRING_SLOTS = ("_deferral",)
"""The deferral's state as the concrete kernels declare it: one
:class:`DeferralState` record."""

type Scalar = tuple[int, int, tuple[int, ...] | None]
"""One frame's scalar state: its item, its count and its ends, or ``None``."""

type Caps = list[list[int | None] | None]
"""Per frame, per sink slot, the slot's length at park time — ``None`` for a
slot unopened then, or a frame with no sinks at all."""

type Step = tuple[int, int] | tuple[()]
"""A side's fork step (``Side[7]``): an item and where it ends, or none."""

type Marks = tuple[int | None, ...]
"""Per frame, the mark of the sub-run it roots, or ``None``."""

type Tags = tuple[tuple[int, int], ...]
"""The sub-runs in flight, each its root's ``(depth, id(clone))``."""

type FrameKey = tuple[int, int, int, int, int]
"""One frame's control state: its arm, item, count key, clone and start."""

type Signature = tuple[int, tuple[FrameKey, ...]]
"""How many frames a control state covers, and each one's."""

type AuditState = tuple[tuple[int, int, int, int, int], ...]
"""The audits in flight as their settles read them (:func:`audit_state`)."""

type ParkKey = tuple[int, Signature, Tags, AuditState, bool]
"""A park's dead key (:func:`park_key`)."""

type DrainedPrefix = tuple[Signature, Marks, Tags, tuple[int, ...]]
"""A drained state but its position: the control state, the marks, the tags,
and the ids of the audit records (:func:`drained_prefix`)."""

type DrainedKey = tuple[int, DrainedPrefix]
"""A drained state: where it stands, and the rest."""


class Snapshot[Carry](NamedTuple):
    """The stack as it stood when a park was made, by reference.

    :ivar frames: The ORIGINAL frames, bottom first — never copied here.
    :ivar origins: The frame each was forked from then, or ``None``: a frame
        that is built takes its inherited values and lets go of it.
    :ivar scalars: Each frame's :data:`Scalar` then.
    :ivar caps: Each frame's sink lengths then (:data:`Caps`).
    :ivar outs: Each frame's ``out`` length then.
    :ivar marks: Each frame's sub-run mark (``Frame.start``), or ``None``: read
        only on a clone that can root a sub-run, an unset slot costing a raise.
    :ivar tags: The sub-runs in flight, structurally: ``(depth, id(clone))``.
    :ivar audits: The audit runs in flight then.
    :ivar routes: The route lane then.
    """

    frames: list[Frame[Carry]]
    origins: list[Frame[Carry] | None]
    scalars: tuple[Scalar, ...]
    caps: Caps
    outs: list[int]
    marks: Marks
    tags: Tags
    audits: tuple[Audit, ...]
    routes: RouteLane | None


class SideContext[Carry](NamedTuple):
    """What a park made inside a reading's drive keeps of that reading, so a
    resume inside the live set builds a side of the same set.

    :ivar floors: The side's floors then, copied.
    :ivar ledger: Its ledger then, copied.
    :ivar step: The side's fork step (``Side[7]``).
    :ivar root: Its root output.
    :ivar copies: Its rank copies then (``Side[6]``).
    :ivar path: The reading's path through the set's splits.
    :ivar forks: The reading's fork steps.
    :ivar levels: The reading's levels.
    """

    floors: list[Floor]
    ledger: list[int]
    step: Step
    root: list[Carry] | None
    copies: Sequence[Frame[Carry]]
    path: tuple[int, ...]
    forks: tuple[Step, ...]
    levels: tuple[Level, ...]


class ParkMemo[Carry](IrLeaf[IrSelf, IrSelf]):
    """What a park computes when it is first taken, and what its lane sets.

    :ivar key: The park's dead key (:func:`park_key`), once read.
    :ivar prefix: The drained-state prefix (:func:`drained_prefix`), once read.
    :ivar candidates: The stops left to try, latest first; ``None`` until the
        park is first taken.
    :ivar side: The reading the park was made inside, or ``None`` for one the
        live drive made — set when such a park is revived inside a set.
    :ivar ranked: In an arm's lane, the arm's holder: the set the lane's side
        belongs to ranks the arms, so a resume settles that arm bare.
    """

    __slots__ = ("key", "prefix", "candidates", "side", "ranked")

    def __init__(self, side: SideContext[Carry] | None) -> None:
        """Start empty, inside ``side``."""
        self.key: ParkKey | None = None
        self.prefix: DrainedPrefix | None = None
        self.candidates: list[int] | None = None
        self.side = side
        self.ranked: list[Carry] | None = None

    def fork(
        self, candidates: list[int], ranked: list[Carry] | None = None
    ) -> ParkMemo[Carry]:
        """The memo of a lane's own copy of the park, over ``candidates``."""
        forked = ParkMemo(self.side)
        forked.key, forked.prefix, forked.candidates = self.key, self.prefix, candidates
        forked.ranked = ranked
        return forked


class Park[Carry](NamedTuple):
    """One deferred take, as its owner committed it.

    :ivar snap: The stack then (:class:`Snapshot`).
    :ivar pos: Where the span began.
    :ivar end: Where the take ended.
    :ivar iteration: Whether the owner is an attempted iteration (else an item).
    :ivar depth: The owner frame's depth.
    :ivar item: The owner item.
    :ivar loopback: The stops the span may hold.
    :ivar chain: The holder lists of the sub-runs the park was made inside — by
        identity, never by a reusable id — and the outcomes that took them on.
    :ivar carries: The drained states the park keeps alive.
    :ivar memo: What the park learns when taken (:class:`ParkMemo`).
    """

    snap: Snapshot[Carry]
    pos: int
    end: int
    iteration: bool
    depth: int
    item: int
    loopback: Loopback
    chain: list[list[Carry]]
    carries: tuple[DrainedKey, ...]
    memo: ParkMemo[Carry]


def inflight[Carry](
    stack: list[Frame[Carry]], floors: list[Floor] | None
) -> tuple[Marks, Tags]:
    """The sub-runs in flight, read uniformly off a live stack and off a side:
    per depth the root's mark — the frame's own start, or the floor's where
    the side holds the sub-run as a floor — and the structural tags. One
    representation for both, so the state a live drive dies in and the one a
    side dies in are one key."""
    marks: list[int | None] = []
    for frame in stack:
        clone = frame.clone
        marks.append(getattr(frame, "start", None) if clone.marks_start else None)
    if floors:
        top = len(marks)
        for (
            floor
        ) in floors:  # a suspended sub-run's floor can stand past a drained stack
            if floor[0] < top and marks[floor[0]] is None:
                marks[floor[0]] = floor[1]
    tags = tuple(
        (d, id(stack[d].clone)) for d, mark in enumerate(marks) if mark is not None
    )
    return tuple(marks), tags


def snapshot[Carry](
    stack: list[Frame[Carry]],
    floors: list[Floor] | None,
    audits: tuple[Audit, ...],
    routes: RouteLane | None,
) -> tuple[Snapshot[Carry], list[list[Carry]]]:
    """One pass over ``stack``: the :class:`Snapshot`, and the chain — the
    holders of the sub-runs in flight, the marked roots' ``out`` lists and the
    floors' holders."""
    caps: Caps = []
    outs: list[int] = []
    scalars: list[Scalar] = []
    for frame in stack:
        sinks = frame.sinks
        caps.append(
            None if sinks is None else [None if s is None else len(s) for s in sinks]
        )
        outs.append(len(frame.out))
        ends = frame.ends
        scalars.append((frame.i, frame.count, None if ends is None else tuple(ends)))
    marks, tags = inflight(stack, floors)
    chain = [stack[d].out for d, mark in enumerate(marks) if mark is not None]
    if floors:
        chain += [floor[2] for floor in floors]
    snap = Snapshot(
        list(stack),
        [frame.inherited for frame in stack],
        tuple(scalars),
        caps,
        outs,
        marks,
        tags,
        audits,
        routes,
    )
    return snap, chain


def side_context[Carry](
    caches: KernelCaches[Carry], reading: Strand | None
) -> SideContext[Carry] | None:
    """The side ``caches`` drives, as a park made inside it carries it: its
    floors, ledger, step, root, copies and ``reading``'s path, forks and
    levels; ``None`` outside a side."""
    side = caches.side
    if not caches.probing or side is None:
        return None
    return SideContext(
        list(side[4]),
        list(side[5]),
        side[7],
        side[3],
        list(side[6]),
        reading.path if reading is not None else (),
        reading.forks if reading is not None else (),
        reading.levels if reading is not None else (),
    )


def rolled_back[Carry](
    ctx: SideContext[Carry], park: Park[Carry], cut: int
) -> SideContext[Carry]:
    """The reading of ``ctx`` with ``park``'s iteration ending at ``cut``: the
    iteration's own frame completed there, and not at the dropped take's end,
    on the ledger. The splits the reading came through keep what they froze."""
    if not park.iteration:
        return ctx
    child = park.depth + 1
    ledger = list(ctx.ledger)
    if child < len(ledger) and ledger[child] > park.pos:
        ledger[child] = cut
    return ctx._replace(ledger=ledger)


def names[Carry](chain: list[list[Carry]], holder: list[Carry]) -> bool:
    """Whether ``holder`` is one of the lists ``chain`` names — by identity."""
    return any(c is holder for c in chain)


def copies[Carry](
    park: Park[Carry], recording: bool, remap: dict[int, list[Carry]]
) -> list[Frame[Carry]]:
    """The resume's working frames: the park's original frames copied now
    (:func:`frames_copy`, which forks every container empty), their scalar
    state put back as it stood, and each sink slot given its inherited prefix
    cut to the park-time length."""
    snap = park.snap
    forked = frames_copy(snap.frames, recording, remap)
    for copy, orig, origin, scalar, caps, mark in zip(
        forked, snap.frames, snap.origins, snap.scalars, snap.caps, snap.marks
    ):
        copy.i, copy.count = scalar[0], scalar[1]
        if scalar[2] is not None and copy.ends is not None:
            copy.ends[:] = scalar[2]
        if mark is not None:
            copy.start = mark
        if caps is None:
            copy.sinks = None  # the original grew sinks after the park
        elif copy.sinks is not None:
            _cut_sinks(copy, orig, origin, caps)
        copy.inherited = None
    return forked


def _cut_sinks[Carry](
    copy: Frame[Carry],
    orig: Frame[Carry],
    origin: Frame[Carry] | None,
    caps: list[int | None],
) -> None:
    """Each open sink slot of ``copy`` given the values it held at park time:
    the prefix of ``origin``'s chain, then the original's own values cut to the
    cap. An original built since holds that prefix in front of its own values
    (:meth:`~lexic.parsing.pda.runtime.build.Frame.adopt_inherited`)."""
    sinks = copy.sinks
    if sinks is None:
        return
    adopted = origin is not None and orig.inherited is None
    own_sinks = orig.sinks or ()
    for at, slot in enumerate(sinks):
        cap = caps[at] if at < len(caps) else None
        if cap is None:
            sinks[at] = None  # the slot was unopened at park time
            continue
        if slot is None:
            continue
        prefix = origin.inherited_prefix(at) if origin is not None else []
        own = own_sinks[at] if at < len(own_sinks) else None
        start = len(prefix) if adopted else 0
        slot[:0] = [*prefix, *own[start : start + cap]] if own else prefix


def before_take[Carry](
    snap: Snapshot[Carry], depth: int, transparent: bool, i: int
) -> Snapshot[Carry]:
    """``snap`` as the stack stood before item ``i`` of the frame at ``depth``
    appended its take: a transparent frame's out is one shorter, a capturing
    frame's cap on the item one lower."""
    if transparent:
        if snap.outs[depth] > 0:
            snap.outs[depth] -= 1
        return snap
    caps = snap.caps[depth]
    cap = caps[i] if caps is not None else None
    if caps is not None and cap:
        caps[i] = cap - 1
    return snap


def signature[Carry](
    frames: list[Frame[Carry]], scalars: tuple[Scalar, ...], upto: int
) -> Signature:
    """:func:`~lexic.parsing.pda.runtime.admission.control_signature` without
    its position, over the first ``upto`` of the park's frames and saved scalars."""
    return (
        upto,
        tuple(
            (
                id(f.arm),
                i,
                count_key(f.arm, i, count, f.clone),
                id(f.clone),
                -1 if ends is None else ends[0],
            )
            for f, (i, count, ends) in zip(frames[:upto], scalars[:upto])
        ),
    )


def park_key[Carry](park: Park[Carry]) -> ParkKey:
    """The park's dead key, read off the snapshot when the park is taken or
    exhausted: where it stood, the control state, the sub-runs in flight, the
    audits in flight as their settle reads them (:func:`audit_state`) and
    whether it was made inside a side."""
    memo = park.memo
    if memo.key is None:
        snap = park.snap
        memo.key = (
            park.pos,
            signature(snap.frames, snap.scalars, len(snap.frames)),
            snap.tags,
            audit_state(snap.audits),
            memo.side is not None,
        )
    return memo.key


def audit_state(audits: Sequence[Audit]) -> AuditState:
    """Each audit in flight as its settle reads it — the depth its sub-run
    roots at, the entry, the attempt position, where the winner ends and how
    many rivals it has met — the audit part of a boundary's meeting key
    (:func:`~lexic.parsing.pda.runtime.kernel.verdicts.readings.meeting`),
    with no value and no id in it."""
    return tuple(
        (depth, idx, pos, won[0], len(rivals or ()))
        for depth, _clone, idx, pos, won, rivals in audits
    )


def drained_prefix[Carry](park: Park[Carry]) -> DrainedPrefix:
    """Everything of the drained state but the cut: the control state the
    resumed drive provably passes right after the owner commits — the owner
    stepped (its item passed, or its loop one iteration longer), then every
    frame out of items popped. A parent's scalars stand as saved, since the
    kernel advances them at the push, so a popped-to parent out of items pops
    too; a marked sub-run root stops the walk, its completion being its
    attempt's to settle. Read off the saved scalars; nothing is run."""
    snap = park.snap
    frames, marks = snap.frames, snap.marks
    scalars = list(snap.scalars)
    depth = park.depth
    i, count, ends = scalars[depth]
    scalars[depth] = (i, count + 1, ends) if park.iteration else (i + 1, count, ends)
    d = depth
    while d > 0 and scalars[d][0] >= frames[d].arm.n and marks[d] is None:
        d -= 1
    return (
        signature(frames, tuple(scalars), d + 1),
        marks[: d + 1],
        snap.tags,
        tuple(id(a) for a in snap.audits),
    )


def standing[Carry](
    stack: list[Frame[Carry]], floors: list[Floor] | None, audits: list[Audit]
) -> DrainedPrefix:
    """The drained state a live ``stack`` stands in, but its position: what
    :func:`drained_prefix` predicts of a park."""
    scalars = tuple(
        (f.i, f.count, None if f.ends is None else tuple(f.ends)) for f in stack
    )
    marks, tags = inflight(stack, floors)
    ids = tuple(id(audit) for audit in audits)
    return signature(stack, scalars, len(stack)), marks, tags, ids


class Life(IrLeaf[IrSelf, IrSelf]):
    """Whether a drained state can still be reached.

    :ivar alive: The parks alive that were made under it.
    :ivar died: Whether a resume standing in it died.
    """

    __slots__ = ("alive", "died")

    def __init__(self) -> None:
        """Start with no park made under it, and no death."""
        self.alive = 0
        self.died = False


class Drained(IrLeaf[IrSelf, IrSelf]):
    """The drained-state memo and the audit memo.

    :ivar dead: Drained states proven dead.
    :ivar live: Drained state → its :class:`Life`.
    :ivar ctx: The drained states of the resumes in flight, innermost last.
    :ivar sites: The states the current resume recorded at its settles.
    :ivar pins: The audit records every recorded key names by id, held for the
        memo's life so no id a key carries is freed for reuse.
    """

    __slots__ = ("dead", "live", "ctx", "sites", "pins")

    def __init__(self) -> None:
        """Start empty and unarmed."""
        self.dead: set[DrainedKey] = set()
        self.live: dict[DrainedKey, Life] = {}
        self.ctx: list[DrainedKey] = []
        self.sites: list[DrainedKey] = []
        self.pins: list[tuple[Audit, ...]] = []

    def arrive(self, key: DrainedKey, audits: tuple[Audit, ...]) -> bool:
        """A resumed drive standing in drained state ``key``, whose audit
        part names ``audits`` by id: dead already, or carried by the resume
        from here — the parks made from here keep it alive, its death is
        recorded, and the records it names are pinned.

        :returns: Whether the state is proven dead.
        """
        if key in self.dead:
            return True
        if key not in self.live:
            self.live[key] = Life()
            self.ctx.append(key)
            self.sites.append(key)
            self.pins.append(audits)
        return False


class Owned[Carry](IrLeaf[IrSelf, IrSelf]):
    """Which sub-run owns which park, and what the last resume replaced.

    :ivar named: Every holder some park's chain names, by id — the O(1) test
        before a chain scan; holding the list keeps its id from recycling.
    :ivar dead: The dead keys of exhausted parks (:func:`~.parks.park_key`).
    :ivar kept: The holder of the arm an attempt kept, for its park prune.
    :ivar arm_parks: While arms are ranked, each arm's holder id → its parks.
    :ivar alias: A reached floor's outcome list id → the floor's holder.
    :ivar resumed_at: ``(floor, end)`` of the last sub-scope resume: a
        replacing entry's readable end for the ledger.
    :ivar shared: Whether every item that owns a stop carries one loopback, so
        a window position inside its take is a candidate stop, untested.
    """

    __slots__ = ("named", "dead", "kept", "arm_parks", "alias", "resumed_at", "shared")

    def __init__(self, shared: bool) -> None:
        """Start with nothing owned."""
        self.named: dict[int, list[Carry]] = {}
        self.dead: set[ParkKey] = set()
        self.kept: list[Carry] | None = None
        self.arm_parks: dict[int, list[Park[Carry]]] | None = None
        self.alias: dict[int, list[Carry]] = {}
        self.resumed_at: tuple[int, int] | None = None
        self.shared = shared


class Lineages[Carry](IrLeaf[IrSelf, IrSelf]):
    """One set's lanes that no reading drives with, and who lives on for whom.

    :ivar waiting: ``(reading, parks)`` of each lane whose reading split or
        died: revived when no descendant of the reading's path survives.
    :ivar met: Who lives on for whom, oldest first, as ``(path, path)``: the
        first reading merged into the second, the two standing in one state, or
        its lane revived the second. The first lives while the second does.
    :ivar taken: Per park key and cut, the paths of the readings it revived.
    """

    __slots__ = ("waiting", "met", "taken")

    def __init__(self) -> None:
        """Start with no lane waiting, no meeting and no park taken."""
        self.waiting: list[tuple[Strand, list[Park[Carry]]]] = []
        self.met: list[tuple[tuple[int, ...], tuple[int, ...]]] = []
        self.taken: dict[tuple[ParkKey, int], set[tuple[int, ...]]] = {}

    def living(self, readings: list[Strand], end: int) -> set[tuple[int, ...]]:
        """Every path some reading of ``readings`` goes on from, itself or as
        the one another lives on as. Where they all stand on one side of the
        set's own choice, no reading of the other side lives on in them: the
        set would settle with that side's stops untried. Once they have all
        read the text, to ``end``, none of those stops is due: tried one by
        one, each would only merge into them again."""
        paths: set[tuple[int, ...]] = set()
        for reading in readings:
            paths.update(ancestry(reading.path))
        ways = {reading.path[0] for reading in readings}
        settled = len(ways) == 1 and any(reading.side[1] < end for reading in readings)
        for gone, kept in reversed(self.met):
            if kept in paths and not (settled and gone[0] != kept[0]):
                paths.update(ancestry(gone))
        return paths

    def revived(self, key: ParkKey, cut: int, readings: list[Strand]) -> None:
        """``cut`` of the state ``key`` names revived as ``readings``."""
        paths = self.taken.setdefault((key, cut), set())
        paths.update(reading.path for reading in readings)

    def came_through(self, key: ParkKey, cut: int, path: tuple[int, ...]) -> bool:
        """Whether the reading at ``path`` goes on from one ``cut`` of this
        same state revived: taken again, it would revive itself without end."""
        revived = self.taken.get((key, cut))
        return revived is not None and not revived.isdisjoint(ancestry(path))


def ancestry(path: tuple[int, ...]) -> list[tuple[int, ...]]:
    """``path`` and every path it goes on from."""
    return [path[:size] for size in range(1, len(path) + 1)]


class SetState[Carry](IrLeaf[IrSelf, IrSelf]):
    """The live set as the deferral sees it.

    :ivar reading: The reading being driven, or ``None``.
    :ivar lineages: The lanes of the readings that split or died
        (:class:`Lineages`).
    :ivar revived: The sides a park revived, by id, each held so its id stays
        its own: a value question inside one is its own, not the set's.
    :ivar in_revived: Whether the side being driven is a revived one.
    :ivar seeded: The parks already seeded into a child's lane at a split, by id.
    :ivar split_lane: The dying lane's parks a split passes to its lineage,
        for a side driven outside a step (a resume's own).
    :ivar readings: The step's readings by their sides' ids, while the step
        drives them: what a drive knows its reading by.
    """

    __slots__ = (
        "reading",
        "lineages",
        "revived",
        "in_revived",
        "seeded",
        "split_lane",
        "readings",
    )

    def __init__(self) -> None:
        """Start outside any set."""
        self.reading: Strand | None = None
        self.lineages: Lineages[Carry] = Lineages()
        self.revived: dict[int, Side] = {}
        self.in_revived = False
        self.seeded: dict[int, Park[Carry]] = {}
        self.split_lane: list[Park[Carry]] | None = None
        self.readings: dict[int, Strand] = {}


class DeferralState[Carry](IrLeaf[IrSelf, IrSelf]):
    """The deferral's whole state, one record on the kernel.

    :ivar parks: The parks in scope — the live drive's, or the lane of the
        side being driven.
    :ivar lanes: Each live-set side's id → ``(side, its parks)``.
    :ivar wins: The candidate window positions of the text, ascending, then
        one past its end.
    :ivar wi: The index into ``wins`` of the first position at or past the
        last span's start.
    :ivar drained: The drained-state and audit memos.
    :ivar owned: Park ownership, and what the last resume replaced.
    :ivar set: The live set as the deferral sees it.
    """

    __slots__ = ("parks", "lanes", "wins", "wi", "drained", "owned", "set")

    def __init__(self, positions: list[int], length: int, shared: bool = False) -> None:
        """Start with no parks, over the candidate ``positions`` of a text of
        ``length`` characters; ``shared`` as :attr:`Owned.shared`."""
        self.parks: list[Park[Carry]] = []
        self.lanes: dict[int, tuple[Side, list[Park[Carry]]]] = {}
        self.wins: list[int] = [*positions, length + 1]
        self.wi = 0
        self.drained = Drained()
        self.owned = Owned(shared)
        self.set = SetState()

    def spans_window(self, pos: int, end: int) -> bool:
        """Whether a candidate window position lies in ``(pos, end)``: the
        index of the first window past ``pos`` is kept where the cursor last
        asked, and re-found when the cursor left it."""
        wins, wi = self.wins, self.wi
        if wins[wi] <= pos or (wi and wins[wi - 1] > pos):
            wi = self.wi = bisect_right(wins, pos)
        return end > wins[wi]

    def candidate_before(self, text: str, end: int, loopback: Loopback) -> bool:
        """Whether a window position before ``end``, from the one the last
        :meth:`spans_window` found, heads ``loopback``."""
        wins, at = self.wins, self.wi
        while wins[at] < end:
            if loopback.at(text, wins[at]):
                return True
            at += 1
        return False
