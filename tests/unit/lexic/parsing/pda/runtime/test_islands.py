"""Tests for lexic.parsing.pda.runtime.islands — the island sub-parse + splice.

Shed from :class:`~lexic.parsing.pda.runtime.kernel.kernel.PdaKernel` as free functions
(Task 2b): a windowed Earley sub-parse over a small real grammar, driven
through the module's three public entry points directly. The functions are
already covered end-to-end by the ``pda_model`` parity/fallback suites, so
this file targets the function-level contracts (return shapes, the two
``PdaFail`` messages) rather than exhaustive behavior.

``island_derivation``'s ``PdaFail`` ("no derivation") path needs a completion
that decodes to an empty derivation stream — an internal engine-decode edge
case with no clean direct fixture; it stays uncovered here and relies on the
``pda_model`` integration suites, per the plan's guidance not to force a
brittle fixture.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from unittest.mock import Mock

import pytest

from lexic.compile import compile_from_path, compile_text
from lexic.exceptions import FieldValidationError, UnsupportedConstructError
from lexic.generate import generate
from lexic.ir import (
    IrAlternation,
    IrAst,
    IrItem,
    IrLiteral,
    IrRule,
    IrRuleRef,
    IrSeq,
    IrSequence,
)
from lexic.model import GrammarModel
from lexic.parsing import ParseConfig
from lexic.parsing.earley.kernel.forest.forest import ParseTree
from lexic.parsing.earley.kernel.forest.support.readout import longest_start_completion
from lexic.parsing.earley.kernel.loop.kernel import Kernel
from lexic.parsing.earley.kernel.tables.builder import compile_tables
from lexic.parsing.earley.kernel.tables.records import ParserTables
from lexic.parsing.earley.normalize import normalize
from lexic.parsing.earley.resume import WindowKernel
from lexic.parsing.lift import lift_optional_nullables
from lexic.parsing.pda.analysis.gates.windows import MORE, Pref
from lexic.parsing.pda.analysis.predicates import rule_alphabets
from lexic.parsing.pda.compiler.clones import compile_clones
from lexic.parsing.pda.core.charsets import CharSet
from lexic.parsing.pda.core.errors import IslandRefusal, PdaFail, ProbeFork
from lexic.parsing.pda.runtime import islands
from lexic.parsing.pda.runtime.islands import (
    ISLAND_WINDOW,
    Extent,
    IslandEnds,
    IslandPolicy,
    bounded_window,
    island_derivation,
    island_parse,
    island_run,
    island_value,
)
from lexic.parsing.product.tree import EMPTY_RESULT, Completed, ProductExecutor
from lexic.parsing.products import model_product
from tests.paths import GROUND_TRUTH

# ── island_run ────────────────────────────────────────────────────────


def _window(tables, text: str) -> tuple[WindowKernel, tuple[int, int] | None]:
    """One window over the whole of ``text``, and its longest completion."""
    kern = island_run(tables, text, 0, len(text))
    return kern, longest_start_completion(kern)


def test_island_run_returns_kernel_item_and_end_on_match(digit_grammar: IrAst):
    """A matching window returns the kernel and (accepting_item, end)."""
    tables = compile_tables(digit_grammar)
    kern, best = _window(tables, "5")
    assert isinstance(kern, Kernel)
    assert best is not None
    item, end = best
    assert isinstance(item, int)
    assert end == 1


def test_island_run_returns_none_when_the_start_rule_never_completes(
    digit_grammar: IrAst,
):
    """A window the start rule can't match returns the kernel and no completion."""
    tables = compile_tables(digit_grammar)
    kern, best = _window(tables, "x")
    assert isinstance(kern, Kernel)
    assert best is None


def test_island_run_finds_the_longest_origin_zero_completion(sss_grammar: IrAst):
    """``s = s s / 'a'`` over 'aaa' completes at end=3, not a shorter prefix."""
    tables = compile_tables(sss_grammar)
    _, best = _window(tables, "aaa")
    assert best is not None
    _, end = best
    assert end == 3


# ── island_parse ──────────────────────────────────────────────────────


def test_island_parse_happy_path_returns_tree_and_end(digit_grammar: IrAst):
    """The common case: a matching window decodes to (tree, consumed_len)."""
    tables = compile_tables(digit_grammar)
    tree, end, _value = island_parse(tables, "5", 0, "digit")
    assert isinstance(tree, ParseTree)
    assert tree.symbol == "digit"
    assert end == 1


def test_island_parse_starts_from_the_given_position(digit_grammar: IrAst):
    """The window opens at pos, not at the start of text."""
    tables = compile_tables(digit_grammar)
    tree, end, _value = island_parse(tables, "x5", 1, "digit")
    assert isinstance(tree, ParseTree)
    assert end == 1


def test_island_parse_raises_pda_fail_with_position_on_no_match(digit_grammar: IrAst):
    """No completion anywhere in the window raises PdaFail naming the position."""
    tables = compile_tables(digit_grammar)
    with pytest.raises(PdaFail, match=r"island 'digit': no match at 0"):
        island_parse(tables, "x", 0, "digit")


def _cross_span_tables():
    """``x ::= "a" | "ab"`` — an arm choice whose arms span different ends."""
    x = IrRule(
        "x",
        IrAlternation(
            IrSequence(IrItem(IrLiteral("a"))),
            IrSequence(IrItem(IrLiteral("ab"))),
        ),
    )
    return compile_tables(IrAst(rules=IrSeq(x), start="x"))


def test_island_parse_bails_when_a_shorter_end_could_compose():
    """A second completion end whose next char the continuation accepts is a
    cross-span arm choice the seam cannot settle. It is UNDECIDABLE, not a
    miss (``ProbeFork``), so no enclosing attempt reads it as the island
    failing; the message names both ends."""
    policy = IslandPolicy(follow=CharSet(frozenset("b")))
    with pytest.raises(ProbeFork, match=r"arm choice spans two ends \(1, 2\)"):
        island_parse(_cross_span_tables(), "abc", 0, "x", policy)


def test_two_followable_ends_carry_both_completions() -> None:
    """The island does not choose between two followable ends itself: it
    raises them as ``IslandEnds`` — a ``ProbeFork`` wherever no verdict reads
    it — carrying both completions, shorter first, for the verdict that can."""
    policy = IslandPolicy(follow=CharSet(frozenset("b")))
    with pytest.raises(IslandEnds) as raised:
        island_parse(_cross_span_tables(), "abc", 0, "x", policy)
    assert raised.value.name == "x"
    assert [end for _tree, end, _value in raised.value.ends] == [1, 2]
    assert all(isinstance(tree, ParseTree) for tree, _end, _value in raised.value.ends)


def test_island_parse_commits_longest_when_the_shorter_cannot_compose():
    """A shorter end whose next char the continuation refuses is no
    alternative — longest-match stays the defined answer."""
    policy = IslandPolicy(follow=CharSet(frozenset("z")))
    tree, end, _value = island_parse(_cross_span_tables(), "abc", 0, "x", policy)
    assert isinstance(tree, ParseTree)
    assert end == 2


def test_island_parse_without_follow_keeps_plain_longest_match():
    """No continuation evidence (the direct-call seam) — legacy longest-match."""
    tree, end, _value = island_parse(_cross_span_tables(), "abc", 0, "x")
    assert isinstance(tree, ParseTree)
    assert end == 2


def test_island_parse_without_follow_never_scans_its_shorter_ends(monkeypatch):
    """With no continuation evidence no shorter end can be told apart, so the
    island answers longest-match without listing its completion ends: two
    ends, ``a`` and ``ab``, and the scan never runs."""

    def scanned(_kern):
        raise AssertionError("listed the completion ends with no continuation")

    monkeypatch.setattr(islands, "start_completion_ends", scanned)
    _tree, end, _value = island_parse(_cross_span_tables(), "abc", 0, "x")
    assert end == 2


def cut_literal_tables():
    """``x ::= pre "b" | pre "bcd"`` with ``pre ::= "a" pre | "a"`` — a long arm
    whose literal a window edge can fall inside."""
    pre = IrRule(
        "pre",
        IrAlternation(
            IrSequence(IrItem(IrLiteral("a")), IrItem(IrRuleRef("pre"))),
            IrSequence(IrItem(IrLiteral("a"))),
        ),
    )
    x = IrRule(
        "x",
        IrAlternation(
            IrSequence(IrItem(IrRuleRef("pre")), IrItem(IrLiteral("b"))),
            IrSequence(IrItem(IrRuleRef("pre")), IrItem(IrLiteral("bcd"))),
        ),
    )
    return compile_tables(IrAst(rules=IrSeq(x, pre), start="x"))


def test_island_parse_grows_past_a_window_cut_multi_char_literal():
    """A multi-char literal across the window's stop is read past it — the
    window carries the longest literal's reach — so it lands beyond the stop,
    the chart reaches past it, and the window grows. Read short, it would file
    nothing and the island would splice a truncated longest match (the short
    arm's end, not the long arm's)."""
    tables = cut_literal_tables()
    text = "a" * (ISLAND_WINDOW - 2) + "bcd"
    tree, end, _value = island_parse(tables, text, 0, "x")
    assert isinstance(tree, ParseTree)
    assert end == len(text)


def test_island_parse_resolves_an_ambiguous_completion_via_island_derivation(
    sss_grammar: IrAst,
):
    """'aaa' under ``s = s s / 'a'`` is genuinely ambiguous (Catalan C_2) —
    the FastTree fast path misses, so island_parse falls through to
    island_derivation for the first derivation. Exercises both functions.

    Under a take-the-first resolver, because taking a derivation from several
    is the behaviour being exercised and the default now refuses it.
    """
    tables = compile_tables(sss_grammar)
    tree, end, _value = island_parse(
        tables,
        "aaa",
        0,
        "s",
        IslandPolicy(config=ParseConfig(resolve=lambda first, other: first)),
    )
    assert isinstance(tree, ParseTree)
    assert end == 3


SAME_BOUNDARY = 'root ::= s\ns ::= p | q\np ::= "a"\nq ::= "a"\n'
"""Two arms of ``s`` over the same text at the same boundaries: an arm choice,
which no decider settles."""


def test_island_parse_refuses_derivations_that_mean_different_things():
    """A silently chosen derivation is a wrong answer where an error is available.

    An island is the ONE site where the model path chooses — everywhere else it
    is predictive and produces one derivation by construction — and the choice
    is invisible to the round-trip invariant, because ``to_text()`` reproduces
    the input for whichever derivation was taken.
    """
    compiled = compile_text(SAME_BOUNDARY, cache_key="island-same-boundary")
    tables = compile_tables(compiled.codegen_grammar)
    with pytest.raises(UnsupportedConstructError, match="mean different things"):
        island_parse(tables, "a", 0, "s", IslandPolicy(executor=compiled.executor))


ROOT_PRODUCTIONS = 'root ::= p | q\np ::= "a"\nq ::= "a"\n'
"""Two productions of the island's own start rule over one text: siblings at
its kept end, not an arm choice under one of them."""


def test_island_parse_refuses_two_productions_at_an_end_short_of_the_window():
    """The window runs past ``a``, so the productions completing there are not
    the whole window's: both are still compared, and they mean two things."""
    compiled = compile_text(ROOT_PRODUCTIONS, cache_key="island-root-productions")
    tables = compile_tables(compiled.codegen_grammar)
    with pytest.raises(UnsupportedConstructError, match="mean different things"):
        island_parse(tables, "a;", 0, "root", IslandPolicy(executor=compiled.executor))


def test_island_parse_decides_a_grouping_rather_than_refusing(sss_compiled):
    """``s ::= s s`` groups ``aaa`` two ways, split at different boundaries:
    the decider keeps the first slot longest, so the island answers."""
    tables = compile_tables(sss_compiled.codegen_grammar)
    tree, end, _value = island_parse(
        tables, "aaa", 0, "s", IslandPolicy(executor=sss_compiled.executor)
    )
    assert isinstance(tree, ParseTree)
    assert end == 3


def test_island_parse_allows_derivations_that_mean_the_same_thing() -> None:
    """An inline group like ``([0-9] | [1-9] [0-9]*)`` carves a single digit two
    ways and folds to one model both times — the arms never materialise a class.

    Refusing that refuses ``{"a":1}`` for a difference nothing downstream can
    observe, which is why the check is on values and not on derivation count.
    """
    compiled = compile_text(
        'root ::= number\nnumber ::= ("-"? ([0-9] | [1-9] [0-9]{0,15}))',
        cache_key="inline-ambiguous",
    )
    ready = normalize(lift_optional_nullables(compiled.codegen_grammar))
    tables = compile_tables(ready)
    tree, end, _value = island_parse(
        tables, "5", 0, "number", IslandPolicy(executor=compiled.executor)
    )
    assert isinstance(tree, ParseTree)
    assert end == 1


def test_the_fast_path_declining_is_not_by_itself_ambiguity(sss_grammar: IrAst):
    """The refusal asks the derivation STREAM, not ``isinstance``.

    ``FastTree`` also declines when a key packs several families or the root has
    many productions, so reading its miss as "ambiguous" refused ordinary input
    — 46 tests, including ``{"a":1}``. An unambiguous island whose fast path
    misses must still parse under the default.
    """
    tables = compile_tables(sss_grammar)
    tree, end, _value = island_parse(tables, "a", 0, "s")
    assert isinstance(tree, ParseTree)
    assert end == 1


# ── island_derivation ─────────────────────────────────────────────────


def test_island_derivation_returns_the_first_derivation(sss_grammar: IrAst):
    """Given an ambiguous completion's kernel/item/end, decodes one tree."""
    tables = compile_tables(sss_grammar)
    kern, best = _window(tables, "aaa")
    assert best is not None
    item, end = best
    tree, _value = island_derivation(kern, item, end, "s")
    assert isinstance(tree, ParseTree)
    assert tree.symbol == "s"


# ── island_value — the splice fail-soft guard ─────────────────────────


def test_island_value_passes_the_computed_value_through():
    """A clean fold/reduce step returns its value untouched."""
    assert island_value(lambda: "model", "r", 7) == "model"


def test_island_value_reroutes_a_lexic_error_to_pdafail():
    """A library error from the fold (a window-truncated valid-prefix
    mis-parse — e.g. an unknown symbol) becomes PdaFail, cause preserved,
    so the Earley completion takes over as the authority."""

    def _refuse() -> str:
        raise UnsupportedConstructError("notation: unknown symbol 'IrQuan'")

    with pytest.raises(PdaFail) as err:
        island_value(_refuse, "arglist", 12)
    assert "arglist" in str(err.value) and "12" in str(err.value)
    assert isinstance(err.value.__cause__, UnsupportedConstructError)


def test_island_value_reroutes_field_validation_errors_too():
    """The whole LexicError vocabulary reroutes, not just the parse error."""

    def _refuse() -> str:
        raise FieldValidationError("field 'x': out of class")

    with pytest.raises(PdaFail):
        island_value(_refuse, "r", 0)


def test_island_value_lets_non_library_exceptions_surface():
    """An authored-constructor bug (non-LexicError) is NOT muted."""

    def _boom() -> str:
        raise RuntimeError("authored ctor bug")

    with pytest.raises(RuntimeError):
        island_value(_boom, "r", 0)


# ── ambiguity is a property of the FOREST, not of the first two derivations ──


def _vyx_span(seed: int):
    """A vyx parse whose forest holds >2 derivations, and its kernel."""
    compiled = compile_from_path(GROUND_TRUTH / "vyx.gbnf")
    product = model_product(compiled.codegen_grammar, compiled.product)
    rules = {r.name: r for r in compiled.grammar.rules}
    text = generate(
        compiled.grammar.start, rules, rng=random.Random(seed), max_depth=12
    )
    kern = Kernel(product.tables, text).run()
    best = longest_start_completion(kern)
    assert best is not None
    return compiled, kern, best


@pytest.mark.parametrize("seed", [79, 108])
def test_a_decided_split_past_the_second_derivation_is_accepted(seed):
    """PORTED, opposite expectation: these two are SPLIT class, and splits decide.

    They were the witnesses that ambiguity past the second derivation is still
    ambiguity — derivations [0] and [1] agree and a later one does not, which
    the two-derivation sample could not see. That machinery is unchanged and
    still exercised by the arm-class case below.

    What changed is the classification: both seeds carry ONLY split-class points
    (0 arm-class, verified), and a split now has a defined answer — the first
    slot owns the text. Refusing it would refuse a question the engine can
    answer, and RFC 8259's own shape is ambiguous, so that refusal is not
    available. The engines agree on these inputs; nothing is left to refuse.
    """
    compiled, kern, best = _vyx_span(seed)
    item, end = best
    tree, value = island_derivation(
        kern, item, end, "vyx", policy=IslandPolicy(executor=compiled.executor)
    )

    assert isinstance(tree, ParseTree)
    assert value is not None, "the settle step built a value and must hand it back"


def test_generated_quantifier_arms_past_the_second_derivation_are_splits():
    """Raw helper-arm ids are not authored choices, even on later derivations.

    This test formerly called these points arm-class because normalisation gave
    the two states of one ``__rep_*`` helper different arm ids. That applies an
    implementation identity where the invariant requires authored structure.
    Both states belong to one quantified item, so the leftmost split policy
    decides them and the model path must not refuse.
    """
    compiled, kern, best = _vyx_span(146)
    item, end = best
    tree, value = island_derivation(
        kern, item, end, "vyx", policy=IslandPolicy(executor=compiled.executor)
    )

    assert isinstance(tree, ParseTree)
    assert value is not None, "the settle step built a value and must hand it back"


class _CountingExecutor(ProductExecutor):
    """A real ProductExecutor whose splice/splice_replay return fixed
    results in order, instead of completing through a routine table.

    ``different_meaning`` calls ``replay`` for both the baseline (via
    ``remembered``) and each alternate sibling, so a two-derivation span
    drives exactly two calls — the fixture controls both answers directly
    rather than depending on what a real grammar happens to build.
    """

    __slots__ = ("_at", "_results")

    def __init__(self, results):
        super().__init__({})
        self._results = list(results)
        self._at = 0

    def _next(self):
        value = self._results[min(self._at, len(self._results) - 1)]
        self._at += 1
        return value

    def splice(self, root):
        del root
        return self._next()

    def splice_replay(self, root, results):
        del root, results
        return self._next()


def test_an_empty_derivation_against_a_real_none_value_refuses_as_ambiguous():
    """EmptyResult and Completed(None) are DIFFERENT types under same_value's
    first check, so a two-derivation span where one means "produced nothing"
    and the other means "produced a real None" refuses — the one behaviour
    change a round-trip corpus cannot observe, because to_text() reproduces
    the input for either derivation."""
    compiled = compile_text(SAME_BOUNDARY, cache_key="island-same-boundary")
    tables = compile_tables(compiled.codegen_grammar)
    kern, best = _window(tables, "a")
    assert best is not None
    item, end = best
    executor = _CountingExecutor([EMPTY_RESULT, Completed(None)])
    with pytest.raises(UnsupportedConstructError, match="mean different things"):
        island_derivation(kern, item, end, "s", policy=IslandPolicy(executor=executor))


def test_two_derivations_both_meaning_none_settle_as_one_meaning(sss_grammar: IrAst):
    """The twin case: a real None built twice is still ONE value, not two —
    a present Python None is not an absence, and same_value must not refuse
    two derivations that agree on it."""
    tables = compile_tables(sss_grammar)
    kern, best = _window(tables, "aaa")
    assert best is not None
    item, end = best
    executor = _CountingExecutor([Completed(None), Completed(None)])
    tree, _value = island_derivation(
        kern, item, end, "s", policy=IslandPolicy(executor=executor)
    )
    assert isinstance(tree, ParseTree)


def test_authored_arm_past_the_second_derivation_still_refuses():
    """Seed 266 reaches two authored ``body-line`` arms, not helper states."""
    compiled, kern, best = _vyx_span(266)
    item, end = best
    with pytest.raises(UnsupportedConstructError):
        island_derivation(
            kern, item, end, "vyx", policy=IslandPolicy(executor=compiled.executor)
        )


# ── an island whose value is its matched text reads it off the text ─────

OWN_TEXT = (
    "root ::= word tail\n"
    'word ::= [a-z]+ | [a-z]* "_" [a-z_]*\n'
    'tail ::= ("_" | [a-z])*\n'
)
"""``word`` is its matched text whichever arm, and whichever ``_``, derives it."""

NO_TREE = Mock(side_effect=AssertionError("a derivation was built"))


def _own_text(name: str) -> tuple[ParserTables, ProductExecutor]:
    """Rule ``name``'s island tables over :data:`OWN_TEXT`, and what completes it."""
    compiled = compile_text(OWN_TEXT, cache_key="island-own-text")
    product = model_product(compiled.codegen_grammar, compiled.product)
    return product.pda.island_tables(name), compiled.product.executor


@pytest.mark.parametrize("text", ["ab", "a_b", "a_b_", "xa_b_c"])
def test_an_own_text_island_completes_without_a_derivation(monkeypatch, text) -> None:
    """No tree is built, and the value is the one the tree would have built."""
    tables, executor = _own_text("word")
    pos = text.startswith("x")
    kern = Kernel(tables, text[pos:]).run()
    best = longest_start_completion(kern)
    assert best is not None
    built, _value = island_derivation(kern, *best, "word")
    expected = executor.splice(built)
    monkeypatch.setattr(islands, "FastTree", NO_TREE)
    monkeypatch.setattr(islands, "island_derivation", NO_TREE)
    tree, end, value = island_parse(
        tables, text, int(pos), "word", IslandPolicy(executor=executor)
    )
    assert (value, end) == (expected, len(text) - pos)
    assert executor.splice(tree) == expected


def test_every_end_of_an_own_text_island_carries_its_own_slice(monkeypatch) -> None:
    """Several followable ends are each their own span of the text."""
    tables, executor = _own_text("word")
    policy = IslandPolicy(executor=executor, follow=CharSet(frozenset("b_")))
    monkeypatch.setattr(islands, "FastTree", NO_TREE)
    with pytest.raises(IslandEnds) as raised:
        island_parse(tables, "a_b_", 0, "word", policy)
    assert [(end, value) for _tree, end, value in raised.value.ends] == [
        (end, executor.matched_value("word", "a_b_"[:end])) for end in (1, 2, 3, 4)
    ]


def test_an_island_with_an_interior_still_builds_its_derivation(monkeypatch) -> None:
    """``root`` captures two rules, so its value is not its text."""
    tables, executor = _own_text("root")
    monkeypatch.setattr(islands, "FastTree", NO_TREE)
    with pytest.raises(AssertionError, match="a derivation was built"):
        island_parse(tables, "a", 0, "root", IslandPolicy(executor=executor))


# ── the window climb stops at the first window that refuses ─────────────

_CLIMB_HOST = (
    "root ::= head inner tail\n"
    'head ::= "<"\n'
    'tail ::= ">"\n'
    "inner ::= expr\n"
    "expr ::= step op term | term\n"
    "step ::= expr\n"
    "term ::= [a-z]\n"
    'op ::= "+"\n'
)
"""A left-recursive island inside a delimited host — the shape whose climb
doubles. `expr`'s own FOLLOW holds the operator, so every completion but the
first has a shorter one the continuation accepts.

The recursion goes through `step` rather than directly, because DIRECT left
recursion no longer islands — the fold rewrites it into a loop and builds the
model back (:mod:`lexic.parsing.pda.compiler.descent.leftrec.rewrite`). The fold does
not take indirect recursion, so this still reaches the island seam, which is
what these tests are about."""


def _watched_widths(parse: Callable[[], object]) -> list[int]:
    """Every window width an island opens or grows to while ``parse`` runs."""
    widths: list[int] = []
    real_run, real_grow = islands.island_run, WindowKernel.grow

    def opened(tables, text, pos, width, delegates=None):
        """Record the first width, then open the window."""
        widths.append(width)
        return real_run(tables, text, pos, width, delegates)

    def grown(self: WindowKernel, stop: int) -> None:
        """Record the next width, then grow the window to it."""
        widths.append(stop)
        real_grow(self, stop)

    islands.island_run = opened
    WindowKernel.grow = grown
    try:
        parse()
    finally:
        islands.island_run = real_run
        WindowKernel.grow = real_grow
    return widths


def _windows(source: str, text: str, key: str) -> list[int]:
    """Every island window width the production seam opens for one parse."""
    compiled = compile_text(source, cache_key=key)
    return _watched_widths(lambda: compiled.parse(text, cores=1))


def test_an_island_that_cannot_settle_answers_at_the_first_window():
    """The answer the climb used to reach last is reached first — once.

    Completion ends only accumulate, so the answer at any width is the answer
    at every wider one, and the climb was re-deriving it four more times over
    a document that never had a different one to give.

    That first window is now the EXACT one rather than the 256-character
    floor: ``expr`` derives ``[a-z+]`` and its reference is followed by
    ``>``, which it cannot hold, so its extent is bounded by the first ``>``
    and one sub-parse at that width settles it. The trade is stated rather
    than hidden — an island that ends up REFUSING now parses to its bound
    instead of stopping at 256, which is more work than the floor was. It is
    bounded work, and it precedes a whole-document Earley fallback that
    dwarfs it; a climbing window would have reached the same width anyway,
    five parses later.
    """
    terms = 3 * ISLAND_WINDOW  # two characters each, so the input doubles twice
    text = (
        "<" + "+".join("abcdefghijklmnopqrstuvwxyz"[n % 26] for n in range(terms)) + ">"
    )
    assert len(text) > 4 * ISLAND_WINDOW, "the input must be wide enough to double"

    widths = _windows(_CLIMB_HOST, text, "climb-refuses")

    assert len(widths) == 1, f"the climb doubled past its answer: {widths}"
    assert widths[0] == text.index(">") - 1, "not the exact bound"


def test_an_island_that_settles_still_settles():
    """One completion, no shorter alternative, no refusal — and a parse."""
    compiled = compile_text(_CLIMB_HOST, cache_key="climb-settles")

    model = compiled.parse("<a>", cores=1)

    assert model.to_text() == "<a>"


def test_the_climb_still_grows_when_nothing_refuses():
    """The doubling is not removed — only the re-derivation of a refusal.

    A window narrower than the island, with a continuation no shorter end
    composes with, must still widen until the island fits.
    """
    tables = compile_tables(
        IrAst(
            rules=IrSeq(
                IrRule(
                    "x",
                    IrAlternation(
                        IrSequence(IrItem(IrRuleRef("x")), IrItem(IrLiteral("a"))),
                        IrSequence(IrItem(IrLiteral("a"))),
                    ),
                )
            ),
            start="x",
        )
    )
    text = "a" * (ISLAND_WINDOW * 2)
    got: list[int] = []
    widths = _watched_widths(
        lambda: got.append(island_parse(tables, text, 0, "x", IslandPolicy())[1])
    )

    assert got == [len(text)]
    assert widths == [ISLAND_WINDOW, ISLAND_WINDOW * 2], widths


# ── the exact window: one sub-parse where the continuation bounds the island ──


def test_bounded_window_reaches_the_first_continuation_character():
    """The scan's whole contract: the distance to the first one, from ``pos``."""
    assert bounded_window("abc\ndef\n", 0, CharSet.from_chars("\n")) == 3
    assert bounded_window("abc\ndef\n", 4, CharSet.from_chars("\n")) == 3


def test_bounded_window_takes_the_nearest_of_several_continuation_characters():
    """Several continuation characters, and the nearest is the bound."""
    assert bounded_window("ab;cd,ef", 0, CharSet.from_chars(",", ";")) == 2
    assert bounded_window("ab;cd,ef", 3, CharSet.from_chars(",", ";")) == 2


def test_bounded_window_is_the_rest_of_the_input_when_none_occurs():
    """No continuation character left means the island may reach the end.

    This is the single-island document — the window is the whole remainder and
    one sub-parse settles it, where the climb paid 256+512+1024+… to cover the
    same characters.
    """
    assert bounded_window("abcdef", 0, CharSet.from_chars("\n")) == 6
    assert bounded_window("abcdef", 4, CharSet.from_chars("\n")) == 2


def test_an_island_whose_alphabet_misses_its_continuation_parses_once():
    """``line ::= expr nl`` over a left-recursive ``expr`` — one window, exact.

    ``expr`` derives ``[a-z+]`` and its reference is followed by ``\\n``, which
    it cannot hold, so no completion reaches past the first newline. The
    window is that distance and the climb never runs.
    """
    text = "a+b+c\nd+e\n"
    compiled = compile_text(
        "root ::= line+\nline ::= expr nl\nexpr ::= step op term | term\n"
        'step ::= expr\nterm ::= [a-z]\nop ::= "+"\nnl ::= "\\n"\n',
        cache_key="exact-window",
    )
    models: list[GrammarModel] = []
    widths = _watched_widths(lambda: models.append(compiled.parse(text, cores=1)))

    assert [model.to_text() for model in models] == [text]
    # two lines, one sub-parse each, each exactly as wide as its own line's
    # expression — never the 256-character floor, never a doubling
    assert widths == [5, 3], widths


def test_an_island_whose_alphabet_meets_its_continuation_keeps_the_climb():
    """A string literal that can hold its own terminator must still climb.

    Here the island's alphabet includes the continuation character, so the
    first occurrence of it says nothing about where the island ends — the
    bound would be wrong and the compiler must decline to take it.
    """
    compiled = compile_text(
        'root ::= expr "+" term nl | expr nl\n'
        'expr ::= expr "+" term | term\nterm ::= [a-z]\nnl ::= "\\n"\n',
        cache_key="overlap-climb",
    )
    lifted = lift_optional_nullables(compiled.codegen_grammar)
    specs, _ = compile_clones(lifted, compiled.product)
    cont = specs.continuations.follow("expr")

    assert cont.has("+"), "the caller can put + after the island"
    held = rule_alphabets(specs.analysis.rules)["expr"]
    assert held.has("+"), "and the island holds + too"
    assert not specs.continuations.bounds("expr", cont)


def test_the_exact_window_does_not_weaken_the_two_ends_refusal():
    """The bound removes ends that could not exist, not ends that could.

    Same grammar as above: ``a+b\\n`` genuinely derives two ways and means two
    different things, so both engines must refuse it rather than answer.
    """
    compiled = compile_text(
        'root ::= expr "+" term nl | expr nl\n'
        'expr ::= expr "+" term | term\nterm ::= [a-z]\nnl ::= "\\n"\n',
        cache_key="overlap-climb",
    )
    with pytest.raises((PdaFail, UnsupportedConstructError)):
        compiled.parse("a+b\n", cores=1)


def test_bounded_window_skips_the_end_of_input_sentinel():
    """A continuation of "end of input" bounds the island at the end, not at 0.

    The sentinel is spelled ``""`` and ``text.find("", pos)`` is ``pos``,
    because every string contains the empty one everywhere. Scanning for it
    would bound every island that may run to the end of the document to a
    width of zero — which is the whole document's worth of parse, silently
    not done.
    """
    assert bounded_window("abcdef", 0, CharSet.from_chars("")) == 6
    assert bounded_window("abcdef", 2, CharSet.from_chars("")) == 4
    # and beside a real character, the real one still bounds it
    assert bounded_window("ab\ncd", 0, CharSet.from_chars("", "\n")) == 2


# ── the value the settle step built is the value the seam splices ──────────


def test_the_settled_value_is_what_a_fresh_splice_would_build() -> None:
    """The handed-back value equals re-splicing the same tree, model for model.

    `different_meaning` builds the baseline to answer the ambiguity question
    and retains it — its own docstring says a resolver "does not construct its
    chosen result again". The seam used to discard it and splice the same tree
    a second time, which was 610 µs per island on a 48-character island and a
    third of that row's parse.

    Identical BY CONSTRUCTION — same builder, same tree — so this compares the
    two answers directly rather than trusting the argument, and it asks through
    the public entry rather than reaching into the settle step.
    """
    compiled = compile_text(
        'root ::= number\nnumber ::= ("-"? ([0-9] | [1-9] [0-9]{0,15}))',
        cache_key="settled-value",
    )
    tables = compile_tables(
        normalize(lift_optional_nullables(compiled.codegen_grammar))
    )

    _tree, _end, value = island_parse(
        tables, "5", 0, "number", IslandPolicy(executor=compiled.executor)
    )
    fresh = compiled.executor.splice(_tree)

    assert value is not None, "the settle step built a value and must hand it back"
    assert isinstance(value, Completed) and isinstance(fresh, Completed)
    assert value.value.dump() == fresh.value.dump()
    assert value.value.to_text() == fresh.value.to_text()


def test_an_executor_less_island_hands_back_no_value(digit_grammar: IrAst) -> None:
    """No product, nothing built — the seam completes the tree itself.

    The ``None`` is the honest answer rather than a failure: it is what tells
    the caller to splice, and a value invented here would be a value built
    without a product to build it with.
    """
    tables = compile_tables(digit_grammar)

    tree, end, value = island_parse(tables, "5", 0, "digit")

    assert isinstance(tree, ParseTree)
    assert end == 1
    assert value is None


# ── a refusal where the occurrence cannot go on is a miss ─────────────────

_ONE_END = 'root ::= p | q\np ::= "a"\nq ::= "a"\n'
"""One end, ``a``, derived as a ``p`` and as a ``q``: the island refuses it."""

_DEAD_LONGEST = 'root ::= "a" | p | q\np ::= "ab"\nq ::= "ab"\n'
"""Two ends: ``a`` builds one value, ``ab`` two (a ``p`` and a ``q``)."""

_SHORT_REFUSES = 'root ::= p | q | "ab"\np ::= "a"\nq ::= "a"\n'
"""Two ends: ``a`` builds two values (a ``p`` and a ``q``), ``ab`` one."""

_BOTH_REFUSE = 'root ::= p | q | r | s\np ::= "a"\nq ::= "a"\nr ::= "ab"\ns ::= "ab"\n'
"""Two ends, ``a`` and ``ab``, each built two ways."""

_TWO_LIVE_ONE_DEAD = 'root ::= "a" | "ab" | p | q\np ::= "abc"\nq ::= "abc"\n'
"""Three ends: ``a`` and ``ab`` build one value each, ``abc`` two."""


def _refusal_parse(
    source: str,
    key: str,
    text: str,
    follow: CharSet | None,
    windows: tuple[Pref, ...] = (),
) -> Extent:
    """``island_parse`` of ``source``'s start rule at 0, under a continuation."""
    compiled = compile_text(source, cache_key=key)
    policy = IslandPolicy(executor=compiled.executor, follow=follow, windows=windows)
    return island_parse(
        compile_tables(compiled.codegen_grammar), text, 0, "root", policy
    )


def test_a_lone_end_refusing_where_the_follow_rejects_is_a_miss() -> None:
    """No parse continues from ``a`` when ``;`` cannot follow it, so its
    refusal decides nothing: the island misses, as a plain ``PdaFail`` an
    enclosing attempt reads as this island failing, not as an undecidable
    fork and not as the document's refusal."""
    with pytest.raises(PdaFail, match="refuses where it cannot end") as raised:
        _refusal_parse(_ONE_END, "dead-end-one", "a;", CharSet.from_chars("b"))
    assert not isinstance(raised.value, ProbeFork)


def test_a_lone_end_refusing_where_the_follow_admits_still_refuses() -> None:
    """The same island where ``;`` may follow: a parse can keep that end, so
    the refusal stands."""
    with pytest.raises(IslandRefusal, match="mean different things"):
        _refusal_parse(_ONE_END, "dead-end-one", "a;", CharSet.from_chars(";"))


def test_a_lone_end_is_dead_where_the_continuation_window_rejects() -> None:
    """The follow admits ``;`` but the occurrence's deeper window reads ``;b``
    and the text holds ``;z``: no continuation goes on, so it is a miss; the
    window ``;z`` admits it, and the refusal stands."""
    follow = CharSet.from_chars(";")
    semi = CharSet.from_chars(";")
    to_b = ((semi, CharSet.from_chars("b")), MORE)
    to_z = ((semi, CharSet.from_chars("z")), MORE)
    with pytest.raises(PdaFail, match="refuses where it cannot end"):
        _refusal_parse(_ONE_END, "dead-end-one", "a;z", follow, (to_b,))
    with pytest.raises(IslandRefusal):
        _refusal_parse(_ONE_END, "dead-end-one", "a;z", follow, (to_z,))


def test_end_of_input_follows_only_where_the_continuation_holds_eof() -> None:
    """At the end of the input the next character is the EOF sentinel ``""``:
    a continuation without it cannot go on there, one with it can."""
    with pytest.raises(PdaFail, match="refuses where it cannot end"):
        _refusal_parse(_ONE_END, "dead-end-one", "a", CharSet.from_chars(";"))
    with pytest.raises(IslandRefusal):
        _refusal_parse(_ONE_END, "dead-end-one", "a", CharSet.from_chars(""))


def test_with_no_continuation_evidence_a_lone_refusal_stands() -> None:
    """With no continuation evidence every end may go on, so the refusal at
    the island's one end stands — at the end of the input too."""
    with pytest.raises(IslandRefusal):
        _refusal_parse(_ONE_END, "dead-end-one", "a", None)


def test_a_dead_refusing_longest_end_leaves_the_one_live_end() -> None:
    """``ab`` refuses, but ``c`` cannot follow it; ``a`` decodes and ``b`` can
    follow it. The dead end is no reading, so the live one is the answer."""
    _tree, end, value = _refusal_parse(
        _DEAD_LONGEST, "dead-end-longest", "abc", CharSet.from_chars("b")
    )
    assert end == 1
    assert isinstance(value, Completed)
    assert value.value.to_text() == "a"


def test_a_dead_refusing_longest_end_at_end_of_input_is_dropped_too() -> None:
    """The refusing end is the end of the input and the continuation holds no
    EOF: the shorter end answers."""
    _tree, end, _value = _refusal_parse(
        _DEAD_LONGEST, "dead-end-longest", "ab", CharSet.from_chars("b")
    )
    assert end == 1


def test_a_live_refusing_longest_end_is_kept_as_a_refused_end() -> None:
    """Where ``c`` may follow ``ab``, a parse could keep the refusing end, so
    it stays one of the island's ends, recorded with its refusal for the
    verdict to raise if it keeps that end; ``a`` is the decoded one."""
    with pytest.raises(IslandEnds) as raised:
        _refusal_parse(
            _DEAD_LONGEST, "dead-end-longest", "abc", CharSet.from_chars("b", "c")
        )
    assert [end for _tree, end, _value in raised.value.ends] == [1]
    assert list(raised.value.refused) == [2]
    assert isinstance(raised.value.refused[2], IslandRefusal)
    assert "two ends (1, 2)" in str(raised.value)


def test_a_dead_refusing_longest_end_leaves_several_live_ends_to_the_verdict() -> None:
    """``abc`` refuses where ``d`` cannot follow; ``a`` and ``ab`` both may go
    on, so they are raised as the island's ends, the dead one gone."""
    with pytest.raises(IslandEnds) as raised:
        _refusal_parse(
            _TWO_LIVE_ONE_DEAD, "dead-end-several", "abcd", CharSet.from_chars("b", "c")
        )
    assert [end for _tree, end, _value in raised.value.ends] == [1, 2]
    texts = [
        value.value.to_text()
        for _tree, _end, value in raised.value.ends
        if isinstance(value, Completed)
    ]
    assert texts == ["a", "ab"]


def test_a_followable_shorter_end_that_refuses_is_a_refused_end() -> None:
    """``a`` refuses and ``b`` may follow it: no longer the two-ends fork, but
    the island's ends, ``ab`` decoded and ``a`` recorded as refused."""
    with pytest.raises(IslandEnds) as raised:
        _refusal_parse(_SHORT_REFUSES, "refused-short", "abc", CharSet.from_chars("b"))
    assert [end for _tree, end, _value in raised.value.ends] == [2]
    assert list(raised.value.refused) == [1]
    assert isinstance(raised.value.refused[1], IslandRefusal)


def test_the_one_end_left_refusing_is_an_undecidable_fork() -> None:
    """``ab`` refuses where ``c`` cannot follow and is dropped; ``a``, the one
    end left, refuses where ``b`` may follow it. Only the parse past the island
    can tell whether that end is kept, so the island neither refuses the
    document nor misses: it forks, from the refusal, naming the end."""
    with pytest.raises(ProbeFork, match="its one followable end 1 refuses") as raised:
        _refusal_parse(_BOTH_REFUSE, "refused-both", "abc", CharSet.from_chars("b"))
    assert not isinstance(raised.value, IslandEnds)
    assert isinstance(raised.value.__cause__, IslandRefusal)
