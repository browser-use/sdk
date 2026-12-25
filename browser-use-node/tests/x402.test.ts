import { afterEach, describe, expect, it, vi } from "vitest";

import { applyX402MaxPaymentUsd, WALLET_TOKEN_HEADER, withWalletToken } from "../src/core/x402.js";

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
  const BASE = "https://x402.example/api/v3";
  const RUN = `${BASE}/sessions/run-1`;
  const KEY = `0x${"11".repeat(32)}`;

  /** Answers with the given status and token per call and records the token that each call sent. */
  function server(...answers: [number, string?][]) {
    const sent: (string | null)[] = [];
    const fetch = async (_input: RequestInfo | URL, init?: RequestInit) => {
      sent.push(new Headers(init?.headers).get(WALLET_TOKEN_HEADER));
      const [status, token] = answers.shift()!;
      return new Response(null, { status, headers: token ? { [WALLET_TOKEN_HEADER]: token } : {} });
    };
    return { sent, fetch };
  }

  function signIn(...tokens: (string | undefined)[]) {
    const plain = vi.fn(async (_url: string, _init: RequestInit) => {
      const token = tokens.shift();
      return token
        ? new Response(null, { status: 204, headers: { [WALLET_TOKEN_HEADER]: token } })
        : new Response("{}", { status: 402 });
    });
    vi.stubGlobal("fetch", plain);
    return plain;
  }

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it("sends the token of a paid response with calls on a run only", async () => {
    const { sent, fetch } = server([201, "t1"], [200], [200], [201, "t2"], [200]);
    const call = withWalletToken(fetch);
    await call(`${BASE}/sessions`, { method: "POST" });
    await call(RUN, { headers: { a: "b" } });
    await call(`${BASE}/sessions?page=1`);
    await call(`${BASE}/sessions`, { method: "POST" });
    await call(`${RUN}/stop`, { method: "POST" });
    expect(sent).toEqual([null, "t1", null, null, "t2"]);
  });

  it("signs in once before a new process polls, and signs the message of the server", async () => {
    const plain = signIn("t1");
    const { sent, fetch } = server([200], [200]);
    const call = withWalletToken(fetch, KEY);
    await call(RUN);
    await call(RUN);
    expect(sent).toEqual(["t1", "t1"]);
    expect(plain.mock.calls.map(([url]) => url)).toEqual(["https://x402.example/api/v3/x402/token"]);
    const body = JSON.parse(plain.mock.calls[0]![1].body as string);
    const { verifyMessage } = await import("viem");
    const message =
      "Browser Use x402 wallet authentication\nAction: manage sessions for 24 hours\n" +
      `Wallet: ${body.address}\nIssued At: ${body.issued_at}\nNonce: ${body.nonce}`;
    expect(await verifyMessage({ address: body.address, message, signature: body.signature })).toBe(true);
  });

  it("works as before with a server without tokens", async () => {
    const plain = signIn(undefined);
    const { sent, fetch } = server([200], [200]);
    const call = withWalletToken(fetch, KEY);
    expect((await call(RUN)).status).toBe(200);
    expect((await call(RUN)).status).toBe(200);
    expect(sent).toEqual([null, null]);
    expect(plain).toHaveBeenCalledTimes(1);
  });

  it.each([200, 401])("renews a refused token and repeats the call once (%s)", async (last) => {
    signIn("t1", "t2");
    const { sent, fetch } = server([401], [last]);
    expect((await withWalletToken(fetch, KEY)(RUN, { method: "DELETE" })).status).toBe(last);
    expect(sent).toEqual(["t1", "t2"]);
  });

  it("renews an old token before the call", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    signIn("t2");
    const { sent, fetch } = server([201, "t1"], [200]);
    const call = withWalletToken(fetch, KEY);
    await call(`${BASE}/sessions`, { method: "POST" });
    vi.setSystemTime(Date.now() + 23 * 3600 * 1000);
    await call(RUN);
    expect(sent).toEqual([null, "t2"]);
  });

  it("gives a 401 to the caller without a private key", async () => {
    const { sent, fetch } = server([401]);
    expect((await withWalletToken(fetch)(RUN)).status).toBe(401);
    expect(sent).toHaveLength(1);
  });

  it("drops a refused token without a private key", async () => {
    const { sent, fetch } = server([201, "t1"], [401], [200, "t2"], [200]);
    const call = withWalletToken(fetch);
    await call(`${BASE}/sessions`, { method: "POST" });
    expect((await call(RUN)).status).toBe(200);
    await call(RUN);
    expect(sent).toEqual([null, "t1", null, "t2"]);
  });

  /** Asks for a payment without a token and refuses a dead one, as the V2 routes do. */
  function v2Server(dead?: string) {
    const sent: (string | null)[] = [];
    const fetch = async (_input: RequestInfo | URL, init?: RequestInit) => {
      const token = new Headers(init?.headers).get(WALLET_TOKEN_HEADER);
      sent.push(token);
      if (init?.method === "POST") return new Response(null, { status: 201, headers: { [WALLET_TOKEN_HEADER]: "old" } });
      return new Response(null, { status: token === null ? 402 : token === dead ? 401 : 200 });
    };
    return { sent, fetch };
  }

  it.each(["no token", "due token", "dead token"])(
    "shares one sign-in between calls at the same time and none pays (%s)",
    async (start) => {
      vi.useFakeTimers({ toFake: ["Date"] });
      const plain = signIn("new");
      const call = withWalletToken(v2Server(start === "dead token" ? "old" : undefined).fetch, KEY);
      if (start !== "no token") await call(`${BASE}/sessions`, { method: "POST" });
      if (start === "due token") vi.setSystemTime(Date.now() + 23 * 3600 * 1000);
      const answers = await Promise.all(Array.from({ length: 5 }, () => call(RUN)));
      expect(answers.map((answer) => answer.status)).toEqual([200, 200, 200, 200, 200]);
      expect(plain).toHaveBeenCalledTimes(1);
    },
  );

  it("keeps the old token after a failed early renewal", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    signIn(undefined, "new");
    const { sent, fetch } = v2Server();
    const call = withWalletToken(fetch, KEY);
    await call(`${BASE}/sessions`, { method: "POST" });
    vi.setSystemTime(Date.now() + 23 * 3600 * 1000);
    await call(RUN);
    await call(RUN);
    vi.setSystemTime(Date.now() + 60 * 1000);
    await call(RUN);
    expect(sent).toEqual([null, "old", "old", "new"]);
  });
});
