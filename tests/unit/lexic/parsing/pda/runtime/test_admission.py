"""Tests for lexic.parsing.pda.runtime.admission — the attempt-seam leaves."""

from __future__ import annotations

import re

import pytest

from lexic.exceptions import EngineInvariantError
from lexic.ir import IrSelf, IrStr
from lexic.parsing.pda.compiler.program.opcodes import BUILD_FOLD, BUILD_SEQ
from lexic.parsing.pda.core.charsets import CharSet
from lexic.parsing.pda.runtime.admission import (
    NESTING_DEPTH,
    Ahead,
    Boundary,
    KernelCaches,
    RunScope,
    Witness,
    admits,
    admitted,
    composes,
    control_signature,
    count_key,
    forks_deep,
    frames_copy,
)
from lexic.parsing.pda.runtime.build import Frame
from tests.unit.lexic.parsing.pda.runtime.flat_support import flat_arm, flat_clone

# ── admits — the FIRST pre-filter ─────────────────────────────────────


def test_admits_none_charset_is_the_always_admitted_default():
    """A ``None`` charset is the nullable default entry — always admitted."""
    assert admits("x", None, None)
    assert admits("", None, None)


def test_admits_positive_and_negated_membership():
    """Positive sets admit members; negated sets admit non-members."""
    assert admits("a", frozenset("ab"), False)
    assert not admits("z", frozenset("ab"), False)
    assert admits("z", frozenset("ab"), True)
    assert not admits("a", frozenset("ab"), True)


def test_admits_eof_never_passes_a_negated_set():
    """The EOF sentinel is never a member of a negated set."""
    assert not admits("", frozenset("ab"), True)


# ── KernelCaches ──────────────────────────────────────────────────────


def test_kernel_caches_seed_empty_with_probe_depth_zero():
    """A fresh scratch: empty memos, probe depth zero, no side being driven."""
    caches = KernelCaches()
    assert not caches.deleg
    assert not caches.intern
    assert caches.probing == 0
    assert caches.side is None


# ── frames_copy — the aliasing-true structural copy ───────────────────


def _frame(
    out: list[IrSelf],
    ends: list[int],
    sinks: list[list[IrSelf] | None] | None,
) -> Frame[IrSelf]:
    """A frame with only the lanes :func:`frames_copy` reads filled."""
    frame: Frame[IrSelf] = Frame(flat_arm(len(ends)), out, flat_clone(), 0)
    frame.ends = ends
    frame.sinks = sinks
    return frame


def test_frames_copy_preserves_the_out_to_parent_sink_aliasing():
    """A child's ``out`` IS a parent sink list; the copies must alias too.

    The aliasing is what the identity map exists for, and it survives the
    containers forking EMPTY: one original container still maps to exactly one
    container on the far side, so a value the child funnels out is the value
    the parent's slot receives.
    """
    holder: list[IrSelf] = []
    parent_sink: list[IrSelf] = [IrStr("m")]
    parent = _frame(holder, [0], [parent_sink, None])
    child = _frame(parent_sink, [0, 0], None)
    copies = frames_copy([parent, child])
    copied_sinks = copies[0].sinks
    assert copied_sinks is not None
    assert copies[1].out is copied_sinks[0]
    assert copies[1].out is not parent_sink
    assert copies[1].out == []  # forked empty; the prefix comes back at build
    copies[1].out.append(IrStr("built"))
    assert copied_sinks[0] == [IrStr("built")], "the alias must carry the value"
    assert parent_sink == [IrStr("m")], "and never reach the original"


def test_frames_copy_mutations_never_reach_the_originals():
    """Probe writes land on the copy — the live stack is untouched."""
    holder: list[IrSelf] = []
    frame = _frame(holder, [3, 7], None)
    copies = frames_copy([frame])
    copied_ends = copies[0].ends
    assert copied_ends is not None
    copied_ends[0] = 99
    copies[0].out.append(IrStr("probe"))
    assert frame.ends == [3, 7]
    assert not holder


def test_frames_copy_forks_the_containers_empty():
    """A fork starts with its own values only — the prefix is not copied.

    Copying it moved the whole accumulated parse into every fork, which on a
    grammar-sized document was 830 million list elements moved so that 14,632
    could be read. The values are still THERE — see
    :func:`test_a_forked_frame_takes_its_inherited_values_back` — they are
    just taken at the one moment a build reads them.
    """
    model = IrStr("model")
    sink: list[IrSelf] = [model]
    frame = _frame([], [0], [sink])
    copies = frames_copy([frame])
    copied_sinks = copies[0].sinks

    assert copied_sinks is not None
    assert copied_sinks[0] is not sink
    assert copied_sinks[0] == []
    assert sink == [model], "the original is untouched"


def test_a_forked_frame_takes_its_inherited_values_back():
    """The prefix returns at build — in front of what the fork itself built.

    Order matters and is the whole point: a model the fork appended belongs
    AFTER the ones that were already there, or the rebuilt sequence is the
    right values in the wrong places.
    """
    first, second = IrStr("first"), IrStr("second")
    sink: list[IrSelf] = [first]
    frame = _frame([], [0], [sink])
    forked = frames_copy([frame])[0]
    assert forked.sinks is not None
    mine = forked.sinks[0]
    assert mine is not None
    mine.append(second)

    forked.adopt_inherited()

    assert forked.sinks[0] == [first, second]
    assert sink == [first], "taking the prefix must not write the original"
    assert forked.inherited is None, "taken once, not on every build"


def test_taking_the_inherited_values_twice_does_not_double_them():
    """The second call is a no-op — a frame is built once, but say so anyway."""
    sink: list[IrSelf] = [IrStr("first")]
    forked = frames_copy([_frame([], [0], [sink])])[0]

    forked.adopt_inherited()
    forked.adopt_inherited()

    assert forked.sinks is not None
    assert forked.sinks[0] == [IrStr("first")]


def test_two_forks_of_one_stack_cannot_see_each_other():
    """Both sides of a boundary build into their own containers.

    `_side` advances two universes in step, so a value one builds must be
    invisible to the other AND to the original — this is the isolation the
    copy is responsible for, stated for the two-sided case rather than only
    the one-sided one.
    """
    sink: list[IrSelf] = [IrStr("committed")]
    frame = _frame([], [0], [sink])

    left = frames_copy([frame])[0]
    right = frames_copy([frame])[0]
    assert left.sinks is not None and right.sinks is not None
    ours, theirs = left.sinks[0], right.sinks[0]
    assert ours is not None and theirs is not None
    ours.append(IrStr("left"))
    theirs.append(IrStr("right"))

    assert left.sinks[0] == [IrStr("left")]
    assert right.sinks[0] == [IrStr("right")]
    assert sink == [IrStr("committed")]


def test_frames_copy_isolates_a_slot_assignment():
    """A probe that OVERWRITES a sink slot must not reach the live stack.

    The frame protocol delivers a completed model into its parent's slot, so a
    probe side's write is an assignment and not an append. That failure mode is
    silent where an append's is loud — a stray assignment replaces a committed
    sibling value rather than adding a visible duplicate, and the parse still
    round-trips. This pins the isolation the copy is responsible for.
    """
    committed: list[IrSelf] = [IrStr("committed")]
    sinks: list[list[IrSelf] | None] = [committed, None]
    frame = _frame([], [0, 0], sinks)
    copies = frames_copy([frame])
    copied_sinks = copies[0].sinks
    assert copied_sinks is not None
    copied_sinks[0] = [IrStr("probe")]
    copied_sinks[1] = [IrStr("probe")]
    assert sinks[0] is committed
    assert sinks[1] is None


def test_a_fork_nested_past_the_depth_is_refused() -> None:
    """Forks nest :data:`NESTING_DEPTH` levels inside the first, and the copy
    CHECKS that rather than assuming it.

    `adopt_inherited` walks the fork chain, and a live set's reading splits
    only while it is that many forks deep (the set's own bound, raised before
    the copy). A copy one deeper is therefore never asked for, and if it ever
    were, the guard says so loudly rather than leaving a short model.

    A raise rather than an assert, because `-O` strips asserts and a short
    model is exactly what must not pass quietly. `RuntimeError` rather than
    `PdaFail`, because the engine seam CATCHES `PdaFail` and falls back to
    Earley — the breach would then hide behind a correct parse.
    """
    chain = [_frame([], [0], [[IrStr("a")]])]
    for _depth in range(NESTING_DEPTH + 1):
        chain.append(frames_copy([chain[-1]])[0])
        assert chain[-1].inherited is chain[-2], "the copy records its origin"
    with pytest.raises(EngineInvariantError, match=f"nest {NESTING_DEPTH} levels"):
        frames_copy([chain[-1]])


def test_how_many_forks_deep_a_stack_is_reads_its_root_frame() -> None:
    """The depth counts the root frame's origins: a fresh stack is none deep,
    each copy of a copy one deeper, and frames above the root say nothing."""
    chain = [_frame([], [0], [[IrStr("a")]])]
    assert forks_deep(chain) == 0 and forks_deep([]) == 0
    for depth in range(1, 4):
        chain = frames_copy(chain)
        assert forks_deep(chain) == depth
    assert forks_deep([*chain, _frame([], [0], [[IrStr("b")]])]) == 3


def test_a_fork_one_deep_takes_back_the_whole_chain() -> None:
    """A fork of a fork builds with its origin's values and its origin's
    origin's, oldest first, and neither origin is written to."""
    live = _frame([], [0], [[IrStr("a")]])
    forked = frames_copy([live])[0]
    _slot(forked).append(IrStr("b"))
    nested = frames_copy([forked])[0]
    _slot(nested).append(IrStr("c"))

    nested.adopt_inherited()

    assert _slot(nested) == [IrStr("a"), IrStr("b"), IrStr("c")]
    assert _slot(forked) == [IrStr("b")] and _slot(live) == [IrStr("a")]


def _slot(frame: Frame[IrSelf]) -> list[IrSelf]:
    """A one-item frame's sink."""
    sinks = frame.sinks
    assert sinks is not None and sinks[0] is not None
    return sinks[0]


def test_the_prefix_is_whole_because_one_origin_holds_it_all() -> None:
    """One adopt recovers everything, since each level owns only its own.

    The counterpart to the refusal above: given that forks do not nest, a
    single prepend IS the complete prefix. Adoption happens at the pop, so a
    frame that is still on the stack has never adopted and its sinks hold
    exactly what it appended itself.
    """
    original: list[IrSelf] = [IrStr("was-there")]
    frame = _frame([], [0], [original])
    forked = frames_copy([frame])[0]
    assert forked.sinks is not None
    mine = forked.sinks[0]
    assert mine is not None
    mine.append(IrStr("added-by-the-fork"))

    forked.adopt_inherited()

    assert forked.sinks[0] == [IrStr("was-there"), IrStr("added-by-the-fork")]
    assert original == [IrStr("was-there")], "and the original is untouched"


# ── FOLLOW composability ──────────────────────────────────────────────


def test_composes_is_true_at_end_of_input():
    """End of input always composes — nothing follows to contradict it."""
    follow = CharSet.from_chars("x")
    assert composes(follow, "abc", 3) is True


def test_composes_checks_the_next_character_against_follow():
    """A next character inside FOLLOW composes; one outside it does not."""
    follow = CharSet.from_chars("x")
    assert composes(follow, "axb", 1) is True
    assert composes(follow, "ayb", 1) is False


# ── wholeness ───────────────────────────────────────────────────────


def test_only_the_parse_s_own_run_over_its_whole_text_is_whole():
    """A delegate's root may end anywhere in its window, and a truncated
    text's end is not the document's: neither may refute a stop side against
    the text."""
    parse = RunScope()
    assert parse.whole()
    assert not RunScope(delegate=True).whole()
    assert KernelCaches(delegate=True).scope.delegate
    parse.cut = True
    assert not parse.whole()


def test_a_planned_answer_is_given_only_to_the_boundary_it_was_planned_for():
    """Answers are given in order, each to the boundary its key names; the
    first boundary that is not the next planned one drops the plan."""
    stack: list[Frame[IrSelf]] = []
    ahead = Ahead()
    assert ahead.answered(stack, 3, 2) == -1
    key = (*control_signature(stack, 3), 2)
    ahead.answers = [((*control_signature(stack, 5), 2), 0), (key, 1)]
    assert ahead.answered(stack, 3, 2) == 1
    assert ahead.answered(stack, 4, 2) == -1
    assert not ahead.answers


def test_early_witnesses_are_afforded_until_so_much_failed():
    """One is asked for while what failed is short of the most."""
    ahead = Ahead()
    assert ahead.affords(50)
    ahead.failed = 50
    assert not ahead.affords(50)


@pytest.mark.parametrize(
    ("text", "pos", "expected"),
    [("ab;", 0, True), ("ax;", 0, False), ("xb;", 0, False), ("zab;", 1, True)],
    ids=["all-three", "prefix-misses", "lead-misses", "at-pos"],
)
def test_an_entry_admits_by_its_lead_its_prefix_and_its_window(
    text: str, pos: int, expected: bool
) -> None:
    """An attempt entry admits where its lead characters hold the character,
    its arm's literal prefix matches, and its window matches."""
    entry = (frozenset("a"), False, re.compile("ab"), re.compile("..;"), None)
    assert admitted(entry, text, pos, text[pos : pos + 1]) is expected


def test_an_entry_with_no_tests_admits_anything_but_its_negated_lead() -> None:
    """A default entry (``None`` lead) admits; a negated lead refuses its own
    characters and the end of the text."""
    assert admitted((None, None, None, None, None), "q", 0, "q")
    assert not admitted((frozenset("q"), True, None, None, None), "q", 0, "q")
    assert not admitted((frozenset("q"), True, None, None, None), "", 0, "")


# ── the count a state is keyed by ──────────────────────────────────────


def _counted(los: tuple[int, ...], his: tuple[int, ...]):
    """A real arm of ``len(los)`` loops, each ``lo..hi`` (``-1``: unbounded)."""
    return flat_arm(len(los), los=los, his=his)


@pytest.mark.parametrize(
    ("i", "count", "expected"),
    [(0, 1, 1), (0, 2, -1), (0, 7, -1), (1, 3, 3), (2, 5, -1)],
    ids=["below-floor", "at-floor", "past-floor", "bounded", "past-the-arm"],
)
def test_a_count_is_keyed_only_where_it_still_decides(
    i: int, count: int, expected: int
) -> None:
    """Below an unbounded loop's floor the count is kept; from the floor on it
    is free; under a ceiling it is always kept; past the arm it is free."""
    arm = _counted((2, 0), (-1, 4))
    assert count_key(arm, i, count, flat_clone(BUILD_SEQ)) == expected


def test_a_capture_free_folds_last_loop_keeps_its_count() -> None:
    """The fold's depth IS its count: kept through the last loop and past it."""
    arm = _counted((0,), (-1,))
    fold = flat_clone(BUILD_FOLD, n_items=1)
    assert count_key(arm, 0, 7, fold) == 7
    assert count_key(arm, 1, 7, fold) == 7
    assert count_key(arm, 0, 7, flat_clone(BUILD_FOLD, n_items=2)) == -1


def test_a_live_frame_and_its_saved_scalars_key_alike() -> None:
    """The control signature reads a live frame through the same key a park's
    saved scalars are read through."""
    arm = _counted((1,), (-1,))
    clone = flat_clone(BUILD_SEQ)
    frame = Frame(arm, [], clone, 0)
    frame.count = 9
    (_id, _i, key, _clone, _start) = control_signature([frame], 0)[2][0]
    assert key == count_key(arm, frame.i, frame.count, clone) == -1


def _choice(pos: int, height: int, ways: int) -> Boundary:
    """A boundary at ``pos`` under ``height`` frames that can go ``ways`` ways."""
    return pos, height, (), ways


def test_a_witness_takes_the_most_until_a_way_is_forced() -> None:
    """The forced ways come first; the last way of every boundary after them."""
    witness = Witness([0], 0)
    assert [witness.choose(_choice(at, 1, 3), 1, -1) for at in (0, 4)] == [0, 2]


def test_a_witness_takes_its_last_choice_back() -> None:
    """The last one with an earlier way; the ones after it are open again."""
    witness = Witness([], 0)
    for at, ways in enumerate((2, 3, 1)):
        witness.choose(_choice(at, 1, ways), 1, -1)
    assert witness.taken_back() == [1, 1]
    assert not Witness([], 0).taken_back()


def test_a_witness_is_unbroken_until_a_choice_proves_nothing() -> None:
    """What is chosen after that one is handed on by no one."""
    witness = Witness([], 0)
    assert witness.unbroken()
    found = []
    for at, depth in enumerate((1, -1, 1)):
        witness.choose(_choice(at, 1, 2), depth, -1)
        found.append(witness.unbroken())
    assert found == [True, False, False]


def test_what_a_failed_run_chose_proves_nothing() -> None:
    """Only the choices made above its root since it began."""
    witness = Witness([], 0)
    for at, height in ((1, 3), (4, 2), (4, 3)):
        witness.choose(_choice(at, height, 2), height, -1)
    witness.missed(2, 4)
    assert [choice.depth for choice in witness.choices] == [3, 2, -1]


@pytest.mark.parametrize(
    ("inside", "depths"),
    [((4, 3), [-1, -1]), ((4, 2), [-1, -1]), ((4, 1), [1, -1]), ((3, 3), [3, -1])],
    ids=["in-its-run", "its-ends", "below", "before"],
)
def test_a_way_taken_back_proves_nothing_nor_what_was_chosen_inside_it(
    inside: tuple[int, int], depths: list[int]
) -> None:
    """One reading of the last way died; another may live, by a choice inside it
    or by an end nobody asked about. A choice made elsewhere stays."""
    witness = Witness([1, 0], 0)
    witness.choose(_choice(*inside, 2), inside[1], -1)
    witness.choose(_choice(4, 2, 2), 2, -1)
    assert [choice.depth for choice in witness.choices] == depths
