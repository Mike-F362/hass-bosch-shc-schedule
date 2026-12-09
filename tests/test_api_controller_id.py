"""Tests for reading the controller id (``GET /public/information``)."""

from __future__ import annotations

import asyncio

import pytest

from custom_components.bosch_shc_schedule.api import (
    BoschShcInvalidResponseError,
    BoschShcScheduleClient,
)
from tests.fake_session import FakeSession

BASE = "https://192.0.2.10:8444/smarthome"


def _client(session: FakeSession) -> BoschShcScheduleClient:
    return BoschShcScheduleClient(session, "192.0.2.10", ssl_context=False)  # type: ignore[arg-type]


def test_get_controller_id_returns_mac_address():
    session = FakeSession()
    session.queue(body={"apiVersions": ["3.25"], "macAddress": "00-00-5e-00-53-01"})

    controller_id = asyncio.run(_client(session).get_controller_id())

    assert controller_id == "00-00-5e-00-53-01"
    assert (session.calls[0].method, session.calls[0].url) == (
        "GET",
        f"{BASE}/public/information",
    )


@pytest.mark.parametrize(
    "body",
    [{"apiVersions": ["3.25"]}, {"macAddress": ""}, {"macAddress": 42}, [], ""],
    ids=["missing", "empty", "not-a-string", "not-an-object", "no-body"],
)
def test_get_controller_id_rejects_answers_without_mac(body):
    session = FakeSession()
    session.queue(body=body)

    with pytest.raises(BoschShcInvalidResponseError, match="macAddress"):
        asyncio.run(_client(session).get_controller_id())
