"""Async client for the heating schedules of the Bosch Smart Home Controller.

No Home Assistant imports: the session is injected, so Home Assistant passes
its own and the tests pass a fake one. Endpoints and payloads were verified
against a controller on 2026-12-04/08 (API version 3.2).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
import importlib.resources
import json
import logging
from pathlib import Path
import re
import ssl
from typing import Any, Final

import aiohttp

from .const import API_VERSION, DEFAULT_PORT, REQUEST_TIMEOUT_SECONDS
from .models import (
    ClimateState,
    Profiles,
    Room,
    RoomSchedules,
    Schedule,
    ScheduleDataError,
    TemperatureLevel,
)

_LOGGER = logging.getLogger(__name__)

# ASCII only: \d would also accept e.g. Arabic-Indic digits in a URL path.
_ROOM_ID_PATTERN: Final = re.compile(r"hz_[0-9]+")
_SCHEDULE_ID_PATTERN: Final = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE
)
_HOST_PATTERN: Final = re.compile(r"[A-Za-z0-9.\-]+|\[[0-9A-Fa-f:.]+\]")
_BODY_EXCERPT_LENGTH: Final = 200

# Bosch's public root CA of the controllers, as shipped with boschshcpy 0.6.15
# (tls_ca_chain.pem, BSD-3-Clause), valid until 2035-08-14.
BUNDLED_CA_CHAIN: Final = Path(__file__).with_name("bosch_ca_chain.pem")


class BoschShcError(Exception):
    """Base class for errors raised by the client."""


class BoschShcConnectionError(BoschShcError):
    """The controller could not be reached (network, TLS, timeout)."""


class BoschShcResponseError(BoschShcError):
    """The controller answered with an HTTP error status."""

    def __init__(self, status: int, body: str, method: str, path: str) -> None:
        self.status = status
        self.body = body[:_BODY_EXCERPT_LENGTH]
        self.error_code = _error_code(body)
        detail = self.error_code or self.body or "no body"
        super().__init__(f"{method} {path} failed with HTTP {status}: {detail}")


class BoschShcInvalidResponseError(BoschShcError):
    """The controller answered with data the client cannot interpret."""


class BoschShcInvalidIdError(BoschShcError, ValueError):
    """A room or schedule id has an unexpected format."""


class BoschShcScheduleRoomMismatchError(BoschShcInvalidIdError):
    """A schedule is to be written to a room it was not read from."""


def _error_code(body: str) -> str | None:
    """Return ``errorCode`` of a ``JsonRestExceptionResponseEntity``, if any."""
    try:
        data = json.loads(body)
    except ValueError:
        return None
    code = data.get("errorCode") if isinstance(data, dict) else None
    return code if isinstance(code, str) else None


def validate_room_id(room_id: str) -> str:
    """Return ``room_id`` if it looks like ``hz_<n>``, else raise."""
    if not isinstance(room_id, str) or not _ROOM_ID_PATTERN.fullmatch(room_id):
        raise BoschShcInvalidIdError(f"Invalid room id: {room_id!r}")
    return room_id


def validate_schedule_id(schedule_id: str) -> str:
    """Return ``schedule_id`` if it is a UUID, else raise."""
    if not isinstance(schedule_id, str) or not _SCHEDULE_ID_PATTERN.fullmatch(
        schedule_id
    ):
        raise BoschShcInvalidIdError(f"Invalid schedule id: {schedule_id!r}")
    return schedule_id


def validate_host(host: str) -> str:
    """Return the host (name, IPv4 or bracketed IPv6) or raise ValueError.

    A bare IPv6 address is put into brackets.
    """
    if isinstance(host, str) and ":" in host and not host.startswith("["):
        host = f"[{host}]"
    if not isinstance(host, str) or not _HOST_PATTERN.fullmatch(host):
        raise ValueError(f"Invalid host: {host!r}")
    return host


class BoschCaChainError(OSError):
    """Bosch's CA chain is missing or unreadable; the controller can't be verified."""


class ClientKeyPasswordError(OSError):
    """The client key is protected by a password, which is not supported."""


def _refuse_key_password() -> str:
    """Password callback for ``load_cert_chain``: refuse instead of asking.

    Without a callback OpenSSL asks for the pass phrase on the terminal Home
    Assistant was started from and blocks the executor thread (seen with a
    key protected by a pass phrase).
    """
    raise ClientKeyPasswordError(
        "The private key is protected by a password; use a key without one"
    )


def load_bosch_ca_chain() -> str:
    """Return Bosch's CA chain: the one of ``boschshcpy``, else the bundled one.

    ``boschshcpy`` is only there if the ``bosch_shc`` integration is set up,
    so the same public chain ships with this integration. Raises
    BoschCaChainError if neither can be read.

    Blocking (file access): call it in an executor from Home Assistant.
    """
    try:
        resource = importlib.resources.files("boschshcpy") / "tls_ca_chain.pem"
        return resource.read_text(encoding="ascii")
    except (ModuleNotFoundError, OSError):
        pass
    try:
        return BUNDLED_CA_CHAIN.read_text(encoding="ascii")
    except (OSError, ValueError) as err:
        raise BoschCaChainError(f"Bosch's CA chain cannot be read: {err}") from err


def build_ssl_context(
    cert_file: str, key_file: str, *, ca_chain: str | None = None
) -> ssl.SSLContext:
    """Build the TLS context with the client certificate.

    Blocking (reads files): call it in an executor from Home Assistant, e.g.
    ``await hass.async_add_executor_job(build_ssl_context, cert, key)``.

    The controller's certificate is always verified against Bosch's CA
    chain (see ``load_bosch_ca_chain`` unless ``ca_chain`` is given), without
    a hostname check - the certificate does not name the controller's
    address. This mirrors ``boschshcpy``. Without a usable chain the context
    is not built (BoschCaChainError), nor with a client key protected by a
    password (ClientKeyPasswordError); like a missing client certificate,
    both are an OSError.
    """
    if ca_chain is None:
        ca_chain = load_bosch_ca_chain()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_REQUIRED
    try:
        context.load_verify_locations(cadata=ca_chain)
    except (ssl.SSLError, ValueError) as err:
        raise BoschCaChainError(f"Bosch's CA chain is not usable: {err}") from err
    context.load_cert_chain(cert_file, key_file, password=_refuse_key_password)
    return context


def _climate_device_id(room_id: str) -> str:
    return f"roomClimateControl_{validate_room_id(room_id)}"


def _require_room(schedule: Schedule, room_id: str) -> None:
    """Refuse to write a schedule into a room it was not read from.

    The PUT body carries the schedule id, but the controller is addressed by
    room; what it does with a foreign id is untested and must not be tried.
    """
    if schedule.room_id != room_id:
        origin = schedule.room_id or "an unknown room"
        raise BoschShcScheduleRoomMismatchError(
            f"Schedule {schedule.id} was read from {origin}, not from {room_id}"
        )


class BoschShcScheduleClient:
    """Reads and writes heating schedules over the controller's local API."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        *,
        ssl_context: ssl.SSLContext | bool,
        port: int = DEFAULT_PORT,
        timeout: float = REQUEST_TIMEOUT_SECONDS,
    ) -> None:
        """Create the client.

        ``ssl_context`` is keyword-only so that switching TLS verification off
        (``ssl_context=False``) is always spelled out at the call site.
        """
        self._session = session
        self._host = validate_host(host)
        self._port = port
        self._ssl = ssl_context
        self._timeout = aiohttp.ClientTimeout(total=timeout)

    @property
    def host(self) -> str:
        """Host of the controller."""
        return self._host

    @host.setter
    def host(self, host: str) -> None:
        """Change the host, e.g. when the bosch_shc entry follows a new IP."""
        self._host = validate_host(host)

    @property
    def base_url(self) -> str:
        """Base URL of the API."""
        return f"https://{self._host}:{self._port}/smarthome"

    async def get_rooms(self) -> list[Room]:
        """Return all rooms (``GET /rooms``).

        Like every request method, raises BoschShcConnectionError,
        BoschShcResponseError or BoschShcInvalidResponseError.
        """
        data = await self._request("GET", "/rooms")
        if not isinstance(data, list):
            raise BoschShcInvalidResponseError("GET /rooms did not return a list")
        return [self._parse(Room.from_api, item) for item in data]

    async def get_controller_id(self) -> str:
        """Return the controller's MAC address, e.g. ``64-da-a0-00-00-00``.

        ``bosch_shc`` uses the same value as unique id of its config entry,
        so both integrations identify one controller the same way.
        """
        data = await self._request("GET", "/public/information")
        mac = data.get("macAddress") if isinstance(data, Mapping) else None
        if not isinstance(mac, str) or not mac:
            raise BoschShcInvalidResponseError(
                "GET /public/information did not return a macAddress"
            )
        return mac

    async def get_room_schedules(self, room_id: str) -> RoomSchedules:
        """Return the heating schedules of a room.

        Raises BoschShcInvalidIdError for a room id other than ``hz_<n>``.
        Unknown rooms answer with an empty schedule list, not HTTP 404.
        """
        path = f"/climate/schedule/{_climate_device_id(room_id)}/HEATING"
        data = await self._request("GET", path)
        return self._parse(RoomSchedules.from_api, room_id, data)

    async def get_climate_state(self, room_id: str) -> ClimateState:
        """Return the ``RoomClimateControl`` state of a room.

        Rooms without heating (e.g. no thermostat) answer HTTP 404
        ``ENTITY_NOT_FOUND``, raised as BoschShcResponseError.
        """
        path = f"/devices/{_climate_device_id(room_id)}/services/RoomClimateControl"
        data = await self._request("GET", path)
        return self._parse(ClimateState.from_api, data)

    async def get_temperature_level(self, room_id: str) -> TemperatureLevel:
        """Return the measured temperature of a room (``TemperatureLevel``).

        Like ``get_climate_state``, rooms without heating answer HTTP 404
        ``ENTITY_NOT_FOUND`` (seen 2026-12-11), raised as BoschShcResponseError.
        """
        path = f"/devices/{_climate_device_id(room_id)}/services/TemperatureLevel"
        data = await self._request("GET", path)
        return self._parse(TemperatureLevel.from_api, data)

    async def update_schedule(
        self, room_id: str, schedule: Schedule, profiles: Profiles | None = None
    ) -> RoomSchedules | None:
        """Write a schedule; return the room's schedules if the answer has them.

        None if the controller answers without them. The room is not read
        again here: once this returns, the schedule is written, and a read
        failing afterwards must not look like a failed write.

        The body is the schedule as read, with only ``profiles`` replaced.
        Nothing is sent if the ids are malformed (BoschShcInvalidIdError),
        the schedule was not read from this room - get it from
        ``get_room_schedules(room_id)`` (BoschShcScheduleRoomMismatchError) -,
        the schedule is a SYSTEM schedule (ScheduleReadOnlyError) or the
        profiles break a controller rule (ScheduleValidationError).
        """
        validate_schedule_id(schedule.id)
        path = f"/climate/schedule/{_climate_device_id(room_id)}"
        _require_room(schedule, room_id)
        payload = schedule.to_api_payload(profiles)
        data = await self._request("PUT", path, payload)
        if not isinstance(data, Mapping) or "scheduleData" not in data:
            return None
        try:
            return self._parse(RoomSchedules.from_api, room_id, data)
        except BoschShcInvalidResponseError as err:
            # The controller accepted the write; its answer is only a shortcut.
            _LOGGER.debug("Answer to the write of %s not usable: %s", schedule.id, err)
            return None

    async def activate_schedule(self, room_id: str, schedule_id: str) -> None:
        """Make a schedule the active one (controller answers 202, no body)."""
        path = (
            f"/climate/schedule/{_climate_device_id(room_id)}/"
            f"{validate_schedule_id(schedule_id)}/activate"
        )
        await self._request("PUT", path)

    @staticmethod
    def _parse[**P, T](parser: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T:
        """Run a model parser; malformed controller data becomes a client error."""
        try:
            return parser(*args, **kwargs)
        except ScheduleDataError as err:
            raise BoschShcInvalidResponseError(str(err)) from err

    async def _request(self, method: str, path: str, payload: Any = None) -> Any:
        """Send a request; return the decoded JSON body or None if empty."""
        headers = {"api-version": API_VERSION, "Accept": "application/json"}
        # Without a body aiohttp would send "Content-Type: application/
        # octet-stream", which the controller rejects with HTTP 415 (activate).
        skip_auto_headers = ("Content-Type",) if payload is None else ()
        try:
            async with self._session.request(
                method,
                f"{self.base_url}{path}",
                headers=headers,
                skip_auto_headers=skip_auto_headers,
                json=payload,
                ssl=self._ssl,
                timeout=self._timeout,
            ) as response:
                body = await response.text()
                status = response.status
        except (aiohttp.ClientError, TimeoutError, OSError) as err:
            raise BoschShcConnectionError(
                f"{method} {path}: controller at {self._host} not reachable: "
                f"{err or type(err).__name__}"
            ) from err
        if status >= 400:
            raise BoschShcResponseError(status, body, method, path)
        if not body.strip():
            return None
        try:
            return json.loads(body)
        except ValueError as err:
            raise BoschShcInvalidResponseError(
                f"{method} {path}: response is not JSON: "
                f"{body[:_BODY_EXCERPT_LENGTH]!r}"
            ) from err
