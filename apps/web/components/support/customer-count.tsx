/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import { observer } from "mobx-react";
import { useParams } from "next/navigation";
import { Row } from "@plane/blocks/layout";
import type { TIssue } from "@plane/types";
import { API_BASE_URL } from "@plane/constants";

/**
 * Number of customers a work item affects (support tickets linked to it), for the "Customers" column and chip of the
 * work items list. Rows ask for their count in the same tick; one request per page fetches them all.
 */
const counts = new Map<string, number>(); // `${slug}:${issueId}` -> count (0 = known, none)
const listeners = new Set<() => void>();
const pending = new Map<string, Set<string>>();
let timer: ReturnType<typeof setTimeout> | undefined;

const flush = async () => {
  timer = undefined;
  const batches = Array.from(pending.entries());
  pending.clear();
  await Promise.all(
    batches.map(async ([slug, ids]) => {
      const list = Array.from(ids);
      for (let i = 0; i < list.length; i += 200) {
        const chunk = list.slice(i, i + 200);
        let found: Record<string, number> = {};
        try {
          // oxlint-disable-next-line eslint/no-await-in-loop -- chunks are fetched one at a time on purpose to avoid flooding the counts endpoint
          const res = await fetch(
            `${API_BASE_URL}/api/support/workspaces/${slug}/customer-impact/counts/?ids=${chunk.join(",")}`,
            { credentials: "include" }
          );
          // oxlint-disable-next-line eslint/no-await-in-loop -- chunks are fetched one at a time on purpose to avoid flooding the counts endpoint
          if (res.ok) found = (await res.json()) as Record<string, number>;
        } catch {
          // not a support team member or offline: leave the column empty
        }
        chunk.forEach((id) => counts.set(`${slug}:${id}`, found[id] ?? 0));
      }
    })
  );
  listeners.forEach((l) => l());
};

export const useCustomerCount = (slug: string | undefined, issueId: string, enabled = true): number | undefined => {
  const key = `${slug}:${issueId}`;
  const [, setTick] = useState(0);
  useEffect(() => {
    if (!enabled || !slug) return;
    const on = () => setTick((n) => n + 1);
    listeners.add(on);
    if (!counts.has(key)) {
      if (!pending.has(slug)) pending.set(slug, new Set());
      pending.get(slug)!.add(issueId);
      timer ??= setTimeout(() => void flush(), 30);
    }
    return () => {
      listeners.delete(on);
    };
  }, [enabled, slug, issueId, key]);
  return enabled ? counts.get(key) : undefined;
};

export const SpreadsheetCustomersColumn = observer(function SpreadsheetCustomersColumn({ issue }: { issue: TIssue }) {
  const { workspaceSlug } = useParams();
  const n = useCustomerCount(workspaceSlug?.toString(), issue.id);
  return (
    <Row className="flex h-11 w-full items-center border-b-[0.5px] border-subtle py-1 group-[.selected-issue-row]:bg-accent-primary/5 hover:bg-layer-transparent-hover group-[.selected-issue-row]:hover:bg-accent-primary/10">
      {n ? `${n} ${n === 1 ? "customer" : "customers"}` : <span className="text-placeholder">-</span>}
    </Row>
  );
});
