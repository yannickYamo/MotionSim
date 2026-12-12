"""The Controller block: the made-up controller is the measured Cortex-M4F, so an unchanged design's
verdict is today's to the word; the library holds about twenty families, each complete; on any
other controller the step's time is scaled from the measured count, always said as an estimate
with its band, and never passed or failed where the band reaches across the share of the period;
an unknown datasheet is read by code alone, each field beside its page and line, with no network
and no model."""

from __future__ import annotations

import base64
import socket
import sys
import zlib
from pathlib import Path

import pytest
from test_control_bench import started, workspace

from motionsim.control import mcu, verdict_chip
from motionsim.control.codegen.chips import PROFILES
from motionsim.control.codegen.support import SCHEMES
from motionsim.control.mcu_library import FAMILIES, MADE, MADE_UP
from motionsim.errors import Refusal
from motionsim.service.control.judging import verdict_of
from motionsim.service.routes import dispatch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import chip_steps

LIBRARY = [f for f in FAMILIES if f.id not in MADE]  # the made-up classes are proposed, not listed
UNMEASURED = [f.id for f in LIBRARY if not mcu.resolved({"family": f.id}).measured]


def quality(scheme: str, f_control: float, salient: bool = False) -> dict:
    blocks = chip_steps.blocks_of(scheme)
    return {"scheme": {"id": scheme}, "blocks": blocks, "f_sw": f_control, "f_control": f_control, "salient": salient}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Nothing here may reach the network, a model's above all."""

    def refused(*_a, **_k):
        raise AssertionError("a connection was opened")

    monkeypatch.setattr(socket, "create_connection", refused)
    monkeypatch.setattr(socket.socket, "connect", refused)


def test_the_library_holds_about_twenty_families_each_complete() -> None:
    assert 20 <= len(LIBRARY) <= 24
    assert len({f.id for f in FAMILIES}) == len(FAMILIES)
    for f in FAMILIES:
        for text in (f.name, f.core_said, f.pwm, f.adc, f.adc_sync, f.runs, f.toolchain, f.implication):
            assert text.strip(), f.id
        assert f.core in mcu.CORES and f.fpu in mcu.FPUS, f.id
        assert 1 <= f.clock_mhz <= 2000 and 6 <= f.adc_bits <= 24 and f.adc_msps > 0, f.id
        assert 0 < f.rate_khz[0] < f.rate_khz[1], f.id
        assert f.target == "" or f.target in {p.id for p in PROFILES}, f.id
        # A core with no FPU has none in the library.
        assert mcu.CORES[f.core].hard is not None or f.fpu == "none", f.id


def test_every_family_the_port_is_written_for_is_in_the_library_as_its_profile_has_it() -> None:
    by_id = {f.id: f for f in FAMILIES}
    for p in PROFILES:
        f = by_id[p.id]
        assert (f.clock_mhz, f.fpu, f.core_said, f.target) == (p.clock_mhz, p.fpu, p.core, p.id)


def test_the_made_up_controller_is_the_measured_cortex_m4f() -> None:
    for given in (None, {"family": MADE_UP}, {}):
        chip = mcu.resolved(given)
        assert chip.measured and chip.clock_mhz * 1e6 == verdict_chip.CLOCK_HZ
        assert mcu.carried(given) is None  # carried by no key: the quality is today's


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("f_control", [20e3, 80e3, 400e3])
@pytest.mark.parametrize("salient", [False, True])
def test_an_unchanged_design_is_judged_as_today_to_the_word(scheme, f_control, salient) -> None:
    q = quality(scheme, f_control, salient)
    today = verdict_chip._chip_step(q)
    assert verdict_chip._chip_step(q | {"controller": {"family": MADE_UP}}) == today
    # The family the made-up controller is the class of, at its clock, keeps the measured verdict.
    assert verdict_chip._chip_step(q | {"controller": {"family": "stm32g4"}}) == today
    own = {"family": "own", "own": {"core": "m4", "fpu": "single", "clock_mhz": 170}}
    assert verdict_chip._chip_step(q | {"controller": own}) == today
    assert "estimated" not in str(today)


def test_the_verdict_route_judges_a_made_up_controller_as_one_with_none() -> None:
    q = quality("foc_servo", 20e3)
    assert verdict_of({"quality": q | {"controller": {"family": MADE_UP}}}) == verdict_of({"quality": q})


@pytest.mark.parametrize("family", UNMEASURED)
def test_on_another_family_the_step_is_an_estimate_with_its_band(family) -> None:
    chip = mcu.resolved({"family": family})
    worst = verdict_chip.STEPS["foc_servo"]["surface"][1]
    core = mcu.CORES[chip.core]
    rate = core.hard if (core.hard is not None and chip.fpu != "none") else core.soft
    least = worst * rate / (chip.clock_mhz * 1e6)  # the count, by the core's cycles, at its clock
    e = mcu.step_time(worst, chip)
    assert not e.measured and e.least == pytest.approx(least)
    assert e.low == pytest.approx(least / (1 + core.margin)) and e.high == pytest.approx(least * (1 + core.margin))
    for f_control in (2e3, 20e3, 200e3):
        [found] = verdict_chip._chip_step(quality("foc_servo", f_control) | {"controller": {"family": family}})
        assert found["said"].startswith("estimated"), found["said"]
        assert "estimated" in found["head"] and "between" in found["said"] and chip.name in found["said"]


@pytest.mark.parametrize("family", UNMEASURED)
def test_close_to_the_limit_an_estimate_is_neither_a_pass_nor_a_fail(family) -> None:
    chip = mcu.resolved({"family": family})
    worst = verdict_chip.STEPS["foc_servo"]["surface"][1]
    least = mcu.step_time(worst, chip).least
    f_control = verdict_chip.SHARE / least  # the estimate's middle on the share a step may take
    [found] = verdict_chip._chip_step(quality("foc_servo", f_control) | {"controller": {"family": family}})
    assert found["tag"] == "note" and found["lever"] is None
    assert found["head"].endswith("estimated, check on the chip")
    assert found["said"].startswith("estimated, check on the chip")


def test_an_estimate_that_does_not_fit_offers_a_frequency_where_its_whole_band_fits() -> None:
    controller = {"controller": {"family": "rp2040"}}
    [failed] = verdict_chip._chip_step(quality("foc_servo", 20e3) | controller)
    assert failed["tag"] == "improve" and failed["head"] == "the control step is estimated not to fit the chip's period"
    to = failed["lever"]["to"]
    assert to < 20e3 and "MHz or more on this core" in failed["expect"]
    [fits] = verdict_chip._chip_step(quality("foc_servo", to) | controller)
    assert fits["tag"] == "good" and fits["said"].startswith("estimated: the control step fits")
    assert fits["said"].endswith("check it on the chip")


def test_with_buried_magnets_the_double_build_is_estimated_on_another_chip() -> None:
    q = quality("foc_servo", 1e3, salient=True) | {"controller": {"family": "stm32h7"}}
    [found] = verdict_chip._chip_step(q)
    assert "built in double it holds the run, and on STM32H7 its step is estimated at" in found["said"]


def test_a_controller_that_cannot_be_one_is_refused_by_its_field() -> None:
    for given, field in (
        ({"family": "nope"}, "controller.family"),
        ({"family": "own", "own": {"core": "z80", "clock_mhz": 4}}, "controller.own.core"),
        ({"family": "own", "own": {"core": "m4", "clock_mhz": -1}}, "controller.own.clock_mhz"),
        ({"family": "own", "own": {"core": "m4"}}, "controller.own.clock_mhz"),
        ("stm32g4", "controller"),
    ):
        with pytest.raises(Refusal) as refused:
            mcu.resolved(given)
        assert refused.value.field == field
    own = mcu.carried({"family": "own", "own": {"core": "m0p", "fpu": "single", "clock_mhz": 48, "name": "a\x07b"}})
    assert own == {
        "family": "own",
        "own": {"name": "ab", "core": "m0p", "fpu": "none", "clock_mhz": 48.0, "pwm_ns": 1000 / 48},
    }


def test_the_controller_route_proposes_the_made_up_one_and_says_what_each_family_changes() -> None:
    ws = workspace()
    data = started("example-mosfet", ws)
    status, body = dispatch("/api/controller", data, ws)
    assert status == 200, body
    assert body["chosen"]["id"] == body["proposed"]["id"] == MADE_UP and body["proposed"]["why"]
    assert body["proposed"]["step"]["measured"] and body["proposed"]["step"]["said"].startswith("measured")
    assert len(body["library"]) == len(LIBRARY)
    for f in body["library"]:
        assert f["changes"] and f["changes"][-1].startswith("C export: ")
        measured = f["id"] == "stm32g4"
        assert f["step"]["measured"] is measured and f["step"]["said"].startswith(
            "measured" if measured else "estimated"
        )
    status, chosen = dispatch("/api/controller", data | {"controller": {"family": "esp32c3"}}, ws)
    assert status == 200 and chosen["chosen"]["id"] == "esp32c3"
    assert "the dead time from the gate driver" in chosen["chosen"]["changes"]
    assert any(c.startswith("fixed point") for c in chosen["chosen"]["changes"])
    assert chosen["chosen"]["target"]["fixed_point"] and not chosen["chosen"]["target"]["template"]


def test_a_lab_run_carries_the_controller_to_its_verdict_and_none_for_the_made_up_one() -> None:
    ws = workspace()
    data = started("example-mosfet", ws) | {"scheme": "foc_servo", "scenario": {"kind": "hold"}}
    status, plain = dispatch("/api/control/run", data | {"controller": {"family": MADE_UP}}, ws)
    assert status == 200, plain
    assert "controller" not in plain["quality"] and not any("controller" in t for t in plain["taken"])
    status, body = dispatch("/api/control/run", data | {"controller": {"family": "nrf52"}}, ws)
    assert status == 200, body
    assert body["quality"]["controller"] == {"family": "nrf52"}
    [step] = [f for f in body["verdict"]["findings"] if f["id"] == "chip_step"]
    assert step["said"].startswith("estimated") and "nRF52" in step["said"]


def test_a_design_file_takes_a_controller_and_refuses_one_that_cannot_be() -> None:
    from motionsim.design.setup_file import validate_setup

    ws = workspace()
    setup = started("example-mosfet", ws) | {"devices": ["example-mosfet"]}
    setup.pop("device")
    validate_setup(setup | {"controller": {"family": "rp2350"}})
    with pytest.raises(Refusal):
        validate_setup(setup | {"controller": {"family": "z80"}})


def test_the_c_target_says_the_chosen_family() -> None:
    from motionsim.service.controller import target_md, target_of

    g4 = target_of(mcu.resolved({"family": "stm32g4"}))
    assert g4["template"] and g4["flags"][0] == "-mcpu=cortex-m4"
    c3 = mcu.resolved({"family": "esp32c3"})
    text = target_md(c3, 20e3, 20e3)
    assert text.startswith("# The controller: ESP32-C3") and "integer arithmetic" in text and "gate driver" in text
    assert "estimate" in target_md(mcu.resolved({"family": "stm32h7"}), 20e3, 20e3)


# --- the datasheet reader --------------------------------------------------------------------


def pdf(pages: list[list[str]]) -> bytes:
    """A small PDF of text pages, written by hand: each page its lines in Helvetica."""
    objects: list[bytes] = []
    kids = []
    font = 3 + 2 * len(pages)
    for k, lines in enumerate(pages):
        ops = "BT /F1 10 Tf 14 TL 50 780 Td " + " ".join(f"({line}) Tj T*" for line in lines) + " ET"
        stream = zlib.compress(ops.encode("latin-1"))
        page_no, content_no = 3 + 2 * k, 4 + 2 * k
        kids.append(f"{page_no} 0 R")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Contents {content_no} 0 R "
            f"/Resources << /Font << /F1 {font} 0 R >> >> >>".encode()
        )
        objects.append(f"<< /Length {len(stream)} /Filter /FlateDecode >>\nstream\n".encode() + stream + b"\nendstream")
    head = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(pages)} >>".encode(),
    ]
    every = [*head, *objects, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(every, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(every) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(every) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


SHEET = [
    [
        "QZ7700 motor-control microcontroller",
        "Arm Cortex-M33 core with FPU, up to 150 MHz CPU frequency",
        "Internal 4 to 48 MHz crystal oscillator",
        "Advanced PWM timers with 250 ps resolution",
        "Complementary outputs with programmable dead-time insertion",
    ],
    [
        "Analog",
        "Two 12-bit SAR ADCs, up to 5 Msps each",
        "ADC conversions triggered by the PWM timer at any point of the period",
    ],
]


def read(raw: bytes, name: str = "qz7700.pdf") -> dict:
    status, body = dispatch(
        "/api/controller/read", {"name": name, "base64": base64.b64encode(raw).decode()}, workspace()
    )
    assert status in (200, 422), body
    return body


def test_a_datasheet_is_read_by_code_each_field_beside_its_page_and_line() -> None:
    body = read(pdf(SHEET))
    f = body["fields"]
    assert (body["pages"], body["pages_read"]) == (2, 2)
    assert f["name"]["value"] == "QZ7700"
    assert (f["core"]["value"], f["core"]["page"]) == ("m33", 1) and "Cortex-M33" in f["core"]["line"]
    assert (f["fpu"]["value"], f["fpu"]["page"]) == ("single", 1)
    # The crystal's 48 MHz is not the core's clock.
    assert f["clock_mhz"]["value"] == 150.0 and f["clock_mhz"]["line"].endswith("up to 150 MHz CPU frequency")
    assert f["pwm_ns"]["value"] == pytest.approx(0.25) and f["pwm_ns"]["page"] == 1
    assert f["dead_time"]["value"] is True and "dead-time" in f["dead_time"]["line"]
    assert (f["adc_bits"]["value"], f["adc_bits"]["page"]) == (12, 2)
    assert (f["adc_msps"]["value"], f["adc_msps"]["page"]) == (5.0, 2)
    assert f["adc_sync"]["value"] is True and f["adc_sync"]["page"] == 2
    assert body["own"] == {
        "name": "QZ7700", "core": "m33", "fpu": "single", "clock_mhz": 150.0, "pwm_ns": 0.25, "adc_bits": 12, "adc_msps": 5.0,
    }  # fmt: skip
    # What was read is a controller the block takes as the user's own.
    chip = mcu.resolved({"family": "own", "own": body["own"]})
    assert chip.name == "QZ7700" and not chip.measured


def test_a_field_not_found_is_said_to_be_not_found_and_no_controller_is_made_without_core_and_clock() -> None:
    body = read(pdf([["A sensor interface chip", "Supply 1.8 V to 3.6 V"]]), "other.pdf")
    assert body["own"] is None and body["missing"] == ["core", "clock_mhz"]
    assert body["fields"]["clock_mhz"] == {
        "value": None, "page": None, "line": None, "said": "no core clock found in the first 1 pages",
    }  # fmt: skip
    assert body["fields"]["name"]["said"] == "taken from the file's name"


def test_a_file_that_is_not_a_pdf_is_refused_in_words() -> None:
    body = read(b"not a pdf at all")
    assert body["refused"].startswith("that file is not a PDF")


def test_the_c_export_carries_the_chosen_target_and_none_for_the_made_up_one() -> None:
    import io
    import zipfile

    from motionsim.service.control.export_c import export_c

    ws = workspace()
    made = export_c(started("example-mosfet", ws) | {"controller": {"family": "esp32c3"}}, replay=False)
    names = zipfile.ZipFile(io.BytesIO(made["bytes"])).namelist()
    assert made["target"]["family"] == "esp32c3" and made["target"]["fixed_point"]
    assert "motionsim_ctrl/TARGET.md" in names
    plain = export_c(started("example-mosfet", ws), replay=False)
    assert "target" not in plain
    assert not any(n.endswith("TARGET.md") for n in zipfile.ZipFile(io.BytesIO(plain["bytes"])).namelist())


def test_the_design_packs_step_on_the_chip_is_said_on_the_controller_chosen() -> None:
    from motionsim.designpack.control_part import _chip_step

    ws = workspace()
    request = started("example-mosfet", ws)
    [today] = _chip_step(request, ws)
    assert today["said"].startswith("the control step fits") and "estimated" not in today["said"]
    assert _chip_step(request | {"controller": {"family": MADE_UP}}, ws) == [today]
    [estimated] = _chip_step(request | {"controller": {"family": "same5x"}}, ws)
    assert estimated["said"].startswith("estimated") and "SAM E5x" in estimated["said"]
