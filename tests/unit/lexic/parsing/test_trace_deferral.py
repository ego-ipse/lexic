"""Tests for lexic.parsing.trace_deferral — the watched deferring kernels.

The watched family loads these two only when a watched parse defers
(:func:`~lexic.parsing.trace.watched_deferring_kernels`); each is the watched account
over the deferral's chain, as its unwatched twin is the plain account over it.
"""

from __future__ import annotations

from lexic.compile import compile_text
from lexic.parsing.pda.runtime.kernel.deferral.deferring import Deferring
from lexic.parsing.pda.runtime.kernel.deferral.parks import DEFERRING_SLOTS
from lexic.parsing.pda.runtime.kernel.driver import PdaKernel
from lexic.parsing.pda.runtime.kernel.kernel import kernel_for, pda_model
from lexic.parsing.products import model_product
from lexic.parsing.trace import WATCHED, WatchedKernel, watch, watched_deferring_kernels
from lexic.parsing.trace_deferral import (
    WatchedDeferringKernel,
    WatchedDeferringNestingKernel,
)

_LINE = "line ::= [a-z\\\\]+\nnum ::= [0-9]+\n"
SEPARATED = 'root ::= "<" line ("\\\\" "n" (line | num))* ">"\n' + _LINE
"""``line``'s run takes a ``\\n`` separator's backslash: a deferring program."""


def test_the_watched_family_loads_exactly_this_pair() -> None:
    """The loader answers the two kernels defined here, plain one first."""
    assert watched_deferring_kernels() == (
        WatchedDeferringKernel,
        WatchedDeferringNestingKernel,
    )


def test_each_is_the_watched_account_over_the_deferral() -> None:
    """Both watch as :class:`WatchedKernel` does and defer as the deferral's
    chain does, with its one slot; only the nesting one drives counted."""
    counted = vars(PdaKernel)["counted_drive"]
    for kernel in (WatchedDeferringKernel, WatchedDeferringNestingKernel):
        assert issubclass(kernel, WatchedKernel) and issubclass(kernel, Deferring)
        assert kernel.__slots__ == DEFERRING_SLOTS
    assert vars(WatchedDeferringNestingKernel)["_sub_drive"] is counted
    assert "_sub_drive" not in vars(WatchedDeferringKernel)


def test_a_watched_deferring_parse_answers_as_the_unwatched_one() -> None:
    """A text holding a candidate stop is watched on the watched deferring
    kernel, which reaches the unwatched parse's model and records its run."""
    compiled = compile_text(SEPARATED, cache_key="trace-deferral")
    product = model_product(compiled.codegen_grammar, compiled.product)
    executor = compiled.product.executor
    text = "<ab\\n1>"
    assert kernel_for(product.pda, text, WATCHED) is WatchedDeferringKernel
    run = watch(product.pda, text, executor)
    assert run.derived and run.events
    watched_model = WatchedDeferringKernel(product.pda, text, executor).run()
    assert watched_model == pda_model(product.pda, text, executor)
