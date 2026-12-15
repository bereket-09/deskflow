/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { Area, AreaChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import useSWR from "swr";
import { cn } from "@plane/utils";
import type { TCumulativeFlowPoint, TStateGroupKey } from "@/services/reports.service";
import { reportsService } from "@/services/reports.service";
import { ChartLoadingSkeleton, formatShortDate, KpiCard, ReportCard, ReportEmptyState, SelectControl } from "./ui";

const GROUP_META: { key: TStateGroupKey; label: string; color: string }[] = [
  { key: "completed", label: "Completed", color: "#22C55E" },
  { key: "started", label: "Started", color: "#3B82F6" },
  { key: "unstarted", label: "Unstarted", color: "#8B5CF6" },
  { key: "backlog", label: "Backlog", color: "#94A3B8" },
  { key: "cancelled", label: "Cancelled", color: "#CBD5E1" },
];

function CfdTooltip({ active, payload }: { active?: boolean; payload?: { payload: TCumulativeFlowPoint }[] }) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload;
  const total = row.completed + row.started + row.unstarted + row.backlog + row.cancelled;
  return (
    <div className="shadow-md rounded-md border border-subtle bg-surface-1 px-3 py-2 text-12">
      <div className="mb-1.5 font-semibold text-primary">{formatShortDate(row.date)}</div>
      <div className="flex flex-col gap-1 tabular-nums">
        {GROUP_META.map((g) => (
          <div key={g.key} className="flex items-center justify-between gap-4">
            <span className="flex items-center gap-1.5 text-secondary">
              <span className="size-2 rounded-xs" style={{ backgroundColor: g.color }} />
              {g.label}
            </span>
            <span className="font-medium text-primary">{row[g.key]}</span>
          </div>
        ))}
        <div className="flex items-center justify-between gap-4 border-t border-subtle pt-1">
          <span className="text-tertiary">Total</span>
          <span className="font-semibold text-primary">{total}</span>
        </div>
      </div>
    </div>
  );
}

export function CumulativeFlowReport({ workspaceSlug, projectId }: { workspaceSlug: string; projectId: string }) {
  const [days, setDays] = useState<number>(30);
  const [hidden, setHidden] = useState<Record<TStateGroupKey, boolean>>({
    backlog: false,
    unstarted: false,
    started: false,
    completed: false,
    cancelled: true,
  });

  const { data, error, isLoading } = useSWR(
    ["report-cfd", workspaceSlug, projectId, days],
    () => reportsService.cumulativeFlow(workspaceSlug, projectId, days),
    { keepPreviousData: true }
  );

  if (isLoading && !data) return <ChartLoadingSkeleton />;
  if (error) {
    return <ReportEmptyState title="Unable to load Cumulative Flow" body="Could not fetch state group history." />;
  }
  if (!data) return null;

  const latest = data.series[data.series.length - 1];
  const totalItems = latest
    ? latest.backlog + latest.unstarted + latest.started + latest.completed + latest.cancelled
    : 0;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {GROUP_META.map((g) => {
            const isHidden = hidden[g.key];
            return (
              <button
                key={g.key}
                type="button"
                onClick={() => setHidden((prev) => ({ ...prev, [g.key]: !prev[g.key] }))}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-12 font-medium transition-colors",
                  isHidden
                    ? "border-subtle bg-layer-1 text-tertiary opacity-60"
                    : "border-subtle bg-surface-1 text-primary"
                )}
              >
                <span className="size-2 rounded-xs" style={{ backgroundColor: g.color }} />
                {g.label}
              </button>
            );
          })}
        </div>
        <div className="flex items-center gap-2">
          <span className="text-12 text-tertiary">Period</span>
          <SelectControl value={days} onChange={(e) => setDays(Number(e.target.value))}>
            <option value={14}>Last 14 days</option>
            <option value={30}>Last 30 days</option>
            <option value={60}>Last 60 days</option>
            <option value={90}>Last 90 days</option>
          </SelectControl>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <KpiCard label="Total tracked" value={String(totalItems)} hint="Current active project scope" />
        <KpiCard
          label="In progress (WIP)"
          value={String(latest?.started ?? 0)}
          tone="accent"
          hint="Currently started"
        />
        <KpiCard label="Completed" value={String(latest?.completed ?? 0)} tone="success" hint="Done items" />
        <KpiCard
          label="Queued"
          value={String((latest?.backlog ?? 0) + (latest?.unstarted ?? 0))}
          hint="Backlog + Unstarted"
        />
      </div>

      <ReportCard
        title="Cumulative flow diagram"
        subtitle={`${formatShortDate(data.start_date)} → ${formatShortDate(data.end_date)} · Daily work item counts by state group`}
      >
        <div className="h-[360px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data.series} margin={{ top: 10, right: 16, left: 0, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="currentColor" className="text-subtle opacity-40" />
              <XAxis
                dataKey="date"
                tickFormatter={(v: string) => formatShortDate(v)}
                tick={{ fontSize: 11 }}
                stroke="currentColor"
                className="text-tertiary"
              />
              <YAxis tick={{ fontSize: 11 }} stroke="currentColor" className="text-tertiary" width={40} />
              <Tooltip content={<CfdTooltip />} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              {GROUP_META.filter((g) => !hidden[g.key]).map((g) => (
                <Area
                  key={g.key}
                  type="monotone"
                  dataKey={g.key}
                  name={g.label}
                  stackId="cfd"
                  stroke={g.color}
                  fill={g.color}
                  fillOpacity={0.55}
                />
              ))}
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </ReportCard>
    </div>
  );
}
