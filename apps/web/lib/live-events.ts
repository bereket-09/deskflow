/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

/**
 * Store-free client for the live server's project event stream (Server-Sent Events).
 *
 * One EventSource per project no matter how many subscribers. It reconnects with exponential backoff, closes while
 * the tab is hidden, and fails silently: when the live server is unreachable the app keeps working as before.
 */

import { LIVE_BASE_PATH, LIVE_BASE_URL } from "@plane/constants";

export type TLiveEventType = "issue.updated" | "issue.created" | "issue.deleted" | "comment" | "worklog" | "sprint";

export type TLiveEvent = {
  type: TLiveEventType;
  /** Every kind of change merged into this event. */
  kinds?: TLiveEventType[];
  project_id: string;
  issue_id: string;
  actor_id: string | null;
  at: string;
};

/** Delivered after a gap in the stream (tab was hidden, connection dropped): refetch what is on screen. */
export type TLiveResync = { type: "resync"; project_id: string };

export type TLiveMessage = TLiveEvent | TLiveResync;
export type TLiveListener = (message: TLiveMessage) => void;

const MIN_DELAY = 1_000;
const MAX_DELAY = 60_000;
/** Consecutive failures before we stop retrying until the tab becomes visible again or the network returns. */
const MAX_FAILURES = 8;

type TChannel = {
  workspaceSlug: string;
  projectId: string;
  listeners: Set<TLiveListener>;
  source: EventSource | null;
  timer: ReturnType<typeof setTimeout> | null;
  failures: number;
  hadGap: boolean;
};

const channels = new Map<string, TChannel>();
let globalHandlersInstalled = false;

const streamUrl = (workspaceSlug: string, projectId: string) => {
  const origin = LIVE_BASE_URL?.trim() || window.location.origin;
  const url = new URL(`${LIVE_BASE_PATH}/events/${encodeURIComponent(workspaceSlug)}/${projectId}`, origin);
  return url.toString();
};

const emit = (channel: TChannel, message: TLiveMessage) => {
  channel.listeners.forEach((listener) => {
    try {
      listener(message);
    } catch {
      // a broken subscriber must not affect the others
    }
  });
};

const clearTimer = (channel: TChannel) => {
  if (channel.timer) clearTimeout(channel.timer);
  channel.timer = null;
};

const disconnect = (channel: TChannel) => {
  clearTimer(channel);
  channel.source?.close();
  channel.source = null;
};

const scheduleReconnect = (channel: TChannel) => {
  clearTimer(channel);
  if (channel.failures >= MAX_FAILURES) return;
  const delay = Math.min(MAX_DELAY, MIN_DELAY * 2 ** channel.failures) * (0.75 + Math.random() * 0.5);
  channel.timer = setTimeout(() => connect(channel), delay);
};

const connect = (channel: TChannel) => {
  if (channel.source || typeof EventSource === "undefined") return;
  if (document.visibilityState === "hidden" || channel.listeners.size === 0) return;
  let source: EventSource;
  try {
    source = new EventSource(streamUrl(channel.workspaceSlug, channel.projectId), { withCredentials: true });
  } catch {
    channel.failures += 1;
    scheduleReconnect(channel);
    return;
  }
  channel.source = source;
  source.addEventListener("open", () => {
    channel.failures = 0;
    if (channel.hadGap) {
      channel.hadGap = false;
      emit(channel, { type: "resync", project_id: channel.projectId });
    }
  });
  source.addEventListener("issue", (event) => {
    try {
      const data = JSON.parse((event as MessageEvent<string>).data) as TLiveEvent;
      if (data?.project_id === channel.projectId) emit(channel, data);
    } catch {
      // ignore malformed payloads
    }
  });
  source.addEventListener("error", () => {
    // Close it ourselves so the browser's own fast retry loop does not spam the console; we back off instead.
    source.close();
    if (channel.source === source) channel.source = null;
    channel.hadGap = true;
    channel.failures += 1;
    scheduleReconnect(channel);
  });
};

const installGlobalHandlers = () => {
  if (globalHandlersInstalled || typeof document === "undefined") return;
  globalHandlersInstalled = true;
  document.addEventListener("visibilitychange", () => {
    channels.forEach((channel) => {
      if (document.visibilityState === "hidden") {
        if (channel.source || channel.timer) channel.hadGap = true;
        disconnect(channel);
      } else {
        channel.failures = 0;
        if (channel.hadGap) emit(channel, { type: "resync", project_id: channel.projectId });
        connect(channel);
      }
    });
  });
  window.addEventListener("online", () => {
    channels.forEach((channel) => {
      if (!channel.source) {
        channel.failures = 0;
        connect(channel);
      }
    });
  });
};

/** Subscribe to a project's events. Returns the unsubscribe function. */
export const subscribe = (workspaceSlug: string, projectId: string, listener: TLiveListener): (() => void) => {
  if (typeof window === "undefined" || typeof EventSource === "undefined") return () => {};
  installGlobalHandlers();
  let channel = channels.get(projectId);
  if (!channel) {
    channel = {
      workspaceSlug,
      projectId,
      listeners: new Set(),
      source: null,
      timer: null,
      failures: 0,
      hadGap: false,
    };
    channels.set(projectId, channel);
  }
  channel.listeners.add(listener);
  connect(channel);
  const current = channel;
  return () => {
    current.listeners.delete(listener);
    if (current.listeners.size === 0) {
      disconnect(current);
      channels.delete(projectId);
    }
  };
};
