"""Tests for lexic.parsing.pda.runtime.kernel.deferral.parks — the state a deferred take commits.

A park holds the ORIGINAL frames and the scalars and sink lengths they had,
so a later resume copies them then and puts the saved state back. The
functions here are pure over real frames and real flat records; each test
builds a small stack, parks it, moves the live frames on, and checks what the
park still reads.
"""

from __future__ import annotations

import gc
import weakref
from typing import Any

import pytest

from lexic.parsing.pda.compiler.program.opcodes import BUILD_SEQ, OP_REF
from lexic.parsing.pda.core.charsets import CharSet
from lexic.parsing.pda.core.loopback import Loopback
from lexic.parsing.pda.runtime.admission import Audit, KernelCaches, frames_copy
from lexic.parsing.pda.runtime.build import Frame
from lexic.parsing.pda.runtime.kernel.deferral.parks import (
    DeferralState,
    Drained,
    DrainedKey,
    DrainedPrefix,
    Lineages,
    Owned,
    Park,
    ParkKey,
    ParkMemo,
    SideContext,
    audit_state,
    before_take,
    copies,
    drained_prefix,
    inflight,
    names,
    park_key,
    rolled_back,
    side_context,
    signature,
    snapshot,
)
from lexic.parsing.pda.runtime.kernel.verdicts.floors import PENDING, SPANNED
from lexic.parsing.pda.runtime.kernel.verdicts.readings import Level
from tests.unit.lexic.parsing.pda.runtime.flat_support import flat_arm, flat_clone
from tests.unit.lexic.parsing.pda.runtime.kernel.deferral.deferral_support import (
    Values,
    audit,
)

LOOPBACK = Loopback(CharSet.from_chars("\\"), ())


def _arm(n: int, his: int = -1, lo: int = 0):
    """A real arm of ``n`` descending items, each looped ``lo..his``."""
    return flat_arm(
        n,
        kinds=(OP_REF,) * n,
        los=(lo,) * n,
        his=(his,) * n,
        gate_kinds=(0,) * n,
    )


def _stack() -> tuple[list[Frame[Any]], list[Any]]:
    """A root frame two items wide, marked as a sub-run's root at 0, whose
    first item has taken two values and whose second is unopened; and above
    it a frame reporting into the root's first sink. Returns the stack and
    the root's own out list."""
    root_out: list[Any] = []
    root = Frame(_arm(2), root_out, flat_clone(BUILD_SEQ, sub_root=True), 0)
    root.start = 0
    root.i, root.count = 0, 2
    assert root.ends is not None
    root.ends[1] = 3
    first: list[Any] = ["v1", "v2"]
    root.sinks = [first, None]
    top = Frame(_arm(1), first, flat_clone(BUILD_SEQ), 3)
    top.count = 1
    return [root, top], root_out


def _slot(frame: Frame[Any], at: int) -> list[Any]:
    """``frame``'s open sink slot ``at``."""
    assert frame.sinks is not None
    slot = frame.sinks[at]
    assert slot is not None
    return slot


def _park(stack: list[Frame[Any]], depth: int = 1, iteration: bool = False) -> Park:
    """``stack`` parked as the take of item 0 at ``depth``, spanning 3..8."""
    snap, chain = snapshot(stack, None, (), None)
    return Park(snap, 3, 8, iteration, depth, 0, LOOPBACK, chain, (), ParkMemo(None))


# ── snapshot ───────────────────────────────────────────────────────────


def test_a_snapshot_holds_the_originals_and_their_state_then() -> None:
    """By reference: the frames are the live ones, and the scalars, sink
    lengths and out lengths are as they stood, whatever the frames do after."""
    stack, _out = _stack()
    snap, _chain = snapshot(stack, None, (), None)
    root, top = stack
    root.i, root.count = 1, 9
    assert root.ends is not None
    _slot(root, 0).append("v3")
    root.ends[1] = 7
    assert snap.frames[0] is root and snap.frames[1] is top
    assert snap.scalars == ((0, 2, (0, 3, 0)), (0, 1, (3, 3)))
    assert snap.caps == [[2, None], None]
    assert snap.outs == [0, 2]


def test_only_a_root_that_can_root_a_sub_run_is_read_for_its_mark() -> None:
    """The root's clone roots a sub-run and its start is read; the frame above
    roots none and is never asked; its tag names the depth and the clone."""
    stack, out = _stack()
    snap, chain = snapshot(stack, None, (), None)
    assert snap.marks == (0, None)
    assert snap.tags == ((0, id(stack[0].clone)),)
    assert len(chain) == 1 and chain[0] is out


def test_a_park_marked_clone_is_read_as_a_sub_root_is() -> None:
    """``park_root`` marks a root the deferring kernel writes a start on:
    flatten folds it into ``marks_start``, the one lane the read consults."""
    stack, _out = _stack()
    clone = stack[0].clone
    clone.sub_root, clone.park_root, clone.marks_start = False, True, True
    assert inflight(stack, None)[0] == (0, None)


def test_a_root_whose_start_was_never_written_reads_as_unmarked() -> None:
    """A clone that can root a sub-run, pushed as an ordinary frame, carries no
    start: nothing in flight there."""
    stack, _out = _stack()
    stack[1].clone.sub_root = stack[1].clone.marks_start = True
    marks, tags = inflight(stack, None)
    assert marks == (0, None)
    assert len(tags) == 1


def test_a_sides_floor_marks_a_depth_its_frame_does_not() -> None:
    """A side holds a sub-run as a floor: the floor's start marks that depth,
    a floor past the stack marks nothing, and its holder joins the chain."""
    stack, out = _stack()
    holder: list[Any] = []
    floors = [(1, 5, holder, [], None, None), (4, 6, [], [], None, None)]
    marks, tags = inflight(stack, floors)
    assert marks == (0, 5)
    assert tags == ((0, id(stack[0].clone)), (1, id(stack[1].clone)))
    _snap, chain = snapshot(stack, floors, (), None)
    assert chain[0] is out and chain[1] is stack[1].out and chain[2] is holder


def test_names_is_by_identity_never_by_value() -> None:
    """Two empty holders are equal and are not each other."""
    holder: list[Any] = []
    assert names([holder], holder)
    assert not names([[]], holder)
    assert not names([], holder)


# ── copies: a park taken ───────────────────────────────────────────────


def test_copies_put_back_the_state_the_park_was_made_in() -> None:
    """The live frames moved on after the park; the copies stand as they did
    then — item, count, ends and mark — and inherit nothing further."""
    stack, _out = _stack()
    park = _park(stack)
    root, top = stack
    root.i, root.count, top.count = 1, 9, 4
    assert root.ends is not None
    root.ends[1] = 7
    root.start = 6
    forked = copies(park, False, {})
    assert forked[0] is not root and forked[1] is not top
    assert (forked[0].i, forked[0].count, forked[0].ends) == (0, 2, [0, 3, 0])
    assert (forked[1].i, forked[1].count, forked[1].ends) == (0, 1, [3, 3])
    assert forked[0].start == 0
    assert forked[0].inherited is None and forked[1].inherited is None


def test_copies_cut_each_sink_to_its_length_then() -> None:
    """A value appended after the park is not the park's; a slot opened after
    it is unopened in the copy; the originals are not written through; and
    the frame above still reports into its parent's copied sink."""
    stack, _out = _stack()
    park = _park(stack)
    root = stack[0]
    _slot(root, 0).append("v3")
    assert root.sinks is not None
    root.sinks[1] = ["w"]
    forked = copies(park, False, {})
    assert forked[0].sinks == [["v1", "v2"], None]
    assert root.sinks == [["v1", "v2", "v3"], ["w"]]
    assert forked[0].sinks is not None
    assert forked[1].out is forked[0].sinks[0]


def test_copies_of_a_frame_that_grew_sinks_after_the_park_have_none() -> None:
    """The frame above had no sinks at the park; its copy has none either."""
    stack, _out = _stack()
    park = _park(stack)
    stack[1].sinks = [["late"]]
    assert copies(park, False, {})[1].sinks is None


def test_copies_of_a_forked_frame_carry_the_fork_chains_prefix() -> None:
    """A park made inside a fork: the copy's sink holds what the frame the fork
    came from had, then the fork's own values to the cap."""
    stack, _out = _stack()
    fork = frames_copy(stack[:1])[0]
    _slot(fork, 0).extend(["f1", "f2"])
    snap, chain = snapshot([fork], None, (), None)
    park = Park(snap, 3, 8, False, 0, 0, LOOPBACK, chain, (), ParkMemo(None))
    _slot(fork, 0).append("f3")
    copy = copies(park, False, {})[0]
    assert copy.sinks is not None
    assert copy.sinks[0] == ["v1", "v2", "f1", "f2"]


@pytest.mark.parametrize("own", [[], ["f1"]], ids=["none-of-its-own", "one"])
def test_copies_of_a_fork_built_since_hold_what_it_held_at_the_park(
    own: list[str],
) -> None:
    """The fork is built after the park: its inherited values stand in front of
    its own from then on, and the cap still counts its own. Counted from the
    new front, the park gave back fewer values than it had been made with."""
    stack, _out = _stack()
    fork = frames_copy(stack[:1])[0]
    _slot(fork, 0).extend(own)
    snap, chain = snapshot([fork], None, (), None)
    park = Park(snap, 3, 8, False, 0, 0, LOOPBACK, chain, (), ParkMemo(None))
    _slot(fork, 0).append("late")
    fork.adopt_inherited()
    assert _slot(fork, 0) == ["v1", "v2", *own, "late"]
    assert _slot(copies(park, False, {})[0], 0) == ["v1", "v2", *own]


def test_copies_fill_the_remap_with_the_copied_containers() -> None:
    """A caller holding a list off the stack finds its copy by the original's id."""
    stack, out = _stack()
    remap: dict[int, list[Any]] = {}
    forked = copies(_park(stack), True, remap)
    assert remap[id(out)] is forked[0].out
    assert forked[0].out is not out


# ── keys ───────────────────────────────────────────────────────────────


def test_a_signature_normalises_a_count_that_cannot_matter() -> None:
    """Past an unbounded loop's floor the count decides nothing, so two
    states differing only there share a signature; under a ceiling they do
    not, nor past the frames asked for."""
    frames = [Frame(_arm(1), [], flat_clone(BUILD_SEQ), 0)]
    free = signature(frames, ((0, 3, (0, 0)),), 1)
    assert free == signature(frames, ((0, 5, (0, 0)),), 1)
    assert signature(frames, ((0, 3, (0, 0)),), 0) == (0, ())
    bounded = [Frame(_arm(1, his=9), [], flat_clone(BUILD_SEQ), 0)]
    assert signature(bounded, ((0, 3, (0, 0)),), 1) != signature(
        bounded, ((0, 5, (0, 0)),), 1
    )
    assert signature(frames, ((0, 3, (2, 0)),), 1) != free  # the frame's start


def test_a_park_key_is_read_once_off_the_snapshot() -> None:
    """Where the span began, the control state, the sub-runs in flight, the
    audits in flight as values, and whether a side made it; memoised on the
    park."""
    stack, _out = _stack()
    park = _park(stack)
    key = park_key(park)
    assert key == (
        3,
        signature(park.snap.frames, park.snap.scalars, 2),
        park.snap.tags,
        (),
        False,
    )
    assert park_key(park) is key
    sided = park._replace(memo=ParkMemo(SideContext([], [], (), None, [], (), (), ())))
    assert park_key(sided)[4] is True


def test_an_audit_is_keyed_by_what_its_settle_reads_never_by_identity() -> None:
    """Depth, entry, attempt position, the winner's end and the rivals met:
    two records alike in those are one state, whatever their values or
    identity; a span check's rivals read as none; no audits read as none."""
    first, _watch = audit(depth=2, pos=5)
    second, _second_watch = audit(depth=2, pos=5)
    assert first is not second
    assert audit_state((first,)) == audit_state((second,)) == ((2, 0, 5, 7, 0),)
    assert id(first) not in audit_state((first,))[0]
    checking, _check_watch = audit(depth=2, pos=5, rivals=SPANNED)
    assert audit_state((checking,)) == ((2, 0, 5, 7, 0),)
    assert not audit_state(())


ALIKE_BUT = {
    "winner-end": ({"end": 4}, {"end": 6}),
    "rival-count": ({"rivals": None}, {"rivals": [(9, ["r"])]}),
}
"""Two in-flight audits alike in every field a settle reads but one."""


@pytest.mark.parametrize("field", sorted(ALIKE_BUT))
def test_parks_alike_but_for_one_audit_field_have_distinct_dead_keys(
    field: str,
) -> None:
    """Two parks of one stack, equal in every key element but one in-flight
    audit's winner end, or its rival count, are two keys: a dead set holding
    one does not hold the other. Parks whose audits read alike share one."""
    stack, _out = _stack()
    one, other = ALIKE_BUT[field]
    keys = [
        park_key(_park_in(stack, audit(pos=1, **lanes)[0]))
        for lanes in (one, one, other)
    ]
    assert keys[0] == keys[1]
    assert keys[0][:3] == keys[2][:3] and keys[0][4] == keys[2][4]
    assert keys[0] != keys[2]
    dead = {keys[0]}
    assert keys[1] in dead and keys[2] not in dead


def _park_in(stack: list[Frame[Any]], record: Audit) -> Park:
    """:func:`_park` of ``stack``, made inside the audit run ``record``."""
    snap = snapshot(stack, None, (record,), None)[0]
    return Park(snap, 3, 8, False, 1, 0, LOOPBACK, [], (), ParkMemo(None))


def test_the_drained_prefix_steps_an_item_owner_and_pops_finished_frames() -> None:
    """An item owner at the top, its arm then done, pops down to its parent:
    the prefix's control state is the root's alone, as it was saved."""
    stack, _out = _stack()
    park = _park(stack, depth=1)
    sig, marks, tags, audits = drained_prefix(park)
    assert sig == signature(park.snap.frames, park.snap.scalars, 1)
    assert marks == (0,)
    assert tags == park.snap.tags
    assert not audits


def test_the_drained_prefix_stops_at_a_marked_root() -> None:
    """A marked frame out of items is its attempt's to settle: the walk stops
    there, the frame stepped."""
    stack, _out = _stack()
    stack[1].clone.park_root = stack[1].clone.marks_start = True
    stack[1].start = 3
    park = _park(stack, depth=1)
    sig, marks, _tags, _audits = drained_prefix(park)
    stepped = (park.snap.scalars[0], (1, 1, (3, 3)))
    assert sig == signature(park.snap.frames, stepped, 2)
    assert marks == (0, 3)


def test_the_drained_prefix_steps_an_iteration_owner_by_its_count() -> None:
    """An attempted iteration's owner takes one iteration more, its item
    unpassed, so its frame is not finished and nothing pops."""
    stack, _out = _stack()
    park = _park(stack, depth=1, iteration=True)
    sig, marks, _tags, _audits = drained_prefix(park)
    stepped = (park.snap.scalars[0], (0, 2, (3, 3)))
    assert sig == signature(park.snap.frames, stepped, 2)
    assert marks == (0, None)


# ── the cold records ───────────────────────────────────────────────────


def test_a_memo_forked_for_a_lane_shares_what_was_read_but_not_its_stops() -> None:
    """The key and prefix are the park's; the candidates are the lane's own."""
    side = SideContext([], [], (), None, [], (1,), (), ())
    memo = ParkMemo(side)
    key: ParkKey = (3, (0, ()), (), (), True)
    prefix: DrainedPrefix = ((0, ()), (), (), ())
    memo.key, memo.prefix, memo.candidates = key, prefix, [9, 4]
    forked = memo.fork([4])
    assert (forked.key, forked.prefix, forked.side) == (key, prefix, side)
    assert forked.candidates == [4]
    assert memo.candidates == [9, 4]
    assert forked.ranked is None and memo.ranked is None


def test_a_memo_forked_into_an_arms_lane_names_the_ranked_arm() -> None:
    """An arm's lane carries the arm's holder, by identity; the park's own
    memo is untouched, so the live drive's copy still settles as it was."""
    memo = ParkMemo(None)
    holder: list[Any] = []
    forked = memo.fork([3], holder)
    assert forked.ranked is holder
    assert memo.ranked is None


def test_the_deferral_state_starts_with_no_park_over_its_windows() -> None:
    """The windows end one past the text, so a cursor never runs off them."""
    state = DeferralState([2, 8], 10)
    assert state.wins == [2, 8, 11]
    assert state.wi == 0
    assert not state.parks and not state.lanes
    assert not state.drained.dead and not state.drained.live
    assert Drained.__slots__ == ("dead", "live", "ctx", "sites", "pins")
    assert not state.drained.pins
    assert Owned.__slots__ == (
        "named",
        "dead",
        "kept",
        "arm_parks",
        "alias",
        "resumed_at",
        "shared",
    )
    assert state.owned.shared is False
    assert DeferralState([2], 10, True).owned.shared is True
    assert state.owned.kept is None and state.set.reading is None
    assert DeferralState([], 0).wins == [1]


# ── the windows a span is tested against ───────────────────────────────


@pytest.mark.parametrize(
    ("pos", "end", "inside"),
    [(1, 5, True), (2, 5, False), (1, 2, False), (5, 9, True), (8, 10, False)],
    ids=["crossing", "at-start", "at-end", "later", "past-the-last"],
)
def test_a_span_holds_a_window_strictly_inside_it(
    pos: int, end: int, inside: bool
) -> None:
    """A window at the span's start or end is no stop inside it."""
    assert DeferralState([2, 8], 10).spans_window(pos, end) is inside


def test_the_window_cursor_follows_the_span_both_ways() -> None:
    """The cursor moves forward with the spans and is re-found when a later
    span stands before it — a resumed drive re-reads an earlier stretch."""
    state = DeferralState([2, 8], 10)
    assert state.spans_window(5, 9)
    assert state.wi == 1
    assert state.spans_window(0, 3)
    assert state.wi == 0


def test_a_candidate_is_a_window_its_loopback_heads() -> None:
    """From the window the cursor found, before the span's end, one that heads
    the loopback: a backslash before ``n`` does, before ``x`` it does not."""
    loopback = Loopback(
        CharSet.from_chars("\\"),
        (((CharSet.from_chars("\\"), CharSet.from_chars("n")), False),),
    )
    text = "ab\\nde\\xyz"
    state = DeferralState([2, 6], len(text))
    assert state.spans_window(1, 9)
    assert state.candidate_before(text, 9, loopback)
    assert state.spans_window(5, 9)
    assert not state.candidate_before(text, 9, loopback)
    assert not state.candidate_before(text, 6, loopback)


# ── the drained-state memo ─────────────────────────────────────────────


def test_a_drained_state_arrived_at_is_carried_once() -> None:
    """A new state joins the resume's carried states and pins the records it
    names; arriving again carries and pins nothing more; a state proven dead
    answers dead and is neither carried nor pinned."""
    drained = Drained()
    record, _watch = audit()
    key: DrainedKey = (4, ((0, ()), (0,), (), (id(record),)))
    gone: DrainedKey = (5, key[1])
    assert drained.arrive(key, (record,)) is False
    assert list(drained.live) == [key]
    assert (drained.live[key].alive, drained.live[key].died) == (0, False)
    assert drained.ctx == [key] and drained.sites == [key]
    assert drained.pins == [(record,)] and drained.pins[0][0] is record
    assert drained.arrive(key, (record,)) is False
    assert drained.ctx == [key] and drained.sites == [key]
    assert len(drained.pins) == 1
    drained.dead.add(gone)
    assert drained.arrive(gone, ()) is True
    assert gone not in drained.live
    assert len(drained.pins) == 1


def _keyed(record: Audit) -> tuple[Any, ...]:
    """A drained-state key as the deferring kernel reads one at a settle:
    position, then control state, marks, tags and the audits by id."""
    return (4, (("control",), (0,), (), (id(record),)))


def _arrived(drained: Drained) -> tuple[tuple[Any, ...], weakref.ref[Values]]:
    """A fresh audit record arrived at under its key, the caller left holding
    only the key and a weak reference to the record's values."""
    record, watch = audit()
    key = _keyed(record)
    assert drained.arrive(key, (record,)) is False
    return key, watch


def test_a_recorded_drained_key_keeps_every_record_it_names_by_id_alive() -> None:
    """The key carries ``id(record)``: the memo holds the record itself, so
    the record outlives everything else that held it and its id is never
    handed to another object while the key stands."""
    drained = Drained()
    key, watch = _arrived(drained)
    gc.collect()
    values = watch()
    assert values is not None, "the record a live key names by id was freed"
    (pinned,) = drained.pins[-1]
    assert pinned[4][1] is values
    assert key[1][3] == (id(pinned),)


def test_a_dead_drained_state_never_matches_a_later_record_by_its_id() -> None:
    """A state proven dead with its record gone from every caller still holds
    that record, so a record made after it, alike in content, cannot take its
    id: the later state is a key of its own, and arrives live."""
    drained = Drained()
    key, _watch = _arrived(drained)
    drained.dead.add(key)  # no collection: the freed slot is what a recycle reuses
    record, _later_watch = audit()
    later = _keyed(record)
    assert later != key, "a later audit record took a dead key's id"
    assert drained.arrive(later, (record,)) is False


def test_the_drained_prefix_names_each_audit_in_flight_by_identity() -> None:
    """Two parks of one stack whose audits are alike in content but distinct
    records have distinct drained prefixes: each names its own records."""
    stack, _out = _stack()
    first, _watch = audit()
    second, _second_watch = audit()
    assert first == second and first is not second
    parks = [
        Park(
            snapshot(stack, None, (a,), None)[0],
            3,
            8,
            False,
            1,
            0,
            LOOPBACK,
            [],
            (),
            ParkMemo(None),
        )
        for a in (first, second)
    ]
    prefixes = [drained_prefix(park) for park in parks]
    assert prefixes[0][3] == (id(first),) and prefixes[1][3] == (id(second),)
    assert prefixes[0] != prefixes[1]


# ── the snapshot before a take's value ─────────────────────────────────


def test_before_take_gives_back_a_transparent_frames_last_value() -> None:
    """A transparent frame funnels the take into its out: one shorter, never
    below empty."""
    stack, _out = _stack()
    snap, _chain = snapshot(stack, None, (), None)
    assert before_take(snap, 1, True, 0).outs == [0, 1]
    assert before_take(snap, 0, True, 0).outs == [0, 1]


def test_before_take_gives_back_a_capturing_items_last_value() -> None:
    """A capturing frame holds the take in the item's sink: its cap one lower;
    an unopened slot and a frame without sinks are left as they are."""
    stack, _out = _stack()
    snap, _chain = snapshot(stack, None, (), None)
    assert before_take(snap, 0, False, 0).caps == [[1, None], None]
    assert before_take(snap, 0, False, 1).caps == [[1, None], None]
    assert before_take(snap, 1, False, 0).caps == [[1, None], None]


# ── the side a park is made inside ─────────────────────────────────────


def test_a_park_outside_a_side_carries_no_side() -> None:
    """The live drive's park is no reading's."""
    assert side_context(KernelCaches(), None) is None


def test_a_park_inside_a_side_copies_what_the_side_will_change() -> None:
    """The floors, the ledger and the rank copies are copied — the side drives
    on and changes them — and the step and root are the side's own; with no
    reading named the path is empty."""
    caches = KernelCaches()
    floors: list[Any] = [(1, 0, [], [], None, None)]
    ledger = [5, 7]
    root: list[Any] = []
    ranked = _stack()[0]
    side = ([], 3, None, root, floors, ledger, ranked, (0, 4))
    caches.side, caches.probing = side, 1
    context = side_context(caches, None)
    assert context is not None
    assert context.floors == floors and context.floors is not floors
    assert context.ledger == ledger and context.ledger is not ledger
    assert context.copies == ranked and context.copies is not ranked
    assert context.step == (0, 4) and context.root is root
    assert (context.path, context.forks, context.levels) == ((), (), ())


# ── a resumed iteration's ends ─────────────────────────────────────────


def test_a_resumed_iteration_ends_at_its_stop_on_the_ledger() -> None:
    """A take of ``3..8`` resumed at 6: its own frame, one below the owner's,
    completed at 6. The splits keep what they froze: opened again there, a
    rank took ``b;;ab`` and ``;b;ba`` for undecided."""
    stack = _stack()[0]
    levels = (Level(stack, 7, {0: (8, stack[0]), 1: (8, stack[1])}),)
    ctx = SideContext([], [PENDING, 8], (), None, stack, (1,), ((),), levels)
    got = rolled_back(ctx, _park(stack, depth=0, iteration=True), 6)
    assert got.ledger == [PENDING, 6]
    assert got.levels is levels
    assert ctx.ledger == [PENDING, 8]


def test_an_items_take_rolls_nothing_back() -> None:
    """An item's span pushed no frame of its own."""
    stack = _stack()[0]
    kept = SideContext([], [PENDING, 8], (), None, stack, (1,), ((),), ())
    assert rolled_back(kept, _park(stack, depth=0), 6) is kept


def test_a_cut_is_left_to_the_readings_it_revived_and_no_other() -> None:
    """A reading that goes on from a revival of this cut came through it; one
    beside it, another cut and another state did not."""
    lineages = Lineages()
    key = park_key(_park(_stack()[0]))
    lineages.taken[(key, 6)] = {(0, 1)}
    assert lineages.came_through(key, 6, (0, 1))
    assert lineages.came_through(key, 6, (0, 1, 1, 0))
    assert not lineages.came_through(key, 6, (0,))
    assert not lineages.came_through(key, 6, (1, 1))
    assert not lineages.came_through(key, 7, (0, 1))
    assert not Lineages().came_through(key, 6, (0, 1))
