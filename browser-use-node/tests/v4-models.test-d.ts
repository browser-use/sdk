import { expectTypeOf, test } from "vitest";
import type {
  BrowserAccessEvent,
  QueuedMessage,
  QueueMessageRequest,
  RunBrowserSettings,
  RunCreateBody,
  RunCreateRequest,
  RunJudgeSettings,
  RunModel,
  SessionShareInfo,
} from "../src/v4.js";

test("known V4 models autocomplete and newer model ids still compile", () => {
  expectTypeOf<"gpt-6-luna">().toMatchTypeOf<RunModel>();
  const future: RunCreateBody = { task: "Find pricing", model: "model-from-next-month" };
  void future;
});

test("browserSettings fields with server defaults stay optional", () => {
  const profileOnly: RunCreateBody = { task: "Check my orders", browserSettings: { profileId: "p" } };
  void profileOnly;
});

test("interface-typed queue messages from 3.12 still compile", () => {
  interface OldMessage { text: string; interrupt: boolean }
  expectTypeOf<OldMessage>().toMatchTypeOf<QueueMessageRequest>();
  expectTypeOf<{ confirmInputId: number }>().toMatchTypeOf<QueueMessageRequest>();
});

test("run bodies, model ids, and share reads written for 3.12.1 still compile", () => {
  const judged: RunCreateBody = { task: "Find pricing", judge: { context: "Prices are in USD" } };
  void judged;
  expectTypeOf<{ context: string }>().toMatchTypeOf<RunJudgeSettings>();
  expectTypeOf<"deepseek-v4-flash-vision">().toMatchTypeOf<RunModel>();
  expectTypeOf<{}>().toMatchTypeOf<Pick<RunBrowserSettings, "solveCaptchas">>();
  const request: RunCreateRequest = {
    task: "Find pricing",
    agentmail: false,
    model: "deepseek-v4-flash-vision",
    judge: { context: "Prices are in USD" },
    browserSettings: { proxyCountryCode: "us" },
    agentcardWalletId: null,
  };
  void request;
  expectTypeOf<{}>().toMatchTypeOf<Pick<QueuedMessage, "needsConfirmation">>();
  expectTypeOf<SessionShareInfo["shareUrl"]>().toEqualTypeOf<string>();
  expectTypeOf<SessionShareInfo["shareToken"]>().toEqualTypeOf<string>();
});

test("access events accept the request and connection fields that the API sends", () => {
  expectTypeOf<{ protocol: string; count: number }>().toMatchTypeOf<NonNullable<BrowserAccessEvent["connection"]>>();
  expectTypeOf<{ id: string; ip: string }>().toMatchTypeOf<NonNullable<BrowserAccessEvent["request"]>>();
});
