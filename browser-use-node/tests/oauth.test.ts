import { createPublicKey, generateKeyPairSync, verify, constants } from "node:crypto";
import type { KeyObject } from "node:crypto";
import { inspect } from "node:util";
import { afterEach, describe, expect, it, vi } from "vitest";

import { OAuthClientCredentials } from "../src/core/oauth.js";
import { BrowserUse } from "../src/v4.js";

const ISSUER = "https://auth.example.com";
const CLIENT_ID = "boc_0123456789abcdef0123456789abcdef";

function decode(part: string): Record<string, unknown> {
  return JSON.parse(Buffer.from(part, "base64url").toString());
}

/** Replace fetch with a token endpoint that records each form and answers with the given life. */
function tokenEndpoint(expiresIn: number) {
  const forms: URLSearchParams[] = [];
  const apiHeaders: Record<string, string>[] = [];
  vi.stubGlobal("fetch", async (input: string, init: RequestInit) => {
    if (input === `${ISSUER}/oauth/token`) {
      forms.push(new URLSearchParams(init.body as string));
      return Response.json({ access_token: `token-${forms.length}`, token_type: "Bearer", expires_in: expiresIn });
    }
    apiHeaders.push({ ...(init.headers as Record<string, string>) });
    return Response.json({ items: [], totalItems: 0, pageNumber: 1, pageSize: 10 });
  });
  return { forms, apiHeaders };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("OAuthClientCredentials", () => {
  const ec = generateKeyPairSync("ec", { namedCurve: "P-256" });
  const ed = generateKeyPairSync("ed25519");
  const rsa = generateKeyPairSync("rsa", { modulusLength: 2048 });
  const pem = (key: KeyObject) => key.export({ type: "pkcs8", format: "pem" }) as string;

  it.each([
    { alg: "ES256", privateKey: pem(ec.privateKey), check: (data: Buffer, sig: Buffer) => verify("sha256", data, { key: ec.publicKey, dsaEncoding: "ieee-p1363" }, sig) },
    { alg: "EdDSA", privateKey: pem(ed.privateKey), check: (data: Buffer, sig: Buffer) => verify(null, data, ed.publicKey, sig) },
    { alg: "PS256", privateKey: pem(rsa.privateKey), check: (data: Buffer, sig: Buffer) => verify("sha256", data, { key: rsa.publicKey, padding: constants.RSA_PKCS1_PSS_PADDING, saltLength: 32 }, sig) },
    { alg: "ES256", privateKey: ec.privateKey.export({ format: "jwk" }) as Record<string, unknown>, check: (data: Buffer, sig: Buffer) => verify("sha256", data, { key: createPublicKey(ec.privateKey), dsaEncoding: "ieee-p1363" }, sig) },
  ])("signs a $alg client assertion that the token endpoint accepts", async ({ alg, privateKey, check }) => {
    const { forms } = tokenEndpoint(900);
    const before = Math.floor(Date.now() / 1000);

    const token = await new OAuthClientCredentials({ clientId: CLIENT_ID, privateKey, issuer: `${ISSUER}/`, scope: ["browsers:create", "browsers:stop"] }).token();

    expect(token).toBe("token-1");
    expect(Object.fromEntries(forms[0])).toMatchObject({
      grant_type: "client_credentials",
      client_assertion_type: "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
      scope: "browsers:create browsers:stop",
    });
    const [header, claims, signature] = forms[0].get("client_assertion")!.split(".");
    expect(decode(header)).toEqual({ alg, typ: "client-authentication+jwt" });
    const body = decode(claims);
    expect(body).toMatchObject({ iss: CLIENT_ID, sub: CLIENT_ID, aud: ISSUER });
    expect(body.iat).toBeGreaterThanOrEqual(before);
    // The token endpoint refuses an exp of more than 60 seconds after its own now.
    expect((body.exp as number) - (body.iat as number)).toBe(30);
    expect(body.jti).toEqual(expect.any(String));
    expect(check(Buffer.from(`${header}.${claims}`), Buffer.from(signature, "base64url"))).toBe(true);
  });

  it("caches the token and gets a new one 60 seconds before the end", async () => {
    vi.useFakeTimers();
    const { forms } = tokenEndpoint(900);
    const auth = new OAuthClientCredentials({ clientId: CLIENT_ID, privateKey: pem(ec.privateKey), issuer: ISSUER });

    expect(await Promise.all([auth.token(), auth.token()])).toEqual(["token-1", "token-1"]);
    vi.advanceTimersByTime(839_000);
    expect(await auth.token()).toBe("token-1");
    vi.advanceTimersByTime(1_000);
    expect(await auth.token()).toBe("token-2");

    expect(forms).toHaveLength(2);
    const jti = forms.map((form) => decode(form.get("client_assertion")!.split(".")[1]).jti);
    expect(jti[0]).not.toBe(jti[1]);
  });

  it("reports the error of the token endpoint", async () => {
    vi.stubGlobal("fetch", async () =>
      Response.json({ error: "invalid_client", error_description: "The client was revoked." }, { status: 401 }),
    );
    const auth = new OAuthClientCredentials({ clientId: CLIENT_ID, privateKey: pem(ec.privateKey), issuer: ISSUER });

    await expect(auth.token()).rejects.toMatchObject({
      statusCode: 401,
      message: "OAuth token request failed: invalid_client: The client was revoked.",
      recovery: { fix: expect.stringContaining("check the client and signing key") },
    });
  });

  it("refuses a key that no permitted algorithm can use", () => {
    const p384 = generateKeyPairSync("ec", { namedCurve: "P-384" });
    const auth = new OAuthClientCredentials({ clientId: CLIENT_ID, privateKey: pem(p384.privateKey), issuer: ISSUER });

    return expect(auth.token()).rejects.toThrow("EC P-256");
  });

  it("makes the v4 client send the access token and no API key", async () => {
    vi.stubEnv("BROWSER_USE_API_KEY", "bu_env_key");
    const { apiHeaders } = tokenEndpoint(900);
    const client = new BrowserUse({
      auth: new OAuthClientCredentials({ clientId: CLIENT_ID, privateKey: pem(ec.privateKey), issuer: ISSUER }),
      baseUrl: "https://api.example.com/api/v4",
    });

    await client.browsers.list();
    vi.unstubAllEnvs();

    expect(apiHeaders).toEqual([{ Authorization: "Bearer token-1" }]);
  });

  it("keeps the private key, the access token, and the API key out of a print of the client", async () => {
    tokenEndpoint(900);
    const client = new BrowserUse({
      auth: new OAuthClientCredentials({ clientId: CLIENT_ID, privateKey: pem(ec.privateKey), issuer: ISSUER }),
    });
    await client.browsers.list();
    const withKey = new BrowserUse({ apiKey: "bu_secret_key" });

    const printed = [client, withKey].map((each) => inspect(each, { depth: 10 }) + JSON.stringify(each)).join();

    expect(printed).not.toContain("PRIVATE KEY");
    expect(printed).not.toContain("token-1");
    expect(printed).not.toContain("bu_secret_key");
  });

  it("asks for a new token after the API refuses the cached one", async () => {
    const tokens: string[] = [];
    let issued = 0;
    vi.stubGlobal("fetch", async (input: string, init: RequestInit) => {
      if (input === `${ISSUER}/oauth/token`) {
        return Response.json({ access_token: `token-${++issued}`, token_type: "Bearer", expires_in: 900 });
      }
      tokens.push((init.headers as Record<string, string>).Authorization);
      return tokens.length === 1 ? Response.json({ detail: "Invalid token" }, { status: 401 }) : Response.json({});
    });
    const auth = new OAuthClientCredentials({ clientId: CLIENT_ID, privateKey: pem(ec.privateKey), issuer: ISSUER });
    const client = new BrowserUse({ auth });

    await expect(client.browsers.list()).rejects.toMatchObject({ statusCode: 401 });
    await client.browsers.list();
    // A late 401 for the first token keeps the second one.
    auth.invalidate("token-1");
    await client.browsers.list();

    expect(tokens).toEqual(["Bearer token-1", "Bearer token-2", "Bearer token-2"]);
  });

  it("refuses an issuer and an API URL that would send a token in clear text", () => {
    const options = { clientId: CLIENT_ID, privateKey: pem(ec.privateKey) };

    expect(() => new OAuthClientCredentials({ ...options, issuer: "http://auth.example.com" })).toThrow("https");
    expect(() => new OAuthClientCredentials({ ...options, issuer: "ftp://localhost" })).toThrow("https");
    const local = new OAuthClientCredentials({ ...options, issuer: "http://127.0.0.1:8080" });
    expect(() => new BrowserUse({ auth: local, baseUrl: "http://api.example.com/api/v4" })).toThrow("https");
    expect(() => new BrowserUse({ auth: local, baseUrl: "http://localhost:8000/api/v4" })).not.toThrow();
  });
});
