"""An island that refuses its text inside an attempted arm leaves the document
to the gated engine.

An island refuses a span that derives two ways meaning different things. That
is the text's answer, not the arm's miss: read as a miss, the next arm wins
and the predictive route returns a model the gated engine refuses.

A refusal stands only where a parse could keep the end it is at. At an end the
island's occurrence cannot go on from, it is in no parse: the end is a miss,
and the predictive route answers what the gated engine answers.
"""

from __future__ import annotations

import random

import pytest

from lexic.exceptions import UnsupportedConstructError
from lexic.parsing.earley.kernel.forest.forest import ParseTree
from lexic.parsing.earley.kernel.forest.support.ambiguity import ParseConfig
from lexic.parsing.earley.kernel.forest.support.readout import longest_start_completion
from lexic.parsing.earley.kernel.tables.records import ParserTables
from lexic.parsing.pda.core.errors import IslandRefusal, PdaFail, ProbeFork
from lexic.parsing.pda.runtime.islands import IslandPolicy, island_run
from lexic.parsing.pda.runtime.kernel import execution
from lexic.parsing.pda.runtime.kernel.kernel import pda_model
from lexic.parsing.products import earley_model
from tests.parity_helpers import DECLINED, REFUSED, answers, built
from tools.fuzz_census import VARIANTS, grammar

ARMS = (
    'root ::= x x* "a" | y "a"\nx ::= y | z\n'
    'y ::= ";" [a;]?\nz ::= ";"* ";" | ";"? [a;]*\n'
)
"""``root`` attempts its two arms; the first runs ``x`` as an island, and
``x`` derives ``;;`` as a ``y`` and as a ``z``. The second arm alone builds
``RootArm2(Y(';;'))``."""


def test_an_island_refusing_inside_an_arm_declines_to_the_gated_refusal() -> None:
    """The predictive route declines, and the gated engine refuses the text."""
    assert answers(ARMS, "island-refusal-arms", ";;a") == (DECLINED, REFUSED)


def test_the_decline_is_the_islands_refusal() -> None:
    """The fork the attempt raises is caused by the island's own refusal, so
    the decline is that refusal's, not some other boundary's."""
    compiled, product = built(ARMS, "island-refusal-arms")
    with pytest.raises(ProbeFork) as fork:
        pda_model(product.pda, ";;a", compiled.product.executor)
    assert isinstance(fork.value.__cause__, UnsupportedConstructError)
    assert "two ways" in str(fork.value.__cause__)


def test_the_public_parse_refuses() -> None:
    """The public parse answers the gated engine's refusal."""
    compiled, _product = built(ARMS, "island-refusal-arms")
    with pytest.raises(UnsupportedConstructError):
        compiled.parse(";;a", cores=1)


PRODUCTIONS = 'root ::= z ";"\nz ::= z "a" | p | q | ";"\np ::= "a"\nq ::= "a"\n'
"""``z`` runs as an island whose window reaches past its kept end, because
``z`` derives the ``;`` that follows it; over ``a`` it completes through two
productions, ``p`` and ``q``, which mean different things."""


def test_an_island_compares_every_production_completing_at_its_kept_end() -> None:
    """The gated engine refuses ``a;``; the predictive route refuses or
    declines with it, and never answers one of the two productions."""
    predictive, gated = answers(PRODUCTIONS, "island-refusal-productions", "a;")
    assert gated == REFUSED
    assert predictive in (REFUSED, DECLINED)


# ── a refusal at an end no parse continues from is a miss ─────────────────

LONE_DEAD_END = (
    'root ::= [a;]+ x* | y+\nx ::= [a;]* | y [ab]*\ny ::= [ab]? | z+ [ab]*\nz ::= "a"\n'
)
"""``root`` attempts its arms; on ``a;`` the first wins over both characters,
and the second, the island ``y+``, reaches only ``a``, which it derives two
ways. Only the end of the input may follow that arm, and ``;`` stands there:
no parse keeps the end the island refuses at."""


def test_an_island_refusing_where_its_arm_cannot_end_is_the_arms_miss() -> None:
    """The refusal is the losing arm's miss, so the predictive route answers
    the first arm, as the gated engine does."""
    expected = "RootArm1('a;', ())"
    assert answers(LONE_DEAD_END, "island-refusal-lone-dead-end", "a;") == (
        expected,
        expected,
    )


DEAD_LONGEST_END = (
    'root ::= y? "b"+\nx ::= [ab]+ z? ";"* | z?\n'
    'y ::= x+ | z? | z "a" "b"?\nz ::= "b" ";" "ab" | "b"\n'
)
"""On ``a;b`` the island under ``y`` completes at ``a;`` and at ``a;b``. The
longer end refuses, and nothing may follow it at the end of the input: ``root``
still needs a ``b``. The shorter end is the island's one answer."""


def test_an_island_drops_a_refusing_end_no_parse_continues_from() -> None:
    """The dead longest end leaves the shorter one, and both engines answer
    the same model."""
    expected = "Root('b', YArm1((XArm1('a', None, ';'),)))"
    assert answers(DEAD_LONGEST_END, "island-refusal-dead-longest", "a;b") == (
        expected,
        expected,
    )


LIVE_REFUSED_END = (
    'root ::= x? "ab"\nx ::= z?\ny ::= x? [ab] z+ | [ab]\nz ::= [a;]+ | x x+\n'
)
"""On ``aab`` the island ``x`` completes at ``a`` and at ``aa``; the longer
refuses. Its occurrence continuation over-approximates what follows ``x`` and
admits the ``b`` there, so the island cannot prove that end dead: only the
parse past the island shows ``root`` needs an ``a`` at position 2, so the
boundary verdict decides between the ends."""


def test_an_island_keeps_a_refused_end_for_the_verdict() -> None:
    """The refused end stays one of the island's ends, and the verdict keeps
    the shorter one, as the gated engine does."""
    expected = "Root(X(ZArm1('a')))"
    assert answers(LIVE_REFUSED_END, "island-refusal-live-end", "aab") == (
        expected,
        expected,
    )


B_FUZZ1_73 = (
    'root ::= x+\nx ::= y+ [ab]+ | z "b"+\n'
    'y ::= z? z? ";"* | z* [a;]+ | z* "ab"*\n'
    'z ::= [a;]? ";" [a;] | [a;]+ "b"* | ";"+ "a"? "ab"\n'
)
"""Fuzz variant B, seed 1, grammar 73. On ``aa;`` the island ``x-arm1`` keeps
one end, and that end refuses; ``aa;`` does not derive from ``root``."""


def _b_fuzz1_73() -> str:
    """Grammar 73 of variant B under seed 1, drawn as the census draws it."""
    rng = random.Random(1)
    drawn = [grammar(VARIANTS["B"], rng) for _ in range(74)]
    assert drawn[73] == B_FUZZ1_73, "the census generator no longer draws it"
    return drawn[73]


def test_a_lone_refusing_end_is_no_refusal_of_a_text_that_does_not_derive() -> None:
    """The one refusing end is no refusal of the document: the predictive
    route declines, and the gated engine refuses ``aa;`` because it does not
    derive, not because an island derives it two ways."""
    source = _b_fuzz1_73()
    assert answers(source, "island-refusal-b-fuzz1-73", "aa;") == (DECLINED, REFUSED)
    compiled, product = built(source, "island-refusal-b-fuzz1-73")
    with pytest.raises(PdaFail):
        pda_model(product.pda, "aa;", compiled.product.executor)
    with pytest.raises(UnsupportedConstructError, match="does not derive"):
        earley_model(product.instance_grammar, "aa;", compiled.product, product.tables)


E_FUZZ3_89 = (
    'root ::= [ab]+ | z? ";"+ y\n'
    'x ::= [ab]+ z+ "b"? | y+ z* z* | [ab]? [a;]?\n'
    'y ::= x\nz ::= x? [ab] | "a" | x*\n'
)
"""Fuzz variant E, seed 3, grammar 89. On ``;ab`` the ``y`` after the ``;``
derives ``ab`` through two arms of ``x`` that mean different things."""


def _spelled(node: ParseTree | str) -> str:
    """The text a derivation node covers."""
    if isinstance(node, ParseTree):
        return "".join(_spelled(kid) for kid in node.kids)
    return node


def _parting(one: ParseTree, other: ParseTree, start: int) -> tuple[str, int, int]:
    """The deepest ``(rule, start, end)`` at which two derivations of one span
    differ."""
    here = (str(one.symbol), start, start + len(_spelled(one)))
    if one.symbol != other.symbol or len(one.kids) != len(other.kids):
        return here
    pos = start
    for mine, theirs in zip(one.kids, other.kids, strict=True):
        if len(_spelled(mine)) != len(_spelled(theirs)):
            return here
        if mine != theirs:
            if isinstance(mine, ParseTree) and isinstance(theirs, ParseTree):
                return _parting(mine, theirs, pos)
            return here
        pos += len(_spelled(mine))
    return here


def _island_calls(monkeypatch) -> list[tuple[ParserTables, int, str]]:
    """Every island sub-parse the predictive route asks for, as it asks."""
    asked: list[tuple[ParserTables, int, str]] = []
    real = execution.island_parse

    def watched(tables, text, pos, name, policy=IslandPolicy()):
        asked.append((tables, pos, name))
        return real(tables, text, pos, name, policy)

    monkeypatch.setattr(execution, "island_parse", watched)
    return asked


def test_an_island_refusing_the_span_the_gated_engine_finds_ambiguous(
    monkeypatch,
) -> None:
    """Both engines refuse ``;ab``, and about the same span. The predictive
    route's refusal is island ``y``'s at 1, over its longest completion,
    ``[1, 3)``; the gated engine's two derivations part at an arm of ``x``
    over that same ``[1, 3)``."""
    compiled, product = built(E_FUZZ3_89, "island-refusal-e-fuzz3-89")
    asked = _island_calls(monkeypatch)
    with pytest.raises(IslandRefusal, match="island 'y'"):
        pda_model(product.pda, ";ab", compiled.product.executor)
    tables, start, name = asked[-1]
    assert (name, start) == ("y", 1)
    longest = longest_start_completion(island_run(tables, ";ab", start, 2))
    assert longest is not None and start + longest[1] == 3

    seen: list[tuple[ParseTree, ParseTree]] = []

    def recording(one: ParseTree, other: ParseTree) -> ParseTree:
        """Note the two derivations, keep the first."""
        seen.append((one, other))
        return one

    config = ParseConfig(resolve=recording)
    earley_model(
        product.instance_grammar, ";ab", compiled.product, product.tables, config
    )
    partings = {_parting(one, other, 0) for one, other in seen}
    assert len(partings) == 1
    ((rule, left, right),) = partings
    assert rule.startswith("x-arm") and (left, right) == (1, 3)
    with pytest.raises(UnsupportedConstructError, match="ambiguous"):
        earley_model(product.instance_grammar, ";ab", compiled.product, product.tables)
