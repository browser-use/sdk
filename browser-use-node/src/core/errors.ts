import { recovery } from "./recovery.js";

export class BrowserUseError extends Error {
  readonly statusCode: number;
  readonly detail: unknown;
  /** Integer-second Retry-After header, when the server sent one. */
  readonly retryAfter: number | undefined;

  /** Safe diagnostic guidance without any server-provided content. */
  get recovery() {
    return recovery(this.statusCode, "code" in this && typeof this.code === "string" ? this.code : undefined);
  }

  constructor(statusCode: number, message: string, detail?: unknown, retryAfter?: number) {
    super(message);
    this.name = "BrowserUseError";
    this.statusCode = statusCode;
    this.detail = detail;
    this.retryAfter = retryAfter;
  }
}

/** Thrown on 402 when the monthly spend limit of the API key or the OAuth client is reached. */
export class APIKeySpendLimitError extends BrowserUseError {
  readonly code: string;
  readonly cap: number | undefined;
  readonly spent: number | undefined;

  constructor(
    message: string,
    detail: unknown,
    fields: { code: string; cap?: number; spent?: number },
    retryAfter?: number,
  ) {
    super(402, message, detail, retryAfter);
    this.name = "APIKeySpendLimitError";
    this.code = fields.code;
    this.cap = fields.cap;
    this.spent = fields.spent;
  }
}

/** Thrown when an API surface refuses a restricted credential (code `credential_not_supported`). */
export class CredentialNotSupportedError extends BrowserUseError {
  readonly code = "credential_not_supported";

  constructor(statusCode: number, message: string, detail?: unknown, retryAfter?: number) {
    super(
      statusCode,
      `This API surface does not accept a restricted API key or an OAuth client. Call API v4, or use an unrestricted API key. (${message})`,
      detail,
      retryAfter,
    );
    this.name = "CredentialNotSupportedError";
  }
}
