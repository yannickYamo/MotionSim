"""A battery power unit, for the page and the command line: the answer for the whole unit,
the places its stages meet that decide whether it works, each stage's own verdict, the
control of the stages through time, and that control as C.

A unit is given as a file or a request, every figure optional: what is left out is the
application's common practice (USUAL), so a first run is a whole unit and each figure the
user knows replaces one of ours.
"""

from __future__ import annotations

from motionsim.service.unit.answer import answer, answer_steps, worst_duty
from motionsim.service.unit.beside import beside
from motionsim.service.unit.defaults import SECTIONS, USUAL, starting_unit, usual
from motionsim.service.unit.judged import judged
from motionsim.service.unit.model import unit_of
from motionsim.service.unit.own import route as own_c
from motionsim.service.unit.parts import MOST_PARTS, STAGE_PARTS, parts, sentence_of
from motionsim.service.unit.sources import sources
from motionsim.service.unit.timeline import bundle, control, export_c, route_export_c
from motionsim.service.unit.together import bank

__all__ = [
    "MOST_PARTS",
    "SECTIONS",
    "STAGE_PARTS",
    "USUAL",
    "answer",
    "answer_steps",
    "bank",
    "beside",
    "bundle",
    "control",
    "export_c",
    "judged",
    "own_c",
    "parts",
    "route_export_c",
    "sentence_of",
    "sources",
    "starting_unit",
    "unit_of",
    "usual",
    "worst_duty",
]
