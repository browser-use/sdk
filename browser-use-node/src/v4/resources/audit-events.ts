import type { HttpClient } from "../../core/http.js";
import type { components } from "../../generated/v4/types.js";

export type AuditEvent = components["schemas"]["AuditEvent"];

export interface AuditEventListParams {
  /** Events for each page, from 1 to 1000; the default is 100. */
  limit?: number;
  /** `nextCursor` of the page before; a poll continues at the newest `nextCursor`, also after a page with no event. */
  cursor?: string;
  credentialId?: string;
  /** Event types, such as `api.request`; an event of any of them matches. */
  type?: string[];
  /** RFC 3339 time; only events at or after it match. */
  from?: string;
  /** RFC 3339 time; only events before it match. */
  to?: string;
}

export type AuditEventListResponse = components["schemas"]["AuditEventListResponse"];

/** A signed URL of the audit file of one day. */
export type AuditExport = components["schemas"]["AuditExport"];

export class AuditEvents {
  constructor(private readonly http: HttpClient) {}

  /** List the audit events of the project, oldest first; needs the permission `audit:read`. */
  list(params?: AuditEventListParams): Promise<AuditEventListResponse> {
    return this.http.get<AuditEventListResponse>("/audit-events", params as Record<string, unknown>);
  }

  /** Get a signed URL of the audit file of one day (`YYYY-MM-DD`); needs the permission `audit:read`. */
  export(day: string): Promise<AuditExport> {
    return this.http.get<AuditExport>("/audit-events/exports", { day });
  }
}
