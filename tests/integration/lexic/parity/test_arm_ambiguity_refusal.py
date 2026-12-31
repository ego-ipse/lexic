"""Two arms deriving one text with different values are refused, by both engines.

The gated engine refuses each document here: two arm alternatives cover the
same span with different models. The predictive engine must not answer one
of them. One arm's reading leaves ``[a;]?`` empty, where a greedy split would
take the ``a`` and lose that arm at ``b``. The other is an island that
completes with two values at one end, which it must compare. Each pin is the
smallest grammar that shows its mechanism.
"""

from __future__ import annotations

import pytest

from lexic.parsing.pda.runtime.kernel.verdicts.verdicts import Verdicts
from tests.parity_helpers import DECLINED, REFUSED, answers

ARM_LOST = 'root ::= [a;] [a;]? y* | "a" y*\ny ::= "a" "b"?\n'
"""``aab`` is ``a`` and ``y`` over ``ab`` under either arm, the first with
``[a;]?`` empty."""

ISLAND_SIBLINGS = 'root ::= z* ";"\nz ::= z "a" | "b" | "ba"\n'
"""``ba`` is one ``z`` two ways: ``"ba"``, or ``z "a"`` over ``"b"``. The
left recursion makes ``z`` an island."""


def test_the_island_refuses_without_a_meeting(monkeypatch) -> None:
    """The island's own comparison refuses: no live-set rank is asked."""
    ranks = [0]
    rank = vars(Verdicts)["_rank"]

    def counted(self, *args):
        ranks[0] += 1
        return rank(self, *args)

    monkeypatch.setattr(Verdicts, "_rank", counted)
    predictive, gated = answers(ISLAND_SIBLINGS, "arm-ambiguity-island", "ba;")
    assert gated == REFUSED
    assert predictive == REFUSED
    assert ranks[0] == 0


@pytest.mark.parametrize(
    ("source", "key", "text"),
    [
        (ARM_LOST, "arm-ambiguity-lost", "aab"),
        (ISLAND_SIBLINGS, "arm-ambiguity-island", "ba;"),
    ],
    ids=["greedy-split-arm", "island-siblings"],
)
def test_an_arm_ambiguity_is_refused_by_both_engines(
    source: str, key: str, text: str
) -> None:
    """The predictive engine declines or refuses where the gated engine refuses."""
    predictive, gated = answers(source, key, text)
    assert gated == REFUSED
    assert predictive in (DECLINED, REFUSED), predictive
