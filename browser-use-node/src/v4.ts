export { BrowserUse } from "./v4/client.js";
export type { BrowserUseOptions } from "./v4/client.js";

export { OAuthClientCredentials } from "./core/oauth.js";
export type { OAuthClientCredentialsOptions } from "./core/oauth.js";
export type { TokenProvider } from "./core/http.js";

export { AuditEvents } from "./v4/resources/audit-events.js";
export type {
  AuditEvent,
  AuditEventListParams,
  AuditEventListResponse,
  AuditExport,
} from "./v4/resources/audit-events.js";

export { Browsers } from "./v4/resources/browsers.js";
export type {
  BrowserAccessEvent,
  BrowserAccessEventList,
  BrowserAccessEventsParams,
  BrowserConnectBody,
  BrowserConnection,
  BrowserDownloadsParams,
  BrowserListParams,
  BrowserLiveLink,
  BrowserLiveLinkBody,
  BrowserSecureTokensBody,
  BrowserUploadUrl,
  BrowserUploadUrlBody,
  CreateBrowserBody,
  CreateBrowserOptions,
  PlaywrightBrowserType,
  UpdateBrowserProxyBody,
} from "./v4/resources/browsers.js";

export { NetworkPolicies } from "./v4/resources/network-policies.js";
export type { NetworkPolicyListParams } from "./v4/resources/network-policies.js";

export { Profiles } from "./v4/resources/profiles.js";
export type { ProfileListParams } from "./v4/resources/profiles.js";

export { APIKeySpendLimitError, BrowserUseError, CredentialNotSupportedError } from "./core/errors.js";

export { Extensions } from "./v4/resources/extensions.js";
export type { ExtensionListParams } from "./v4/resources/extensions.js";

export { Runs } from "./v4/resources/runs.js";
export type {
  RunCreateBody,
  RunSecureTokensBody,
  RunModel,
  RunListParams,
  RunEventsParams,
  WaitOptions,
} from "./v4/resources/runs.js";

export { Sessions } from "./v4/resources/sessions.js";
export type {
  QueuedMessage,
  QueueListResponse,
  QueueMessageRequest,
  SendMessageOptions,
  SessionListParams,
  SessionShareCreateBody,
  SessionShareInfo,
} from "./v4/resources/sessions.js";

export { Workspaces } from "./v4/resources/workspaces.js";
export type { WorkspaceFilesParams, WorkspaceListParams, WorkspaceListResponse } from "./v4/resources/workspaces.js";

export { Integrations } from "./v4/resources/integrations.js";
export type { IntegrationListParams } from "./v4/resources/integrations.js";

export type { components as V4Types } from "./generated/v4/types.js";

// Re-export user-facing schema types so users never need to import from generated/.
import type { components } from "./generated/v4/types.js";
import type { RunModel } from "./v4/resources/runs.js";
type S = components["schemas"];

// Run models
// The request type keeps each name and each optional field of 3.12.1, and the API still accepts them.
export type RunCreateRequest = Omit<S["RunCreateRequest"], "model" | "judge" | "browserSettings"> & {
  model: RunModel;
  judge?: RunJudgeSettings | null;
  browserSettings?: RunBrowserSettings | null;
  agentcardWalletId?: string | null;
};
export type RunCreateResponse = S["RunCreateResponse"];
export type RunSummary = S["RunSummary"];
export type RunSecureTokensRequest = S["RunSecureTokensRequest"];
export type RunSecureTokensResponse = S["RunSecureTokensResponse"];
export type BrowserSecureTokensRequest = S["BrowserSecureTokensRequest"];
export type BrowserSecureTokensResponse = S["BrowserSecureTokensResponse"];
export type RunStatusResponse = S["RunStatusResponse"];
export type RunListResponse = S["RunListResponse"];
export type RunEvent = S["RunEvent"];
export type RunEventsResponse = S["RunEventsResponse"];
export type RunAttachment = S["RunAttachment"];
export type RunAttachmentsResponse = S["RunAttachmentsResponse"];
// Fields with a server default that the API added after 3.12.1 stay optional, so older code still compiles.
export type RunBrowserSettings = Omit<S["RunBrowserSettings"], "solveCaptchas"> &
  Partial<Pick<S["RunBrowserSettings"], "solveCaptchas">>;
export type RunJudgeSettings = Omit<S["RunJudgeSettings"], "model" | "modelParams"> &
  Partial<Pick<S["RunJudgeSettings"], "model" | "modelParams">>;
export type InlineSecretSource = S["InlineSecretSource"];
export type OnePasswordSecretSource = S["OnePasswordSecretSource"];
export type SecretBinding = S["SecretBinding"];
export type SecureFile = S["SecureFile"];
export type SecureFileBinding = S["SecureFileBinding"];
export type SecureLinkBinding = S["SecureLinkBinding"];
export type SecureLinkSource = S["SecureLinkSource"];
export type SecureToken = S["SecureToken"];
export type SecureTokenBinding = S["SecureTokenBinding"];
export type SwapRule = S["SwapRule"];

// Browser models
export type BrowserProxyUpdateRequest = S["BrowserProxyUpdateRequest"];
export type BrowserProxyView = S["BrowserProxyView"];
export type BrowserSessionItemView = S["BrowserSessionItemView"];
export type BrowserSessionView = S["BrowserSessionView"];
export type BrowserSessionListResponse = S["BrowserSessionListResponse"];
export type BrowserSessionStatus = S["BrowserSessionStatus"];
export type BrowserDownloadFile = S["BrowserDownloadFile"];
export type BrowserDownloadListResponse = S["BrowserDownloadListResponse"];
export type BrowserAccessToken = S["BrowserAccessToken"];
export type BrowserAccessTokenList = S["BrowserAccessTokenList"];
export type BrowserAccessTokenRevoked = S["BrowserAccessTokenRevoked"];

export type NetworkPolicyCreateRequest = S["NetworkPolicyCreateRequest"];
export type NetworkPolicyDomainList = S["NetworkPolicyDomainList"];
export type NetworkPolicyListResponse = S["NetworkPolicyListResponse"];
export type NetworkPolicyNotFoundError = S["NetworkPolicyNotFoundError"];
export type NetworkPolicyUpdateRequest = S["NetworkPolicyUpdateRequest"];
export type NetworkPolicyView = S["NetworkPolicyView"];

// Profile models
export type ProfileView = S["ProfileView"];
export type ProfileListResponse = S["ProfileListResponse"];
export type ProfileCreateRequest = S["ProfileCreateRequest"];
export type ProfileUpdateRequest = S["ProfileUpdateRequest"];

// Session models
export type SessionCompactResponse = S["SessionCompactResponse"];
export type SessionInfo = S["SessionInfo"];
export type SessionListResponse = S["SessionListResponse"];
export type SessionUpdateRequest = S["SessionUpdateRequest"];
export type SessionCostResponse = S["SessionCostResponse"];
export type SessionCostCapRequest = S["SessionCostCapRequest"];
export type SessionCostCapResponse = S["SessionCostCapResponse"];
export type SessionShareUpdateRequest = S["SessionShareUpdateRequest"];

// Integration models
export type IntegrationListResponse = S["IntegrationListResponse"];
export type IntegrationResponse = S["IntegrationResponse"];
export type IntegrationCategoryResponse = S["IntegrationCategoryResponse"];
export type AuthorizeResponse = S["AuthorizeResponse"];
export type ConnectionStatusResponse = S["ConnectionStatusResponse"];
export type DisconnectResponse = S["DisconnectResponse"];

// Errors
export type APIKeySpendLimitDetail = S["APIKeySpendLimitDetail"];

// Workspace models
export type WorkspaceInfo = S["WorkspaceInfo"];
export type WorkspaceCreateRequest = S["WorkspaceCreateRequest"];
export type WorkspaceUpdateRequest = S["WorkspaceUpdateRequest"];
export type WorkspaceSizeInfo = S["WorkspaceSizeInfo"];
export type WorkspaceFileInfo = S["WorkspaceFileInfo"];
export type WorkspaceFileListResponse = S["WorkspaceFileListResponse"];
export type WorkspaceFileUploadItem = S["WorkspaceFileUploadItem"];
export type WorkspaceFileUploadRequest = S["WorkspaceFileUploadRequest"];
export type WorkspaceFileUploadResponse = S["WorkspaceFileUploadResponse"];
export type WorkspaceFileUploadResponseItem = S["WorkspaceFileUploadResponseItem"];

// Extension models
export type BrowserExtensionView = S["BrowserExtensionView"];
export type ExtensionView = S["ExtensionView"];
export type ExtensionListResponse = S["ExtensionListResponse"];

// Enums / string unions
export type ProxyCountryCode = S["ProxyCountryCode"];
export type CustomProxy = S["CustomProxy"];

/** Run status — terminal values are completed | failed | cancelled. */
export type RunStatus = S["RunStatusResponse"]["status"];
