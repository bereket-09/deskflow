/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import {
  CartesianGrid,
  ComposedChart,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useState } from "react";
import useSWR from "swr";
import type { TControlChartPoint } from "@/services/reports.service";
import { reportsService } from "@/services/reports.service";
import { ChartLoadingSkeleton, formatShortDate, KpiCard, ReportCard, ReportEmptyState, SelectControl } from "./ui";

export function ControlChartReport({ workspaceSlug, projectId }: { workspaceSlug: string; projectId: string }) {
  const [days, setDays] = useState(60);
  const { data, error, isLoading } = useSWR(
    ["report-control-chart", workspaceSlug, projectId, days],
    () => reportsService.controlChart(workspaceSlug, projectId, days),
    { keepPreviousData: true }
  );
  if (isLoading && !data) return <ChartLoadingSkeleton />;
  if (error || !data)
    return <ReportEmptyState title="Unable to load control chart" body="Could not fetch cycle times." />;
  const plot = data.points.map((p) => ({ ...p, t: new Date(p.resolved_at).getTime() }));
  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-end gap-2">
        <span className="text-12 text-tertiary">Period</span>
        <SelectControl value={days} onChange={(e) => setDays(Number(e.target.value))}>
          <option value={30}>Last 30 days</option>
          <option value={60}>Last 60 days</option>
          <option value={90}>Last 90 days</option>
          <option value={180}>Last 180 days</option>
        </SelectControl>
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <KpiCard label="Resolved items" value={String(data.count)} hint={`Last ${data.days} days`} />
        <KpiCard label="Average cycle time" value={`${data.average_days}d`} tone="accent" hint="Started to resolved" />
        <KpiCard label="Median" value={`${data.median_days}d`} />
        <KpiCard label="85th percentile" value={`${data.p85_days}d`} hint="85% finish within this" />
      </div>
      <ReportCard title="Cycle time" subtitle="Each dot is a resolved work item: first moved to in progress until done">
        {plot.length === 0 ? (
          <ReportEmptyState title="Nothing resolved" body="No items were resolved in this period." />
        ) : (
          <div className="h-[340px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart margin={{ top: 10, right: 16, left: 0, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="currentColor" className="text-subtle opacity-40" />
                <XAxis
                  type="number"
                  dataKey="t"
                  domain={["dataMin", "dataMax"]}
                  tickFormatter={(v: number) => formatShortDate(new Date(v).toISOString())}
                  tick={{ fontSize: 11 }}
                  stroke="currentColor"
                  className="text-tertiary"
                />
                <YAxis
                  type="number"
                  dataKey="days"
                  tick={{ fontSize: 11 }}
                  unit="d"
                  width={44}
                  stroke="currentColor"
                  className="text-tertiary"
                />
                <ReferenceLine
                  y={data.average_days}
                  stroke="#94A3B8"
                  strokeDasharray="6 4"
                  label={{ value: "avg", fontSize: 11, position: "right" }}
                />
                <ReferenceLine
                  y={data.p85_days}
                  stroke="#3F76FF"
                  strokeDasharray="2 4"
                  label={{ value: "p85", fontSize: 11, position: "right" }}
                />
                <Tooltip
                  content={({ active, payload }) => {
                    const row = active
                      ? (payload?.[0]?.payload as (TControlChartPoint & { t: number }) | undefined)
                      : undefined;
                    if (!row) return null;
                    return (
                      <div className="shadow-md rounded-md border border-subtle bg-surface-1 px-3 py-2 text-12">
                        <div className="font-semibold text-primary">{row.issue_key}</div>
                        <div className="text-secondary">{row.issue_name}</div>
                        <div className="text-tertiary tabular-nums">
                          {row.days} days, resolved {formatShortDate(row.resolved_at)}
                        </div>
                      </div>
                    );
                  }}
                />
                <Scatter data={plot} fill="#3F76FF" />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        )}
      </ReportCard>
    </div>
  );
}
