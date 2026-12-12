"""A power stage solved again with the same parts and conditions gives what it gave before, and a
part changed in any figure is solved afresh."""

from __future__ import annotations

import pytest

from motionsim.errors import Refusal
from motionsim.power import solved


def test_the_same_arguments_are_solved_once_and_a_changed_part_again(monkeypatch) -> None:
    import tempfile
    from pathlib import Path

    from motionsim import page

    ws = page.Workspace(Path(tempfile.mkdtemp()))
    part = ws.device("example-sic-module")
    worked = []

    @solved.remembered
    def stage(device, v: float, *, f: float = 1.0):
        worked.append((device.part_number, v, f))
        return {"v": v}

    first = stage(part, 400.0, f=2.0)
    again = stage(ws.device("example-sic-module"), 400.0, f=2.0)  # the part read again from its file
    assert again == first
    assert len(worked) == 1
    again["v"] = 0.0  # whoever changes what they were given changes nothing kept
    assert stage(part, 400.0, f=2.0) == first
    ratings = part.ratings.model_copy(update={"tj_max": part.ratings.tj_max - 1})
    changed = part.model_copy(update={"ratings": ratings})  # one figure deep inside the part
    stage(changed, 400.0, f=2.0)
    stage(part, 401.0, f=2.0)
    assert len(worked) == 3


def test_a_refusal_is_given_again_and_an_argument_with_no_value_is_never_kept() -> None:
    calls = []

    @solved.remembered
    def stage(v, extra=None):
        calls.append(v)
        if v < 0:
            raise Refusal("no")
        return v

    for _ in range(2):
        with pytest.raises(Refusal):
            stage(-1.0)
    assert calls == [-1.0]
    stage(1.0, extra=[1])
    stage(1.0, extra=[1])
    assert calls == [-1.0, 1.0, 1.0]
