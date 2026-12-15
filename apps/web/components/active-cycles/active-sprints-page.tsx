/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { Link } from "react-router";
import useSWR from "swr";
import { agileService } from "@/services/agile.service";

const fmt = (d: string | null) =>
  d ? new Date(d).toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "—";

function daysLeft(end: string | null) {
  if (!end) return "";
  const days = Math.ceil((new Date(end).getTime() - Date.now()) / 86_400_000);
  if (days < 0) return "ended";
  return days === 0 ? "ends today" : `${days} day${days === 1 ? "" : "s"} left`;
}

/** Fork: every running sprint across your boards, in place of Plane's paid "Active cycles" teaser. */
export function ActiveSprintsPage({ workspaceSlug }: { workspaceSlug: string }) {
  const { data, error } = useSWR(["active-sprints", workspaceSlug], () => agileService.activeSprints(workspaceSlug), {
    revalidateOnFocus: false,
  });
  return (
    <div className="h-full overflow-y-auto px-8 py-6">
      <h1 className="text-h4-semibold text-primary">Active sprints</h1>
      <p className="mt-1 text-13 text-tertiary">Sprints running now on the boards you work on.</p>
      {error && <p className="mt-6 text-13 text-tertiary">Couldn't load sprints.</p>}
      {!data && !error && <p className="mt-6 text-13 text-tertiary">Loading…</p>}
      {data && data.length === 0 && <p className="mt-6 text-13 text-tertiary">No sprint is running right now.</p>}
      {data && data.length > 0 && (
        <div className="mt-5 flex max-w-4xl flex-col divide-y divide-subtle rounded-md border border-subtle">
          {data.map((s) => {
            const pct = s.total ? Math.round((s.done / s.total) * 100) : 0;
            const ip = s.total ? Math.round((s.in_progress / s.total) * 100) : 0;
            return (
              <Link
                key={s.id}
                to={`/${workspaceSlug}/projects/${s.project.id}/board/`}
                className="grid grid-cols-[minmax(0,1fr)_10rem_14rem] items-center gap-4 px-4 py-3 hover:bg-layer-1"
              >
                <div className="min-w-0">
                  <div className="truncate text-13 font-medium text-primary">{s.name}</div>
                  <div className="truncate text-12 text-tertiary">
                    {s.project.name} · {s.project.identifier}
                  </div>
                </div>
                <div className="text-12 text-secondary tabular-nums">
                  {fmt(s.start_date)} – {fmt(s.end_date)}
                  <div className="text-tertiary">{daysLeft(s.end_date)}</div>
                </div>
                <div>
                  <div className="flex h-1.5 overflow-hidden rounded-full bg-[#DFE1E6]">
                    <div className="bg-[#36B37E]" style={{ width: `${pct}%` }} />
                    <div className="bg-[#4C9AFF]" style={{ width: `${ip}%` }} />
                  </div>
                  <div className="mt-1 text-12 text-tertiary tabular-nums">
                    {s.done} of {s.total} done · {s.in_progress} in progress
                  </div>
                </div>
              </Link>
            );
          })}
        </div>
      )}
    </div>
  );
}
