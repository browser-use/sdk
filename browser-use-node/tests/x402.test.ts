import { createServer, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { applyX402MaxPaymentUsd, WALLET_TOKEN_HEADER, x402ClientFromPrivateKey } from "../src/core/x402.js";
import { BrowserUse as BrowserUseV2 } from "../src/v2/client.js";
import { BrowserUse as BrowserUseV3 } from "../src/v3/client.js";

describe("x402 payment cap", () => {
  it("filters v2 and v1 payment requirements above the USD cap", () => {
    const registerPolicy = vi.fn();
    const client = { registerPolicy };

    applyX402MaxPaymentUsd(client, 0.75);

    const policy = registerPolicy.mock.calls[0][0] as (
      version: number,
      requirements: unknown[],
    ) => unknown[];
    expect(
      policy(2, [
        { amount: "750000" },
        { amount: "750001" },
        { amount: "not-a-number" },
      ]),
    ).toEqual([{ amount: "750000" }]);
    expect(
      policy(1, [
        { maxAmountRequired: "749999" },
        { maxAmountRequired: "1000000" },
      ]),
    ).toEqual([{ maxAmountRequired: "749999" }]);
  });

  it("keeps decimal caps exact despite float error", () => {
    const registerPolicy = vi.fn();
    applyX402MaxPaymentUsd({ registerPolicy }, 0.000249);
    const policy = registerPolicy.mock.calls[0][0] as (v: number, r: unknown[]) => unknown[];
    expect(policy(2, [{ amount: "249" }])).toEqual([{ amount: "249" }]);
  });

  it.each([0, -1, Number.NaN, Number.POSITIVE_INFINITY])(
    "rejects invalid caps (%s)",
    (cap) => {
      expect(() => applyX402MaxPaymentUsd({ registerPolicy: vi.fn() }, cap)).toThrow(
        /positive finite number/,
      );
    },
  );

  it("rejects clients that cannot enforce a policy", () => {
    expect(() => applyX402MaxPaymentUsd({}, 1)).toThrow(/does not support payment policies/);
  });
});

describe("x402 wallet token", () => {
  const KEY = `0x${"11".repeat(32)}`;
  const FREE = /\/(sessions\/[^/]+(\/messages|\/stop)?|tasks\/[^/]+(\/status|\/logs)?)$/;
  const PRICE = Buffer.from(
    JSON.stringify({
      x402Version: 2,
      resource: { url: "http://x402.test", description: "", mimeType: "application/json" },
      accepts: [
        {
          scheme: "exact",
          network: "eip155:8453",
          asset: "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
          amount: "1000000",
          payTo: `0x${"11".repeat(20)}`,
          maxTimeoutSeconds: 300,
          extra: { name: "USD Coin", version: "2" },
        },
      ],
    }),
  ).toString("base64");

  type SignInMode = "ok" | "down" | "hang" | "refused" | "no route" | "no secret" | "unknown wallet";

  /** A local API with the payment and token rules of the x402 host. A signed payment moves no money here. */
  const cloud = {
    signIn: "ok" as SignInMode,
    delay: 0,
    /** How many sign-ins get a 429 first. */
    busy: 0,
    retryAfter: 1,
    required: false,
    valid: new Set<string>(),
    calls: [] as { call: string; token: string | undefined }[],
    payments: [] as string[],
    signIns: [] as Record<string, string>[],
  };
  let server: Server;
  let origin: string;
  let tokens = 0;
  const newToken = () => {
    const token = `bux402_${tokens++}`;
    cloud.valid.add(token);
    return { [WALLET_TOKEN_HEADER]: token };
  };

  async function answer(
    call: string,
    headers: Record<string, unknown>,
    body: string,
  ): Promise<[number, Record<string, string>?]> {
    const price = { "PAYMENT-REQUIRED": PRICE };
    if (call === "POST /api/v3/x402/token") {
      const signed = Boolean(JSON.parse(body).signature);
      if (signed) cloud.signIns.push(JSON.parse(body));
      if (cloud.busy-- > 0) return [429, { "Retry-After": String(cloud.retryAfter) }];
      await new Promise((resolve) => setTimeout(resolve, cloud.signIn === "hang" ? 20_000 : cloud.delay).unref());
      if (cloud.signIn === "no route") return [402, price];
      if (cloud.signIn === "no secret" || (cloud.signIn === "unknown wallet" && signed)) return [404];
      if (cloud.signIn === "down") return [503];
      return signed && cloud.signIn !== "refused" ? [204, newToken()] : [401];
    }
    const token = headers[WALLET_TOKEN_HEADER.toLowerCase()] as string | undefined;
    const givesTokens = cloud.signIn !== "no route" && cloud.signIn !== "no secret";
    cloud.calls.push({ call, token });
    if (headers["payment-signature"]) {
      cloud.payments.push(call);
      return [200, givesTokens ? newToken() : {}];
    }
    if (FREE.test(call)) {
      const v3 = call.includes("/v3/");
      if (givesTokens && token && cloud.valid.has(token)) return [200];
      if (givesTokens && ((token && !v3) || (v3 && cloud.required))) return [401];
      if (v3) return [200];
    }
    return [402, price];
  }

  beforeEach(async () => {
    vi.stubEnv("BROWSER_USE_API_KEY", undefined);
    Object.assign(cloud, {
      signIn: "ok",
      delay: 0,
      busy: 0,
      retryAfter: 1,
      required: false,
      valid: new Set(),
      calls: [],
      payments: [],
      signIns: [],
    });
    server = createServer(async (req, res) => {
      let body = "";
      for await (const chunk of req) body += chunk;
      const [status, headers] = await answer(`${req.method} ${req.url}`, req.headers, body);
      res.writeHead(status, headers).end(status === 204 ? undefined : '{"detail":"test"}');
    });
    await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
    origin = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  });

  afterEach(async () => {
    vi.unstubAllEnvs();
    vi.useRealTimers();
    server.closeAllConnections();
    await new Promise((resolve) => server.close(resolve));
  });

  interface Http {
    request(method: string, path: string, options?: { body?: unknown; signal?: AbortSignal }): Promise<unknown>;
  }

  async function client(version: 2 | 3 = 2, signer = false, timeout = 5_000): Promise<Http> {
    const wallet = signer ? { x402: await x402ClientFromPrivateKey(KEY) } : { x402PrivateKey: KEY };
    const Client = version === 2 ? BrowserUseV2 : BrowserUseV3;
    const sdk = new Client({ ...wallet, baseUrl: `${origin}/api/v${version}`, timeout });
    return (sdk as unknown as { http: Http }).http;
  }

  /** Start a run, which is always a paid call. */
  const pay = (http: Http) => http.request("POST", "/sessions", { body: { task: "title" } });

  /** Poll a run in parallel and give the distinct outcomes: ok, the status of an API error, or the error text. */
  async function poll(http: Http, version: 2 | 3 = 2, count = 10): Promise<unknown[]> {
    const path = version === 2 ? "/tasks/run-1/status" : "/sessions/run-1";
    const answers = await Promise.allSettled(Array.from({ length: count }, () => http.request("GET", path)));
    return [
      ...new Set(
        answers.map((a) => (a.status === "fulfilled" ? "ok" : (a.reason.statusCode ?? String(a.reason.message)))),
      ),
    ];
  }

  it.each<[2 | 3, boolean, boolean, string, SignInMode, unknown]>([
    [2, false, false, "new process", "ok", "ok"],
    [2, false, false, "new process", "down", 503],
    [2, false, false, "new process", "hang", "failed sign-in"],
    [2, false, false, "new process", "refused", 401],
    [2, false, false, "new process", "unknown wallet", 402],
    [2, false, false, "dead token", "ok", "ok"],
    [2, false, false, "dead token", "down", 401],
    [2, false, false, "dead token", "hang", 401],
    [2, false, true, "new process", "ok", 402],
    [2, false, true, "new process", "down", 503],
    [2, false, true, "new process", "hang", "failed sign-in"],
    [2, false, true, "dead token", "ok", 401],
    [2, false, true, "dead token", "down", 401],
    [3, false, false, "new process", "ok", "ok"],
    [3, false, false, "new process", "down", "ok"],
    [3, false, false, "new process", "hang", "ok"],
    [3, false, true, "dead token", "ok", "ok"],
    [3, true, false, "new process", "ok", "ok"],
    [3, true, false, "new process", "down", 401],
    [3, true, false, "dead token", "ok", "ok"],
    [3, true, true, "new process", "ok", 401],
    [3, true, true, "dead token", "ok", 401],
  ])(
    "never pays for a call on an existing run when the server gives tokens (V%s, required %s, own signer %s, %s, sign-in %s)",
    async (version, required, signer, start, signIn, outcome) => {
      const http = await client(version, signer, signIn === "hang" ? 1_000 : 5_000);
      if (start === "dead token") {
        await pay(http);
        cloud.valid.clear();
      }
      Object.assign(cloud, { signIn, required, delay: 50, payments: [] });
      const outcomes = await poll(http, version);
      const failed = expect.stringMatching(/^The wallet sign-in failed, so the call did not run/);
      expect(outcomes).toEqual([outcome === "failed sign-in" ? failed : outcome]);
      // Also not on the next poll, when the SDK has dropped the dead token.
      await poll(http, version, 1);
      expect(cloud.payments).toEqual([]);
    },
  );

  it.each<SignInMode>(["ok", "down"])("shares one sign-in between calls at the same time (%s)", async (signIn) => {
    Object.assign(cloud, { signIn, delay: 300 });
    await poll(await client());
    expect(cloud.signIns).toHaveLength(1);
  });

  it.each<[SignInMode, boolean]>([
    ["no route", false],
    ["no route", true],
    ["no secret", false],
    ["no secret", true],
  ])("works as before with a server without tokens (%s, own signer %s)", async (signIn, signer) => {
    cloud.signIn = signIn;
    expect(await poll(await client(2, signer), 2, 2)).toEqual(["ok"]);
    expect(await poll(await client(3, signer), 3, 2)).toEqual(["ok"]);
    // V2 asks for a payment for each poll there, and V3 never does.
    expect(cloud.payments).toEqual(Array(2).fill("GET /api/v2/tasks/run-1/status"));
  });

  it("sends the token with the free calls on a run only", async () => {
    const free = [
      "GET /tasks/a",
      "GET /tasks/a/status",
      "GET /tasks/a/logs",
      "PATCH /tasks/a",
      "GET /sessions/a",
      "GET /sessions/a/messages",
      "POST /sessions/a/stop",
      "PATCH /sessions/a",
      "DELETE /sessions/a",
    ];
    // The server asks for a payment for these with a token too.
    const paid = [
      "GET /tasks",
      "POST /tasks",
      "GET /files/tasks/a/output-files/b",
      "POST /files/sessions/a/presigned-url",
      "GET /sessions/a/files",
    ];
    const http = await client();
    await pay(http);
    cloud.payments = [];
    for (const call of [...free, ...paid]) {
      const [method, path] = call.split(" ") as [string, string];
      await http.request(method, path);
    }
    const onApi = (calls: string[]) => calls.map((call) => call.replace(" ", " /api/v2"));
    expect(cloud.payments).toEqual(onApi(paid));
    expect(cloud.calls.filter(({ token }) => token).map(({ call }) => call)).toEqual(onApi(free));
    expect(cloud.signIns).toEqual([]);
  });

  it("keeps the token of a payment that lands during a failed renewal", async () => {
    const http = await client();
    await pay(http);
    cloud.valid.clear();
    Object.assign(cloud, { signIn: "down", delay: 400 });
    const waiting = poll(http, 2, 1);
    await new Promise((resolve) => setTimeout(resolve, 150));
    await pay(http);
    cloud.payments = [];
    expect(await waiting).toEqual(["ok"]);
    expect(await poll(http, 2, 1)).toEqual(["ok"]);
    expect(cloud.payments).toEqual([]);
    expect(cloud.signIns).toHaveLength(1);
  });

  it("renews an old token early and keeps it when that fails", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    const start = Date.now();
    const http = await client();
    await pay(http);
    cloud.payments = [];
    for (const [hours, signIn, signIns] of [
      [22, "ok", 0],
      [23, "down", 1],
      [23, "down", 1],
      [23.1, "ok", 2],
    ] as const) {
      vi.setSystemTime(start + hours * 3600 * 1000 + (hours === 22 ? 0 : 1000));
      cloud.signIn = signIn;
      expect(await poll(http, 2, 3)).toEqual(["ok"]);
      expect(cloud.signIns).toHaveLength(signIns);
    }
    expect(cloud.payments).toEqual([]);
    expect(new Set(cloud.calls.flatMap(({ token }) => token ?? []))).toHaveProperty("size", 2);
  });

  it("ends a call at its timeout or abort while the sign-in goes on for the others", async () => {
    cloud.delay = 1_000;
    const http = await client(2, false, 200);
    const patient = await client(2);
    const timed = async (call: Promise<unknown>) => {
      const start = performance.now();
      await expect(call).rejects.toThrow(/abort/i);
      expect(performance.now() - start).toBeLessThan(800);
    };
    const path = "/tasks/run-1/status";
    await Promise.all([
      timed(http.request("GET", path)),
      timed(patient.request("GET", path, { signal: AbortSignal.timeout(200) })),
      expect(patient.request("GET", path)).resolves.toEqual({ detail: "test" }),
    ]);
    expect(cloud.payments).toEqual([]);
    // One for each client.
    expect(cloud.signIns).toHaveLength(2);
  });

  it.each([
    ["no route", "live token", false],
    ["no route", "live token", true],
    ["no route", "new process", false],
    ["no route", "new process", true],
    ["no secret", "live token", false],
    ["no secret", "live token", true],
  ] as const)(
    "never pays an old instance after the server showed tokens (%s, %s, own signer %s)",
    async (old, start, signer) => {
      const http = await client(2, signer);
      await (start === "live token" ? pay(http) : poll(http, 2, 1));
      Object.assign(cloud, { payments: [], signIn: old });
      expect(await poll(http, 2, 3)).toEqual([402]);
      expect(await poll(http, 2, 1)).toEqual([402]);
      cloud.signIn = "ok";
      // An own signer has no token in a new process.
      expect(await poll(http, 2, 3)).toEqual([signer && start === "new process" ? 402 : "ok"]);
      expect(cloud.payments).toEqual([]);
    },
  );

  it.each([
    ["once", 1, 1, 5_000, "ok", 2],
    ["twice", 2, 0, 5_000, 429, 2],
    ["longer than the timeout", 1, 5, 5_000, 429, 1],
  ] as const)("tries a busy sign-in once more (%s)", async (_, busy, retryAfter, timeout, outcome, signIns) => {
    Object.assign(cloud, { busy, retryAfter });
    const start = performance.now();
    expect(await poll(await client(2, false, timeout), 2, 5)).toEqual([outcome]);
    if (signIns === 2) expect(performance.now() - start).toBeGreaterThanOrEqual(retryAfter * 1000 - 5);
    expect(cloud.signIns).toHaveLength(signIns);
    expect(cloud.payments).toEqual([]);
  });

  it("waits no longer than 5 seconds for a busy sign-in", async () => {
    Object.assign(cloud, { busy: 1, retryAfter: 60 });
    const start = performance.now();
    expect(await poll(await client(2, false, 30_000), 2, 1)).toEqual(["ok"]);
    expect(performance.now() - start).toBeLessThan(7_000);
  }, 10_000);

  it.each([5_001, 1_234.5, 2 ** 31 - 1])("takes a timeout of %s ms", async (timeout) => {
    expect(await poll(await client(2, false, timeout), 2, 2)).toEqual(["ok"]);
    expect(await poll(await client(3, false, timeout), 3, 2)).toEqual(["ok"]);
    expect(cloud.payments).toEqual([]);
  });

  it.each([0, 1, Number.NaN, Number.POSITIVE_INFINITY, 2 ** 40])(
    "takes a timeout of %s ms with a signal of the caller",
    async (timeout) => {
      const http = await client(2, false, timeout);
      const signal = AbortSignal.timeout(5_000);
      expect(await http.request("GET", "/tasks/run-1/status", { signal })).toEqual({ detail: "test" });
      expect(cloud.payments).toEqual([]);
    },
  );

  it("signs the message of the server", async () => {
    await poll(await client(), 2, 1);
    const { verifyMessage } = await import("viem");
    const { address, issued_at, nonce, signature } = cloud.signIns[0]!;
    const message =
      "Browser Use x402 wallet authentication\nAction: manage sessions for 24 hours\n" +
      `Wallet: ${address}\nIssued At: ${issued_at}\nNonce: ${nonce}`;
    const signed = { address: address as `0x${string}`, message, signature: signature as `0x${string}` };
    expect(await verifyMessage(signed)).toBe(true);
  });
});
