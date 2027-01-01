"""Tests for lexic.parsing.pda.runtime.kernel.deferral.deferring — park points and death sites.

The deferring kernel runs a deferred loop longest, parks the take where its
span holds a candidate stop, and resumes a stop where the take dies. Each
test parses a real document on :class:`Watching` — the real kernel, noting
what it parks and resumes — and pins both the answer, against Earley's, and
the notes that prove the path it names ran.
"""

from __future__ import annotations

import pytest

from lexic.parsing.pda.compiler.program.deferral import Deferral
from lexic.parsing.pda.core.errors import PdaFail
from lexic.parsing.pda.runtime.kernel.deferral.deferring import Deferring
from lexic.parsing.pda.runtime.kernel.deferral.parks import DeferralState, Park
from lexic.parsing.pda.runtime.kernel.verdicts import liveset
from lexic.parsing.pda.runtime.kernel.verdicts.readings import Strand
from lexic.parsing.products import model_product
from tests.integration.lexic.parity.pda_parity_helpers import vyx_view
from tests.unit.lexic.parsing.pda.runtime.kernel.deferral.deferral_support import (
    Watching,
    built,
    earley,
    fuzz_grammar,
    watched,
)
from tests.unit.lexic.parsing.pda.runtime.kernel.verdicts.side_support import (
    completed_side,
)
from tools.fuzz_census import classify

_LINE = "line ::= [a-z\\\\]+\nnum ::= [0-9]+\n"
SEPARATED = 'root ::= "<" line ("\\\\" "n" (line | num))* ">"\n' + _LINE
"""``line``'s run takes the backslash of a ``\\n`` separator, and a later
line may be a number the run cannot take: there its take dies."""

NESTED = 'root ::= x | x root\nx ::= "<" line ("\\\\" "n" (line | num))* ">"\n' + _LINE
""":data:`SEPARATED`'s units, each the sub-run of a right recursion's attempt."""


KEYED = (
    'root ::= "<" line ("\\\\" "n" (line | num | "k" "\\\\" "n" "!"))* ">"\n' + _LINE
)
"""A later element may be the literal ``k\\n!``, which a line's run, taking
both separators, swallows: the run's entry cannot compose there."""


# ── park points ────────────────────────────────────────────────────────


def test_a_take_whose_span_crosses_a_candidate_is_parked() -> None:
    """``ab\\n`` is one span holding the ``\\n`` at 3: parked as the item's
    take, from 1 to 5."""
    compiled, product = built(SEPARATED, "crossing")
    kern, _model = watched(compiled, product, "<ab\\n1>")
    assert [(p.pos, p.end, p.iteration) for p in kern.parks_made] == [(1, 5, False)]
    (park,) = kern.parks_made
    deferral = product.pda.program.deferral
    assert isinstance(deferral, Deferral)
    assert park.loopback == deferral.loopbacks[0]


def test_a_run_over_a_cut_text_holds_no_candidate() -> None:
    """The stop at 3 heads the loopback in the whole text. Cut before it, the
    text has no character there, and no take of that run is parked."""
    compiled, product = built(SEPARATED, "cut-text")
    kern, _model = watched(compiled, product, "<ab\\n1>")
    deferral = product.pda.program.deferral
    assert isinstance(deferral, Deferral)
    fresh = Watching(product.pda, "<ab\\n1>", compiled.product.executor)
    fresh.state.wins, fresh.state.wi = kern.state.wins, 0
    fresh.state.owned.shared = False
    assert fresh.state.wins[0] == 3
    assert fresh.has_candidate(5, deferral.loopbacks[0])
    fresh.text = fresh.text[:2]
    fresh.in_cut_text()
    assert not fresh.has_candidate(5, deferral.loopbacks[0])


def test_only_a_span_that_holds_a_candidate_is_parked() -> None:
    """Two separators; only the first line's run swallows one. The numbers'
    spans hold none, and are never parked."""
    compiled, product = built(SEPARATED, "one-of-two")
    kern, _model = watched(compiled, product, "<a\\n1\\n2>")
    assert kern.state.wins == [2, 5, 10]
    assert [(p.pos, p.end) for p in kern.parks_made] == [(1, 4)]


def test_a_take_that_lives_is_parked_and_never_resumed() -> None:
    """The run takes the whole body and the parse completes: the park stays
    unused, and the model is the longest take's, as Earley's is."""
    compiled, product = built(SEPARATED, "lives")
    text = "<a\\nbc>"
    kern, model = watched(compiled, product, text)
    assert len(kern.parks_made) == 1
    assert kern.resumes == []
    assert model == earley(compiled, product, text)


# ── death sites ────────────────────────────────────────────────────────


def test_the_runs_death_resumes_the_stop_its_take_swallowed() -> None:
    """``ab\\n`` dies at ``1``: the whole run resumes at the stop before the
    separator, and the model is Earley's — a line, the separator, a number."""
    compiled, product = built(SEPARATED, "run-death")
    text = "<ab\\n1>"
    kern, model = watched(compiled, product, text)
    assert [(r.cut, r.scope, r.ok) for r in kern.resumes] == [(3, "run", True)]
    assert model == earley(compiled, product, text)
    assert "Num('1')" in repr(model)


def test_a_sub_runs_death_resumes_the_parks_made_inside_it() -> None:
    """Under the recursion's attempt, a unit's take dies inside the entry's
    sub-run, which resumes its own park; the model is Earley's."""
    compiled, product = built(NESTED, "sub-death")
    text = "<a\\n1><b>"
    kern, model = watched(compiled, product, text)
    assert kern.resumes
    assert {r.scope for r in kern.resumes} == {"sub"}
    assert all(r.cut == 2 for r in kern.resumes)
    assert model == earley(compiled, product, text)


def test_a_death_with_no_park_left_declines_as_the_plain_kernel_does() -> None:
    """A text outside the language: every stop dies, and the decline is a
    ``PdaFail`` the compile seam retries on — never a model."""
    compiled, product = built(SEPARATED, "refused")
    kern, got = watched(compiled, product, "<ab\\n1!>")
    assert isinstance(got, PdaFail)
    assert kern.resumes and not any(r.ok for r in kern.resumes)


# ── ownership: a park lives exactly as long as its outcome ─────────────


@pytest.mark.parametrize("text", ["abaab", "ab;ab"])
def test_a_park_an_attempt_did_not_keep_is_never_resumed(text: str) -> None:
    """D-2-67: an attempt's entry parks its take and the attempt keeps another
    arm; a death downstream then resumes, and never the dropped park. The
    model is Earley's."""
    compiled, product = built(fuzz_grammar(2, 67), "d-2-67")
    kern, model = watched(compiled, product, text)
    assert kern.lost, "no attempt dropped a park: the pin would pass vacuously"
    assert any(r.after_loss for r in kern.resumes), "nothing died after the drop"
    assert not any(r.lost for r in kern.resumes)
    assert model == earley(compiled, product, text)


def test_an_attempted_iteration_is_parked_as_an_iteration() -> None:
    """vyx's ``(" " nl-word)`` iteration owns the words after a line's head:
    its take is parked as an iteration, beside the head's item park, and the
    model is Earley's."""
    compiled = vyx_view("lex", "deferring-iteration")
    product = model_product(compiled.codegen_grammar, compiled.product)
    text = "!R %a -:\\na\\nk= >"
    kern, model = watched(compiled, product, text)
    assert any(p.iteration for p in kern.parks_made)
    assert any(not p.iteration for p in kern.parks_made)
    assert model == earley(compiled, product, text)


# ── a park seeded into an arm the set ranks ────────────────────────────

RANKED_ARMS = (
    'root ::= ";" | y* | x+\nx ::= [a;]? [a;]+ | z* [a;]? z+\ny ::= z*\n'
    'z ::= "ab" | [ab] "a"* ";"+\n'
)
"""Fuzz grammar B-2-66: its attempt's arms are ranked as sides of a live set,
and an arm's sub-run carries a park into its side's lane."""


@pytest.mark.parametrize("text", [";ab", ";aba", ";ab;ab"])
def test_a_ranked_arms_park_settles_its_floor_bare(text: str) -> None:
    """The arm's lane is seeded naming the arm; resumed, the arm's floor
    settles bare — the outcome stands, no entry tried or audited again — and
    the model is Earley's."""
    compiled, product = built(RANKED_ARMS, "ranked")
    kern, model = watched(compiled, product, text)
    assert kern.counts["ranked seed"]
    assert kern.ranked_settles and all(kern.ranked_settles)
    assert model == earley(compiled, product, text)


# ── the base paths the deferring kernel overrides ──────────────────────


def test_an_owners_iteration_the_loop_closes_on_drops_its_parks(monkeypatch) -> None:
    """vyx's word iteration after a line's head: where the loop closes on an
    iteration it took, the iteration's parks are dropped, and the model is
    Earley's. Sets settle by themselves: a witness would close the loop too."""
    monkeypatch.setattr(liveset, "WITNESS_FROM", liveset.SET_MAX + 1)
    compiled = vyx_view("lex", "deferring-dropped")
    product = model_product(compiled.codegen_grammar, compiled.product)
    text = "!I L3< a\\nb\\nc >"
    kern, model = watched(compiled, product, text)
    assert kern.counts["dropped iteration"] == 1
    assert model == earley(compiled, product, text)


def test_an_entry_whose_take_cannot_compose_answers_from_its_own_parks() -> None:
    """The run's take swallows ``k\\n!``, so the entry's greedy end has no
    follower: the entry answers with the latest stop of its own parks that
    composes, and the model is Earley's."""
    compiled, product = built(KEYED, "other-ends")
    text = "<a\\nk\\n!>"
    kern, model = watched(compiled, product, text)
    assert kern.counts["other end"] == 1
    assert model == earley(compiled, product, text)


def test_an_entry_owning_no_park_has_no_other_end() -> None:
    """With no park the entry's run made, nothing answers for it."""
    compiled, product = built(SEPARATED, "no-other-end")
    kern = Watching(product.pda, "<a>", compiled.product.executor)
    assert vars(Deferring)["_other_ends"](kern, (2, ["v"]), None) == ()


def test_an_arm_settled_with_no_rival_is_the_holder_the_prune_keeps() -> None:
    """The winner is spliced in, the cursor moved past it, and its values'
    list is the kept holder the attempt prunes its parks to."""
    compiled, product = built(SEPARATED, "kept-arm")
    kern = Watching(product.pda, "<a>", compiled.product.executor)
    won: tuple[int, list[object]] = (3, ["v"])
    out: list[object] = []
    vars(Deferring)["_settle_arm"](kern, won, None, out)
    assert out == ["v"] and kern.pos == 3
    assert kern.state.owned.kept is won[1]


# ── a step's readings, and the lanes of the ones that die ──────────────


def test_a_step_reading_that_dies_is_revived_after_the_step() -> None:
    """vyx's later line: readings of the step die carrying lanes; each lane
    is recorded once under its reading, revived after the step, and the step
    leaves no reading registered. The model is Earley's."""
    compiled = vyx_view("lex", "deferring-lineage")
    product = model_product(compiled.codegen_grammar, compiled.product)
    text = "!R %a -:\\na\\nk= >"
    kern, model = watched(compiled, product, text)
    counts = kern.counts
    assert counts["lineage"] and counts["revived after step"], counts
    assert not counts["lineage, held already"], counts
    assert counts["steps"] and not counts["readings left"], counts
    assert not kern.state.set.readings
    assert model == earley(compiled, product, text)


def test_a_lane_is_recorded_under_its_reading_once() -> None:
    """A revived reading dying again brings the same lane back: the lineage
    holds it once. Another lane, alike in content, is another lineage."""
    compiled, product = built(SEPARATED, "lineage-once")
    kern = Watching(product.pda, "<a>", compiled.product.executor)
    reading = Strand(completed_side(3, []), (0,), ((),), ())
    lane: list[Park] = []
    lineage = vars(Deferring)["_lineage"]
    lineage(kern, reading, lane)
    lineage(kern, reading, lane)
    assert len(kern.state.set.lineages.waiting) == 1
    lineage(kern, reading, [])
    assert len(kern.state.set.lineages.waiting) == 2


def test_a_side_driven_outside_a_step_leaves_no_lineage() -> None:
    """B-2-66 on ``b;;;b``: a side no step drives dies carrying a lane; with
    no reading to revive from, it records no lineage, and both engines
    refuse the text."""
    compiled, product = built(RANKED_ARMS, "outside-step")
    text = "b;;;b"
    kern, got = watched(compiled, product, text)
    assert kern.counts["outside death"], kern.counts
    assert not kern.counts["outside death, lineage"], kern.counts
    assert isinstance(got, PdaFail)
    assert classify(compiled, product, text).kind == "DECLINED_REFUSED"


def test_a_merged_reading_lives_while_the_one_kept_does() -> None:
    """The lanes waiting on a merged reading's path are due once nothing goes
    on from it nor from the reading kept in its place, however often that one
    merged in turn."""
    compiled, product = built(SEPARATED, "merged-lives")
    kern = Watching(product.pda, "<a>", compiled.product.executor)
    lineages = kern.state.set.lineages
    gone, kept, last = (0, 1), (1, 0), (2,)
    waiting = Strand(completed_side(3, []), (0,), ((),), ())
    lineages.waiting.append((waiting, []))
    lineages.met += [(gone, kept), (kept, last)]
    survivor = Strand(completed_side(3, []), (*last, 1), ((), ()), ())
    beside = Strand(completed_side(3, []), (3,), ((),), ())
    whole = {(2,), (2, 1), (1,), kept, (0,), gone, (3,)}
    assert lineages.living([survivor, beside], 3) == whole
    assert lineages.living([], 3) == set()
    assert lineages.living([beside], 3) == {(3,)}


def test_a_set_on_one_side_leaves_no_stop_of_the_other_waiting() -> None:
    """Where every reading stands on one side of the set's own choice, a
    reading of the other side that merged into one of them no longer lives in
    it: its stops are due before the set settles. They are not once every
    reading has read the whole text; one that has not keeps them due."""
    compiled, product = built(SEPARATED, "one-side")
    kern = Watching(product.pda, "<a>", compiled.product.executor)
    lineages = kern.state.set.lineages
    lineages.met += [((1, 0), (0, 1)), ((0, 0), (0, 1))]
    behind, through = completed_side(2, []), completed_side(3, [])
    kept = Strand(behind, (0, 1), ((), ()), ())
    other = Strand(behind, (2,), ((),), ())
    done = Strand(through, (0, 1), ((), ()), ())
    mine, everyone = {(0,), (0, 1), (0, 0)}, {(0,), (0, 1), (0, 0), (1,), (1, 0)}
    assert lineages.living([kept], 3) == mine
    assert lineages.living([kept, other], 3) == {*everyone, (2,)}
    assert lineages.living([done], 3) == everyone
    assert lineages.living([kept, done], 3) == mine


def _around_witnesses(monkeypatch: pytest.MonkeyPatch) -> list[tuple[bool, bool]]:
    """Of every witness asked for: whether it was found, and whether the
    deferral holds the lanes, the arms' parks and the dead ones it did before."""
    seen: list[tuple[bool, bool]] = []
    witnessed = vars(liveset.LiveSet)["_witnessed"]

    def held(state: DeferralState) -> tuple[list[int], bool, int, int]:
        owned = state.owned
        dead = len(owned.dead), len(state.drained.dead)
        return list(state.lanes), owned.arm_parks is None, *dead

    def noted(self, last, stack, others):
        before = held(self.state)
        found = witnessed(self, last, stack, others)
        seen.append((found is not None, held(self.state) == before))
        return found

    monkeypatch.setattr(liveset.LiveSet, "_witnessed", noted)
    return seen


@pytest.mark.parametrize(
    ("source", "text", "asked"),
    [
        (
            'root ::= q? r* q*\nq ::= [b;]+ | "a" s* | "b"+\n'
            'r ::= [ab] "b"*\ns ::= [a;]* "b"\n',
            "a;;;aba",
            {False, True},
        ),
        (
            'root ::= q+\nq ::= s | r+ ";" | [a;]* r\nr ::= [ab]\ns ::= [b;]+\n',
            ";aba;",
            {True},
        ),
        (
            'root ::= q+\nq ::= s+ | r s* | s\nr ::= [a;]+\ns ::= "a"\n',
            "aaabbb",
            {False},
        ),
    ],
    ids=["lanes", "arms-parks", "dead-parks"],
)
def test_a_witness_leaves_the_deferral_as_it_was(
    monkeypatch: pytest.MonkeyPatch, source: str, text: str, asked: set[bool]
) -> None:
    """Found or not: a stop left in a lane would stand as untried, and one tried
    under the ways a witness takes is not dead for the readings that try all."""
    seen = _around_witnesses(monkeypatch)
    compiled, product = built(source, "witness-leaves")
    watched(compiled, product, text)
    assert {found for found, _same in seen} == asked
    assert all(same for _found, same in seen)


def test_a_witness_that_failed_early_is_found_later() -> None:
    """Its first drive leaves no untried stop behind for the second to meet."""
    source = (
        'root ::= q? r* q*\nq ::= [b;]+ | "a" s* | "b"+\n'
        'r ::= [ab] "b"*\ns ::= [a;]* "b"\n'
    )
    compiled, product = built(source, "witness-again")
    _kernel, model = watched(compiled, product, "a;;;aba")
    assert model == earley(compiled, product, "a;;;aba")
