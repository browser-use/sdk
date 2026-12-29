import { inspect } from "node:util";
import { expect, it } from "vitest";

import { HttpClient } from "../src/core/http.js";
import { AuditEvents, Browsers, Integrations, NetworkPolicies, Profiles, Runs, Sessions, Workspaces } from "../src/v4.js";

const SESSION_ID = "00000000-0000-0000-0000-000000000002";

// Request shaping the wire depends on: query renames, a null body field and the PUT verb.
// Plain path passthroughs are covered by vibe.test.ts's endpoint map.
it.each([
  {
    name: "integrations.list renames query params",
    call: (http: HttpClient) =>
      new Integrations(http).list({ limit: 5, search: "gmail", connectedOnly: true }),
    method: "GET",
    url: "/integrations?limit=5&search=gmail&connected_only=true",
    body: undefined,
  },
  {
    name: "sessions.update sends a null title to clear it",
    call: (http: HttpClient) => new Sessions(http).update(SESSION_ID, { title: null }),
    method: "PATCH",
    url: `/sessions/${SESSION_ID}`,
    body: '{"title":null}',
  },
  {
    name: "profiles.list passes camelCase query params",
    call: (http: HttpClient) => new Profiles(http).list({ pageSize: 5, pageNumber: 2 }),
    method: "GET",
    url: "/profiles?pageSize=5&pageNumber=2",
    body: undefined,
  },
  {
    name: "sessions.updateCostCap patches the cost-cap path",
    call: (http: HttpClient) => new Sessions(http).updateCostCap(SESSION_ID, { maxCostUsd: "2.50" }),
    method: "PATCH",
    url: `/sessions/${SESSION_ID}/cost-cap`,
    body: '{"maxCostUsd":"2.50"}',
  },
  {
    name: "sessions.updateShare uses PUT",
    call: (http: HttpClient) => new Sessions(http).updateShare(SESSION_ID, { isActive: false }),
    method: "PUT",
    url: `/sessions/${SESSION_ID}/share`,
    body: '{"isActive":false}',
  },
  {
    name: "networkPolicies.create uses the server default and forwards extra fields",
    call: (http: HttpClient) => new NetworkPolicies(http).create({ name: "Block ads", future: true }),
    method: "POST",
    url: "/network-policies",
    body: '{"name":"Block ads","future":true}',
  },
  {
    name: "networkPolicies.list passes page params",
    call: (http: HttpClient) => new NetworkPolicies(http).list({ pageSize: 5, pageNumber: 2 }),
    method: "GET",
    url: "/network-policies?pageSize=5&pageNumber=2",
    body: undefined,
  },
  {
    name: "networkPolicies.get reads the policy",
    call: (http: HttpClient) => new NetworkPolicies(http).get(SESSION_ID),
    method: "GET",
    url: `/network-policies/${SESSION_ID}`,
    body: undefined,
  },
  {
    name: "networkPolicies.update replaces the blocked domains",
    call: (http: HttpClient) => new NetworkPolicies(http).update(SESSION_ID, {
      block: { domains: [] },
      future: true,
    }),
    method: "PATCH",
    url: `/network-policies/${SESSION_ID}`,
    body: '{"block":{"domains":[]},"future":true}',
  },
  {
    name: "networkPolicies.delete deletes the policy",
    call: (http: HttpClient) => new NetworkPolicies(http).delete(SESSION_ID),
    method: "DELETE",
    url: `/network-policies/${SESSION_ID}`,
    body: undefined,
  },
  {
    name: "browsers.getProxy reads proxy settings",
    call: (http: HttpClient) => new Browsers(http).getProxy(SESSION_ID),
    method: "GET",
    url: `/browsers/${SESSION_ID}/proxy`,
    body: undefined,
  },
  {
    name: "browsers.updateProxy forwards custom proxy settings and extra fields",
    call: (http: HttpClient) => new Browsers(http).updateProxy(SESSION_ID, {
      mode: "custom",
      customProxy: { host: "proxy.example.com", port: 443, protocol: "https", caBundle: "pem" },
      future: true,
    }),
    method: "PATCH",
    url: `/browsers/${SESSION_ID}/proxy`,
    body: '{"mode":"custom","customProxy":{"host":"proxy.example.com","port":443,"protocol":"https","caBundle":"pem"},"future":true}',
  },
  {
    name: "sessions.compact posts without a body",
    call: (http: HttpClient) => new Sessions(http).compact(SESSION_ID),
    method: "POST",
    url: `/sessions/${SESSION_ID}/compact`,
    body: undefined,
  },
  {
    name: "sessions.sendMessage can confirm without sending text or interrupt",
    call: (http: HttpClient) => new Sessions(http).sendMessage(SESSION_ID, { confirmInputId: 7 }),
    method: "POST",
    url: `/sessions/${SESSION_ID}/queue`,
    body: '{"confirmInputId":7}',
  },
  {
    name: "runs.list repeats metadata query terms",
    call: (http: HttpClient) => new Runs(http).list({ metadata: ["flow", "source=api"] }),
    method: "GET",
    url: "/runs?metadata=flow&metadata=source%3Dapi",
    body: undefined,
  },
  {
    name: "runs.addSecureTokens posts the secrets to the run",
    call: (http: HttpClient) =>
      new Runs(http).addSecureTokens(SESSION_ID, { secureTokens: [{ source: { type: "secureLink", id: SESSION_ID } }] }),
    method: "POST",
    url: `/runs/${SESSION_ID}/secure-tokens`,
    body: `{"secureTokens":[{"source":{"type":"secureLink","id":"${SESSION_ID}"}}]}`,
  },
  {
    name: "browsers.addSecureTokens posts the secrets to the browser",
    call: (http: HttpClient) =>
      new Browsers(http).addSecureTokens(SESSION_ID, { secureTokens: [{ source: { type: "secureLink", id: SESSION_ID } }] }),
    method: "POST",
    url: `/browsers/${SESSION_ID}/secure-tokens`,
    body: `{"secureTokens":[{"source":{"type":"secureLink","id":"${SESSION_ID}"}}]}`,
  },
  {
    name: "browsers.liveLink posts the life and the mode",
    call: (http: HttpClient) => new Browsers(http).liveLink(SESSION_ID, { ttlSeconds: 120, mode: "view" }),
    method: "POST",
    url: `/browsers/${SESSION_ID}/live-links`,
    body: '{"ttlSeconds":120,"mode":"view"}',
  },
  {
    name: "workspaces.list passes page params",
    call: (http: HttpClient) => new Workspaces(http).list({ pageSize: 5, pageNumber: 2 }),
    method: "GET",
    url: "/workspaces?pageSize=5&pageNumber=2",
    body: undefined,
  },
  {
    name: "sessions.createShare sends the life of the link",
    call: (http: HttpClient) => new Sessions(http).createShare(SESSION_ID, { ttlSeconds: 3600 }),
    method: "POST",
    url: `/sessions/${SESSION_ID}/share`,
    body: '{"ttlSeconds":3600}',
  },
  {
    name: "browsers.uploadUrl posts the file facts and extra fields",
    call: (http: HttpClient) => new Browsers(http).uploadUrl(SESSION_ID, {
      fileName: "report.pdf",
      contentType: "application/pdf",
      sizeBytes: 1024,
      future: true,
    }),
    method: "POST",
    url: `/browsers/${SESSION_ID}/files`,
    body: '{"fileName":"report.pdf","contentType":"application/pdf","sizeBytes":1024,"future":true}',
  },
  {
    name: "auditEvents.list repeats the type filter and passes the other filters",
    call: (http: HttpClient) => new AuditEvents(http).list({
      limit: 2,
      cursor: "7.00000000-0000-0000-0000-000000000002",
      credentialId: SESSION_ID,
      type: ["api.request", "api.result"],
      from: "2026-01-01T00:00:00Z",
    }),
    method: "GET",
    url: `/audit-events?limit=2&cursor=7.00000000-0000-0000-0000-000000000002&credentialId=${SESSION_ID}&type=api.request&type=api.result&from=2026-01-01T00%3A00%3A00Z`,
    body: undefined,
  },
  {
    name: "auditEvents.export asks for the file of the day",
    call: (http: HttpClient) => new AuditEvents(http).export("2026-01-01"),
    method: "GET",
    url: "/audit-events/exports?day=2026-01-01",
    body: undefined,
  },
  {
    name: "sessions.createShare posts without a body by default",
    call: (http: HttpClient) => new Sessions(http).createShare(SESSION_ID),
    method: "POST",
    url: `/sessions/${SESSION_ID}/share`,
    body: undefined,
  },
])("v4 request shaping: $name", async ({ call, method, url, body }) => {
  const seen: { method?: string; url?: string; body?: unknown } = {};
  const http = new HttpClient({
    apiKey: "test",
    baseUrl: "https://api.example.com",
    fetch: async (input, init) => {
      seen.method = init?.method;
      seen.url = String(input);
      seen.body = init?.body;
      return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
    },
  });

  await call(http);

  expect(seen).toEqual({ method, url: `https://api.example.com${url}`, body });
});

function recordingHttp(reply: unknown) {
  const seen: { method?: string; url?: string; headers?: Record<string, string>; body?: unknown } = {};
  const http = new HttpClient({
    apiKey: "test",
    baseUrl: "https://api.example.com",
    fetch: async (input, init) => {
      seen.method = init?.method;
      seen.url = String(input);
      seen.headers = { ...(init?.headers as Record<string, string>) };
      seen.body = init?.body;
      return new Response(JSON.stringify(reply), { status: 201 });
    },
  });
  return { http, seen };
}

it("browsers.create sends the caller's Idempotency-Key, and a new one for each call without it", async () => {
  const { http, seen } = recordingHttp({});
  const browsers = new Browsers(http);

  await browsers.create({}, { idempotencyKey: "order-17" });
  expect(seen.headers?.["Idempotency-Key"]).toBe("order-17");

  await browsers.create();
  const first = seen.headers?.["Idempotency-Key"];
  await browsers.create({}, { idempotencyKey: "" });
  expect(first).toMatch(/^[0-9a-f-]{36}$/);
  expect(seen.headers?.["Idempotency-Key"]).toMatch(/^[0-9a-f-]{36}$/);
  expect(seen.headers?.["Idempotency-Key"]).not.toBe(first);
});

const MINTED = { token: "bucdp_ticket", cdpBaseUrl: "https://abc.cdp.example.com", expiresAt: "2026-01-01T00:01:00Z" };

it("browsers.connect mints a token and returns the WebSocket URL and the bearer header", async () => {
  const { http, seen } = recordingHttp(MINTED);

  const connection = await new Browsers(http).connect(SESSION_ID, { ttlSeconds: 120 });

  expect(seen.method).toBe("POST");
  expect(seen.url).toBe(`https://api.example.com/browsers/${SESSION_ID}/access-tokens`);
  expect(seen.body).toBe('{"ttlSeconds":120}');
  // A ticket mint refuses an Idempotency-Key with 422.
  expect(seen.headers).not.toHaveProperty("Idempotency-Key");
  expect(connection).toEqual({
    url: "wss://abc.cdp.example.com",
    headers: { Authorization: "Bearer bucdp_ticket" },
    token: "bucdp_ticket",
    expiresAt: MINTED.expiresAt,
  });
  expect(inspect(connection)).not.toContain("bucdp_ticket");
});

it.each([
  {
    name: "accessTokens lists the tokens",
    call: (browsers: Browsers) => browsers.accessTokens(SESSION_ID),
    method: "GET",
    path: "/access-tokens",
    reply: { items: [{ id: "tok_1", kind: "ticket", scopes: ["browser:write"] }] },
  },
  {
    name: "revokeAccessToken deletes the token",
    call: (browsers: Browsers) => browsers.revokeAccessToken(SESSION_ID, "tok_1"),
    method: "DELETE",
    path: "/access-tokens/tok_1",
    reply: { effectiveBy: "2026-01-01T00:00:05Z" },
  },
  {
    name: "revokeAllAccessTokens posts no body",
    call: (browsers: Browsers) => browsers.revokeAllAccessTokens(SESSION_ID),
    method: "POST",
    path: "/access-tokens/revoke-all",
    reply: { effectiveBy: null },
  },
  {
    name: "accessEvents passes the cursor and the limit",
    call: (browsers: Browsers) => browsers.accessEvents(SESSION_ID, { cursor: "c1", limit: 2 }),
    method: "GET",
    path: "/access-events?cursor=c1&limit=2",
    reply: { items: [{ id: "evt_1", type: "browser.token.created" }], nextCursor: null, hasMore: false },
  },
])("browsers.$name and returns the answer", async ({ call, method, path, reply }) => {
  const { http, seen } = recordingHttp(reply);

  const answer = await call(new Browsers(http));

  expect(seen.method).toBe(method);
  expect(seen.url).toBe(`https://api.example.com/browsers/${SESSION_ID}${path}`);
  expect(seen.body).toBeUndefined();
  expect(answer).toEqual(reply);
});

it("browsers.connectOverCDP gives Playwright the URL and the headers of a new token", async () => {
  const { http, seen } = recordingHttp(MINTED);
  const calls: unknown[] = [];
  const chromium = {
    connectOverCDP: async (url: string, options?: { headers?: Record<string, string> }) => {
      calls.push([url, options]);
      return "browser";
    },
  };

  expect(await new Browsers(http).connectOverCDP(chromium, SESSION_ID, { ttlSeconds: undefined })).toBe("browser");
  expect(seen.body).toBe('{"ttlSeconds":60}');
  expect(calls).toEqual([["wss://abc.cdp.example.com", { headers: { Authorization: "Bearer bucdp_ticket" } }]]);
});
