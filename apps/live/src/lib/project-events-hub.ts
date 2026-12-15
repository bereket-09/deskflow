/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type Redis from "ioredis";
import { logger } from "@plane/logger";

export const projectChannel = (projectId: string) => `plane:project:${projectId}`;

type Listener = (message: string) => void;

/**
 * Fans Redis pub/sub messages out to many SSE connections over ONE subscriber connection,
 * subscribing to a channel on its first listener and unsubscribing after its last.
 */
export class ProjectEventsHub {
  private subscriber: Redis | null = null;
  private listeners = new Map<string, Set<Listener>>();

  constructor(private readonly getBaseClient: () => Redis | null) {}

  private ensureSubscriber(): Redis | null {
    if (this.subscriber) return this.subscriber;
    const base = this.getBaseClient();
    if (!base) return null;
    const subscriber = base.duplicate();
    subscriber.on("error", (error) => logger.error("PROJECT_EVENTS: subscriber error:", error));
    subscriber.on("message", (channel: string, message: string) => {
      this.listeners.get(channel)?.forEach((listener) => {
        try {
          listener(message);
        } catch (error) {
          logger.error("PROJECT_EVENTS: listener failed:", error);
        }
      });
    });
    this.subscriber = subscriber;
    return subscriber;
  }

  /** Returns an unsubscribe function, or null when Redis is unavailable. */
  async subscribe(channel: string, listener: Listener): Promise<(() => void) | null> {
    const subscriber = this.ensureSubscriber();
    if (!subscriber) return null;
    let set = this.listeners.get(channel);
    const first = !set;
    if (!set) {
      set = new Set();
      this.listeners.set(channel, set);
    }
    set.add(listener);
    if (first) {
      try {
        await subscriber.subscribe(channel);
      } catch (error) {
        set.delete(listener);
        this.listeners.delete(channel);
        logger.error(`PROJECT_EVENTS: could not subscribe to ${channel}:`, error);
        return null;
      }
    }
    let done = false;
    return () => {
      if (done) return;
      done = true;
      const current = this.listeners.get(channel);
      if (!current) return;
      current.delete(listener);
      if (current.size === 0) {
        this.listeners.delete(channel);
        subscriber.unsubscribe(channel).catch((error) => logger.error(`PROJECT_EVENTS: unsubscribe failed:`, error));
      }
    };
  }

  async close(): Promise<void> {
    this.listeners.clear();
    const subscriber = this.subscriber;
    this.subscriber = null;
    if (subscriber) {
      try {
        await subscriber.quit();
      } catch {
        subscriber.disconnect();
      }
    }
  }
}
