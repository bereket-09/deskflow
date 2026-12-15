/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import useSWR from "swr";
// services
import type { TWorkItemSummary } from "@/services/workitems.service";
import { workItemsService } from "@/services/workitems.service";

type TLinks = Record<string, TWorkItemSummary>;
type TPending = { keys: Set<string>; waiters: ((links: TLinks | Error) => void)[] };
const queues = new Map<string, TPending>();

/** Collects the keys asked for in the same tick, so a page of smart links costs one request. */
function loadLink(workspaceSlug: string, key: string): Promise<TWorkItemSummary | null> {
  return new Promise((resolve, reject) => {
    let queue = queues.get(workspaceSlug);
    if (!queue) {
      const created: TPending = { keys: new Set(), waiters: [] };
      queue = created;
      queues.set(workspaceSlug, created);
      setTimeout(() => {
        queues.delete(workspaceSlug);
        workItemsService.smartLinks(workspaceSlug, [...created.keys]).then(
          // oxlint-disable-next-line promise/no-callback-in-promise -- `done` is a waiter resolver from our own queue, not a Node-style callback
          (links) => created.waiters.forEach((done) => done(links)),
          (error: unknown) =>
            created.waiters.forEach((done) =>
              // oxlint-disable-next-line promise/no-callback-in-promise -- `done` is a waiter resolver from our own queue, not a Node-style callback
              done(error instanceof Error ? error : new Error("smart link lookup failed"))
            )
        );
      }, 20);
    }
    queue.keys.add(key);
    queue.waiters.push((links) => {
      if (links instanceof Error) return reject(links);
      resolve(links?.[key] ?? null);
    });
  });
}

/**
 * Live title, type and status of a ticket key. `null` once loaded means the item does not exist
 * or the viewer cannot open it. Refreshes on focus so a status change shows without a reload.
 */
export function useWorkItemLink(workspaceSlug: string | undefined, key: string) {
  const normalized = key.toUpperCase();
  return useSWR(
    workspaceSlug && normalized ? ["work-item-link", workspaceSlug, normalized] : null,
    () => loadLink(workspaceSlug as string, normalized),
    { dedupingInterval: 15_000, revalidateOnFocus: true, refreshInterval: 60_000 }
  );
}
