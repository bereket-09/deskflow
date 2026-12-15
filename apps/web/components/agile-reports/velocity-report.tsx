/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import useSWR from "swr";
import type { TVelocitySprint } from "@/services/reports.service";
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

type VelocityUnit = "points" | "count";

function VelocityTooltip({
  active,
  payload,
  unit,
}: {
  active?: boolean;
  payload?: { payload: TVelocitySprint }[];
  unit: VelocityUnit;
}) {
  if (!active || !payload?.length) return null;
  const s = payload[0].payload;
  const committed = unit === "points" ? s.committed_points : s.committed_count;
  const completed = unit === "points" ? s.completed_points : s.completed_count;
  const pct = committed > 0 ? Math.round((completed / committed) * 100) : 0;

  return (
    <div className="shadow-md rounded-md border border-subtle bg-surface-1 px-3 py-2 text-12">
      <div className="mb-1 font-semibold text-primary">{s.name}</div>
      <div className="mb-1.5 text-11 text-tertiary">
        {formatShortDate(s.started_at ?? s.start_date)} → {formatShortDate(s.completed_at ?? s.end_date)}
      </div>
      <div className="flex flex-col gap-1 tabular-nums">
        <div className="flex items-center justify-between gap-4">
          <span className="text-secondary">Committed</span>
          <span className="font-medium text-primary">{committed}</span>
        </div>
        <div className="flex items-center justify-between gap-4">
          <span className="text-success-primary">Completed</span>
          <span className="font-semibold text-success-primary">{completed}</span>
        </div>
        <div className="flex items-center justify-between gap-4 border-t border-subtle pt-1">
          <span className="text-tertiary">Delivery rate</span>
          <span className="font-medium text-primary">{pct}%</span>
        </div>
      </div>
    </div>
  );
}

export function VelocityReport({ workspaceSlug, projectId }: { workspaceSlug: string; projectId: string }) {
  const [limit, setLimit] = useState<number>(7);
  const [unit, setUnit] = useState<VelocityUnit>("points");

  const { data, error, isLoading } = useSWR(
    ["report-velocity", workspaceSlug, projectId, limit],
    () => reportsService.velocity(workspaceSlug, projectId, limit),
    { keepPreviousData: true }
  );

  if (isLoading && !data) return <ChartLoadingSkeleton />;
  if (error) {
    return <ReportEmptyState title="Unable to load velocity" body="Could not fetch closed sprints velocity." />;
  }
  if (!data) return null;

  const avg = unit === "points" ? data.average_completed_points : data.average_completed_count;
  const last = data.sprints[data.sprints.length - 1];
  const lastCompleted = last ? (unit === "points" ? last.completed_points : last.completed_count) : 0;
  const totalCommitted = data.sprints.reduce(
    (s, r) => s + (unit === "points" ? r.committed_points : r.committed_count),
    0
  );
  const totalCompleted = data.sprints.reduce(
    (s, r) => s + (unit === "points" ? r.completed_points : r.completed_count),
    0
  );
  const accuracy = totalCommitted > 0 ? Math.round((totalCompleted / totalCommitted) * 100) : 0;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SegmentedControl
          value={unit}
          onChange={setUnit}
          options={[
            { value: "points", label: "Story points" },
            { value: "count", label: "Work items" },
          ]}
        />
        <div className="flex items-center gap-2">
          <span className="text-12 text-tertiary">Closed sprints</span>
          <SelectControl value={limit} onChange={(e) => setLimit(Number(e.target.value))}>
            <option value={5}>Last 5</option>
            <option value={7}>Last 7</option>
            <option value={10}>Last 10</option>
            <option value={15}>Last 15</option>
          </SelectControl>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <KpiCard
          label="Average velocity"
          value={`${avg} ${unit === "points" ? "pts" : "items"}`}
          tone="accent"
          hint={`Across ${data.sprints.length} closed sprint${data.sprints.length === 1 ? "" : "s"}`}
        />
        <KpiCard
          label="Last sprint completed"
          value={`${lastCompleted} ${unit === "points" ? "pts" : "items"}`}
          tone="success"
          hint={last ? last.name : "No closed sprints yet"}
        />
        <KpiCard
          label="Commitment reliability"
          value={`${accuracy}%`}
          hint={`${totalCompleted} of ${totalCommitted} committed`}
        />
      </div>

      <ReportCard
        title="Velocity chart"
        subtitle="Committed work at sprint start vs completed work across closed sprints"
      >
        {data.sprints.length === 0 ? (
          <ReportEmptyState
            title="No closed sprints yet"
            body="Complete a sprint to measure team velocity and commitment accuracy."
          />
        ) : (
          <div className="h-[340px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.sprints} margin={{ top: 12, right: 16, left: 0, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="currentColor" className="text-subtle opacity-40" />
                <XAxis dataKey="name" tick={{ fontSize: 11 }} stroke="currentColor" className="text-tertiary" />
                <YAxis tick={{ fontSize: 11 }} stroke="currentColor" className="text-tertiary" width={40} />
                <Tooltip content={<VelocityTooltip unit={unit} />} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                {avg > 0 && (
                  <ReferenceLine
                    y={avg}
                    stroke="#3F76FF"
                    strokeDasharray="4 4"
                    label={{
                      value: `Avg ${avg}`,
                      position: "right",
                      fill: "#3F76FF",
                      fontSize: 11,
                    }}
                  />
                )}
                <Bar
                  dataKey={unit === "points" ? "committed_points" : "committed_count"}
                  name="Committed"
                  fill="#94A3B8"
                  radius={[4, 4, 0, 0]}
                  maxBarSize={44}
                />
                <Bar
                  dataKey={unit === "points" ? "completed_points" : "completed_count"}
                  name="Completed"
                  fill="#22C55E"
                  radius={[4, 4, 0, 0]}
                  maxBarSize={44}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </ReportCard>

      {data.sprints.length > 0 && (
        <ReportCard title="Sprint breakdown">
          <div className="overflow-x-auto">
            <table className="w-full text-13">
              <thead>
                <tr className="border-b border-subtle text-left text-11 tracking-wide text-tertiary uppercase">
                  <th className="py-2 pr-3 font-medium">Sprint</th>
                  <th className="py-2 pr-3 font-medium">Dates</th>
                  <th className="py-2 pr-3 text-right font-medium">Committed (pts)</th>
                  <th className="py-2 pr-3 text-right font-medium">Completed (pts)</th>
                  <th className="py-2 pr-3 text-right font-medium">Committed (items)</th>
                  <th className="py-2 text-right font-medium">Completed (items)</th>
                </tr>
              </thead>
              <tbody>
                {/* oxlint-disable-next-line unicorn/no-array-reverse -- reverses a fresh spread copy (tsconfig lib predates ES2023 Array#toReversed) */}
                {[...data.sprints].reverse().map((s) => (
                  <tr key={s.id} className="border-b border-subtle last:border-b-0">
                    <td className="py-2 pr-3 font-medium text-primary">{s.name}</td>
                    <td className="py-2 pr-3 whitespace-nowrap text-secondary">
                      {formatShortDate(s.started_at ?? s.start_date)} → {formatShortDate(s.completed_at ?? s.end_date)}
                    </td>
                    <td className="py-2 pr-3 text-right text-secondary tabular-nums">{s.committed_points}</td>
                    <td className="py-2 pr-3 text-right font-semibold text-success-primary tabular-nums">
                      {s.completed_points}
                    </td>
                    <td className="py-2 pr-3 text-right text-secondary tabular-nums">{s.committed_count}</td>
                    <td className="py-2 text-right font-medium text-primary tabular-nums">{s.completed_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ReportCard>
      )}
    </div>
  );
}
