/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useMemo, useState } from "react";
import useSWR from "swr";
import { reportsService } from "@/services/reports.service";
import { ChartLoadingSkeleton, ReportCard, ReportEmptyState, SelectControl } from "./ui";

export function formatDuration(seconds: number): string {
  if (!seconds || seconds < 60) return seconds > 0 ? "<1m" : "0m";
  const minutes = Math.round(seconds / 60);
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor((minutes % 1440) / 60);
  const mins = minutes % 60;
  if (days > 0) return hours ? `${days}d ${hours}h` : `${days}d`;
  if (hours > 0) return mins ? `${hours}h ${mins}m` : `${hours}h`;
  return `${mins}m`;
}

const SHOWN_ITEMS = 100;

export function TimeInStatusReport({ workspaceSlug, projectId }: { workspaceSlug: string; projectId: string }) {
  const [sprint, setSprint] = useState("");
  const [type, setType] = useState("");
  const { data: sprintsData } = useSWR(["report-sprints", workspaceSlug, projectId], () =>
    reportsService.sprints(workspaceSlug, projectId)
  );
  const { data, error, isLoading } = useSWR(
    ["report-time-in-status", workspaceSlug, projectId, sprint, type],
    () => reportsService.timeInStatus(workspaceSlug, projectId, { sprint, type }),
    { keepPreviousData: true }
  );
  const columns = useMemo(() => (data?.statuses ?? []).filter((s) => s.items > 0), [data]);
  const maxAverage = Math.max(1, ...columns.map((s) => s.average_seconds));

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-end gap-2">
        <SelectControl aria-label="Sprint" value={sprint} onChange={(e) => setSprint(e.target.value)}>
          <option value="">All sprints</option>
          {(sprintsData?.sprints ?? []).map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </SelectControl>
        <SelectControl aria-label="Work type" value={type} onChange={(e) => setType(e.target.value)}>
          <option value="">All work types</option>
          {(data?.types ?? []).map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </SelectControl>
      </div>

      {isLoading && !data ? (
        <ChartLoadingSkeleton />
      ) : error || !data ? (
        <ReportEmptyState title="Unable to load time in status" body="Could not fetch status history." />
      ) : data.count === 0 ? (
        <ReportEmptyState title="No work items" body="Nothing matches these filters." />
      ) : (
        <>
          <ReportCard
            title="Time per status"
            subtitle={`${data.count} work items. Average and median are per item that was in the status; time in Done is not counted.`}
          >
            <table className="w-full text-13">
              <thead>
                <tr className="text-left text-11 font-medium tracking-wide text-tertiary uppercase">
                  <th className="pb-2 font-medium">Status</th>
                  <th className="pb-2 text-right font-medium">Items</th>
                  <th className="pb-2 text-right font-medium">Average</th>
                  <th className="pb-2 text-right font-medium">Median</th>
                  <th className="hidden w-1/3 pb-2 pl-4 font-medium md:table-cell" />
                </tr>
              </thead>
              <tbody>
                {columns.map((s) => (
                  <tr key={s.id} className="border-t border-subtle">
                    <td className="py-2 text-primary">
                      <span className="inline-flex items-center gap-2">
                        <span className="h-2 w-2 rounded-full" style={{ backgroundColor: s.color || "#8993A4" }} />
                        {s.name}
                      </span>
                    </td>
                    <td className="py-2 pl-3 text-right whitespace-nowrap text-secondary tabular-nums">{s.items}</td>
                    <td className="py-2 pl-3 text-right whitespace-nowrap text-primary tabular-nums">
                      {formatDuration(s.average_seconds)}
                    </td>
                    <td className="py-2 pl-3 text-right whitespace-nowrap text-secondary tabular-nums">
                      {formatDuration(s.median_seconds)}
                    </td>
                    <td className="hidden py-2 pl-4 md:table-cell">
                      <div className="h-2 rounded-sm bg-[#F4F5F7]">
                        <div
                          className="h-2 rounded-sm bg-[#4C9AFF]"
                          style={{ width: `${Math.max(2, (s.average_seconds / maxAverage) * 100)}%` }}
                        />
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ReportCard>

          <ReportCard
            title="Per work item"
            subtitle={
              data.items.length > SHOWN_ITEMS
                ? `Longest ${SHOWN_ITEMS} of ${data.items.length} items`
                : `${data.items.length} items, longest first`
            }
          >
            <div className="overflow-x-auto">
              <table className="w-full text-13">
                <thead>
                  <tr className="text-left text-11 font-medium tracking-wide text-tertiary uppercase">
                    <th className="pr-3 pb-2 font-medium">Item</th>
                    {columns.map((s) => (
                      <th key={s.id} className="px-2 pb-2 text-right font-medium whitespace-nowrap">
                        {s.name}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.items.slice(0, SHOWN_ITEMS).map((item) => (
                    <tr key={item.issue_id} className="border-t border-subtle">
                      <td className="max-w-80 py-1.5 pr-3">
                        <span className="text-secondary">{item.issue_key}</span>{" "}
                        <span className="text-primary">{item.issue_name}</span>
                      </td>
                      {columns.map((s) => {
                        const secs = item.statuses[s.id] ?? 0;
                        return (
                          <td
                            key={s.id}
                            className={`px-2 py-1.5 text-right tabular-nums ${
                              item.current_state === s.id ? "font-medium text-[#0052CC]" : "text-secondary"
                            }`}
                          >
                            {secs > 0 ? formatDuration(secs) : "–"}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </ReportCard>
        </>
      )}
    </div>
  );
}
