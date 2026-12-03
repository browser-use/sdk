import type { HttpClient } from "../../core/http.js";

/** One audit event, typed by hand because the public OpenAPI schema has no audit route. */
export interface AuditEvent {
  id: string;
  projectId: string;
  credentialId: string | null;
  credentialKind: string | null;
  secretId: string | null;
  actorUserId: string | null;
  createdAt: string;
  type: string;
  sourceIp: string | null;
  userAgent: string | null;
  requestId: string | null;
  operation: string | null;
  resourceId: string | null;
  status: number | null;
  detail: Record<string, unknown> | null;
}

export interface AuditEventListParams {
  /** Events for each page, from 1 to 1000; the default is 100. */
  limit?: number;
  /** `nextCursor` of the page before; an empty page returns the same cursor, so a poll continues there. */
  cursor?: string;
  credentialId?: string;
  /** Event types, such as `api.request`; an event of any of them matches. */
  type?: string[];
  /** RFC 3339 time; only events at or after it match. */
  from?: string;
  /** RFC 3339 time; only events before it match. */
  to?: string;
}

export interface AuditEventListResponse {
  items: AuditEvent[];
  nextCursor: string;
  hasMore: boolean;
}

/** A signed URL of the audit file of one day. */
export interface AuditExport {
  day: string;
  url: string;
  expiresInSeconds: number;
  rowCount: number;
  sha256: string;
}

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
