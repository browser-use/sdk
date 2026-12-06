import { readFileSync } from "node:fs";
import { randomUUID } from "node:crypto";
import { describe, expect, it } from "vitest";

import { BrowserUse, OAuthClientCredentials } from "../src/v4.js";
import type { BrowserConnection } from "../src/v4.js";

// Run: CREDENTIAL_HARNESS_ENV=<env.json of the harness> NODE_EXTRA_CA_CERTS=<its ca.pem> pnpm vitest run tests/credentials-live.test.ts
const envPath = process.env.CREDENTIAL_HARNESS_ENV;
const env = envPath ? JSON.parse(readFileSync(envPath, "utf8")) : {};

function clientOf(kind: string): BrowserUse {
  if (kind !== "oauthClient") return new BrowserUse({ apiKey: env[kind], baseUrl: env.apiBaseUrl });
  const auth = new OAuthClientCredentials({
    clientId: env.oauthClientId,
    privateKey: readFileSync(env.oauthClientPrivateKeyPem, "utf8"),
    issuer: env.issuer,
  });
  return new BrowserUse({ auth, baseUrl: env.apiBaseUrl });
}

/** Open one CDP connection with the token in the URL, and ask for the browser version. */
function browserVersion(connection: BrowserConnection): Promise<string> {
  return new Promise((resolve, reject) => {
    const socket = new WebSocket(`${connection.url}?token=${connection.token}`);
    socket.onopen = () => socket.send(JSON.stringify({ id: 1, method: "Browser.getVersion" }));
    socket.onmessage = (event) => {
      socket.close();
      resolve(JSON.parse(String(event.data)).result.product);
    };
    socket.onerror = () => reject(new Error("connection refused"));
  });
}

describe.skipIf(!envPath)("browser flow against a local Go stack", () => {
  it.each([
    { kind: "keyOfToday", restricted: false },
    { kind: "unrestrictedKey", restricted: false },
    { kind: "restrictedKey", restricted: true },
    { kind: "oauthClient", restricted: true },
  ])("creates, connects with a ticket, and stops with $kind", async ({ kind, restricted }) => {
    const client = clientOf(kind);
    const idempotencyKey = randomUUID();
    const browser = await client.browsers.create({}, { idempotencyKey });
    try {
      if (restricted) {
        // A restricted credential gets no bearer URL, and a repeat of its create returns the first browser.
        expect(browser).toMatchObject({ cdpUrl: null, liveUrl: null, cdpBaseUrl: expect.any(String) });
        expect((await client.browsers.create({}, { idempotencyKey })).id).toBe(browser.id);
      } else {
        expect(browser.cdpUrl).toEqual(expect.any(String));
      }

      const connection = await client.browsers.connect(browser.id);
      expect(connection.url).toMatch(/^wss:\/\/[^?]+$/);
      expect(connection.headers.Authorization).toBe(`Bearer ${connection.token}`);
      expect(await browserVersion(connection)).toEqual(expect.any(String));

      // A ticket opens exactly 1 connection.
      if (restricted) await expect(browserVersion(connection)).rejects.toThrow("connection refused");
    } finally {
      expect((await client.browsers.stop(browser.id)).status).toBe("stopped");
    }
  });
});
