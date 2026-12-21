"""Home Assistant tests: a real HA instance in memory, the controller faked.

Run separately from ``tests/`` (which stubs the package without HA), in its
own virtual environment with ``requirements-test-ha.txt``::

    .venv-ha/Scripts/python.exe -m pytest -c tests_integration/pytest.ini

HTTP goes through ``aioclient_mock`` against the real API client, so the URLs
and payloads the integration sends are checked, not a mock of the client.
"""

from __future__ import annotations

import asyncio
from collections.abc import Generator, Mapping
import copy
from datetime import timedelta
import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    MockModule,
    async_fire_time_changed,
    mock_integration,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)
from yarl import URL

from custom_components.bosch_shc_schedule.const import (
    BOSCH_SHC_DOMAIN,
    CONF_BOSCH_SHC_ENTRY_ID,
    DEFAULT_SCAN_INTERVAL,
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


def temperature_url(room_id: str, base: str = BASE) -> str:
    return f"{base}/devices/roomClimateControl_{room_id}/services/TemperatureLevel"


def update_url(room_id: str) -> str:
    return f"{BASE}/climate/schedule/roomClimateControl_{room_id}"


def activate_url(room_id: str, schedule_id: str) -> str:
    return (
        f"{BASE}/climate/schedule/roomClimateControl_{room_id}/{schedule_id}/activate"
    )


def mock_controller(
    aioclient_mock: AiohttpClientMocker,
    base: str = BASE,
    *,
    rooms: list[dict[str, Any]] | None = None,
    schedules: Mapping[str, str] | None = None,
) -> None:
    """Fake a controller with three rooms.

    hz_1 has plans, climate state and a measured temperature, hz_2 plans but
    no climate services (HTTP 404), hz_3 no plans. ``rooms`` replaces the room
    list, ``schedules`` names another schedule fixture for a room.
    """
    fixtures = {
        "hz_1": "schedules_hz_1.json",
        "hz_2": "schedules_hz_1.json",
        "hz_3": "schedules_hz_3.json",
        **(schedules or {}),
    }
    aioclient_mock.get(f"{base}/public/information", json={"macAddress": CONTROLLER_ID})
    aioclient_mock.get(
        f"{base}/rooms", json=load_fixture("rooms.json") if rooms is None else rooms
    )
    for room_id, fixture in fixtures.items():
        aioclient_mock.get(schedules_url(room_id, base), json=load_fixture(fixture))
    aioclient_mock.get(
        climate_url("hz_1", base), json=load_fixture("climate_hz_1.json")
    )
    aioclient_mock.get(
        temperature_url("hz_1", base), json=load_fixture("temperature_hz_1.json")
    )
    aioclient_mock.get(climate_url("hz_2", base), status=404, json=NOT_FOUND_BODY)
    aioclient_mock.get(temperature_url("hz_2", base), status=404, json=NOT_FOUND_BODY)


async def next_update(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    interval: timedelta = DEFAULT_SCAN_INTERVAL,
) -> None:
    """Let ``interval`` pass, so the coordinator polls the controller again."""
    freezer.tick(interval + timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


class FakeRoom:
    """A room whose schedules change when written, like the controller's.

    ``PUT`` replaces the schedule with the body's id and answers with the
    whole room; ``activate`` sets the active schedule. ``puts`` holds the
    bodies sent; with ``put_status`` >= 400 a ``PUT`` fails and changes nothing.
    Reading the schedules can be made to fail, also from the next write on.
    """

    def __init__(
        self, aioclient_mock: AiohttpClientMocker, room_id: str = "hz_1"
    ) -> None:
        self.room_id = room_id
        self.state: dict[str, Any] = load_fixture("schedules_hz_1.json")
        self.puts: list[dict[str, Any]] = []
        self.put_status = 200
        # A number: so many more PUTs are taken, every later one fails (HTTP 503).
        self.puts_until_failure: int | None = None
        # False: a PUT is answered without a body.
        self.put_answers_with_room = True
        # HTTP status or exception every GET of the schedules ends with.
        self.read_failure: int | Exception | None = None
        # Becomes read_failure with the next write the room accepts.
        self.read_failure_after_write: int | Exception | None = None
        self._read_reached: asyncio.Event | None = None
        self._read_released: asyncio.Event | None = None
        aioclient_mock.get(schedules_url(room_id), side_effect=self._get)
        aioclient_mock.put(update_url(room_id), side_effect=self._put)
        for schedule in self.state["scheduleData"]:
            aioclient_mock.put(
                activate_url(room_id, schedule["id"]), side_effect=self._activate
            )

    def schedule(self, schedule_id: str) -> dict[str, Any]:
        """The schedule as the fake controller holds it now."""
        return next(s for s in self.state["scheduleData"] if s["id"] == schedule_id)

    def hold_reads(self) -> tuple[asyncio.Event, asyncio.Event]:
        """Stop the next read of the schedules until it is released.

        Returns (reached, release): ``reached`` is set once a read waits,
        setting ``release`` lets it and every later read through.
        """
        self._read_reached, self._read_released = asyncio.Event(), asyncio.Event()
        return self._read_reached, self._read_released

    async def _get(self, method: str, url: URL, data: Any) -> AiohttpClientMockResponse:
        if self._read_reached is not None and self._read_released is not None:
            self._read_reached.set()
            await self._read_released.wait()
        failure = self.read_failure
        if isinstance(failure, Exception):
            raise failure
        if failure is not None:
            return AiohttpClientMockResponse(method, url, status=failure, text="boom")
        return AiohttpClientMockResponse(method, url, json=self.state)

    async def _put(self, method: str, url: URL, data: Any) -> AiohttpClientMockResponse:
        self.puts.append(copy.deepcopy(data))
        if self.puts_until_failure is not None:
            if self.puts_until_failure == 0:
                return AiohttpClientMockResponse(method, url, status=503)
            self.puts_until_failure -= 1
        if self.put_status >= 400:
            return AiohttpClientMockResponse(method, url, status=self.put_status)
        self.state["scheduleData"] = [
            copy.deepcopy(data) if s["id"] == data["id"] else s
            for s in self.state["scheduleData"]
        ]
        self._written()
        if not self.put_answers_with_room:
            return AiohttpClientMockResponse(method, url, status=204)
        return AiohttpClientMockResponse(method, url, json=self.state)

    async def _activate(
        self, method: str, url: URL, data: Any
    ) -> AiohttpClientMockResponse:
        self.state["activeScheduleId"] = url.parts[-2]
        self._written()
        return AiohttpClientMockResponse(method, url, status=202)

    def _written(self) -> None:
        if self.read_failure_after_write is not None:
            self.read_failure = self.read_failure_after_write


def fake_controller(aioclient_mock: AiohttpClientMocker) -> dict[str, FakeRoom]:
    """Replace the static controller by one whose rooms hz_1/hz_2 can be written."""
    aioclient_mock.clear_requests()
    rooms = {room_id: FakeRoom(aioclient_mock, room_id) for room_id in ("hz_1", "hz_2")}
    aioclient_mock.get(f"{BASE}/rooms", json=load_fixture("rooms.json"))
    aioclient_mock.get(climate_url("hz_1"), json=load_fixture("climate_hz_1.json"))
    aioclient_mock.get(
        temperature_url("hz_1"), json=load_fixture("temperature_hz_1.json")
    )
    aioclient_mock.get(climate_url("hz_2"), status=404, json=NOT_FOUND_BODY)
    aioclient_mock.get(temperature_url("hz_2"), status=404, json=NOT_FOUND_BODY)
    aioclient_mock.get(schedules_url("hz_3"), json=load_fixture("schedules_hz_3.json"))
    return rooms


def backup_folder(config_dir: Path, controller_id: str = CONTROLLER_ID) -> Path:
    """Where the backups of a controller are kept."""
    return config_dir / DOMAIN / "backups" / controller_id


def requests_to(aioclient_mock: AiohttpClientMocker, url: str) -> int:
    """How often ``url`` was requested."""
    return sum(1 for call in aioclient_mock.mock_calls if str(call[1]) == url)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let HA load integrations from ``custom_components/``."""
    return


@pytest.fixture(autouse=True)
def config_dir(hass: HomeAssistant, tmp_path: Path) -> Path:
    """A fresh configuration folder per test: backups are written there."""
    hass.config.config_dir = str(tmp_path)
    return tmp_path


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
