import { HttpClient } from "../core/http.js";
import { requireHttps } from "../core/oauth.js";
import type { TokenProvider } from "../core/http.js";
import { AuditEvents } from "./resources/audit-events.js";
import { Browsers } from "./resources/browsers.js";
import { Integrations } from "./resources/integrations.js";
import { NetworkPolicies } from "./resources/network-policies.js";
import { Profiles } from "./resources/profiles.js";
import { Extensions } from "./resources/extensions.js";
import { Runs } from "./resources/runs.js";
import { Sessions } from "./resources/sessions.js";
import { Workspaces } from "./resources/workspaces.js";

const DEFAULT_BASE_URL = "https://api.browser-use.com/api/v4";

export interface BrowserUseOptions {
  apiKey?: string;
  /** Token provider, such as `OAuthClientCredentials`, that replaces the API key. */
  auth?: TokenProvider;
  baseUrl?: string;
  maxRetries?: number;
  timeout?: number;
}

export class BrowserUse {
  readonly auditEvents: AuditEvents;
  readonly browsers: Browsers;
  readonly integrations: Integrations;
  readonly networkPolicies: NetworkPolicies;
  readonly profiles: Profiles;
  readonly extensions: Extensions;
  readonly runs: Runs;
  readonly sessions: Sessions;
  readonly workspaces: Workspaces;

  private readonly http: HttpClient;

  constructor(options: BrowserUseOptions = {}) {
    const apiKey = options.auth ? "" : (options.apiKey ?? process.env.BROWSER_USE_API_KEY ?? "");
    if (!apiKey && !options.auth) {
      throw new Error(
        "No API key provided. Pass apiKey or set BROWSER_USE_API_KEY. An OAuth client passes auth.",
      );
    }
    const baseUrl = options.baseUrl ?? DEFAULT_BASE_URL;
    if (options.auth) requireHttps(baseUrl, "baseUrl");
    this.http = new HttpClient({
      apiKey,
      auth: options.auth,
      baseUrl,
      maxRetries: options.maxRetries,
      timeout: options.timeout,
    });

    this.auditEvents = new AuditEvents(this.http);
    this.browsers = new Browsers(this.http);
    this.integrations = new Integrations(this.http);
    this.networkPolicies = new NetworkPolicies(this.http);
    this.profiles = new Profiles(this.http);
    this.extensions = new Extensions(this.http);
    this.runs = new Runs(this.http);
    this.sessions = new Sessions(this.http);
    this.workspaces = new Workspaces(this.http);
  }
}
