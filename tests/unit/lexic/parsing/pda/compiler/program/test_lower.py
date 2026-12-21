"""Tests for lexic.parsing.pda.compiler.program.lower — the flat int-coded
lowering pass.

The specialised op-codes lower's own ``optimize_program`` call produces
(``OP_VSTR``/``OP_LIT1``/``OP_LEAF1``) are pinned in
``tests/unit/lexic/parsing/pda/compiler/program/specialize/test_passes.py``; this
file targets ``flatten_clones``'s own base contributions: build-mode
assignment and per-item quantifier/gate flattening, through the same
``pda_from_text``/``only_arm`` compiler seam.
"""

from __future__ import annotations

from lexic.parsing.pda.compiler.program.flatten import all_clones
from lexic.parsing.pda.compiler.program.opcodes import (
    BUILD_SEQ,
    BUILD_VALUE_STR,
    GATE_STOP,
    HI_UNBOUNDED,
)
from tests.unit.lexic.parsing.pda.analysis.test_analysis import stop_set_notes
from tests.unit.lexic.parsing.pda.compiler.test_clones import only_arm, pda_from_text


def test_a_sequence_rule_with_bound_fields_gets_build_seq():
    """A rule with two bound fields flattens to BUILD_SEQ."""
    pda = pda_from_text('root ::= a b\na ::= [0-9]+\nb ::= "x"\n')
    assert pda.program.start.mode == BUILD_SEQ


def test_a_value_str_rule_gets_build_value_str():
    """The nested all-terminal digit-run rule flattens to BUILD_VALUE_STR."""
    pda = pda_from_text('root ::= a b\na ::= [0-9]+\nb ::= "x"\n')
    a_clone = only_arm(pda.program.start).payloads[0]
    assert a_clone.mode == BUILD_VALUE_STR


def test_an_unbounded_repeat_item_flattens_hi_to_the_unbounded_sentinel():
    """A ``+`` loop's upper bound flattens to HI_UNBOUNDED, not a real int."""
    pda = pda_from_text("root ::= [0-9]+\n")
    arm = only_arm(pda.program.start)
    assert arm.los == (1,)
    assert arm.his == (HI_UNBOUNDED,)


def test_a_bounded_item_flattens_its_exact_lo_and_hi():
    """An exactly-once item flattens lo == hi == 1."""
    pda = pda_from_text('root ::= "a"\n')
    arm = only_arm(pda.program.start)
    assert arm.los == (1,)
    assert arm.his == (1,)


def test_a_single_char_loop_item_flattens_a_stop_set_gate():
    """A digit-run loop gets a GATE_STOP gate over its own char set."""
    pda = pda_from_text('root ::= [0-9]+ "x"\n')
    arm = only_arm(pda.program.start)
    assert arm.gate_kinds[0] == GATE_STOP
    chars, negated = arm.gate_data[0]
    assert negated is False
    assert chars == frozenset("0123456789")


def test_a_stealing_rules_sole_arm_is_entered_where_its_span_is_checked():
    """``item``'s extent proof declines, so it attempts. Its two-item arm,
    entered alone when it is the only one admitted, runs as a leaf carrying
    the rule's take: matched whole, its span checked, a miss asking the
    island. The one-item arm stays framed, carrying the take too, so a
    sub-run it roots that misses asks the island as well."""
    pda = pda_from_text('root ::= item+ ";"?\nitem ::= [a;] | "a"+ "a"\n')
    clones = all_clones([pda.program.start])
    item = next(one for one in clones if one.name == "item" and one.attempt)
    subs = {entry[4].selectors[0][2].n: entry[4] for entry in item.attempt[1]}
    assert item.longest is not None and item.longest.steals
    assert subs[2].leaf and subs[2].longest is item.longest
    assert not subs[1].leaf and subs[1].longest is item.longest


TAKEN_AND_ATTEMPTED = 'root ::= "a" z | z* "b"+\nz ::= ";" [ab]* | "a" "b"?\n'
"""``z``'s ``[ab]*`` is taken longest, and its ``"b"?`` meets the ``"b"+`` after
``z*``, so ``z`` attempts too: one rule, both licences."""


def test_an_attempted_rules_entries_carry_its_non_stealing_take():
    """``z``'s take does not steal, yet each attempt entry carries it, both arms
    of terminals entered as leaves: an entry matched without the take would
    run ``[ab]*`` over the ``b`` that ``"b"+`` needs, its span unchecked."""
    demoted, conflicts = stop_set_notes(TAKEN_AND_ATTEMPTED, "z")
    assert demoted == ["z[1]: loop stop-set taken longest"]
    assert conflicts == ["z[1]: loop overlap, not gatable"]
    pda = pda_from_text(TAKEN_AND_ATTEMPTED)
    clones = all_clones([pda.program.start])
    z = next(one for one in clones if one.name == "z" and one.attempt)
    assert z.longest is not None and not z.longest.steals
    subs = [entry[4] for entry in z.attempt[1]]
    assert [sub.selectors[0][2].n for sub in subs] == [2, 2]
    assert all(sub.leaf and sub.longest is z.longest for sub in subs)
