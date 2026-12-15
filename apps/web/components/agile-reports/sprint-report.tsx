/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import Link from "next/link";
import useSWR from "swr";
import type { TSprintReportItem } from "@/services/reports.service";
import { reportsService } from "@/services/reports.service";
import { formatMinutes } from "@/services/time-tracking.service";
import { ChartLoadingSkeleton, formatShortDate, KpiCard, ReportCard, ReportEmptyState, SprintStatusBadge } from "./ui";

function IssueSectionTable({
  workspaceSlug,
  title,
  subtitle,
  items,
  emptyText,
}: {
  workspaceSlug: string;
  title: string;
  subtitle: string;
  items: TSprintReportItem[];
  emptyText: string;
}) {
  return (
    <ReportCard
      title={`${title} (${items.length})`}
      subtitle={subtitle}
      actions={
        <span className="text-12 font-medium text-secondary tabular-nums">
          {items.reduce((sum, i) => sum + i.points, 0)} pts
        </span>
      }
    >
      {items.length === 0 ? (
        <p className="py-3 text-center text-13 text-tertiary">{emptyText}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-13">
            <thead>
              <tr className="border-b border-subtle text-left text-11 tracking-wide text-tertiary uppercase">
                <th className="py-2 pr-3 font-medium">Key</th>
                <th className="py-2 pr-3 font-medium">Title</th>
                <th className="py-2 pr-3 font-medium">Status</th>
                <th className="py-2 pr-3 font-medium">Priority</th>
                <th className="py-2 pr-3 text-right font-medium">Time</th>
                <th className="py-2 text-right font-medium">Points</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.id} className="border-b border-subtle last:border-b-0 hover:bg-layer-1/50">
                  <td className="py-2 pr-3 whitespace-nowrap">
                    <Link
                      href={`/${workspaceSlug}/browse/${item.key}/`}
                      className="font-mono text-12 font-medium text-accent-primary hover:underline"
                    >
                      {item.key}
                    </Link>
                    {item.added_after_start && (
                      <span
                        title="Added after sprint started"
                        className="ml-1.5 inline-flex rounded bg-warning-subtle px-1 py-0.5 text-10 font-semibold text-warning-primary"
                      >
                        *Added
                      </span>
                    )}
                  </td>
                  <td className="max-w-md truncate py-2 pr-3 text-primary">{item.title}</td>
                  <td className="py-2 pr-3 whitespace-nowrap">
                    <span className="inline-flex items-center gap-1.5 rounded border border-subtle bg-layer-1 px-2 py-0.5 text-11 text-secondary">
                      <span
                        className="size-2 rounded-full"
                        style={{
                          backgroundColor: item.state.color || "#64748B",
                        }}
                      />
                      {item.state.name || "Unknown"}
                    </span>
                  </td>
                  <td className="py-2 pr-3 text-secondary capitalize">{item.priority || "none"}</td>
                  <td className="py-2 pr-3 text-right text-12 text-tertiary tabular-nums">
                    {item.spent_minutes > 0 || item.original_minutes !== null
                      ? `${formatMinutes(item.spent_minutes)} / ${formatMinutes(item.original_minutes)}`
                      : "—"}
                  </td>
                  <td className="py-2 text-right font-semibold text-primary tabular-nums">{item.points}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </ReportCard>
  );
}

export function SprintReport({
  workspaceSlug,
  projectId,
  sprintId,
}: {
  workspaceSlug: string;
  projectId: string;
  sprintId: string;
}) {
  const { data, error, isLoading } = useSWR(
    sprintId ? ["report-sprint", workspaceSlug, projectId, sprintId] : null,
    () => reportsService.sprintReport(workspaceSlug, projectId, sprintId),
    { keepPreviousData: true }
  );

  if (!sprintId) {
    return <ReportEmptyState title="No sprint selected" body="Select a sprint to inspect its breakdown." />;
  }
  if (isLoading && !data) return <ChartLoadingSkeleton />;
  if (error) {
    return <ReportEmptyState title="Unable to load sprint report" body="Could not fetch sprint report data." />;
  }
  if (!data) return null;

  const { sprint, summary } = data;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-subtle bg-surface-1 px-4 py-3">
        <div className="flex flex-col gap-1">
          <div className="flex items-center gap-2">
            <h3 className="text-15 font-semibold text-primary">{sprint.name}</h3>
            <SprintStatusBadge status={sprint.status} />
          </div>
          <div className="text-12 text-tertiary">
            {formatShortDate(sprint.started_at ?? sprint.start_date)} →{" "}
            {formatShortDate(sprint.completed_at ?? sprint.end_date)}
            {sprint.goal ? ` · Goal: ${sprint.goal}` : ""}
          </div>
        </div>
        <div className="flex items-center gap-3">
          <div className="text-right">
            <div className="text-11 text-tertiary uppercase">Completion</div>
            <div className="text-16 font-semibold text-primary tabular-nums">{summary.completion_rate}%</div>
          </div>
          <div className="h-2.5 w-32 overflow-hidden rounded-full bg-layer-2">
            <div
              className="h-full rounded-full bg-success-primary transition-all"
              style={{ width: `${Math.min(summary.completion_rate, 100)}%` }}
            />
          </div>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <KpiCard
          label="Completed"
          value={`${summary.completed_points} pts`}
          tone="success"
          hint={`${summary.completed_count} work item${summary.completed_count === 1 ? "" : "s"}`}
        />
        <KpiCard
          label="Not completed"
          value={`${summary.not_completed_points} pts`}
          tone="accent"
          hint={`${summary.not_completed_count} work item${summary.not_completed_count === 1 ? "" : "s"}`}
        />
        <KpiCard
          label="Removed"
          value={`${summary.removed_points} pts`}
          hint={`${summary.removed_count} removed mid-sprint`}
        />
        <KpiCard
          label="Added after start"
          value={`${summary.added_points} pts`}
          tone={summary.added_count > 0 ? "danger" : "default"}
          hint={`${summary.added_count} scope addition${summary.added_count === 1 ? "" : "s"}`}
        />
      </div>

      <IssueSectionTable
        workspaceSlug={workspaceSlug}
        title="Completed issues"
        subtitle="Items in the sprint that reached a completed state"
        items={data.completed}
        emptyText="No work items were completed in this sprint."
      />
      <IssueSectionTable
        workspaceSlug={workspaceSlug}
        title="Issues not completed"
        subtitle="Items remaining open at the end of the sprint (or currently open)"
        items={data.not_completed}
        emptyText="All items in this sprint were completed."
      />
      <IssueSectionTable
        workspaceSlug={workspaceSlug}
        title="Issues removed during sprint"
        subtitle="Items taken out of the sprint before completion"
        items={data.removed}
        emptyText="No items were removed during this sprint."
      />
      <IssueSectionTable
        workspaceSlug={workspaceSlug}
        title="Added after sprint start"
        subtitle="Scope additions committed after the sprint started (*)"
        items={data.added_after_start}
        emptyText="No items were added after the sprint started."
      />
    </div>
  );
}
