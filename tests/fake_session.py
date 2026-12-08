"""A minimal stand-in for ``aiohttp.ClientSession``."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from typing import Any


@dataclass
class Call:
    """One recorded request."""

    method: str
    url: str
    headers: dict[str, str]
    json: Any
    ssl: Any


@dataclass
class FakeResponse:
    """A canned response; ``body`` may be text or JSON-serializable data."""

    status: int = 200
    body: Any = ""

    async def text(self) -> str:
        if isinstance(self.body, str):
            return self.body
        return json.dumps(self.body)

    async def __aenter__(self) -> FakeResponse:
        """Enter the response context."""
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        """Leave the response context."""
        return


@dataclass
class FakeSession:
    """Returns queued responses (or raises queued exceptions) in order."""

    responses: list[FakeResponse | BaseException] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)

    def queue(self, status: int = 200, body: Any = "") -> None:
        self.responses.append(FakeResponse(status, body))

    def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append(
            Call(
                method=method,
                url=url,
                headers=kwargs.get("headers", {}),
                json=kwargs.get("json"),
                ssl=kwargs.get("ssl"),
            )
        )
        if not self.responses:
            raise AssertionError(f"Unexpected request: {method} {url}")
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response
