"""Tests for lexic.parsing.pda.runtime.kernel.verdicts.witness.witness — how a set asks
whether its last way lives, and what it then knows."""

from __future__ import annotations

import pytest

from lexic.compile import CompiledGrammar
from lexic.model import GrammarModel
from lexic.parsing.pda.runtime.kernel.kernel import pda_model
from lexic.parsing.pda.runtime.kernel.verdicts import liveset
from lexic.parsing.pda.runtime.kernel.verdicts.sides import Sides
from lexic.parsing.pda.runtime.kernel.verdicts.witness.witness import (
    WITNESS_DRIVES,
    Witnessed,
    longest,
)
from tests.integration.lexic.parity.pda_parity_helpers import vyx_view
from tests.parity_helpers import built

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


def test_a_way_is_driven_at_most_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    """Once taking the most, once with the last choice taken back."""
    drives, every = [], [0]
    advance = vars(Sides)["_advance"]

    def asked(*drive):
        before = every[0]
        found = longest(*drive)
        drives.append(every[0] - before)
        return found

    def driven(self, side, limit):
        every[0] += 1
        return advance(self, side, limit)

    monkeypatch.setattr(liveset, "SET_MAX", 1)
    monkeypatch.setattr(liveset, "longest", asked)
    monkeypatch.setattr(Sides, "_advance", driven)
    _parse(vyx_view("plain", "witness-unit"), CLOSER)
    assert max(drives) == WITNESS_DRIVES


def test_a_program_says_when_a_rule_is_empty_in_two_ways() -> None:
    """The program keeps one of them, so a kept way could hide a second value."""
    source = 'root ::= (p s?)+\np ::= r q*\nq ::= [a;] | [ab]\nr ::= ";"\n'
    _compiled, product = built(source + 's ::= r* | "b"?\n', "witness-twice")
    assert product.pda.empty_twice
    _compiled, product = built(source + 's ::= r+ | "b"?\n', "witness-once")
    assert not product.pda.empty_twice
