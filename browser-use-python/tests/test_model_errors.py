"""An answer that does not match its model must not put private values, such as a CDP URL, in the error text."""

from __future__ import annotations

import asyncio
import importlib
import inspect
import pkgutil
import traceback
from typing import Any

import httpx
import pydantic
import pytest

import browser_use_sdk
from browser_use_sdk._core.models import BaseModel
from browser_use_sdk.v4 import AsyncBrowserUse, BrowserUse

_BROWSER = {
    "id": "00000000-0000-0000-0000-000000000001",
    "status": "active",
    "cdpUrl": "wss://cdp.example.com/SECRET",
    "liveUrl": "https://live.example.com/?SECRET",
    "timeoutAt": "2026-01-01T01:00:00Z",
    "startedAt": "2026-01-01T00:00:00Z",
    "proxyUsedMb": "0",
    "proxyCost": "0",
    "browserCost": "0",
    "metadata": {},
}


def _create(is_async: bool, answer: Any) -> Any:
    transport = httpx.MockTransport(lambda _: httpx.Response(201, json=answer))
    if not is_async:
        client = BrowserUse(api_key="test")
        client._http._client = httpx.Client(base_url="https://api.example.com", transport=transport)
        with client:
            return client.browsers.create()

    async def create() -> Any:
        async_client = AsyncBrowserUse(api_key="test")
        async_client._http._client = httpx.AsyncClient(base_url="https://api.example.com", transport=transport)
        async with async_client:
            return await async_client.browsers.create()

    return asyncio.run(create())


@pytest.mark.parametrize("is_async", [False, True])
@pytest.mark.parametrize(
    ("answer", "context"),
    [
        ({key: value for key, value in _BROWSER.items() if key != "startedAt"}, "startedAt\n  Field required [type=missing]"),
        ({**_BROWSER, "cdpUrl": ["wss://SECRET"]}, "cdpUrl\n  Input should be a valid string [type=string_type]"),
        ({**_BROWSER, "status": "SECRET"}, "status\n  Input should be 'active' or 'stopped' [type=enum]"),
        (["wss://SECRET"], "Input should be a valid dictionary or instance of BrowserSessionItemView [type=model_type]"),
    ],
)
def test_a_model_mismatch_names_the_field_and_not_the_value(is_async: bool, answer: Any, context: str) -> None:
    with pytest.raises(RuntimeError) as raised:
        try:
            _create(is_async, answer)
        except pydantic.ValidationError as error:
            raise RuntimeError(repr(error)) from error
    printed = "".join(traceback.format_exception(raised.value))
    assert "for BrowserSessionItemView" in printed
    assert context in printed
    assert "SECRET" not in printed


@pytest.mark.parametrize("is_async", [False, True])
def test_a_matching_answer_keeps_its_values(is_async: bool) -> None:
    browser = _create(is_async, _BROWSER)
    assert (browser.cdp_url, browser.live_url) == (_BROWSER["cdpUrl"], _BROWSER["liveUrl"])


def test_each_sdk_model_hides_values_in_errors() -> None:
    models = {
        value
        for module in pkgutil.walk_packages(browser_use_sdk.__path__, "browser_use_sdk.")
        for value in vars(importlib.import_module(module.name)).values()
        if inspect.isclass(value) and issubclass(value, pydantic.BaseModel) and value.__module__.startswith("browser_use_sdk.")
    }
    assert len(models) > 200
    # A root model holds one field of another model, whose setting applies.
    assert [m for m in models if not issubclass(m, (BaseModel, pydantic.RootModel))] == []
    assert [m for m in models if issubclass(m, BaseModel) and not m.model_config.get("hide_input_in_errors")] == []
