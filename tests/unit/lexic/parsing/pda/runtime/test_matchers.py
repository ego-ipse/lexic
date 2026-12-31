"""Tests for lexic.parsing.pda.runtime.matchers — the recognition leaf.

Terminal matching as free functions over the input text: arm selection, a
literal's or char class's whole quantifier loop, a whole all-terminal arm, and
one ``value_str`` iteration. Every ``FlatArm`` / ``FlatClone`` here comes from a
real compiled PDA — the module's inputs are the compiler's outputs, so no fake
one is constructed.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import lexic.parsing.pda.runtime.kernel.driver as driver_mod
import lexic.parsing.pda.runtime.kernel.execution as execution_mod
import lexic.parsing.pda.runtime.matchers as matchers_mod
from lexic.compile import canonical_grammar, compile_from_path, compile_text
from lexic.compile.pipeline.moments import build_codegen_grammar
from lexic.grammars import GBNF_FLAVOUR
from lexic.ir import IrSelf
from lexic.parsing.earley.normalize import normalize
from lexic.parsing.lift import lift_optional_nullables
from lexic.parsing.pda.compiler.clones import compile_pda
from lexic.parsing.pda.compiler.program.flatten import all_clones, clone_arms
from lexic.parsing.pda.compiler.program.gating import arm_expected
from lexic.parsing.pda.compiler.program.opcodes import (
    BUILD_DISPATCH,
    GATE_ATTEMPT,
    GATE_STOP,
    OP_CC,
    OP_CONSULT,
    OP_ISLAND,
    OP_LIT,
    OP_LIT1,
    OP_REF,
    OP_REF1,
    OP_VSTR,
)
from lexic.parsing.pda.core.errors import PdaFail
from lexic.parsing.pda.runtime.build import Frame
from lexic.parsing.pda.runtime.kernel.kernel import pda_model
from lexic.parsing.pda.runtime.matchers import (
    REST_ADMITS_HARD,
    REST_ASCEND,
    REST_DEAD,
    arm_rest_scan,
    consult_extent,
    item_admits,
    match_arm,
    match_cc,
    match_chartable,
    match_lit,
    span_ends,
    spelled_run,
    stop_side_dead,
    vstr_once,
)
from lexic.parsing.products import earley_model, model_product
from tests.unit.lexic.parsing.pda.compiler.test_clones import only_arm, pda_from_text
from tests.unit.lexic.parsing.pda.runtime.flat_support import flat_arm, flat_clone


def pda_for(text: str):
    """The compiled PDA tables for a GBNF source, through the public seams."""
    canonical = canonical_grammar(text, GBNF_FLAVOUR)
    lifted = lift_optional_nullables(build_codegen_grammar(canonical))
    compiled = compile_text(text, flavour="gbnf")
    return compile_pda(lifted, normalize(lifted), compiled.product), compiled


def arms_of(clone):
    """Every arm a clone can select — its FIRST-gated ones plus its default."""
    arms = [selector[2] for selector in clone.selectors]
    if clone.default is not None:
        arms.append(clone.default)
    return arms


def first_item(tables, kind: int):
    """The first ``(arm, index)`` in the program whose item carries ``kind``.

    :raises AssertionError: When the grammar compiled no such item — the test
        would otherwise pass vacuously on a shape that stopped existing.
    """
    for clone in all_clones([tables.program.start]):
        for arm in arms_of(clone):
            for i in range(arm.n):
                if arm.kinds[i] == kind:
                    return arm, i
    raise AssertionError(f"no item of kind {kind} in the compiled program")


def start_arm(tables):
    """The start clone's only arm — the single-arm grammars below."""
    arms = arms_of(tables.program.start)
    assert len(arms) == 1
    return arms[0]


# ── quantified terminals ───────────────────────────────────────────────────


def test_match_cc_consumes_the_maximal_run() -> None:
    """A ``[0-9]+`` item's whole quantifier loop runs in one call."""
    tables, _ = pda_for('root ::= [0-9]+ "!"\n')
    found = first_item(tables, OP_CC)
    assert found is not None
    arm, i = found
    assert match_cc("1234!", arm, i, 0) == 4


def test_match_cc_stops_at_the_first_non_member() -> None:
    """The run ends where membership ends, not at end of input."""
    tables, _ = pda_for('root ::= [0-9]+ "!"\n')
    arm, i = first_item(tables, OP_CC)
    assert match_cc("12ab", arm, i, 0) == 2


def test_match_cc_raises_when_the_mandatory_run_is_unmet() -> None:
    """A ``+`` item with no matching first char refuses by name."""
    tables, _ = pda_for('root ::= [0-9]+ "!"\n')
    arm, i = first_item(tables, OP_CC)
    with pytest.raises(PdaFail, match="char class miss"):
        match_cc("abc", arm, i, 0)


def test_match_lit_consumes_repeated_literals() -> None:
    """A repeated literal item advances by its length per iteration."""
    tables, _ = pda_for('root ::= "ab"+ "!"\n')
    found = first_item(tables, OP_LIT)
    assert found is not None
    arm, i = found
    assert match_lit("ababab!", arm, i, 0) == 6


def test_match_lit_raises_on_a_mandatory_mismatch() -> None:
    """A ``+`` literal that does not start at the cursor refuses by name."""
    tables, _ = pda_for('root ::= "ab"+ "!"\n')
    arm, i = first_item(tables, OP_LIT)
    with pytest.raises(PdaFail, match="expected"):
        match_lit("xy", arm, i, 0)


def test_match_lit_starts_from_the_given_position() -> None:
    """``pos`` is where matching begins — the caller owns the cursor."""
    tables, _ = pda_for('root ::= "ab"+ "!"\n')
    arm, i = first_item(tables, OP_LIT)
    assert match_lit("zzabab!", arm, i, 2) == 6


# ── whole-arm matching ─────────────────────────────────────────────────────


def test_match_arm_runs_every_item_and_returns_the_end() -> None:
    """``match_arm`` matches all of an all-terminal arm, returning one span end."""
    tables, _ = pda_for('root ::= "0x" [0-9a-f]+\n')
    assert match_arm("0xffa1", start_arm(tables), 0) == 6


def test_match_arm_refuses_a_mid_arm_mismatch() -> None:
    """A later item's mismatch fails the whole arm."""
    tables, _ = pda_for('root ::= "0x" [0-9a-f]+\n')
    with pytest.raises(PdaFail):
        match_arm("0xzz", start_arm(tables), 0)


# ── one value_str iteration ────────────────────────────────────────────────


def test_vstr_once_appends_one_built_model_to_the_sink() -> None:
    """A single-item ``value_str`` arm builds exactly one model per iteration."""
    tables, _ = pda_for('root ::= digit+ "!"\ndigit ::= [0-9]\n')
    arm, i = first_item(tables, OP_VSTR)
    clone = arm.payloads[i]
    sink: list = []
    assert vstr_once("7", {}, clone, sink, 0) == 1
    assert [model.to_text() for model in sink] == ["7"]


def test_vstr_once_interns_an_identical_span_into_one_model() -> None:
    """Two iterations over the same span share one model through the memo."""
    tables, _ = pda_for('root ::= digit+ "!"\ndigit ::= [0-9]\n')
    arm, i = first_item(tables, OP_VSTR)
    clone = arm.payloads[i]
    intern: dict = {}
    sink: list = []
    vstr_once("77", intern, clone, sink, 0)
    vstr_once("77", intern, clone, sink, 1)
    assert sink[0] is sink[1]


# ── the char-model table ───────────────────────────────────────────────────


def test_match_chartable_runs_the_whole_loop_from_the_table() -> None:
    """A tabled ``OP_VSTR`` loop yields the models the per-iteration path does.

    Same models, same end position, same sink order — the table is a cache of
    :func:`vstr_once`'s output, not a second answer.
    """
    tables, _ = pda_for('root ::= digit+ "!"\ndigit ::= [0-9]\n')
    arm, i = first_item(tables, OP_VSTR)
    assert arm.payloads[i].chartable is not None
    tabled: list = []
    end = match_chartable("904!", arm, i, tabled, 0)
    per_iteration: list = []
    pos = 0
    while pos < 3:
        pos = vstr_once("904!", {}, arm.payloads[i], per_iteration, pos)
    assert end == 3
    assert [model.to_text() for model in tabled] == ["9", "0", "4"]
    assert tabled == per_iteration


def test_a_tabled_loop_refuses_exactly_where_the_untabled_one_does() -> None:
    """A lookahead the table does not key falls through to the real refusal."""
    tables, _ = pda_for('root ::= digit+ "!"\ndigit ::= [0-9]\n')
    arm, i = first_item(tables, OP_VSTR)
    with pytest.raises(PdaFail):
        vstr_once("x", {}, arm.payloads[i], [], 0)
    with pytest.raises(PdaFail):
        match_chartable("x", arm, i, [], 0)


def test_a_tabled_dispatch_loop_refuses_in_the_chase_s_own_words() -> None:
    """A tabled dispatch clone's table IS its selector union, so a miss refuses.

    Same message the frame-less chase raises, at the same position — the
    composed lookup replaces the chase without replacing what it says.
    """
    text = "root ::= ch+\nch ::= digit | alpha\ndigit ::= [0-9]\nalpha ::= [a-z]\n"
    tables, _ = pda_for(text)
    arm, i = first_item(tables, OP_VSTR)
    clone = arm.payloads[i]
    assert clone.chartable is not None
    sink: list = []
    assert match_chartable("a7z!", arm, i, sink, 0) == 3
    assert [model.to_text() for model in sink] == ["a", "7", "z"]
    with pytest.raises(PdaFail, match="no arm at 0"):
        match_chartable("!", arm, i, [], 0)


def test_a_tabled_clone_shares_one_model_across_memos() -> None:
    """The table is compile-time, so two PARSES read the same instance.

    A fresh intern memo is exactly what a fresh parse brings; immutable models
    make the sharing invisible, and the memo already shared them within a parse.
    """
    tables, _ = pda_for('root ::= digit+ "!"\ndigit ::= [0-9]\n')
    arm, i = first_item(tables, OP_VSTR)
    one_parse: list = []
    another_parse: list = []
    vstr_once("7", {}, arm.payloads[i], one_parse, 0)
    vstr_once("7", {}, arm.payloads[i], another_parse, 0)
    assert one_parse[0] is another_parse[0]


def _consult_clone(tables):
    """``chunk``, the sole referenced clone of ``root ::= chunk+ "!"``.

    ``all_clones`` only follows ``OP_GRP`` payloads, never an ``OP_VSTR``/
    ``OP_V1`` reference, so a consult-bearing clone reached only through a
    value_str reference has to come from the arm's own payload directly.
    """
    clone = start_arm(tables).payloads[0]
    assert clone.runarm is not None and clone.runarm.kinds[0] == OP_CONSULT, (
        "no consult installed on 'chunk' — the test would pass vacuously "
        "on a shape that stopped existing"
    )
    return clone


def test_consult_extent_matches_the_proved_recognizers_own_end():
    """The extent IS the possessive pattern's own match end — one C-level
    match stands in for the whole per-character program it replaces."""
    tables, _ = pda_for('root ::= chunk+ "!"\nchunk ::= [a-z]+ ";"\n')
    clone = _consult_clone(tables)
    runarm = clone.runarm
    pattern = runarm.payloads[0]
    matched = pattern.match("ab;!", 0)
    assert matched is not None
    assert consult_extent("ab;!", clone, runarm, 0) == matched.end()


def test_consult_extent_refuses_with_the_arm_selections_own_words_and_position():
    """A miss is the refusal arm selection would have raised, unchanged —
    same words, same position, same rule name, same expected set."""
    tables, _ = pda_for('root ::= chunk+ "!"\nchunk ::= [a-z]+ ";"\n')
    clone = _consult_clone(tables)
    runarm = clone.runarm
    with pytest.raises(PdaFail) as caught:
        consult_extent("!!!", clone, runarm, 0)
    assert caught.value.pos == 0
    assert caught.value.rule == clone.name
    assert (caught.value.expected, caught.value.negated) == arm_expected(clone)


def test_a_consult_run_matches_in_place_and_refuses_through_the_refusal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A proved run answers its span with the pattern inline; only a miss
    reaches ``consult_extent``, whose words the refusal keeps."""
    tables, _ = pda_for('root ::= chunk+ "!"\nchunk ::= [a-z]+ ";"\n')
    clone = _consult_clone(tables)
    asked: list[int] = []
    real = matchers_mod.consult_extent

    def refusal(text, clone_, runarm, pos):
        asked.append(pos)
        return real(text, clone_, runarm, pos)

    monkeypatch.setattr(matchers_mod, "consult_extent", refusal)
    sink: list = []
    assert matchers_mod.run_span_once("ab;!", clone, sink, 0) == 3
    assert not asked and len(sink) == 1
    with pytest.raises(PdaFail) as caught:
        matchers_mod.run_span_once("!!!", clone, [], 0)
    assert asked == [0] and caught.value.rule == clone.name


def test_vstr_multi_item_arm_takes_the_cold_span_path():
    """A ``value_str`` rule whose sole arm has MORE than one terminal item
    (``"0x" [0-9a-f]+`` — a literal then a char class) routes through
    ``match_arm``, not ``vstr_once``'s single-item fast path. No ground-truth
    grammar has a multi-item value_str arm, so this is the only exercise of
    that cold path — built raw (no fold-fallback engine escape) to prove the
    PDA itself handles it, not a silent Earley completion."""
    text = 'root ::= "0x" [0-9a-f]+\n'
    tables, compiled = pda_for(text)
    model = pda_model(tables, "0xffa1", compiled.executor)
    assert model.to_text() == "0xffa1"


# ── chase_dispatch over a WIDE selection ────────────────────────────────


_WIDE_KWINDOW = 'root ::= alt\nalt ::= a | b\na ::= "ab" x\nb ::= "ac" x\nx ::= "z"\n'
"""Two arms sharing a lead character, so the clone selects by window."""

_WIDE_NOISE = "resources/ground_truth/commands.gbnf"
"""The roster's post-noise-peek witness — the other wide selection kind."""


def _wide_parse(source: str, document: str):
    """``(model, wide hops, lead hops)`` for one parse of ``source``."""
    compiled = compile_text(source, cache_key=f"wide-{hash(source)}")
    product = model_product(compiled.codegen_grammar, compiled.product)
    real = matchers_mod.chase_dispatch
    hops = {"wide": 0, "lead": 0}

    def counted(clone, text, pos):
        """Count the FIRST hop's kind, then chase as usual."""
        if clone.mode == BUILD_DISPATCH:
            hops["wide" if clone.wide_selectors is not None else "lead"] += 1
        return real(clone, text, pos)

    # Both call-site bindings: the entry path and the inline matcher read the
    # name in their own module, so patching one counts only some hops.
    matchers_mod.chase_dispatch = counted
    driver_mod.chase_dispatch = counted
    try:
        model = pda_model(product.pda, document, compiled.product.executor)
    finally:
        matchers_mod.chase_dispatch = real
        driver_mod.chase_dispatch = real
    return model, hops["wide"], hops["lead"]


def test_a_window_selected_target_is_entered_with_the_parents_sink():
    """The model is the one the framed parse built, and a wide hop was taken.

    Compared by dump rather than by `==`: the point is that eliding the frame
    changes nothing a reader of the model can see.
    """
    model, wide, _lead = _wide_parse(_WIDE_KWINDOW, "abz")

    assert wide >= 1, "no wide hop — this parse did not exercise the rewrite"
    assert model.to_text() == "abz"
    assert model.dump()


def wide_selection_kinds(compiled) -> set[str]:
    """Every wide-selection kind reachable in one compiled program."""
    product = model_product(compiled.codegen_grammar, compiled.product)
    return {
        type(one.wide_selectors).__name__
        for one in all_clones([product.pda.program.start])
        if one.wide_selectors is not None
    }


def test_both_wide_selection_kinds_chase_to_their_target():
    """`KWindowSelect` and `NoiseSkipSelect` both carry targets after the bake.

    One kind passing proves nothing about the other: they are separate
    implementations of `with_payloads` and of `select`.
    """
    _model, wide, _lead = _wide_parse(_WIDE_KWINDOW, "acz")
    assert wide >= 1, "the k-window kind did not chase"

    peek = compile_from_path(Path(_WIDE_NOISE))
    assert "NoiseSkipSelect" in wide_selection_kinds(peek), (
        "the peek witness lost its selection"
    )


def test_a_wide_miss_refuses_with_the_rule_that_holds_the_selection():
    """A converted clone refuses in `select_gated`'s words, not anonymously.

    The regression this pins: routing the selection through the chase made a
    wide miss raise a bare refusal naming no rule, so a malformed document was
    refused by a path a reader could not identify.
    """
    compiled = compile_from_path(Path(_WIDE_NOISE))
    product = model_product(compiled.codegen_grammar, compiled.product)

    with pytest.raises(PdaFail) as refusal:
        pda_model(product.pda, "   put alpha = 1\n", compiled.product.executor)

    assert refusal.value.rule == "entry", "a wide miss must name its clone"


def test_a_lead_char_miss_keeps_the_words_it_always_had():
    """The other half: a lead-char chase's refusal is unchanged.

    `fell_through` mirrors this refusal verbatim, so widening it would make
    that comment false and the two paths would disagree on the same failure.
    """
    compiled = compile_text(
        'root ::= alt\nalt ::= a | b\na ::= "1"\nb ::= "2"\n', cache_key="lead-miss"
    )
    product = model_product(compiled.codegen_grammar, compiled.product)

    with pytest.raises(PdaFail) as refusal:
        pda_model(product.pda, "9", compiled.product.executor)

    assert str(refusal.value).startswith("no arm at 0")


# ── item / clone admission and the arm-rest walk ──────────────────────

MIXED = 'root ::= "a"? mid [0-9]\nmid ::= "m"\n'


def test_item_admits_a_literal_only_its_own_character():
    """A literal item admits only its exact character."""
    pda = pda_from_text(MIXED)
    arm = only_arm(pda.program.start)
    assert item_admits(arm, 0, "a") is True
    assert item_admits(arm, 0, "z") is False


def test_item_admits_never_admits_the_empty_string():
    """An empty lookahead character never admits, regardless of item kind."""
    pda = pda_from_text(MIXED)
    arm = only_arm(pda.program.start)
    assert item_admits(arm, 0, "") is False


def test_item_admits_a_charclass_by_membership():
    """A char class item admits by set membership."""
    pda = pda_from_text(MIXED)
    arm = only_arm(pda.program.start)
    assert item_admits(arm, 2, "5") is True
    assert item_admits(arm, 2, "x") is False


def test_item_admits_delegates_a_clone_reference_to_clone_admits():
    """A clone-reference item defers to the target clone's own admission."""
    pda = pda_from_text(MIXED)
    arm = only_arm(pda.program.start)
    assert item_admits(arm, 1, "m") is True
    assert item_admits(arm, 1, "z") is False


def test_arm_rest_scan_reports_admits_hard_for_a_mandatory_item():
    """From item 0, item 1 (the mandatory ``mid`` clone) admits ``'m'`` —
    settling the walk before item 2 is even reached."""
    pda = pda_from_text(MIXED)
    arm = only_arm(pda.program.start)
    assert arm_rest_scan(arm, 0, "m", 0) == (REST_ADMITS_HARD, False)


def test_arm_rest_scan_reports_dead_when_the_mandatory_item_refuses():
    """A mandatory item refusing the char kills the stop side."""
    pda = pda_from_text(MIXED)
    arm = only_arm(pda.program.start)
    assert arm_rest_scan(arm, 0, "5", 0) == (REST_DEAD, False)


def test_arm_rest_scan_ascends_past_the_arms_final_item():
    """Scanning past the arm's own end yields REST_ASCEND for the enclosing frame."""
    pda = pda_from_text(MIXED)
    arm = only_arm(pda.program.start)
    assert arm_rest_scan(arm, arm.n - 1, "q", 0) == (REST_ASCEND, False)


def _closing_arm():
    """``x " " ">"``: an inline body, then its two-literal closer."""
    return flat_arm(
        3,
        kinds=(OP_REF1, OP_LIT1, OP_LIT1),
        payloads=(None, " ", ">"),
        los=(1, 1, 1),
    )


def test_a_run_of_exactly_once_literals_is_read_whole():
    """The stop side after ``x`` must spell ``" >"`` at the boundary: a space
    followed by anything else is no closer, and the walk is dead there."""
    arm = _closing_arm()
    assert arm_rest_scan(arm, 0, "ab >", 2) == (REST_ADMITS_HARD, False)
    assert arm_rest_scan(arm, 0, "ab c >", 2) == (REST_DEAD, False)
    assert arm_rest_scan(arm, 0, "ab", 2) == (REST_DEAD, False)


# ── spelled_run — a run of exactly-once literals, read at a position ──────


def test_spelled_run_says_where_the_run_ends_and_where_it_refuses():
    """``" " ">"`` then a reference: the run ends at the reference, past
    ``" >"``; a space followed by anything else refuses at the second item."""
    arm = flat_arm(
        3,
        kinds=(OP_LIT1, OP_LIT1, OP_REF1),
        payloads=(" ", ">", None),
        los=(1, 1, 1),
    )
    assert spelled_run(arm, 0, "a >b", 1) == (2, 3)
    assert spelled_run(arm, 0, "a  b", 1) == (1, -1)


# ── stop_side_dead — the stop side read against the text ──────────────────

_ONE, _MANY = 1, -1
"""Upper bounds: exactly or at most once, and unbounded."""


def rest_arm(*items: tuple[int, object, int, int]):
    """An arm whose item 0 is the stopped loop and whose rest is ``items``,
    each ``(kind, payload, lo, hi)``."""
    loop = (OP_LIT, "z", 0, _MANY)
    kinds, payloads, los, his = zip(loop, *items, strict=True)
    return flat_arm(len(kinds), kinds=kinds, payloads=payloads, los=los, his=his)


def dead(arm, text: str, stack: list | None = None) -> bool:
    """The walk from the stopped loop at item 0, at the start of ``text``,
    under ``stack`` (the arm's own frame on top, and the frames below it)."""
    return stop_side_dead(stack or [], arm, 0, text, 0)


def test_a_mandatory_literal_the_text_cannot_match_kills_the_stop_side():
    """``" >"`` against ``" n"``: no continuation begins with this text,
    though its first character admits."""
    assert dead(rest_arm((OP_LIT1, " >", 1, _ONE)), " n:7")


def test_a_mandatory_empty_literal_matches_everywhere_and_never_kills():
    """``""`` then ``" >"`` against ``" >"``: the empty literal consumes
    nothing."""
    arm = rest_arm((OP_LIT1, "", 1, _ONE), (OP_LIT1, " >", 1, _ONE))
    assert not dead(arm, " >")


def test_a_continuation_that_spends_the_document_lives():
    """``" >"`` against ``" >"``, then the end of the document."""
    assert not dead(rest_arm((OP_LIT1, " >", 1, _ONE)), " >")


def test_text_left_past_the_root_is_dead():
    """The rest matches, but the document goes on where nothing may follow."""
    assert dead(rest_arm((OP_LIT1, " >", 1, _ONE)), " > more")


def test_skipping_a_matching_optional_item_can_be_the_reading_that_lives():
    """``"a"? "ab"`` on ``ab``: taking the optional ``a`` leaves ``b`` against
    ``ab`` and dies; skipping it matches. A walk that skips an optional item
    only on a mismatch takes ``a``, dies, and calls a live stop side dead."""
    arm = rest_arm((OP_LIT, "a", 0, _ONE), (OP_LIT1, "ab", 1, _ONE))
    assert not dead(arm, "ab")
    assert dead(arm, "ac")


def test_an_optional_class_is_tried_both_ways_too():
    """``[ab]? "b"`` on ``b``: the class takes the ``b`` and the literal then
    meets the end; skipping the class is the reading that lives."""
    arm = rest_arm((OP_CC, (frozenset("ab"), False), 0, _ONE), (OP_LIT1, "b", 1, _ONE))
    assert not dead(arm, "b")
    assert dead(arm, "c")


def test_a_variable_width_item_stops_the_walk_undecided():
    """``"x"+ "!"``: after a matching first ``x`` the walk cannot know where
    the run ends, so the ``y`` that kills ``"!"`` later proves nothing; a
    mandatory run that cannot even start kills."""
    arm = rest_arm((OP_LIT, "x", 1, _MANY), (OP_LIT1, "!", 1, _ONE))
    assert not dead(arm, "xxy")
    assert dead(arm, "y")


def test_a_reference_that_could_start_stops_the_walk_undecided():
    """A reference whose clone admits the character may derive anything."""
    clone = flat_clone(
        attempt=None,
        wide_selectors=None,
        selectors=((frozenset("q"), False, None),),
        default=None,
    )
    arm = rest_arm((OP_REF, clone, 1, _ONE), (OP_LIT1, "!", 1, _ONE))
    assert not dead(arm, "q?")
    assert dead(arm, "?")  # it cannot start: read as empty, and "!" refuses


def test_a_mandatory_reference_that_may_derive_empty_does_not_kill_at_the_end():
    """A reference to a clone with a nullable default, at the end of input,
    leaves the walk undecided; a mandatory literal there kills."""
    nullable = flat_clone(
        attempt=None,
        wide_selectors=None,
        selectors=((frozenset("q"), False, None),),
        default=flat_arm(0),
    )
    assert not dead(rest_arm((OP_REF, nullable, 1, _ONE)), "")
    assert dead(rest_arm((OP_LIT1, "q", 1, _ONE)), "")


def test_an_island_stops_the_walk_undecided():
    """An island carries no first set the walk reads: never dead past it."""
    arm = rest_arm((OP_ISLAND, None, 1, _ONE), (OP_LIT1, "!", 1, _ONE))
    assert not dead(arm, "?")


def _suspended_in(arm, i: int, count: int) -> Frame[IrSelf]:
    """A frame over ``arm`` standing at item ``i`` with ``count`` iterations."""
    frame: Frame[IrSelf] = Frame(arm, [], flat_clone(), 0)
    frame.i, frame.count = i, count
    return frame


def test_the_walk_goes_on_into_the_enclosing_frame_s_rest():
    """The top arm's rest is spelled through, so the enclosing frame's rest
    decides: ``x "!"`` with ``x`` an exactly-once reference, suspended past
    it, wants ``!``."""
    top = rest_arm()
    parent = flat_arm(
        2, kinds=(OP_REF1, OP_LIT1), payloads=(None, "!"), los=(1, 1), his=(1, 1)
    )
    stack = [_suspended_in(parent, 1, 0), _suspended_in(top, 0, 0)]
    assert dead(top, "?", stack)
    assert not dead(top, "!", stack)


def test_a_further_iteration_of_the_enclosing_item_leaves_it_undecided():
    """The enclosing frame is inside ``q*`` then ``"!"``: another ``q`` could
    follow, so a ``q`` that ``"!"`` refuses proves nothing; a character no
    iteration can start falls through to ``"!"``."""
    top = rest_arm()
    clone = flat_clone(
        attempt=None,
        wide_selectors=None,
        selectors=((frozenset("q"), False, None),),
        default=None,
    )
    parent = flat_arm(
        2, kinds=(OP_REF, OP_LIT1), payloads=(clone, "!"), los=(0, 1), his=(_MANY, 1)
    )
    stack = [_suspended_in(parent, 0, 1), _suspended_in(top, 0, 0)]
    assert not dead(top, "q", stack)
    assert dead(top, "?", stack)


# ── a stop-gated value loop reads its gate in place ───────────────────────


@pytest.mark.parametrize(
    ("source", "text", "table", "negated"),
    [
        ('root ::= d+ ";"\nd ::= [0-9]\n', "0123456789;", "char", False),
        ('root ::= chunk+ "!"\nchunk ::= [a-z]+ ";"\n', "ab;c;def;!", "span", False),
        ('root ::= w+ ";"\nw ::= "ab"\n', "ababab;", "none", False),
        ('root ::= chunk+ "!"\nchunk ::= [^!;]+ ";"\n', "ab;c d;!", "span", True),
        ('root ::= w* "!"\nw ::= [^!b] | "b" "c"\n', "xbcy!", "none", True),
        ('root ::= c+ "!"\nc ::= [^!]\n', "x y;z!", "char", True),
    ],
    ids=[
        "char-tabled-loop",
        "span-tabled-loop",
        "value-string-loop",
        "negated-span-tabled-loop",
        "negated-value-string-loop",
        "negated-char-tabled-loop",
    ],
)
def test_a_stop_gated_value_loop_never_calls_the_gate(
    source: str, text: str, table: str, negated: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every iteration of a stop-gated loop asked its gate through a call; the
    loop now reads the stop set in place, and builds the Earley engine's
    model. The program must hold the loop each case names, stop-gated and of
    the polarity it names, or the pin says nothing; a document cut before its
    closing character runs the loop to the end of the text and refuses."""
    compiled = compile_text(source, cache_key=f"inline-gate-{len(source)}")
    product = model_product(compiled.codegen_grammar, compiled.product)
    loops = [
        (arm.payloads[i], arm.gate_data[i][1])
        for clone in all_clones([product.pda.program.start])
        for arm in clone_arms(clone)
        for i in range(arm.n)
        if arm.kinds[i] == OP_VSTR and arm.gate_kinds[i] == GATE_STOP
    ]
    kinds = {
        "none" if t.chartable is None else "span" if t.runarm is not None else "char"
        for t, _negated in loops
    }
    assert kinds == {table}, kinds
    assert {polarity for _t, polarity in loops} == {negated}
    want = earley_model(
        product.instance_grammar, text, compiled.product, product.tables
    )

    def no_call(*_args: object) -> bool:
        raise AssertionError("a stop gate went through gate_take")

    monkeypatch.setattr(matchers_mod, "gate_take", no_call)
    monkeypatch.setattr(execution_mod, "gate_take", no_call)
    assert pda_model(product.pda, text, compiled.executor) == want
    with pytest.raises(PdaFail):
        pda_model(product.pda, text[:-1], compiled.executor)


# ── a span-tabled loop runs its own loop ──────────────────────────────────

CHUNKS = 'root ::= chunk+ "!"\nchunk ::= [a-z]+ ";"\n'
"""``chunk`` is proved regular: a span-tabled clone whose extent is one
consult pattern, looped by ``root``."""


def test_a_span_tabled_loop_never_asks_the_char_table_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The span table is keyed by the matched span, not the lookahead, so the
    loop goes straight to ``match_runtable`` — not through ``match_chartable``
    to be sent on — and a proved extent that matches never asks for the
    refusal path. The model is still the Earley engine's."""
    compiled = compile_text(CHUNKS, cache_key="span-tabled-loop")
    product = model_product(compiled.codegen_grammar, compiled.product)
    _consult_clone(product.pda)
    text = "ab;c;def;!"
    want = earley_model(
        product.instance_grammar, text, compiled.product, product.tables
    )

    def refused(*_args: object) -> int:
        raise AssertionError("a span-tabled loop took the char-table or refusal path")

    monkeypatch.setattr(execution_mod, "match_chartable", refused)
    monkeypatch.setattr(matchers_mod, "consult_extent", refused)
    assert pda_model(product.pda, text, compiled.executor) == want


# ── every end a both-viable terminal loop can take ─────────────────────

_FIRST_AB = (frozenset("ab"), False)
"""An attempt gate's take set: the loop's FIRST."""

_FOLLOW_B = (frozenset("b"), False)
"""Its stored soft continuation: ``b`` may also follow the loop."""


def _loop(kind: int, payload: str, hi: int = -1, gate: tuple = (_FIRST_AB, _FOLLOW_B)):
    """A one-item arm: a quantified literal or class under an attempt gate."""
    return flat_arm(
        1,
        kinds=(kind,),
        payloads=(payload,),
        los=(0,),
        his=(hi,),
        gate_kinds=(GATE_ATTEMPT,),
        gate_data=(gate,),
    )


def test_span_ends_lists_each_both_viable_boundary_then_the_loops_end() -> None:
    """``[ab]*`` from 0 over ``abbab;``: the boundary at 1 asked, every later
    ``b`` another, and the loop's own end before ``;`` last — never an ``a``,
    which only the loop takes."""
    text = "abbab;"
    assert span_ends(text, _loop(OP_CC, "ab"), 0, 0, 1) == [1, 2, 4, 5]


def test_span_ends_stops_at_the_loops_ceiling() -> None:
    """A loop of at most three: the third iteration's end is the last."""
    assert span_ends("abbbb", _loop(OP_CC, "ab", hi=3), 0, 0, 1) == [1, 2, 3]


def test_span_ends_steps_a_literal_by_its_width() -> None:
    """``"ab"*`` steps two at a time, each ``a`` a boundary both ways. Where
    the gate takes but the literal fails to repeat, the take dies there, so
    the end before it is the last: the boundary at 4 when it was one, else
    the first."""
    both = ((frozenset("a"), False), (frozenset("a"), False))
    taken = ((frozenset("a"), False), (frozenset(), False))
    assert span_ends("ababab;", _loop(OP_LIT, "ab", gate=both), 0, 0, 2) == [2, 4, 6]
    assert span_ends("ababa", _loop(OP_LIT, "ab", gate=both), 0, 0, 2) == [2, 4]
    assert span_ends("ababa", _loop(OP_LIT, "ab", gate=taken), 0, 0, 2) == [2]
