/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import useSWR from "swr";
import { reportsService } from "@/services/reports.service";
import { formatDuration } from "@/components/agile-reports/time-in-status-report";

type Props = { workspaceSlug: string; projectId: string; issueId: string };

/** Every status the work item has been in and the total time spent there (from its status history). */
export function TimeInStatusList({ workspaceSlug, projectId, issueId }: Props) {
  const { data, error, isLoading } = useSWR(["issue-time-in-status", workspaceSlug, projectId, issueId], () =>
    reportsService.timeInStatus(workspaceSlug, projectId, { issue: issueId })
  );
  if (isLoading) return <p className="py-1 text-13 text-tertiary">Loading…</p>;
  if (error || !data) return <p className="py-1 text-13 text-tertiary">Could not load status history.</p>;
  const rows = data.statuses.filter((s) => s.total_seconds > 0);
  if (rows.length === 0) return <p className="py-1 text-13 text-tertiary">No status history yet.</p>;
  return (
    <ul className="flex flex-col">
      {rows.map((s) => (
        <li key={s.id} className="flex items-center gap-2 py-1 text-13">
          <span className="size-2 shrink-0 rounded-full" style={{ backgroundColor: s.color || "#8993A4" }} />
          <span className="min-w-0 flex-1 truncate text-secondary">{s.name}</span>
          <span className="shrink-0 text-primary tabular-nums">{formatDuration(s.total_seconds)}</span>
        </li>
      ))}
    </ul>
  );
}
