/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { Area, CartesianGrid, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import useSWR from "swr";
import type { TCreatedVsResolvedPoint } from "@/services/reports.service";
import { reportsService } from "@/services/reports.service";
import {
  ChartLoadingSkeleton,
  formatShortDate,
  KpiCard,
  ReportCard,
  ReportEmptyState,
  SegmentedControl,
  SelectControl,
} from "./ui";

type DisplayMode = "cumulative" | "daily";

function CreatedVsResolvedTooltip({
  active,
  payload,
  mode,
}: {
  active?: boolean;
  payload?: { payload: TCreatedVsResolvedPoint }[];
  mode: DisplayMode;
}) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload;
  const createdVal = mode === "cumulative" ? row.cumulative_created : row.created;
  const resolvedVal = mode === "cumulative" ? row.cumulative_resolved : row.resolved;
  return (
    <div className="shadow-md rounded-md border border-subtle bg-surface-1 px-3 py-2 text-12">
      <div className="mb-1.5 font-semibold text-primary">{formatShortDate(row.date)}</div>
      <div className="flex flex-col gap-1 tabular-nums">
        <div className="flex items-center justify-between gap-4">
          <span className="text-warning-primary">Created</span>
          <span className="font-semibold text-primary">{createdVal}</span>
        </div>
        <div className="flex items-center justify-between gap-4">
          <span className="text-success-primary">Resolved</span>
          <span className="font-semibold text-primary">{resolvedVal}</span>
        </div>
        <div className="flex items-center justify-between gap-4 border-t border-subtle pt-1">
          <span className="text-tertiary">Net delta</span>
          <span className="font-medium text-secondary">
            {createdVal - resolvedVal > 0 ? `+${createdVal - resolvedVal}` : createdVal - resolvedVal}
          </span>
        </div>
      </div>
    </div>
  );
}

export function CreatedVsResolvedReport({ workspaceSlug, projectId }: { workspaceSlug: string; projectId: string }) {
  const [days, setDays] = useState<number>(30);
  const [mode, setMode] = useState<DisplayMode>("cumulative");

  const { data, error, isLoading } = useSWR(
    ["report-created-vs-resolved", workspaceSlug, projectId, days],
    () => reportsService.createdVsResolved(workspaceSlug, projectId, days),
    { keepPreviousData: true }
  );

  if (isLoading && !data) return <ChartLoadingSkeleton />;
  if (error) {
    return (
      <ReportEmptyState title="Unable to load Created vs Resolved" body="Could not fetch created and resolved data." />
    );
  }
  if (!data) return null;

  const net = data.total_created - data.total_resolved;
  const createdKey = mode === "cumulative" ? "cumulative_created" : "created";
  const resolvedKey = mode === "cumulative" ? "cumulative_resolved" : "resolved";

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SegmentedControl
          value={mode}
          onChange={setMode}
          options={[
            { value: "cumulative", label: "Cumulative" },
            { value: "daily", label: "Daily counts" },
          ]}
        />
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

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <KpiCard label="Created" value={String(data.total_created)} tone="danger" hint={`Last ${data.days} days`} />
        <KpiCard label="Resolved" value={String(data.total_resolved)} tone="success" hint={`Last ${data.days} days`} />
        <KpiCard
          label="Net backlog change"
          value={net > 0 ? `+${net}` : String(net)}
          tone={net > 0 ? "danger" : net < 0 ? "success" : "default"}
          hint={net > 0 ? "Backlog growing" : net < 0 ? "Backlog shrinking" : "Balanced inflow"}
        />
      </div>

      <ReportCard
        title="Created vs resolved"
        subtitle={`${formatShortDate(data.start_date)} → ${formatShortDate(data.end_date)}`}
      >
        <div className="h-[360px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={data.series} margin={{ top: 10, right: 16, left: 0, bottom: 4 }}>
              <defs>
                <linearGradient id="createdFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#F59E0B" stopOpacity={0.18} />
                  <stop offset="95%" stopColor="#F59E0B" stopOpacity={0.01} />
                </linearGradient>
                <linearGradient id="resolvedFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#22C55E" stopOpacity={0.18} />
                  <stop offset="95%" stopColor="#22C55E" stopOpacity={0.01} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="currentColor" className="text-subtle opacity-40" />
              <XAxis
                dataKey="date"
                tickFormatter={(v: string) => formatShortDate(v)}
                tick={{ fontSize: 11 }}
                stroke="currentColor"
                className="text-tertiary"
              />
              <YAxis tick={{ fontSize: 11 }} stroke="currentColor" className="text-tertiary" width={40} />
              <Tooltip content={<CreatedVsResolvedTooltip mode={mode} />} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Area
                type="monotone"
                dataKey={createdKey}
                name="Created"
                stroke="#F59E0B"
                strokeWidth={2}
                fill="url(#createdFill)"
                dot={false}
              />
              <Line
                type="monotone"
                dataKey={resolvedKey}
                name="Resolved"
                stroke="#22C55E"
                strokeWidth={2.5}
                dot={false}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </ReportCard>
    </div>
  );
}
