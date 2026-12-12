"""The engine's timed actions run apart from the suite: see test_budgets.py."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))


def pytest_addoption(parser) -> None:
    parser.addoption("--perf-record", action="store_true", help="record this machine's baseline")
