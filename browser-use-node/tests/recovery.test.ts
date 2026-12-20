import { expect, it } from "vitest";
import { BrowserUseError, CredentialNotSupportedError, APIKeySpendLimitError } from "../src/core/errors.js";

it.each([
  [401, "authentication_failed"], [402, "payment_required"], [403, "access_denied"],
  [404, "resource_not_found"], [409, "state_conflict"], [429, "rate_or_concurrency_limit"],
  [422, "validation_failed"], [400, "bad_request"], [503, "server_error"], [418, "http_error"],
] as const)("has safe recovery guidance for %i", (status, cause) => {
  const error = new BrowserUseError(status, "private", {detail: "private"}, 10);
  expect(error.recovery.cause).toBe(cause);
  expect(error.recovery.docs).toMatch(/^https:\/\/docs\.browser-use\.com\//);
  expect(error.recovery.example).toContain("curl -fsSL https://docs.browser-use.com/");
  expect(error.retryAfter).toBe(10);
  expect(error.detail).toEqual({ detail: "private" });
  expect(JSON.stringify(error.recovery)).not.toContain("private");
});

it("prefers specific recovery guidance when available", () => {
  const code = "api_key_monthly_spend_limit_reached";
  expect(new APIKeySpendLimitError("private", {}, { code }).recovery.cause).toBe(code);
  expect(new CredentialNotSupportedError(403, "private").recovery.cause).toBe("credential_not_supported");
});

it.each([400, 422])("points %i to a version-neutral API guide", (status) => {
  const guide = new BrowserUseError(status, "bad request").recovery;
  expect(guide.docs).toBe("https://docs.browser-use.com/llms.txt");
  expect(guide.example).toContain(guide.docs);
});

it.each([
  [404, "faq"], [409, "faq"], [418, "faq"], [503, "guides/concurrency"],
] as const)("points %i to the error guide", (status, path) => {
  const guide = new BrowserUseError(status, "request failed").recovery;
  expect(guide.docs).toBe(`https://docs.browser-use.com/cloud/${path}#errors`);
  expect(guide.example).toContain(`/cloud/${path}.md`);
  expect(guide.example).toContain("/^## Errors/");
});
