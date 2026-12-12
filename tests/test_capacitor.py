"""The DC link's capacitor bank, held to figures worked out by hand: a can's capacitance from its
class's energy, its resistance from its loss angle, its hot spot and life, and the bank grown
until every can passes."""

from __future__ import annotations

import math

import pytest

from motionsim import guard
from motionsim.power import capacitor as cap


def test_a_can_of_a_class_holds_its_energy_and_heats_by_its_loss_angle() -> None:
    can = cap.can_of(cap.SNAP_IN, 450)
    # 2 × 45 J / 450² = 444 µF; the E6 value under it is 330 µF.
    assert can.c == pytest.approx(330e-6)
    # tan δ 0.10 at 100 Hz: 0.10 / (2π × 100 × 330 µF) = 0.4823 Ω.
    assert can.esr_ref == pytest.approx(0.10 / (2 * math.pi * 100 * 330e-6))
    # Its rated 2 A gives a 5 K rise: 5 / (4 × 0.4823) = 2.592 K/W.
    assert can.rth == pytest.approx(5 / (4 * can.esr_ref))


def test_a_can_at_its_rated_ripple_rises_by_its_rated_rise_and_lives_by_its_hot_spot() -> None:
    can = cap.can_of(cap.SNAP_IN, 450)
    one = cap.judged(can, 1, 1, cap.Duty(v_max=300, c_needed=300e-6, i_hf=0.0, i_lf=2.0, t_air=40, life_target=20000))
    assert one.t_hot == pytest.approx(45.0)
    # 5,000 h at 105 °C, doubled for each 10 K under it: 60 K under is 2⁶ × 5,000 = 320,000 h.
    assert one.life == pytest.approx(320000)
    assert one.level == guard.Level.ok


def test_the_bus_chooses_the_kind_and_its_voltage_class() -> None:
    low = cap.bank(v_max=54.6, c_needed=300e-6, i_hf=20)
    # 54.6 V over 80 % is 68 V: the 80 V class. 20 A takes five polymer cans of 4 A, against ten
    # radial ones (20 × √0.15 / 0.8 = 9.7).
    assert low.can.kind is cap.POLYMER and low.can.v_rated == 80 and low.parallel == 5
    mains = cap.bank(v_max=358, c_needed=470e-6, i_hf=4, i_lf=3)
    assert mains.can.kind is cap.SNAP_IN and mains.can.v_rated == 450
    car = cap.bank(v_max=932, c_needed=200e-6, i_hf=150)
    # 932 V over 80 % is 1,165 V: the 1,200 V class, film.
    assert car.can.kind is cap.FILM and car.can.v_rated == 1200


def test_the_bank_grows_until_each_can_carries_its_share() -> None:
    car = cap.bank(v_max=932, c_needed=10e-6, i_hf=150)
    # 150 A over cans rated 30 A each: five, though one would hold the capacitance.
    assert car.parallel == 5 and car.level == guard.Level.ok
    assert car.i_can == pytest.approx(30.0)


def test_a_bank_that_cannot_last_the_hours_asked_says_so_at_its_largest() -> None:
    held = cap.bank(v_max=358, c_needed=470e-6, i_hf=4, i_lf=3, life_target=1e9)
    assert held.parallel == cap.MOST_CANS and held.level == guard.Level.fail
    (life,) = [c for c in held.checks if c.topic == "life"]
    assert life.level == guard.Level.fail


def test_a_low_bus_takes_hybrid_polymer_where_it_carries_the_current_in_fewer_cans() -> None:
    can = cap.can_of(cap.POLYMER, 35)
    # 2 × 0.6 J / 35² = 980 µF: 680 µF; loss angle 6.0 at 100 kHz gives 6 / (2π × 100 kHz × 680 µF) = 14.0 mΩ.
    assert can.c == pytest.approx(680e-6)
    assert can.esr_ref == pytest.approx(6.0 / (2 * math.pi * 100e3 * 680e-6))
    # 18 A at the switching frequency: radial cans carry 0.8 A as heating at 100 Hz, their 100 kHz
    # resistance 0.15 of it, so 18 × √0.15 / 0.8 = 8.7: nine; polymer cans 4 A: five.
    tool = cap.bank(v_max=21, c_needed=1000e-6, i_hf=18)
    assert tool.can.kind is cap.POLYMER and tool.parallel == 5


def test_a_held_link_weighs_electrolytic_against_film_and_takes_the_smaller_that_passes() -> None:
    # A 390 V link a stage holds stands on 450 V cans at nine tenths (405 V); one that rises with
    # its source needs 500 V ones (400 V at eight tenths).
    held = cap.chosen(cap.Duty(390, 1000e-6, 2, 2, 40.0, 20000.0, held=True))
    assert held.can.v_rated == 450 and "90 % of the 1 × 450 V" in held.checks[0].message
    assert cap.bank(v_max=390, c_needed=1000e-6, i_hf=2, i_lf=2).can.v_rated == 500
    # A 450 V snap-in can stores 2 × 45 J / 450² = 444 µF, so 330 µF: four make 1,320 µF in
    # 4 × ½ × 330e-6 × 450² / 1e6 = 134 cm³. Film cans of 330 µF take 1/0.15 as much each.
    assert held.can.kind is cap.SNAP_IN and held.parallel == 4
    assert held.volume == pytest.approx(4 * 0.5 * 330e-6 * 450**2 / 1e6)
    film = cap._fewest(cap.can_of(cap.FILM, 450), 1, cap.Duty(390, 1000e-6, 2, 2, 40.0, 20000.0, held=True))
    assert film.level == guard.Level.ok and film.volume == pytest.approx(held.volume / 0.15)
    # 60 A at the switching frequency: a snap-in can carries 2 A as heating as at 100 Hz, and a
    # switching ampere heats it as √0.35 of one, so it takes 60 × √0.35 / 2 = 17.7, 18 cans, 601 cm³.
    # Two film cans carry 30 A each in 2 × 33.4 J / 0.15e6 = 446 cm³: film is the bank.
    busy = cap.chosen(cap.Duty(390, 100e-6, 60, 0, 40.0, 20000.0, held=True))
    assert busy.can.kind is cap.FILM and busy.parallel == 2 and busy.level == guard.Level.ok
    snap = cap._fewest(cap.can_of(cap.SNAP_IN, 450), 1, cap.Duty(390, 100e-6, 60, 0, 40.0, 20000.0, held=True))
    assert snap.parallel == 18 and snap.volume > busy.volume


def test_every_kind_weighed_stands_beside_the_bank_and_a_kind_asked_for_is_taken() -> None:
    duty = cap.Duty(390, 1000e-6, 2, 2, 40.0, 20000.0, held=True)
    held = cap.chosen(duty)
    assert [b.can.kind.id for b in held.beside] == ["snap_in", "film"] and held in held.beside
    assert cap.best(held.beside) is held
    film = cap.chosen(duty, "film")
    assert film.can.kind is cap.FILM and film.volume > held.volume and film.loss < held.loss
    assert cap.best(film.beside).can.kind is cap.SNAP_IN
    # A kind not made for this bus (chosen before the bus changed): the proposed one is taken.
    assert cap.chosen(duty, "polymer").can.kind is cap.SNAP_IN
