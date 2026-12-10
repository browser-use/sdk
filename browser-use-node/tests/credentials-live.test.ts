import { readFileSync } from "node:fs";
import { createHash, randomUUID } from "node:crypto";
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

  it.each(["keyOfToday", "unrestrictedKey", "restrictedKey", "oauthClient"])(
    "gets an upload form that accepts the file with %s",
    async (kind) => {
      const client = clientOf(kind);
      const file = new Blob(["hello"], { type: "text/plain" });
      const browser = await client.browsers.create();
      try {
        const form = await client.browsers.uploadUrl(browser.id, {
          fileName: "hello.txt",
          contentType: "text/plain",
          sizeBytes: file.size,
        });
        expect(form.fileName).toMatch(/_hello\.txt$/);

        const body = new FormData();
        for (const [name, value] of Object.entries(form.fields)) body.append(name, value);
        body.append("file", file);
        expect((await fetch(form.url, { method: form.method, body })).ok).toBe(true);
      } finally {
        await client.browsers.stop(browser.id);
      }
    },
  );

  it.each(["restrictedKey", "oauthClient"])("reads the audit log by cursor and the file of a day with %s", async (kind) => {
    const client = clientOf(kind);
    const filter = { credentialId: env[`${kind}CredentialId`], type: ["api.request"], limit: 1 };
    // Each of these 2 operations writes its own request event, so a second page exists.
    await client.browsers.list();
    await client.profiles.list();

    const first = await client.auditEvents.list(filter);
    expect(first.items).toMatchObject([{ credentialId: filter.credentialId, type: "api.request" }]);
    expect(first.hasMore).toBe(true);
    const second = await client.auditEvents.list({ ...filter, cursor: first.nextCursor });
    expect(second.items).toMatchObject([{ credentialId: filter.credentialId, type: "api.request" }]);
    expect(second.items[0].id).not.toBe(first.items[0].id);

    const file = await client.auditEvents.export(env.auditExportDay);
    const bytes = Buffer.from(await (await fetch(file.url)).arrayBuffer());
    expect(createHash("sha256").update(bytes).digest("hex")).toBe(file.sha256);
    await expect(client.auditEvents.export("2000-01-01")).rejects.toMatchObject({ statusCode: 404 });
  });

  // No wildcard gives the permission audit:read, so a key with no restriction cannot read the audit log.
  it.each(["keyOfToday", "unrestrictedKey"])("gets 403 from the audit log with %s", async (kind) => {
    await expect(clientOf(kind).auditEvents.list()).rejects.toMatchObject({ statusCode: 403 });
  });
});
