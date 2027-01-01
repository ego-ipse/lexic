"""Tests for lexic.parsing.pda.runtime.kernel.verdicts.witness.reach — how far what a
stack has left to read can come."""

from __future__ import annotations

from functools import partial

import pytest

from lexic.parsing.pda.compiler.program.gating import KWindowSelect
from lexic.parsing.pda.compiler.program.opcodes import (
    BUILD_DISPATCH,
    OP_CC,
    OP_CC1,
    OP_ISLAND,
    OP_LIT,
    OP_LIT1,
    OP_REF,
)
from lexic.parsing.pda.core.scanner import SG_MATCH, Recognizer, ScanGate
from lexic.parsing.pda.runtime.kernel.verdicts.witness import reach
from lexic.parsing.pda.runtime.kernel.verdicts.witness.reach import ends_by, iterated
from tests.unit.lexic.parsing.pda.runtime.kernel.verdicts.witness.stack_support import (
    LOOP,
    OPEN,
    Item,
    Lane,
    arm_of,
    frame_of,
    selecting,
)

LETTERS: Item = (OP_CC, ("ab", False), 0, -1)


def _further(step: int, limit: int, places: set[int]) -> set[int]:
    """``step`` past each place, up to ``limit``."""
    return {at + step for at in places if at + step <= limit}


@pytest.mark.parametrize(
    ("bounds", "places"),
    [
        ((0, -1), {0, 2, 4, 6}),
        ((1, -1), {2, 4, 6}),
        ((2, 2), {4}),
        ((0, 1), {0, 2}),
        ((4, -1), set()),
    ],
)
def test_an_item_leads_where_its_counted_iterations_do(
    bounds: tuple[int, int], places: set[int]
) -> None:
    """Its least count first, and no further than its most."""
    assert iterated({0}, bounds, partial(_further, 2, 6)) == places


def test_an_iteration_that_is_not_read_leaves_its_item_unread() -> None:
    """Not as one that leads nowhere."""
    assert iterated({0}, (0, -1), lambda _places: None) is None


@pytest.mark.parametrize(
    ("text", "items", "end", "last"),
    [
        ("aab ", [LETTERS], 3, True),
        ("aaba", [LETTERS], 3, False),
        ("aab ", [LETTERS, (OP_LIT, " ", 0, 1)], 3, False),
        ("aab;c", [LETTERS, (OP_LIT, ";d", 0, 1)], 3, True),
        ("aab;d", [LETTERS, (OP_LIT, ";d", 0, 1)], 3, False),
        ("aab ", [LETTERS, (OP_LIT1, "b", 1, 1)], 3, True),
        ("aab ", [LETTERS, (OP_LIT1, "x", 1, 1)], 3, False),
        ("aab ", [LETTERS, (OP_ISLAND, "rule", 0, 1)], 3, False),
        ("aab", [LETTERS, (OP_ISLAND, "rule", 0, 1)], 3, True),
    ],
    ids=[
        "cannot-read-on",
        "reads-on",
        "the-next-item-reads-on",
        "a-literal-of-other-text",
        "a-literal-through-the-end",
        "ends-there-by-the-next-item",
        "cannot-have-ended-there",
        "island",
        "the-texts-end",
    ],
)
def test_a_frame_ends_by_a_place_nothing_left_in_it_reads_past(
    text: str, items: list[Item], end: int, last: bool
) -> None:
    """And only if what is left can end there at all: one way did."""
    assert ends_by(text, [frame_of(*items)], 0, end) is last


@pytest.mark.parametrize(
    ("outer", "last"),
    [
        ((OPEN,), True),
        ((OPEN, (OP_CC1, (" ", False), 1, 1)), False),
        ((OPEN, (OP_LIT, " ", 0, 1)), False),
        ((LOOP,), False),
    ],
    ids=["nothing-after", "needs-it", "may-take-it", "another-iteration"],
)
def test_every_frame_up_to_the_one_asked_about_may_read_on(
    outer: tuple[Item, ...], last: bool
) -> None:
    """The items after the one a frame stands in, and the item itself if it
    repeats, here one whose rule this does not read."""
    assert ends_by("aab ", [frame_of(*outer), frame_of(LETTERS)], 0, 3) is last


def test_an_escape_is_read_by_its_place_not_by_its_characters() -> None:
    """The blank can follow the backslash alone, which stands further back."""
    escape = arm_of((OP_LIT1, "\\", 1, 1), (OP_CC1, (" n", False), 1, 1))
    either = selecting(escape, arm_of((OP_LIT1, "-", 1, 1)))
    frame = frame_of((OP_REF, either, 0, -1))
    assert ends_by("\\n- k", [frame], 0, 3)
    assert not ends_by("\\n-\\ k", [frame], 0, 4)


BLANK = arm_of((OP_LIT1, " ", 1, 1))


@pytest.mark.parametrize(
    ("lane", "holds"),
    [
        ("default", BLANK),
        ("attempt", ((" ", False), ((" ", False, None, None, selecting(BLANK)),))),
        ("wide_selectors", KWindowSelect((((), BLANK),))),
        ("struct_arm", ScanGate(SG_MATCH, Recognizer((), {}), (0,))),
    ],
)
def test_arms_no_selector_names_are_read_too(lane: str, holds: Lane) -> None:
    """A default, an attempted and a windowed one; a gate is not read at all."""
    unread = selecting(**{lane: holds})
    assert not ends_by("aab ", [frame_of(LETTERS, (OP_REF, unread, 0, 1))], 0, 3)
    dead = selecting(arm_of((OP_LIT1, "x", 1, 1)))
    assert ends_by("aab ", [frame_of(LETTERS, (OP_REF, dead, 0, 1))], 0, 3)


def test_a_dispatch_is_read_through_its_targets_and_its_empty_arm() -> None:
    """Each target may be the one it lands on, and with a default none."""
    lands = selecting(selecting(BLANK))
    lands.mode = BUILD_DISPATCH
    assert not ends_by("aab ", [frame_of(LETTERS, (OP_REF, lands, 1, 1))], 0, 3)
    empty = selecting(selecting(arm_of((OP_LIT1, "x", 1, 1))), default=BLANK)
    empty.mode = BUILD_DISPATCH
    assert ends_by("aab ", [frame_of(LETTERS, (OP_REF, empty, 1, 1))], 0, 3)


def test_a_rule_that_comes_back_to_itself_is_not_read() -> None:
    """At the place it began: it would be read for ever."""
    rule = selecting()
    rule.selectors = ((frozenset("a"), False, arm_of((OP_REF, rule, 1, 1))),)
    assert not ends_by("aab ", [frame_of(LETTERS, (OP_REF, rule, 0, 1))], 0, 3)


def test_a_rule_nested_past_the_bound_is_not_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each level is a call on the Python stack."""
    inner = selecting(arm_of((OP_LIT1, "x", 1, 1)))
    frame = frame_of(LETTERS, (OP_REF, selecting(arm_of((OP_REF, inner, 1, 1))), 0, 1))
    assert ends_by("aab ", [frame], 0, 3)
    monkeypatch.setattr(reach, "REACH_DEPTH", 1)
    assert not ends_by("aab ", [frame], 0, 3)


def test_no_more_text_is_read_than_the_bound(monkeypatch: pytest.MonkeyPatch) -> None:
    """Past it nothing is said, though the frame does end there."""
    frames = [frame_of(LETTERS)]
    assert ends_by("aab ", frames, 0, 3)
    monkeypatch.setattr(reach, "REACH_MAX", 2)
    assert not ends_by("aab ", frames, 0, 3)
    assert ends_by("aab ", frames, 1, 3)
