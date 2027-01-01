"""Tests for lexic.parsing.pda.runtime.kernel.verdicts.witness.endings — where an open
frame's item must end, and which way ends a frame later."""

from __future__ import annotations

import pytest

from lexic.parsing.pda.compiler.program.flatten import FlatArm, FlatClone
from lexic.parsing.pda.compiler.program.gating import KWindowSelect
from lexic.parsing.pda.compiler.program.opcodes import (
    OP_CC,
    OP_CC1,
    OP_ISLAND,
    OP_LIT,
    OP_LIT1,
    OP_REF,
)
from lexic.parsing.pda.core.scanner import SG_MATCH, Recognizer, ScanGate
from lexic.parsing.pda.runtime.admission import Boundary, Choice
from lexic.parsing.pda.runtime.build import Frame
from lexic.parsing.pda.runtime.kernel.verdicts.floors import PENDING, UNSEEN
from lexic.parsing.pda.runtime.kernel.verdicts.witness.endings import (
    Endings,
    carried,
    ends_longest,
    item_end,
)
from tests.unit.lexic.parsing.pda.runtime.flat_support import flat_arm, flat_clone

type Load = str | tuple[str, bool] | FlatClone[str]
type Item = tuple[int, Load, int, int]
"""``(op-code, payload, low, high)``."""

OPEN: Item = (OP_REF, "", 1, 1)
"""The item a frame stands in: what follows it is read, never itself."""
LOOP: Item = (OP_REF, "", 1, -1)
"""The same, repeating."""


def _arm(*items: Item) -> FlatArm:
    """An arm of ``items``."""
    kinds, payloads, los, his = zip(*items)
    return flat_arm(len(items), kinds=kinds, payloads=payloads, los=los, his=his)


def _frame(*items: Item) -> Frame[str]:
    """A frame standing in the first of ``items``."""
    clone: FlatClone[str] = flat_clone()
    return Frame(_arm(*items), [], clone, 0)


def _group(*items: Item) -> FlatClone[str]:
    """A clone of one arm, entered without a choice."""
    return flat_clone(entry=_arm(*items))


@pytest.mark.parametrize(
    ("text", "after", "fixed"),
    [
        ("ab", [], True),
        ("ab;", [(OP_LIT1, ";", 1, 1)], True),
        ("ab;", [(OP_LIT, ";", 0, 1)], False),
        ("ab", [(OP_LIT, ";", 0, 1)], True),
        ("ab;;", [(OP_CC, (";", False), 1, -1)], False),
        ("ab;;", [(OP_CC, (";", False), 2, 2)], True),
        ("ab;", [(OP_CC1, ("a", True), 1, 1)], True),
        ("ab;", [(OP_LIT1, "x", 1, 1)], False),
        ("ab;;", [(OP_LIT1, ";", 1, 1), (OP_LIT1, ";", 1, 1)], True),
        ("ab >", [(OP_REF, _group((OP_LIT1, " >", 1, 1)), 1, 1)], True),
        ("ab >", [(OP_REF, _group((OP_LIT1, " >", 1, 1)), 0, 1)], False),
        ("ab;", [(OP_REF, flat_clone(), 1, 1)], False),
        ("ab;", [(OP_ISLAND, "rule", 1, 1)], False),
    ],
    ids=[
        "last",
        "literal",
        "optional-there",
        "optional-not-there",
        "run",
        "counted-run",
        "negated-class",
        "not-the-text",
        "two-literals",
        "group",
        "optional-group",
        "rule-with-a-choice",
        "island",
    ],
)
def test_what_follows_an_item_says_whether_it_has_one_end(
    text: str, after: list[Item], fixed: bool
) -> None:
    """One place left is one end; two, none, or a rule not read back is not."""
    assert (item_end(text, [_frame(OPEN, *after)]) == 2) is fixed


def test_a_frame_further_out_leaves_one_end_only_if_its_item_repeats_no_more() -> None:
    """Another iteration of an outer item could take the text in between; the
    innermost item's own repetition is what is asked about."""
    inner = _frame(LOOP, (OP_LIT1, ";", 1, 1))
    assert item_end("ab;>", [_frame(OPEN, (OP_LIT1, ">", 1, 1)), inner]) == 2
    assert item_end("ab;>", [_frame(LOOP, (OP_LIT1, ">", 1, 1)), inner]) == -1


def test_the_frames_a_choice_ends_are_those_whose_last_item_it_is() -> None:
    """Up from the top while each frame stands in its last item, taken once."""
    last, more = _frame(OPEN), _frame(OPEN, (OP_LIT1, ";", 1, 1))
    assert carried([last, last, last], 0) == 0
    assert carried([last, more, last], 0) == 2
    assert carried([_frame(LOOP), last], 0) == 1
    assert carried([last, more], 0) == 2
    assert carried([last, _frame(LOOP)], 0) == 2


@pytest.mark.parametrize(
    ("other", "kept"),
    [([4, 2], True), ([4, 4], True), ([4, 5], False), ([4, UNSEEN], False)],
)
def test_the_first_frame_ended_apart_ranks_the_two(
    other: list[int], kept: bool
) -> None:
    """Later is kept, earlier is not, and an end nobody read says nothing."""
    stack = [_frame(OPEN, (OP_LIT, ";", 0, 1)), _frame(OPEN, (OP_LIT1, ";", 1, 1))]
    endings = Endings.read("ab;;", stack, 0, [4, 4])
    assert endings.outlast(other) is kept


def test_an_iteration_that_ends_later_does_not_rank_its_loop() -> None:
    """A loop is ranked by its whole reach, which another iteration may extend."""
    after: Item = (OP_LIT, ";", 0, -1)
    once = [_frame(OPEN, after), _frame(OPEN, after)]
    loop = [_frame(LOOP, after), _frame(OPEN, after)]
    assert Endings.read("ab;;", once, 0, [4, 3]).outlast([PENDING, 2])
    assert Endings.read("ab;;", once, 0, [4, 3]).outlast([4, 2])
    assert not Endings.read("ab;;", loop, 0, [4, 3]).outlast([4, 2])


@pytest.mark.parametrize(
    ("after", "ranks"), [("x", True), (";", False)], ids=["nothing", "the-last"]
)
def test_a_loop_the_text_lets_reach_its_frames_end_is_ranked_by_an_iteration(
    after: str, ranks: bool
) -> None:
    """Where the items after the loop can only have taken nothing, it reached as
    far as its frame, which no way ends later; where they can take the text's
    last, its own reach is not known."""
    more: Item = (OP_LIT, ";", 0, -1)
    stack = [_frame(OPEN, more), _frame(LOOP, (OP_LIT, after, 0, -1))]
    endings = Endings.read("ab;;", [*stack, _frame(OPEN, more)], 0, [4, 4, 3])
    assert endings.outlast([4, 4, 2]) is ranks


type Lane = FlatArm | Attempt | KWindowSelect | ScanGate
type Attempt = tuple[tuple[str, bool], tuple[FlatArm, ...]]


def _selecting(*arms: FlatArm | FlatClone[str], **also: Lane) -> FlatClone[str]:
    """A clone whose next character selects one of ``arms``, unless a lane in
    ``also`` has a say."""
    selectors = tuple((frozenset(str(k)), False, arm) for k, arm in enumerate(arms))
    lanes = dict.fromkeys(("default", "attempt", "wide_selectors", "struct_arm"))
    return flat_clone(selectors=selectors, **{**lanes, **also})


CHARACTER: Item = (OP_CC1, ("a", False), 1, 1)
ESCAPE = _arm((OP_LIT1, "!", 1, 1), CHARACTER)


@pytest.mark.parametrize(
    ("item", "longest"),
    [
        ((OP_REF, _selecting(_arm(OPEN)), 1, 1), True),
        ((OP_LIT, "ab", 0, -1), True),
        ((OP_REF, _selecting(_arm(CHARACTER), ESCAPE), 0, -1), True),
        ((OP_REF, _selecting(_selecting(ESCAPE), _arm(CHARACTER)), 0, -1), True),
        ((OP_REF, _selecting(_arm((OP_CC, ("a", False), 1, -1))), 0, -1), False),
        ((OP_REF, _selecting(_arm((OP_LIT, "a", 0, 1))), 0, -1), False),
        ((OP_REF, _selecting(ESCAPE, _arm(OPEN)), 0, -1), False),
        ((OP_ISLAND, "rule", 0, -1), False),
    ],
    ids=[
        "taken-once",
        "literal",
        "character-or-escape",
        "through-a-dispatch",
        "run",
        "optional",
        "rule",
        "island",
    ],
)
def test_the_longest_iteration_each_time_reaches_furthest_if_each_has_one_end(
    item: Item, longest: bool
) -> None:
    """One chain of ends, whatever the lengths; an iteration with two ends may
    leave the next one less."""
    assert ends_longest(_arm(item), 0) is longest


@pytest.mark.parametrize(
    ("lane", "holds"),
    [
        ("default", _arm(CHARACTER)),
        ("attempt", (("a", False), (_arm(CHARACTER),))),
        ("wide_selectors", KWindowSelect(())),
        ("struct_arm", ScanGate(SG_MATCH, Recognizer((), {}), (0,))),
    ],
)
def test_a_choice_the_next_character_does_not_make_has_no_one_end(
    lane: str, holds: Lane
) -> None:
    """A default arm, an attempt, a window and a gate each take an arm the next
    character's selector does not name, and it may end elsewhere."""
    clone = _selecting(_arm(CHARACTER), **{lane: holds})
    assert not ends_longest(_arm((OP_REF, clone, 0, -1)), 0)


def test_the_plan_stops_at_the_first_choice_not_proved() -> None:
    """Last first, as a decided set leaves its answers."""
    keys: list[Boundary] = [(at, 2, (), 2) for at in range(4)]
    choices = [Choice(key, 1, depth, -1) for key, depth in zip(keys, (1, 1, -1, 1))]
    endings = Endings.read("ab", [_frame(OPEN), _frame(OPEN)], 0, [2, 2])
    assert endings.proved(choices) == [(keys[1], 1), (keys[0], 1)]


@pytest.mark.parametrize(
    ("under", "after", "proved"),
    [(0, (), True), (1, (), True), (1, ((OP_CC, ("b", False), 0, -1),), False)],
    ids=["the-boundary's-item", "a-loop-to-the-end", "a-loop-with-more-to-come"],
)
def test_a_choice_is_ranked_by_the_item_it_was_made_under(
    under: int, after: tuple[Item, ...], proved: bool
) -> None:
    """The frame has gone on from an item taken once to a loop, where a longer
    iteration need not be a longer reach."""
    key: Boundary = (1, 2, (), 2)
    stack = [_frame(OPEN, LOOP, *after), _frame(OPEN)]
    endings = Endings.read("abb", stack, 0, [3, 1])
    assert bool(endings.proved([Choice(key, 1, 1, under)])) is proved
