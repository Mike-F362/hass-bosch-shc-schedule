"""Shared test setup: import the integration modules without Home Assistant.

The package ``custom_components.bosch_shc_schedule`` is registered as a bare
module object, so ``__init__.py`` (which imports Home Assistant) never runs,
while relative imports between ``models``, ``api`` and ``const`` still work.
"""

from __future__ import annotations

from pathlib import Path
import sys
import types

# Re-exported for test modules written against the first layout.
from tests.common import load_fixture

__all__ = ["load_fixture"]

ROOT = Path(__file__).parents[1]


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
