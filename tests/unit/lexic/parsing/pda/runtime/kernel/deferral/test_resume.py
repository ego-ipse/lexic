"""Tests for lexic.parsing.pda.runtime.kernel.deferral.resume — taking parks, and the lanes.

A death takes the parks its scope owns, each at its latest candidate first; a
control state every cut of which died is not explored again; and inside the
live set each reading carries its own parks (a merge keeping the loser's is
pinned against Earley in the deferred-stops parity module). The documents are
real — small grammars and vyx packets on its @lexical seat —
and :class:`Watching` notes what was resumed, so each pin proves its path ran.
"""

from __future__ import annotations

import gc
import weakref
from collections import Counter
from typing import Any

import pytest

from lexic.parsing.pda.compiler.program.opcodes import OP_REF
from lexic.parsing.pda.core.charsets import CharSet
from lexic.parsing.pda.core.errors import PdaFail, ProbeFork
from lexic.parsing.pda.core.loopback import Loopback
from lexic.parsing.pda.runtime.admission import Floor, Side
from lexic.parsing.pda.runtime.build import Frame
from lexic.parsing.pda.runtime.kernel.decisions import FRAMES_PER_LEVEL, in_place_depth
from lexic.parsing.pda.runtime.kernel.deferral.parks import (
    Park,
    ParkMemo,
    SideContext,
    audit_state,
    drained_prefix,
    park_key,
    snapshot,
)
from lexic.parsing.pda.runtime.kernel.deferral.resume import (
    RANKED,
    RESUME_FRAMES,
    Reentered,
    ranked,
    ranked_lanes,
)
from lexic.parsing.pda.runtime.kernel.verdicts.floors import PENDING, UNSEEN
from lexic.parsing.pda.runtime.kernel.verdicts.readings import Level, Strand
from lexic.parsing.products import model_product
from tests.integration.lexic.parity.pda_parity_helpers import vyx_view
from tests.unit.lexic.parsing.pda.runtime.flat_support import flat_arm, flat_clone
from tests.unit.lexic.parsing.pda.runtime.kernel.deferral.deferral_support import (
    Dying,
    Splitting,
    Values,
    Watching,
    audit,
    built,
    cuts,
    earley,
    watched,
)

_LINE = "line ::= [a-z\\\\]+\nnum ::= [0-9]+\n"
LATEST = (
    'root ::= "<" line ("\\\\" "n" (line | num | "k" "\\\\" "n" "!"))* ">"\n' + _LINE
)
"""A later element may be the literal ``k\\n!``. On ``<a\\nk\\n!>`` the first
line's run swallows both separators and dies at ``!``; stopping at the later
one leaves ``!`` to stand alone, which nothing derives, and only the earlier
stop lets ``k\\n!`` stand as the literal."""


def _vyx(text: str, key: str):
    """``text`` parsed on vyx's @lexical seat by :class:`Watching`, with
    Earley's model beside it."""
    compiled = vyx_view("lex", f"resume-{key}")
    product = model_product(compiled.codegen_grammar, compiled.product)
    kern, got = watched(compiled, product, text)
    return kern, got, earley(compiled, product, text)


# ── one park, its stops ────────────────────────────────────────────────


def test_a_park_is_resumed_at_its_latest_stop_first() -> None:
    """The run's take holds two stops: the later one is tried first and dies,
    then the earlier one completes — Earley's carving."""
    compiled, product = built(LATEST, "latest")
    text = "<a\\nk\\n!>"
    kern, model = watched(compiled, product, text)
    first = [r for r in kern.resumes if r.pos == 1]
    assert cuts(first) == [5, 2]
    assert [r.ok for r in first] == [False, True]
    assert model == earley(compiled, product, text)


def test_a_live_stops_run_that_goes_two_ways_is_left_to_the_gated_engine() -> None:
    """No set stands to carry the two ways, so the parse declines with the
    question; the split itself is no failure a parse may end with."""
    compiled, product = built(LATEST, "live-split")
    kern = Splitting(product.pda, "<a\\nk\\n!>", compiled.product.executor)
    with pytest.raises(ProbeFork, match="the stop's own run goes two ways"):
        kern.run()


def test_every_stop_tried_lies_strictly_inside_its_take() -> None:
    """A candidate is a window position past the span's start and before its
    end: the take itself, and the empty stop, are never resumed."""
    compiled, product = built(LATEST, "inside")
    kern, _model = watched(compiled, product, "<a\\nb\\nk\\n!>")
    assert kern.resumes
    assert all(r.pos < r.cut < r.end for r in kern.resumes)


# ── dead states: polynomial, never repeated ────────────────────────────


@pytest.mark.parametrize("units", [10, 30])
def test_a_drained_state_is_explored_once(units: int) -> None:
    """An unclosed packet of ``units`` contested runs: each resume drains to a
    control state no earlier resume did — ``2n − 3`` of them, each once — and
    the packet declines with the dead states recorded."""
    body = "\\n".join(f"w{i}\\b" for i in range(units))
    kern, got, _gated = _vyx_declined(f"!I L1< {body} ")
    assert isinstance(got, PdaFail)
    seen = Counter(kern.drained_keys)
    assert len(kern.drained_keys) == 2 * units - 3
    assert max(seen.values()) == 1
    assert kern.state.drained.dead


def _vyx_declined(text: str):
    """:func:`_vyx` for a text Earley refuses: Earley's answer is not read."""
    compiled = vyx_view("lex", "resume-declined")
    product = model_product(compiled.codegen_grammar, compiled.product)
    kern, got = watched(compiled, product, text)
    return kern, got, None


def test_a_closed_packet_resumes_nothing() -> None:
    """The same runs closed: every take lives, and no stop is taken."""
    body = "\\n".join(f"w{i}\\b" for i in range(10))
    text = f"!I L1< {body} >"
    kern, got, gated = _vyx(text, "closed")
    assert kern.parks_made
    assert kern.resumes == []
    assert got == gated


# ── the live set's lanes ───────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    ["!X:A L1< x\\nD:{} >\n", "!I L3< x\\ny\\nz\\nD:{} >", "!R %a -:\\na\\nk= >"],
    ids=["budget", "three-lines", "later-line"],
)
def test_a_reading_of_the_live_set_resumes_its_own_parks(text: str) -> None:
    """A boundary forks the packet into readings; a reading whose take dies
    revives on a stop from its own lane, and the run completes on Earley's
    model."""
    kern, got, gated = _vyx(text, "lanes")
    sides = [r for r in kern.resumes if r.scope == "side"]
    assert sides and any(r.ok for r in sides)
    assert got == gated


# ── the floor a resume re-enters, and the arm a set ranks ──────────────


def _floor(depth: int, entry: tuple[Any, ...] | None) -> Floor:
    """A floor record at ``depth`` whose caller is ``entry`` (or a loop)."""
    return (depth, depth * 2, [], [], None, entry)


def test_ranked_marks_the_innermost_floors_entry_bare() -> None:
    """The arm the set ranks settles bare: the innermost floor's entry keeps
    its clone, list and index, drops its audit, and carries :data:`RANKED`;
    every floor outside it is the same record."""
    clone, out = flat_clone(), []
    outer = _floor(1, None)
    inner = _floor(3, (clone, out, 2, (5, []), None))
    found = ranked([outer, inner])
    assert found[0] is outer
    assert found[1][:5] == inner[:5]
    entry = found[1][5]
    assert entry is not None
    assert entry[0] is clone and entry[1] is out and entry[2] == 2
    assert entry[3] is None and entry[4] is RANKED


def test_ranked_leaves_a_loops_floor_as_it_is() -> None:
    """An innermost floor an iteration's loop settles has no entry to mark."""
    found = [_floor(2, None)]
    assert ranked(found) is found


def test_a_reentered_floor_names_its_floors_and_root() -> None:
    """A floor's resume hands the drive the floors to go on over and the list
    the floor's sub-run reports into."""
    floors: list[Floor] = [_floor(1, None)]
    root: list[Any] = []
    got = Reentered(floors, root)
    assert got.floors is floors and got.root is root
    assert Reentered._fields == ("floors", "root")


def test_the_deferring_kernel_drives_fewer_sub_runs_in_place() -> None:
    """A resume adds its own frames to a level, so the deferring kernel's
    in-place depth is the plain one scaled by a level's frames over a level's
    frames plus a resume's — nine sixteenths."""
    compiled, product = built(LATEST, "bound")
    kern = Watching(product.pda, "<a>", compiled.product.executor)
    assert (FRAMES_PER_LEVEL, RESUME_FRAMES) == (9, 7)
    assert kern.in_place == in_place_depth() * 9 // 16
    assert 0 < kern.in_place < in_place_depth()


def _context(ledger: list[int], copies: list[Frame[str]]) -> SideContext[str]:
    """A side context keeping ``ledger`` over rank ``copies``."""
    return SideContext([], ledger, (), None, copies, (), (), ())


def _frames(count: int) -> list[Frame[str]]:
    """``count`` distinct frames."""
    return [Frame(flat_arm(1), [], flat_clone(), 0) for _ in range(count)]


def test_a_side_of_no_reading_resumes_with_every_frame_pending() -> None:
    """Its context holds no ledger yet: every resumed frame is open."""
    forked = _frames(3)
    ledger, copies = ranked_lanes(_context([], []), forked)
    assert ledger == [PENDING] * 3
    assert list(copies) == forked


def test_a_readings_frames_past_the_parks_are_unseen() -> None:
    """A live-drive park two frames deep, revived for a reading whose split
    stands on four: the park's own frames are open, and the two past them say
    nothing a rank may read."""
    kern = _kernel()
    park, _watch = _audited_park([2], _frames(2))
    levels = (Level(_frames(4), 0, {}),)
    side: Side = ([], 0, None, [], [], [], [], ())
    kern.state.set.reading = Strand(side, (1,), ((),), levels)
    context = kern.side_context(park)
    assert context.ledger == [PENDING, PENDING, UNSEEN, UNSEEN]
    assert context.levels is levels and context.path == (1,)


def test_frames_pushed_since_the_set_fork_resume_pending() -> None:
    """The resumed stack is deeper than the ledger: the ledger is the
    context's, then PENDING for every frame pushed since, and the rank copies
    are the resumed frames themselves."""
    forked = _frames(4)
    ledger, copies = ranked_lanes(_context([5, 7], _frames(2)), forked)
    assert ledger == [5, 7, PENDING, PENDING]
    assert list(copies) == forked


def test_a_shallower_resume_keeps_the_contexts_copies_past_its_stack() -> None:
    """The resumed stack is shallower than the ledger: its frames stand in for
    the copies it holds, the context's copies for the rest, and the context's
    ledger is not written through."""
    old, forked = _frames(3), _frames(1)
    kept = [5, 7, 9]
    ledger, copies = ranked_lanes(_context(kept, old), forked)
    assert ledger == kept and ledger is not kept
    assert copies[0] is forked[0] and list(copies[1:]) == old[1:]


REVIVED = [
    "!X:A \\# x\\ny\\na/b: a\\n \\\\na/b _a >",
    "!R o:|a|b L2< - a.b\\n# x\\ny\\nn:n=o:a >",
    "!X:A L2< $t [2]{a b}:\\nT: a=_ x\\ny.b >",
]
"""vyx packets in which parks are made inside sides a park revived."""


@pytest.mark.parametrize("text", REVIVED, ids=["note", "lines", "table"])
def test_a_park_made_inside_a_revived_side_carries_that_readings_levels(
    text: str,
) -> None:
    """The set's reading is the revived one while it drives, so a park made
    there carries its levels — and a ledger as long as every level's stack,
    which a later split freezes against. The model is Earley's."""
    kern, got, gated = _vyx(text, "revived")
    made = kern.counts["revived park"]
    assert made, "no park was made inside a revived side"
    assert kern.counts["revived park, reading's levels"] == made
    assert kern.counts["revived park, ledger covers"] == made
    assert got == gated


def test_the_sides_a_park_revived_are_held_by_the_set() -> None:
    """Keyed by id and holding the side, so an id the set remembers cannot be
    recycled for another side while it does."""
    kern, _got, _gated = _vyx(REVIVED[0], "held")
    revived = kern.state.set.revived
    assert revived
    assert all(id(side) == key for key, side in revived.items())


# ── the records a dead key names by id are held ────────────────────────


def _owns(_park: Park) -> bool:
    """Every park is the scope's."""
    return True


def _audited_park(
    candidates: list[int] | None,
    frames: list[Frame[Any]] | None = None,
    rivals: list[tuple[int, list[Any]]] | None = None,
) -> tuple[Park, weakref.ref[Values]]:
    """A park of ``frames`` (one fresh frame by default) made inside one
    audit run that has met ``rivals``, its stops already read as
    ``candidates``, and a weak reference to the audit record's values."""
    record, watch = audit(rivals=rivals)
    if frames is None:
        arm = flat_arm(1, kinds=(OP_REF,), los=(0,), his=(-1,), gate_kinds=(0,))
        frames = [Frame(arm, [], flat_clone(), 0)]
    snap, chain = snapshot(frames, None, (record,), None)
    loopback = Loopback(CharSet.from_chars("\\"), ())
    memo = ParkMemo(None)
    memo.candidates = candidates
    return Park(snap, 0, 4, False, 0, 0, loopback, chain, (), memo), watch


def _kernel(kind: type[Watching] = Watching) -> Watching:
    """A deferring kernel standing at the start of a text with a stop in it."""
    compiled, product = built(LATEST, "pins")
    return kind(product.pda, "<a\\nb>", compiled.product.executor)


@pytest.mark.parametrize("dead", [False, True], ids=["no-stop-left", "dead-key"])
def test_an_exhausted_park_leaves_its_key_dead(dead: bool) -> None:
    """A park with no stop left, or one whose key a death already recorded,
    is exhausted at the take: dropped, and its key recorded dead — a key that
    reads its audits as values, so it names nothing the park held."""
    kern = _kernel()
    owned = kern.state.owned
    park, _watch = _audited_park([2] if dead else [])
    if dead:
        owned.dead.add(park_key(park))
    parks = [park]
    assert kern.next_park(parks, _owns) is None
    assert not parks
    assert park_key(park) in owned.dead
    assert park_key(park)[3] == audit_state(park.snap.audits)


def test_a_park_with_a_live_stop_is_taken_and_records_nothing_dead() -> None:
    """The park is handed to the death site as it is."""
    kern = _kernel()
    park, _watch = _audited_park([2])
    assert kern.next_park([park], _owns) is park
    assert not kern.state.owned.dead


def test_a_later_park_is_dead_only_where_its_audits_read_alike() -> None:
    """A park exhausted and dropped, its audit record with it: a later park of
    the same stack inside a record its settle reads alike is the same state,
    exhausted on the spot; one inside a record that has met a rival is a
    state of its own, and taken."""
    kern = _kernel()
    arm = flat_arm(1, kinds=(OP_REF,), los=(0,), his=(-1,), gate_kinds=(0,))
    frames = [Frame(arm, [], flat_clone(), 0)]
    first, _watch = _audited_park([], frames)
    assert kern.next_park([first], _owns) is None
    del first
    alike, _alike_watch = _audited_park([2], frames)
    assert kern.next_park([alike], _owns) is None
    other, _other_watch = _audited_park([2], frames, rivals=[(9, ["r"])])
    assert kern.next_park([other], _owns) is other


def test_a_drained_state_a_dying_resume_proves_dead_keeps_its_audits_held() -> None:
    """The drained state a park's cut leads to names the park's audit records
    by id: the first resume under it holds them, and when every cut dies with
    no park made under it the state is dead and the records outlive the park."""
    kern = _kernel(Dying)
    park, watch = _audited_park([2])
    drained = (2, drained_prefix(park))
    assert kern.resumed(park, drained) is None
    memo = kern.state.drained
    assert drained in memo.dead
    assert memo.pins == [park.snap.audits]
    assert kern.resumed(park, drained) is None
    assert len(memo.pins) == 1
    del park
    gc.collect()
    assert watch() is not None, "a dead drained state's audit record was freed"


def _proven_dead(kern: Watching, frames: list[Frame[Any]]) -> tuple[Any, ...]:
    """The drained state of a park of ``frames`` whose every cut died, the
    park and its audit record left to the kernel alone."""
    park, _watch = _audited_park([2], frames)
    drained = (2, drained_prefix(park))
    assert kern.resumed(park, drained) is None
    return drained


def test_a_later_park_never_reads_a_dead_drained_state_by_a_recycled_id() -> None:
    """Two parks of one stack, made inside two audit records alike in content:
    the first's state is proven dead and the park dropped, and the second's
    record, made right after, cannot take the first's id — its state is its
    own, and live."""
    kern = _kernel(Dying)
    arm = flat_arm(1, kinds=(OP_REF,), los=(0,), his=(-1,), gate_kinds=(0,))
    frames = [Frame(arm, [], flat_clone(), 0)]
    dead = _proven_dead(kern, frames)
    later, _watch = _audited_park(
        [2], frames
    )  # no collection: a recycle reuses the slot
    drained = (2, drained_prefix(later))
    assert drained != dead, "a later audit record took a dead drained state's id"
    assert drained not in kern.state.drained.dead
