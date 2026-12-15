/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import { observer } from "mobx-react";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { Avatar } from "@makeplane/propel/components/avatar";
import { getFileURL } from "@plane/utils";
import { useMember } from "@/hooks/store/use-member";
import { planningService } from "@/components/gantt-chart/planning/planning.service";

const CAP_KEY = "workload-hours-per-week";
const fmtWeek = (iso: string) =>
  new Date(iso + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short" });
const hours = (m: number) => (m / 60).toLocaleString(undefined, { maximumFractionDigits: 1 });

/** Quiet blue scale; over capacity turns amber (never red). */
function cellClass(ratio: number) {
  if (ratio <= 0) return "text-placeholder";
  if (ratio > 1) return "bg-[#FFF0B3] text-[#974F0C] font-medium";
  if (ratio > 0.75) return "bg-[#B3D4FF] text-[#0747A6]";
  if (ratio > 0.4) return "bg-[#DEEBFF] text-[#0747A6]";
  return "bg-[#F4F8FF] text-[#0747A6]";
}

export const WorkloadPage = observer(function WorkloadPage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const { getUserDetails } = useMember();
  const [weeks, setWeeks] = useState(8);
  const [capacity, setCapacity] = useState(40);
  useEffect(() => {
    const saved = Number(localStorage.getItem(CAP_KEY));
    if (saved > 0) setCapacity(saved);
  }, []);
  const { data, isLoading, error } = useSWR(slug ? ["workload", slug, weeks] : null, () =>
    planningService.workload(slug, { weeks })
  );
  const cap = Math.max(1, capacity) * 60;

  const rows = (data?.people ?? []).map((p) => {
    const user = p.user === "unassigned" ? undefined : getUserDetails(p.user);
    return {
      id: p.user,
      name: p.user === "unassigned" ? "Unassigned" : (user?.display_name ?? "Former member"),
      avatar: user?.avatar_url,
      minutes: p.minutes,
      total: p.minutes.reduce((a, b) => a + b, 0),
    };
  });
  rows.sort((a, b) => (a.id === "unassigned" ? 1 : b.id === "unassigned" ? -1 : b.total - a.total));

  return (
    <div className="flex flex-col gap-4 p-1">
      <div className="flex flex-wrap items-center gap-4 text-13 text-secondary">
        <p className="text-primary">
          Assigned work (remaining estimate, spread over each item's dates) against capacity.
        </p>
        <span className="flex-1" />
        <label className="flex items-center gap-2">
          Capacity
          <input
            type="number"
            min={1}
            max={168}
            value={capacity}
            onChange={(e) => {
              const v = Number(e.target.value);
              setCapacity(v);
              if (v > 0) localStorage.setItem(CAP_KEY, String(v));
            }}
            className="w-16 rounded-md border border-subtle bg-surface-1 px-2 py-1 text-13 text-primary"
          />
          h / week
        </label>
        <select
          value={weeks}
          onChange={(e) => setWeeks(Number(e.target.value))}
          className="rounded-md border border-subtle bg-surface-1 px-2 py-1 text-13 text-primary"
          aria-label="Weeks shown"
        >
          {[4, 8, 12, 26].map((w) => (
            <option key={w} value={w}>
              {w} weeks
            </option>
          ))}
        </select>
      </div>

      {isLoading && <p className="text-13 text-tertiary">Loading workload...</p>}
      {error && <p className="text-13 text-tertiary">Workload isn't available (it is for staff only).</p>}
      {data && rows.length === 0 && (
        <p className="py-10 text-center text-13 text-tertiary">
          Nothing to show. Add estimates and dates to open work items to see the workload.
        </p>
      )}
      {data && rows.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full border-separate border-spacing-0 text-13">
            <thead>
              <tr className="text-left text-12 text-tertiary">
                <th className="sticky left-0 bg-surface-1 py-2 pr-4 font-medium">Person</th>
                {data.week_starts.map((w) => (
                  <th key={w} className="min-w-16 px-1 py-2 text-center font-medium">
                    {fmtWeek(w)}
                  </th>
                ))}
                <th className="px-3 py-2 text-right font-medium">Total</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td className="sticky left-0 border-t border-subtle bg-surface-1 py-2 pr-4">
                    <span className="flex items-center gap-2 text-primary">
                      {r.id !== "unassigned" && (
                        <Avatar
                          fallback={r.name.slice(0, 1)}
                          src={r.avatar ? getFileURL(r.avatar) : undefined}
                          size="sm"
                        />
                      )}
                      {r.name}
                    </span>
                  </td>
                  {r.minutes.map((m, i) => (
                    // oxlint-disable-next-line react/no-array-index-key -- cells are positional: one per day column, no stable id
                    <td key={i} className="border-t border-subtle p-0.5 text-center">
                      <div
                        className={`rounded px-1 py-1.5 tabular-nums ${cellClass(m / cap)}`}
                        title={`${hours(m)}h of ${capacity}h (${Math.round((m / cap) * 100)}%)`}
                      >
                        {m > 0 ? `${hours(m)}h` : "-"}
                      </div>
                    </td>
                  ))}
                  <td className="border-t border-subtle px-3 text-right text-secondary tabular-nums">
                    {hours(r.total)}h
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {data.unplanned_minutes > 0 && (
            <p className="mt-3 text-12 text-tertiary">
              {hours(data.unplanned_minutes)}h of estimated work has no dates and is not counted above.
            </p>
          )}
        </div>
      )}
    </div>
  );
});
