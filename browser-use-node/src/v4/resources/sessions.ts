import type { HttpClient } from "../../core/http.js";
import type { components, operations } from "../../generated/v4/types.js";

type SessionCompactResponse = components["schemas"]["SessionCompactResponse"];
type SessionInfo = components["schemas"]["SessionInfo"];
type SessionListResponse = components["schemas"]["SessionListResponse"];
type QueueMessageSchema = components["schemas"]["QueueMessageRequest"];
type QueuedMessageSchema = components["schemas"]["QueuedMessage"];
/** A queued message; the API always sends `needsConfirmation`, and an object written for 3.12.1 has no such field. */
export type QueuedMessage = Omit<QueuedMessageSchema, "needsConfirmation"> &
  Partial<Pick<QueuedMessageSchema, "needsConfirmation">>;
export type QueueListResponse = Omit<components["schemas"]["QueueListResponse"], "queue"> & { queue: QueuedMessage[] };
type SessionUpdateRequest = components["schemas"]["SessionUpdateRequest"];
type SessionCostResponse = components["schemas"]["SessionCostResponse"];
type SessionCostCapRequest = components["schemas"]["SessionCostCapRequest"];
type SessionCostCapResponse = components["schemas"]["SessionCostCapResponse"];
type ShareInfo = components["schemas"]["SessionShareInfo"];
/** The share of a session; a restricted credential with project access gets no link for a share of another credential. */
export type SessionShareInfo = ShareInfo & Required<Pick<ShareInfo, "shareToken" | "shareUrl">>;
type SessionShareUpdateRequest = components["schemas"]["SessionShareUpdateRequest"];
export type SessionShareCreateBody = NonNullable<
  operations["create_session_share_sessions__session_id__share_post"]["requestBody"]
>["content"]["application/json"] &
  Record<string, unknown>;

export interface SessionListParams {
  cursor?: string | null;
  limit?: number;
}

export type QueueMessageRequest =
  | (Pick<Required<QueueMessageSchema>, "text"> &
      Partial<Pick<QueueMessageSchema, "interrupt" | "attachedFileIds">> & { confirmInputId?: never })
  | { confirmInputId: number; text?: never; interrupt?: never; attachedFileIds?: never };

export interface SendMessageOptions {
  /** Optional server-side deduplication strategy, such as `exact-text-v1`. */
  deduplicate?: string | null;
}

export class Sessions {
  constructor(private readonly http: HttpClient) {}

  /** List sessions with cursor-based pagination, most recent first. */
  list(params?: SessionListParams): Promise<SessionListResponse> {
    return this.http.get<SessionListResponse>("/sessions", params as Record<string, unknown>);
  }

  /** Get session metadata (latest run id, status, ...). */
  get(sessionId: string): Promise<SessionInfo> {
    return this.http.get<SessionInfo>(`/sessions/${sessionId}`);
  }

  /** Request compaction of the session context. */
  compact(sessionId: string): Promise<SessionCompactResponse> {
    return this.http.post<SessionCompactResponse>(`/sessions/${sessionId}/compact`);
  }

  /** Immediately purge all data for a session on a ZDR-enabled project. */
  purge(sessionId: string): Promise<void> {
    return this.http.post<void>(`/sessions/${sessionId}/purge`);
  }

  /** Rename a session; pass `title: null` to clear its name. */
  update(sessionId: string, body: SessionUpdateRequest): Promise<SessionInfo> {
    return this.http.patch<SessionInfo>(`/sessions/${sessionId}`, body);
  }

  /** Delete a session, cancelling its active run and pending messages. */
  delete(sessionId: string): Promise<void> {
    return this.http.requestIdempotent<void>("DELETE", `/sessions/${sessionId}`);
  }

  /** Get what the session has cost so far: LLM, search, browser and proxy. */
  cost(sessionId: string): Promise<SessionCostResponse> {
    return this.http.get<SessionCostResponse>(`/sessions/${sessionId}/cost`);
  }

  /** Set the USD spend cap (`maxCostUsd`). */
  updateCostCap(sessionId: string, body: SessionCostCapRequest): Promise<SessionCostCapResponse> {
    return this.http.patch<SessionCostCapResponse>(`/sessions/${sessionId}/cost-cap`, body);
  }

  /** Get the session's public share link, or null if it was never shared. */
  getShare(sessionId: string): Promise<SessionShareInfo | null> {
    return this.http.get<SessionShareInfo | null>(`/sessions/${sessionId}/share`);
  }

  /** Enable a public share link for the session, reusing its token if one exists. */
  createShare(sessionId: string, body?: SessionShareCreateBody): Promise<SessionShareInfo> {
    return this.http.post<SessionShareInfo>(`/sessions/${sessionId}/share`, body);
  }

  /** Turn the session's public share link on or off. */
  updateShare(sessionId: string, body: SessionShareUpdateRequest): Promise<SessionShareInfo> {
    return this.http.put<SessionShareInfo>(`/sessions/${sessionId}/share`, body);
  }

  /**
   * Send a message to the session. Runs as the next turn when the session is
   * busy; set `interrupt: true` to cancel the active run so the message runs
   * immediately.
   */
  sendMessage(
    sessionId: string,
    body: QueueMessageRequest,
    options?: SendMessageOptions,
  ): Promise<QueuedMessage> {
    if (options?.deduplicate != null) {
      return this.http.post<QueuedMessage>(
        `/sessions/${sessionId}/queue`,
        body,
        undefined,
        { "X-V4-Queue-Deduplicate": options.deduplicate },
      );
    }
    return this.http.post<QueuedMessage>(`/sessions/${sessionId}/queue`, body);
  }

  /** List the session's pending queued messages. */
  queue(sessionId: string): Promise<QueueListResponse> {
    return this.http.get<QueueListResponse>(`/sessions/${sessionId}/queue`);
  }

  /** Get one queued message, including terminal handoff states. */
  getMessage(sessionId: string, messageId: number): Promise<QueuedMessage> {
    return this.http.get<QueuedMessage>(`/sessions/${sessionId}/queue/${messageId}`);
  }

  /** Remove a pending message from the session's queue. */
  removeMessage(sessionId: string, messageId: number): Promise<QueuedMessage> {
    return this.http.delete<QueuedMessage>(`/sessions/${sessionId}/queue/${messageId}`);
  }
}
