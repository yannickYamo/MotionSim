"""A microcontroller's datasheet read by code alone: the fields the controller library holds for a
family (core, FPU, clock, the PWM's resolution and dead time, the converters' resolution, speed
and start from the PWM), each shown beside the page and the line it was read from.

Nothing here asks a language model: the text of the first pages is searched for the words a
datasheet's feature summary says these things with. A field not found is said to be not found;
the user gives it under Own figures. The file is not trusted: it is opened as the power-device
reader opens one (observe/ingest.py), its compressed streams measured before any PDF library
is let near it, and only its first pages are read, where a feature summary stands.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from pathlib import Path

from motionsim.observe import provider
from motionsim.observe.ingest import NOT_A_PDF, _loaded, _refused, check_streams

FIRST_PAGES = 16  # a datasheet's feature summary stands on its first pages
MOST_SECONDS = 30.0
LONGEST_LINE = 160

Found = dict  # {"value", "page", "line"}; value None and a "said" where it was not found

_CORE: tuple[tuple[re.Pattern, Callable[[re.Match], str]], ...] = (
    (re.compile(r"Cortex\W{0,2}M(0\+?|3|4|7|33|55|85)(F?)\b", re.I), lambda m: _arm(m[1])),
    (re.compile(r"\bRISC-?V\b|\bRV32", re.I), lambda m: "rv32"),
    (re.compile(r"\bXtensa\b", re.I), lambda m: "lx7"),
    (re.compile(r"\bC28x\b", re.I), lambda m: "c28"),
    (re.compile(r"\bdsPIC|16-bit\s+(?:DSC|digital signal controller)", re.I), lambda m: "dsc16"),
    (re.compile(r"\bAVR\b|8-bit\s+microcontroller", re.I), lambda m: "avr8"),
)
_MHZ = re.compile(r"(\d{1,4}(?:\.\d+)?)\s*(MHz|MIPS)\b")
_CLOCK_WORDS = ("cpu", "core", "up to", "frequency", "operat", "max", "mips", "performance")
_NOT_CLOCK = ("crystal", "oscillator", "xtal", "rc ", "input clock", "spi", "i2c", "uart", "usb", "bus", "flash")
_TIME = re.compile(r"(\d+(?:\.\d+)?)\s*(ps|ns)\b")
_ADC_BITS = re.compile(r"(\d{1,2})[- ]bit\b[^.;]{0,40}?\b(ADC|A/D|analog[- ]to[- ]digital|SAR)", re.I)
_RATE = re.compile(r"(\d+(?:\.\d+)?)\s*(MSPS|Msps|MS/s|ksps|kSPS|kS/s|KSPS)\b")
_DEAD = re.compile(r"dead[- ]?(time|band)", re.I)
_SYNC = re.compile(r"\btrigger|\bstart[- ]of[- ]conversion|\bSOC\b", re.I)


def _arm(n: str) -> str:
    return {"0": "m0p", "0+": "m0p", "3": "m4", "4": "m4", "7": "m7", "33": "m33", "55": "m7", "85": "m7"}[n]


def _pages(path: Path) -> tuple[list[str], int]:
    """The text of the first pages, and how many the file has."""
    data = _loaded(path)
    check_streams(data)
    pdfplumber = provider.needs("pdfplumber", "reading a PDF")
    started, pages = time.monotonic(), []
    try:
        with pdfplumber.open(path) as pdf:
            count = len(pdf.pages)
            if count == 0:
                raise _refused(f"{NOT_A_PDF} with any pages in it")
            for page in pdf.pages[:FIRST_PAGES]:
                if time.monotonic() - started > MOST_SECONDS:
                    break
                pages.append(page.extract_text() or "")
    except provider.ReaderFailed:
        raise
    except Exception:  # the PDF library fails in many ways on a damaged file, and they all mean this
        raise _refused(f"{NOT_A_PDF} that can be opened: it is damaged or cut short") from None
    return pages, count


def _lines(pages: list[str]):
    for k, text in enumerate(pages):
        for line in text.splitlines():
            if line.strip():
                yield k + 1, " ".join(line.split())


def _at(value, page: int, line: str) -> Found:
    return {"value": value, "page": page, "line": line[:LONGEST_LINE]}


def _missing(what: str, read: int) -> Found:
    return {"value": None, "page": None, "line": None, "said": f"no {what} found in the first {read} pages"}


def _core(lines: list[tuple[int, str]]) -> tuple[Found, bool]:
    """The core's class, and whether its name says it has an FPU (a Cortex-M4F's F)."""
    for pattern, kind in _CORE:
        for page, line in lines:
            m = pattern.search(line)
            if m:
                return _at(kind(m), page, line), bool(m.lastindex and m.lastindex >= 2 and m[2])
    return {"value": None, "page": None, "line": None}, False


def _fpu(lines: list[tuple[int, str]], core: str | None, named: bool) -> Found:
    if core in ("m0p", "dsc16", "avr8"):
        return {"value": "none", "page": None, "line": None, "said": "its core has no FPU"}
    for page, line in lines:
        low = line.lower()
        if "double" in low and "precision" in low and ("fpu" in low or "floating" in low):
            return _at("double", page, line)
    for page, line in lines:
        low = line.lower()
        if "fpu" in low or "floating-point unit" in low or "floating point unit" in low:
            return _at("single", page, line)
    if named:
        return {"value": "single", "page": None, "line": None, "said": "the core's name ends in F: it has an FPU"}
    return {"value": "none", "page": None, "line": None, "said": "no FPU is named in the pages read"}


def _clock(lines: list[tuple[int, str]]) -> Found | None:
    best: Found | None = None
    for page, line in lines:
        low = line.lower()
        if not any(w in low for w in _CLOCK_WORDS) or any(w in low for w in _NOT_CLOCK):
            continue
        for m in _MHZ.finditer(line):
            value = float(m[1])
            if 1.0 <= value <= 5000.0 and (best is None or value > best["value"]):
                best = _at(value, page, line)
    return best


def _pwm_ns(lines: list[tuple[int, str]]) -> Found | None:
    best: Found | None = None
    for page, line in lines:
        low = line.lower()
        if "resolution" not in low or not ("pwm" in low or "timer" in low):
            continue
        for m in _TIME.finditer(line):
            ns = float(m[1]) / (1000.0 if m[2] == "ps" else 1.0)
            if 0.001 <= ns <= 1000.0 and (best is None or ns < best["value"]):
                best = _at(ns, page, line)
    return best


def _first(lines: list[tuple[int, str]], test: Callable[[str], object]) -> Found | None:
    for page, line in lines:
        got = test(line)
        if got is not None and got is not False:
            return _at(got, page, line)
    return None


def _adc_rate(line: str) -> float | None:
    low = line.lower()
    if not ("adc" in low or "conver" in low or "a/d" in low):
        return None
    rates = [float(m[1]) / (1000.0 if m[2].lower().startswith("k") else 1.0) for m in _RATE.finditer(line)]
    return max(rates) if rates else None


def _adc_sync(line: str) -> bool | None:
    low = line.lower()
    adc = "adc" in low or "conversion" in low or "a/d" in low
    return True if adc and ("pwm" in low or "timer" in low) and _SYNC.search(line) else None


def _name(pages: list[str], file: str) -> Found:
    for page, line in _lines(pages[:1]):
        m = re.search(r"\b[A-Z]{2,}[A-Z0-9]*\d[A-Z0-9x-]*\b", line)
        if m:
            return _at(m[0], page, line)
    return {"value": Path(file).stem[:64], "page": None, "line": None, "said": "taken from the file's name"}


def fields_of(pages: list[str], file: str) -> dict[str, Found]:
    """Every field the library holds for a family, read from the pages' text, each with its source."""
    lines = list(_lines(pages))
    read = len(pages)
    core, named = _core(lines)
    adc_bits = _first(lines, lambda s: int(m[1]) if (m := _ADC_BITS.search(s)) and 6 <= int(m[1]) <= 24 else None)
    found: dict[str, Found | None] = {
        "name": _name(pages, file),
        "core": core if core["value"] else _missing("core named", read),
        "fpu": _fpu(lines, core["value"], named),
        "clock_mhz": _clock(lines),
        "pwm_ns": _pwm_ns(lines),
        "dead_time": _first(lines, lambda s: True if _DEAD.search(s) else None),
        "adc_bits": adc_bits,
        "adc_msps": _first(lines, _adc_rate),
        "adc_sync": _first(lines, _adc_sync),
    }
    words = {"clock_mhz": "core clock", "pwm_ns": "PWM resolution", "dead_time": "dead time",
             "adc_bits": "converter resolution", "adc_msps": "converter speed", "adc_sync": "converter start from the PWM"}  # fmt: skip
    return {k: (v if v is not None else _missing(words.get(k, k), read)) for k, v in found.items()}


def read(path: Path, file: str) -> dict:
    """A datasheet read: each field with its source, and the controller its figures make where
    its core and clock were found (`own`, as a request carries the user's figures)."""
    pages, count = _pages(path)
    fields = fields_of(pages, file)
    own = {k: fields[k]["value"] for k in ("name", "core", "fpu", "clock_mhz", "pwm_ns", "adc_bits", "adc_msps")}
    own = {k: v for k, v in own.items() if v is not None}
    missing = [k for k in ("core", "clock_mhz") if fields[k]["value"] is None]
    return {
        "file": file,
        "pages": count,
        "pages_read": len(pages),
        "fields": fields,
        "own": None if missing else own,
        "missing": missing,
        "said": f"read by code from the first {len(pages)} of {count} pages: each figure beside the line it came from",
    }
