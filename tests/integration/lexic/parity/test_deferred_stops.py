"""Deferred stops — a loop that runs longest, its swallowed stops resumed where the take dies.

An unexited stop-set loop whose run can take the character a repetition's next
iteration starts with (its loopback) runs longest where it is matched; the
frame-level item that commits the take parks it where the span holds a
candidate stop, and a death downstream resumes the latest stop first. Every
pin here asks both engines and states the relation the fuzz census reads
(:func:`tools.fuzz_census.classify`), and pins the path the relation
depends on — the kernel picked, the park lost, the merge, the floor drive —
so a pin whose path did not run fails rather than passes.
"""

from __future__ import annotations

import time
from collections.abc import Callable

import pytest

from lexic.compile import CompiledGrammar
from lexic.exceptions import UnsupportedConstructError
from lexic.parsing import trace
from lexic.parsing.pda.compiler.program.deferral import Deferral
from lexic.parsing.pda.compiler.program.flatten import FlatClone, all_clones, clone_arms
from lexic.parsing.pda.core.errors import PdaFail, ProbeFork
from lexic.parsing.pda.runtime.kernel import decisions
from lexic.parsing.pda.runtime.kernel.deferral.deferring import (
    DeferringKernel,
    DeferringNestingKernel,
)
from lexic.parsing.pda.runtime.kernel.kernel import (
    KERNELS,
    PdaKernel,
    kernel_for,
    pda_model,
)
from lexic.parsing.products import ModelProduct, earley_model, model_product
from lexic.parsing.trace_deferral import WatchedDeferringKernel
from tests.integration.lexic.parity.pda_parity_helpers import vyx_view
from tests.unit.lexic.parsing.pda.runtime.kernel.deferral.deferral_support import (
    built,
    fuzz_grammar,
    watched,
)
from tools.fuzz_census import classify

WITNESSES = [
    "!X:A L1< x\\nD:{} >\n",
    "!R -:\\na\\nk= >",
    "!R %a -:\\na\\nk= >",
    "!R %a D:{}\\n&\\nk= >",
    "!R k=\\n-:\\n# c >",
    "!X:A k=\\nD:{}\\n# x >",
    "!R L1< x\\n- a b=c >",
    "!I L3< a\\nb\\nc >",
    "!I L3< x\\ny\\nz\\nD:{} >",
]
"""vyx packets whose lines a ``\\n`` separates, a line's run able to take the
separator's backslash."""

_VIEWS: dict[str, tuple[CompiledGrammar, ModelProduct]] = {}


def _view(view: str) -> tuple[CompiledGrammar, ModelProduct]:
    """vyx on one of its bench views, compiled once per module."""
    if view not in _VIEWS:
        compiled = vyx_view(view, "deferred-stops")
        _VIEWS[view] = (
            compiled,
            model_product(compiled.codegen_grammar, compiled.product),
        )
    return _VIEWS[view]


def _kind(compiled: CompiledGrammar, product: ModelProduct, text: str) -> str:
    """Both engines' relation on ``text``."""
    return classify(compiled, product, text).kind


# ── the witnesses ──────────────────────────────────────────────────────


@pytest.mark.parametrize("view", ["lex", "lexns"])
@pytest.mark.parametrize("text", WITNESSES)
def test_a_separated_packet_on_a_lexical_view_is_earleys(view: str, text: str) -> None:
    """On the @lexical views ``nl-head`` runs longest through the separator,
    on the deferring kernel, and the model is Earley's."""
    compiled, product = _view(view)
    assert kernel_for(product.pda, text, KERNELS) is DeferringKernel
    assert _kind(compiled, product, text) == "EQUAL"


@pytest.mark.parametrize("text", WITNESSES)
def test_the_plain_view_is_unchanged(text: str) -> None:
    """Plain vyx attempts the loop: it defers nothing, runs the plain kernel,
    and answers as Earley does."""
    compiled, product = _view("plain")
    assert product.pda.program.deferral is None
    assert kernel_for(product.pda, text, KERNELS) is PdaKernel
    assert _kind(compiled, product, text) == "EQUAL"


# ── D1: a park lives as long as its outcome ────────────────────────────


def test_a_losing_entrys_stop_is_never_installed() -> None:
    """D-2-67 on ``ab;ab``: an attempted entry parks its deferred take and
    loses to a later entry; a death downstream resumes stops, never the
    loser's; and both engines answer alike."""
    compiled, product = built(fuzz_grammar(2, 67), "d1")
    text = "ab;ab"
    kern, _model = watched(compiled, product, text)
    assert kern.lost
    assert any(r.after_loss for r in kern.resumes)
    assert not any(r.lost for r in kern.resumes)
    assert _kind(compiled, product, text) == "EQUAL"


@pytest.mark.parametrize("text", ["baab", "b;ab", "abaab", "ba;ab", "b;;ab"])
def test_the_fuzz_grammar_d_2_67_answers_as_earley(text: str) -> None:
    """Each of these was a wrong model while the run's stops were read as
    dead; each runs the deferring kernel now, and is Earley's."""
    compiled, product = built(fuzz_grammar(2, 67), "d-2-67")
    assert kernel_for(product.pda, text, KERNELS) is DeferringKernel
    assert _kind(compiled, product, text) == "EQUAL"


# ── D2: a merge keeps the loser's parks ────────────────────────────────

MERGED = (
    "!X:T %N L70< # \U000d36fc\U000f0b43\\n\u5004\U0009a421\U000e061b "
    "\U000615c0\\n\U0007c2d1 \U0009b0f2\U0002f996 \U000c2cc1 >"
)
"""A packet whose readings meet at a boundary: the merge keeps one, the kept
reading dies, and only a stop from the other's lane completes."""


def test_a_merged_readings_loser_stop_completes_the_packet() -> None:
    """The loser's parks joined the kept reading's lane, and a side resume of
    one of them is the one that goes on; both engines answer alike."""
    compiled, product = _view("lex")
    kern, _model = watched(compiled, product, MERGED)
    assert kern.met_losers
    revived = [
        r for r in kern.resumes if r.scope == "side" and r.park in kern.met_losers
    ]
    assert any(r.ok for r in revived)
    assert _kind(compiled, product, MERGED) == "EQUAL"


# ── D3: a deferred run past the in-place depth ─────────────────────────

_LINE = "line ::= [a-z\\\\]+\nnum ::= [0-9]+\n"
NESTED = 'root ::= x | x root\nx ::= "<" line ("\\\\" "n" (line | num))* ">"\n' + _LINE
"""Units a right recursion's attempt nests one sub-run deeper each, each unit
a body whose line can swallow a ``\\n`` its take then dies past."""


def test_a_take_dying_in_the_floor_drive_resumes_its_stop() -> None:
    """The deferred unit stands past the in-place depth: its sub-run is
    suspended and driven by the one at the depth, its take dies there, and a
    stop resumes it — the model is Earley's."""
    compiled, product = built(NESTED, "d3")
    assert product.pda.program.nests
    text = "<a>" * (decisions.in_place_depth() + 5) + "<a\\n1>"
    assert kernel_for(product.pda, text, KERNELS) is DeferringNestingKernel
    kern, _model = watched(compiled, product, text)
    assert kern.counts["catch"], "no sub-run was settled past the depth"
    assert any(r.ok for r in kern.resumes)
    assert _kind(compiled, product, text) == "EQUAL"


@pytest.mark.parametrize("units", [50, 100, 300])
def test_many_resumed_units_parse_on_the_deferring_kernel(units: int) -> None:
    """Every unit's take dies past its separator: each resumed sub-run past
    the in-place depth is settled as the catching drive settles one, so the
    stack stays bounded, the counted deferring kernel runs, both engines
    answer alike and the public parse round-trips."""
    compiled, product = built(NESTED, "d3-deep")
    text = "<a\\n1>" * units
    assert kernel_for(product.pda, text, KERNELS) is DeferringNestingKernel
    assert _kind(compiled, product, text) == "EQUAL"
    assert compiled.parse(text).to_text() == text


# ── D4: the static ownership ───────────────────────────────────────────


def test_the_lexical_seats_runs_are_owned_at_the_frame_level() -> None:
    """``nl-head`` is owned by ``nl-text``'s first item, the words after it by
    the iteration taking them, a scope's bare word by ``scope-scalar``'s
    span; nothing is withheld."""
    _compiled, product = _view("lex")
    program = product.pda.program
    owners: dict[str, set[str]] = {}
    for clone in all_clones([program.start]):
        for arm in clone_arms(clone):
            for i, loopback in enumerate(arm.deferred or ()):
                payload = arm.payloads[i]
                if loopback is not None and isinstance(payload, FlatClone):
                    owners.setdefault(f"{clone.name}[{i}]", set()).add(payload.name)
    assert owners == {
        "nl-text[0]": {"nl-head"},
        "nl-text[1]": {"nl-text-item"},
        "scope-scalar[0]": {"scope-word"},
    }
    assert program.deferral is not None
    assert isinstance(program.deferral, Deferral)
    assert program.deferral.withheld == ()


# ── D6 and P4: contested runs, unclosed and closed ─────────────────────


def _contested(units: int, closed: bool) -> str:
    """An inline body of ``units`` lines, each ending in a backslash the next
    separator's backslash follows — closed by ``>`` or left open."""
    body = "\\n".join(f"w{i}\\b" for i in range(units))
    return f"!I L1< {body} {'>' if closed else ''}"


def _best_of(runs: int, call: Callable[[], None]) -> float:
    """The fastest of ``runs`` timings of ``call``, in seconds."""
    best = float("inf")
    for _ in range(runs):
        start = time.perf_counter()
        call()
        best = min(best, time.perf_counter() - start)
    return best


def test_an_unclosed_packet_of_many_contested_runs_refuses_quickly() -> None:
    """Thirty contested runs, never closed: both engines refuse, and the
    deferring kernel's decline costs a fraction of Earley's refusal —
    measured at under a tenth; bounded here at a half."""
    compiled, product = _view("lex")
    text = _contested(30, closed=False)
    assert kernel_for(product.pda, text, KERNELS) is DeferringKernel
    assert _kind(compiled, product, text) == "DECLINED_REFUSED"

    def predictive() -> None:
        with pytest.raises(PdaFail):
            pda_model(product.pda, text, compiled.product.executor)

    def gated() -> None:
        with pytest.raises(UnsupportedConstructError):
            earley_model(
                product.instance_grammar, text, compiled.product, product.tables
            )

    assert _best_of(3, predictive) < 0.5 * _best_of(3, gated)


@pytest.mark.parametrize("units", [10, 40, 100, 200])
def test_a_closed_packet_of_contested_runs_is_earleys(units: int) -> None:
    """The same runs closed by ``>``: every take lives, and both engines
    answer alike at every length."""
    compiled, product = _view("lex")
    assert _kind(compiled, product, _contested(units, closed=True)) == "EQUAL"


# ── E1: a repetition inside the owner ──────────────────────────────────

ENCLOSED = 'root ::= "<" w ("\\\\" "n" (w | n))* ">"\nw ::= ([a\\\\]+)*\nn ::= [0-9]+\n'
"""``w``'s own repetition encloses the run its loopback heads: the inner run's
stops are not ends of ``w``'s span, so the inner items are withheld."""


@pytest.mark.parametrize(
    "text", ["<a\\na>", "<a\\\\a\\na>", "<aa\\na\\naa>", "<a\\n\\na>", "<a\\n1>"]
)
def test_a_withheld_repetition_still_answers_as_earley(text: str) -> None:
    """The withheld items run longest, the repetition owns the stops, and
    both engines answer alike."""
    compiled, product = built(ENCLOSED, "e1")
    deferral = product.pda.program.deferral
    assert isinstance(deferral, Deferral) and deferral.withheld
    assert kernel_for(product.pda, text, KERNELS) is DeferringKernel
    assert _kind(compiled, product, text) == "EQUAL"


# ── E5: the watched run ────────────────────────────────────────────────


def test_a_watched_deferred_run_answers_as_the_unwatched(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``watch`` picks the watched deferring kernel for a deferred witness, as
    the parse picks the unwatched one, and derives; that kernel's model is the
    unwatched parse's."""
    compiled, product = _view("lex")
    text = WITNESSES[0]
    executor = compiled.product.executor
    chosen: list[type] = []
    real = trace.kernel_for

    def choosing(tables, text_, family):
        chosen.append(real(tables, text_, family))
        return chosen[-1]

    monkeypatch.setattr(trace, "kernel_for", choosing)
    run = trace.watch(product.pda, text, executor, cap=16)
    assert chosen == [WatchedDeferringKernel]
    assert run.derived
    watched_model = WatchedDeferringKernel(product.pda, text, executor).run()
    assert watched_model == pda_model(product.pda, text, executor)


# ── fuzz grammar D-3-116 and population packets ────────────────────────


@pytest.mark.parametrize("text", [";aabb", ";abba", "aabba"])
def test_the_fuzz_grammar_d_3_116_answers_as_earley(text: str) -> None:
    """These the predictive engine builds Earley's model for."""
    compiled, product = built(fuzz_grammar(3, 116), "d-3-116")
    assert kernel_for(product.pda, text, KERNELS) is DeferringKernel
    assert _kind(compiled, product, text) == "EQUAL"


AMBIGUOUS = ["aaba", "a", "ab", ";aa", ";aba", ";;aa", ";;aaa", ";abab", ";;;aa"]
"""D-3-116 texts two arms of ``root``'s attempt span whole, with two values."""


@pytest.mark.parametrize("text", AMBIGUOUS)
def test_the_fuzz_grammar_d_3_116_refuses_its_ambiguous_texts(text: str) -> None:
    """Both engines refuse: the predictive one hands the gated engine the
    value question over the whole text, and Earley finds two derivations that
    mean different things — so the public parse refuses too."""
    compiled, product = built(fuzz_grammar(3, 116), "d-3-116")
    question = rf"two arms span \[0, {len(text)}\) — a value question"
    with pytest.raises(ProbeFork, match=question):
        pda_model(product.pda, text, compiled.product.executor)
    with pytest.raises(UnsupportedConstructError, match="ambiguous input"):
        earley_model(product.instance_grammar, text, compiled.product, product.tables)
    with pytest.raises(UnsupportedConstructError, match="ambiguous input"):
        compiled.parse(text)


# ── a terminal boundary split in a reading and in a span check ─────────

SPLIT = (
    'root ::= ";" | y* | x+\nx ::= [a;]? [a;]+ | z* [a;]? z+\ny ::= z*\n'
    'z ::= "ab" | [ab] "a"* ";"+\n'
)
"""Fuzz grammar B-2-66: its ``"a"*`` meets a both-viable boundary inside a
live-set reading and inside an audit's span check."""


@pytest.mark.parametrize("text", [";ab", ";aba", ";ab;", ";abaa"])
def test_a_split_terminal_boundary_answers_as_earley(text: str) -> None:
    """The boundary splits instead of refusing, and both engines answer alike."""
    compiled, product = built(SPLIT, "split")
    assert _kind(compiled, product, text) == "EQUAL"


PACKETS = {
    579: (
        '!X:8 L74< \U0007e6f8\U000d7982: "" |_|\\n\U00047ca3 \u09d1\U0005e961'
        "\U0006f0e9 \U0009e952\\n\U00011286\U0005b7b0\U000be1b6=|\\n"
        "T:R=v:_ s:is s:1Aw >"
    ),
    1590: (
        "!X:9 %u L63< \U00066179: &7|$fN \u7f59+=\\n- \U0002face\\n"
        "\U0005033a: &g| \U000f553e\\n\U000d6a5a= >"
    ),
    1395: (
        '!X:V v:"" L9< D:{}\\nD:{}\\nT:B=o:\U000f5ecd\\n'
        "\U000c34ee\U0007ac06\U000e854e &G: |^s >"
    ),
}
"""Generated vyx packets: two the lexical views declined, one Earley refuses."""


@pytest.mark.parametrize(
    ("packet", "kind"),
    [(579, "EQUAL"), (1590, "EQUAL"), (1395, "DECLINED_REFUSED")],
)
def test_a_population_packet_answers_as_earley(packet: int, kind: str) -> None:
    """On the deferring kernel: two packets answer as Earley does, and one
    outside the language is refused by both."""
    compiled, product = _view("lex")
    text = PACKETS[packet]
    assert kernel_for(product.pda, text, KERNELS) is DeferringKernel
    assert _kind(compiled, product, text) == kind


REVIVED = {
    387: "!X:K r:@_ L31< \U00074c93:\\n\U000aa4a1\\n\\#\U00077b65 >",
    1027: '!W %Q o:"" L0< $NP [1]:\\n\U000c172f\\n\\###\\n\\## >',
    1031: (
        "!X:N L7< \U000d5e06/\U000e2676:\\n\U0008d4c6\\n"
        "\U000c54cf\U000d1cad\U000304bf\\n\\#\U0005f9b2 >"
    ),
    1510: "!X:H &P r:H L77< \U000be94d:\\nD:{}\\n\U0003faae\\n\\## >",
    1526: (
        "!X:E %9 L88< \\#\U00037dce\U00067997\\n\U0001ed3a\U000b70f8 \U0005c240 "
        "\U000a2b59\U00098065\\n\\#\U000bd9fe\\nD:\U000dec52{Al=} >"
    ),
    2001: "!O L8< $mBB &e [1]:\\n\U00032aa3 \U0006b3ab\\n\\#\U0004f777\U00018aef\\n\\# >",
    2899: '!X:U %X L406< - ""\\n\U00092509\\n \U00098dc6\U00056615/\U00029c08: |\\n# \U00084f3f >',
    2970: "!X:Z L22< D:{}\\n\U0005f42a\U00049c59\\n\\## >",
}
"""vyx packets whose revived sides make parks and split again: a park made
there once carried another reading's levels, and the split read a ledger
shorter than a level's stack."""


@pytest.mark.parametrize("packet", sorted(REVIVED))
def test_a_packet_splitting_inside_a_revived_side_is_earleys(packet: int) -> None:
    """On the deferring kernel, both engines answer alike."""
    compiled, product = _view("lex")
    text = REVIVED[packet]
    assert kernel_for(product.pda, text, KERNELS) is DeferringKernel
    assert _kind(compiled, product, text) == "EQUAL"


REPEATED = "!X:4 %B L5< # \\n\U00016888 &CCI: |\\nT:RH=v:_\U000b4763\\n\\#\U000d8ee5\U0006e0dd >"
"""vyx packet 2568: its outcome once hung on whether a recycled id matched a
side or park the set remembered by id alone."""


def test_a_packet_parsed_again_answers_alike() -> None:
    """Three parses in one process give one kind and one pair of digests —
    the decline the plain kernel gave, not an outcome allocation decides."""
    compiled, product = _view("lex")
    assert kernel_for(product.pda, REPEATED, KERNELS) is DeferringKernel
    answers = {classify(compiled, product, REPEATED) for _ in range(3)}
    assert len(answers) == 1
    (answer,) = answers
    assert answer.kind == "DECLINED"
