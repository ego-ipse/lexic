"""Which engine each shape REACHES — asserted, so a witness cannot go quiet.

Three benchmark rows exist to hold three different routes to the gated engine,
and this file is what makes them witnesses rather than labels. Each is
left-recursive through a relay rule, which the fold does not read through:

* ``relay-fallback`` — the product's own whole-parse fallback. No island.
* ``relay-exact`` — an island whose width the continuation analysis proves,
  so the sub-parse runs once.
* ``relay-climb`` — an island whose width it cannot prove, so the window
  doubles from :data:`ISLAND_WINDOW` until the chart stops reaching past it.

The same three languages written directly (``start-fallback``,
``interior-exact``, ``interior-climb``) reach NO engine: the fold takes their
two recursive arms, and that is asserted here too.

A fourth witness, ``INTERIOR_DELEGATE``, is not a row: it holds the one route
no roster kernel takes — an island whose sub-parse delegates an interior rule.

A row named for an engine it no longer reaches is worse than no row: it reports
green while covering nothing. Every assertion here is therefore on a COUNTER
read at the call site, and every counter is proved non-zero somewhere in the
file — a reach test whose probe never fired would pass for the wrong reason.

The counters are patched where the CALLER binds them (``execution.island_parse``,
``products.earley_model``), not in the module that defines them: the defining
module's name is not the one the running code reads.
"""

from __future__ import annotations

import math
from collections import Counter

import pytest

import lexic.parsing.pda.runtime.islands as islands_mod
import lexic.parsing.pda.runtime.kernel.decisions as decisions_mod
import lexic.parsing.pda.runtime.kernel.driver as driver_mod
import lexic.parsing.pda.runtime.kernel.execution as execution_mod
import lexic.parsing.pda.runtime.matchers as matchers_mod
import lexic.parsing.products as products_mod
from lexic.compile import compile_text
from lexic.parsing.earley.kernel.loop.kernel import Kernel
from lexic.parsing.earley.resume import WindowKernel
from lexic.parsing.pda.compiler.program.flatten import FlatClone, all_clones
from lexic.parsing.pda.compiler.program.opcodes import BUILD_DISPATCH
from lexic.parsing.pda.core.errors import AttemptBoundary, ProbeFork
from lexic.parsing.pda.runtime.admission import Side
from lexic.parsing.pda.runtime.islands import ISLAND_WINDOW
from lexic.parsing.pda.runtime.kernel.kernel import KERNELS, kernel_for
from lexic.parsing.pda.runtime.kernel.verdicts import verdicts as verdicts_mod
from lexic.parsing.pda.runtime.kernel.verdicts.liveset import LiveSet
from lexic.parsing.products import model_product
from tests.parity_helpers import answers
from tests.unit.lexic.parsing.pda.runtime.kernel.verdicts.side_support import (
    span_tally,
)
from tools.benchmark.cases.engine_reach import INTERIOR_DELEGATE
from tools.benchmark.cases.grammars import BENCHES


@pytest.fixture(name="reach")
def reach_counts(monkeypatch) -> Counter[str]:
    """Count the engine-reach events of whatever parses inside the test.

    A ``Counter`` rather than a record: the lanes are all ints with the same
    meaning (how many times this happened, or for ``delegates`` the widest
    table seen), and naming the fixture function apart from the fixture keeps
    the test signatures free of a shadowed name.
    """
    counts: Counter[str] = Counter()
    real_parse = execution_mod.island_parse
    real_run = islands_mod.island_run
    real_grow = vars(WindowKernel)["grow"]
    real_earley = products_mod.earley_model
    real_delegated = vars(Kernel)["_complete_delegated"]

    def island_parse(tables, text, pos, name, policy):
        counts["islands"] += 1
        counts["exact"] += policy.window is not None
        return real_parse(tables, text, pos, name, policy)

    def island_run(tables, text, pos, width, delegates=None):
        counts["runs"] += 1
        counts["delegates"] = max(counts["delegates"], len(delegates or {}))
        return real_run(tables, text, pos, width, delegates)

    def grow(self, stop):
        counts["runs"] += 1  # a window, on the chart the last one left
        return real_grow(self, stop)

    def earley_model(*args, **kwargs):
        counts["earley"] += 1
        return real_earley(*args, **kwargs)

    def complete_delegated(self, end, it, payload):
        counts["delegated"] += 1
        return real_delegated(self, end, it, payload)

    monkeypatch.setattr(execution_mod, "island_parse", island_parse)
    monkeypatch.setattr(islands_mod, "island_run", island_run)
    monkeypatch.setattr(WindowKernel, "grow", grow)
    monkeypatch.setattr(products_mod, "earley_model", earley_model)
    monkeypatch.setattr(Kernel, "_complete_delegated", complete_delegated)
    return counts


def bench(name: str):
    """One roster row by name."""
    return next(b for b in BENCHES if b.name == name)


def test_the_initial_island_window_is_what_these_pins_assume():
    """``ISLAND_WINDOW`` is 256 — asserted as a LITERAL, beside the formula.

    :func:`climbs` derives its counts from the constant, which documents the
    relationship but CANNOT see the constant change: a wider window makes the
    climb rows climb less, and the derived pin quietly computes the smaller
    number and agrees with it. That is this item's own failure mode — a witness
    going quiet — reappearing inside the fix for it.

    So the constant is pinned here as a bare number. Change it and this fails
    first, at the thing that changed.
    """
    assert ISLAND_WINDOW == 256


def climbs(remaining: int) -> int:
    """Sub-parses a NON-exact island runs over ``remaining`` characters.

    The window starts at :data:`ISLAND_WINDOW` and doubles while the chart is
    still live at the edge, so the count is set by how many doublings it takes
    to cover what is left. Derived from the constant rather than written as an
    integer — with the constant itself pinned literally above, because a
    derived count alone would follow a widened window down in silence.
    """
    if remaining <= ISLAND_WINDOW:
        return 1
    return math.ceil(math.log2(remaining / ISLAND_WINDOW)) + 1


# ── the three rows ─────────────────────────────────────────────────────


def test_start_fallback_reaches_earley_without_an_island(reach):
    """The refused recursion is the START rule, so the whole document falls back.

    There is no enclosing clone to splice an island into, so the product
    catches the predictive failure and parses the document whole on the gated
    engine. This is the route no other row takes.
    """
    row = bench("relay-fallback")
    model = row.compiled.parse(row.corpus, cores=1)

    assert reach["earley"] == 1, "the product's fallback did not run"
    assert reach["islands"] == 0, "a fallback is not an island splice"
    assert model.to_text() == row.corpus


def test_interior_exact_islands_once_without_falling_back(reach):
    """A provable width means ONE sub-parse and no whole-document re-parse."""
    row = bench("relay-exact")
    model = row.compiled.parse(row.corpus, cores=1)

    assert reach["islands"] == 1
    assert reach["exact"] == 1, "the continuation analysis did not prove a width"
    assert reach["runs"] == 1, "an exact island must not re-parse at a second width"
    assert reach["earley"] == 0, "an island that answers must not fall back"
    assert model.to_text() == row.corpus


def test_interior_climb_doubles_its_window_and_still_answers(reach):
    """An unprovable width climbs, and the island answers without falling back.

    The island's alphabet contains its continuation's first character, so no
    exact width exists. Every proper prefix is followed by a character the tail
    refuses, so exactly one end composes and the climb terminates on an answer
    rather than on a refusal.
    """
    row = bench("relay-climb")
    model = row.compiled.parse(row.corpus, cores=1)

    assert reach["islands"] == 1
    assert reach["exact"] == 0, "this island must NOT be exact — it is the climb row"
    assert reach["runs"] >= 2, (
        "the sample no longer climbs at all — a corpus at or under "
        f"{ISLAND_WINDOW} chars is covered by the first window, and the count "
        "below would then pin 1 and pass while the row witnesses nothing"
    )
    assert reach["runs"] == climbs(len(row.corpus)), (
        f"{reach['runs']} sub-parses over {len(row.corpus)} chars; "
        f"the doubling from {ISLAND_WINDOW} predicts {climbs(len(row.corpus))}"
    )
    assert reach["earley"] == 0
    assert model.to_text() == row.corpus


def test_the_climb_count_tracks_the_document_not_a_constant(reach):
    """The row's OWN two samples climb different numbers of times.

    One size cannot tell a formula from a coincidence: at the corpus size the
    predicted count is small, and a wrong formula can match it by accident. The
    document-scale sample is the control, and the two must separate — if they
    ever stop separating, the pair has been resized into agreeing and this
    assertion says so before the counts are read.
    """
    row = bench("relay-climb")
    small = climbs(len(row.corpus))
    large = climbs(len(row.full))
    assert large > small, "the two samples do not separate — widen the pair"

    assert row.compiled.parse(row.full, cores=1).to_text() == row.full
    assert reach["runs"] == large, (
        f"{reach['runs']} sub-parses over {len(row.full)} chars, expected {large}"
    )
    assert reach["islands"] == 1
    assert reach["earley"] == 0


def test_every_engine_reach_row_asserts_a_live_counter():
    """The three rows exist on the roster, so the tests above are not vacuous.

    A reach test whose row has been renamed or dropped would otherwise fail as
    a lookup error somewhere less obvious.
    """
    names = {b.name for b in BENCHES}
    assert {"relay-fallback", "relay-exact", "relay-climb"} <= names
    assert {"start-fallback", "interior-exact", "interior-climb"} <= names


@pytest.mark.parametrize("name", ["start-fallback", "interior-exact", "interior-climb"])
def test_the_direct_rows_fold_their_two_recursive_arms(reach, name: str):
    """Written directly, the three languages run on the predictive path: the
    fold takes both recursive arms, so nothing islands and nothing falls back,
    and the model is the gated engine's."""
    row = bench(name)
    model = row.compiled.parse(row.corpus, cores=1)

    assert (reach["islands"], reach["earley"]) == (0, 0), dict(reach)
    assert model.to_text() == row.corpus
    for text in row.accepts:  # short enough to compare whole models
        predictive, gated = answers(row.source, f"engine-reach-direct-{name}", text)
        assert predictive == gated, text


# ── the delegating island, not a row ───────────────────────────────────


def test_interior_delegate_completes_its_interior_rule_through_a_delegate(reach):
    """The island's sub-parse carries a delegates table and USES it.

    Three counters, because each can go quiet on its own: the table can shrink
    to nothing when the interior rule stops clearing the delegation floor, a
    table can reach the kernel and never be consulted, and a delegated span
    can be consulted and still leave the model wrong.

    The word is ONE character on purpose. Whether ``word`` delegates is decided
    by its SHAPE — the ``+`` loop clears the floor — not by the span it matches,
    and a one-character word stays inside the language of the loop-free
    ``word ::= [c-z]`` too. So removing the loop leaves this document parsing
    and fails the test on the delegates table, which is the failure it exists
    to report, rather than on a document that no longer derives.
    """
    text = "w" + "a" * 32 + "\n"
    compiled = compile_text(INTERIOR_DELEGATE, cache_key="engine-reach-delegate")
    model = compiled.parse(text, cores=1)

    assert reach["delegates"] == 1, (
        f"the island's sub-parse carried a delegates table of {reach['delegates']} "
        "rules — `word` no longer delegates, and no document then reaches the "
        "delegated completion path"
    )
    assert reach["delegated"] == 1, (
        f"{reach['delegated']} delegated completions — the table reached "
        "island_run but the kernel never completed through it"
    )
    assert reach["islands"] == 1
    assert reach["runs"] == 1
    assert reach["earley"] == 0, "a delegating island that answers must not fall back"
    assert model.to_text() == text


# ── D: the counter-test, not a row ─────────────────────────────────────


_REFUSAL = """root ::= item tail
item ::= item [a-z] | [a-z]
tail ::= "zz\\n"
"""
"""A climbing island with two ends its reference can follow.

Not a benchmark row: what matters about it is a COUNT — how many sub-parses
the climb runs before the ends are settled — and a counter reads that exactly
where a timer only estimates it. The extent is settled on the predictive path,
by the boundary verdict over the two completions, not by the gated engine.
"""


def test_two_ends_after_a_climb_are_ranked_on_the_predictive_path(reach):
    """The island's alphabet includes the tail's own characters, so two ends
    compose. The climb runs to the document's size, and the verdict ranks the
    two completions there: the predictive answer is the gated engine's model,
    with no fallback."""
    # Sized like `relay-climb`: several doublings, so the row keeps
    # climbing even if the initial window widens once.
    text = "q" * 2400 + "zz\n"
    compiled = compile_text(_REFUSAL, cache_key="engine-reach-refusal")
    model = compiled.parse(text, cores=1)

    assert reach["islands"] == 1
    assert reach["runs"] == climbs(len(text)), (
        f"{reach['runs']} sub-parses over {len(text)} chars, "
        f"expected {climbs(len(text))}"
    )
    assert reach["earley"] == 0, "the extent fell back to the gated engine"
    assert model.to_text() == text
    short = "q" * 40 + "zz\n"  # the model is as deep as the text: compared short
    predictive, gated = answers(_REFUSAL, "engine-reach-refusal", short)
    assert predictive == gated


# ── a both-viable boundary settled on the predictive path ──────────────

SPLIT_RUN = 'root ::= x+ [a;]* y* | z*\nx ::= "a"\ny ::= [a;]+ z*\nz ::= "b"*\n'
"""Fuzz grammar B-3-66: inside a reading of ``x+``'s live set, ``[a;]*``
meets a boundary taking and stopping are both viable at. No loop defers."""

SPLIT_CHECK = (
    'root ::= x [ab] y+ | "a"*\nx ::= ";"+ "a"+ | y* "ab"*\n'
    'y ::= [a;] | "ab"? [ab]* z | "ab" z* [a;]+\nz ::= [ab]+\n'
)
"""Fuzz grammar B-3-188: an audit's span check over ``y`` forks at a loop
boundary inside the check. No loop defers."""


def _raise_boundary(_kernel, _arm, _i, _pos, both: AttemptBoundary) -> int:
    """The terminal boundary standing wherever it is met."""
    raise both


def _refuse_check_fork(kernel, _sides: list[Side]) -> None:
    """A fork inside a span check refused, as a sub-run no side can settle."""
    raise ProbeFork(f"probe side: inside a span check at {kernel.pos}", kernel.pos)


def _predictive(source: str, key: str, text: str):
    """``source`` compiled with a program that defers nothing, the kernel the
    parse of ``text`` runs, and both engines' answers on it."""
    compiled = compile_text(source, cache_key=key)
    product = model_product(compiled.codegen_grammar, compiled.product)
    assert product.pda.program.deferral is None
    kernel = kernel_for(product.pda, text, KERNELS)
    assert kernel in (KERNELS.plain, KERNELS.nesting)
    return compiled, product, kernel, answers(source, key, text)


def test_a_boundary_in_a_reading_splits_and_answers_without_the_gated_engine(
    reach, monkeypatch
):
    """The terminal boundary inside a reading splits into one side per end
    instead of standing: the predictive parse answers with the gated
    engine's model and never reaches it. Standing there, with no witness to
    settle the set instead, it falls back."""
    text = "aaa"
    compiled, product, kernel, (predictive, gated) = _predictive(
        SPLIT_RUN, "engine-reach-split-run", text
    )
    assert predictive == gated
    assert compiled.parse(text, cores=1).to_text() == text
    assert reach["earley"] == 0, "the split fell back to the gated engine"
    with pytest.MonkeyPatch.context() as standing:
        standing.setattr(verdicts_mod.Verdicts, "_span_both", _raise_boundary)
        standing.setattr(LiveSet, "_witnessed", lambda *_asked: None)
        compiled.parse(text, cores=1)
    assert reach["earley"] == 1
    tally, _answer = span_tally(
        kernel, product.pda, compiled.product.executor, text, monkeypatch
    )
    assert tally["split", False] and not tally["split", True], tally


def test_a_fork_in_a_span_check_settles_at_the_check_without_the_gated_engine(
    reach, monkeypatch
):
    """A loop boundary forks inside an audit's span check: each carving is
    driven to the cut text's end and settles at the check's floor, so the
    check answers and the predictive parse is the gated engine's model,
    never reaching it. Refusing that fork, it falls back."""
    text = "b;;b"
    compiled, product, kernel, (predictive, gated) = _predictive(
        SPLIT_CHECK, "engine-reach-split-check", text
    )
    assert predictive == gated
    assert compiled.parse(text, cores=1).to_text() == text
    assert reach["earley"] == 0, "the span check fell back to the gated engine"
    with pytest.MonkeyPatch.context() as refused:
        refused.setattr(decisions_mod.Attempting, "_spanned_set", _refuse_check_fork)
        compiled.parse(text, cores=1)
    assert reach["earley"] == 1
    tally, _answer = span_tally(
        kernel, product.pda, compiled.product.executor, text, monkeypatch
    )
    assert tally["floor", True], tally
    assert not tally["split", False] and not tally["split", True], tally


# ── the window-gated pass-through dispatch ──────────────────────────────


WIDE_ROWS = {"gbnf-meta": 16, "abnf-meta": 6, "markdown": 2}
"""Roster rows converting a wide alternation, and how many clones each does.

Counted in the FINAL program. The same rows count the same at convert time;
`vyx` converts 48 there and **none here**, because those clones are not
reachable in the program that ships — a count is a fact about a moment in the
pipeline, and this one names its moment.
"""

WIDE_HOPS = {"markdown": 2_088, "abnf-meta": 1_552, "gbnf-meta": 984}
"""Wide dispatch hops each row takes on its full sample, at cores=1.

A hop is one CHASE STEP, not one entry, and ONE parse at cores=1 is the
measurement — a counter left installed across a second parse doubles these
without saying so.
"""


def wide_dispatch_clones(compiled) -> int:
    """Wide-selecting dispatch clones reachable in the final program (none
    where the start rule is islanded, and so no clone)."""
    product = model_product(compiled.codegen_grammar, compiled.product)
    start = product.pda.program.start
    return sum(
        1
        for one in all_clones([start] if isinstance(start, FlatClone) else [])
        if one.wide_selectors is not None and one.mode == BUILD_DISPATCH
    )


def wide_hops(row, text: str) -> int:
    """Wide dispatch hops one parse takes, counted at BOTH call-site bindings."""
    real = matchers_mod.chase_dispatch
    seen = [0]

    def counted(clone, text_, pos):
        if clone.mode == BUILD_DISPATCH and clone.wide_selectors is not None:
            seen[0] += 1
        return real(clone, text_, pos)

    matchers_mod.chase_dispatch = counted
    driver_mod.chase_dispatch = counted
    try:
        row.compiled.parse(text, cores=1)
    finally:
        matchers_mod.chase_dispatch = real
        driver_mod.chase_dispatch = real
    return seen[0]


@pytest.mark.parametrize("name", sorted(WIDE_ROWS))
def test_the_rows_that_convert_a_wide_alternation_convert_the_same_number(name):
    """The clone pin, with its moment named in `WIDE_ROWS`."""
    assert wide_dispatch_clones(bench(name).compiled) == WIDE_ROWS[name]


def test_no_row_outside_those_three_converts_a_wide_clone():
    """The other sixteen rows' programs carry no wide dispatch at all.

    Asserted rather than assumed: the rewrite's blast radius IS this set, and
    a grammar drifting into it would change a program nobody was watching.
    """
    strayed = {
        row.name: wide_dispatch_clones(row.compiled)
        for row in BENCHES
        if row.name not in WIDE_ROWS and wide_dispatch_clones(row.compiled)
    }

    assert not strayed, f"a row outside the three now converts: {strayed}"


@pytest.mark.parametrize("name", sorted(WIDE_HOPS))
def test_each_converting_row_takes_the_hops_it_takes(name):
    """The firing pin, read at the hop — a different event from an entry."""
    assert wide_hops(bench(name), bench(name).full) == WIDE_HOPS[name]


def test_vyx_takes_no_wide_hop_on_either_of_its_documents():
    """A fact about vyx's DOCUMENTS, not a property of its grammar.

    vyx converts wide clones at bake that its shipped program does not reach,
    so nothing it parses takes a wide hop. Said as a document fact because
    another document under the same grammar need not agree.
    """
    row = bench("vyx")

    assert wide_hops(row, row.corpus) == 0
    assert wide_hops(row, row.full) == 0
