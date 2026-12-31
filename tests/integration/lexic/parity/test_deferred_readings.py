"""Deferred readings — a resumed stop as a reading of the live set, held to Earley's answer.

A stop resumed inside a live set goes on as a reading beside the others, and
one resumed on a cut text is a check, not a carving. Each case here is a small
grammar whose parse takes that path, found by comparing both engines over
generated grammars, and is stated as the relation the fuzz census reads
(:func:`tools.fuzz_census.classify`).
"""

from __future__ import annotations

import pytest

from lexic.ir import IrSelf
from lexic.parsing.pda.core.errors import ProbeFork
from lexic.parsing.pda.runtime.build import Frame
from lexic.parsing.pda.runtime.kernel.deferral import deferring, resume
from lexic.parsing.pda.runtime.kernel.deferral.deferring import Deferring
from lexic.parsing.pda.runtime.kernel.kernel import KERNELS, kernel_for
from lexic.parsing.products import model_product
from tests.integration.lexic.parity.pda_parity_helpers import vyx_view
from tests.unit.lexic.parsing.pda.runtime.kernel.deferral.deferral_support import (
    built,
    earley,
    watched,
)
from tools.fuzz_census import classify


def _relation(grammar: str, text: str) -> str:
    """Both engines' relation on ``text``, which the deferring kernel must run."""
    compiled, product = built(grammar, "readings")
    assert issubclass(kernel_for(product.pda, text, KERNELS), Deferring)
    return classify(compiled, product, text).kind


SPLIT_COMMITS = [
    pytest.param(
        """# @lexical q s
root ::= q+ ";"?
q ::= r? s+ | [b;]+ | r+ ";"
r ::= "b"
s ::= [ab]
""",
        "b;bb;",
        "EQUAL",
        id="lexical-arms",
    ),
    pytest.param(
        """# @lexical q r
root ::= q+ ";"?
q ::= r s* | [ab;]+
r ::= "a" | [ab]+
s ::= [ab]
""",
        "baa;aa;",
        "EQUAL",
        id="lexical-run",
    ),
    pytest.param(
        """root ::= q* p* | r+
p ::= "ab" r+ "b;"
q ::= "a"? "b;"? [b;]+ | [a;]* r+
r ::= "b"+ [b;]*
""",
        ";;;a",
        "DECLINED_REFUSED",  # an arm's two ends are left to the gated engine
        id="plain-rules",
    ),
]
"""Grammars where a stop resumed inside a set splits as its owner commits it."""


@pytest.mark.parametrize(("grammar", "text", "kind"), SPLIT_COMMITS)
def test_a_resumed_stop_that_splits_as_it_commits_keeps_what_ranks_it(
    grammar: str, text: str, kind: str
) -> None:
    """The split reads the resumed side's ledger and the frame copies beside
    it, so a side holds both or neither: with the ledger alone the parse died
    of an IndexError."""
    assert _relation(grammar, text) == kind


@pytest.mark.parametrize(
    ("grammar", "text", "kind"),
    [
        pytest.param(
            """root ::= q* s*
q ::= [ab]+ | r [b;]* | r? s+
r ::= [ab] "b"*
s ::= "a" | [ab]+
""",
            "b;b",
            "EQUAL",
            id="short",
        ),
        pytest.param(
            """root ::= q* s*
q ::= r [b;]* | r+ s | r? s+
r ::= [ab] "b"*
s ::= [ab]+
""",
            "b;baa",
            "DECLINED_REFUSED",  # two readings the decider does not separate
            id="long",
        ),
    ],
)
def test_a_run_over_a_cut_text_asks_for_no_stops(
    grammar: str, text: str, kind: str
) -> None:
    """The candidate stops are positions of the whole text, and a run over a
    cut one parks nothing: asking there read past the text's end."""
    assert _relation(grammar, text) == kind


MERGING = """# @lexical y z
root ::= x* z*
x ::= "b"* y [ab]+
y ::= z? z? | "ab"+ | z?
z ::= [ab]+ [ab]+ | [ab]? ";" "b"*
"""
"""Every end of ``y``'s island is a reading, and most of them meet."""


@pytest.mark.parametrize("text", ["abababbb", "abababbbaaba", "ababbbab;a;"])
def test_a_reading_that_met_another_lives_on_as_the_one_kept(text: str) -> None:
    """A merged reading's stops wait while the one kept in its place lives.
    Revived at the meeting they split and met again, and the readings grew
    several times over at every step: 3 became 1,915 in four."""
    compiled, product = built(MERGING, "merging")
    kern, model = watched(compiled, product, text)
    assert kern.met_losers or kern.parks_made
    assert model == earley(compiled, product, text)
    assert len(kern.resumes) <= 4 * len(text)


@pytest.mark.parametrize(
    "text",
    [
        "!X:K r:@_ L31< \U00074c93:\\n\U000aa4a1\\n\\#\U00077b65 >",
        "!X:Z L22< D:{}\\n\U0005f42a\U00049c59\\n\\## >",
        "!X:H &P r:H L77< \U000be94d:\\nD:{}\\n\U0003faae\\n\\## >",
        "!X:T %N L70< # \U000d36fc\U000f0b43\\n\u5004\U0009a421\U000e061b "
        "\U000615c0\\n\U0007c2d1 \U0009b0f2\U0002f996 \U000c2cc1 >",
    ],
    ids=["387", "2970", "1510", "met"],
)
def test_a_packet_whose_merged_readings_need_no_revival_is_earleys(text: str) -> None:
    """vyx packets that revived a merged reading's stops while the reading
    kept in its place went on to win: they revive none, and answer the same."""
    compiled = vyx_view("lex", "deferred-readings")
    product = model_product(compiled.codegen_grammar, compiled.product)
    kern, model = watched(compiled, product, text)
    assert kern.parks_made
    assert not kern.state.set.revived
    assert model == earley(compiled, product, text)


def test_a_revived_reading_lives_on_as_what_its_revival_made() -> None:
    """A lane with several parks is revived one stop at a time: the next waits
    while the last one's reading lives. Revived beside it, the same stop came
    twice into one step and the two could not be ranked."""
    grammar = """# @lexical r s
root ::= r+ q*
p ::= "ab"+ s?
q ::= "b"+ s
r ::= [ab]+ s* | "ab"+ "a"
s ::= [ab] [a;]
"""
    assert _relation(grammar, "abababbbb;") == "EQUAL"


@pytest.mark.xfail(
    strict=True, reason="the loop is left before its own stops are tried"
)
@pytest.mark.parametrize("text", ["ababb;bb;", "ababbb;bb;"])
def test_a_dead_takes_own_stops_come_before_leaving_the_loop(text: str) -> None:
    """A loop's take that dies gives way to its own earlier stops first, and
    only then to leaving the loop: the last ``r`` is read as a ``q``."""
    grammar = """# @lexical q r s
root ::= r+ q*
q ::= "b"+ s
r ::= [ab]+ s* | "ab"+ "a"
s ::= [ab] [a;]
"""
    assert _relation(grammar, text) == "EQUAL"


LOOP_OF_CLASSES = """root ::= p* z*
p ::= x y? z?
x ::= [a;]+ "a"? | "b;" "a"
y ::= [bc]* | "ab"
z ::= [ab;]+
"""

RUNS_THEN_CLOSE = """root ::= p+
p ::= x+ y?
x ::= "a"+ | [b;]+ "c"
y ::= "a" | [ab;]+
z ::= "c"
"""

TWICE_REVIVED = """# @lexical x
root ::= x+ ";" [ab]*
x ::= z "ab"? ";" | [ab]+ z*
z ::= ";"* "b"
"""


@pytest.mark.parametrize(
    ("grammar", "text"),
    [
        pytest.param(
            """root ::= [ab] r* p+
p ::= "b;" r*
r ::= "b"+ | [b;]? [a;]+ [a;]?
""",
            "ab;",
            id="take-splits-at-its-start",
        ),
        pytest.param(
            """root ::= "a"? x [ab]+ | [a;]+
x ::= z* ";" [a;]
z ::= [ab] "ab"* "ab"+ | [ab]+ | [a;]+ "b" [a;]?
""",
            ";aba",
            id="optional-lead",
        ),
        pytest.param(
            """root ::= q*
q ::= r [b;]* | [ab]+ | "b"
r ::= "b"
""",
            "bb;ab;",
            id="same-state-two-readings",
        ),
        pytest.param(TWICE_REVIVED, "bab;;bb", id="same-state-again"),
        pytest.param(
            """# @lexical y z
root ::= z* x y* "b"+ | z [a;] x
x ::= z?
y ::= [a;] z? z | z* "b" [a;]? "a"* | "b"+ [a;]* "a"*
z ::= "a"* ";"* ";"* [ab]
""",
            "b;b;b",
            id="same-state-in-a-loop",
        ),
        pytest.param(
            """root ::= p* z*
p ::= x y? z?
x ::= [b;]+ | "b" "a"*
y ::= [ac]+
z ::= [ab;]+
""",
            "bb;c",
            id="three-runs",
        ),
        pytest.param(LOOP_OF_CLASSES, "aa;cc", id="three-runs-again"),
        pytest.param(
            """root ::= p*
p ::= r* "b" | r* r+ [c-]*
r ::= ";"+ [c-]+ | "b;"+ "b;"+
""",
            ";-;;c--c",
            id="undecided-live-stop",
        ),
        pytest.param(RUNS_THEN_CLOSE, "a;;c", id="close-late"),
        pytest.param(RUNS_THEN_CLOSE, "a;bc", id="close-late-mixed"),
        pytest.param(
            """root ::= p q*
p ::= r+ r q | [b;]+ q+ r+ | [ab]* [c-]+
q ::= [c-]+ r* | r+ [c-]*
r ::= "a"+ "a" | "a"
""",
            ";caac",
            id="nested-runs",
        ),
        pytest.param(
            """root ::= p* q*
p ::= q? q r | "a"? [ac]+ | [a;]+ q
q ::= r? [b;]+ [bc]+ | "a" "a"?
r ::= [bc]* | [ab;]+ | "b" "ab"+
""",
            "bccc;",
            id="optional-pair",
        ),
    ],
)
def test_a_stop_resumed_beside_its_siblings_is_earleys(grammar: str, text: str) -> None:
    """Texts whose right reading goes through a stop, and which declined or
    answered wrong where a dead take offered its own stops again, or where one
    reading's revival counted for another in the same state."""
    assert _relation(grammar, text) == "EQUAL"


def test_a_set_that_ranks_still_tries_every_arms_stops() -> None:
    """Two arms of ``q`` read ``baa``: the text is ambiguous, and the parse
    declines. A set run once without ledgers and
    again with them had lost the arms' stops by its second run, and gave a
    model."""
    grammar = """root ::= q*
q ::= "a" | [ab]+ | r s
r ::= "b"
s ::= [a;]+
"""
    assert _relation(grammar, "baaba;") == "DECLINED_REFUSED"


@pytest.mark.parametrize(
    ("grammar", "text"),
    [
        pytest.param(
            """root ::= q? r* q*
q ::= r | r | r+ | r [b;]*
r ::= "a" | [ab]+
""",
            "babba;",
            id="asks-what-the-set-cannot-settle",
        ),
        pytest.param(
            """root ::= p* q*
p ::= q? [ab]+
q ::= "b" "ab"+ | "ab" [a;]+
r ::= "a" | "b" [ab;]*
""",
            "babbabbb",
            id="merges-back-once-a-stop",
        ),
    ],
)
def test_readings_through_the_text_leave_the_other_sides_stops_alone(
    grammar: str, text: str
) -> None:
    """Once every reading left has read the whole text, no stop of the side
    they were chosen over is due. Tried, one asked a question the set could not
    settle, and many merged back one after another until the set ran out of
    steps."""
    assert _relation(grammar, text) == "EQUAL"


def test_a_resumed_iteration_is_ranked_by_where_the_stop_ends_it() -> None:
    """The dropped take of ``p`` ended at 8 and its resumed stop at 6. Ranked
    by the take's end the later ``p`` won, and ``ba`` was read as two."""
    grammar = """root ::= p* z
p ::= x+ y?
x ::= ";"? "b" | "a"
y ::= [ac]+
z ::= "b"+
"""
    assert _relation(grammar, "a;bbcbab") == "EQUAL"


@pytest.mark.parametrize(
    ("grammar", "text"),
    [
        pytest.param(
            """# @lexical r
root ::= p? p? | q? [b;]*
p ::= "b"+ "b"? "a"?
q ::= "b;"? [ab;]+ | [a;]+ r+
r ::= [ab;]+ | [ab;]+ "b;"
""",
            "bb;bbabba",
            id="same-state-again",
        ),
        pytest.param(
            """root ::= q [b;]* p+ | p? [b;]*
p ::= "b"+ [a;] q | "ab" [ab;]+
q ::= [a;]* | [ab]+ "b;"?
r ::= [ab] | [ab]+ s+
s ::= [b;]+ [b;]
""",
            "b;;ab",
            id="frozen-split",
        ),
        pytest.param(
            """root ::= p* q* | q+
p ::= ";" q+ [a;]*
q ::= [b;] | [b;]+ r
r ::= [b;]+ "b;" | "ab"+ [ab]?
""",
            ";b;ba",
            id="frozen-split-nested",
        ),
        pytest.param(
            """root ::= p* q* | q+
p ::= ";" q+ [a;]*
q ::= [b;] | [b;]+ r
r ::= [b;]+ "b;" | "ab"+ [ab]?
""",
            ";;;ba",
            id="frozen-split-nested-long",
        ),
    ],
)
def test_a_resumed_stop_leaves_the_rank_decided(grammar: str, text: str) -> None:
    """Each declined, for two readings the decider did not separate: the first
    tried one state's stops again for every reading that reached it, the others
    opened frames again that a split had frozen."""
    assert _relation(grammar, text) == "EQUAL"


def test_an_iteration_past_a_rule_that_reads_text_is_ranked() -> None:
    """The iteration of ``p`` the two readings part in had passed ``x``, which
    never matches nothing, so it isn't one the loop's carving drops. Taken for
    empty, the two were left undecided."""
    assert _relation(LOOP_OF_CLASSES, ";;;ac") == "EQUAL"


def test_readings_of_one_way_to_different_ends_are_ranked() -> None:
    """Resumed stops of ``x`` end the first ``p`` at 1 and at 2, each the short
    way of the same choice. Told apart by their ways alone, the two readings
    were compared where neither had a common split, and the parse declined."""
    grammar = """root ::= p* y?
p ::= x y | x
x ::= [b;]+ | "c" "c"
y ::= "a"+
z ::= [ab]*
"""
    assert _relation(grammar, "bbb;ab") == "EQUAL"


def test_a_resume_gets_the_values_its_park_was_made_with(monkeypatch) -> None:
    """In ``abba;`` a side builds a frame a park in it holds, and dies: the
    stop resumed from that park, in the item after, starts from the values the
    first item had at the park. It got none, which no answer shows here."""
    held: dict[int, list[list[IrSelf]]] = {}
    compared: list[tuple[list[IrSelf], list[IrSelf]]] = []
    snapshot, copies = deferring.snapshot, resume.copies

    def recording(stack, *rest):
        snap, chain = snapshot(stack, *rest)
        held[id(snap)] = [_first_values(frame) for frame in stack]
        return snap, chain

    def checking(park, *rest):
        forked, snap = copies(park, *rest), park.snap
        for depth, values in enumerate(held[id(snap)]):
            if snap.origins[depth] is None or snap.frames[depth].inherited is not None:
                continue  # no fork, or not built since
            compared.append((_first_values(forked[depth]), values))
        return forked

    monkeypatch.setattr(deferring, "snapshot", recording)
    monkeypatch.setattr(resume, "copies", checking)
    grammar = """root ::= q* s*
q ::= "a" s* | r+
r ::= "b"
s ::= [ab]+
"""
    compiled, product = built(grammar, "park-values")
    watched(compiled, product, "abba;")
    assert any(want for _got, want in compared)
    assert all(got == want for got, want in compared)


def _first_values(frame: Frame[IrSelf]) -> list[IrSelf]:
    """What ``frame``'s first item holds, down the frame's fork chain."""
    return frame.inherited_prefix(0)


def test_an_undecidable_question_in_a_stops_run_is_no_death() -> None:
    """The right stop's own run asks what only the gated engine can answer, and
    the parse declines with that question. Counted as the stop's death, the
    set went on without it to choose between two wrong readings."""
    grammar = """root ::= q* s*
q ::= s+ | r [b;]* | r s
r ::= "b"
s ::= "a" | [ab]+
"""
    compiled, product = built(grammar, "undecidable-stop")
    _kern, got = watched(compiled, product, "b;abb;")
    assert isinstance(got, ProbeFork)
    assert "attempt at 2: arm choice" in str(got)
    assert _relation(grammar, "b;abb;") == "DECLINED"


@pytest.mark.parametrize(
    ("grammar", "text"),
    [
        pytest.param(
            """root ::= p+
p ::= [a;] q?
q ::= [a;]+ | [ab]+ r+
r ::= [a;] "b"?
""",
            ";;;aab;b",
            marks=pytest.mark.xfail(
                strict=True, reason="an arm's end is offered before its stop has died"
            ),
            id="arm-end",
        ),
        pytest.param(
            """# @lexical q r s
root ::= s? q+ r*
q ::= [b;]+ | s s | r
r ::= [a;]+
s ::= "b"
""",
            "ba;bb",
            marks=pytest.mark.xfail(
                strict=True, reason="an arm choice inside a reading is left undecided"
            ),
            id="arm-choice",
        ),
        pytest.param(
            """root ::= (q ";"?)+
q ::= s+ ";" | "b"+ | [ab]+
r ::= [ab]
s ::= [ab]+
""",
            "ba;;",
            marks=pytest.mark.xfail(
                strict=True, reason="an arm choice of three ends is left undecided"
            ),
            id="three-ends",
        ),
    ],
)
def test_a_reading_the_set_gives_up_on_is_earleys(grammar: str, text: str) -> None:
    """The gated engine has one answer where the PDA still declines."""
    assert _relation(grammar, text) == "EQUAL"


@pytest.mark.parametrize(
    ("grammar", "text"),
    [
        (
            """root ::= p* z
p ::= x+ y?
x ::= [bc]+ | [b;]* [c-]+
y ::= ";"
z ::= [ab]*
""",
            "b-bb-ab-",
        ),
        (
            """root ::= p* q*
p ::= q+ "b"? | ";" "a"? [bc]+
q ::= [bc]+ ";"
r ::= "ab" [bc]* "ab"? | "a"* "a"
""",
            "c;bbb;cb",
        ),
    ],
    ids=["iteration", "entry"],
)
def test_a_live_resume_whose_run_goes_two_ways_declines(
    grammar: str, text: str
) -> None:
    """No set stands to carry the ways of a boundary inside the re-run, so the
    parse declines with words; the split used to leave the parser uncaught."""
    assert _relation(grammar, text) == "DECLINED_REFUSED"


def test_an_arm_ranked_without_a_revival_is_earleys() -> None:
    """``;ab;`` ranked an arm's revived stop while the arm's own reading, met
    by another, went on: it needs none, and the model is the same."""
    grammar = """root ::= ";" | y* | x+
x ::= [a;]? [a;]+ | z* [a;]? z+
y ::= z*
z ::= "ab" | [ab] "a"* ";"+
"""
    assert _relation(grammar, ";ab;") == "EQUAL"
