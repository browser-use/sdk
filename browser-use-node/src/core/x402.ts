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
const RUN_PATH = /\/(sessions|tasks)\/[^/]/;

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

/** Get a wallet token for a signature, or undefined when the server gives none. Never pays. */
async function fetchWalletToken(privateKey: string, url: string): Promise<string | undefined> {
  const body = JSON.stringify(await signedWalletAuth(privateKey, TOKEN_ACTION));
  try {
    // The plain fetch: an x402 fetch would pay a 402 of a server without this route.
    const resp = await fetch(`${new URL(url).origin}/api/v3/x402/token`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      redirect: "manual",
      signal: AbortSignal.timeout(30_000),
    });
    await resp.body?.cancel();
    return resp.ok ? (resp.headers.get(WALLET_TOKEN_HEADER) ?? undefined) : undefined;
  } catch {
    return undefined;
  }
}

/** Keep the wallet token of paid responses and send it with calls on an existing run. */
export function withWalletToken(payingFetch: FetchLike, privateKey?: string): FetchLike {
  let token: string | undefined;
  let refreshAt = 0;
  const keep = (value: string | null | undefined) => {
    if (!value) return;
    token = value;
    refreshAt = Date.now() + TOKEN_REFRESH_MS;
  };
  let renewing: Promise<void> | undefined;
  /** Replace a due or refused token; calls that come meanwhile wait, or V2 would ask them to pay. */
  const renew = async (url: string, sent: string | undefined, refused: boolean) => {
    if (refused && token !== sent) return;
    renewing ??= (async () => {
      const fresh = privateKey ? await fetchWalletToken(privateKey, url) : undefined;
      if (fresh) return keep(fresh);
      // Only a refused token is dead: before that, the old one still works for an hour.
      if (refused) token = undefined;
      refreshAt = Date.now() + TOKEN_RETRY_MS;
    })().finally(() => {
      renewing = undefined;
    });
    await renewing;
  };
  return async (input, init) => {
    const url = String(input);
    const managed = RUN_PATH.test(new URL(url).pathname);
    const send = () =>
      payingFetch(
        input,
        managed && token
          ? { ...init, headers: { ...(init?.headers as Record<string, string>), [WALLET_TOKEN_HEADER]: token } }
          : init,
      );
    // A new process has no token of the run that it polls, and an old token ends after 24 hours.
    if (managed && privateKey && Date.now() >= refreshAt) await renew(url, token, false);
    const sent = token;
    let response = await send();
    // A 401 comes before the call runs, so a repeat is safe for stop and delete too.
    if (managed && response.status === 401) {
      await renew(url, sent, true);
      // Without a new token the call goes out as before, and V2 can ask for a payment.
      if (token !== sent) {
        await response.body?.cancel();
        response = await send();
      }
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
