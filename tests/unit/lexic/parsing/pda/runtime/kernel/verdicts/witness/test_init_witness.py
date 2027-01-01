"""Tests for lexic.parsing.pda.runtime.kernel.verdicts.witness — the group's
marker: the live set asks the witness in its own module."""

from __future__ import annotations

from lexic.parsing.pda.runtime.kernel.verdicts import witness


def test_the_package_declares_no_surface_of_its_own() -> None:
    """A marker: nothing but its docstring and the modules below it."""
    own = {name for name in vars(witness) if not name.startswith("__")}
    assert own <= {"endings", "reach", "witness"}
