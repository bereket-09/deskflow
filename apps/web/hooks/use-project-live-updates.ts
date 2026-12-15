/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useContext, useEffect } from "react";
import { mutate } from "swr";
// plane imports
import type { TIssue } from "@plane/types";
// lib
import { subscribe } from "@/lib/live-events";
import type { TLiveEvent, TLiveMessage } from "@/lib/live-events";
import { StoreContext } from "@/lib/store-context";
import { EIssueGroupedAction } from "@/store/issue/helpers/base-issues.store";
// services
import { IssueService } from "@/services/issue";
// hooks
import { useUser } from "@/hooks/store/user";

const DEBOUNCE_MS = 150;
/** Above this many changed items in one burst we only revalidate SWR data instead of refetching each item. */
const MAX_REFETCH = 20;
/** Work items per bulk refresh request. */
const BULK_SIZE = 100;
export const LIVE_SWR_PREFIXES = [
  "backlog",
  "board",
  // the SWR keys the agile screens really use
  "agile-board",
  "agile-backlog",
  "agile-backlog-summary",
  "backlog-summary",
  "agile-completed",
  "project-config",
  "issue-fields",
  "worklogs",
  "assignee-counts",
] as const;

const issueService = new IssueService();

const isNotFound = (error: unknown) => {
  const value = error as { status?: number; detail?: string } | undefined;
  return value?.status === 404 || value?.detail === "Not found.";
};

const keyParts = (key: unknown): unknown[] => {
  if (Array.isArray(key)) return key;
  if (typeof key === "string") return [key];
  return [];
};

/** SWR keys to revalidate: the known project-wide families, plus any key that mentions a changed work item. */
export const shouldRevalidateKey = (key: unknown, issueIds: Set<string>): boolean => {
  const parts = keyParts(key);
  if (parts.length === 0) return false;
  const [head] = parts;
  if (typeof head === "string" && LIVE_SWR_PREFIXES.some((prefix) => head === prefix || head.startsWith(`${prefix}:`)))
    return true;
  return parts.some((part) => typeof part === "string" && issueIds.has(part));
};

/**
 * Keeps one project's data fresh: when someone else changes a work item, the MobX stores and the SWR caches that
 * show it are refreshed. Does nothing (and logs nothing) when the live server is not reachable.
 */
export const useProjectLiveUpdates = (workspaceSlug: string | undefined, projectId: string | undefined) => {
  const store = useContext(StoreContext);
  const { data: currentUser } = useUser();
  const currentUserId = currentUser?.id;

  useEffect(() => {
    if (!workspaceSlug || !projectId || !store) return;

    const pending = new Map<string, TLiveEvent>();
    let resync = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let cancelled = false;

    const removeLocally = (issueId: string) => {
      store.issue.projectIssues.removeIssueFromList(issueId);
      store.issue.issues.removeIssue(issueId);
    };

    /** Puts a freshly fetched work item into the store and the list layout. */
    const applyFresh = (issueId: string, fresh: TIssue) => {
      const issues = store.issue.issues;
      const projectIssues = store.issue.projectIssues;
      const existing = issues.getIssueById(issueId);
      const before = existing ? ({ ...existing } as TIssue) : undefined;
      issues.addIssue([fresh]);
      const after = issues.getIssueById(issueId);
      if (!after || !projectIssues.groupedIssueIds) return;
      // exists on the store class but is not part of its public interface
      const list = projectIssues as unknown as {
        updateIssueList: (issue?: TIssue, before?: TIssue, action?: EIssueGroupedAction.ADD) => void;
      };
      try {
        if (before) list.updateIssueList(after, before);
        else list.updateIssueList(after, undefined, EIssueGroupedAction.ADD);
      } catch {
        // the list layout is not in a state to take the change; the row data above is already updated
      }
    };

    /** One work item by itself: used for the rare ones the bulk request did not return (deleted, archived, moved). */
    const refreshIssue = async (issueId: string, event: TLiveEvent | undefined) => {
      const existing = store.issue.issues.getIssueById(issueId);
      const kinds = event?.kinds ?? (event ? [event.type] : []);
      if (kinds.includes("issue.deleted")) {
        if (existing) removeLocally(issueId);
        return;
      }
      const created = kinds.includes("issue.created");
      // Work items we are not showing need no refetch; new ones are added so lists and boards pick them up.
      if (!existing && !created) return;
      let fresh: TIssue;
      try {
        fresh = await issueService.retrieve(workspaceSlug, projectId, issueId);
      } catch (error) {
        if (isNotFound(error) && existing) removeLocally(issueId);
        return;
      }
      if (cancelled || !fresh) return;
      applyFresh(issueId, fresh);
    };

    /**
     * Refreshes many work items with one request per BULK_SIZE instead of one request each (coming back to a tab used
     * to fire a request per work item on screen). Items the bulk endpoint leaves out fall back to refreshIssue, which
     * also handles deletions.
     */
    const refreshMany = async (items: { id: string; event: TLiveEvent | undefined }[]) => {
      const toFetch: typeof items = [];
      items.forEach((item) => {
        const kinds = item.event?.kinds ?? (item.event ? [item.event.type] : []);
        const existing = store.issue.issues.getIssueById(item.id);
        if (kinds.includes("issue.deleted")) {
          if (existing) removeLocally(item.id);
        } else if (existing || kinds.includes("issue.created")) {
          toFetch.push(item);
        }
      });
      if (toFetch.length === 0) return;
      if (toFetch.length === 1) {
        await refreshIssue(toFetch[0].id, toFetch[0].event);
        return;
      }
      const returned = new Set<string>();
      for (let i = 0; i < toFetch.length; i += BULK_SIZE) {
        const chunk = toFetch.slice(i, i + BULK_SIZE);
        try {
          // oxlint-disable-next-line no-await-in-loop -- chunks are fetched sequentially on purpose to bound load and honour `cancelled`
          const rows = await issueService.retrieveIssues(
            workspaceSlug,
            projectId,
            chunk.map((item) => item.id)
          );
          if (cancelled) return;
          (Array.isArray(rows) ? rows : []).forEach((row) => {
            returned.add(row.id);
            applyFresh(row.id, row);
          });
        } catch {
          // the single-item fallback below takes over
        }
      }
      await Promise.allSettled(
        toFetch.filter((item) => !returned.has(item.id)).map((item) => refreshIssue(item.id, item.event))
      );
    };

    const refreshOpenWorkItem = (issueId: string, kinds: string[]) => {
      const detail = store.issue.issueDetail;
      const issue = store.issue.issues.getIssueById(issueId);
      const open =
        detail.peekIssue?.issueId === issueId ||
        (issue &&
          window.location.pathname.endsWith(
            `/browse/${store.projectRoot.project.getProjectIdentifierById(issue.project_id)}-${issue.sequence_id}/`
          )) ||
        window.location.pathname.includes(issueId);
      if (!open) return;
      if (kinds.includes("comment")) void detail.comment.fetchComments(workspaceSlug, projectId, issueId);
      void detail.activity.fetchActivities(workspaceSlug, projectId, issueId);
      void detail.relation.fetchRelations(workspaceSlug, projectId, issueId);
    };

    const flush = async () => {
      timer = null;
      const events = [...pending.values()];
      const needsFullResync = resync;
      pending.clear();
      resync = false;
      const ids = new Set(events.map((event) => event.issue_id));
      // SWR-backed screens (backlog, boards, fields, worklogs, project config)
      void mutate((key) => shouldRevalidateKey(key, ids));
      if (needsFullResync) {
        // after a gap, refresh every work item we are holding for this project
        const held = Object.values(store.issue.issues.issuesMap ?? {}).filter(
          (issue): issue is TIssue => !!issue && (issue as TIssue).project_id === projectId
        );
        if (held.length <= MAX_REFETCH * 5) {
          await refreshMany(held.map((issue) => ({ id: issue.id, event: undefined })));
        }
      }
      if (events.length > MAX_REFETCH) return;
      await refreshMany(events.map((event) => ({ id: event.issue_id, event })));
      events.forEach((event) => refreshOpenWorkItem(event.issue_id, event.kinds ?? [event.type]));
    };

    const schedule = () => {
      if (timer) return;
      timer = setTimeout(() => {
        void flush();
      }, DEBOUNCE_MS);
    };

    const onMessage = (message: TLiveMessage) => {
      if (message.type === "resync") {
        resync = true;
        schedule();
        return;
      }
      // our own changes are already applied locally
      if (currentUserId && message.actor_id === currentUserId) return;
      const previous = pending.get(message.issue_id);
      if (previous) {
        const kinds = new Set([...(previous.kinds ?? [previous.type]), ...(message.kinds ?? [message.type])]);
        pending.set(message.issue_id, {
          ...message,
          kinds: [...kinds] as TLiveEvent["kinds"],
        });
      } else {
        pending.set(message.issue_id, message);
      }
      schedule();
    };

    const unsubscribe = subscribe(workspaceSlug, projectId, onMessage);
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
      unsubscribe();
    };
  }, [workspaceSlug, projectId, store, currentUserId]);
};
