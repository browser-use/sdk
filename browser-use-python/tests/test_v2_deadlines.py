import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from browser_use_sdk.v2 import helpers
from browser_use_sdk.v2.resources import tasks


@pytest.mark.parametrize("elapsed", [0.25, 1.25])
@pytest.mark.parametrize("output", [False, True])
def test_poll_sleep_respects_deadline(monkeypatch, elapsed, output):
    sleep = Mock()
    clock = SimpleNamespace(monotonic=Mock(side_effect=[0, 0, elapsed, 1]), sleep=sleep)
    monkeypatch.setattr(helpers if output else tasks, "time", clock)
    client = Mock()
    client.status.return_value.status.value = "running"
    with pytest.raises(TimeoutError):
        if output:
            helpers._poll_output(client, "id", None, timeout=1)
        else:
            tasks.Tasks.wait(client, "id", timeout=1)
    assert sleep.call_count == int(elapsed < 1)
    if elapsed < 1:
        sleep.assert_called_once_with(1 - elapsed)
    client.status.assert_called_once_with("id")


@pytest.mark.parametrize("output", [False, True])
def test_async_poll_sleep_respects_deadline(monkeypatch, output):
    module = helpers if output else tasks
    sleep = AsyncMock()
    monkeypatch.setattr(module, "time", SimpleNamespace(monotonic=Mock(side_effect=[0, 0, 0.25, 1])))
    monkeypatch.setattr(module, "asyncio", SimpleNamespace(sleep=sleep))
    client = Mock()
    client.status = AsyncMock(return_value=SimpleNamespace(status=SimpleNamespace(value="running")))
    with pytest.raises(TimeoutError):
        if output:
            asyncio.run(helpers._async_poll_output(client, "id", None, timeout=1))
        else:
            asyncio.run(tasks.AsyncTasks.wait(client, "id", timeout=1))
    sleep.assert_awaited_once_with(0.75)
    client.status.assert_awaited_once_with("id")


def test_stream_consumer_can_exhaust_deadline(monkeypatch):
    clock = SimpleNamespace(monotonic=Mock(side_effect=[0, 0, 2]), sleep=Mock())
    monkeypatch.setattr(helpers, "time", clock)
    client = Mock()
    client.get.return_value = SimpleNamespace(steps=["step"], status=SimpleNamespace(value="running"))
    stream = iter(helpers.TaskStream(SimpleNamespace(id="id"), client, timeout=1))
    assert next(stream) == "step"
    with pytest.raises(TimeoutError):
        next(stream)
    clock.sleep.assert_not_called()


def test_async_stream_consumer_can_exhaust_deadline(monkeypatch):
    monkeypatch.setattr(helpers, "time", SimpleNamespace(monotonic=Mock(side_effect=[0, 0, 2])))
    sleep = AsyncMock()
    monkeypatch.setattr(asyncio, "sleep", sleep)
    client = Mock()
    client.get = AsyncMock(return_value=SimpleNamespace(steps=["step"], status=SimpleNamespace(value="running")))

    async def consume():
        create = AsyncMock(return_value=SimpleNamespace(id="id"))
        stream = helpers.AsyncTaskRun(create, client, timeout=1).__aiter__()
        assert await anext(stream) == "step"
        with pytest.raises(TimeoutError):
            await anext(stream)

    asyncio.run(consume())
    sleep.assert_not_awaited()
