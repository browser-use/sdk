import { BrowserUseError } from "./errors.js";
import type { TokenProvider } from "./http.js";

const DEFAULT_ISSUER = "https://auth.browser-use.com";
const ASSERTION_TYPE = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer";
/** The token endpoint refuses an `exp` above 60 s, so 30 s leaves room for clock skew in both directions. */
const ASSERTION_LIFE_SECONDS = 30;
const REFRESH_BEFORE_END_MS = 60_000;
const TOKEN_REQUEST_TIMEOUT_MS = 30_000;

export interface OAuthClientCredentialsOptions {
  /** Client ID of the OAuth client, such as `boc_…`. */
  clientId: string;
  /** Private key of the client: PEM text (PKCS#8 or SEC1) or a JWK object. */
  privateKey: string | Record<string, unknown>;
  /** Issuer of the region: `https://auth.browser-use.com` (default) or `https://auth.eu.browser-use.com`. */
  issuer?: string;
  /** Permissions to request; the default is each permission of the client. */
  scope?: string[];
}

/** OAuth 2.0 client credentials with `private_key_jwt`: signs the assertion, caches the token, and renews it 60 seconds before its end. */
export class OAuthClientCredentials implements TokenProvider {
  private readonly issuer: string;
  private accessToken: string | undefined;
  private refreshAt = 0;
  private pending: Promise<string> | undefined;

  constructor(private readonly options: OAuthClientCredentialsOptions) {
    let issuer = options.issuer ?? DEFAULT_ISSUER;
    while (issuer.endsWith("/")) issuer = issuer.slice(0, -1);
    this.issuer = issuer;
  }

  /** Return a valid access token, from the cache when it has more than 60 seconds left. */
  token(): Promise<string> {
    if (this.accessToken !== undefined && Date.now() < this.refreshAt) {
      return Promise.resolve(this.accessToken);
    }
    // Concurrent requests share one token request.
    this.pending ??= this.fetchToken().finally(() => {
      this.pending = undefined;
    });
    return this.pending;
  }

  private async fetchToken(): Promise<string> {
    const form = new URLSearchParams({
      grant_type: "client_credentials",
      client_assertion_type: ASSERTION_TYPE,
      client_assertion: await this.assertion(),
    });
    if (this.options.scope?.length) form.set("scope", this.options.scope.join(" "));

    const response = await fetch(`${this.issuer}/oauth/token`, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: form.toString(),
      redirect: "manual",
      signal: AbortSignal.timeout(TOKEN_REQUEST_TIMEOUT_MS),
    });
    const body = (await response.json().catch(() => undefined)) as Record<string, unknown> | undefined;
    if (!response.ok || typeof body?.access_token !== "string" || typeof body.expires_in !== "number") {
      const reason = [body?.error, body?.error_description].filter((part) => typeof part === "string").join(": ");
      // A 200 answer with a missing field can hold a token, so the error keeps only the body of a refusal.
      const detail = response.ok ? undefined : body;
      throw new BrowserUseError(response.status, `OAuth token request failed: ${reason || `HTTP ${response.status}`}`, detail);
    }
    this.accessToken = body.access_token;
    this.refreshAt = Date.now() + body.expires_in * 1000 - REFRESH_BEFORE_END_MS;
    return this.accessToken;
  }

  private async assertion(): Promise<string> {
    const { constants, createPrivateKey, randomUUID, sign } = await import("node:crypto");
    const { privateKey, clientId } = this.options;
    const key =
      typeof privateKey === "string"
        ? createPrivateKey(privateKey)
        : createPrivateKey({ key: privateKey, format: "jwk" });
    const type = key.asymmetricKeyType;
    const alg = type === "ec" ? "ES256" : type === "ed25519" ? "EdDSA" : type === "rsa" ? "PS256" : undefined;
    if (!alg || (type === "ec" && key.asymmetricKeyDetails?.namedCurve !== "prime256v1")) {
      throw new Error("The private key must be an EC P-256 key (ES256), an Ed25519 key (EdDSA), or an RSA key (PS256).");
    }

    const now = Math.floor(Date.now() / 1000);
    const encode = (value: object) => Buffer.from(JSON.stringify(value)).toString("base64url");
    const input = `${encode({ alg, typ: "client-authentication+jwt" })}.${encode({
      iss: clientId,
      sub: clientId,
      aud: this.issuer,
      iat: now,
      exp: now + ASSERTION_LIFE_SECONDS,
      jti: randomUUID(),
    })}`;
    const data = Buffer.from(input);
    const signature =
      alg === "ES256"
        ? sign("sha256", data, { key, dsaEncoding: "ieee-p1363" })
        : alg === "EdDSA"
          ? sign(null, data, key)
          : sign("sha256", data, { key, padding: constants.RSA_PKCS1_PSS_PADDING, saltLength: 32 });
    return `${input}.${signature.toString("base64url")}`;
  }
}
