/**
 * Helpers for the optional x402 (pay-per-request) integration.
 *
 * x402 is an HTTP payment protocol: instead of an API key, requests are
 * authenticated by signing a small USDC payment. See the docs at
 * `cloud/guides/x402` and https://www.x402.org for details.
 *
 * The peer deps `@x402/fetch`, `@x402/evm`, and `viem` are optional. They are
 * imported lazily so users who only use API-key auth never pay the cost.
 */

import { BrowserUseError } from "./errors.js";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type X402Client = any;
export type FetchLike = (
  input: RequestInfo | URL,
  init?: RequestInit,
) => Promise<Response>;

export const X402_BASE_URL_DEFAULT = "https://x402.api.browser-use.com/api/v3";
export const X402_BASE_URL_DEFAULT_V2 = "https://x402.api.browser-use.com/api/v2";
export const X402_BALANCE_BASE_URL_DEFAULT = "https://api.browser-use.com/api/v3";

const USDC_ATOMIC_UNITS_PER_DOLLAR = 1_000_000;

/** Each paid response carries it; sent back, it makes polls, stop and delete free for that wallet. */
export const WALLET_TOKEN_HEADER = "X-Browser-Use-Wallet-Token";
const BALANCE_ACTION = "read credit balance";
const TOKEN_ACTION = "manage sessions for 24 hours";
/** One hour before the token ends. */
const TOKEN_REFRESH_MS = 23 * 3600 * 1000;
const TOKEN_RETRY_MS = 60 * 1000;
/** The calls that the server makes free with a token. All others on a run, such as files, stay paid calls. */
const FREE_WITH_TOKEN =
  /^(GET .*\/(sessions\/[^/]+(\/messages)?|tasks\/[^/]+(\/status|\/logs)?)|POST .*\/sessions\/[^/]+\/stop|PATCH .*\/(sessions|tasks)\/[^/]+|DELETE .*\/sessions\/[^/]+)$/;
const TOKEN_NEEDED =
  "This call needs the token of the wallet that paid for the run, and the SDK has none that the server takes. " +
  "Nothing was charged. With your own x402 client, make a paid request first, such as a new run.";

export interface X402WalletBalance {
  wallet: string;
  project_id: string;
  total_credits_usd: number;
  additional_credits_usd: number;
}

function paymentAmount(requirement: unknown): bigint | null {
  if (!requirement || typeof requirement !== "object") return null;
  const fields = requirement as Record<string, unknown>;
  const amount = fields.amount ?? fields.maxAmountRequired;
  if (typeof amount !== "string" && typeof amount !== "number" && typeof amount !== "bigint") {
    return null;
  }
  try {
    return BigInt(amount);
  } catch {
    return null;
  }
}

function maxPaymentAtomicUnits(maxPaymentUsd: number): bigint {
  if (!Number.isFinite(maxPaymentUsd) || maxPaymentUsd <= 0) {
    throw new RangeError("x402MaxPaymentUsd must be a positive finite number.");
  }
  // toPrecision drops binary representation error (0.000249 * 1e6 = 248.99999999999997) before flooring.
  const atomicUnits = Math.floor(
    Number((maxPaymentUsd * USDC_ATOMIC_UNITS_PER_DOLLAR).toPrecision(15)),
  );
  if (!Number.isSafeInteger(atomicUnits) || atomicUnits < 1) {
    throw new RangeError("x402MaxPaymentUsd must resolve to at least one USDC atomic unit.");
  }
  return BigInt(atomicUnits);
}

/** Add a hard USD ceiling to an x402 client. */
export function applyX402MaxPaymentUsd(
  client: X402Client,
  maxPaymentUsd: number,
): X402Client {
  if (typeof client?.registerPolicy !== "function") {
    throw new TypeError("The supplied x402 client does not support payment policies.");
  }
  const maxAtomicUnits = maxPaymentAtomicUnits(maxPaymentUsd);
  client.registerPolicy((_version: number, requirements: unknown[]) =>
    requirements.filter((requirement) => {
      const amount = paymentAmount(requirement);
      return amount !== null && amount <= maxAtomicUnits;
    }),
  );
  return client;
}

function buildWalletAuthMessage(
  address: string,
  issuedAt: string,
  nonce: string,
  action: string,
): string {
  return (
    "Browser Use x402 wallet authentication\n" +
    `Action: ${action}\n` +
    `Wallet: ${address}\n` +
    `Issued At: ${issuedAt}\n` +
    `Nonce: ${nonce}`
  );
}

/** Sign the wallet message for one action; no funds move. */
async function signedWalletAuth(
  privateKey: string,
  action: string,
): Promise<{ address: string; issued_at: string; nonce: string; signature: string }> {
  let viem;
  try {
    // @ts-ignore - optional peer dep, may not be installed
    viem = await import("viem/accounts");
  } catch {
    throw new Error(MISSING_X402);
  }
  const key = privateKey.startsWith("0x") ? privateKey : `0x${privateKey}`;
  const account = viem.privateKeyToAccount(key as `0x${string}`);
  const issuedAt = new Date().toISOString();
  const nonce = crypto.randomUUID().replace(/-/g, "");
  const message = buildWalletAuthMessage(account.address, issuedAt, nonce, action);
  const signature = await account.signMessage({ message });
  return { address: account.address, issued_at: issuedAt, nonce, signature };
}

/** How one sign-in ended; without a token, either the server gives none or it failed. */
interface SignIn {
  token?: string;
  /** False when the server has no token route: only then may a call on an existing run pay. */
  offered: boolean;
  error?: Error;
  endedAt?: number;
}

/** Get a wallet token for a signature, or without a key only ask if the server gives tokens. Never pays. */
async function fetchWalletToken(privateKey: string | undefined, url: string, timeout: number): Promise<SignIn> {
  const failed = "The wallet sign-in failed, so the call did not run and nothing was charged.";
  const unsigned = { address: "", issued_at: "", nonce: "", signature: "" };
  // A 404 is a wallet without a payment or a server without tokens; an unsigned call tells which one.
  const bodies = privateKey ? [await signedWalletAuth(privateKey, TOKEN_ACTION), unsigned] : [unsigned];
  // Half the time of a call, so a call that needs no token can still finish after a sign-in that hangs.
  const signal = AbortSignal.timeout(timeout / 2);
  for (const body of bodies) {
    let status: number;
    let detail: unknown;
    try {
      // The plain fetch: an x402 fetch would pay a 402 of a server without this route.
      const resp = await fetch(`${new URL(url).origin}/api/v3/x402/token`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        redirect: "manual",
        signal,
      });
      const token = resp.headers.get(WALLET_TOKEN_HEADER);
      detail = await resp.json().catch(() => undefined);
      if (resp.ok && token) return { token, offered: true };
      status = resp.status;
    } catch (cause) {
      return { offered: true, error: new Error(`${failed} ${String(cause)}`, { cause }) };
    }
    if (status === 404 && body !== unsigned) continue;
    if (status === 402 || status === 404) return { offered: false };
    if (body === unsigned && (status === 401 || status === 422)) return { offered: true };
    const reason = (detail as { detail?: unknown } | undefined)?.detail;
    const message = typeof reason === "string" ? `${failed} ${reason}` : failed;
    return { offered: true, error: new BrowserUseError(status, message, detail) };
  }
  throw new Error("Unreachable: the unsigned call always returns");
}

/** Wait for shared work, but only as long as this caller waits. */
function untilAborted<T>(work: Promise<T>, signal: AbortSignal | null | undefined): Promise<T> {
  if (!signal) return work;
  return new Promise<T>((resolve, reject) => {
    const abort = () => reject(signal.reason);
    if (signal.aborted) abort();
    signal.addEventListener("abort", abort, { once: true });
    work.then(resolve, reject).finally(() => signal.removeEventListener("abort", abort));
  });
}

/**
 * Keep the wallet token of paid responses and send it with calls on an existing run.
 *
 * Such a call never pays when the server gives tokens: it goes out with `plainFetch`, and with
 * `payingFetch` only after the server showed that it has no token route.
 */
export function withWalletToken(
  payingFetch: FetchLike,
  plainFetch: FetchLike,
  privateKey?: string,
  timeout = 30_000,
): FetchLike {
  let token: string | undefined;
  let refreshAt = 0;
  let last: SignIn = { offered: true };
  let running: Promise<SignIn> | undefined;
  const keep = (value: string | null | undefined) => {
    if (!value) return;
    token = value;
    refreshAt = Date.now() + TOKEN_REFRESH_MS;
  };
  /** Sign in once for all calls that wait; a call never waits for a second failure. */
  const signIn = (url: string, started: number, signal: AbortSignal | null | undefined): Promise<SignIn> => {
    if (!last.token && last.endedAt !== undefined && last.endedAt >= started) return Promise.resolve(last);
    running ??= fetchWalletToken(privateKey, url, timeout)
      .then((result) => {
        keep(result.token);
        const now = performance.now();
        if (!result.token && refreshAt <= Date.now()) refreshAt = Date.now() + TOKEN_RETRY_MS;
        return (last = { ...result, endedAt: now });
      })
      .finally(() => {
        running = undefined;
      });
    return untilAborted(running, signal);
  };
  return async (input, init) => {
    const url = String(input);
    if (!FREE_WITH_TOKEN.test(`${(init?.method ?? "GET").toUpperCase()} ${new URL(url).pathname}`)) {
      const response = await payingFetch(input, init);
      keep(response.headers.get(WALLET_TOKEN_HEADER));
      return response;
    }
    const send = (value: string | undefined) =>
      plainFetch(
        input,
        value
          ? { ...init, headers: { ...(init?.headers as Record<string, string>), [WALLET_TOKEN_HEADER]: value } }
          : init,
      );
    const signal = init?.signal;
    const started = performance.now();
    const otherToken = async (refused: string | undefined): Promise<SignIn> =>
      token && token !== refused ? { token, offered: true } : signIn(url, started, signal);
    // A new process has no token of the run that it polls, and an old token ends after 24 hours.
    // A failure does not matter yet: the server may take the old token, or none on V3.
    if (privateKey && Date.now() >= refreshAt) await signIn(url, started, signal);
    const sent = token;
    let response = await send(sent);
    let result: SignIn;
    if (response.status === 401) {
      // An own signer cannot sign in, but another call can have brought a new token.
      result = privateKey || token !== sent ? await otherToken(sent) : { offered: true };
      if (!result.token) {
        // A paid call can have brought a newer token in the meantime.
        if (token === sent) token = undefined;
        return response;
      }
    } else if (response.status === 402) {
      result = await otherToken(sent);
      if (result.error) {
        await response.body?.cancel();
        throw result.error;
      }
    } else {
      keep(response.headers.get(WALLET_TOKEN_HEADER));
      return response;
    }
    // A 401 or 402 comes before the call runs, so a repeat is safe for stop and delete too.
    if (result.token || !result.offered) {
      await response.body?.cancel();
      response = result.token ? await send(result.token) : await payingFetch(input, init);
    }
    if (response.status === 402 && result.offered) {
      await response.body?.cancel();
      throw new BrowserUseError(402, TOKEN_NEEDED);
    }
    keep(response.headers.get(WALLET_TOKEN_HEADER));
    return response;
  };
}

/**
 * Read a wallet-derived project's credit balance
 *
 * Authenticates with an off-chain wallet signature (EIP-191): signs a
 * message proving control of the address; the server resolves the wallet to its
 * project and returns the balance
 */
export async function getWalletBalance(
  privateKey: `0x${string}` | string,
  opts: { baseUrl?: string; extra?: Record<string, unknown> } = {},
): Promise<X402WalletBalance> {
  const body = await signedWalletAuth(privateKey, BALANCE_ACTION);
  const baseUrl = (opts.baseUrl ?? X402_BALANCE_BASE_URL_DEFAULT).replace(/\/$/, "");
  const resp = await fetch(`${baseUrl}/x402/balance`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...body, ...opts.extra }),
  });
  if (!resp.ok) {
    throw new Error(`x402 balance check failed: ${resp.status} ${await resp.text()}`);
  }
  return (await resp.json()) as X402WalletBalance;
}

const MISSING_X402 =
  "x402 mode requires the optional peer deps. Install them with: " +
  "npm install @x402/fetch @x402/evm viem  " +
  "(or the equivalent for pnpm/yarn).";

/** Build a ready-to-use x402 client from an EVM private key (`0x...`). */
export async function x402ClientFromPrivateKey(
  privateKey: `0x${string}` | string,
  maxPaymentUsd = 1,
): Promise<X402Client> {
  let viem;
  let fetchPkg;
  let evmPkg;
  try {
    // @ts-ignore - optional peer dep, may not be installed
    viem = await import("viem/accounts");
    // @ts-ignore - optional peer dep, may not be installed
    fetchPkg = await import("@x402/fetch");
    // @ts-ignore - optional peer dep, may not be installed
    evmPkg = await import("@x402/evm");
  } catch (e) {
    throw new Error(MISSING_X402);
  }

  const key = privateKey.startsWith("0x") ? privateKey : `0x${privateKey}`;
  const signer = viem.privateKeyToAccount(key as `0x${string}`);
  const client = new fetchPkg.x402Client();
  client.register("eip155:*", new evmPkg.ExactEvmScheme(signer));
  return applyX402MaxPaymentUsd(client, maxPaymentUsd);
}

/** Wrap a fetch with x402 payment handling. */
export async function wrapFetchWithX402(
  fetch: FetchLike,
  x402Client: X402Client,
): Promise<FetchLike> {
  let fetchPkg;
  try {
    // @ts-ignore - optional peer dep, may not be installed
    fetchPkg = await import("@x402/fetch");
  } catch (e) {
    throw new Error(MISSING_X402);
  }
  return fetchPkg.wrapFetchWithPayment(fetch, x402Client);
}
