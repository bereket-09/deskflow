/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useMemo, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { Avatar } from "@makeplane/propel/components/avatar";
import { cn, getFileURL } from "@plane/utils";
import { EmptyState, SelectInput, TextInput } from "@/components/support/ui";
import { supportService } from "@/services/support.service";
import type { TTimesheetGroupBy } from "@/services/time-tracking.service";
import { formatMinutes, timeTrackingService } from "@/services/time-tracking.service";

type Period = "this_week" | "last_week" | "this_month" | "last_month" | "custom";

const iso = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

function periodRange(period: Period): [string, string] {
  const now = new Date();
  const day = (now.getDay() + 6) % 7; // Monday = 0
  if (period === "this_week") {
    const start = new Date(now);
    start.setDate(now.getDate() - day);
    return [iso(start), iso(now)];
  }
  if (period === "last_week") {
    const end = new Date(now);
    end.setDate(now.getDate() - day - 1);
    const start = new Date(end);
    start.setDate(end.getDate() - 6);
    return [iso(start), iso(end)];
  }
  if (period === "last_month") {
    const start = new Date(now.getFullYear(), now.getMonth() - 1, 1);
    const end = new Date(now.getFullYear(), now.getMonth(), 0);
    return [iso(start), iso(end)];
  }
  return [iso(new Date(now.getFullYear(), now.getMonth(), 1)), iso(now)];
}

const hours = (minutes: number) => (minutes / 60).toLocaleString(undefined, { maximumFractionDigits: 2 });

const GROUP_LABELS: Record<TTimesheetGroupBy, string> = {
  user: "Person",
  customer: "Customer",
  project: "Project",
  issue: "Work item",
  day: "Day",
};

/** Hours logged across the workspace: billable totals per person, customer, project, item or day, plus CSV. */
export function TimesheetPage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const [period, setPeriod] = useState<Period>("this_month");
  const [custom, setCustom] = useState<[string, string]>(periodRange("this_month"));
  const [project, setProject] = useState("");
  const [person, setPerson] = useState("");
  const [billable, setBillable] = useState<"" | "true" | "false">("");
  const [groupBy, setGroupBy] = useState<TTimesheetGroupBy>("user");

  const [from, to] = period === "custom" ? custom : periodRange(period);
  const params = useMemo(() => {
    const p: Record<string, string> = { from, to, group_by: groupBy };
    if (project) p.project = project;
    if (person) p.user = person;
    if (billable) p.billable = billable;
    return p;
  }, [from, to, groupBy, project, person, billable]);

  const { data, isLoading } = useSWR(
    slug ? ["timesheet", slug, JSON.stringify(params)] : null,
    () => timeTrackingService.timesheet(slug, params),
    { keepPreviousData: true }
  );
  const { data: projects } = useSWR(slug ? ["support-projects", slug] : null, () => supportService.listProjects(slug));
  // People who logged anything in the period, for the person filter
  const { data: people } = useSWR(slug ? ["timesheet-people", slug, from, to] : null, () =>
    timeTrackingService.timesheet(slug, { from, to, group_by: "user" })
  );

  const maxGroup = Math.max(...(data?.groups.map((g) => g.minutes) ?? [1]), 1);
  const nonBillable = (data?.total_minutes ?? 0) - (data?.billable_minutes ?? 0);

  return (
    <div className="flex h-full flex-col gap-4 overflow-y-auto px-page-x py-5">
      <div className="flex flex-wrap items-end gap-2">
        <Filter label="Period">
          <SelectInput value={period} onChange={(e) => setPeriod(e.target.value as Period)}>
            <option value="this_week">This week</option>
            <option value="last_week">Last week</option>
            <option value="this_month">This month</option>
            <option value="last_month">Last month</option>
            <option value="custom">Custom…</option>
          </SelectInput>
        </Filter>
        {period === "custom" && (
          <>
            <Filter label="From">
              <TextInput type="date" value={custom[0]} onChange={(e) => setCustom([e.target.value, custom[1]])} />
            </Filter>
            <Filter label="To">
              <TextInput type="date" value={custom[1]} onChange={(e) => setCustom([custom[0], e.target.value])} />
            </Filter>
          </>
        )}
        <Filter label="Project">
          <SelectInput value={project} onChange={(e) => setProject(e.target.value)}>
            <option value="">All projects</option>
            {projects?.map((p) => (
              <option key={p.id} value={p.id}>
                {p.identifier} · {p.name}
              </option>
            ))}
          </SelectInput>
        </Filter>
        <Filter label="Person">
          <SelectInput value={person} onChange={(e) => setPerson(e.target.value)}>
            <option value="">Everyone</option>
            {people?.groups.map((g) =>
              g.key ? (
                <option key={g.key} value={g.key}>
                  {g.label}
                </option>
              ) : null
            )}
          </SelectInput>
        </Filter>
        <Filter label="Billable">
          <SelectInput value={billable} onChange={(e) => setBillable(e.target.value as "" | "true" | "false")}>
            <option value="">All time</option>
            <option value="true">Billable only</option>
            <option value="false">Non-billable only</option>
          </SelectInput>
        </Filter>
        <Filter label="Group by">
          <SelectInput value={groupBy} onChange={(e) => setGroupBy(e.target.value as TTimesheetGroupBy)}>
            {Object.entries(GROUP_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </SelectInput>
        </Filter>
        <a
          href={timeTrackingService.timesheetCsvUrl(
            slug,
            Object.fromEntries(Object.entries(params).filter(([k]) => k !== "group_by"))
          )}
          className="ml-auto inline-flex h-8 items-center rounded-md border border-subtle px-3 text-13 font-medium text-secondary hover:bg-layer-1 hover:text-primary"
        >
          Export CSV
        </a>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi label="Total hours" value={data ? hours(data.total_minutes) : "…"} />
        <Kpi label="Billable hours" value={data ? hours(data.billable_minutes) : "…"} accent />
        <Kpi label="Non-billable hours" value={data ? hours(nonBillable) : "…"} />
        <Kpi label="Entries" value={data ? String(data.entries.length) + (data.truncated ? "+" : "") : "…"} />
      </div>

      {data && data.total_minutes === 0 && !isLoading ? (
        <EmptyState
          title="No time logged in this period"
          body="Log time from any work item with the “Log time” button."
        />
      ) : (
        <>
          <section className="rounded-lg border border-subtle">
            <header className="flex items-center justify-between border-b border-subtle px-4 py-2.5">
              <h3 className="text-13 font-semibold text-primary">By {GROUP_LABELS[groupBy].toLowerCase()}</h3>
              <span className="text-12 text-tertiary">
                {from} → {to}
              </span>
            </header>
            <table className="w-full text-13">
              <thead>
                <tr className="text-left text-11 tracking-wide text-tertiary uppercase">
                  <th className="px-4 py-2 font-medium">{GROUP_LABELS[groupBy]}</th>
                  <th className="w-1/3 px-4 py-2 font-medium" />
                  <th className="px-4 py-2 text-right font-medium">Hours</th>
                  <th className="px-4 py-2 text-right font-medium">Billable</th>
                </tr>
              </thead>
              <tbody>
                {data?.groups.map((g) => (
                  <tr key={`${g.key}-${g.label}`} className="border-t border-subtle">
                    <td className="max-w-80 truncate px-4 py-2 text-primary">{g.label}</td>
                    <td className="px-4 py-2">
                      <div className="h-2 w-full rounded-full bg-layer-2">
                        <div
                          className="h-2 rounded-full bg-accent-primary"
                          style={{ width: `${(g.minutes / maxGroup) * 100}%` }}
                        />
                      </div>
                    </td>
                    <td className="px-4 py-2 text-right font-medium text-primary tabular-nums">{hours(g.minutes)}</td>
                    <td className="px-4 py-2 text-right text-secondary tabular-nums">{hours(g.billable_minutes)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>

          <section className="rounded-lg border border-subtle">
            <header className="border-b border-subtle px-4 py-2.5">
              <h3 className="text-13 font-semibold text-primary">Entries</h3>
            </header>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[900px] text-13">
                <thead>
                  <tr className="text-left text-11 tracking-wide text-tertiary uppercase">
                    <th className="px-4 py-2 font-medium">Date</th>
                    <th className="px-4 py-2 font-medium">Person</th>
                    <th className="px-4 py-2 font-medium">Work item</th>
                    <th className="px-4 py-2 font-medium">Description</th>
                    <th className="px-4 py-2 text-right font-medium">Time</th>
                  </tr>
                </thead>
                <tbody>
                  {data?.entries.map((e) => (
                    <tr key={e.id} className="border-t border-subtle align-top">
                      <td className="px-4 py-2 whitespace-nowrap text-secondary">
                        {new Date(e.started_at).toLocaleDateString(undefined, {
                          day: "numeric",
                          month: "short",
                          year: "numeric",
                        })}
                      </td>
                      <td className="px-4 py-2">
                        <span className="flex items-center gap-2 whitespace-nowrap text-primary">
                          <Avatar
                            size="xs"
                            src={getFileURL(e.user.avatar_url ?? "")}
                            alt={e.user.display_name}
                            fallback={(e.user.display_name || "?").slice(0, 1).toUpperCase()}
                          />
                          {e.user.display_name}
                        </span>
                      </td>
                      <td className="max-w-96 px-4 py-2">
                        <Link href={`/${slug}/browse/${e.issue_key}/`} className="block truncate hover:underline">
                          <span className="font-medium text-secondary">{e.issue_key}</span>{" "}
                          <span className="text-primary">{e.issue_name}</span>
                        </Link>
                      </td>
                      <td className="max-w-80 px-4 py-2 text-secondary">
                        <span className="line-clamp-2">{e.description}</span>
                      </td>
                      <td className="px-4 py-2 text-right whitespace-nowrap">
                        <span className={cn("font-medium tabular-nums", e.billable ? "text-primary" : "text-tertiary")}>
                          {formatMinutes(e.minutes)}
                        </span>
                        {!e.billable && <span className="ml-1 text-10 text-tertiary">non-billable</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
}

function Filter({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-11 font-medium text-tertiary">{label}</span>
      {children}
    </label>
  );
}

function Kpi({ label, value, accent }: { label: string; value: string; accent?: boolean }) {
  return (
    <div className="rounded-lg border border-subtle px-4 py-3">
      <p className="text-12 text-tertiary">{label}</p>
      <p className={cn("mt-1 text-20 font-semibold tabular-nums", accent ? "text-accent-primary" : "text-primary")}>
        {value}
      </p>
    </div>
  );
}
