"""What a semiconductor maker's name or a real part number would show as, kept as fingerprints.

The repository names no maker of power semiconductors and no real part number: parts are
made-up, and documents say "the second vendor" or "part D". So that a test can look for the
names everywhere, this file holds each one's fingerprint (a short hash) and never the name:
a piece of text is hashed the same way and held against them.
"""

from __future__ import annotations

import hashlib
import re
import zlib
from typing import NamedTuple


def _print(text: bytes) -> str:
    return hashlib.blake2b(text, digest_size=8).hexdigest()


# One name each: the two letters it starts with and its length (so the search hashes only where
# a name could start), how it must stand (L: a word starts there; R: a word ends there; D: a
# digit follows, after at most one space), a quick sum of it (so the hash is worked out only where
# the quick sum agrees) and its fingerprint, both of it in lower case.
NAMED_ROWS = (
    ("in", 8, "", 6390, "70978b2cb78be4ad"),
    ("wo", 9, "", 52120, "9cbfac13bbdfcd6b"),
    ("cr", 4, "LR", 12794, "b695c12aa7a1dd0d"),
    ("on", 6, "", 8111, "fe8dcc6dd691562e"),
    ("on", 16, "", 40533, "7eb418c9977b87b7"),
    ("st", 7, "", 17326, "c1712ec8b51838d6"),
    ("te", 17, "", 38065, "7844f495ca2dc5b3"),
    ("ne", 8, "", 23534, "9b973105ed5693a0"),
    ("ro", 4, "LR", 51036, "66340309e5f82dd1"),
    ("vi", 6, "", 23767, "5aedc5145a7d6d6c"),
    ("to", 7, "", 31614, "9ca7e1f5e0fe5dcb"),
    ("ga", 11, "", 25269, "9daa4c79f4014c4f"),
    ("na", 7, "", 9011, "26feee0d57e60478"),
    ("tr", 10, "", 64410, "5c5555e7ac0f2123"),
    ("mi", 10, "", 27417, "e1ac7ef89ff55e98"),
    ("se", 8, "", 54507, "2e744381c0270b00"),
    ("fu", 13, "", 42627, "4b384bf9f66f35f1"),
    ("li", 10, "", 26886, "905ab9fe6437332e"),
    ("ix", 4, "LR", 48196, "838941deb07fdbb9"),
    ("po", 18, "", 6402, "4df72e5a740c0744"),
    ("mo", 16, "", 17982, "bcdea035f1c06576"),
    ("an", 14, "", 42444, "dfff88431ebc21eb"),
    ("fa", 9, "", 19053, "99f60fef5e74b79f"),
    ("in", 23, "", 4931, "906a544b003cf010"),
    ("qo", 5, "", 51120, "9bf059ae1951ac01"),
    ("un", 9, "", 51248, "daaa7a1ac58ccb60"),
    ("ge", 7, "", 52196, "4ed74fc4e24f68ed"),
    ("mi", 9, "", 6476, "ba02c457b025042f"),
    ("xm", 3, "LD", 50674, "4779610500705ab8"),
    ("au", 5, "LR", 27792, "83a1ecd5b7fd70b6"),
    ("ps", 4, "LR", 60931, "9d78309505afd4b2"),
    ("tr", 7, "LR", 51427, "68f9fa47011d7cdf"),
    ("tr", 6, "LR", 14964, "27077ec18ba2d946"),
    ("im", 7, "LR", 54787, "3078a9426b111396"),
)
# The makers of controllers, looked for in the exported C, which names a chip by its family alone.
CHIP_ROWS = (
    ("ti", 2, "LR", 30705, "8247e72c9710c1cf"),
    ("ep", 3, "R", 39373, "22082b84b89181b6"),
    ("fu", 4, "", 34729, "20b4417f736ca1eb"),
    ("mi", 9, "", 45124, "7828d10169271b86"),
    ("re", 7, "", 58081, "70e9b749c22d5497"),
    ("nx", 3, "", 48634, "c750f956bb588a57"),
)
# The prefixes real power parts are numbered by, in capitals, each followed by two digits or more.
# One is a shape: letters, digits, a letter, then the digits (the digits written as #).
PREFIXES = frozenset(
    {
        "66a879c4efff2b7d",
        "fcdf1db7416d654b",
        "d270a4b809b2c6e8",
        "696e723022734a40",
        "45170ff42239a3d4",
        "dff6b332447d51d8",
        "56f2673e4b84d279",
        "5ad5a39f02af6bf1",
        "b6c27ba5e08a204f",
        "7eb340c2b28b193e",
        "9dd207a98a2cc04f",
        "d1b43766b48cdc9d",
        "e5b0b15efbe87937",
        "c6dcaf0f09b6b367",
        "df7571f0f48b3763",
        "2f05bc063b1f2435",
        "1ae4c09e8cc35b37",
        "b996f40057280510",
        "07032b1cf6be6283",
        "013367023244c22b",
        "171cbcfec9679c5d",
        "25636c7cf7ab315b",
        "8a89c9f3f282f6fc",
    }
)
PREFIX_LENGTHS = (3, 4)
# A maker known by its initials, looked for as written, standing alone.
INITIALS_PRINT = "171cbcfec9679c5d"

_WORD = re.compile(r"\w")
_DIGIT_NEXT = re.compile(r"\s?\d")
_NUMBERED = re.compile(r"(?<!\w)[A-Za-z][A-Za-z0-9]*\d{2}")
_SHAPED = re.compile(r"(?<!\w)([A-Za-z]+)\d+([A-Za-z])\d{2}")
_CAPITALS = re.compile(r"(?<!\w)[A-Z]{3}(?!\w)")


class Found(NamedTuple):
    """A name found in a text, read as a regular expression's match is."""

    text: str

    def group(self, _: int = 0) -> str:
        return self.text


def _stands(text: str, at: int, end: int, how: str) -> bool:
    if "L" in how and at > 0 and _WORD.match(text[at - 1]):
        return False
    if "R" in how and end < len(text) and _WORD.match(text[end]):
        return False
    return "D" not in how or bool(_DIGIT_NEXT.match(text, end))


class Names:
    """Names looked for by fingerprint, with a regular expression's `search`."""

    def __init__(self, rows: tuple[tuple[str, int, str, int, str], ...], parts: bool) -> None:
        self.rows: dict[str, list[tuple[int, str, int, str]]] = {}
        for start, length, how, quick, mark in rows:
            self.rows.setdefault(start, []).append((length, how, quick, mark))
        self.starts = re.compile("|".join(f"(?={re.escape(s)})" for s in self.rows))
        self.parts = parts

    def search(self, text: str) -> Found | None:
        low = text.lower()
        for m in self.starts.finditer(low):
            at = m.start()
            for length, how, quick, mark in self.rows[low[at : at + 2]]:
                piece = low[at : at + length].encode()
                if zlib.crc32(piece) & 0xFFFF == quick and _print(piece) == mark and _stands(low, at, at + length, how):
                    return Found(text[at : at + length])
        return _part(text) if self.parts else None


def _part(text: str) -> Found | None:
    for m in _NUMBERED.finditer(text):
        token = m.group(0).upper()
        for k in PREFIX_LENGTHS:
            if len(token) >= k + 2 and token[k : k + 2].isdigit() and _print(token[:k].encode()) in PREFIXES:
                return Found(m.group(0))
    for m in _SHAPED.finditer(text):
        if _print(f"{m.group(1).upper()}#{m.group(2).upper()}".encode()) in PREFIXES:
            return Found(m.group(0))
    return None


class Initials:
    """The maker known by its initials, as written and standing alone."""

    @staticmethod
    def search(text: str) -> Found | None:
        for m in _CAPITALS.finditer(text):
            if _print(m.group(0).encode()) == INITIALS_PRINT:
                return Found(m.group(0))
        return None


NAMED = Names(NAMED_ROWS, parts=True)
INITIALS = Initials()
# The exported C's own check: the makers above and the makers of controllers.
IN_EXPORT = Names(NAMED_ROWS + CHIP_ROWS, parts=False)
