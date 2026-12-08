"""Helpers shared by the test modules (importable, unlike conftest.py)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> Any:
    """Return a JSON fixture as Python data (a fresh copy every call)."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))
