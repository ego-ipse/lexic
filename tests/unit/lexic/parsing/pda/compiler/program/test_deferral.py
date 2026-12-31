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
from lexic.parsing.products import model_product
from tests.paths import GROUND_TRUTH
from tests.unit.lexic.parsing.pda.runtime.kernel.deferral.deferral_support import (
    fuzz_grammar,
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


def test_an_owner_arm_is_a_framed_clones_and_marks_only_its_owners() -> None:
    """Every marked arm belongs to a framed clone, is one mark per item, and
    marks only items whose code the kernel matches as a span or iterates by
    attempt; the loop's own arm, inside the leaf, is cleared."""
    program = _vyx("lex")
    marked = _marked_arms(program)
    assert marked
    for clone, arm in marked:
        assert not clone.leaf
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
    assert deferral is not None
    assert deferral.withheld
    assert all(name.endswith("[0]") for name in deferral.withheld)
    owners = _owners(program)
    assert set(owners) == {"w[0]"}
    for clone in all_clones([program.start]):
        if clone.name == "w":
            for arm in clone_arms(clone):
                assert arm.kinds[0] == OP_GRP
                assert arm.his[0] == -1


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
