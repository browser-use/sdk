import { APIKeySpendLimitError, BrowserUseError, CredentialNotSupportedError } from "./errors.js";
import type { FetchLike } from "./x402.js";

const MAX_RETRY_DELAY = 10_000;

/** Honor Cloud's integer-second Retry-After; other formats use normal backoff. */
function retryDelay(response: Response, attempt: number): number | undefined {
  const value = response.headers.get("Retry-After")?.trim();
  const retryAfter = value && /^\d+$/.test(value) ? Number(value) * 1000 : undefined;
  // Timeout remains per attempt; preserve the existing ten-second delay cap.
  if (retryAfter !== undefined && retryAfter > MAX_RETRY_DELAY) return undefined;

  return backoffDelay(attempt, retryAfter);
}

function backoffDelay(attempt: number, floor = 0): number {
  const backoff = Math.min(1000 * 2 ** attempt, MAX_RETRY_DELAY);
  return Math.min(Math.max(backoff, floor) + Math.random() * 250, MAX_RETRY_DELAY);
}

/** Network error code: undici sets `cause.code`, Bun sets `code`. Client-side TypeErrors have none. */
function networkErrorCode(error: unknown): string | undefined {
  const e = error as { code?: unknown; cause?: { code?: unknown } } | null;
  const code = e?.cause?.code ?? e?.code;
  return typeof code === "string" ? code : undefined;
}

/** Not retried: TLS certificate failures never succeed, and read stalls would multiply the timeout. */
const NO_RETRY_CODE = /^(CERT_|UNABLE_TO_|SELF_SIGNED_|DEPTH_ZERO_|ERR_TLS_CERT_)|^(INVALID_CA|HOSTNAME_MISMATCH|UND_ERR_HEADERS_TIMEOUT|UND_ERR_BODY_TIMEOUT)$/;

/** Name the redirect target so a misconfigured baseUrl is diagnosable. */
function redirectMessage(response: Response, url: URL): string | undefined {
  const location = response.headers.get("Location");
  if (response.status < 300 || response.status >= 400 || !location) return undefined;
  try {
    return `HTTP ${response.status} redirect to ${new URL(location, url).origin} (not followed; check baseUrl)`;
  } catch {
    return undefined;
  }
}

/** Name the header with an invalid value, because the error of the runtime prints the value, such as the API key. */
function checkHeaders(headers: Record<string, string>): void {
  for (const [name, value] of Object.entries(headers)) {
    try {
      new Headers({ [name]: value });
    } catch {
      throw new TypeError(`The ${name} header has a character that is not allowed in an HTTP header, such as a line break.`);
    }
  }
}

async function sleep(delay: number, signal?: AbortSignal): Promise<void> {
  signal?.throwIfAborted();
  await new Promise<void>((resolve, reject) => {
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", abort);
      resolve();
    }, delay);
    const abort = () => {
      clearTimeout(timer);
      reject(signal?.reason);
    };
    signal?.addEventListener("abort", abort, { once: true });
  });
}

/** Gives the bearer token of each request, such as an OAuth 2.0 access token. */
export interface TokenProvider {
  token(): Promise<string>;
  /** Drop the cached token when it is this one, after the API refused it with 401. */
  invalidate?(token: string): void;
}

export interface HttpClientOptions {
  apiKey: string;
  /** When set, each request sends `Authorization: Bearer <token>`. */
  auth?: TokenProvider;
  baseUrl: string;
  maxRetries?: number;
  timeout?: number;
  /**
   * Optional custom fetch implementation. May be a sync value or a Promise
   * (for lazy resolution of e.g. x402-wrapped fetch). When set, replaces
   * `globalThis.fetch`. The `X-Browser-Use-API-Key` header is still sent if
   * `apiKey` is non-empty (top-up mode in x402); pass `apiKey: ""` to omit.
   */
  fetch?: FetchLike | Promise<FetchLike>;
}

const MAX_RETRY_AFTER_MS = 10_000;
const SPEND_LIMIT_CODE = "api_key_monthly_spend_limit_reached";

/** Parse a success body. Node prints the full source text of an uncaught `JSON.parse` error, and a body can hold a private `cdpUrl`. */
function parseBody(text: string, response: Response): unknown {
  try {
    return JSON.parse(text);
  } catch {
    const type = response.headers.get("Content-Type") ?? "no content type";
    throw new SyntaxError(`The HTTP ${response.status} answer is not valid JSON (${type}, ${text.length} characters). It is possibly cut off.`);
  }
}

export class HttpClient {
  // A `#` field stays out of `console.log`, `util.inspect`, and `JSON.stringify` of the client.
  readonly #apiKey: string;
  private readonly baseUrl: string;
  private readonly maxRetries: number;
  private readonly timeout: number;
  private readonly fetchPromise: Promise<FetchLike>;
  private readonly useApiKeyHeader: boolean;
  private readonly customFetch: boolean;
  private readonly auth: TokenProvider | undefined;

  constructor(options: HttpClientOptions) {
    this.#apiKey = options.apiKey;
    // Strip trailing slashes without a regex — CodeQL flags /\/+$/ as a
    // polynomial ReDoS even though baseUrl is developer config, not runtime
    // input. Linear and provably safe.
    let base = options.baseUrl;
    while (base.endsWith("/")) base = base.slice(0, -1);
    this.baseUrl = base;
    this.maxRetries = options.maxRetries ?? 3;
    if (!Number.isInteger(this.maxRetries) || this.maxRetries < 0) throw new RangeError("maxRetries must be a non-negative integer");
    this.timeout = options.timeout ?? 30_000;
    this.fetchPromise = Promise.resolve(
      options.fetch ?? ((input, init) => fetch(input, init)),
    );
    this.customFetch = options.fetch !== undefined;
    // Send the API key header whenever apiKey is non-empty. In x402 mode
    // an empty apiKey means "accountless" (wallet is identity); a non-empty
    // apiKey means "top up the existing key's project".
    this.useApiKeyHeader = options.apiKey !== "";
    this.auth = options.auth;
  }

  async request<T>(
    method: string,
    path: string,
    options?: {
      body?: unknown;
      query?: Record<string, unknown>;
      headers?: Record<string, string>;
      signal?: AbortSignal;
    },
  ): Promise<T> {
    const url = new URL(`${this.baseUrl}${path}`);
    if (options?.query) {
      for (const [key, value] of Object.entries(options.query)) {
        if (Array.isArray(value)) {
          for (const item of value) {
            if (item !== undefined && item !== null) {
              url.searchParams.append(key, String(item));
            }
          }
        } else if (value !== undefined && value !== null) {
          url.searchParams.set(key, String(value));
        }
      }
    }

    const headers: Record<string, string> = { ...options?.headers };
    if (this.useApiKeyHeader) {
      headers["X-Browser-Use-API-Key"] = this.#apiKey;
    }
    let bearer: string | undefined;
    if (this.auth) {
      options?.signal?.throwIfAborted();
      bearer = await this.auth.token();
      headers.Authorization = `Bearer ${bearer}`;
    }
    // FormData bodies are sent as-is so fetch sets the multipart boundary.
    const isForm = typeof FormData !== "undefined" && options?.body instanceof FormData;
    if (options?.body !== undefined && !isForm) {
      headers["Content-Type"] = "application/json";
    }
    // Throws on an invalid header value before any request or retry; fetch keeps the plain object wrappers spread.
    checkHeaders(headers);
    const isGet = method.toUpperCase() === "GET";

    for (let attempt = 0; attempt <= this.maxRetries; attempt++) {
      options?.signal?.throwIfAborted();

      const controller = new AbortController();
      const timeoutId = options?.signal
        ? undefined
        : setTimeout(() => controller.abort(), this.timeout);

      // Combine user signal with internal timeout when both are present
      const signal = options?.signal ?? controller.signal;

      try {
        const fetchImpl = await this.fetchPromise;
        let response: Response;
        let text: string | undefined;
        let refusal: unknown;
        let readingBody = false;
        try {
          const init: RequestInit = {
            method,
            headers,
            body:
              options?.body === undefined
                ? undefined
                : isForm
                  ? (options.body as FormData)
                  : JSON.stringify(options.body),
            signal,
            // Never follow redirects: they would forward the API key to another origin.
            redirect: "manual",
          };
          // The signal of the caller replaces the timeout.
          response = await fetchImpl(url.toString(), init, options?.signal ? undefined : this.timeout);
          // Read success bodies here so a GET cut off mid-body is retried like a reset.
          readingBody = true;
          if (response.ok && response.status !== 204) text = await response.text();
          // The refusal of a restricted credential is a permanent 503, so its body decides before a retry.
          else if (isGet && response.status === 503) {
            refusal = await response.json().catch((error: unknown) => {
              // A timeout during the read is an abort, and an abort gets no retry.
              if (signal.aborted) throw error;
            });
          }
          readingBody = false;
        } catch (error) {
          const code = networkErrorCode(error);
          // Only GETs replay network failures: a write may have reached the server. A custom fetch (x402) may pay
          // per request, and timeouts are aborts, so neither is retried. Body read errors lack a code on some undici.
          const retryable =
            isGet &&
            !this.customFetch &&
            !signal.aborted &&
            attempt < this.maxRetries &&
            (code === undefined ? readingBody : !NO_RETRY_CODE.test(code));
          if (!retryable) throw error;
          clearTimeout(timeoutId);
          await sleep(backoffDelay(attempt), options?.signal);
          continue;
        }

        clearTimeout(timeoutId);

        if (response.ok) {
          if (response.status === 204) {
            return undefined as T;
          }
          // Bodiless 2xx replies (e.g. 202 from session purge) have no JSON to parse.
          return (text ? parseBody(text, response) : undefined) as T;
        }

        // GETs are safe to replay after a temporary upstream failure. Writes
        // retain only the existing 429 retry: a 5xx may follow a successful write.
        const shouldRetry =
          (response.status === 429 ||
            (isGet && [502, 503, 504].includes(response.status))) &&
          attempt < this.maxRetries &&
          (refusal as { code?: unknown } | undefined)?.code !== "credential_not_supported";
        const delay = shouldRetry ? retryDelay(response, attempt) : undefined;

        if (delay !== undefined) {
          // Release the failed response before waiting or opening another request.
          await response.body?.cancel().catch(() => {});
          await sleep(delay, options?.signal);
          continue;
        }

        // A refused token leaves the cache, and a late 401 for an older token keeps the newer one.
        if (response.status === 401 && bearer !== undefined) this.auth?.invalidate?.(bearer);

        let errorBody: unknown;
        try {
          errorBody = refusal ?? (await response.json());
        } catch {
          /* ignore parse errors */
        }
        const raw =
          typeof errorBody === "object" && errorBody !== null
            ? "message" in errorBody
              ? (errorBody as Record<string, unknown>).message
              : "detail" in errorBody
                ? (errorBody as Record<string, unknown>).detail
                : undefined
            : undefined;
        const fields =
          typeof raw === "object" && raw !== null ? (raw as Record<string, unknown>) : {};
        const message =
          redirectMessage(response, url) ??
          (typeof fields.message === "string"
            ? fields.message
            : raw === undefined
              ? `HTTP ${response.status}`
              : typeof raw === "string"
                ? raw
                : JSON.stringify(raw));
        const header = response.headers.get("Retry-After")?.trim();
        const retryAfter = header && /^\d+$/.test(header) ? Number(header) : undefined;
        if (response.status === 402 && fields.code === SPEND_LIMIT_CODE) {
          const num = (value: unknown) => (typeof value === "number" ? value : undefined);
          throw new APIKeySpendLimitError(
            message,
            errorBody,
            { code: SPEND_LIMIT_CODE, cap: num(fields.cap), spent: num(fields.spent) },
            retryAfter,
          );
        }
        const code = (errorBody as { code?: unknown } | null)?.code;
        if (code === "credential_not_supported") {
          throw new CredentialNotSupportedError(response.status, message, errorBody, retryAfter);
        }
        throw new BrowserUseError(response.status, message, errorBody, retryAfter);
      } catch (error) {
        clearTimeout(timeoutId);
        throw error;
      }
    }

    throw new Error("Unreachable: retry loop exhausted");
  }

  /** Send an idempotent request, retrying 503 busy replies after their Retry-After. */
  async requestIdempotent<T>(method: string, path: string): Promise<T> {
    for (let attempt = 0; ; attempt++) {
      try {
        return await this.request<T>(method, path);
      } catch (error) {
        const busy =
          error instanceof BrowserUseError && error.statusCode === 503 ? error.retryAfter : undefined;
        if (busy === undefined || attempt >= this.maxRetries) throw error;
        await new Promise((resolve) => setTimeout(resolve, Math.min(busy * 1000, MAX_RETRY_AFTER_MS)));
      }
    }
  }

  get<T>(path: string, query?: Record<string, unknown>): Promise<T> {
    return this.request<T>("GET", path, { query });
  }

  post<T>(
    path: string,
    body?: unknown,
    query?: Record<string, unknown>,
    headers?: Record<string, string>,
  ): Promise<T> {
    return this.request<T>("POST", path, { body, query, headers });
  }

  patch<T>(path: string, body?: unknown, query?: Record<string, unknown>): Promise<T> {
    return this.request<T>("PATCH", path, { body, query });
  }

  put<T>(path: string, body?: unknown, query?: Record<string, unknown>): Promise<T> {
    return this.request<T>("PUT", path, { body, query });
  }

  delete<T>(path: string, query?: Record<string, unknown>): Promise<T> {
    return this.request<T>("DELETE", path, { query });
  }
}
