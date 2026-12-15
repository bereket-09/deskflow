/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import axios from "axios";
import type { Request, Response } from "express";
import { Controller, Get } from "@plane/decorators";
import { logger } from "@plane/logger";
import { env } from "@/env";
import { ProjectEventsHub, projectChannel } from "@/lib/project-events-hub";
import { redisManager } from "@/redis";

const SLUG_RE = /^[A-Za-z0-9_-]{1,100}$/;
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const HEARTBEAT_MS = 25_000;
const REAUTH_MS = 5 * 60_000;

const hub = new ProjectEventsHub(() => redisManager.getClient());

// The web app and this server live on different origins in development, and EventSource needs credentials.
const allowedOrigins = () =>
  [env.CORS_ALLOWED_ORIGINS, process.env.WEB_BASE_URL ?? ""]
    .join(",")
    .split(",")
    .map((origin) => origin.trim().replace(/\/$/, ""))
    .filter(Boolean);

/** Asks the API whether the session in `cookie` may follow this project. */
export async function authorizeProject(
  slug: string,
  projectId: string,
  cookie: string
): Promise<"ok" | "denied" | "unavailable"> {
  try {
    const res = await axios.get(`${env.API_BASE_URL}/api/realtime/workspaces/${slug}/projects/${projectId}/auth/`, {
      headers: { cookie },
      timeout: 10_000,
      validateStatus: () => true,
    });
    if (res.status === 200) return "ok";
    if (res.status >= 500) return "unavailable";
    return "denied";
  } catch {
    return "unavailable";
  }
}

/**
 * Server-sent events for one project: `event: issue` messages with the JSON the API publishes to Redis.
 * Plain HTTP so it passes through any proxy; the browser reconnects by itself.
 */
@Controller("/events")
export class ProjectEventsController {
  @Get("/:workspaceSlug/:projectId")
  async stream(req: Request, res: Response) {
    const { workspaceSlug, projectId } = req.params;
    if (!SLUG_RE.test(workspaceSlug) || !UUID_RE.test(projectId)) {
      res.status(400).json({ message: "Invalid project" });
      return;
    }
    const cookie = req.headers.cookie ?? "";
    if (!cookie) {
      res.status(401).json({ message: "Not authenticated" });
      return;
    }
    const verdict = await authorizeProject(workspaceSlug, projectId, cookie);
    if (verdict === "denied") {
      res.status(403).json({ message: "Forbidden" });
      return;
    }
    if (verdict === "unavailable") {
      res.status(503).json({ message: "Auth unavailable" });
      return;
    }

    let closed = false;
    let unsubscribe: (() => void) | null = null;
    const timers: NodeJS.Timeout[] = [];
    const close = () => {
      if (closed) return;
      closed = true;
      timers.forEach(clearInterval);
      unsubscribe?.();
      if (!res.writableEnded) res.end();
    };
    req.on("close", close);

    const origin = req.headers.origin?.replace(/\/$/, "");
    if (origin && allowedOrigins().includes(origin)) {
      res.setHeader("Access-Control-Allow-Origin", origin);
      res.setHeader("Access-Control-Allow-Credentials", "true");
      res.setHeader("Vary", "Origin");
    }
    res.status(200).set({
      "Content-Type": "text/event-stream; charset=utf-8",
      "Cache-Control": "no-cache, no-transform",
      Connection: "keep-alive",
      "X-Accel-Buffering": "no",
    });
    res.flushHeaders();
    res.write("retry: 3000\n\n");

    unsubscribe = await hub.subscribe(projectChannel(projectId), (message) => {
      if (!closed) res.write(`event: issue\ndata: ${message.replace(/\r?\n/g, " ")}\n\n`);
    });
    if (!unsubscribe) {
      logger.warn("PROJECT_EVENTS: Redis unavailable, closing stream");
      close();
      return;
    }
    if (closed) {
      unsubscribe();
      return;
    }
    timers.push(
      setInterval(() => {
        if (!closed) res.write(": ping\n\n");
      }, HEARTBEAT_MS),
      setInterval(() => {
        void authorizeProject(workspaceSlug, projectId, cookie).then((result) => {
          if (result === "denied") close();
          return undefined;
        });
      }, REAUTH_MS)
    );
  }
}
