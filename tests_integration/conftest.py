"""Home Assistant tests: a real HA instance in memory, the controller faked.

Run separately from ``tests/`` (which stubs the package without HA), in its
own virtual environment with ``requirements-test-ha.txt``::

    .venv-ha/Scripts/python.exe -m pytest -c tests_integration/pytest.ini

HTTP goes through ``aioclient_mock`` against the real API client, so the URLs
and payloads the integration sends are checked, not a mock of the client.
"""

from __future__ import annotations

from collections.abc import Generator
import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    MockModule,
    mock_integration,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.bosch_shc_schedule.const import (
    BOSCH_SHC_DOMAIN,
    CONF_BOSCH_SHC_ENTRY_ID,
    DOMAIN,
)

FIXTURES = Path(__file__).parents[1] / "tests" / "fixtures"

HOST = "192.0.2.10"
CONTROLLER_ID = "00-00-5e-00-53-01"
BASE = f"https://{HOST}:8444/smarthome"

WORKDAY_ID = "0b1d2e3f-4a5b-4c6d-8e7f-901a2b3c4d5e"
VACATION_ID = "5e6f7a8b-9c0d-4e1f-a2b3-c4d5e6f7a8b9"

NOT_FOUND_BODY = {
    "@type": "JsonRestExceptionResponseEntity",
    "errorCode": "ENTITY_NOT_FOUND",
    "statusCode": 404,
}


def load_fixture(name: str) -> Any:
    """Return a JSON fixture of the HA-free tests (made-up data)."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def schedules_url(room_id: str, base: str = BASE) -> str:
    return f"{base}/climate/schedule/roomClimateControl_{room_id}/HEATING"


def climate_url(room_id: str, base: str = BASE) -> str:
    return f"{base}/devices/roomClimateControl_{room_id}/services/RoomClimateControl"


def activate_url(room_id: str, schedule_id: str) -> str:
    return (
        f"{BASE}/climate/schedule/roomClimateControl_{room_id}/{schedule_id}/activate"
    )


def mock_controller(aioclient_mock: AiohttpClientMocker, base: str = BASE) -> None:
    """Fake a controller with three rooms.

    hz_1 has plans and climate state, hz_2 plans but no climate service
    (HTTP 404), hz_3 no plans.
    """
    aioclient_mock.get(f"{base}/public/information", json={"macAddress": CONTROLLER_ID})
    aioclient_mock.get(f"{base}/rooms", json=load_fixture("rooms.json"))
    aioclient_mock.get(
        schedules_url("hz_1", base), json=load_fixture("schedules_hz_1.json")
    )
    aioclient_mock.get(
        climate_url("hz_1", base), json=load_fixture("climate_hz_1.json")
    )
    aioclient_mock.get(
        schedules_url("hz_2", base), json=load_fixture("schedules_hz_1.json")
    )
    aioclient_mock.get(climate_url("hz_2", base), status=404, json=NOT_FOUND_BODY)
    aioclient_mock.get(
        schedules_url("hz_3", base), json=load_fixture("schedules_hz_3.json")
    )


def requests_to(aioclient_mock: AiohttpClientMocker, url: str) -> int:
    """How often ``url`` was requested."""
    return sum(1 for call in aioclient_mock.mock_calls if str(call[1]) == url)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let HA load integrations from ``custom_components/``."""
    return


@pytest.fixture(autouse=True)
def no_certificate_files() -> Generator[None]:
    """Skip reading certificate files; the fake session ignores TLS."""
    with patch(
        "custom_components.bosch_shc_schedule.connection.build_ssl_context",
        return_value=False,
    ):
        yield


@pytest.fixture
def bosch_shc_entry(hass: HomeAssistant) -> MockConfigEntry:
    """The bosch_shc entry whose connection is borrowed.

    bosch_shc itself is replaced by an empty integration: removing its entry
    would otherwise import the real one and its library.
    """
    mock_integration(hass, MockModule(BOSCH_SHC_DOMAIN))
    entry = MockConfigEntry(
        domain=BOSCH_SHC_DOMAIN,
        title="shc-test",
        unique_id=CONTROLLER_ID,
        data={
            "host": HOST,
            "ssl_certificate": "/config/bosch_shc/cert.pem",
            "ssl_key": "/config/bosch_shc/key.pem",
            "token": "made-up",
        },
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
def config_entry(
    hass: HomeAssistant, bosch_shc_entry: MockConfigEntry
) -> MockConfigEntry:
    """Our entry, following ``bosch_shc_entry``."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="shc-test",
        unique_id=CONTROLLER_ID,
        data={CONF_BOSCH_SHC_ENTRY_ID: bosch_shc_entry.entry_id},
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
async def loaded_entry(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> MockConfigEntry:
    """Our entry, set up against the fake controller."""
    mock_controller(aioclient_mock)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry
