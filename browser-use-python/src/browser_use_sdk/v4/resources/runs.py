from __future__ import annotations

import asyncio
import time
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from ..._core import _UNSET
from ..._core.errors import BrowserUseError
from ..._core.http import AsyncHttpClient, SyncHttpClient
from ...generated.v4.models import (
    InlineSecretSource,
    Model,
    RunAttachmentsResponse,
    RunBrowserSettings,
    RunCreateResponse,
    RunEvent,
    RunEventsResponse,
    RunJudgeSettings,
    RunListResponse,
    RunSecureTokensResponse,
    RunStatusResponse,
    RunSummary,
    SecretBinding,
    SecureFileBinding,
    SecureLinkBinding,
    SecureTokenBinding,
)

if TYPE_CHECKING:
    from uuid import UUID

_INITIAL_VISIBILITY_GRACE_SECONDS = 5.0
_MIN_VISIBILITY_RETRY_INTERVAL = 0.05

# Terminal run statuses — closed enum in the v4 spec.
_TERMINAL_STATUSES = {"completed", "failed", "cancelled"}
_TERMINAL_EVENT_TYPES = {
    "run.completed",
    "run.failed",
    "run.cancelled",
    "run.dispatch_failed",
}
# A follow-up run that reuses the session's browser emits browser.reattached instead of browser.ready.
_EVENT_ALIASES = {"browser.ready": {"browser.ready", "browser.reattached"}}


def _secure_tokens_body(
    items: Sequence[SecureTokenBinding | SecureLinkBinding | SecureFileBinding | dict[str, Any]],
) -> list[dict[str, Any]]:
    if isinstance(items, str):
        raise TypeError("secure_tokens takes a list, not a string")
    body: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, (SecureTokenBinding, SecureLinkBinding, SecureFileBinding)):
            body.append(item)
            continue
        wire = item.model_dump(by_alias=True, exclude_none=True, mode="json")
        # The JSON dump masks the value of an inline secret.
        if isinstance(item, SecureTokenBinding):
            wire["source"]["value"] = item.source.value.get_secret_value()
        body.append(wire)
    return body


def _build_create_body(
    task: str,
    model: Model | str | None,
    model_params: dict[str, Any] | None,
    output_schema: dict[str, Any] | None,
    session_id: str | UUID | None,
    workspace_id: str | UUID | None,
    browser_settings: RunBrowserSettings | dict[str, Any] | None,
    agentmail: bool | None,
    attached_file_ids: list[str | UUID] | None,
    secret_bindings: list[SecretBinding | dict[str, Any]] | None,
    secure_tokens: Sequence[SecureTokenBinding | SecureLinkBinding | dict[str, Any]] | None,
    judge: RunJudgeSettings | dict[str, Any] | None,
    max_cost_usd: float | str | None,
    op_vault_id: str | None,
    op_vault_allowed_domains: list[str] | None,
    keep_alive: int | None,
    metadata: dict[str, str] | None,
    extra: dict[str, Any],
) -> dict[str, Any]:
    body: dict[str, Any] = {"task": task}
    if model is not None:
        body["model"] = model.value if isinstance(model, Model) else model
    if model_params is not None:
        body["modelParams"] = model_params
    if output_schema is not None:
        body["outputSchema"] = output_schema
    if session_id is not None:
        body["sessionId"] = str(session_id)
    if workspace_id is not None:
        body["workspaceId"] = str(workspace_id)
    if browser_settings is not None:
        if isinstance(browser_settings, RunBrowserSettings):
            inherited_fields = {"proxy_country_code", "network_policy_id"}
            explicit_fields = browser_settings.model_fields_set
            settings = browser_settings.model_dump(
                by_alias=True,
                exclude_none=True,
                exclude=(inherited_fields | {"solve_captchas"}) - explicit_fields,
                mode="json",
            )
            # Explicit null clears the inherited proxy or network policy.
            settings.update(browser_settings.model_dump(
                by_alias=True, mode="json", include=inherited_fields & explicit_fields
            ))
            body["browserSettings"] = settings
        else:
            body["browserSettings"] = browser_settings
    if agentmail is not None:
        body["agentmail"] = agentmail
    if attached_file_ids is not None:
        body["attachedFileIds"] = [str(f) for f in attached_file_ids]
    if secret_bindings is not None:
        body["secretBindings"] = [
            {
                "alias": binding.alias,
                "source": (
                    {
                        "type": binding.source.type,
                        "value": binding.source.value.get_secret_value(),
                    }
                    if isinstance(binding.source, InlineSecretSource)
                    else binding.source.model_dump(
                        by_alias=True, exclude_none=True, mode="json"
                    )
                ),
                "allowedDomains": binding.allowed_domains,
            }
            if isinstance(binding, SecretBinding)
            else binding
            for binding in secret_bindings
        ]
    if secure_tokens is not None:
        body["secureTokens"] = _secure_tokens_body(secure_tokens)
    if judge is not None:
        if isinstance(judge, RunJudgeSettings):
            body["judge"] = judge.model_dump(
                by_alias=True, exclude_none=True, mode="json"
            )
        else:
            body["judge"] = judge
    if max_cost_usd is not None:
        body["maxCostUsd"] = max_cost_usd
    if op_vault_id is not None:
        body["opVaultId"] = op_vault_id
    if op_vault_allowed_domains is not None:
        body["opVaultAllowedDomains"] = op_vault_allowed_domains
    if keep_alive is not _UNSET:
        body["keepAlive"] = keep_alive
    if metadata is not None:
        body["metadata"] = metadata
    body.update(extra)
    return body


class Runs:
    def __init__(self, http: SyncHttpClient) -> None:
        self._http = http

    def create(
        self,
        task: str,
        *,
        model: Model | str | None = None,
        model_params: dict[str, Any] | None = None,
        output_schema: dict[str, Any] | None = None,
        session_id: str | UUID | None = None,
        workspace_id: str | UUID | None = None,
        browser_settings: RunBrowserSettings | dict[str, Any] | None = None,
        agentmail: bool | None = None,
        attached_file_ids: list[str | UUID] | None = None,
        secret_bindings: list[SecretBinding | dict[str, Any]] | None = None,
        judge: RunJudgeSettings | dict[str, Any] | None = None,
        max_cost_usd: float | str | None = None,
        op_vault_id: str | None = None,
        op_vault_allowed_domains: list[str] | None = None,
        keep_alive: int | None = _UNSET,  # type: ignore[assignment]
        metadata: dict[str, str] | None = None,
        secure_tokens: Sequence[SecureTokenBinding | SecureLinkBinding | dict[str, Any]] | None = None,
        **extra: Any,
    ) -> RunCreateResponse:
        """Create a run (a new session, or a follow-up turn when session_id is set)."""
        body = _build_create_body(
            task,
            model,
            model_params,
            output_schema,
            session_id,
            workspace_id,
            browser_settings,
            agentmail,
            attached_file_ids,
            secret_bindings,
            secure_tokens,
            judge,
            max_cost_usd,
            op_vault_id,
            op_vault_allowed_domains,
            keep_alive,
            metadata,
            extra,
        )
        return RunCreateResponse.model_validate(
            self._http.request("POST", "/runs", json=body)
        )

    def list(
        self,
        *,
        session_id: str | UUID | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        metadata: list[str] | None = None,
    ) -> RunListResponse:
        """List runs with cursor-based pagination, most recent first."""
        return RunListResponse.model_validate(
            self._http.request(
                "GET",
                "/runs",
                params={
                    "sessionId": str(session_id) if session_id is not None else None,
                    "cursor": cursor,
                    "limit": limit,
                    "metadata": metadata,
                },
            )
        )

    def get(self, run_id: str | UUID) -> RunSummary:
        """Get the full run summary."""
        return RunSummary.model_validate(self._http.request("GET", f"/runs/{run_id}"))

    def status(self, run_id: str | UUID) -> RunStatusResponse:
        """Get just the run's status — the cheap poll target."""
        return RunStatusResponse.model_validate(
            self._http.request("GET", f"/runs/{run_id}/status")
        )

    def events(
        self,
        run_id: str | UUID,
        *,
        after: int | None = None,
        limit: int | None = None,
    ) -> RunEventsResponse:
        """List run events incrementally — pass ``after`` from the previous page's next_after."""
        return RunEventsResponse.model_validate(
            self._http.request(
                "GET",
                f"/runs/{run_id}/events",
                params={
                    "after": after,
                    "limit": limit,
                },
            )
        )

    def wait_for_event(
        self,
        run_id: str | UUID,
        event_type: str,
        *,
        timeout: float = 300,
        interval: float = 3,
        after: int | None = None,
        limit: int = 100,
    ) -> RunEvent:
        """Poll immediately, then every three seconds until ``event_type`` appears.

        Waiting for ``browser.ready`` also returns ``browser.reattached``, which a
        reused browser emits instead. Event reads share the project's general
        request budget. Set ``interval`` in seconds to tune latency and traffic
        across concurrent waits. Each poll reads up to two queued pages.
        """
        followed = False
        accepted = _EVENT_ALIASES.get(event_type, {event_type})
        deadline = time.monotonic() + timeout
        while True:
            page = self.events(run_id, after=after, limit=limit)
            event = next(
                (item for item in page.events if item.type in accepted), None
            )
            if event is not None:
                return event
            terminal = next(
                (item for item in page.events if item.type in _TERMINAL_EVENT_TYPES),
                None,
            )
            if terminal is not None:
                raise RuntimeError(
                    f"Run {run_id} emitted {terminal.type} before {event_type}"
                )
            more = (
                page.has_more
                and bool(page.events)
                and page.next_after is not None
                and (after is None or page.next_after > after)
            )
            after = page.next_after if page.next_after is not None else after
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(
                    f"Run {run_id} did not emit {event_type} within {timeout}s"
                )
            followed = not followed and bool(more)
            if followed:
                continue
            time.sleep(min(interval, remaining))

    def cancel(self, run_id: str | UUID) -> RunSummary:
        """Cancel a run. Returns the updated run summary."""
        return RunSummary.model_validate(
            self._http.request_idempotent("POST", f"/runs/{run_id}/cancel")
        )

    def add_secure_tokens(
        self,
        run_id: str | UUID,
        secure_tokens: Sequence[SecureTokenBinding | SecureLinkBinding | SecureFileBinding | dict[str, Any]],
        **extra: Any,
    ) -> RunSecureTokensResponse:
        """Add secure tokens to a run while it runs. Returns all secure tokens of the run."""
        return RunSecureTokensResponse.model_validate(
            self._http.request(
                "POST",
                f"/runs/{run_id}/secure-tokens",
                json={"secureTokens": _secure_tokens_body(secure_tokens), **extra},
            )
        )

    def attachments(self, run_id: str | UUID) -> RunAttachmentsResponse:
        """List files the agent attached to the run."""
        return RunAttachmentsResponse.model_validate(
            self._http.request("GET", f"/runs/{run_id}/attachments")
        )

    def wait_for_completion(
        self,
        run_id: str | UUID,
        *,
        timeout: float = 14400,
        interval: float = 2,
    ) -> RunSummary:
        """Poll the run's status until terminal, then return the full run summary.

        Polls GET /runs/{id}/status (tiny indexed lookup) until the status is
        completed, failed, or cancelled, then fetches the full RunSummary once.
        Initial 404s are retried for at most five seconds, within ``timeout``,
        using ``interval`` with a 50ms minimum. After any successful status read,
        404s propagate immediately. Expired visibility grace preserves the 404;
        HTTP request timeouts and terminal-result handling remain unchanged.

        Usage::

            created = client.runs.create("Find the top HN post")
            run = client.runs.wait_for_completion(created.id)
            print(run.status, run.result)
        """
        started = time.monotonic()
        deadline = started + timeout
        visibility_deadline = min(deadline, started + _INITIAL_VISIBILITY_GRACE_SECONDS)
        seen_status = False
        # A terminal status is always returned, even if the status() call itself
        # finished slightly past the deadline — a completed run is never thrown
        # away. Only a non-terminal status seen past the deadline is a timeout.
        while True:
            try:
                status = self.status(run_id)
            except BrowserUseError as error:
                remaining = visibility_deadline - time.monotonic()
                if error.status_code != 404 or seen_status or remaining <= 0:
                    raise
                time.sleep(min(max(interval, _MIN_VISIBILITY_RETRY_INTERVAL), remaining))
                if time.monotonic() >= visibility_deadline:
                    raise
                continue
            seen_status = True
            if status.status.value in _TERMINAL_STATUSES:
                return self.get(run_id)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"Run {run_id} did not complete within {timeout}s")
            time.sleep(min(interval, remaining))


class AsyncRuns:
    def __init__(self, http: AsyncHttpClient) -> None:
        self._http = http

    async def create(
        self,
        task: str,
        *,
        model: Model | str | None = None,
        model_params: dict[str, Any] | None = None,
        output_schema: dict[str, Any] | None = None,
        session_id: str | UUID | None = None,
        workspace_id: str | UUID | None = None,
        browser_settings: RunBrowserSettings | dict[str, Any] | None = None,
        agentmail: bool | None = None,
        attached_file_ids: list[str | UUID] | None = None,
        secret_bindings: list[SecretBinding | dict[str, Any]] | None = None,
        judge: RunJudgeSettings | dict[str, Any] | None = None,
        max_cost_usd: float | str | None = None,
        op_vault_id: str | None = None,
        op_vault_allowed_domains: list[str] | None = None,
        keep_alive: int | None = _UNSET,  # type: ignore[assignment]
        metadata: dict[str, str] | None = None,
        secure_tokens: Sequence[SecureTokenBinding | SecureLinkBinding | dict[str, Any]] | None = None,
        **extra: Any,
    ) -> RunCreateResponse:
        """Create a run (a new session, or a follow-up turn when session_id is set)."""
        body = _build_create_body(
            task,
            model,
            model_params,
            output_schema,
            session_id,
            workspace_id,
            browser_settings,
            agentmail,
            attached_file_ids,
            secret_bindings,
            secure_tokens,
            judge,
            max_cost_usd,
            op_vault_id,
            op_vault_allowed_domains,
            keep_alive,
            metadata,
            extra,
        )
        return RunCreateResponse.model_validate(
            await self._http.request("POST", "/runs", json=body)
        )

    async def list(
        self,
        *,
        session_id: str | UUID | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        metadata: list[str] | None = None,
    ) -> RunListResponse:
        """List runs with cursor-based pagination, most recent first."""
        return RunListResponse.model_validate(
            await self._http.request(
                "GET",
                "/runs",
                params={
                    "sessionId": str(session_id) if session_id is not None else None,
                    "cursor": cursor,
                    "limit": limit,
                    "metadata": metadata,
                },
            )
        )

    async def get(self, run_id: str | UUID) -> RunSummary:
        """Get the full run summary."""
        return RunSummary.model_validate(
            await self._http.request("GET", f"/runs/{run_id}")
        )

    async def status(self, run_id: str | UUID) -> RunStatusResponse:
        """Get just the run's status — the cheap poll target."""
        return RunStatusResponse.model_validate(
            await self._http.request("GET", f"/runs/{run_id}/status")
        )

    async def events(
        self,
        run_id: str | UUID,
        *,
        after: int | None = None,
        limit: int | None = None,
    ) -> RunEventsResponse:
        """List run events incrementally — pass ``after`` from the previous page's next_after."""
        return RunEventsResponse.model_validate(
            await self._http.request(
                "GET",
                f"/runs/{run_id}/events",
                params={
                    "after": after,
                    "limit": limit,
                },
            )
        )

    async def wait_for_event(
        self,
        run_id: str | UUID,
        event_type: str,
        *,
        timeout: float = 300,
        interval: float = 3,
        after: int | None = None,
        limit: int = 100,
    ) -> RunEvent:
        """Poll immediately, then every three seconds until ``event_type`` appears.

        Waiting for ``browser.ready`` also returns ``browser.reattached``, which a
        reused browser emits instead. Event reads share the project's general
        request budget. Set ``interval`` in seconds to tune latency and traffic
        across concurrent waits. Each poll reads up to two queued pages.
        """
        followed = False
        accepted = _EVENT_ALIASES.get(event_type, {event_type})
        deadline = time.monotonic() + timeout
        while True:
            page = await self.events(run_id, after=after, limit=limit)
            event = next(
                (item for item in page.events if item.type in accepted), None
            )
            if event is not None:
                return event
            terminal = next(
                (item for item in page.events if item.type in _TERMINAL_EVENT_TYPES),
                None,
            )
            if terminal is not None:
                raise RuntimeError(
                    f"Run {run_id} emitted {terminal.type} before {event_type}"
                )
            more = (
                page.has_more
                and bool(page.events)
                and page.next_after is not None
                and (after is None or page.next_after > after)
            )
            after = page.next_after if page.next_after is not None else after
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(
                    f"Run {run_id} did not emit {event_type} within {timeout}s"
                )
            followed = not followed and bool(more)
            if followed:
                continue
            await asyncio.sleep(min(interval, remaining))

    async def cancel(self, run_id: str | UUID) -> RunSummary:
        """Cancel a run. Returns the updated run summary."""
        return RunSummary.model_validate(
            await self._http.request_idempotent("POST", f"/runs/{run_id}/cancel")
        )

    async def add_secure_tokens(
        self,
        run_id: str | UUID,
        secure_tokens: Sequence[SecureTokenBinding | SecureLinkBinding | SecureFileBinding | dict[str, Any]],
        **extra: Any,
    ) -> RunSecureTokensResponse:
        """Add secure tokens to a run while it runs. Returns all secure tokens of the run."""
        return RunSecureTokensResponse.model_validate(
            await self._http.request(
                "POST",
                f"/runs/{run_id}/secure-tokens",
                json={"secureTokens": _secure_tokens_body(secure_tokens), **extra},
            )
        )

    async def attachments(self, run_id: str | UUID) -> RunAttachmentsResponse:
        """List files the agent attached to the run."""
        return RunAttachmentsResponse.model_validate(
            await self._http.request("GET", f"/runs/{run_id}/attachments")
        )

    async def wait_for_completion(
        self,
        run_id: str | UUID,
        *,
        timeout: float = 14400,
        interval: float = 2,
    ) -> RunSummary:
        """Poll the run's status until terminal, then return the full run summary.

        Polls GET /runs/{id}/status (tiny indexed lookup) until the status is
        completed, failed, or cancelled, then fetches the full RunSummary once.
        Initial 404s are retried for at most five seconds, within ``timeout``,
        using ``interval`` with a 50ms minimum. After any successful status read,
        404s propagate immediately. Expired visibility grace preserves the 404;
        HTTP request timeouts and terminal-result handling remain unchanged.

        Usage::

            created = await client.runs.create("Find the top HN post")
            run = await client.runs.wait_for_completion(created.id)
            print(run.status, run.result)
        """
        started = time.monotonic()
        deadline = started + timeout
        visibility_deadline = min(deadline, started + _INITIAL_VISIBILITY_GRACE_SECONDS)
        seen_status = False
        # A terminal status is always returned, even if the status() call itself
        # finished slightly past the deadline — a completed run is never thrown
        # away. Only a non-terminal status seen past the deadline is a timeout.
        while True:
            try:
                status = await self.status(run_id)
            except BrowserUseError as error:
                remaining = visibility_deadline - time.monotonic()
                if error.status_code != 404 or seen_status or remaining <= 0:
                    raise
                await asyncio.sleep(min(max(interval, _MIN_VISIBILITY_RETRY_INTERVAL), remaining))
                if time.monotonic() >= visibility_deadline:
                    raise
                continue
            seen_status = True
            if status.status.value in _TERMINAL_STATUSES:
                return await self.get(run_id)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"Run {run_id} did not complete within {timeout}s")
            await asyncio.sleep(min(interval, remaining))
