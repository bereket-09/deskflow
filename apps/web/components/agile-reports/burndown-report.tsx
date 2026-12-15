/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import Link from "next/link";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ReferenceArea,
  ReferenceDot,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import useSWR from "swr";
import { cn } from "@plane/utils";
import type { TBurndownPoint, TReportMetric } from "@/services/reports.service";
import { reportsService } from "@/services/reports.service";
import { ChartLoadingSkeleton, formatMetricValue, formatShortDate, KpiCard, ReportCard, ReportEmptyState } from "./ui";

const METRIC_LABEL: Record<TReportMetric, string> = {
  points: "Story points",
  count: "Work items",
  time: "Time remaining",
};

function BurndownTooltip({
  active,
  payload,
  metric,
}: {
  active?: boolean;
  payload?: { payload: TBurndownPoint }[];
  metric: TReportMetric;
}) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload;
  return (
    <div className="shadow-md rounded-md border border-subtle bg-surface-1 px-3 py-2 text-12">
      <div className="mb-1.5 font-semibold text-primary">{formatShortDate(row.date)}</div>
      <div className="flex flex-col gap-1 tabular-nums">
        <div className="flex items-center justify-between gap-4">
          <span className="text-tertiary">Ideal</span>
          <span className="font-medium text-secondary">{formatMetricValue(row.ideal, metric)}</span>
        </div>
        <div className="flex items-center justify-between gap-4">
          <span className="text-accent-primary">Remaining</span>
          <span className="font-semibold text-primary">
            {row.remaining !== null ? formatMetricValue(row.remaining, metric) : "Future"}
          </span>
        </div>
        {row.completed_today > 0 && (
          <div className="flex items-center justify-between gap-4 border-t border-subtle pt-1">
            <span className="text-success-primary">Completed</span>
            <span className="font-medium text-success-primary">-{formatMetricValue(row.completed_today, metric)}</span>
          </div>
        )}
        {row.added_today > 0 && (
          <div className="flex items-center justify-between gap-4">
            <span className="text-warning-primary">Scope added</span>
            <span className="font-medium text-warning-primary">+{formatMetricValue(row.added_today, metric)}</span>
          </div>
        )}
        {row.removed_today > 0 && (
          <div className="flex items-center justify-between gap-4">
            <span className="text-secondary">Scope removed</span>
            <span className="font-medium text-secondary">-{formatMetricValue(row.removed_today, metric)}</span>
          </div>
        )}
      </div>
    </div>
  );
}

export function BurndownReport({
  workspaceSlug,
  projectId,
  sprintId,
  metric,
}: {
  workspaceSlug: string;
  projectId: string;
  sprintId: string;
  metric: TReportMetric;
}) {
  const [skipWeekends, setSkipWeekends] = useState(true);
  const { data, error, isLoading } = useSWR(
    sprintId ? ["report-burndown", workspaceSlug, projectId, sprintId, metric, skipWeekends] : null,
    () => reportsService.burndown(workspaceSlug, projectId, sprintId, metric, skipWeekends),
    { keepPreviousData: true }
  );

  if (!sprintId) {
    return <ReportEmptyState title="No sprint selected" body="Create or select a sprint to view its burndown chart." />;
  }
  if (isLoading && !data) return <ChartLoadingSkeleton />;
  if (error) {
    return (
      <ReportEmptyState title="Unable to load burndown" body="Make sure this sprint belongs to the current project." />
    );
  }
  if (!data) return null;

  const netScope = data.scope_changes.reduce((acc, s) => acc + (s.type === "added" ? s.value : -s.value), 0);

  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <KpiCard
          label="Committed at start"
          value={formatMetricValue(data.initial_value, metric)}
          hint={METRIC_LABEL[metric]}
        />
        <KpiCard
          label="Completed"
          value={formatMetricValue(data.completed_value, metric)}
          tone="success"
          hint="Resolved during sprint"
        />
        <KpiCard
          label="Remaining"
          value={formatMetricValue(data.remaining_value, metric)}
          tone="accent"
          hint="Current open scope"
        />
        <KpiCard
          label="Scope change"
          value={`${netScope > 0 ? "+" : ""}${formatMetricValue(netScope, metric)}`}
          tone={netScope > 0 ? "danger" : "default"}
          hint={`${data.scope_changes.length} event${data.scope_changes.length === 1 ? "" : "s"}`}
        />
      </div>

      <ReportCard
        title="Sprint burndown"
        subtitle={
          data.has_dates
            ? `${formatShortDate(data.sprint.start_date ?? data.sprint.started_at)} → ${formatShortDate(data.sprint.end_date ?? data.sprint.completed_at)}`
            : "Unscheduled sprint"
        }
      >
        {!data.has_dates || data.series.length === 0 ? (
          <ReportEmptyState
            title="Sprint dates not set"
            body="Set a start and end date (or start the sprint) to plot the ideal guideline and daily burndown."
          />
        ) : (
          <div className="flex flex-col gap-2">
            <label className="flex items-center gap-1.5 self-end text-12 text-tertiary">
              <input type="checkbox" checked={skipWeekends} onChange={(e) => setSkipWeekends(e.target.checked)} />
              Skip weekends in the ideal line
            </label>
            <div className="h-[340px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={data.series} margin={{ top: 10, right: 16, left: 0, bottom: 4 }}>
                  <defs>
                    <linearGradient id="burndownFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#3F76FF" stopOpacity={0.22} />
                      <stop offset="95%" stopColor="#3F76FF" stopOpacity={0.02} />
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
                  <YAxis
                    tickFormatter={(v: number) => (metric === "time" ? `${Math.round(v / 60)}h` : String(v))}
                    tick={{ fontSize: 11 }}
                    stroke="currentColor"
                    className="text-tertiary"
                    width={44}
                  />
                  {data.series
                    .filter((d) => d.non_working)
                    .map((d) => (
                      <ReferenceArea
                        key={`nw-${d.date}`}
                        x1={d.date}
                        x2={d.date}
                        fill="currentColor"
                        className="text-layer-2"
                        fillOpacity={0.5}
                        ifOverflow="visible"
                      />
                    ))}
                  {data.series
                    .filter((d) => d.remaining !== null && (d.added_today > 0 || d.removed_today > 0))
                    .map((d) => (
                      <ReferenceDot
                        key={`sc-${d.date}`}
                        x={d.date}
                        y={d.remaining as number}
                        r={5}
                        fill={d.added_today > 0 ? "#F59E0B" : "#64748B"}
                        stroke="white"
                        ifOverflow="visible"
                      />
                    ))}
                  <Tooltip content={<BurndownTooltip metric={metric} />} />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Line
                    type="linear"
                    dataKey="ideal"
                    name="Ideal guideline"
                    stroke="#94A3B8"
                    strokeWidth={2}
                    strokeDasharray="6 4"
                    dot={false}
                  />
                  <Area
                    type="monotone"
                    dataKey="remaining"
                    name={`Remaining (${METRIC_LABEL[metric]})`}
                    stroke="#3F76FF"
                    strokeWidth={2.5}
                    fill="url(#burndownFill)"
                    connectNulls={false}
                    dot={{ r: 3, strokeWidth: 1.5, fill: "#3F76FF" }}
                    activeDot={{ r: 5 }}
                  />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
            <p className="text-11 text-tertiary">
              Amber dots mark days when work was added to the sprint, grey dots days when work was removed. Shaded days
              are non-working.
            </p>
          </div>
        )}
      </ReportCard>

      <ReportCard
        title="Scope changes after sprint start"
        subtitle="Work items added to or removed from this sprint after kickoff"
      >
        {data.scope_changes.length === 0 ? (
          <p className="py-4 text-center text-13 text-tertiary">No scope changes recorded during this sprint.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-13">
              <thead>
                <tr className="border-b border-subtle text-left text-11 tracking-wide text-tertiary uppercase">
                  <th className="py-2 pr-3 font-medium">Date</th>
                  <th className="py-2 pr-3 font-medium">Change</th>
                  <th className="py-2 pr-3 font-medium">Work item</th>
                  <th className="py-2 text-right font-medium">{METRIC_LABEL[metric]}</th>
                </tr>
              </thead>
              <tbody>
                {data.scope_changes.map((ev, idx) => (
                  // oxlint-disable-next-line react/no-array-index-key -- scope-change events carry no unique id; index disambiguates repeated issue/timestamp pairs
                  <tr key={`${ev.issue_id}-${ev.timestamp}-${idx}`} className="border-b border-subtle last:border-b-0">
                    <td className="py-2 pr-3 whitespace-nowrap text-secondary">{formatShortDate(ev.date)}</td>
                    <td className="py-2 pr-3">
                      <span
                        className={cn(
                          "inline-flex rounded px-1.5 py-0.5 text-11 font-medium capitalize",
                          ev.type === "added" ? "bg-warning-subtle text-warning-primary" : "bg-layer-2 text-secondary"
                        )}
                      >
                        {ev.type}
                      </span>
                    </td>
                    <td className="py-2 pr-3">
                      <Link
                        href={`/${workspaceSlug}/browse/${ev.issue_key}/`}
                        className="font-mono mr-2 text-12 font-medium text-accent-primary hover:underline"
                      >
                        {ev.issue_key}
                      </Link>
                      <span className="text-primary">{ev.issue_name}</span>
                    </td>
                    <td className="py-2 text-right font-medium text-primary tabular-nums">
                      {ev.type === "added" ? "+" : "-"}
                      {formatMetricValue(ev.value, metric)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </ReportCard>
    </div>
  );
}
