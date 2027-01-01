"""Tests for lexic.parsing.pda.runtime.kernel.verdicts.readings — how two
readings of a boundary compare, on readings built by hand. What a set does with
the answer is ``test_liveset.py``'s."""

from __future__ import annotations

import pytest

from lexic.parsing.earley.kernel.forest.support.ambiguity import same_value
from lexic.parsing.pda.runtime.admission import Boundary, Floor, Side
from lexic.parsing.pda.runtime.kernel.verdicts import readings
from lexic.parsing.pda.runtime.kernel.verdicts.readings import (
    Level,
    Strand,
    built_since,
    meeting,
    planned,
)
from tests.unit.lexic.parsing.pda.runtime.flat_support import flat_clone
from tests.unit.lexic.parsing.pda.runtime.kernel.verdicts.side_support import (
    completed_side,
    open_side,
)


def _auditing(winner: tuple[int, list[str]] | None) -> Side:
    """An open side inside one attempt entry's sub-run: under audit with
    ``winner`` found, or still trying its entry when ``None``."""
    floor: Floor = (0, 0, [], [], None, (flat_clone(), [], 2, winner, None))
    stack, pos, lane, root, _floors, ledger, copies, step = open_side(3)
    return (stack, pos, lane, root, [floor], ledger, copies, step)


@pytest.mark.parametrize(
    ("one", "other", "meet"),
    [
        (completed_side(3, []), completed_side(3, ["x"]), True),
        (completed_side(3, []), open_side(3), False),
        (
            open_side(3),
            open_side(3)[:4] + ([(0, 0, [], [], None, None)],) + open_side(3)[5:],
            False,
        ),
        (_auditing(None), _auditing((4, [])), False),
        (_auditing((4, [])), _auditing((4, [])), True),
    ],
    ids=[
        "both-completed",
        "completed-and-open",
        "other-sub-runs",
        "one-auditing-a-winner",
        "one-winner-each",
    ],
)
def test_readings_meet_only_where_they_share_a_future(
    monkeypatch, one: Side, other: Side, meet: bool
) -> None:
    """A completed reading meets only another completed one at its position;
    open ones meet in one control state inside the same sub-runs — one still
    inside a floor settles it on the way, the other does not — and an entry
    under audit with the same winner: one that has found its winner and one
    still trying its entry settle the attempt apart."""
    monkeypatch.setattr(readings, "control_signature", lambda _stack, pos: pos)
    assert (meeting(one) == meeting(other)) is meet


@pytest.mark.parametrize(
    ("theirs", "agree"),
    [(["x"], True), (["y"], False)],
    ids=["one-winner", "two-winners"],
)
def test_readings_under_audit_are_compared_by_their_winners(
    monkeypatch, theirs: list[str], agree: bool
) -> None:
    """Two readings in one entry's audit whose winners end alike meet; what
    they built is their winners too, so winners that differ are ranked, not
    merged, though the frames they hold are alike."""
    monkeypatch.setattr(readings, "control_signature", lambda _stack, pos: pos)
    root = Level([], 0, {})
    one = Strand(_auditing((4, ["x"])), (0,), ((),), (root,))
    other = Strand(_auditing((4, theirs)), (1,), ((),), (root,))
    assert meeting(one.side) == meeting(other.side)
    built = built_since(one, 0), built_since(other, 0)
    assert same_value(*built) is agree


def _key(at: int) -> Boundary:
    """The key of a two-way boundary at ``at``."""
    return at, 0, (), 2


def _through(path: tuple[int, ...]) -> Strand:
    """A reading along ``path`` through splits at 0, 1, ..., the set's own first."""
    levels = tuple(Level([], at, {}, _key(at)) for at in range(len(path)))
    return Strand(completed_side(5, []), path, ((),) * len(path), levels)


@pytest.mark.parametrize(
    ("survivors", "plan"),
    [
        ([(1, 0, 1)], [(1, 0), (2, 1)]),
        ([(1, 0, 1), (1, 0, 1)], [(1, 0), (2, 1)]),
        ([(1, 0, 1), (1, 0, 0)], [(1, 0)]),
        ([(1, 0, 1), (1, 1, 1)], []),
        ([(1, 0, 1), (1,)], []),
    ],
    ids=["one", "agreeing", "parting-later", "parting-at-once", "one-not-there-yet"],
)
def test_a_decided_sets_survivors_plan_the_boundaries_ahead(
    survivors: list[tuple[int, ...]], plan: list[tuple[int, int]]
) -> None:
    """Past the set's own split, each split every survivor came through the
    same way is planned, in order, until one parts or has not reached it."""
    through = [_through(path) for path in survivors]
    assert planned(through) == [(_key(at), way) for at, way in reversed(plan)]
