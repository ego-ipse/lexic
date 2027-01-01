"""Tests for the cases whose rows parse a list of messages in turn."""

from __future__ import annotations

import random

import pytest

from lexic.compile import Directives, compile_text
from lexic.exceptions import UnsupportedConstructError
from lexic.parsing.products import earley_model, model_product
from tools.benchmark import compare
from tools.benchmark.bench import (
    LEXIC_ROWS,
    MESSAGE_ROWS,
    EngineBuild,
    build_contract,
    one_engine,
    result_identity,
    row_input,
    rows_of,
)
from tools.benchmark.cases.corpora import ground_truth, vyx_lines
from tools.benchmark.cases.grammars import BENCHES, Bench
from tools.benchmark.cases.messages import SEPARATOR, Messages, in_turn, joined
from tools.benchmark.cases.vyx.select import SEED, long_packets, pool
from tools.benchmark.execution.roster import roster
from tools.benchmark.measurement.contract import Observation, digest

IN_TURN = tuple(bench for bench in BENCHES if bench.messages is not None)
GOOD = "!R L2<\nk=v\n>"
OTHER = "!R L2<\nk=w\n>"


def _case(*plain: str) -> Bench:
    """The mixed case over a list of its own."""
    return IN_TURN[0]._replace(messages=Messages(plain, (GOOD,)))


def _messages(bench: Bench) -> Messages:
    """One case's lists."""
    assert bench.messages is not None
    return bench.messages


def test_a_pass_parses_every_message_through_the_one_entry() -> None:
    """Each message reaches the parser alone, in order, and none is skipped."""
    seen: list[str] = []

    def parse(text: str) -> int:
        seen.append(text)
        return len(seen)

    assert in_turn(parse)(joined(("a", "", "b"))) == (1, 2, 3)
    assert seen == ["a", "", "b"]


def test_a_message_holding_the_separator_is_refused() -> None:
    """It would be timed as two messages, neither of which anyone chose."""
    with pytest.raises(ValueError, match="separator"):
        joined(("a", f"b{SEPARATOR}c"))
    with pytest.raises(ValueError, match="empty"):
        joined(())


def test_a_case_with_messages_is_measured_on_its_two_rows_only() -> None:
    """The roster asks for no row the case has no answer to."""
    rows = [tuple(row) for row in roster()]
    for bench in BENCHES:
        held = {row for grammar, row in rows if grammar == bench.name}
        assert held == rows_of(bench)
        assert held == (LEXIC_ROWS if bench.messages is None else MESSAGE_ROWS)
    refused = one_engine(IN_TURN[0], "lexic-mt", 2, False)
    assert refused.parse is None and refused.refusal is not None


def test_a_seat_without_non_semantic_rules_has_no_third_row_to_time() -> None:
    """`lexic-lex-ns` is left out because it would compile what `lexic-lex` does."""
    assert not [bench.name for bench in IN_TURN if bench.non_semantic]


def test_each_row_reads_the_list_its_grammar_was_chosen_for() -> None:
    """The marked grammar has a list of its own, and the contract names it."""
    for bench in IN_TURN:
        lists = _messages(bench)
        for row, texts in (("lexic-pda", lists.plain), ("lexic-lex", lists.marked)):
            scale, document = row_input(bench, row)
            assert scale == "messages"
            assert tuple(document.split(SEPARATOR)) == texts
            contract = build_contract(bench, row, document, 1, True)
            assert contract.scale == "messages"
            assert contract.document_digest == digest(document)


def test_the_vyx_row_still_reads_its_own_documents() -> None:
    """Its history stays comparable: same row set, same text, by digest."""
    vyx = next(bench for bench in BENCHES if bench.name == "vyx")
    assert rows_of(vyx) == LEXIC_ROWS
    assert digest(row_input(vyx, "lexic-pda")[1]) == "5dc9e238e9d96b75"
    assert digest(row_input(vyx, "lexic-mt")[1]) == "0ff20faac135716f"


def test_a_message_the_parser_refuses_costs_the_row_its_number() -> None:
    """One refusal in the list is not averaged away, and it is named."""
    built = one_engine(_case(GOOD, "!Z nothing"), "lexic-pda", None, False)
    assert built.parse is None
    assert built.refusal is not None and "'!Z nothing'" in built.refusal


def _observed(build: EngineBuild) -> Observation:
    """What a worker would report about ``build``'s products."""
    result = result_identity(build)
    return Observation(
        1.0,
        1.0,
        digest(result.text),
        digest(result.shape),
        "accepted",
        None,
        "",
        1,
        0,
        0.0,
    )


def test_one_message_built_differently_fails_the_pair() -> None:
    """A single wrong model among many right ones refuses the comparison."""
    bench = _case(GOOD, OTHER)
    right = one_engine(bench, "lexic-pda", None, False)
    single = bench.compiled.parse
    wrong = EngineBuild(
        in_turn(lambda text: single(GOOD if text == OTHER else text, cores=1)),
        right.document,
        None,
        None,
    )
    contract = build_contract(bench, "lexic-pda", right.document, 1, True)
    base = compare.Arm("x/base", contract, _observed(right))
    assert compare.comparable(base, base._replace(label="x/head"), "x") is None
    with pytest.raises(ValueError, match="did not produce the same result"):
        compare.comparable(base, compare.Arm("x/head", contract, _observed(wrong)), "x")


def test_a_pass_goes_through_the_entry_that_falls_back_to_earley() -> None:
    """A text the predictive engine declines still gets its answer, and its cost."""
    text = vyx_lines(["x"] * 16, "\\n")
    built = one_engine(_case(text), "lexic-pda", None, False)
    assert built.parse is not None and built.refusal is None
    assert result_identity(built).text == text


@pytest.mark.parametrize("row", sorted(MESSAGE_ROWS))
@pytest.mark.parametrize("bench", IN_TURN, ids=lambda b: b.name)
def test_every_kept_message_means_what_earley_says(bench: Bench, row: str) -> None:
    """Both lists are texts with one right answer, each under its own grammar."""
    lexical = frozenset(bench.lexical if row == "lexic-lex" else ())
    compiled = compile_text(
        ground_truth("vyx.gbnf"),
        cache_key=f"kept-{row}",
        directives=Directives(lexical=lexical),
    )
    product = model_product(compiled.codegen_grammar, compiled.product)
    for text in row_input(bench, row)[1].split(SEPARATOR):
        truth = earley_model(
            product.instance_grammar, text, compiled.product, product.tables
        )
        assert compiled.parse(text, cores=1) == truth, text


def test_the_kept_messages_are_the_script_s_own() -> None:
    """Nobody edited the data module by hand: every message is one it draws."""
    drawn = {text for _kept, texts in pool(random.Random(SEED)) for text in texts}
    repeated = {
        vyx_lines([line] * count, newline) for line, count, newline in long_packets()
    }
    mixed, long = (_messages(bench) for bench in IN_TURN)
    assert set(mixed.plain) | set(mixed.marked) <= drawn
    assert set(long.plain) | set(long.marked) <= repeated


def test_a_refusal_outside_the_vocabulary_is_not_swallowed() -> None:
    """The entry raises what the parser raised; nothing turns it into a time."""

    def parse(_text: str) -> str:
        raise UnsupportedConstructError("no")

    with pytest.raises(UnsupportedConstructError):
        in_turn(parse)("a")
