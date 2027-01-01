"""Tests for lexic.parsing.pda.runtime.kernel.verdicts.witness.witness — how a set asks
whether its last way lives, and what it then knows."""

from __future__ import annotations

from functools import partial

import pytest

from lexic.compile import CompiledGrammar
from lexic.model import GrammarModel
from lexic.parsing.pda.runtime.admission import Floor, RunScope, Side
from lexic.parsing.pda.runtime.build import Frame
from lexic.parsing.pda.runtime.kernel.kernel import pda_model
from lexic.parsing.pda.runtime.kernel.verdicts import liveset
from lexic.parsing.pda.runtime.kernel.verdicts.floors import PENDING
from lexic.parsing.pda.runtime.kernel.verdicts.readings import Split
from lexic.parsing.pda.runtime.kernel.verdicts.sides import Sides
from lexic.parsing.pda.runtime.kernel.verdicts.witness.witness import (
    WITNESS_DRIVES,
    Witnessed,
    longest,
)
from tests.integration.lexic.parity.pda_parity_helpers import vyx_view
from tests.parity_helpers import DECLINED, answers, built
from tests.unit.lexic.parsing.pda.runtime.flat_support import flat_arm, flat_clone

PACKET = "!P r:@a L2< " + "\\n".join(["a: b=c"] * 24) + " >"
"""Lines whose value may each end at every separator after it."""

CLOSER = "!P r:@a L2< x\\nx >"
"""A packet whose last line can read the space and the closer behind it."""


def _parse(compiled: CompiledGrammar, text: str) -> GrammarModel:
    """The predictive engine's model."""
    return pda_model(compiled.pda_tables(), text, compiled.executor)


def _recorded(monkeypatch: pytest.MonkeyPatch) -> list[Witnessed | None]:
    """What every witness asked for came to, in order."""
    found: list[Witnessed | None] = []
    witnessed = vars(liveset.LiveSet)["_witnessed"]

    def recorded(self, last, stack, others):
        got = witnessed(self, last, stack, others)
        found.append(got and got._replace(answers=list(got.answers)))
        return got

    monkeypatch.setattr(liveset.LiveSet, "_witnessed", recorded)
    return found


def test_one_witness_answers_the_boundaries_after_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The last way is kept, and the choices the drive proved are left for the
    live drive, which asks no second set about them."""
    found = _recorded(monkeypatch)
    _parse(vyx_view("lex", "witness-unit"), PACKET)
    kept = [one for one in found if one is not None]
    assert len(kept) == 1
    assert kept[0].way >= 1 and len(kept[0].answers) > 1


def test_a_set_within_its_bounds_asks_for_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """A witness reads the whole rest of the text; the ranks are asked first."""
    found = _recorded(monkeypatch)
    _parse(vyx_view("plain", "witness-unit"), "!P r:@a L2< k=v >")
    assert not found


def _asked(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Where each witness is asked for, as sets ask."""
    asks: list[int] = []
    outlasting = vars(liveset.LiveSet)["_outlasting"]

    def noted(self, last, readings):
        asks.append(self.pos)
        return outlasting(self, last, readings)

    monkeypatch.setattr(liveset.LiveSet, "_outlasting", noted)
    return asks


def test_a_growing_set_asks_before_its_bound(monkeypatch: pytest.MonkeyPatch) -> None:
    """Seven lines leave a set within its bound, which it reaches no more once
    the witness answers from a few readings on."""
    compiled = vyx_view("plain", "witness")
    text = "!P r:@a L2< " + "\\n".join(["a: b=c"] * 7) + " >"
    asks = _asked(monkeypatch)
    early = _parse(compiled, text)
    assert len(asks) == 1
    monkeypatch.setattr(liveset, "WITNESS_FROM", liveset.SET_MAX + 1)
    asks.clear()
    assert _parse(compiled, text) == early
    assert not asks


def test_witnesses_that_fail_early_stop_being_asked_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every line's set would ask, and each failure drives to the end of the
    text. Twice the lines are the same few, and the sets settle by themselves."""
    compiled = vyx_view("plain", "witness")
    texts = ["!P r:@a L2< " + "\\n".join(["- b="] * n) + " >" for n in (24, 48)]
    found = [_parse(compiled, text) for text in texts]
    monkeypatch.setattr(liveset, "witnessed", lambda *_asked_for: None)
    asks = _asked(monkeypatch)
    counts = []
    for text, model in zip(texts, found):
        asks.clear()
        assert _parse(compiled, text) == model
        counts.append(len(asks))
    assert counts[0] == counts[1] <= liveset.WITNESS_TEXTS + 1


def _drives(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, int]]:
    """For each witness asked for: how often its way was begun, and how many
    sides were driven for it."""
    asks: list[tuple[int, int]] = []
    begun, driven = [0], [0]
    advance = vars(Sides)["_advance"]

    def asked(way, *rest):
        build, stack = way

        def begins():
            begun[0] += 1
            return build()

        begun[0] = driven[0] = 0
        found = longest((begins, stack), *rest)
        asks.append((begun[0], driven[0]))
        return found

    def drives(self, side, limit):
        driven[0] += 1
        return advance(self, side, limit)

    monkeypatch.setattr(liveset, "longest", asked)
    monkeypatch.setattr(Sides, "_advance", drives)
    return asks


def test_a_way_is_driven_at_most_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    """Once taking the most, once with the last choice taken back."""
    monkeypatch.setattr(liveset, "SET_MAX", 1)
    asks = _drives(monkeypatch)
    _parse(vyx_view("plain", "witness-unit"), CLOSER)
    assert max(begun for begun, _driven in asks) == WITNESS_DRIVES


def _ended_side(end: int) -> Side:
    """A side of one frame, which ended at ``end``."""
    return [], end, None, ["a"], [], [end], [], ()


def test_a_forked_drive_goes_on_from_the_way_it_chose() -> None:
    """A leg begins there, with the choice it was forked at as its first."""
    scope = RunScope()
    children = [_ended_side(at) for at in range(3)]
    stack = [Frame(flat_arm(1), [], flat_clone(sub_root=True), 0)]
    driven: list[Side] = []

    def advance(side: Side, _limit: int) -> Side | None:
        driven.append(side)
        if len(driven) > 1:
            return side
        assert scope.witness is not None
        scope.witness.choose((3, 1, (), 3), 1, -1)
        raise Split(children, stack, 3, (3, 1, (), 3))

    found = longest((partial(_ended_side, 9), []), advance, scope, 0)
    assert found is not None
    assert driven[1] is children[-1]
    assert [leg.first for leg in found[0]] == [0, 0]


@pytest.mark.parametrize(
    ("marked", "floors", "forks"),
    [
        (True, [], [True, True]),
        (True, [(1, 3)], [True, False, True, False]),
        (False, [], [True, False, True, False]),
    ],
    ids=["no attempt", "an attempt begun since", "not known"],
)
def test_a_dead_fork_is_driven_again_only_where_it_may_stand_in_an_attempt(
    marked: bool, floors: list[tuple[int, int]], forks: list[bool]
) -> None:
    """Without forks the attempt would have gone on with its next entry. Not
    counted: the last choice is taken back after it, and that drive may fork."""
    scope = RunScope()
    stack = [Frame(flat_arm(1), [], flat_clone(sub_root=marked), 0)]
    begun: list[bool] = []

    def side() -> Side:
        return stack, 0, None, [], [], [PENDING], [], ()

    def forked() -> Side:
        held: list[Floor] = [(at, pos, [], [], None, None) for at, pos in floors]
        return stack, 3, None, [], held, [PENDING], [], ()

    def advance(got: Side, _limit: int) -> Side | None:
        witness = scope.witness
        assert witness is not None
        if got[1]:
            return None
        begun.append(witness.forks >= 0)
        witness.choose((3, 1, (), 2), 1, -1)
        if witness.forks >= 0:
            witness.forks += 1
            raise Split([forked(), forked()], stack, 3, (3, 1, (), 2))
        return None

    assert longest((side, stack), advance, scope, 0) is None
    assert begun == forks


@pytest.mark.parametrize("seat", ["plain", "lex"])
def test_one_drive_answers_for_frames_that_began_after_the_boundary(
    monkeypatch: pytest.MonkeyPatch, seat: str
) -> None:
    """Each line's list begins inside the drive of the first one's boundary. It
    goes on from a fork there, so a fork's ledger holds the frames the next
    choice stands in, and four times the lines ask for few more witnesses."""
    compiled = vyx_view(seat, "witness-unit")
    counts = []
    for lines in (12, 48):
        with monkeypatch.context() as patch:
            asks = _drives(patch)
            body = "- k=\\na: b=|k|c\\n" * lines
            _parse(compiled, f"!P r:@a L2< {body} >")
            counts.append(len(asks))
            assert any(driven > begun for begun, driven in asks)
    assert counts[1] <= counts[0] + 4, counts


STRAYS = (
    (
        """# @lexical s
root ::= s? q* r
q ::= r [ab] | [a;] [ab]+
r ::= [b;]+
s ::= "b"
""",
        "bb;bb",
    ),
    (
        """# @lexical r
root ::= s? q+
q ::= s? r+ | [b;]+
r ::= t+ ";"?
s ::= "b" [a;]*
t ::= [b;]+ [a;]
""",
        "baba",
    ),
    (
        """root ::= q*
q ::= s+ ";" | r s | [ab]+
r ::= [b;]+
s ::= [ab]
""",
        "a;bb;",
    ),
)
"""An attempt fails in the witness's drive after a choice it could fork at; in
the last, in a program that marks no attempt's start."""


STOP_LEFT = """root ::= (p s?)+
p ::= r q*
q ::= [b;] | "bb" [a;]* | "bb"? "a;"
r ::= [ab]+ | ";"
s ::= ";b" r
"""
"""``r`` stops after its ``a`` only if something tries: ``bba;a`` is a ``q``."""


def test_no_leg_begins_past_an_untried_stop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The drive comes through the run's longest end. Its later choice holds
    only for that one, and the live drive, given it, would end on a model the
    stop's reading outlasts."""
    found = _recorded(monkeypatch)
    predictive, gated = answers(STOP_LEFT, "witness-stop-left", "b;abba;a")
    assert gated != DECLINED
    assert predictive in (DECLINED, gated)
    kept = [one for one in found if one is not None]
    assert kept and not kept[0].answers


@pytest.mark.parametrize(("source", "text"), STRAYS, ids=["run", "loop", "unmarked"])
def test_a_forked_drive_that_strays_is_made_again_without_forks(
    monkeypatch: pytest.MonkeyPatch, source: str, text: str
) -> None:
    """In a fork the failure reads as another reading and would leave no
    witness; without forks it only costs what was chosen inside the attempt."""
    asks = _drives(monkeypatch)
    predictive, gated = answers(source, f"witness-strays-{text}", text)
    assert predictive == gated != DECLINED
    assert (2, 3) in asks or any(begun > 1 for begun, _driven in asks), asks


REFUSED = (
    (
        """root ::= (q | s)+ r?
q ::= r [a;] | s s
r ::= [b;]*
s ::= [ab]+
""",
        ";ab;",
    ),
    (
        """root ::= q+ s?
q ::= s ("b" s)+ | [b;]* s
r ::= [a;]
s ::= ";" [ab]*
""",
        ";;a;b;",
    ),
)
"""The witness's drive forks inside a sub-run that no side can settle."""


@pytest.mark.parametrize(("source", "text"), REFUSED, ids=["loop", "group"])
def test_a_fork_that_cannot_be_built_costs_no_witness(
    monkeypatch: pytest.MonkeyPatch, source: str, text: str
) -> None:
    """Every way that a drive without forks finds is found with them too."""
    found: list[bool] = []
    drive = liveset.longest

    def noted(way, advance, scope, audits):
        got = drive(way, advance, scope, audits)
        found.append(got is not None)
        return got

    monkeypatch.setattr(liveset, "longest", noted)
    with monkeypatch.context() as patch:
        patch.setattr(liveset.LiveSet, "_may_fork", lambda _self, _witness: False)
        answers(source, f"witness-refused-{text}", text)
    unforked = list(found)
    found.clear()
    answers(source, f"witness-refused-{text}", text)
    assert any(unforked) and found == unforked


MOVED_ON = (
    """root ::= q r*
q ::= s? "a"? | s s?
r ::= s+ "b"? | "a"
s ::= ";"
""",
    """root ::= q r*
q ::= s? "a"? | s s?
r ::= s+ [b;]? | "a"+ "b"*
s ::= ";"
""",
)
"""``q``'s second arm takes both ``;``, and nothing reads on from there: its first
arm is tried then, in an attempt at the same place."""


@pytest.mark.parametrize("source", MOVED_ON, ids=["letter", "class"])
def test_a_fork_in_another_arm_proves_nothing_of_the_first(
    monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    """The end of the text is the other arm's, and no reading has the way asked
    about. Kept as proved, it would hide that ``;`` is read in two ways."""
    found = _recorded(monkeypatch)
    predictive, gated = answers(source, f"witness-moved-{source}", ";;b")
    assert predictive == DECLINED != gated
    assert found and not any(found)


@pytest.mark.parametrize(
    ("ended", "within", "marked", "goes_on"),
    [
        (PENDING, (1, 0), True, True),
        (2, (1, 2), True, True),
        (2, (1, 0), True, False),
        (PENDING, (1, 0), False, False),
    ],
    ids=["still runs", "settled, a later one runs", "tries another arm", "not known"],
)
def test_legs_are_joined_only_where_one_reading_has_both(
    ended: int, within: tuple[int, int], marked: bool, goes_on: bool
) -> None:
    """A run is known by its depth and where it began, as the set knows it."""
    scope = RunScope()
    stack = [Frame(flat_arm(1), [], flat_clone(sub_root=marked), 0)]

    def side(at: int, run: tuple[int, int], ledger: list[int]) -> Side:
        floors: list[Floor] = [(*run, [], [], None, None)]
        return stack, at, None, [], floors, ledger, [], ()

    def advance(got: Side, _limit: int) -> Side | None:
        witness = scope.witness
        assert witness is not None
        if got[1] or witness.forks < 0:
            return got if got[1] else None
        witness.choose((3, 1, (), 1), 1, -1)
        witness.forks += 1
        raise Split([side(3, within, [5, 5])], stack, 3, (3, 1, (), 1))

    first = partial(side, 0, (1, 0), [PENDING, ended])
    assert (longest((first, stack), advance, scope, 0) is not None) is goes_on


def test_a_program_says_when_a_rule_is_empty_in_two_ways() -> None:
    """The program keeps one of them, so a kept way could hide a second value."""
    source = 'root ::= (p s?)+\np ::= r q*\nq ::= [a;] | [ab]\nr ::= ";"\n'
    _compiled, product = built(source + 's ::= r* | "b"?\n', "witness-twice")
    assert product.pda.empty_twice
    _compiled, product = built(source + 's ::= r+ | "b"?\n', "witness-once")
    assert not product.pda.empty_twice
