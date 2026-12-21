"""Tests for lexic.parsing.pda.analysis.gates.structured — folding-aware loop gates (Task 6.6).

Pins the P3-structured / P5-probe classification: which comment-bearing /
LWS-folding loop decisions demote to an ``SG_MATCH`` / ``SG_SCAN`` / ``SG_PROBE``
:class:`~lexic.parsing.pda.core.scanner.ScanGate`, and the ``exit_is_noise`` /
``sem_follow_clear`` / ``probe_candidate`` licences behind them. Shares the
hand-grammar helpers with ``test_noise`` (the same idiom) and exercises the
real GBNF/ABNF self-grammars.
"""

from __future__ import annotations

from typing import NamedTuple

import pytest

from lexic.compile import compile_text
from lexic.grammars import get_flavour
from lexic.ir import (
    IrAlternation,
    IrAst,
    IrCharClass,
    IrChr,
    IrItem,
    IrLiteral,
    IrRange,
    IrRule,
    IrRuleRef,
    IrSeq,
    IrSequence,
)
from lexic.parsing.lift import lift_optional_nullables
from lexic.parsing.pda.analysis.analysis import GrammarAnalysis
from lexic.parsing.pda.analysis.gates.structured import (
    exact_against_follower,
    exit_is_noise,
    follower,
    noise_roots,
    probe_candidate,
    root_candidates,
    run_roots,
    sem_follow_clear,
    structured_arm_gate,
)
from lexic.parsing.pda.core.charsets import CharSet
from lexic.parsing.pda.core.scanner import (
    SG_MATCH,
    SG_PROBE,
    SG_SCAN,
    ScanGate,
)
from tests.parity_helpers import answers
from tests.unit.lexic.parsing.ir_fixtures import body_items
from tests.unit.lexic.parsing.pda.analysis.gates.test_noise import (
    WS,
    item,
    make_analysis,
    noise_rule,
)
from tests.unit.lexic.parsing.pda.analysis.test_analysis import (
    lifted_analysis,
    self_grammar_analysis,
    text_analysis,
)


def test_noise_roots_on_gbnf_self_grammar():
    """GBNF's run-forming noise roots are its comment/whitespace rule ``n`` and
    the trailing-comment closure member ``tail-comment``."""
    roots = noise_roots(self_grammar_analysis("gbnf"))
    assert {"n", "tail-comment"} <= roots


def test_noise_roots_on_abnf_self_grammar():
    """ABNF's run-forming noise roots include ``filler``/``c-wsp``/``c-nl`` —
    the LWS-folding and comment/blank-line closure members."""
    roots = noise_roots(self_grammar_analysis("abnf"))
    assert {"filler", "c-wsp", "c-nl"} <= roots


def _marked(flavour: str, name: str) -> GrammarAnalysis:
    """A flavour's own lifted self-grammar with one rule flagged non-semantic."""
    grammar = get_flavour(flavour).grammar
    rules = IrSeq(
        *(
            IrRule(rule.name, rule.body, False) if rule.name == name else rule
            for rule in grammar.rules
        )
    )
    return GrammarAnalysis(
        lift_optional_nullables(IrAst(rules=rules, start=grammar.start))
    )


def test_a_partial_declaration_keeps_the_derived_skip_alphabet():
    """A declaration may ADD a skip alphabet, never REPLACE the derived one.

    Choosing only the declared set made ``@non-semantic`` non-monotone: marking
    one of ABNF's four noise rules cut the alphabet from fourteen rules to one,
    every gate needing an undeclared root fell back to a speculative attempt
    loop, and the parse measured 1.6-2.7x SLOWER than marking nothing — while
    marking all four wins 15%.
    """
    analysis = _marked("abnf", "c-nl")
    declared, derived = noise_roots(analysis), run_roots(analysis)
    assert declared < derived  # a proper subset — the declaration is partial
    assert root_candidates(analysis) == (declared, derived)


def test_one_root_candidate_when_the_declaration_adds_nothing():
    """A grammar declaring no noise offers the derived alphabet once, not twice
    — the second attempt would repeat the first."""
    analysis = lifted_analysis("json.gbnf")
    assert noise_roots(analysis) == frozenset()
    assert root_candidates(analysis) == (run_roots(analysis),)


def struct_gate(analysis: GrammarAnalysis, rule_name: str, item_index: int) -> ScanGate:
    """The stored :class:`ScanGate` for ``rule_name``'s body-arm-0 item at
    ``item_index`` — the taxonomy's identity-keyed runtime-ready channel.

    That channel holds either a :class:`ScanGate` or the split-greedy licence's
    spec, so the kind is asserted here rather than assumed by every caller: a
    test reaching for ``.kind`` on a licence would be asking the wrong gate
    about the wrong decision.
    """
    items = [i for i in analysis.rules[rule_name].body[0] if isinstance(i, IrItem)]
    gate = analysis.taxonomy.ready_loop_gates[id(items[item_index])]
    assert isinstance(gate, ScanGate), f"{rule_name}[{item_index}] is not a scan gate"
    return gate


def test_gbnf_sequence_loop_demotes_to_sg_probe():
    """GBNF ``sequence[1]``'s exit skips ``n`` into the next rule's rulename,
    overlapping the item's own lead — the P5 probe (``rulename n* "::="``)
    breaks the tie, refuting the take reading on a matched header."""
    analysis = self_grammar_analysis("gbnf")
    gate = struct_gate(analysis, "sequence", 1)
    assert gate.kind == SG_PROBE
    assert gate.probe is not None
    rev = {v: k for k, v in gate.rec.index.items()}
    name_idx, _noise_idx, lit, take_on_match = gate.probe
    assert rev[name_idx] == "rulename"
    assert lit == "::="
    assert take_on_match is False


def test_gbnf_alternation_loop_demotes_to_sg_scan():
    """GBNF ``alternation[1]``'s bar-arm continuation is a plain post-noise
    take on ``|`` — no header ambiguity, so ``SG_SCAN`` suffices."""
    analysis = self_grammar_analysis("gbnf")
    gate = struct_gate(analysis, "alternation", 1)
    assert gate.kind == SG_SCAN
    assert gate.take is not None
    chars, negated = gate.take
    assert chars == frozenset({"|"})
    assert negated is False


def test_abnf_has_two_pure_folding_sg_match_gates():
    """ABNF's ``rulelist``/``rl-cont`` trailing ``c-wsp*`` loops are pure
    folding (noise↔noise exit) — both demote to ``SG_MATCH``."""
    analysis = self_grammar_analysis("abnf")
    rulelist_gate = struct_gate(analysis, "rulelist", 3)
    rl_cont_gate = struct_gate(analysis, "rl-cont", 0)
    assert rulelist_gate.kind == SG_MATCH
    assert rl_cont_gate.kind == SG_MATCH


def test_gbnf_n_loop_demotes_to_sg_match_via_sem_follow_clear():
    """GBNF's own ``n`` rule (``nunit+``) demotes to ``SG_MATCH`` too — not via
    :func:`exit_is_noise` (its own body has no arm-local exit to inspect),
    but via the P6 precision clause :func:`sem_follow_clear`: the ``#``
    overlap with the trailing ``tail-comment`` resolves by exact recognition
    (an incomplete ``comment-line`` simply fails to match)."""
    analysis = self_grammar_analysis("gbnf")
    gate = struct_gate(analysis, "n", 0)
    assert gate.kind == SG_MATCH


# ── sem_follow_clear (the P6 precision clause for SG_MATCH) ───────────────


class Scope(NamedTuple):
    """A minimal duck-typed stand-in for analysis' private ``Scope`` — only
    the ``rule``/``tail``/``body`` fields :func:`sem_follow_clear` reads."""

    rule: str
    tail: CharSet
    body: bool = True


def test_sem_follow_clear_true_on_the_gbnf_n_shape():
    """The positive control, at the function level: ``n``'s own ``nunit+``
    loop (empty rest, no semantic follower) clears."""
    analysis = self_grammar_analysis("gbnf")
    items = [i for i in analysis.rules["n"].body[0] if isinstance(i, IrItem)]
    scope = Scope("n", analysis.follow["n"])
    assert sem_follow_clear(analysis, items, 0, scope) is True


def test_sem_follow_clear_denies_on_a_semantic_follower():
    """A semantic ref after the loop denies the clause outright — the
    arm-local check alone cannot see past a real content boundary."""
    nz = noise_rule("nz", IrSequence(item(WS, lo=0, hi=None)))
    z = IrRule("z", IrAlternation(IrSequence(item(IrLiteral("z")))))
    items = [item(IrRuleRef("nz"), lo=0, hi=None), item(IrRuleRef("z"))]
    shaped = IrRule("shaped", IrAlternation(IrSequence(*items)))
    analysis = make_analysis(shaped, nz, z, start="shaped")
    scope = Scope("shaped", analysis.follow["shaped"])
    assert sem_follow_clear(analysis, items, 0, scope) is False


def test_sem_follow_clear_denies_when_the_overeaten_char_is_semantic():
    """An empty rest, but the loop's own alphabet overlaps a char that CAN
    follow the rule as semantic content (``sem_follow_table``) — denied."""
    cc = IrCharClass(IrRange(IrChr(97), IrChr(99)))  # [a-c]
    nz = IrRule(
        "nz", IrAlternation(IrSequence(item(cc, lo=0, hi=None))), semantic=False
    )
    items = [item(IrRuleRef("nz"), lo=0, hi=None)]
    shaped = IrRule("shaped", IrAlternation(IrSequence(*items)))
    top = IrRule(
        "top",
        IrAlternation(IrSequence(item(IrRuleRef("shaped")), item(IrLiteral("a")))),
    )
    analysis = make_analysis(top, shaped, nz, start="top")
    scope = Scope("shaped", analysis.follow["shaped"])
    assert sem_follow_clear(analysis, items, 0, scope) is False


# ── exit_is_noise (the SG_MATCH licence) ───────────────────────────────────


def test_exit_is_noise_denies_on_nullable_semantic_follower():
    """A nullable but ``semantic=True`` follower after the loop denies the
    licence — the exit could steal semantic content, not just noise."""
    nz = noise_rule("nz", IrSequence(item(WS, lo=0, hi=None)))
    z = IrRule(
        "z",
        IrAlternation(
            IrSequence(item(IrLiteral(""))), IrSequence(item(IrLiteral("z")))
        ),
    )
    loop_item = item(IrRuleRef("nz"), lo=0, hi=None)
    items = [loop_item, item(IrRuleRef("z"), lo=0, hi=1)]
    root = IrRule("root", IrAlternation(IrSequence(*items)))
    analysis = make_analysis(root, nz, z, start="root")
    assert exit_is_noise(analysis, items, 0) is False


def test_exit_is_noise_denies_on_empty_rest():
    """An empty rest (the loop is the arm's last item) denies the licence —
    the exit is then the rule's FOLLOW, whose noise-ness this arm-local walk
    cannot see."""
    nz = noise_rule("nz", IrSequence(item(WS, lo=0, hi=None)))
    items = [item(IrRuleRef("nz"), lo=0, hi=None)]
    root = IrRule("root", IrAlternation(IrSequence(*items)))
    analysis = make_analysis(root, nz, start="root")
    assert exit_is_noise(analysis, items, 0) is False


def test_exit_is_noise_licenses_a_required_noise_follower():
    """A required (``lo>=1``) non-semantic follower licenses the take — the
    exit boundary is itself noise."""
    nz = noise_rule("nz", IrSequence(item(WS, lo=0, hi=None)))
    nz2 = noise_rule("nz2", IrSequence(item(IrLiteral(";"))))
    items = [item(IrRuleRef("nz"), lo=0, hi=None), item(IrRuleRef("nz2"), lo=1, hi=1)]
    root = IrRule("root", IrAlternation(IrSequence(*items)))
    analysis = make_analysis(root, nz, nz2, start="root")
    assert exit_is_noise(analysis, items, 0) is True


def test_exit_is_noise_licenses_an_optional_noise_only_run_to_arm_end():
    """A run of optional non-semantic refs to the arm's end (GBNF ``grammar``'s
    trailing ``n? tail-comment?`` shape) licenses the take."""
    nz = noise_rule("nz", IrSequence(item(WS, lo=0, hi=None)))
    nz2 = noise_rule("nz2", IrSequence(item(IrLiteral(";"))))
    items = [item(IrRuleRef("nz"), lo=0, hi=None), item(IrRuleRef("nz2"), lo=0, hi=1)]
    root = IrRule("root", IrAlternation(IrSequence(*items)))
    analysis = make_analysis(root, nz, nz2, start="root")
    assert exit_is_noise(analysis, items, 0) is True


# ── probe_candidate (P5 uniqueness + refutation licence) ──────────────────


def name_ws_headers(*extra: IrRule, start: str, headers: tuple[IrRule, ...]):
    """A hand grammar: ``name`` ([a-z]+), a noise ``ws``, and the given header
    rules, wired to a ``start`` rule that references every header (so each is
    reachable)."""
    name = IrRule(
        "name",
        IrAlternation(IrSequence(item(IrCharClass(IrRange(IrChr("a"), IrChr("z")))))),
    )
    ws = noise_rule("ws", IrSequence(item(WS, lo=0, hi=None)))
    return make_analysis(name, ws, *headers, *extra, start=start)


def test_probe_candidate_none_when_two_distinct_headers_cover_the_overlap():
    """Two distinct header-shaped rules (``name ws+ "::="`` and
    ``name ws+ "="``), both covering the overlap via the same ``R`` — the spec
    is not unique, so no probe is licensed (the decision stays an island)."""
    h1 = IrRule(
        "h1",
        IrAlternation(
            IrSequence(
                item(IrRuleRef("name")),
                item(IrRuleRef("ws"), lo=1, hi=None),
                item(IrLiteral("::="), lo=1, hi=1),
            )
        ),
    )
    h2 = IrRule(
        "h2",
        IrAlternation(
            IrSequence(
                item(IrRuleRef("name")),
                item(IrRuleRef("ws"), lo=1, hi=None),
                item(IrLiteral("="), lo=1, hi=1),
            )
        ),
    )
    root = IrRule(
        "root",
        IrAlternation(IrSequence(item(IrRuleRef("h1")), item(IrRuleRef("h2")))),
    )
    analysis = name_ws_headers(root, start="root", headers=(h1, h2))
    overlap = CharSet.from_chars("a")
    assert probe_candidate(analysis, frozenset({"ws"}), overlap) is None


def test_probe_candidate_none_when_lead_char_follows_r_elsewhere():
    """A single header (``name ws+ "::="``), but ``name`` is also directly
    followed by ``":"`` (``L``'s lead char) elsewhere in the grammar — the
    refutation licence fails, so no probe is licensed."""
    h1 = IrRule(
        "h1",
        IrAlternation(
            IrSequence(
                item(IrRuleRef("name")),
                item(IrRuleRef("ws"), lo=1, hi=None),
                item(IrLiteral("::="), lo=1, hi=1),
            )
        ),
    )
    other = IrRule(
        "other",
        IrAlternation(
            IrSequence(item(IrRuleRef("name")), item(IrLiteral(":"), lo=1, hi=1))
        ),
    )
    root = IrRule(
        "root",
        IrAlternation(IrSequence(item(IrRuleRef("h1")), item(IrRuleRef("other")))),
    )
    analysis = name_ws_headers(root, start="root", headers=(h1, other))
    overlap = CharSet.from_chars("a")
    assert probe_candidate(analysis, frozenset({"ws"}), overlap) is None


def test_probe_candidate_finds_the_unique_spec_with_no_interference():
    """The positive control: one header, no competing spec, no refutation —
    ``probe_candidate`` resolves the ``(R, noise root, L)`` triple."""
    h1 = IrRule(
        "h1",
        IrAlternation(
            IrSequence(
                item(IrRuleRef("name")),
                item(IrRuleRef("ws"), lo=1, hi=None),
                item(IrLiteral("::="), lo=1, hi=1),
            )
        ),
    )
    root = IrRule("root", IrAlternation(IrSequence(item(IrRuleRef("h1")))))
    analysis = name_ws_headers(root, start="root", headers=(h1,))
    overlap = CharSet.from_chars("a")
    assert probe_candidate(analysis, frozenset({"ws"}), overlap) == (
        "name",
        "ws",
        "::=",
    )


# ── structured_arm_gate (Task 4/4b): the empty-arm ARM gate ────────────────


def test_structured_arm_gate_denies_on_two_nullable_arms():
    """Two nullable (but non-empty) arms deny ``structured_arm_gate`` outright
    — the licence demands EXACTLY one nullable escape arm, so two candidates
    (``len(nullable) != 1``) make the escape choice itself ambiguous and the
    function returns ``None`` before ever inspecting noise leads."""
    ws = noise_rule("ws", IrSequence(item(WS, lo=0, hi=None)))
    arm0 = IrSequence(
        item(IrRuleRef("ws"), lo=0, hi=1), item(IrLiteral("x"), lo=0, hi=1)
    )
    arm1 = IrSequence(
        item(IrRuleRef("ws"), lo=0, hi=1), item(IrLiteral("y"), lo=0, hi=1)
    )
    a = IrRule("a", IrAlternation(arm0, arm1))
    top = IrRule("top", IrAlternation(IrSequence(item(IrRuleRef("a")))))
    analysis = make_analysis(top, a, ws, start="top")
    arms = [[i for i in arm if isinstance(i, IrItem)] for arm in (arm0, arm1)]
    assert structured_arm_gate(analysis, arms, "a") is None


# ── exact_against_follower ─────────────────────────────────────────────────


def _loop(
    source: str, rule: str = "root"
) -> tuple[GrammarAnalysis, IrRuleRef, list[IrItem], Scope]:
    """``source``'s analysis, the unbounded loop's unit in ``rule``'s first arm,
    the items after it, and the arm's scope."""
    analysis = GrammarAnalysis(
        lift_optional_nullables(compile_text(source, flavour="gbnf").codegen_grammar)
    )
    arm = list(analysis.rules[rule].body[0])
    k = next(i for i, it in enumerate(arm) if it.quantifier.upper() is None)
    unit = arm[k].atom
    assert isinstance(unit, IrRuleRef)
    return analysis, unit, arm[k + 1 :], Scope(rule, analysis.follow[rule])


@pytest.mark.parametrize(
    ("units", "exact"),
    [
        ('ws ::= [ ]+\nnl ::= " " "\\n"\n', False),
        ('ws ::= "#" "#"?\nnl ::= "#" "x"\n', False),
        ('ws ::= " " | cl\ncl ::= "#" [a-z]* "\\n"\nnl ::= cl\n', False),
        ('ws ::= " " | cm\ncm ::= "#" [a-z]*\nnl ::= cm "\\n"\n', False),
        ('ws ::= " " | cl\ncl ::= "#" [a-z]* "\\n"\nnl ::= ";"\n', True),
        ('ws ::= " " | nl " "\nnl ::= "\\n"\n', True),
    ],
    ids=[
        "run",
        "bounded",
        "whole",
        "prefix",
        "leads-apart",
        "unit-is-follower-and-more",
    ],
)
def test_exact_against_follower(units: str, exact: bool) -> None:
    """Refused where a unit runs on past a shorter one into the follower, or
    is the whole of, or a proper prefix of, one of its strings; kept where
    their leads are apart, or where the only unit sharing the follower's
    start is a whole follower and more (``c-wsp ::= WSP | c-nl WSP`` before
    ``c-nl``)."""
    analysis, unit, rest, scope = _loop(
        '# @non-semantic ws nl cl cm\nroot ::= "a" ws* nl "b"\n' + units
    )
    assert exact_against_follower(analysis, unit, rest, scope) is exact


@pytest.mark.parametrize(
    ("source", "rule", "length", "runs_on"),
    [
        ('root ::= "a" ws* e nl "b"\ne ::= "!"?\n', "root", 2, False),
        ('root ::= "a" ws* e nl "b"\ne ::= "!"*\n', "root", 2, False),
        ('root ::= x nl "b"\nx ::= "a" ws*\n', "x", 0, True),
    ],
    ids=["vanishing-optional", "vanishing-run", "into-the-caller"],
)
def test_the_follower_reads_past_what_can_vanish(
    source: str, rule: str, length: int, runs_on: bool
) -> None:
    """The follower ends at its first required item that cannot vanish, and
    where the arm runs out first it reads on into what follows the rule;
    either way ``#x`` begins ``nl``'s ``#x\\n``, and the gate is refused."""
    analysis, unit, rest, scope = _loop(
        "# @non-semantic ws nl cm e\n"
        + source
        + 'ws ::= " " | cm\ncm ::= "#" [a-z]*\nnl ::= cm "\\n"\n',
        rule,
    )
    items, after = follower(analysis, rest, scope)
    assert (len(items), after is not None) == (length, runs_on)
    assert exact_against_follower(analysis, unit, rest, scope) is False


def test_where_only_the_end_of_the_input_follows_nothing_does() -> None:
    """An arm that ends the input reads nothing past it, and asks for no site
    index."""
    analysis, _unit, rest, scope = _loop(
        '# @non-semantic ws\nroot ::= "a" ws*\nws ::= " " | "#" [a-z]*\n'
    )
    assert follower(analysis, rest, scope) == (rest, None)
    assert not analysis.follows.runs


def test_a_loop_whose_body_can_be_its_noise_alone_gets_no_scan_gate():
    """``y*`` before ``z?``: ``y``'s first arm is a run of ``z`` alone, the very
    run the skip-then-peek gate would skip, so no ``SG_SCAN`` gate is stored for
    the loop — the skip would take a whole iteration and leave nothing to peek."""
    analysis = text_analysis(
        'root ::= "a" z "a" | [a;] y* z? | y y\nx ::= z "ab" z+ | z "ab" y*\n'
        'y ::= z* z | z* "ab" z\nz ::= "b"+\n'
    )
    loops = [
        item
        for item in body_items(analysis)
        if str(item.atom) == "y" and item.quantifier.repeats()
    ]
    assert loops
    for loop in loops:
        gate = analysis.taxonomy.ready_loop_gates.get(id(loop))
        assert not (isinstance(gate, ScanGate) and gate.kind == SG_SCAN)


# ── a skip only where the take cannot start inside the skipped run ─────────


@pytest.mark.parametrize(
    ("source", "rule", "note"),
    [
        (
            'root ::= x? z? "b"\nx ::= "a" | z "c"\nz ::= "a"\n',
            "root",
            "root[0]: loop over-eats soft FOLLOW, not gatable",
        ),
        (
            'root ::= x? w? z? "b"\nx ::= z "c" | w "a"\nz ::= "a"\nw ::= "d"\n',
            "root",
            "root[0]: loop over-eats soft FOLLOW, not gatable",
        ),
        (
            'root ::= x w? z? "b"\nx ::= "" | z "c" | w "a"\nz ::= "a"\nw ::= "d"\n',
            "x",
            "x: arm 2 FIRST hits FOLLOW",
        ),
    ],
    ids=["loop-direct-content", "loop-content-in-the-run", "empty-arm"],
)
def test_no_skip_gate_where_the_take_starts_inside_the_run(
    source: str, rule: str, note: str
) -> None:
    """A gate that skips a run of ``z``/``w`` before it peeks reads the take
    past the run, so it is refused wherever the take's own content can begin
    with a character that starts the run: ``x``'s ``"a"`` at the cursor, or
    the ``"a"`` after ``w`` that the run eats as a ``z``. The decision falls to
    the attempt tier."""
    analysis = text_analysis(source)
    assert not [n for n in analysis.demoted.get(rule, ()) if "structured" in n]
    assert note in analysis.conflicts[rule]
    assert rule in analysis.taxonomy.attempts


@pytest.mark.parametrize(
    ("source", "text", "model"),
    [
        (
            'root ::= x? z? "b"\nx ::= "a" | z "c"\nz ::= "a"\n',
            "ab",
            "Root(XArm1('a'))",
        ),
        (
            'root ::= x? w? z? "b"\nx ::= z "c" | w "a"\nz ::= "a"\nw ::= "d"\n',
            "dab",
            "Root(XArm2(W('d')))",
        ),
        (
            'root ::= x w? z? "b"\nx ::= "" | z "c" | w "a"\nz ::= "a"\nw ::= "d"\n',
            "dab",
            "Root(XArm2(W('d')))",
        ),
    ],
    ids=["loop-direct-content", "loop-content-in-the-run", "empty-arm"],
)
def test_the_take_a_skip_would_have_passed_is_the_model(
    source: str, text: str, model: str
) -> None:
    """The first slot takes, as leftmost-longest keeps it; the skip built the
    model where ``x`` is absent and the run went to ``w``/``z``."""
    assert answers(source, f"structured-take-{text}-{len(source)}", text) == (
        model,
        model,
    )
