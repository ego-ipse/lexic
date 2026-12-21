"""Tests for lexic.parsing.pda.runtime.kernel.driver — the flat program's drive.

:class:`~lexic.parsing.pda.runtime.kernel.driver.PdaKernel` walks the flat
program and :class:`~lexic.parsing.pda.runtime.kernel.driver.NestingKernel` is
its counted variant. The entry that picks between them is
:mod:`~lexic.parsing.pda.runtime.kernel.kernel`'s; what is pinned here is the
driver's own: the record it holds, the gate its loop asks straight, and the
sub-run drive each class runs, and that none of the deferral's park points
is its own.
"""

from __future__ import annotations

import inspect

import pytest

from lexic.parsing import ParseConfig
from lexic.parsing.pda.runtime.islands import IslandPolicy
from lexic.parsing.pda.runtime.kernel import driver as driver_module
from lexic.parsing.pda.runtime.kernel.driver import NestingKernel, PdaKernel
from lexic.parsing.pda.runtime.kernel.kernel import pda_model
from lexic.parsing.products import earley_model, model_product
from tests.paths import GROUND_TRUTH
from tests.unit.lexic.parsing.pda.runtime.pda_runtime_helpers import compiled_and_pda

# ── one vocabulary for one concern ─────────────────────────────────────


def test_kernel_and_islands_share_one_policy_record():
    """The kernel holds the SAME record it hands an island, not a twin of it.

    `fold` and the resolver were carried by two records that ordered their
    fields differently — the kernel's and the island's — and the only thing
    keeping the hand-off correct was that one call site spelled the swap
    right. One record cannot be handed over wrong.
    """
    compiled, pda = compiled_and_pda(GROUND_TRUTH / "json.gbnf")

    def take_first(first, _other):
        return first

    config = ParseConfig(resolve=take_first)
    kern = PdaKernel(pda, "{}", compiled.executor, config=config)
    assert isinstance(kern.policy, IslandPolicy)
    assert kern.policy.executor is compiled.executor
    assert kern.policy.config is config
    assert kern.policy.delegates is None  # filled per island, at the reference


# ── a descent loop asks its wide gate straight ─────────────────────────


def test_a_descent_loop_asks_its_wide_gate_without_the_dispatching_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``_quant_step`` settles the stop and attempt kinds itself, so a wide
    gate (json.gbnf's post-noise peeks) is asked through ``wide_gate_take``
    straight, never through ``gate_take``'s kind dispatch; the model is still
    the Earley engine's."""
    compiled, _pda = compiled_and_pda(GROUND_TRUTH / "json.gbnf")
    product = model_product(compiled.codegen_grammar, compiled.product)
    text = '{"a": [1, 2, {"b": "c"}], "d": {}}'
    expected = earley_model(
        product.instance_grammar, text, compiled.product, product.tables
    )
    asked: list[int] = []
    real_wide = driver_module.wide_gate_take

    def counted_wide(text: str, pos: int, gk: int, gate: object) -> bool:
        asked.append(gk)
        return real_wide(text, pos, gk, gate)

    monkeypatch.setattr(driver_module, "wide_gate_take", counted_wide)
    assert pda_model(product.pda, text, compiled.executor) == expected
    assert asked, "no wide gate was asked: the pin would pass vacuously"


# ── the sub-run drive each class runs ──────────────────────────────────


def test_the_plain_kernels_sub_run_drive_is_its_drive() -> None:
    """An alias, not a wrapper: a sub-run of a program that cannot nest pays
    no call for the count."""
    assert vars(PdaKernel)["_sub_drive"] is vars(PdaKernel)["_drive"]


def test_the_nesting_kernels_sub_run_drive_is_the_counted_drive() -> None:
    """The counted drive is the driver's one body, public so a kernel whose
    program nests may alias it; the nesting kernel aliases it and defines no
    method of its own, and the plain kernel keeps its uncounted alias."""
    counted = vars(PdaKernel)["counted_drive"]
    assert vars(NestingKernel)["_sub_drive"] is counted
    assert vars(PdaKernel)["_sub_drive"] is not counted
    own = [v for v in vars(NestingKernel).values() if inspect.isfunction(v)]
    assert own == [counted]


class _Recording(PdaKernel):
    """A kernel whose drive and catch record which ran, at what floor and how
    deep the scope stood while it ran — and raise where told to."""

    __slots__ = ("ran", "fail")

    def __init__(self, nested: int, bound: int, fail: bool = False) -> None:
        """A kernel over json.gbnf whose scope stands ``nested`` deep under ``bound``."""
        compiled, pda = compiled_and_pda(GROUND_TRUTH / "json.gbnf")
        super().__init__(pda, "{}", compiled.executor)
        self._caches.scope.nested, self._caches.scope.bound = nested, bound
        self.ran: list[tuple[str, int, int]] = []
        self.fail = fail

    @property
    def nested(self) -> int:
        """How many sub-runs the scope counts standing."""
        return self._caches.scope.nested

    def _drive(self, floor: int = 0, limit: int = -1) -> None:
        """Record an in-place drive."""
        del limit
        self._record("drive", floor)

    def _catch(self, floor: int) -> None:
        """Record a drive that settles the sub-runs past the depth."""
        self._record("catch", floor)

    def _record(self, name: str, floor: int) -> None:
        """Note the call, then raise if told to."""
        self.ran.append((name, floor, self.nested))
        if self.fail:
            raise RuntimeError(name)


def test_a_counted_sub_run_below_the_depth_drives_in_place() -> None:
    """Fewer than the in-place depth standing: the sub-run drives where it
    stands, counted one deeper while it runs and uncounted after."""
    kern = _Recording(nested=1, bound=3)
    kern.counted_drive(3)
    assert kern.ran == [("drive", 3, 2)]
    assert kern.nested == 1


def test_a_counted_sub_run_at_the_depth_is_settled_by_catching() -> None:
    """The sub-run that reaches the depth is not driven in place: it settles
    the ones past it at their floors (``_catch``)."""
    kern = _Recording(nested=2, bound=3)
    kern.counted_drive(3)
    assert kern.ran == [("catch", 3, 3)]
    assert kern.nested == 2


@pytest.mark.parametrize(("nested", "ran"), [(0, "drive"), (4, "catch")])
def test_a_counted_sub_run_that_raises_is_uncounted(nested: int, ran: str) -> None:
    """A drive that dies leaves the count as it found it, in place or caught."""
    kern = _Recording(nested=nested, bound=4, fail=True)
    with pytest.raises(RuntimeError, match=ran):
        kern.counted_drive(0)
    assert kern.nested == nested


def test_the_plain_kernel_carries_none_of_the_deferrals_park_points() -> None:
    """A text with no candidate stop runs the plain kernel, which pays nothing
    for the deferral: it has none of the park-point hooks, and neither its
    span match nor its iteration settle reads an arm's ``deferred`` lane."""
    for hook in ("_deferred_span", "_deferred_iteration", "_dropped_iteration"):
        assert not hasattr(PdaKernel, hook), hook
        assert not hasattr(NestingKernel, hook), hook
    for path in ("_match_span", "_attempt_settle"):
        code = getattr(PdaKernel, path).__code__
        assert "deferred" not in code.co_names, path


def test_the_span_match_routes_as_the_base_did_its_terminals_alone_tried() -> None:
    """Leaf, dispatch, then the value-string and run codes, then the quantified
    literal or class; only that last pair runs under the method's one ``try``,
    whose handler hands the boundary to :meth:`_span_both`."""
    source = inspect.getsource(vars(PdaKernel)["_match_span"])
    steps = [
        "k == OP_LEAF1",
        "k == OP_VDISP",
        "k == OP_VSTR or k >= OP_VRUN",
        "self._match_once(",
        "try:",
        "match_lit(",
        "match_cc(",
        "except AttemptBoundary as both:",
        "self._span_both(",
    ]
    at = [source.index(step) for step in steps]
    assert at == sorted(at)
    assert source.count("try:") == 1 and source.count("except") == 1
