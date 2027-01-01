"""Tests for lexic.parsing.pda.compiler.program.deferral — which items own a deferred span.

The analysis marks a deferred loop on the item that runs it; the flattener
carries that mark to the loop's own arm; :func:`mark_deferred` lifts it to the
OWNER — the framed clone's item whose frame-less descent reaches the loop —
and clears it everywhere else. The owners are read off real programs: vyx's
@lexical seat, where the deferral was built for, and small grammars that each
hold one shape the marking must tell apart.
"""

from __future__ import annotations

import pytest

from lexic.compile import Directives, compile_text
from lexic.parsing.pda.compiler.program import lower
from lexic.parsing.pda.compiler.program.deferral import (
    SPAN_OPS,
    Deferral,
    mark_deferred,
)
from lexic.parsing.pda.compiler.program.flatten import (
    FlatArm,
    FlatClone,
    PdaProgram,
    all_clones,
    clone_arms,
)
from lexic.parsing.pda.compiler.program.opcodes import (
    GATE_ATTEMPT,
    OP_GRP,
    OP_REF,
    OP_V1,
    OP_VSTR,
)
from lexic.parsing.pda.core.charsets import CharSet
from lexic.parsing.pda.core.loopback import Loopback
from lexic.parsing.pda.runtime import matchers
from lexic.parsing.pda.runtime.kernel import driver, execution
from lexic.parsing.pda.runtime.matchers import match_cc
from lexic.parsing.products import model_product
from tests.paths import GROUND_TRUTH
from tests.unit.lexic.parsing.pda.runtime.kernel.deferral.deferral_support import (
    fuzz_grammar,
    watched,
)
from tools.benchmark.cases.directives import DIRECTIVES

SEPARATOR = Loopback(
    CharSet.from_chars("\\"),
    (((CharSet.from_chars("\\"), CharSet.from_chars("n")), True),),
)
"""The loopback of a run that takes the backslash a ``\\n`` separator starts
with: the separator is a complete FOLLOW derivation, so its window is one a
text may end inside."""

SEPARATED = (
    'root ::= "<" line ("\\\\" "n" (line | num))* ">"\n'
    "line ::= [a-z\\\\]+\nnum ::= [0-9]+\n"
)
"""``line``'s run is a frame-less leaf two framed items reach: ``root``'s first
line, and the group a later line stands in."""

ENCLOSED = 'root ::= "<" w ("\\\\" "n" (w | n))* ">"\nw ::= ([a\\\\]+)*\nn ::= [0-9]+\n'
"""``w``'s repetition sits inside ``w`` itself, around the run its loopback
heads: the inner run is not an end of ``w``'s span, so it is withheld, and
``w``'s attempted iteration owns the stops."""


def _program(source: str, directives: Directives | None = None) -> PdaProgram:
    """``source``'s flat predictive program."""
    compiled = compile_text(
        source,
        cache_key=f"deferral-{hash(source)}-{directives}",
        directives=directives or Directives(),
    )
    return model_product(compiled.codegen_grammar, compiled.product).pda.program


def _vyx(view: str) -> PdaProgram:
    """vyx's program on its plain seat or its @lexical one."""
    lexical, _noise = DIRECTIVES["vyx"]
    directives = Directives(
        lexical=frozenset(lexical) if view == "lex" else frozenset()
    )
    return _program((GROUND_TRUTH / "vyx.gbnf").read_text(), directives)


def _owners(program: PdaProgram) -> dict[str, list[tuple[str, Loopback]]]:
    """Each owner item ``clone[i]`` with the payload it owns through and the
    loopback it carries."""
    found: dict[str, list[tuple[str, Loopback]]] = {}
    for clone in all_clones([program.start]):
        for arm in clone_arms(clone):
            for i, loopback in enumerate(arm.deferred or ()):
                if loopback is not None:
                    payload = arm.payloads[i]
                    name = payload.name if isinstance(payload, FlatClone) else ""
                    found.setdefault(f"{clone.name}[{i}]", []).append((name, loopback))
    return found


def _marked_arms(program: PdaProgram) -> list[tuple[FlatClone, FlatArm]]:
    """Every arm carrying a mark, with its clone."""
    return [
        (clone, arm)
        for clone in all_clones([program.start])
        for arm in clone_arms(clone)
        if arm.deferred is not None
    ]


# ── vyx: the owners the deferral was built for ─────────────────────────


def test_the_vyx_lexical_seat_defers_to_its_separator_alone() -> None:
    """One loopback, shared by every owner: the backslash of ``\\n``."""
    deferral = _vyx("lex").deferral
    assert isinstance(deferral, Deferral)
    assert deferral.loopbacks == (SEPARATOR,)
    assert deferral.shared
    assert deferral.withheld == ()
    assert deferral.unowned == ()


def test_an_owner_arm_is_a_framed_clones_and_marks_only_its_owners() -> None:
    """Every marked arm belongs to a framed clone, is one mark per item, and
    marks only items whose code the kernel matches as a span or iterates by
    attempt; the loop's own arm, inside the leaf, is cleared."""
    program = _vyx("lex")
    marked = _marked_arms(program)
    assert marked
    for clone, arm in marked:
        assert not clone.leaf
        assert arm.deferred is not None
        assert len(arm.deferred) == arm.n
        for i, loopback in enumerate(arm.deferred):
            if loopback is not None:
                kind, gate = arm.kinds[i], arm.gate_kinds[i]
                iterated = kind in (OP_REF, OP_GRP) and gate == GATE_ATTEMPT
                assert kind in SPAN_OPS or iterated
    for clone in all_clones([program.start]):
        if clone.leaf:
            assert all(arm.deferred is None for arm in clone_arms(clone))


def test_the_plain_seat_defers_nothing() -> None:
    """Plain vyx attempts its loops instead: no deferral, and no arm marked."""
    program = _vyx("plain")
    assert program.deferral is None
    assert not _marked_arms(program)


def test_a_program_with_no_deferred_loop_defers_nothing() -> None:
    """A stop-set that exits where it stands marks nothing, and the program's
    deferral is ``None`` — the plain kernel runs every text."""
    program = _program('root ::= "<" [a-z]+ ">"\n')
    assert program.deferral is None
    assert not _marked_arms(program)


def test_marking_twice_finds_nothing_the_second_time() -> None:
    """The marks are lifted to the owners and cleared on the loops, so the
    flattener's item marks are spent: a second pass sees owner marks only on
    framed arms and lifts nothing new from leaves."""
    program = _program(SEPARATED)
    before = _owners(program)
    assert isinstance(program.start, FlatClone)
    again = mark_deferred([program.start])
    assert again is not None
    assert _owners(program) == before


# ── a run two framed items reach ───────────────────────────────────────


def test_a_leaf_two_framed_items_reach_is_owned_by_both() -> None:
    """``line``'s run is owned where ``root`` matches its first line as one
    character class span, and where a later line's group matches it."""
    program = _program(SEPARATED)
    owners = _owners(program)
    assert set(owners) == {"root[1]", "[0]"}
    assert owners["root[1]"] == [("line", SEPARATOR)]
    assert owners["[0]"] == [("line", SEPARATOR)]
    root = program.start
    assert isinstance(root, FlatClone)
    (arm,) = clone_arms(root)
    assert arm.kinds[1] in (OP_V1, OP_VSTR)
    assert arm.deferred == (None, SEPARATOR, None, None)


def test_the_deferral_positions_are_its_loopbacks_candidates() -> None:
    """Every ``\\n``, and no other backslash."""
    deferral = _program(SEPARATED).deferral
    assert deferral is not None
    text = "<a\\nb\\\\c\\n1\\b>"
    assert deferral.positions(text) == [2, 8]
    assert deferral.positions("<ab\\c>") == []


# ── a repetition around the run, inside the owner ──────────────────────


def test_a_repetition_inside_the_owner_withholds_the_inner_run() -> None:
    """``([a\\\\]+)*``: the inner run's stops are not ends of ``w``'s span, so
    the items holding it are withheld, and ``w``'s attempted iteration — the
    repetition itself — owns the stops."""
    program = _program(ENCLOSED)
    deferral = program.deferral
    assert isinstance(deferral, Deferral)
    assert deferral.withheld
    assert all(name.endswith("[0]") for name in deferral.withheld)
    owners = _owners(program)
    assert set(owners) == {"w[0]"}
    for clone in all_clones([program.start]):
        if clone.name == "w":
            for arm in clone_arms(clone):
                assert arm.kinds[0] == OP_GRP
                assert arm.his[0] == -1


# ── loops without an owner ─────────────────────────────────────────────

NOBODY = """root ::= r* q+
q ::= r | s+
r ::= "a"
s ::= [a;]+
"""
"""``s``'s run stands in a loop whose iterations push frames: no item can hold
its stops."""

ELSEWHERE = """root ::= q*
q ::= r | r s | s+
r ::= "b" ";"?
s ::= "a" | [ab]+
"""
"""``s``'s run has an owner where ``q``'s third arm repeats it, and is withheld
where another arm runs it: its stops are not held everywhere."""


WITHIN = """root ::= p+ q*
p ::= "ab" q+
q ::= [b;]+
"""
"""``p``'s repeated ``q`` is withheld, and the run stands inside it."""

BEHIND_AN_ATTEMPT = """root ::= q+
q ::= r [ab]* | [ab]+
r ::= [a;]+
s ::= "b"
"""
"""``q``'s entries are attempted, and ``r`` runs where one lands, with no item
over it."""

LANDED = """root ::= q* s*
q ::= "a" r | [ab]+ | [b;] r
r ::= [b;]*
s ::= "ba"
"""
"""The same, where the entry is a dispatch clone that lands on the leaf."""

MANDATORY = """root ::= s? q+ r*
q ::= r [ab]* | "b"+
r ::= [a;]+
s ::= [a;]* "b"
"""
"""``root`` owns ``q``'s attempted rounds; its first one is entered instead."""

HELD = """root ::= q* s*
q ::= s | r [b;]*
r ::= [a;]+
s ::= "b"
"""
"""``r``'s run has a loopback, and an item holds it wherever it runs."""


def _unparked(source: str, text: str, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The marked class loops that ran past one of their stops in a parse of
    ``text`` while no take over that run was parked: asked of the run, not of
    the tables the marking reads."""
    marked: dict[tuple[int, int], tuple[str, Loopback]] = {}
    ran: list[tuple[str, int, int]] = []

    def marking(roots: list[FlatClone]) -> Deferral | None:
        """The marking, with the item marks it consumes read first."""
        for clone in all_clones(roots):
            for arm in clone_arms(clone):
                for i, loopback in enumerate(arm.deferred or ()):
                    if loopback is not None:
                        marked[id(arm), i] = (f"{clone.name}[{i}]", loopback)
        return mark_deferred(roots)

    def matching(text: str, arm: FlatArm, i: int, pos: int) -> int:
        """The matcher, noting a marked run that passes a stop."""
        end = match_cc(text, arm, i, pos)
        name, loopback = marked.get((id(arm), i), ("", None))
        if loopback and any(loopback.at(text, at) for at in range(pos + 1, end)):
            ran.append((name, pos, end))
        return end

    monkeypatch.setattr(lower, "mark_deferred", marking)
    for module in (matchers, execution, driver):
        monkeypatch.setattr(module, "match_cc", matching)
    compiled = compile_text(source, cache_key=f"unparked-{hash(source)}")
    product = model_product(compiled.codegen_grammar, compiled.product)
    kernel, _answer = watched(compiled, product, text)
    spans = [(park.pos, park.end) for park in kernel.parks_made]
    assert ran
    return [
        name
        for name, pos, end in ran
        if not any(start <= pos and end <= stop for start, stop in spans)
    ]


def test_a_program_whose_loops_have_no_owner_names_them() -> None:
    """Nothing can park, so no text defers; the record still says which loops
    drop their stops."""
    program = _program(NOBODY)
    deferral = program.deferral
    assert isinstance(deferral, Deferral)
    assert deferral.loopbacks == ()
    assert deferral.positions("aa;a") == []
    assert not _marked_arms(program)
    assert [(loop.name, loop.run) for loop in deferral.unowned] == [
        ("s[0]", (frozenset("a;"), False))
    ]


@pytest.mark.parametrize(
    ("source", "text", "loops"),
    [
        (NOBODY, "a;a", ["s[0]"]),
        (ELSEWHERE, "aab;b", ["s[0]"]),
        (WITHIN, "abb;", ["q[0]"]),
        (BEHIND_AN_ATTEMPT, ";;;ab", ["q-arm1[1]", "r[0]"]),
        (MANDATORY, "a;ba;", ["q-arm1[1]", "r[0]"]),
    ],
    ids=[
        "nobody",
        "elsewhere",
        "within",
        "behind-an-attempt",
        "mandatory",
    ],
)
def test_a_loop_that_runs_past_a_stop_nobody_parks_is_named(
    source: str, text: str, loops: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """However the run is reached, the program says that its stops are lost."""
    unparked = _unparked(source, text, monkeypatch)
    deferral = _program(source).deferral
    assert isinstance(deferral, Deferral)
    assert sorted(loop.name for loop in deferral.unowned) == loops
    assert unparked and set(unparked) <= set(loops)


def test_a_leaf_an_entry_lands_on_is_run_by_no_owner() -> None:
    """No frame walks a dispatch clone's item, so it owns nothing."""
    deferral = _program(LANDED).deferral
    assert isinstance(deferral, Deferral)
    assert deferral.withheld == ()
    assert [loop.name for loop in deferral.unowned] == ["r[0]", "r[0]"]


@pytest.mark.parametrize("beside", ["", 'p ::= q ";"\n'], ids=["alone", "an-exit"])
def test_an_exit_elsewhere_does_not_hide_a_loop(beside: str) -> None:
    """A rule that leaves the loop at ``;`` gates it there, and its stops at
    ``a`` are lost all the same."""
    source = """root ::= q r*
q ::= "a" | [a;]+
r ::= "a" [b;]*
"""
    deferral = _program(source + beside).deferral
    assert isinstance(deferral, Deferral)
    assert [loop.name for loop in deferral.unowned] == ["q[0]"]


def test_a_loop_held_wherever_it_runs_is_not_named(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every run past a stop is parked, and the program calls itself complete."""
    deferral = _program(HELD).deferral
    assert isinstance(deferral, Deferral)
    assert deferral.unowned == ()
    assert _unparked(HELD, "a;a", monkeypatch) == []


@pytest.mark.parametrize(
    ("source", "loop", "run"),
    [(ELSEWHERE, "s[0]", "ab"), (WITHIN, "q[0]", "b;")],
    ids=["the-item-itself", "inside-the-item"],
)
def test_a_loop_owned_in_one_place_and_withheld_in_another_is_named(
    source: str, loop: str, run: str
) -> None:
    """An owner elsewhere does not hold the stops of the run nobody holds."""
    program = _program(source)
    deferral = program.deferral
    assert isinstance(deferral, Deferral)
    assert _owners(program)
    assert deferral.withheld
    assert {(found.name, found.run) for found in deferral.unowned} == {
        (loop, (frozenset(run), False))
    }


# ── sub-run roots that can hold a park ─────────────────────────────────


def test_a_sub_run_root_reaching_an_owner_is_marked_where_nothing_forks() -> None:
    """D-3-116: attempted entries reach owners, and no attempted loop marks
    sub-run roots, so the deferral marks the roots that can hold a park."""
    program = _program(fuzz_grammar(3, 116))
    assert program.deferral is not None
    clones = all_clones([program.start])
    parked = [clone for clone in clones if clone.park_root]
    assert parked
    assert not any(clone.sub_root for clone in clones)


def test_no_root_is_park_marked_where_the_sub_root_marks_cover_it() -> None:
    """Where an attempted loop forks, every sub-run root is already marked
    ``sub_root``, and the deferral marks none of its own."""
    program = _vyx("lex")
    clones = all_clones([program.start])
    assert any(clone.sub_root for clone in clones)
    assert not any(clone.park_root for clone in clones)


@pytest.mark.parametrize("name", ["d-3-116", "lex", "plain"])
def test_a_root_marks_its_start_exactly_where_it_is_either_root(name: str) -> None:
    """``marks_start`` is the fold of ``sub_root`` and ``park_root`` on every
    clone — park-marked (D-3-116), sub-root-marked (vyx lex) and deferring
    nothing (vyx plain) — so the one lane a sub-run's entry reads agrees with
    both."""
    program = _program(fuzz_grammar(3, 116)) if name == "d-3-116" else _vyx(name)
    clones = all_clones([program.start])
    assert any(clone.marks_start for clone in clones)
    for clone in clones:
        assert clone.marks_start is (clone.sub_root or clone.park_root), clone.name


# ── the record ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("loopbacks", "shared"),
    [((SEPARATOR,), True), ((SEPARATOR, Loopback(CharSet.from_chars(";"), ())), False)],
    ids=["one", "two"],
)
def test_a_deferral_is_shared_only_over_one_loopback(
    loopbacks: tuple[Loopback, ...], shared: bool
) -> None:
    """Shared means every owner's candidate is every window position."""
    assert Deferral(loopbacks, ()).shared is shared


def test_a_deferrals_positions_over_several_loopbacks_are_each_once_ascending() -> None:
    """The union of each loopback's positions, a position two share once."""
    semi = Loopback(CharSet.from_chars(";", "\\"), ())
    deferral = Deferral((SEPARATOR, semi), ("x[1]",))
    assert deferral.positions("a;\\n;\\b") == [1, 2, 4, 5]
    assert repr(deferral).endswith("withheld=1)")
