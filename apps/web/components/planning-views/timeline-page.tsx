/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { ChevronDownOutline, ChevronRightOutline } from "@makeplane/propel/icons";
import { cn } from "@plane/utils";
import { planningService } from "@/components/gantt-chart/planning/planning.service";
import type { TTimelineItem } from "@/components/gantt-chart/planning/planning.service";

const DAY = 86_400_000;
const day = (iso: string) => Math.floor(new Date(iso + "T00:00:00Z").getTime() / DAY);
const barClass = (group: string) =>
  group === "completed" ? "bg-[#36B37E]" : group === "started" ? "bg-[#4C9AFF]" : "bg-[#A5ADBA]";

export function TimelinePage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const [px, setPx] = useState(6); // pixels per day
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  // fork: finished work is hidden by default so the view starts with what is planned now
  const [hideDone, setHideDone] = useState(true);
  const scroller = useRef<HTMLDivElement>(null);
  const { data, isLoading, error } = useSWR(slug ? ["ws-timeline", slug] : null, () =>
    planningService.workspaceTimeline(slug)
  );

  const { start, days, groups } = useMemo(() => {
    const results = (data?.results ?? []).filter(
      (r) => !hideDone || (r.state_group !== "completed" && r.state_group !== "cancelled")
    );
    if (results.length === 0)
      return { start: 0, days: 0, groups: [] as { id: string; name: string; items: TTimelineItem[] }[] };
    const today = Math.floor(Date.now() / DAY);
    const lo = Math.min(today - 7, ...results.map((r) => day(r.start_date))) - 3;
    const hi = Math.max(today + 14, ...results.map((r) => day(r.target_date))) + 3;
    const projectGroups = (data?.projects ?? [])
      .map((p) => ({ id: p.id, name: `${p.name} (${p.identifier})`, items: results.filter((r) => r.project === p.id) }))
      .filter((g) => g.items.length > 0);
    return { start: lo, days: hi - lo, groups: projectGroups };
  }, [data, hideDone]);

  const today = Math.floor(Date.now() / DAY);
  const width = days * px;
  const months = useMemo(() => {
    const out: { left: number; label: string }[] = [];
    for (let d = 0; d < days; d++) {
      const dt = new Date((start + d) * DAY);
      // the first column gets a label only if the next month starts more than ~10 days later (no overlap)
      if (dt.getUTCDate() === 1 || (d === 0 && dt.getUTCDate() < 20))
        out.push({
          left: d * px,
          label: dt.toLocaleDateString(undefined, { month: "short", year: "numeric", timeZone: "UTC" }),
        });
    }
    return out;
  }, [start, days, px]);

  // open on today (minus a week), not on the oldest item
  useEffect(() => {
    if (!scroller.current || days === 0) return;
    scroller.current.scrollLeft = Math.max(0, (today - 7 - start) * px);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [start, days, px]);

  const toggle = (id: string) =>
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  return (
    <div className="flex h-full flex-col gap-3 p-1">
      <div className="flex items-center gap-3 text-13 text-secondary">
        <p className="text-primary">Dated work items across every project you are in.</p>
        <span className="flex-1" />
        <label className="flex cursor-pointer items-center gap-1.5">
          <input type="checkbox" checked={hideDone} onChange={(e) => setHideDone(e.target.checked)} />
          Hide done
        </label>
        {[
          ["Weeks", 12],
          ["Months", 4],
          ["Quarters", 1.5],
        ].map(([label, v]) => (
          <button
            key={label}
            type="button"
            onClick={() => setPx(v as number)}
            className={cn("rounded-md px-2 py-1", px === v ? "bg-layer-1 text-primary" : "hover:bg-layer-1")}
          >
            {label}
          </button>
        ))}
      </div>
      {isLoading && <p className="text-13 text-tertiary">Loading timeline...</p>}
      {error && <p className="text-13 text-tertiary">The timeline couldn't be loaded.</p>}
      {data && groups.length === 0 && (
        <p className="py-10 text-center text-13 text-tertiary">No work items with a start and due date yet.</p>
      )}
      {groups.length > 0 && (
        <div ref={scroller} className="min-h-0 flex-1 overflow-auto">
          <div style={{ width: width + 220 }} className="relative">
            <div className="sticky top-0 z-10 flex h-7 bg-surface-1 text-12 text-tertiary">
              <div className="sticky left-0 z-10 w-[220px] shrink-0 bg-surface-1" />
              <div className="relative" style={{ width }}>
                {months.map((m) => (
                  <span key={m.left} className="absolute top-1.5" style={{ left: m.left + 4 }}>
                    {m.label}
                  </span>
                ))}
              </div>
            </div>
            <div
              className="pointer-events-none absolute top-7 bottom-0 z-[1] w-px bg-[#0065FF]"
              style={{ left: 220 + (today - start) * px }}
              title="Today"
            />
            {groups.map((g) => (
              <div key={g.id}>
                <button
                  type="button"
                  onClick={() => toggle(g.id)}
                  className="sticky left-0 flex w-[220px] items-center gap-1 py-1.5 text-13 font-medium text-primary"
                >
                  {collapsed.has(g.id) ? (
                    <ChevronRightOutline className="size-3.5" />
                  ) : (
                    <ChevronDownOutline className="size-3.5" />
                  )}
                  <span className="truncate">{g.name}</span>
                  <span className="font-normal text-12 text-tertiary">{g.items.length}</span>
                </button>
                {!collapsed.has(g.id) &&
                  g.items.map((it) => {
                    const left = (day(it.start_date) - start) * px;
                    const w = Math.max(px * 2, (day(it.target_date) - day(it.start_date) + 1) * px);
                    return (
                      <div key={it.id} className="flex h-7 items-center border-t border-subtle/50 hover:bg-layer-1">
                        <Link
                          href={`/${slug}/browse/${it.key}/`}
                          className="sticky left-0 z-[2] w-[220px] shrink-0 truncate bg-inherit pr-2 pl-5 text-12 text-secondary hover:text-primary"
                          title={it.name}
                        >
                          <span className="text-tertiary">{it.key}</span> {it.name}
                        </Link>
                        <div className="relative h-full" style={{ width }}>
                          <Link
                            href={`/${slug}/browse/${it.key}/`}
                            className={cn("absolute top-1.5 h-4 rounded-sm", barClass(it.state_group))}
                            style={{ left, width: w }}
                            title={`${it.key} ${it.name}\n${it.start_date} to ${it.target_date}`}
                          />
                        </div>
                      </div>
                    );
                  })}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
