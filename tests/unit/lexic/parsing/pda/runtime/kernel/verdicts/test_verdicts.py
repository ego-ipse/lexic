"""Tests for lexic.parsing.pda.runtime.kernel.verdicts.verdicts — the boundary verdict
``Attempting`` inherits.

A verdict reads the live cursor, so its seams are driven on real kernels: the
way a live set keeps as the boundary's answer, the split a boundary inside a
reading raises instead, and the rank a meeting of two readings asks, pinned
against what the gated engine answers.
"""

from __future__ import annotations

import pytest

from lexic.ir import IrRuleRef, IrSeq
from lexic.parsing.earley.kernel.forest.forest import ParseTree
from lexic.parsing.earley.kernel.forest.support.ambiguity import ParseConfig
from lexic.parsing.earley.kernel.tables.decider import LEFTMOST_LONGEST, Decider
from lexic.parsing.pda.compiler.program.flatten import FlatArm, FlatClone
from lexic.parsing.pda.compiler.program.opcodes import (
    BUILD_DISPATCH,
    GATE_ATTEMPT,
    OP_CC,
    OP_REF,
    OP_REF1,
)
from lexic.parsing.pda.core.errors import (
    AttemptBoundary,
    IslandRefusal,
    PdaFail,
    ProbeFork,
)
from lexic.parsing.pda.runtime import admission
from lexic.parsing.pda.runtime.admission import Side
from lexic.parsing.pda.runtime.build import Frame
from lexic.parsing.pda.runtime.islands import IslandEnds
from lexic.parsing.pda.runtime.kernel.kernel import (
    KERNELS,
    PdaKernel,
    kernel_for,
    pda_model,
)
from lexic.parsing.pda.runtime.kernel.verdicts import verdicts
from lexic.parsing.pda.runtime.kernel.verdicts.floors import PENDING, UNSEEN
from lexic.parsing.pda.runtime.kernel.verdicts.readings import Split
from lexic.parsing.pda.runtime.kernel.verdicts.sides import Sides
from lexic.parsing.pda.runtime.kernel.verdicts.verdicts import (
    FORKED,
    STOP_FORCED,
    TAKE,
    Verdicts,
)
from lexic.parsing.pda.runtime.matchers import REST_ADMITS, REST_DEAD
from lexic.parsing.product.tree import EMPTY_RESULT, Completed
from lexic.parsing.products import earley_model
from tests import parity_helpers
from tests.paths import GROUND_TRUTH
from tests.unit.lexic.parsing.parsing_helpers import Shortest
from tests.unit.lexic.parsing.pda.runtime.flat_support import flat_arm, flat_clone
from tests.unit.lexic.parsing.pda.runtime.kernel.verdicts.side_support import (
    NOISE_RUNS,
    SECTIONS,
    SPLIT_IN_A_CHECK,
    SPLIT_IN_A_READING,
    completed_side,
    live_kernel,
    span_tally,
)
from tests.unit.lexic.parsing.pda.runtime.pda_runtime_helpers import compiled_and_pda
from tools.fuzz_census import classify


def _raise(why: BaseException) -> None:
    """Raise from inside a lambda, so the patched call stays one expression."""
    raise why


# ── a boundary in the live drive, and one inside a reading ──────────────


@pytest.mark.parametrize(
    ("kept", "verdict"), [(0, STOP_FORCED), (1, TAKE)], ids=["stop-kept", "take-kept"]
)
def test_a_loop_boundary_answers_the_way_its_set_keeps(
    monkeypatch, kept: int, verdict: int
) -> None:
    """The set's two ways are the stop, then the take, stepped ahead first:
    the way it keeps is the verdict."""
    asked: list[tuple[int, bool]] = []

    def deciding(_self, roots, ahead_first):
        asked.append((len(roots), ahead_first))
        return kept

    monkeypatch.setattr(Verdicts, "_decide", deciding)
    fork_verdict = vars(Verdicts)["_fork_verdict"]
    assert fork_verdict(live_kernel(), flat_arm(1), 0, 0, (1, [])) == verdict
    assert asked == [(2, True)]


def test_an_island_a_reading_could_not_settle_forks_plainly(monkeypatch) -> None:
    """An island's ends escaping a set are a fork of THIS boundary: raised as a
    plain :class:`ProbeFork`, so no handler outside reads them as its own
    island's ends."""
    tree = ParseTree(IrRuleRef("isle"), IrSeq())
    two = IslandEnds("isle", 0, ((tree, 1, None), (tree, 2, None)))
    monkeypatch.setattr(Verdicts, "_decide", lambda *_a: _raise(two))
    fork_verdict = vars(Verdicts)["_fork_verdict"]
    with pytest.raises(ProbeFork) as fork:
        fork_verdict(live_kernel(), flat_arm(1), 0, 0, (1, []))
    assert not isinstance(fork.value, IslandEnds) and fork.value.__cause__ is two


def _admitting(text: str) -> FlatArm:
    """A one-item arm whose loop admits ``text``'s first character."""
    return flat_arm(1, gate_data=((None, (frozenset(text[:1]), False)),))


@pytest.mark.parametrize(
    ("rest", "dead", "split"),
    [(REST_ADMITS, False, True), (REST_ADMITS, True, False), (REST_DEAD, False, False)],
    ids=["both-viable", "stop-refuted", "stop-dead-by-class"],
)
def test_a_boundary_inside_a_reading_splits_rather_than_guessing(
    monkeypatch, rest: int, dead: bool, split: bool
) -> None:
    """Inside a reading a both-viable boundary decides nothing: the reading
    splits into its two ways, built where it stands, the stop first. Where
    stopping is dead — by class, or refuted against the text — taking is
    forced, and no split is needed."""
    kern = live_kernel()
    monkeypatch.setattr(admission.KernelCaches, "probing", 1)
    monkeypatch.setattr(Verdicts, "_beyond_class", lambda *_a: rest)
    monkeypatch.setattr(verdicts, "stop_side_dead", lambda *_a: dead)
    built: list[tuple[int, int] | None] = []

    def side(_self, _arm, _i, pos, taken):
        built.append(None if taken is None else (pos, taken[0]))
        return completed_side(pos if taken is None else taken[0], [])

    monkeypatch.setattr(Sides, "_side", side)
    choice = vars(Verdicts)["_attempt_choice"]
    if not split:
        assert choice(kern, _admitting(kern.text), 0, 0, (1, [])) is True
        assert not built
        return
    with pytest.raises(Split) as raised:
        choice(kern, _admitting(kern.text), 0, 0, (1, []))
    assert built == [None, (0, 1)]
    assert [child[1] for child in raised.value.children] == [0, 1]
    assert raised.value.pos == 0


def test_a_pick_its_set_cannot_decide_is_left_to_the_caller(monkeypatch) -> None:
    """Several ways one item can end, as a set: the one it keeps, and
    ``None`` where it forks — the caller hands the item to whoever answers."""
    picks: list[tuple[int, list[str]]] = [(1, ["a"]), (2, ["b"])]
    kept_pick = vars(Verdicts)["_kept_pick"]
    kern = live_kernel()

    def side_of(end: int, values: list[str]) -> Side:
        """A pick's way, as a completed side."""
        return completed_side(end, values)

    monkeypatch.setattr(Verdicts, "_decide", lambda *_a: 1)
    assert kept_pick(kern, picks, side_of) == (2, ["b"])
    monkeypatch.setattr(Verdicts, "_decide", lambda *_a: _raise(ProbeFork("tie", 0)))
    assert kept_pick(kern, picks, side_of) is None


_LOOP = flat_clone(attempt=None)
"""The clone a loop item's payload names and the frame above stands in."""


def _dispatching(*targets: FlatClone) -> FlatClone:
    """A dispatch clone selecting ``targets``."""
    return flat_clone(
        BUILD_DISPATCH,
        attempt=None,
        wide_selectors=None,
        default=None,
        selectors=tuple((frozenset("x"), False, target) for target in targets),
    )


def _attempting(*subs: FlatClone) -> FlatClone:
    """An attempt clone running ``subs`` as its entries."""
    return flat_clone(
        attempt=((), tuple((None, False, None, None, sub) for sub in subs))
    )


@pytest.mark.parametrize(
    ("first", "named"),
    [
        (flat_clone(attempt=None), [1]),
        (_dispatching(flat_clone(attempt=None)), [1]),
        (_dispatching(_LOOP), [0, 1]),
        (_dispatching(_dispatching(_LOOP)), [0, 1]),
        (_attempting(flat_clone(attempt=None)), [1]),
        (_attempting(_LOOP), [0, 1]),
        (_LOOP, [0, 1]),
    ],
    ids=[
        "plain",
        "dispatching-elsewhere",
        "dispatching-onto-it",
        "dispatching-onto-it-twice-removed",
        "attempting-elsewhere",
        "attempting-into-it",
        "same-clone",
    ],
)
def test_the_item_that_pushed_the_frame_above_is_named_only_where_certain(
    first, named: list[int]
) -> None:
    """A frame past an exactly-once item with a loop next lists both. The
    frame above stands in the loop's clone, so the loop pushed it — unless
    the other item could also land there: a dispatch that chases to it, an
    attempt whose entry is it, or the same clone named twice. Then both stay.
    An item that can only land elsewhere names the loop."""
    kern = live_kernel()
    below = Frame(flat_arm(2, payloads=(first, _LOOP)), [], flat_clone(), 0)
    kern.stack = [below, Frame(flat_arm(1), [], _LOOP, 0)]
    pushed_by = vars(Verdicts)["_pushed_by"]
    assert pushed_by(kern, 0, [0, 1]) == named


def _boundary(
    parent: Frame | None = None, count: int = 1, decide: Decider = LEFTMOST_LONGEST
) -> PdaKernel:
    """A kernel standing at a boundary at 2 whose loop has taken ``count``,
    under ``parent`` — by default a frame descending into an exactly-once
    reference — and parsing under ``decide``."""
    compiled, pda = compiled_and_pda(GROUND_TRUTH / "json.gbnf")
    kern = PdaKernel(
        pda, "x" * 10, compiled.executor, config=ParseConfig(decide=decide)
    )
    if parent is None:
        parent = Frame(flat_arm(1, kinds=(OP_REF1,)), [], flat_clone(), 0)
        parent.i = 1
    top = Frame(flat_arm(1), [], flat_clone(), 0)
    top.count = count
    kern.stack, kern.pos = [parent, top], 2
    return kern


def _ranked(
    kern: PdaKernel,
    stop: list[int],
    take: list[int],
    loops: tuple[int | None, int | None] = (None, None),
) -> int:
    """``_rank`` at ``kern``'s boundary on two completed sides with these
    ledgers (:func:`_sides`)."""
    return vars(Verdicts)["_rank"](kern, *_sides(kern, stop, take, loops))


def _sides(
    kern: PdaKernel,
    stop: list[int],
    take: list[int],
    loops: tuple[int | None, int | None] = (None, None),
    drained: tuple[FlatArm, FlatArm] | None = None,
) -> tuple[Side, Side]:
    """Two completed sides at ``kern``'s boundary with these ledgers, the
    boundary's loop ending at 2 on the stop side and at 5 on the take side.
    ``loops`` closes the parent's loop on each side at that end (``None``:
    still open). Each side's last copy is of one boundary frame — one clone
    and one arm — as a fork copies it; ``drained`` gives each side an arm
    of its own instead, the two frames a resumed stop and a take drain."""
    arm = kern.stack[0].arm
    boundary = flat_clone()
    arms = drained if drained is not None else (flat_arm(1), flat_arm(1))
    if drained is None:
        arms = (arms[0], arms[0])
    pairs = []
    for ledger, loop_end, closed, last in zip((stop, take), (2, 5), loops, arms):
        mine = Frame(arm, [], flat_clone(), 0)
        mine.ends = [-1] * (arm.n + 1)
        if closed is not None:
            mine.i, mine.ends[1] = 1, closed
        copy = Frame(last, [], boundary, 0)
        copy.ends = [-1, loop_end]
        pairs.append(([], 10, None, [], [], ledger, [mine, copy], ()))
    return pairs[0], pairs[1]


@pytest.mark.parametrize(
    ("stop", "take", "decide", "verdict"),
    [
        ([10, 3], [10, 5], LEFTMOST_LONGEST, TAKE),
        ([10, 6], [10, 5], LEFTMOST_LONGEST, STOP_FORCED),
        ([10, 3], [10, 5], Shortest(frozenset()), STOP_FORCED),
    ],
    ids=["longer-take", "longer-stop", "shortest"],
)
def test_the_first_frame_completing_apart_is_ranked_at_its_parents_step(
    stop: list[int], take: list[int], decide: Decider, verdict: int
) -> None:
    """The root completes alike; the boundary's frame does not, so its
    parent's step into it is the first that differs, and the decider's slot
    for that end decides."""
    assert _ranked(_boundary(decide=decide), stop, take) == verdict


@pytest.mark.parametrize(
    ("decide", "verdict"),
    [(LEFTMOST_LONGEST, TAKE), (Shortest(frozenset()), STOP_FORCED)],
    ids=["leftmost-longest", "shortest"],
)
def test_frames_completing_alike_leave_the_boundarys_loop_end(
    decide: Decider, verdict: int
) -> None:
    """Every copied frame completes at one place on both sides, so the first
    differing step is the boundary's own loop: it ends at the boundary when
    stopped, later when taken — the loop is one step, as Earley reads it."""
    assert _ranked(_boundary(decide=decide), [10, 7], [10, 7]) == verdict


@pytest.mark.parametrize("decide", [LEFTMOST_LONGEST, Shortest(frozenset())])
def test_frames_drained_apart_are_ranked_by_the_forks_own_step(
    decide: Decider,
) -> None:
    """The sides completed through different frames last — a resumed stop's
    and the take's — so the boundary frame's ends are not one vector: the
    loop ends that ranked one frame alike are not read, and with no step of
    the fork's own recorded the verdict forks."""
    kern = _boundary(decide=decide)
    drained = (flat_arm(1), flat_arm(1))
    stop, take = _sides(kern, [10, 7], [10, 7], drained=drained)
    assert vars(Verdicts)["_rank"](kern, stop, take) == FORKED


@pytest.mark.parametrize(
    ("decide", "verdict"),
    [(LEFTMOST_LONGEST, STOP_FORCED), (Shortest(frozenset()), TAKE)],
    ids=["leftmost-longest", "shortest"],
)
def test_frames_drained_apart_rank_by_the_forks_step_where_one_is_recorded(
    decide: Decider, verdict: int
) -> None:
    """Drained apart, with the fork's own step recorded on both sides — an
    exactly-once item ending at 6 when stopped and at 3 when taken — the rank
    is that step's, though the boundary loop's ends (2 against 5) would rank
    the other way."""
    kern = _boundary(decide=decide)
    kern.stack[-1].arm = flat_arm(1, kinds=(OP_REF1,), his=(1,))
    stop, take = _sides(kern, [10, 7], [10, 7], drained=(flat_arm(1), flat_arm(1)))
    stop, take = stop[:7] + ((0, 6),), take[:7] + ((0, 3),)
    assert vars(Verdicts)["_rank"](kern, stop, take) == verdict


def _in_a_loop() -> Frame:
    """A parent frame descending into an unbounded loop it has counted."""
    frame: Frame[str] = Frame(
        flat_arm(1, kinds=(OP_REF,), los=(0,), his=(-1,), gate_kinds=(0,)),
        [],
        flat_clone(),
        0,
    )
    frame.count = 1
    return frame


@pytest.mark.parametrize(
    ("stop", "take", "parent", "count"),
    [
        ([10, -2], [10, -2], None, 1),
        ([10, 2], [10, 5], _in_a_loop(), 0),
    ],
    ids=["settled-elsewhere", "zero-width-iteration"],
)
def test_a_step_the_ledger_cannot_read_forks(
    stop: list[int], take: list[int], parent: Frame | None, count: int
) -> None:
    """A sub-run its caller settled on something else, and an iteration the
    loop's carving may drop — the stop side's, at a boundary whose loop had
    taken nothing, in a loop that ends alike on both sides — both fork."""
    assert _ranked(_boundary(parent, count), stop, take) == FORKED


@pytest.mark.parametrize(
    ("empty", "verdict"), [(None, TAKE), (flat_arm(0), FORKED)], ids=["never", "may-be"]
)
def test_an_iteration_past_a_reference_is_read_by_whether_that_can_be_empty(
    empty: FlatArm | None, verdict: int
) -> None:
    """The iteration's frame passed a mandatory reference. A clone with no
    default never matches nothing, so the iteration has read text and its step
    ranks; one with a default may, and the step forks."""
    kern = _boundary(_in_a_loop(), 0)
    top = kern.stack[-1]
    passed = flat_clone(default=empty)
    top.arm = flat_arm(
        2, kinds=(OP_REF1, OP_REF1), los=(1, 1), payloads=(passed, passed)
    )
    top.i = 2  # in its second item, the first one passed
    assert _ranked(kern, [10, 2], [10, 5]) == verdict


@pytest.mark.parametrize(
    ("decide", "at", "verdict"),
    [
        (LEFTMOST_LONGEST, 4, TAKE),
        (Shortest(frozenset()), 4, FORKED),
        (LEFTMOST_LONGEST, 3, FORKED),
    ],
    ids=["longest", "shortest-iterations-fork", "may-end-alike"],
)
def test_a_child_still_open_at_a_convergence_ranks_by_where_it_can_end(
    decide: Decider, at: int, verdict: int
) -> None:
    """The stop side's iteration completed at 3; the take side's is still
    open at the convergence, so it ends at the convergence or later. Where
    every such end ranks the same way against 3 the rank answers; where one
    of them is 3 itself, it cannot. They are iterations of a loop, which only
    leftmost-longest's order is known to rank as Earley does."""
    kern = _boundary(_in_a_loop(), decide=decide)
    kern.text = "x" * 6
    stop, take = _sides(kern, [10, 3], [10, PENDING])
    assert vars(Verdicts)["_rank"](kern, stop[:1] + (at,) + stop[2:], take) == verdict


@pytest.mark.parametrize(
    ("loops", "verdict"),
    [
        ((8, 6), STOP_FORCED),
        ((6, 8), TAKE),
        ((None, None), FORKED),
        ((8, None), FORKED),
    ],
    ids=["stop-ends-later", "take-ends-later", "loop-open", "closed-on-one-side"],
)
def test_a_child_the_ledger_cannot_read_is_ranked_by_its_parents_loop_end(
    loops, verdict: int
) -> None:
    """The take side's iteration was a sub-run its loop closed instead of
    committing, so where that child completed is unreadable. The parent's
    loop still recorded where it ended on both sides — the parent's own step
    — and that ranks; with no end recorded on both sides, nothing does."""
    kern = _boundary(_in_a_loop())
    assert _ranked(kern, [10, 4], [10, UNSEEN], loops) == verdict


@pytest.mark.parametrize(
    ("stop", "take", "decide", "verdict"),
    [
        ([10, 2], [10, 5], LEFTMOST_LONGEST, TAKE),
        ([10, 7], [10, 7], LEFTMOST_LONGEST, TAKE),
        ([10, 2], [10, 5], Shortest(frozenset()), STOP_FORCED),
        ([10, 7], [10, 7], Shortest(frozenset()), STOP_FORCED),
    ],
    ids=["step-longest", "loop-longest", "step-shortest", "loop-shortest"],
)
def test_a_zero_width_step_of_a_node_is_ranked_raw(
    stop: list[int], take: list[int], decide: Decider, verdict: int
) -> None:
    """The boundary's loop had taken nothing, so the stop side's step — the
    child's end, or the loop's own — ends where the one before it did. Earley
    compares a node's boundaries raw, that step included, so the rank answers:
    the decider's slot for the first end that differs."""
    assert _ranked(_boundary(count=0, decide=decide), stop, take) == verdict


@pytest.mark.parametrize(
    ("loops", "verdict"),
    [((None, None), TAKE), ((8, 6), STOP_FORCED), ((8, None), FORKED)],
    ids=["loop-open", "loop-ends-apart", "closed-on-one-side"],
)
def test_a_frame_suspended_in_a_loop_ranks_its_loop_end_first(
    loops, verdict: int
) -> None:
    """The parent's step into a loop is where the LOOP ends: two loop ends
    that differ decide it; a loop still open on both sides ends alike, so its
    iterations decide, the forked one's end first; a loop closed on one side
    only cannot be read, and forks."""
    assert _ranked(_boundary(_in_a_loop()), [10, 3], [10, 5], loops) == verdict


TAIL_CARVING = (
    'root ::= w "b"?\nw ::= x? tail?\nx ::= item+\nitem ::= "a"\ntail ::= "a" "b"\n'
)
"""``aab`` completes two ways: ``x`` takes both ``a`` and ``"b"?`` the ``b``, or
``x`` takes one and ``tail`` the rest — which the decider keeps."""


def test_a_completed_carving_the_decider_does_not_keep_is_not_committed() -> None:
    """Both sides of a boundary complete ``aab``. Read at convergence as two
    empty snapshots, they agree, and the predictive parse commits the take: a
    model the gated engine, keeping the decider's carving, does not build."""
    predictive, gated = parity_helpers.answers(
        TAIL_CARVING, "verdicts-tail-carving", "aab"
    )
    assert gated == "Root(W(X((Item('a'),)), Tail('ab')), '')"
    assert predictive == gated


TWO_RUNS = "# @non-semantic n m\ndoc ::= item n? m? item\n" + NOISE_RUNS
"""Two runs of one unit side by side: where ``n`` stops and ``m`` starts is a
choice the values record."""


def test_a_completed_carving_the_decider_keeps_stays_on_the_pda() -> None:
    """Both sides complete ``x #a\\nx``, and the take is the carving the decider
    keeps (``n`` longest): the predictive parse answers, with the gated
    engine's model."""
    predictive, gated = parity_helpers.answers(TWO_RUNS, "verdicts-two-runs", "x #a\nx")
    assert predictive != parity_helpers.DECLINED
    assert predictive == gated


@pytest.mark.parametrize("text", [";aaaa!", ";aaa;!"])
def test_a_live_set_rejects_what_no_carving_derives(text: str) -> None:
    """No carving derives the text: the trailing ``!`` opens a section no
    ``end`` closes. The first boundary's readings meet an island with two
    ends, and split again inside it, before every reading dies — each death
    certain, since nothing in a set guesses — so the predictive engine
    rejects the document itself rather than declining it."""
    compiled, product = parity_helpers.built(SECTIONS, "verdicts-sections")
    with pytest.raises(PdaFail) as refusal:
        pda_model(product.pda, text, compiled.product.executor)
    assert not isinstance(refusal.value, ProbeFork), refusal.value
    assert parity_helpers.answers(SECTIONS, "verdicts-sections", text)[1] == (
        parity_helpers.REFUSED
    )


def _open_rank(
    monkeypatch: pytest.MonkeyPatch,
    decide: Decider,
    length: int,
    ends: tuple[int, int] = (3, PENDING),
    at: int = 4,
) -> tuple[int, list[int]]:
    """``_kept_open`` at a convergence at ``at`` of two steps ``ends``, one
    still open, over a text of ``length``: its verdict, and the open step's
    end at each rank it asked."""
    kern = _boundary(decide=decide)
    kern.text = "x" * length
    real = vars(Verdicts)["_kept"]
    open_side = ends.index(PENDING)
    asked: list[int] = []

    def counted(self: PdaKernel, stop: tuple[int, ...], take: tuple[int, ...]) -> int:
        asked.append((stop, take)[open_side][0])
        return real(self, stop, take)

    monkeypatch.setattr(Verdicts, "_kept", counted)
    return vars(Verdicts)["_kept_open"](kern, ends, at), asked


def test_an_open_step_under_leftmost_longest_is_ranked_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every end from the convergence on is past the closed step, and
    leftmost-longest's slot is the end itself, so the first end answers for
    all of them: one rank, whatever the text's length."""
    assert _open_rank(monkeypatch, LEFTMOST_LONGEST, 10_000) == (TAKE, [4])


def test_an_open_step_under_another_decider_is_ranked_end_by_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Another decider's order is asked at every end the step can reach; the
    shortest keeps the closed step against each of them."""
    verdict, asked = _open_rank(monkeypatch, Shortest(frozenset()), 20)
    assert verdict == STOP_FORCED
    assert sorted(asked) == list(range(4, 21))


def test_an_open_step_with_many_ends_is_still_answered_on_the_pda(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """However many ends the step can reach, another decider's order is asked
    at each of them and answered here: which carving to keep is the decider's
    question, settled on the predictive engine, never sent to Earley."""
    verdict, asked = _open_rank(monkeypatch, Shortest(frozenset()), 500)
    assert verdict == STOP_FORCED
    assert sorted(asked) == list(range(4, 501))


def test_an_open_stop_step_under_leftmost_longest_is_ranked_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The stop side's step still open, the take side's closed at 3: the open
    one ends at the convergence or later, past 3, so leftmost-longest keeps
    the stop side, asking once."""
    assert _open_rank(monkeypatch, LEFTMOST_LONGEST, 10_000, (PENDING, 3)) == (
        STOP_FORCED,
        [4],
    )


@pytest.mark.parametrize("open_side", [0, 1])
@pytest.mark.parametrize(("closed", "at", "length"), [(0, 1, 1), (2, 3, 9), (3, 7, 12)])
def test_leftmost_longests_one_rank_answers_as_every_end_would(
    monkeypatch: pytest.MonkeyPatch, open_side: int, closed: int, at: int, length: int
) -> None:
    """The single rank at the convergence gives what ranking every reachable
    end gives — leftmost-longest's slot is the end, so they all rank alike."""
    ends = (PENDING, closed) if open_side == 0 else (closed, PENDING)
    kept = vars(Verdicts)["_kept"]
    kern = _boundary()
    every = {
        kept(kern, *((end if end != PENDING else reach,) for end in ends))
        for reach in range(at, length + 1)
    }
    one, asked = _open_rank(monkeypatch, LEFTMOST_LONGEST, length, ends, at)
    assert asked == [at]
    assert every == {one}


# ── a both-viable terminal boundary ────────────────────────────────────


def test_a_terminal_boundary_outside_a_reading_still_raises() -> None:
    """With no reading and no span check to split, the boundary is the
    gated engine's question: the very boundary found is raised."""
    kern = live_kernel()
    both = AttemptBoundary("both viable", 3)
    with pytest.raises(AttemptBoundary) as raised:
        vars(Verdicts)["_span_both"](kern, flat_arm(1), 0, 0, both)
    assert raised.value is both


@pytest.mark.parametrize("text", ["aa", "aba", "abb"])
def test_a_terminal_boundary_in_a_reading_splits_on_the_plain_kernel(
    text: str, monkeypatch
) -> None:
    """B-0-59 defers nothing: the plain kernel splits the reading at the
    boundary, one side per live end, and the relation is Earley's refusal
    beside the predictive decline — no model either engine would not build."""
    compiled, product = parity_helpers.built(SPLIT_IN_A_READING, "split-reading")
    assert product.pda.program.deferral is None
    assert kernel_for(product.pda, text, KERNELS) is PdaKernel
    tally, answer = span_tally(
        PdaKernel, product.pda, compiled.product.executor, text, monkeypatch
    )
    assert tally["split", False]
    assert isinstance(answer, PdaFail)
    assert classify(compiled, product, text).kind == "DECLINED_REFUSED"


@pytest.mark.parametrize("text", [";ab", ";aba", ";ab;ab", ";abaa"])
def test_a_terminal_boundary_splits_in_a_reading_and_in_a_span_check(
    text: str, monkeypatch
) -> None:
    """B-2-66 on the kernel its texts pick: the boundary splits inside a
    reading and inside a span check, and the model is Earley's."""
    compiled, product = parity_helpers.built(SPLIT_IN_A_CHECK, "split-check")
    kernel = kernel_for(product.pda, text, KERNELS)
    tally, answer = span_tally(
        kernel, product.pda, compiled.product.executor, text, monkeypatch
    )
    assert tally["split", False] and tally["split", True]
    assert answer == earley_model(
        product.instance_grammar, text, compiled.product, product.tables
    )
    assert classify(compiled, product, text).kind == "EQUAL"


class _Splitting(PdaKernel):
    """A kernel driving a reading, inside a span check or not, whose sides are
    noted rather than built."""

    __slots__ = ("stops",)

    def __init__(self, checking: bool) -> None:
        """A kernel over json.gbnf on ``abbab;``, standing in one reading."""
        compiled, pda = compiled_and_pda(GROUND_TRUTH / "json.gbnf")
        super().__init__(pda, "abbab;", compiled.executor)
        self._caches.side = ([], 0, None, [], [], [PENDING], [], ())
        self._caches.probing = 1
        self._caches.scope.cut = checking
        self.stops: list[int] = []

    def split_at(self, arm: FlatArm, both: AttemptBoundary) -> int:
        """The boundary ``both`` of item 0 begun at 0."""
        return self._span_both(arm, 0, 0, both)

    def _stop_dead(self, arm: FlatArm, i: int, pos: int) -> bool:
        """Every stop lives."""
        del arm, i, pos
        return False

    def _side(self, arm, i, pos, taken):
        """Note where the side stops."""
        del arm, i, taken
        self.stops.append(pos)
        return ([], pos, None, [], [], [], [], ())


@pytest.mark.parametrize("checking", [False, True], ids=["reading", "span-check"])
def test_a_terminal_boundary_splits_into_every_end_it_can_take(checking: bool) -> None:
    """``[ab]*`` from 0 over ``abbab;`` splits at 1 into four sides: a stop
    before each ``b`` and the greedy end, inside a span check too."""
    arm = flat_arm(
        1,
        kinds=(OP_CC,),
        payloads=("ab",),
        los=(0,),
        his=(-1,),
        gate_kinds=(GATE_ATTEMPT,),
        gate_data=(((frozenset("ab"), False), (frozenset("b"), False)),),
    )
    kern = _Splitting(checking)
    with pytest.raises(Split):
        kern.split_at(arm, AttemptBoundary("both viable", 1))
    assert kern.stops == [1, 2, 4, 5]


# ── an island end that refuses is a reading with no value of its own ──────


def _refusing_ends() -> tuple[IslandEnds, IslandRefusal]:
    """Three ends of ``isle``: 1 and 3 decoded, 2 refused, and its refusal."""
    tree = ParseTree(IrRuleRef("isle"), IrSeq())
    refusal = IslandRefusal("isle derives 'ab' two ways")
    ends = ((tree, 1, Completed("a")), (tree, 3, Completed("abc")))
    return IslandEnds("isle", 0, ends, {2: refusal}), refusal


def _completed_way(end: int, values: list[str]) -> Side:
    """A pick's way, as a completed side."""
    return completed_side(end, values)


def test_a_refused_end_is_picked_in_end_order_with_no_value() -> None:
    """The refused end stands between the decoded ones, shortest first, as a
    way with no value, so the decider ranks it as one more reading."""
    two, _refusal = _refusing_ends()
    picks = vars(Verdicts)["_picks"](live_kernel(), two)
    assert picks == [(1, ["a"]), (2, []), (3, ["abc"])]


def test_keeping_a_refused_end_raises_its_refusal_as_the_fork(monkeypatch) -> None:
    """The decider keeps end 2: that reading is the refusing one, so the
    verdict forks from the refusal itself."""
    two, refusal = _refusing_ends()
    monkeypatch.setattr(Verdicts, "_decide", lambda *_a: 1)
    with pytest.raises(ProbeFork, match="'isle': the kept end refuses") as fork:
        vars(Verdicts)["_kept_end"](live_kernel(), two, _completed_way)
    assert not isinstance(fork.value, IslandEnds)
    assert fork.value.__cause__ is refusal


def test_keeping_a_valueless_end_beside_a_refused_one_hands_the_ends_up(
    monkeypatch,
) -> None:
    """A kept decoded end that built nothing reads like a refused one, which
    may have merged into it: the verdict cannot say which, so the island's
    ends leave whole."""
    tree = ParseTree(IrRuleRef("isle"), IrSeq())
    two = IslandEnds(
        "isle",
        0,
        ((tree, 1, EMPTY_RESULT), (tree, 3, Completed("abc"))),
        {2: IslandRefusal("isle derives 'ab' two ways")},
    )
    monkeypatch.setattr(Verdicts, "_decide", lambda *_a: 0)
    with pytest.raises(IslandEnds) as raised:
        vars(Verdicts)["_kept_end"](live_kernel(), two, _completed_way)
    assert raised.value is two


@pytest.mark.parametrize(("kept", "end"), [(0, (1, ["a"])), (2, (3, ["abc"]))])
def test_keeping_a_decoded_end_beside_a_refused_one_returns_it(
    monkeypatch, kept: int, end: tuple[int, list[str]]
) -> None:
    """A refused end the decider does not keep decides nothing: the kept
    decoded end is the answer, its value spliced."""
    two, _refusal = _refusing_ends()
    monkeypatch.setattr(Verdicts, "_decide", lambda *_a: kept)
    assert vars(Verdicts)["_kept_end"](live_kernel(), two, _completed_way) == end


def test_an_unkept_refused_end_lets_the_kept_value_splice(monkeypatch) -> None:
    """At an island reference in the live drive, the decider keeps end 3 over
    the refused end 2: its value lands in the sink and the cursor moves past
    it, the refusal never raised."""
    kern = live_kernel()
    kern.stack = [Frame(flat_arm(1), [], flat_clone(attempt=None), 0)]
    monkeypatch.setattr(
        Verdicts,
        "_extent_side",
        lambda _self, _k, end, values: _completed_way(end, values),
    )
    monkeypatch.setattr(Verdicts, "_decide", lambda *_a: 2)
    two, _refusal = _refusing_ends()
    sink: list[str] = []
    start = kern.pos
    vars(Verdicts)["_extent"](kern, two, 0, sink)
    assert sink == ["abc"]
    assert kern.pos == start + 3


def _probing_kernel(monkeypatch) -> PdaKernel:
    """A kernel inside a reading whose island sides are built by hand."""
    kern = live_kernel()
    monkeypatch.setattr(admission.KernelCaches, "probing", 1)
    monkeypatch.setattr(
        Verdicts,
        "_extent_side",
        lambda _self, _k, end, values: _completed_way(end, values),
    )
    monkeypatch.setattr(
        Verdicts,
        "_iteration_side",
        lambda _self, _boundary, end, values: _completed_way(end, values),
    )
    monkeypatch.setattr(Verdicts, "_stop_dead", lambda *_a: True)
    return kern


def _island_ends(kern: PdaKernel, two: IslandEnds, where: str) -> None:
    """Hand ``two`` to the reading at an island reference or an iteration."""
    if where == "extent":
        vars(Verdicts)["_extent"](kern, two, 0, [])
        return
    vars(Verdicts)["_iteration_ends"](kern, two, flat_arm(1), 0, 0)


@pytest.mark.parametrize("where", ["extent", "iteration"])
def test_a_refused_end_inside_a_reading_raises_the_ends_unsplit(
    monkeypatch, where: str
) -> None:
    """A child with no value could be merged or kept as a model, so a reading
    never splits over a refused end: the island's ends leave it whole."""
    kern = _probing_kernel(monkeypatch)
    two, _refusal = _refusing_ends()
    with pytest.raises(IslandEnds) as raised:
        _island_ends(kern, two, where)
    assert raised.value is two


@pytest.mark.parametrize("where", ["extent", "iteration"])
def test_decoded_ends_inside_a_reading_still_split(monkeypatch, where: str) -> None:
    """The control: the same ends with none refused split the reading, one
    child per end."""
    kern = _probing_kernel(monkeypatch)
    tree = ParseTree(IrRuleRef("isle"), IrSeq())
    two = IslandEnds(
        "isle", 0, ((tree, 1, Completed("a")), (tree, 3, Completed("abc")))
    )
    with pytest.raises(Split) as raised:
        _island_ends(kern, two, where)
    assert [child[1] for child in raised.value.children] == [1, 3]


@pytest.mark.parametrize(("where", "forks"), [("extent", True), ("iteration", False)])
def test_a_witness_forks_only_where_the_sides_are_its_ways(
    monkeypatch, where: str, forks: bool
) -> None:
    """An iteration's split has the stop before its ends, so the way chosen
    among the ends does not number its sides."""
    kern = _probing_kernel(monkeypatch)
    asked: list[tuple[int, bool]] = []

    def chosen(_self, _item: int, ways: int, may: bool = True) -> int:
        asked.append((ways, may))
        return 1

    monkeypatch.setattr(Verdicts, "_chosen", chosen)
    tree = ParseTree(IrRuleRef("isle"), IrSeq())
    ends = ((tree, 1, Completed("a")), (tree, 3, Completed("abc")))
    _island_ends(kern, IslandEnds("isle", 0, ends), where)
    assert asked == [(2, forks)]
