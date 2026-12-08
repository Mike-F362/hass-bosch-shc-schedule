"""Shared test setup: import the integration modules without Home Assistant.

The package ``custom_components.bosch_shc_schedule`` is registered as a bare
module object, so ``__init__.py`` (which imports Home Assistant) never runs,
while relative imports between ``models``, ``api`` and ``const`` still work.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import types
from typing import Any

import pytest

ROOT = Path(__file__).parents[1]
FIXTURES = Path(__file__).parent / "fixtures"


def _register_package(name: str, path: Path) -> None:
    if name not in sys.modules:
        module = types.ModuleType(name)
        module.__path__ = [str(path)]
        sys.modules[name] = module


_register_package("custom_components", ROOT / "custom_components")
_register_package(
    "custom_components.bosch_shc_schedule",
    ROOT / "custom_components" / "bosch_shc_schedule",
)


def load_fixture(name: str) -> Any:
    """Return a JSON fixture as Python data (a fresh copy every call)."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def schedules_hz_1() -> dict[str, Any]:
    return load_fixture("schedules_hz_1.json")
