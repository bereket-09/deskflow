/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { EventEmitter } from "node:events";
import type { Server } from "node:http";
import type { AddressInfo } from "node:net";
import express from "express";
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { registerController } from "@plane/decorators";

const PROJECT = "11111111-1111-4111-8111-111111111111";

const mocks = vi.hoisted(() => ({ get: vi.fn() }));

class FakeSubscriber extends EventEmitter {
  subscribe = vi.fn().mockResolvedValue(1);
  unsubscribe = vi.fn().mockResolvedValue(1);
  quit = vi.fn().mockResolvedValue("OK");
  disconnect = vi.fn();
}
const subscriber = new FakeSubscriber();

vi.mock("axios", () => ({ default: { get: mocks.get }, get: mocks.get }));
vi.mock("@/env", () => ({
  env: {
    API_BASE_URL: "http://api.test",
    CORS_ALLOWED_ORIGINS: "http://web.test",
  },
}));
vi.mock("@/redis", () => ({
  redisManager: { getClient: () => ({ duplicate: () => subscriber }) },
}));

const { ProjectEventsController } = await import("@/controllers/project-events.controller");

let server: Server;
let baseUrl: string;

beforeAll(async () => {
  const app = express();
  const router = express.Router();
  registerController(router, ProjectEventsController);
  app.use("/live", router);
  server = app.listen(0);
  baseUrl = `http://127.0.0.1:${(server.address() as AddressInfo).port}/live`;
});

afterAll(() => {
  server.closeAllConnections();
  server.close();
});

beforeEach(() => {
  mocks.get.mockReset();
  subscriber.subscribe.mockClear();
  subscriber.unsubscribe.mockClear();
});

const url = (project = PROJECT) => `${baseUrl}/events/team/${project}`;

describe("GET /live/events/:workspaceSlug/:projectId", () => {
  it("rejects malformed ids without calling the API", async () => {
    const res = await fetch(url("not-a-uuid"), {
      headers: { cookie: "session-id=abc" },
    });
    expect(res.status).toBe(400);
    expect(mocks.get).not.toHaveBeenCalled();
  });

  it("needs a cookie", async () => {
    expect((await fetch(url())).status).toBe(401);
  });

  it("returns 403 when the API denies the session", async () => {
    mocks.get.mockResolvedValue({ status: 404 });
    const res = await fetch(url(), { headers: { cookie: "session-id=abc" } });
    expect(res.status).toBe(403);
  });

  it("returns 503 when the API is down", async () => {
    mocks.get.mockRejectedValue(new Error("ECONNREFUSED"));
    expect((await fetch(url(), { headers: { cookie: "session-id=abc" } })).status).toBe(503);
  });

  it("forwards the cookie, streams published events and unsubscribes on close", async () => {
    mocks.get.mockResolvedValue({ status: 200 });
    const controller = new AbortController();
    const res = await fetch(url(), {
      headers: { cookie: "session-id=abc", origin: "http://web.test" },
      signal: controller.signal,
    });
    expect(res.status).toBe(200);
    expect(res.headers.get("content-type")).toContain("text/event-stream");
    expect(res.headers.get("access-control-allow-origin")).toBe("http://web.test");
    expect(res.headers.get("access-control-allow-credentials")).toBe("true");
    expect(mocks.get).toHaveBeenCalledWith(
      `http://api.test/api/realtime/workspaces/team/projects/${PROJECT}/auth/`,
      expect.objectContaining({ headers: { cookie: "session-id=abc" } })
    );

    const reader = res.body!.getReader();
    const decoder = new TextDecoder();
    let text = "";
    const readUntil = async (needle: string) => {
      while (!text.includes(needle)) {
        // oxlint-disable-next-line eslint/no-await-in-loop -- reads must run sequentially: each chunk depends on the previous one
        const { value, done } = await reader.read();
        if (done) break;
        text += decoder.decode(value);
      }
    };
    await readUntil("retry:");
    await vi.waitFor(() => expect(subscriber.subscribe).toHaveBeenCalledWith(`plane:project:${PROJECT}`));

    const payload = JSON.stringify({ type: "issue.updated", issue_id: "x" });
    subscriber.emit("message", `plane:project:${PROJECT}`, payload);
    subscriber.emit("message", "plane:project:other", "{}");
    await readUntil(payload);
    expect(text).toContain(`event: issue\ndata: ${payload}\n\n`);
    expect(text).not.toContain("{}\n");

    controller.abort();
    await vi.waitFor(() => expect(subscriber.unsubscribe).toHaveBeenCalledWith(`plane:project:${PROJECT}`));
  });

  it("does not echo origins that are not allowed", async () => {
    mocks.get.mockResolvedValue({ status: 200 });
    const controller = new AbortController();
    const res = await fetch(url(), {
      headers: { cookie: "session-id=abc", origin: "http://evil.test" },
      signal: controller.signal,
    });
    expect(res.headers.get("access-control-allow-origin")).toBeNull();
    controller.abort();
  });
});
