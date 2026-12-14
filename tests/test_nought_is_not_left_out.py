"""A figure typed as nought is a figure: it is held to its range and refused in words, never
taken for the default that a figure left out is given."""

from __future__ import annotations

import pytest

from motionsim.errors import Refusal
from motionsim.service.front_end import mains


@pytest.mark.parametrize("left_out", [{}, {"f": None}, {"f": ""}])
def test_a_mains_frequency_left_out_is_fifty_hertz(left_out) -> None:
    assert mains({"mains": {"v": 230} | left_out}).f == 50.0


@pytest.mark.parametrize("typed", [0, 0.0, "0", 10])
def test_a_mains_frequency_of_nought_is_refused_with_its_floor(typed) -> None:
    with pytest.raises(Refusal) as refused:
        mains({"mains": {"v": 230, "f": typed}})
    assert refused.value.reason == "mains frequency cannot be below 15 Hz"
    assert refused.value.fix == "raise mains frequency" and refused.value.field == "mains.f"
    assert mains({"mains": {"v": 230, "f": 60}}).f == 60.0


def test_a_share_of_the_link_capacitance_of_nought_is_refused_with_its_range() -> None:
    from motionsim.service.control.linking import link_share

    assert link_share({}) == link_share({"link_share": None}) == link_share({"link_share": ""}) == 1.0
    assert link_share({"link_share": 0.05}) == 0.05 and link_share({"link_share": "2"}) == 2.0
    for typed in (0, 0.0, "0", 0.01):
        with pytest.raises(Refusal) as refused:
            link_share({"link_share": typed})
        assert refused.value.reason == "the share of the link capacitance (0.05 to 100 times it) cannot be below 0.05"
        assert refused.value.field == "link.capacitance"
    with pytest.raises(Refusal, match="cannot be above 100"):
        link_share({"link_share": 101})
