"""An island that refuses its text inside an attempted arm leaves the document
to the gated engine.

An island refuses a span that derives two ways meaning different things. That
is the text's answer, not the arm's miss: read as a miss, the next arm wins
and the predictive route returns a model the gated engine refuses.
"""

from __future__ import annotations

import pytest

from lexic.exceptions import UnsupportedConstructError
from lexic.parsing.pda.core.errors import ProbeFork
from lexic.parsing.pda.runtime.kernel.kernel import pda_model
from tests.parity_helpers import DECLINED, REFUSED, answers, built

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
