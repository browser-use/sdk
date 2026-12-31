import { BrowserUseError } from "../../core/errors.js";
import type { HttpClient } from "../../core/http.js";
import type { components } from "../../generated/v4/types.js";

type RunCreateRequest = components["schemas"]["RunCreateRequest"];
type RunCreateResponse = components["schemas"]["RunCreateResponse"];
type RunSummary = components["schemas"]["RunSummary"];
type RunStatusResponse = components["schemas"]["RunStatusResponse"];
type RunListResponse = components["schemas"]["RunListResponse"];
type RunEventsResponse = components["schemas"]["RunEventsResponse"];
type RunEvent = components["schemas"]["RunEvent"];
type RunAttachmentsResponse = components["schemas"]["RunAttachmentsResponse"];
type RunSecureTokensResponse = components["schemas"]["RunSecureTokensResponse"];

/** Known V4 model ids; `RunCreateBody.model` also accepts ids added after this release. */
// The API schema no longer lists `deepseek-v4-flash-vision`, but the API still accepts it.
export type RunModel = RunCreateRequest["model"] | "deepseek-v4-flash-vision";

export type RunCreateBody = Pick<RunCreateRequest, "task"> &
  Partial<Omit<RunCreateRequest, "task" | "model" | "browserSettings" | "judge" | "stripeLinkConnectionId">> & {
    // `string & {}` keeps autocomplete for known ids without rejecting new ones.
    model?: RunModel | (string & {});
    // Generated types mark defaulted fields (proxyCountryCode, judge model) required; the server fills them.
    browserSettings?: Partial<RunCreateRequest["browserSettings"] & {}> | null;
    judge?: Partial<RunCreateRequest["judge"] & {}> | null;
  };

export type RunSecureTokensBody = components["schemas"]["RunSecureTokensRequest"];

const INITIAL_VISIBILITY_GRACE_MS = 5_000;
const MIN_VISIBILITY_RETRY_INTERVAL_MS = 50;

/** Terminal run statuses — closed enum in the v4 spec. */
const TERMINAL_STATUSES = new Set(["completed", "failed", "cancelled"]);
const TERMINAL_EVENT_TYPES = new Set([
  "run.completed",
  "run.failed",
  "run.cancelled",
  "run.dispatch_failed",
]);
// A follow-up run that reuses the session's browser emits browser.reattached instead of browser.ready.
const EVENT_ALIASES = new Map<string, string[]>([
  ["browser.ready", ["browser.ready", "browser.reattached"]],
]);

export interface RunListParams {
  sessionId?: string;
  metadata?: string[] | null;
  cursor?: string | null;
  limit?: number;
}

export interface RunEventsParams {
  after?: number | null;
  limit?: number;
}

export interface WaitOptions {
  /** Maximum wait in milliseconds: completion defaults to 14_400_000, events to 300_000. */
  timeout?: number;
  /** Polling interval in milliseconds: completion defaults to 2_000, events to 3_000. */
  interval?: number;
}

export class Runs {
  constructor(private readonly http: HttpClient) {}

  /** Create a run (a new session, or a follow-up turn when sessionId is set). */
  create(body: RunCreateBody): Promise<RunCreateResponse> {
    return this.http.post<RunCreateResponse>("/runs", body);
  }

  /** List runs with cursor-based pagination, most recent first. */
  list(params?: RunListParams): Promise<RunListResponse> {
    return this.http.get<RunListResponse>("/runs", params as Record<string, unknown>);
  }

  /** Get the full run summary. */
  get(runId: string): Promise<RunSummary> {
    return this.http.get<RunSummary>(`/runs/${runId}`);
  }

  /** Get just the run's status — the cheap poll target. */
  status(runId: string): Promise<RunStatusResponse> {
    return this.http.get<RunStatusResponse>(`/runs/${runId}/status`);
  }

  /** List run events incrementally — pass `after` from the previous page's nextAfter. */
  events(runId: string, params?: RunEventsParams): Promise<RunEventsResponse> {
    return this.http.get<RunEventsResponse>(
      `/runs/${runId}/events`,
      params as Record<string, unknown>,
    );
  }

  /**
   * Poll every 3 seconds (5-minute timeout), reading up to two queued pages per poll.
   * Waiting for `browser.ready` also returns `browser.reattached`, which a reused browser emits instead.
   * Event reads share the project's general request budget; tune interval across concurrent waits.
   */
  async waitForEvent(
    runId: string,
    type: string,
    options?: WaitOptions & RunEventsParams,
  ): Promise<RunEvent> {
    const timeout = options?.timeout ?? 300_000;
    const interval = options?.interval ?? 3_000;
    const deadline = Date.now() + timeout;
    let after = options?.after ?? null;
    let followed = false;
    const accepted = new Set(EVENT_ALIASES.get(type) ?? [type]);

    for (;;) {
      const page = await this.events(runId, { after, limit: options?.limit ?? 100 });
      const event = page.events.find((candidate) => accepted.has(candidate.type));
      if (event) return event;
      const terminal = page.events.find((candidate) => TERMINAL_EVENT_TYPES.has(candidate.type));
      if (terminal) {
        throw new Error(`Run ${runId} emitted ${terminal.type} before ${type}`);
      }
      const more = page.hasMore && page.events.length > 0 && page.nextAfter != null &&
        (after == null || page.nextAfter > after);
      after = page.nextAfter ?? after;
      const remaining = deadline - Date.now();
      if (remaining <= 0) throw new Error(`Run ${runId} did not emit ${type} within ${timeout}ms`);
      followed = !followed && !!more;
      if (followed) continue;
      await new Promise((resolve) => setTimeout(resolve, Math.min(interval, remaining)));
    }
  }

  /** Cancel a run. Returns the updated run summary. */
  cancel(runId: string): Promise<RunSummary> {
    return this.http.requestIdempotent<RunSummary>("POST", `/runs/${runId}/cancel`);
  }

  /** Add secure tokens to a run while it runs. Returns all secure tokens of the run. */
  addSecureTokens(runId: string, body: RunSecureTokensBody): Promise<RunSecureTokensResponse> {
    return this.http.post<RunSecureTokensResponse>(`/runs/${runId}/secure-tokens`, body);
  }

  /** List files the agent attached to the run. */
  attachments(runId: string): Promise<RunAttachmentsResponse> {
    return this.http.get<RunAttachmentsResponse>(`/runs/${runId}/attachments`);
  }

  /**
   * Poll the run's status until terminal (completed | failed | cancelled),
   * then fetch and return the full run summary. This is the loop the v4 API
   * was designed for — status is a tiny indexed lookup, the full summary is
   * fetched exactly once at the end. Initial 404s are retried for at most
   * five seconds (within `timeout`); after any successful status read, 404s
   * propagate immediately.
   *
   * ```ts
   * const created = await client.runs.create({ task: "Find the top HN post" });
   * const run = await client.runs.waitForCompletion(created.id);
   * console.log(run.status, run.result);
   * ```
   */
  async waitForCompletion(runId: string, options?: WaitOptions): Promise<RunSummary> {
    const timeout = options?.timeout ?? 14_400_000;
    const interval = options?.interval ?? 2_000;
    const started = Date.now();
    const deadline = started + timeout;
    const visibilityDeadline = Math.min(deadline, started + INITIAL_VISIBILITY_GRACE_MS);
    let seenStatus = false;

    // A terminal status is always returned, even if the status() call itself
    // finished slightly past the deadline — a completed run is never thrown
    // away. Only a non-terminal status seen past the deadline is a timeout.
    for (;;) {
      let status: string;
      try {
        ({ status } = await this.status(runId));
      } catch (error) {
        const left = visibilityDeadline - Date.now();
        const notYetVisible =
          error instanceof BrowserUseError && error.statusCode === 404 && !seenStatus;
        if (!notYetVisible || left <= 0) throw error;
        await new Promise((r) =>
          setTimeout(r, Math.min(Math.max(interval, MIN_VISIBILITY_RETRY_INTERVAL_MS), left)),
        );
        if (Date.now() >= visibilityDeadline) throw error;
        continue;
      }
      seenStatus = true;
      if (TERMINAL_STATUSES.has(status)) {
        return this.get(runId);
      }
      const remaining = deadline - Date.now();
      if (remaining <= 0) {
        throw new Error(`Run ${runId} did not complete within ${timeout}ms`);
      }
      await new Promise((r) => setTimeout(r, Math.min(interval, remaining)));
    }
  }
}
