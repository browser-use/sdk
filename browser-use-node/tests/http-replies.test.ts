import { spawn } from "node:child_process";
import { once } from "node:events";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { afterEach, describe, expect, it, vi } from "vitest";

import { APIKeySpendLimitError, BrowserUseError, CredentialNotSupportedError } from "../src/v4.js";
import { HttpClient } from "../src/core/http.js";
import type { FetchLike } from "../src/core/x402.js";
import { Runs } from "../src/v4/resources/runs.js";
import { Sessions } from "../src/v4/resources/sessions.js";

const RUN_ID = "00000000-0000-0000-0000-000000000001";

function client(fetch: FetchLike) {
  return new HttpClient({ apiKey: "test", baseUrl: "https://api.example.com", fetch });
}

afterEach(() => {
  vi.useRealTimers();
});

describe("HttpClient replies", () => {
  it("resolves a 202 purge with an empty body to undefined", async () => {
    const http = client(async () => new Response(null, { status: 202, headers: { "Retry-After": "60" } }));

    await expect(new Sessions(http).purge("session-id")).resolves.toBeUndefined();
  });

  it("does not print a success body that is not valid JSON, also when the error is uncaught", async () => {
    const body = '{"id":"b1","cdpUrl":"wss://cdp.example.com/SECRET","liveUrl":"https://li';
    const server = createServer((_req, res) => {
      res.writeHead(201, { "Content-Type": "application/json" }).end(body);
    }).listen(0, "127.0.0.1");
    await once(server, "listening");
    const { port } = server.address() as AddressInfo;
    const script = `
      import { HttpClient } from "./src/core/http.ts";
      await new HttpClient({ apiKey: "test", baseUrl: "http://127.0.0.1:${port}" }).post("/browsers", {});
    `;
    // Only a real uncaught error shows what Node prints.
    const child = spawn(process.execPath, ["--import", "tsx", "--input-type=module", "-e", script]);
    let printed = "";
    child.stdout.on("data", (chunk) => (printed += chunk));
    child.stderr.on("data", (chunk) => (printed += chunk));
    const [code] = await once(child, "close");
    server.close();

    expect(code).toBe(1);
    expect(printed).toContain(`SyntaxError: The HTTP 201 answer is not valid JSON (application/json, ${body.length} characters).`);
    expect(printed).not.toContain("SECRET");
  });

  it("throws a typed error for the 402 API key spend limit", async () => {
    const detail = {
      code: "api_key_monthly_spend_limit_reached",
      message: "Monthly spend limit of $5.00 reached",
      cap: 5,
      spent: 5.01,
    };
    const http = client(async () => new Response(JSON.stringify({ detail }), { status: 402 }));

    const error = await http.post("/runs", { task: "x" }).catch((e: unknown) => e);

    expect(error).toBeInstanceOf(APIKeySpendLimitError);
    expect(error).toMatchObject({ statusCode: 402, message: detail.message, code: detail.code, cap: 5, spent: 5.01 });
  });

  it.each([
    { surface: "Go", status: 503 },
    { surface: "Python", status: 403 },
  ])("raises a typed error when a $surface surface refuses a restricted credential", async ({ status }) => {
    const reply = { detail: "This API surface does not support a restricted credential.", code: "credential_not_supported" };
    const fetch = vi.fn<FetchLike>(async () => new Response(JSON.stringify(reply), { status }));

    const error = await client(fetch).get("/tasks").catch((e: unknown) => e);

    expect(fetch).toHaveBeenCalledTimes(1);
    expect(error).toBeInstanceOf(CredentialNotSupportedError);
    expect(error).toMatchObject({
      statusCode: status,
      code: "credential_not_supported",
      recovery: {
        cause: "credential_not_supported",
        fix: "Use a v4 operation that accepts your credential. If the operation and project policy allow an ordinary API key, use one for the same project and region.",
      },
    });
    expect((error as Error).message).toContain("Call API v4, or use an unrestricted API key");
    expect((error as Error).message).toContain(reply.detail);
  });

  it("raises a typed 409 without retrying when restricted v4 browser creation is unavailable", async () => {
    const reply = { detail: "Browsers of a restricted credential are not available yet", code: "credential_not_supported" };
    const fetch = vi.fn<FetchLike>(async () => new Response(JSON.stringify(reply), { status: 409 }));
    const http = new HttpClient({ apiKey: "test", baseUrl: "https://api.example.com/api/v4", fetch });

    const error = await http.post("/browsers", {}).catch((e: unknown) => e);

    expect(fetch).toHaveBeenCalledTimes(1);
    expect(fetch).toHaveBeenCalledWith(
      "https://api.example.com/api/v4/browsers",
      expect.objectContaining({ method: "POST" }),
      expect.any(Number),
    );
    expect(error).toBeInstanceOf(CredentialNotSupportedError);
    expect(error).toMatchObject({
      statusCode: 409,
      code: reply.code,
      recovery: { cause: reply.code },
    });
    expect((error as Error).message).toContain(reply.detail);
  });

  it("retries a busy 503 cancel after Retry-After", async () => {
    vi.useFakeTimers();
    const fetch = vi.fn<FetchLike>()
      .mockResolvedValueOnce(new Response('{"detail":"busy"}', { status: 503, headers: { "Retry-After": "2" } }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ id: RUN_ID, status: "cancelled" })));

    const pending = new Runs(client(fetch)).cancel(RUN_ID);
    await vi.advanceTimersByTimeAsync(1_999);
    expect(fetch).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(1);

    expect((await pending).status).toBe("cancelled");
    expect(fetch).toHaveBeenLastCalledWith(
      `https://api.example.com/runs/${RUN_ID}/cancel`,
      expect.objectContaining({ method: "POST" }),
      expect.any(Number),
    );
  });
});

describe("v4 runs.waitForCompletion visibility grace", () => {
  it("retries an initial 404 until the new run's status is visible", async () => {
    const status = vi.fn()
      .mockRejectedValueOnce(new BrowserUseError(404, "Run not found"))
      .mockResolvedValueOnce({ status: "running" })
      .mockResolvedValueOnce({ status: "completed" });
    const http = {
      get: vi.fn(async (path: string) => (path.endsWith("/status") ? status() : { id: RUN_ID, status: "completed" })),
    };

    const run = await new Runs(http as any).waitForCompletion(RUN_ID, { interval: 1 });

    expect(run.status).toBe("completed");
    expect(status).toHaveBeenCalledTimes(3);
  });
});
