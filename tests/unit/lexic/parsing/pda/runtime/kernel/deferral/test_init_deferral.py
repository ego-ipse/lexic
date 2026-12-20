"""Tests for lexic.parsing.pda.runtime.kernel.deferral — the parks and the resumes.

The package is a marker: the kernel entry is its import surface, and the
deferring kernel's chain lives in the modules below it, over the driver.
"""

from __future__ import annotations

from lexic.parsing.pda.runtime.kernel import deferral
from lexic.parsing.pda.runtime.kernel.deferral.deferring import Deferring
from lexic.parsing.pda.runtime.kernel.deferral.parks import DEFERRING_SLOTS
from lexic.parsing.pda.runtime.kernel.deferral.resume import Resuming
from lexic.parsing.pda.runtime.kernel.driver import PdaKernel
from lexic.parsing.pda.runtime.kernel.kernel import (
    DeferringKernel,
    DeferringNestingKernel,
)
from lexic.parsing.trace import WatchedDeferringKernel, WatchedDeferringNestingKernel


def test_the_package_declares_no_surface_of_its_own() -> None:
    """A marker: nothing but its docstring and the modules below it."""
    own = {name for name in vars(deferral) if not name.startswith("__")}
    assert own <= {"deferring", "parks", "resume"}


def test_the_deferring_kernel_extends_the_driver_in_order() -> None:
    """The park points over the resumes over the driver: a deferring kernel is
    a kernel, and every override lands above the body it calls."""
    order = [DeferringKernel.__mro__.index(c) for c in (Deferring, Resuming, PdaKernel)]
    assert order == sorted(order)


def test_both_concrete_deferring_kernels_declare_the_deferrals_one_slot() -> None:
    """The chain's classes declare no slots; the concrete kernels, watched and
    not, add the deferral's state as one slot each."""
    assert Deferring.__slots__ == Resuming.__slots__ == ()
    assert DEFERRING_SLOTS == ("_deferral",)
    assert (
        DeferringKernel.__slots__ == WatchedDeferringKernel.__slots__ == DEFERRING_SLOTS
    )


def test_both_concrete_deferring_nesting_kernels_declare_the_one_slot() -> None:
    """The counted deferring kernels, watched and not, add the same one slot."""
    assert DeferringNestingKernel.__slots__ == DEFERRING_SLOTS
    assert WatchedDeferringNestingKernel.__slots__ == DEFERRING_SLOTS


def test_the_deferral_overrides_the_paths_it_parks_on() -> None:
    """The park points are the deferring kernel's own — the base kernel has
    none of them — and it reaches them by overriding the base's span match,
    iteration settle, arm settle, entry ends, miss and attempt over ``super``;
    the sub-run itself it never overrides."""
    hooks = {"_deferred_span", "_deferred_iteration", "_dropped_iteration"}
    assert not any(hasattr(PdaKernel, hook) for hook in hooks)
    assert hooks <= set(vars(Deferring))
    paths = {
        "_match_span",
        "_attempt_settle",
        "_settle_arm",
        "_other_ends",
        "_missed",
        "attempt",
    }
    assert paths <= set(vars(Deferring))
    assert all(hasattr(PdaKernel, path) for path in paths)
    assert not {"_attempt_run", "_sub_drive"} & (
        set(vars(Deferring)) | set(vars(Resuming))
    )
    assert "_sub_died" in vars(Resuming)
