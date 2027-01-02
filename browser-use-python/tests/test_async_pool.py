"""Count the calls of one async client that are inside the transport at the same time."""

from __future__ import annotations

import asyncio
from collections import Counter

import httpx

from browser_use_sdk._core.http import AsyncHttpClient

# The connection limit of httpx: more calls inside its pool only wait there.
_LIMIT = 100


class _Transport(httpx.AsyncBaseTransport):
    def __init__(self) -> None:
        self.inside = self.peak = 0
        self.answer = True
        self.pool_timeouts: list[float] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.inside += 1
        self.peak = max(self.peak, self.inside)
        self.pool_timeouts.append(request.extensions["timeout"]["pool"])
        try:
            await asyncio.sleep(0.01 if self.answer else 60)
            return httpx.Response(200, json={})
        finally:
            self.inside -= 1


def _client(timeout: float = 30.0) -> tuple[AsyncHttpClient, _Transport]:
    client, transport = AsyncHttpClient("https://api.example.com", "test"), _Transport()
    client._client = httpx.AsyncClient(base_url="https://api.example.com", transport=transport, timeout=timeout)
    return client, transport


async def _burst(client: AsyncHttpClient, calls: int) -> Counter[str]:
    results = await asyncio.gather(*(client.request("POST", "/runs") for _ in range(calls)), return_exceptions=True)
    return Counter("ok" if result == {} else type(result).__name__ for result in results)


def test_a_burst_stays_within_the_connection_limit_in_each_event_loop() -> None:
    client, transport = _client()

    for _ in range(2):
        assert asyncio.run(_burst(client, 250)) == {"ok": 250}
    assert transport.peak == _LIMIT


def test_waiting_calls_keep_the_timeout_and_give_their_slots_back() -> None:
    async def exercise() -> None:
        client, transport = _client(timeout=0.5)
        transport.answer = False
        calls = [asyncio.create_task(client.request("POST", "/runs")) for _ in range(250)]
        await asyncio.sleep(0.05)
        assert transport.inside == _LIMIT
        # 20 calls inside end, so the first 20 waiting calls take their place. 50 waiting calls end too.
        for call in calls[:20] + calls[200:]:
            call.cancel()
        await asyncio.wait(calls[120:200], timeout=5)
        errors = [call.exception() for call in calls[120:200]]
        assert {type(error) for error in errors} == {httpx.PoolTimeout}
        assert {error.request.url.path for error in errors if isinstance(error, httpx.PoolTimeout)} == {"/runs"}
        assert transport.inside == _LIMIT
        assert len(transport.pool_timeouts) == 120
        assert max(transport.pool_timeouts[_LIMIT:]) < 0.5, "the pool gets only the rest of the timeout"

        for call in calls:
            call.cancel()
        await asyncio.wait(calls)
        transport.answer, transport.peak = True, 0
        assert await _burst(client, 250) == {"ok": 250}
        assert transport.peak == _LIMIT, "a lost slot makes the peak lower, and a slot given back twice makes it higher"

    asyncio.run(exercise())
