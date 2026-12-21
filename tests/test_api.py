"""Tests for the API client against a fake aiohttp session."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
import re
import select
import shutil
import signal
import ssl
import subprocess  # nosec B404 - only runs openssl for a test cert
import sys
import time

import aiohttp
from aiohttp import web
import pytest

from custom_components.bosch_shc_schedule import api
from custom_components.bosch_shc_schedule.api import (
    BoschShcConnectionError,
    BoschShcInvalidIdError,
    BoschShcInvalidResponseError,
    BoschShcResponseError,
    BoschShcScheduleClient,
    BoschShcScheduleRoomMismatchError,
    build_ssl_context,
    validate_host,
)
from custom_components.bosch_shc_schedule.models import (
    DAYS,
    Schedule,
    ScheduleReadOnlyError,
    ScheduleValidationError,
    SwitchPoint,
)
from tests.common import load_fixture
from tests.fake_session import FakeSession

ROOT = Path(__file__).parents[1]
BASE = "https://192.0.2.10:8444/smarthome"
WORK = "0b1d2e3f-4a5b-4c6d-8e7f-901a2b3c4d5e"
SYS = "11111111-2222-4333-8444-555555555555"
NOT_FOUND = '{"@type":"JsonRestExceptionResponseEntity","errorCode":"ENTITY_NOT_FOUND","statusCode":404}'  # noqa: E501


def _client(session: FakeSession, host: str = "192.0.2.10") -> BoschShcScheduleClient:
    return BoschShcScheduleClient(session, host, ssl_context=False)  # type: ignore[arg-type]


def _run(coro):
    return asyncio.run(coro)


def _schedule(schedule_id: str = WORK) -> Schedule:
    data = load_fixture("schedules_hz_1.json")
    return next(
        Schedule.from_api(s, room_id="hz_1")
        for s in data["scheduleData"]
        if s["id"] == schedule_id
    )


# --- reading ----------------------------------------------------------------


def test_get_rooms():
    session = FakeSession()
    session.queue(body=load_fixture("rooms.json"))
    rooms = _run(_client(session).get_rooms())
    assert [r.name for r in rooms] == ["Living Room", "Attic", "Pantry"]
    call = session.calls[0]
    assert (call.method, call.url) == ("GET", f"{BASE}/rooms")
    assert call.headers["api-version"] == "3.2"
    assert call.json is None
    assert call.ssl is False


def test_get_rooms_not_a_list():
    session = FakeSession()
    session.queue(body={"rooms": []})
    with pytest.raises(BoschShcInvalidResponseError):
        _run(_client(session).get_rooms())


def test_get_room_schedules():
    session = FakeSession()
    session.queue(body=load_fixture("schedules_hz_1.json"))
    room = _run(_client(session).get_room_schedules("hz_1"))
    assert room.active_schedule_id == WORK
    assert len(room.schedules) == 4
    assert session.calls[0].url == (
        f"{BASE}/climate/schedule/roomClimateControl_hz_1/HEATING"
    )


def test_get_room_schedules_empty_room():
    session = FakeSession()
    session.queue(body=load_fixture("schedules_hz_3.json"))
    room = _run(_client(session).get_room_schedules("hz_3"))
    assert room.schedules == ()
    assert room.active_schedule_id is None


def test_get_room_schedules_malformed_data():
    session = FakeSession()
    session.queue(body={"scheduleData": [{"profiles": []}]})
    with pytest.raises(BoschShcInvalidResponseError, match="without id"):
        _run(_client(session).get_room_schedules("hz_1"))


def test_get_climate_state():
    session = FakeSession()
    session.queue(body=load_fixture("climate_hz_1.json"))
    state = _run(_client(session).get_climate_state("hz_1"))
    assert state.setpoint_temperature == 21.5
    assert state.next_change.temperature == 18.0
    assert session.calls[0].url == (
        f"{BASE}/devices/roomClimateControl_hz_1/services/RoomClimateControl"
    )


def test_get_climate_state_room_without_heating():
    """Rooms without a thermostat answer 404 (seen 2026-12-08)."""
    session = FakeSession()
    session.queue(status=404, body=NOT_FOUND)
    with pytest.raises(BoschShcResponseError) as info:
        _run(_client(session).get_climate_state("hz_3"))
    assert info.value.status == 404
    assert info.value.error_code == "ENTITY_NOT_FOUND"
    assert "ENTITY_NOT_FOUND" in str(info.value)


def test_get_temperature_level():
    session = FakeSession()
    session.queue(body=load_fixture("temperature_hz_1.json"))
    level = _run(_client(session).get_temperature_level("hz_1"))
    assert level.temperature == 20.7
    assert session.calls[0].url == (
        f"{BASE}/devices/roomClimateControl_hz_1/services/TemperatureLevel"
    )


def test_get_temperature_level_room_without_heating():
    """Rooms without a thermostat answer 404 here as well (seen 2026-12-11)."""
    session = FakeSession()
    session.queue(status=404, body=NOT_FOUND)
    with pytest.raises(BoschShcResponseError) as info:
        _run(_client(session).get_temperature_level("hz_3"))
    assert info.value.error_code == "ENTITY_NOT_FOUND"


# --- writing ----------------------------------------------------------------


def _new_week() -> dict[str, tuple[SwitchPoint, ...]]:
    return dict.fromkeys(DAYS, (SwitchPoint(0, 17.0), SwitchPoint(390, 21.0)))


def test_update_schedule_sends_one_object_and_parses_answer():
    session = FakeSession()
    answer = load_fixture("schedules_hz_1.json")
    session.queue(body=answer)
    schedule = _schedule()
    room = _run(_client(session).update_schedule("hz_1", schedule, _new_week()))
    assert len(session.calls) == 1
    call = session.calls[0]
    assert (call.method, call.url) == (
        "PUT",
        f"{BASE}/climate/schedule/roomClimateControl_hz_1",
    )
    assert call.json == schedule.to_api_payload(_new_week())
    assert call.json["id"] == WORK
    assert room.active_schedule_id == WORK


def test_update_schedule_unchanged_sends_original():
    session = FakeSession()
    session.queue(body=load_fixture("schedules_hz_1.json"))
    schedule = _schedule()
    _run(_client(session).update_schedule("hz_1", schedule))
    assert session.calls[0].json == schedule.raw


@pytest.mark.parametrize("body", ["", {}, []], ids=["empty", "object", "list"])
def test_update_schedule_without_the_room_in_the_answer_reads_nothing(body):
    """A read failing right after the PUT would report a written schedule as failed."""
    session = FakeSession()
    session.queue(status=200, body=body)
    room = _run(_client(session).update_schedule("hz_1", _schedule(), _new_week()))
    assert room is None
    assert [c.method for c in session.calls] == ["PUT"]


def test_update_schedule_with_an_unusable_answer_is_still_written():
    session = FakeSession()
    session.queue(body={"scheduleData": [{"profiles": []}]})
    room = _run(_client(session).update_schedule("hz_1", _schedule(), _new_week()))
    assert room is None
    assert [c.method for c in session.calls] == ["PUT"]


def test_update_schedule_refuses_system_schedule():
    session = FakeSession()
    with pytest.raises(ScheduleReadOnlyError):
        _run(_client(session).update_schedule("hz_1", _schedule(SYS), _new_week()))
    assert session.calls == []


def test_update_schedule_validates_before_sending():
    session = FakeSession()
    bad = dict.fromkeys(DAYS, (SwitchPoint(0, 17.0), SwitchPoint(7, 21.0)))
    with pytest.raises(ScheduleValidationError):
        _run(_client(session).update_schedule("hz_1", _schedule(), bad))
    assert session.calls == []


def test_update_schedule_rejects_odd_schedule_id():
    raw = load_fixture("schedules_hz_1.json")["scheduleData"][2]
    raw["id"] = "../../devices"
    session = FakeSession()
    with pytest.raises(BoschShcInvalidIdError):
        _run(
            _client(session).update_schedule(
                "hz_1", Schedule.from_api(raw, room_id="hz_1")
            )
        )
    assert session.calls == []


def test_update_schedule_writes_schedule_read_from_the_room():
    session = FakeSession()
    session.queue(body=load_fixture("schedules_hz_1.json"))
    session.queue(body=load_fixture("schedules_hz_1.json"))
    client = _client(session)
    room = _run(client.get_room_schedules("hz_1"))
    _run(client.update_schedule("hz_1", room.get(WORK), _new_week()))
    assert [c.method for c in session.calls] == ["GET", "PUT"]


@pytest.mark.parametrize(
    ("read_from", "written_to"),
    [("hz_1", "hz_2"), (None, "hz_1")],
    ids=["other-room", "unknown-room"],
)
def test_update_schedule_refuses_schedule_of_another_room(read_from, written_to):
    session = FakeSession()
    raw = load_fixture("schedules_hz_1.json")["scheduleData"][2]
    schedule = Schedule.from_api(raw, room_id=read_from)
    with pytest.raises(BoschShcScheduleRoomMismatchError, match=written_to):
        _run(_client(session).update_schedule(written_to, schedule, _new_week()))
    assert session.calls == []


def test_room_mismatch_is_an_invalid_id_error():
    assert issubclass(BoschShcScheduleRoomMismatchError, BoschShcInvalidIdError)


def test_activate_schedule():
    session = FakeSession()
    session.queue(status=202, body="")
    assert _run(_client(session).activate_schedule("hz_7", WORK)) is None
    call = session.calls[0]
    assert (call.method, call.url) == (
        "PUT",
        f"{BASE}/climate/schedule/roomClimateControl_hz_7/{WORK}/activate",
    )
    assert call.json is None


# --- guards -----------------------------------------------------------------


@pytest.mark.parametrize(
    "room_id",
    [
        "hz_",
        "hz_1/../x",
        "HZ_1",
        "hz_1\n",
        "roomClimateControl_hz_1",
        "",
        None,
        1,
        "hz_\u0661",
        "hz_\uff11",
    ],
    ids=[
        "no-number",
        "path-traversal",
        "upper-case",
        "trailing-newline",
        "device-id",
        "empty",
        "none",
        "int",
        "arabic-indic-digit",
        "full-width-digit",
    ],
)
@pytest.mark.parametrize(
    "call",
    [
        lambda client, room_id: client.get_room_schedules(room_id),
        lambda client, room_id: client.get_climate_state(room_id),
        lambda client, room_id: client.get_temperature_level(room_id),
        lambda client, room_id: client.activate_schedule(room_id, WORK),
    ],
    ids=[
        "get_room_schedules",
        "get_climate_state",
        "get_temperature_level",
        "activate_schedule",
    ],
)
def test_invalid_room_ids_never_reach_the_session(call, room_id):
    session = FakeSession()
    with pytest.raises(BoschShcInvalidIdError):
        _run(call(_client(session), room_id))
    assert session.calls == []


@pytest.mark.parametrize(
    "schedule_id",
    [
        "x",
        f"{WORK}/activate",
        f"{WORK}\n",
        "0b1d2e3f4a5b4c6d8e7f901a2b3c4d5e",
        "",
        None,
    ],
    ids=["short", "path-suffix", "trailing-newline", "no-dashes", "empty", "none"],
)
def test_invalid_schedule_ids_never_reach_the_session(schedule_id):
    session = FakeSession()
    with pytest.raises(BoschShcInvalidIdError):
        _run(_client(session).activate_schedule("hz_1", schedule_id))
    assert session.calls == []


def test_uppercase_schedule_id_accepted():
    session = FakeSession()
    session.queue(status=202)
    _run(_client(session).activate_schedule("hz_1", WORK.upper()))
    assert session.calls[0].url.endswith(f"{WORK.upper()}/activate")


def test_client_requires_ssl_context_as_keyword():
    with pytest.raises(TypeError):
        BoschShcScheduleClient(FakeSession(), "192.0.2.10", False)  # type: ignore[misc]


def test_ssl_context_ca_chain_is_keyword_only():
    with pytest.raises(TypeError):
        build_ssl_context("cert.pem", "key.pem", "")  # type: ignore[misc]


def test_invalid_id_error_is_value_error():
    assert issubclass(BoschShcInvalidIdError, ValueError)


# --- host -------------------------------------------------------------------


def test_host_can_change_at_runtime():
    session = FakeSession()
    session.queue(body=[])
    client = _client(session)
    client.host = "192.0.2.31"
    _run(client.get_rooms())
    assert session.calls[0].url == "https://192.0.2.31:8444/smarthome/rooms"
    assert client.host == "192.0.2.31"


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("shc.local", "shc.local"),
        ("192.0.2.1", "192.0.2.1"),
        ("fe80::1", "[fe80::1]"),
        ("[fe80::1]", "[fe80::1]"),
    ],
)
def test_validate_host(host, expected):
    assert validate_host(host) == expected


@pytest.mark.parametrize(
    "host", ["", "a/b", "a b", "user@host", "host?x", "host#x", None]
)
def test_validate_host_rejects(host):
    with pytest.raises(ValueError, match="Invalid host"):
        validate_host(host)


def test_invalid_host_setter_keeps_old_host():
    client = _client(FakeSession())
    with pytest.raises(ValueError, match="Invalid host"):
        client.host = "evil/path"
    assert client.host == "192.0.2.10"


def test_ipv6_url():
    session = FakeSession()
    session.queue(body=[])
    _run(_client(session, "fe80::1").get_rooms())
    assert session.calls[0].url == "https://[fe80::1]:8444/smarthome/rooms"


# --- error mapping ----------------------------------------------------------


@pytest.mark.parametrize(
    "error",
    [
        aiohttp.ClientConnectionError("refused"),
        aiohttp.ServerDisconnectedError(),
        TimeoutError(),
        ssl.SSLError("bad certificate"),
        OSError("no route to host"),
    ],
    ids=["refused", "disconnected", "timeout", "tls", "os-error"],
)
def test_connection_errors(error):
    session = FakeSession(responses=[error])
    with pytest.raises(BoschShcConnectionError, match=re.escape("192.0.2.10")):
        _run(_client(session).get_rooms())


@pytest.mark.parametrize("status", [400, 401, 403, 500, 503])
def test_http_errors_carry_status_and_short_body(status):
    session = FakeSession()
    session.queue(status=status, body="x" * 1000)
    with pytest.raises(BoschShcResponseError) as info:
        _run(_client(session).get_rooms())
    assert info.value.status == status
    assert len(info.value.body) == 200
    assert info.value.error_code is None
    assert f"HTTP {status}" in str(info.value)


def test_http_error_without_body():
    session = FakeSession()
    session.queue(status=401, body="")
    with pytest.raises(BoschShcResponseError, match="no body"):
        _run(_client(session).get_rooms())


def test_non_json_success_body():
    session = FakeSession()
    session.queue(body="<html>proxy</html>")
    with pytest.raises(BoschShcInvalidResponseError, match="not JSON"):
        _run(_client(session).get_rooms())


@pytest.mark.parametrize(
    "error",
    [
        BoschShcConnectionError,
        BoschShcResponseError,
        BoschShcInvalidResponseError,
        BoschShcInvalidIdError,
    ],
)
def test_all_client_errors_share_a_base_class(error):
    assert issubclass(error, api.BoschShcError)


# --- TLS --------------------------------------------------------------------


@pytest.fixture
def cert_files(tmp_path: Path) -> tuple[Path, Path]:
    """A throwaway self-signed certificate, generated per test run."""
    openssl = shutil.which("openssl")
    if openssl is None:
        pytest.skip("openssl not on PATH")
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run(  # nosec B603 - fixed argv, openssl from PATH, no shell
        [
            openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes",
            "-keyout", str(key), "-out", str(cert), "-days", "1",
            "-subj", "/CN=test",
        ],
        check=True,
        capture_output=True,
    )  # fmt: skip
    return cert, key


def test_ssl_context_with_ca_chain(cert_files):
    cert, key = cert_files
    context = build_ssl_context(str(cert), str(key), ca_chain=cert.read_text())
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is False
    assert len(context.get_ca_certs()) == 1


def _without_boschshcpy(monkeypatch) -> None:
    def missing(name):
        raise ModuleNotFoundError(name)

    monkeypatch.setattr(api.importlib.resources, "files", missing)


def _common_names(context: ssl.SSLContext) -> list[str]:
    return [
        value
        for ca in context.get_ca_certs()
        for rdn in ca["subject"]
        for key, value in rdn
        if key == "commonName"
    ]


def test_ssl_context_without_boschshcpy_verifies_with_the_bundled_chain(
    cert_files, monkeypatch
):
    _without_boschshcpy(monkeypatch)
    cert, key = cert_files
    context = build_ssl_context(str(cert), str(key))
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is False
    assert _common_names(context) == ["Smart Home Controller Productive Root CA"]


def test_ssl_context_without_any_chain_is_refused(cert_files, monkeypatch, tmp_path):
    _without_boschshcpy(monkeypatch)
    monkeypatch.setattr(api, "BUNDLED_CA_CHAIN", tmp_path / "missing.pem")
    cert, key = cert_files
    with pytest.raises(OSError, match="CA chain"):
        build_ssl_context(str(cert), str(key))


@pytest.mark.parametrize(
    "ca_chain", ["", "not a certificate"], ids=["empty", "not-pem"]
)
def test_ssl_context_with_an_unusable_chain_is_refused(cert_files, ca_chain):
    cert, key = cert_files
    with pytest.raises(OSError, match="CA chain"):
        build_ssl_context(str(cert), str(key), ca_chain=ca_chain)


def test_ssl_context_missing_cert_file(cert_files, tmp_path):
    cert, _ = cert_files
    with pytest.raises(OSError):
        build_ssl_context(
            str(tmp_path / "missing.pem"),
            str(tmp_path / "k.pem"),
            ca_chain=cert.read_text(),
        )


@pytest.fixture
def protected_key_files(tmp_path: Path) -> tuple[Path, Path]:
    """A throwaway certificate whose key is protected by a pass phrase."""
    openssl = shutil.which("openssl")
    if openssl is None:
        pytest.skip("openssl not on PATH")
    cert, key = tmp_path / "cert.pem", tmp_path / "key-protected.pem"
    subprocess.run(  # nosec B603 - fixed argv, openssl from PATH, no shell
        [
            openssl, "req", "-x509", "-newkey", "rsa:2048",
            "-passout", "pass:throwaway-test-phrase",
            "-keyout", str(key), "-out", str(cert), "-days", "1",
            "-subj", "/CN=test",
        ],
        check=True,
        capture_output=True,
    )  # fmt: skip
    return cert, key


_LOAD_CERTIFICATE = """
import sys
sys.path.insert(0, sys.argv[1])
import tests.conftest  # registers the package without Home Assistant
from custom_components.bosch_shc_schedule.api import build_ssl_context
try:
    build_ssl_context(sys.argv[2], sys.argv[3], ca_chain=open(sys.argv[2]).read())
except OSError as err:
    print("refused:", type(err).__name__, err)
    sys.exit(3)
print("loaded")
"""


def _load_certificate_on_a_terminal(
    cert: Path, key: Path, timeout: float = 10.0
) -> tuple[int | None, str]:
    """Build the context in a process that has a terminal, like HA in a shell.

    Returns its exit code - None if it still waits after ``timeout`` - and
    what it wrote to the terminal.
    """
    import pty  # POSIX only, the test is skipped elsewhere

    pid, terminal = pty.fork()
    if pid == 0:  # the child: no return from here
        os.execv(  # nosec B606 - fixed argv, this Python, no shell
            sys.executable,
            [sys.executable, "-c", _LOAD_CERTIFICATE, str(ROOT), str(cert), str(key)],
        )
    output = b""
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            if not select.select([terminal], [], [], 0.1)[0]:
                continue
            try:
                chunk = os.read(terminal, 1024)
            except OSError:  # EIO: the child has closed the terminal
                break
            if not chunk:
                break
            output += chunk
        done, status = os.waitpid(pid, os.WNOHANG)
        if not done:
            os.kill(pid, signal.SIGKILL)
            os.waitpid(pid, 0)
            return None, output.decode(errors="replace")
        return os.waitstatus_to_exitcode(status), output.decode(errors="replace")
    finally:
        os.close(terminal)


@pytest.mark.skipif(sys.platform == "win32", reason="needs a pseudo terminal")
def test_key_with_a_password_is_refused_without_asking_on_the_terminal(
    protected_key_files,
):
    """OpenSSL would ask for the pass phrase and block an executor thread."""
    exit_code, output = _load_certificate_on_a_terminal(*protected_key_files)
    assert "pass phrase" not in output.lower()
    assert exit_code == 3, output
    assert "password" in output


def test_controller_with_a_certificate_bosch_did_not_sign_is_refused(
    cert_files, monkeypatch
):
    """E.g. someone in the home network posing as the controller."""
    _without_boschshcpy(monkeypatch)
    context = build_ssl_context(*map(str, cert_files))
    with pytest.raises(BoschShcConnectionError, match="CERTIFICATE_VERIFY_FAILED"):
        _run(
            _headers_sent(
                cert_files,
                lambda c: c.activate_schedule("hz_7", WORK),
                ssl_context=context,
            )
        )


def test_controller_signed_by_the_chain_is_accepted(cert_files):
    cert, key = cert_files
    context = build_ssl_context(str(cert), str(key), ca_chain=cert.read_text())
    headers = _run(
        _headers_sent(
            cert_files, lambda c: c.activate_schedule("hz_7", WORK), ssl_context=context
        )
    )
    assert headers["api-version"] == "3.2"


def test_load_bosch_ca_chain_reads_boschshcpy_file(tmp_path, monkeypatch):
    (tmp_path / "tls_ca_chain.pem").write_text("PEM", encoding="ascii")
    requested = []

    def files(package):
        requested.append(package)
        return tmp_path

    monkeypatch.setattr(api.importlib.resources, "files", files)
    assert api.load_bosch_ca_chain() == "PEM"
    assert requested == ["boschshcpy"]


def test_load_bosch_ca_chain_without_boschshcpy_reads_the_bundled_file(monkeypatch):
    _without_boschshcpy(monkeypatch)
    chain = api.load_bosch_ca_chain()
    assert chain.startswith("-----BEGIN CERTIFICATE-----")
    assert chain == api.BUNDLED_CA_CHAIN.read_text(encoding="ascii")


# --- headers on the wire ----------------------------------------------------
# The fake session cannot see headers aiohttp adds by itself, so these tests
# talk to a real aiohttp server over TLS.


async def _headers_sent(cert_files, call, ssl_context=False) -> dict[str, str]:
    """Run ``call(client)`` against a local server; return the PUT's headers.

    The server shows the throwaway certificate of ``cert_files``.
    """
    received: dict[str, str] = {}

    async def handler(request: web.Request) -> web.Response:
        await request.read()
        if request.method != "PUT":
            return web.json_response(load_fixture("schedules_hz_1.json"))
        received.update(request.headers)
        return web.Response(status=202)

    app = web.Application()
    app.router.add_route("*", "/{tail:.*}", handler)
    runner = web.AppRunner(app)
    await runner.setup()
    server_ssl = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_ssl.load_cert_chain(*map(str, cert_files))
    site = web.TCPSite(runner, "127.0.0.1", 0, ssl_context=server_ssl)
    await site.start()
    port = runner.addresses[0][1]
    try:
        async with aiohttp.ClientSession() as session:
            client = BoschShcScheduleClient(
                session, "127.0.0.1", ssl_context=ssl_context, port=port
            )
            await call(client)
    finally:
        await runner.cleanup()
    return received


def test_activate_sends_no_content_type(cert_files):
    """The controller answers HTTP 415 to activate with any Content-Type."""
    headers = _run(
        _headers_sent(cert_files, lambda c: c.activate_schedule("hz_7", WORK))
    )
    assert "Content-Type" not in headers


def test_update_schedule_sends_json_content_type(cert_files):
    headers = _run(
        _headers_sent(
            cert_files, lambda c: c.update_schedule("hz_1", _schedule(), None)
        )
    )
    assert headers["Content-Type"] == "application/json"
