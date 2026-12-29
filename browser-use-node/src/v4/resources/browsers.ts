import { randomUUID } from "crypto";
import type { HttpClient } from "../../core/http.js";
import type { components, operations } from "../../generated/v4/types.js";

type BrowserProxyUpdateRequest = components["schemas"]["BrowserProxyUpdateRequest"];
type CustomProxy = components["schemas"]["CustomProxy"];

export type UpdateBrowserProxyBody = Omit<BrowserProxyUpdateRequest, "customProxy"> & {
  customProxy?: Omit<CustomProxy, "ignoreCertErrors"> & { ignoreCertErrors?: boolean };
} & Record<string, unknown>;
type BrowserProxyView = components["schemas"]["BrowserProxyView"];
type BrowserSecureTokensResponse = components["schemas"]["BrowserSecureTokensResponse"];
type BrowserSessionView = components["schemas"]["BrowserSessionView"];
type BrowserSessionItemView = components["schemas"]["BrowserSessionItemView"];
type BrowserSessionListResponse = components["schemas"]["BrowserSessionListResponse"];
type BrowserDownloadListResponse = components["schemas"]["BrowserDownloadListResponse"];
type BrowserAccessTokenList = components["schemas"]["BrowserAccessTokenList"];
type BrowserAccessTokenRevoked = components["schemas"]["BrowserAccessTokenRevoked"];
type AccessEvent = components["schemas"]["BrowserAccessEvent"];
/** A token or connection event; the schema lists no field of `request` and `connection`, so they are open objects. */
export type BrowserAccessEvent = Omit<AccessEvent, "request" | "connection"> & {
  request: Record<string, unknown> | null;
  connection: Record<string, unknown> | null;
};
export type BrowserAccessEventList = Omit<components["schemas"]["BrowserAccessEventList"], "items"> & {
  items: BrowserAccessEvent[];
};
type CreateBrowserSessionRequest = components["schemas"]["CreateBrowserSessionRequest"];
export type CreateBrowserBody = Partial<Omit<CreateBrowserSessionRequest, "secureTokens">> & {
  // The API still accepts the ID of a secure link as a plain string.
  secureTokens?: (NonNullable<CreateBrowserSessionRequest["secureTokens"]>[number] | string)[] | null;
};

export type BrowserSecureTokensBody = { secureTokens: NonNullable<CreateBrowserBody["secureTokens"]> };

export interface CreateBrowserOptions {
  /** Key that makes a repeat of the create return the first browser, for a restricted credential; the default is a new UUID. */
  idempotencyKey?: string;
}

export type BrowserConnectBody = {
  /** Seconds in which the client must connect; the default is 60, and a restricted credential gets 300 at most. */
  ttlSeconds?: number;
  /** Client address ranges that can use the ticket, inside the ranges of the credential. */
  allowedCidrs?: string[];
} & Record<string, unknown>;

/** What a CDP client needs to connect: a WebSocket URL and the header with a short-lived token. */
export interface BrowserConnection {
  url: string;
  headers: { Authorization: string };
  token: string;
  expiresAt: string;
}

export type BrowserLiveLinkBody = {
  /** Life of the link in seconds, from 60 to 3600; the default is 900. */
  ttlSeconds?: number;
  mode?: "view" | "interact";
} & Record<string, unknown>;

export interface BrowserLiveLink {
  liveUrl: string;
  [key: string]: unknown;
}

type BrowserFileOperation = operations["create_browser_session_file"];
export type BrowserUploadUrlBody = BrowserFileOperation["requestBody"]["content"]["application/json"] & Record<string, unknown>;
/** A presigned form: POST `fields` and then the file as multipart form data to `url`. */
export type BrowserUploadUrl = BrowserFileOperation["responses"][200]["content"]["application/json"];

/** The part of Playwright's `chromium` object that `connectOverCDP` uses. */
export interface PlaywrightBrowserType<T> {
  connectOverCDP(url: string, options?: { headers?: Record<string, string> }): Promise<T>;
}

export interface BrowserListParams {
  /** Tag terms: `key` matches any value, `key=value` matches exactly; all must match. */
  metadata?: string[];
  pageSize?: number;
  pageNumber?: number;
  filterBy?: components["schemas"]["BrowserSessionStatus"] | null;
  agentSessionId?: string | null;
}

export interface BrowserAccessEventsParams {
  /** `nextCursor` of the page before. */
  cursor?: string;
  /** Events for each page, from 1 to 100, with a default of 50. */
  limit?: number;
}

export interface BrowserDownloadsParams {
  limit?: number;
  cursor?: string | null;
  includeUrls?: boolean;
}

export class Browsers {
  constructor(private readonly http: HttpClient) {}

  /** Create a new standalone browser session. */
  create(body: CreateBrowserBody = {}, options: CreateBrowserOptions = {}): Promise<BrowserSessionItemView> {
    if (body.metadata && Object.keys(body.metadata).length > 10) {
      throw new RangeError("metadata supports at most 10 key-value pairs");
    }
    return this.http.post<BrowserSessionItemView>("/browsers", body, undefined, {
      "Idempotency-Key": options.idempotencyKey || randomUUID(),
    });
  }

  /** Mint an access token that a CDP client must use within `ttlSeconds` (a single-use ticket for a restricted credential), and return its WebSocket URL and headers. */
  async connect(sessionId: string, body: BrowserConnectBody = {}): Promise<BrowserConnection> {
    const minted = await this.http.post<{ token: string; cdpBaseUrl: string; expiresAt: string }>(
      `/browsers/${sessionId}/access-tokens`,
      // The default is explicit, because the API gives a key with no restriction a token with no end when the life is absent.
      { ...body, ttlSeconds: body.ttlSeconds ?? 60 },
    );
    const connection = {
      url: minted.cdpBaseUrl.replace(/^http/, "ws"),
      headers: { Authorization: `Bearer ${minted.token}` },
      token: minted.token,
      expiresAt: minted.expiresAt,
    };
    // A print of the connection hides the ticket, and each field stays readable.
    return Object.defineProperty(connection, Symbol.for("nodejs.util.inspect.custom"), {
      value: () => ({ url: connection.url, expiresAt: connection.expiresAt }),
    });
  }

  /** Connect Playwright to the browser with a new access token; pass Playwright's `chromium` object. */
  async connectOverCDP<T>(playwright: PlaywrightBrowserType<T>, sessionId: string, body?: BrowserConnectBody): Promise<T> {
    const { url, headers } = await this.connect(sessionId, body);
    return playwright.connectOverCDP(url, { headers });
  }

  /** List the live access tokens of the browser, with no token value. */
  accessTokens(sessionId: string): Promise<BrowserAccessTokenList> {
    return this.http.get<BrowserAccessTokenList>(`/browsers/${sessionId}/access-tokens`);
  }

  /** Revoke one access token of the browser and close its connections; a viewer token answers 409. */
  revokeAccessToken(sessionId: string, tokenId: string): Promise<BrowserAccessTokenRevoked> {
    return this.http.delete<BrowserAccessTokenRevoked>(`/browsers/${sessionId}/access-tokens/${tokenId}`);
  }

  /** Revoke each access token of the browser and close its connections. */
  revokeAllAccessTokens(sessionId: string): Promise<BrowserAccessTokenRevoked> {
    return this.http.post<BrowserAccessTokenRevoked>(`/browsers/${sessionId}/access-tokens/revoke-all`);
  }

  /** List the token and connection events of the browser, oldest first. */
  accessEvents(sessionId: string, params?: BrowserAccessEventsParams): Promise<BrowserAccessEventList> {
    return this.http.get<BrowserAccessEventList>(
      `/browsers/${sessionId}/access-events`,
      params as Record<string, unknown>,
    );
  }

  /** Mint a short-lived link to the live view of the browser. */
  liveLink(sessionId: string, body: BrowserLiveLinkBody = {}): Promise<BrowserLiveLink> {
    return this.http.post<BrowserLiveLink>(`/browsers/${sessionId}/live-links`, body);
  }

  /** Add secure tokens to a standalone browser while it runs. Returns all secure tokens of the browser. */
  addSecureTokens(sessionId: string, body: BrowserSecureTokensBody): Promise<BrowserSecureTokensResponse> {
    return this.http.post<BrowserSecureTokensResponse>(`/browsers/${sessionId}/secure-tokens`, body);
  }

  /** Stop a browser session and refund its unused time. */
  stop(sessionId: string): Promise<BrowserSessionView> {
    return this.http.patch<BrowserSessionView>(`/browsers/${sessionId}`, {
      action: "stop",
    });
  }

  /** List browser sessions for the project, most recent first. */
  list(params?: BrowserListParams): Promise<BrowserSessionListResponse> {
    return this.http.get<BrowserSessionListResponse>("/browsers", params as Record<string, unknown>);
  }

  /** Get a browser session, including its recording URL when ready. */
  get(sessionId: string): Promise<BrowserSessionView> {
    return this.http.get<BrowserSessionView>(`/browsers/${sessionId}`);
  }

  /** Get the proxy for a browser session. */
  getProxy(sessionId: string): Promise<BrowserProxyView> {
    return this.http.get<BrowserProxyView>(`/browsers/${sessionId}/proxy`);
  }

  /** Update the proxy for a browser session. */
  updateProxy(
    sessionId: string,
    body?: UpdateBrowserProxyBody,
  ): Promise<BrowserProxyView> {
    return this.http.patch<BrowserProxyView>(`/browsers/${sessionId}/proxy`, body);
  }

  /** Get a presigned form that uploads one file for the browser; the form expires after 120 seconds. */
  uploadUrl(sessionId: string, body: BrowserUploadUrlBody): Promise<BrowserUploadUrl> {
    return this.http.post<BrowserUploadUrl>(`/browsers/${sessionId}/files`, body);
  }

  /** List files the browser downloaded during the session. */
  downloads(sessionId: string, params?: BrowserDownloadsParams): Promise<BrowserDownloadListResponse> {
    return this.http.get<BrowserDownloadListResponse>(
      `/browsers/${sessionId}/downloads`,
      params as Record<string, unknown>,
    );
  }
}
