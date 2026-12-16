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
import { setToast } from "@plane/blocks/toast";
import { cn, getFileURL } from "@plane/utils";
import { EmptyState, errorText, Modal, SelectInput, TextArea, TextInput } from "@/components/support/ui";
import { useUser } from "@/hooks/store/user/user-user";
import { supportService } from "@/services/support.service";
import type { TTimesheetEntry, TTimesheetGroupBy, TWorkLogStatus } from "@/services/time-tracking.service";
import { formatMinutes, timeTrackingService } from "@/services/time-tracking.service";
import { WorklogStatusChip } from "./worklog-status-chip";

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
  // fork: approvals
  const { data: currentUser } = useUser();
  const [status, setStatus] = useState<"" | TWorkLogStatus>("");
  const [review, setReview] = useState<{
    action: "approve" | "reject" | "reset";
    entries: TTimesheetEntry[];
    who?: string;
  } | null>(null);
  const [note, setNote] = useState("");
  const [reviewing, setReviewing] = useState(false);

  const [from, to] = period === "custom" ? custom : periodRange(period);
  const params = useMemo(() => {
    const p: Record<string, string> = { from, to, group_by: groupBy };
    if (project) p.project = project;
    if (person) p.user = person;
    if (billable) p.billable = billable;
    if (status) p.status = status;
    return p;
  }, [from, to, groupBy, project, person, billable, status]);

  const { data, isLoading, mutate } = useSWR(
    slug ? ["timesheet", slug, JSON.stringify(params)] : null,
    () => timeTrackingService.timesheet(slug, params),
    { keepPreviousData: true }
  );
  const { data: projects } = useSWR(slug ? ["support-projects", slug] : null, () => supportService.listProjects(slug));
  // People who logged anything in the period, for the person filter
  const { data: people } = useSWR(slug ? ["timesheet-people", slug, from, to] : null, () =>
    timeTrackingService.timesheet(slug, { from, to, group_by: "user" })
  );

  // fork: a person's entries I may review (not mine, in a project where I hold approve_time)
  const canReview = (e: TTimesheetEntry) =>
    !!data?.approver_projects.includes(e.project) && e.user.id !== currentUser?.id;
  const closeReview = () => {
    setReview(null);
    setNote("");
  };
  const submitReview = async () => {
    if (!review) return;
    setReviewing(true);
    try {
      const result = await timeTrackingService.reviewLogs(slug, {
        action: review.action,
        ids: review.entries.map((e) => e.id),
        note: review.action === "reject" ? note.trim() : undefined,
      });
      setToast({
        type: "success",
        title: { approve: "Approved", reject: "Rejected", reset: "Reopened" }[review.action],
        message: `${result.updated} ${result.updated === 1 ? "entry" : "entries"} updated.`,
      });
      closeReview();
      await mutate();
    } catch (err) {
      setToast({ type: "error", title: "Could not update the timesheet", message: errorText(err) });
    } finally {
      setReviewing(false);
    }
  };
  const pendingFor = (userId: string | null) =>
    userId ? (data?.entries ?? []).filter((e) => e.user.id === userId && e.status === "pending" && canReview(e)) : [];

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
        <Filter label="Status">
          <SelectInput value={status} onChange={(e) => setStatus(e.target.value as "" | TWorkLogStatus)}>
            <option value="">Any status</option>
            <option value="pending">Pending</option>
            <option value="approved">Approved</option>
            <option value="rejected">Rejected</option>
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
                  {groupBy === "user" && <th className="px-4 py-2" />}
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
                    {groupBy === "user" && (
                      <td className="px-4 py-2 text-right">
                        {pendingFor(g.key).length > 0 && (
                          <button
                            type="button"
                            onClick={() => setReview({ action: "approve", entries: pendingFor(g.key), who: g.label })}
                            className="rounded-md border border-subtle px-2 py-0.5 text-12 font-medium text-accent-primary hover:bg-layer-1"
                          >
                            Approve {pendingFor(g.key).length} pending
                          </button>
                        )}
                      </td>
                    )}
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
              <table className="w-full min-w-[1100px] text-13">
                <thead>
                  <tr className="text-left text-11 tracking-wide text-tertiary uppercase">
                    <th className="px-4 py-2 font-medium">Date</th>
                    <th className="px-4 py-2 font-medium">Person</th>
                    <th className="px-4 py-2 font-medium">Work item</th>
                    <th className="px-4 py-2 font-medium">Description</th>
                    <th className="px-4 py-2 text-right font-medium">Time</th>
                    <th className="px-4 py-2 font-medium">Status</th>
                    <th className="px-4 py-2" />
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
                      <td className="max-w-56 px-4 py-2">
                        <WorklogStatusChip log={e} />
                        {e.status === "rejected" && e.rejection_note && (
                          <p className="mt-0.5 line-clamp-2 text-11 text-danger-primary">{e.rejection_note}</p>
                        )}
                      </td>
                      <td className="px-4 py-2 text-right whitespace-nowrap">
                        {canReview(e) && (
                          <span className="inline-flex gap-2 text-12">
                            {e.status !== "approved" && (
                              <button
                                type="button"
                                className="text-accent-primary hover:underline"
                                onClick={() => setReview({ action: "approve", entries: [e] })}
                              >
                                Approve
                              </button>
                            )}
                            {e.status !== "rejected" && (
                              <button
                                type="button"
                                className="text-danger-primary hover:underline"
                                onClick={() => setReview({ action: "reject", entries: [e] })}
                              >
                                Reject
                              </button>
                            )}
                            {e.status !== "pending" && (
                              <button
                                type="button"
                                className="text-tertiary hover:text-primary"
                                onClick={() => setReview({ action: "reset", entries: [e] })}
                              >
                                Reopen
                              </button>
                            )}
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}

      {/* fork: confirm an approval, or ask for the reason when rejecting */}
      <Modal
        open={!!review}
        onClose={closeReview}
        title={
          review?.action === "reject"
            ? "Reject time entry"
            : review?.action === "reset"
              ? "Reopen time entry"
              : review && review.entries.length > 1
                ? `Approve ${review.entries.length} entries`
                : "Approve time entry"
        }
        footer={
          <>
            <button
              type="button"
              onClick={closeReview}
              className="h-8 rounded-md px-3 text-13 text-secondary hover:bg-layer-1"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={reviewing || (review?.action === "reject" && !note.trim())}
              onClick={() => void submitReview()}
              className={cn(
                "h-8 rounded-md px-3 text-13 font-medium text-on-color disabled:opacity-50",
                review?.action === "reject" ? "bg-danger-primary" : "bg-accent-primary"
              )}
            >
              {review?.action === "reject" ? "Reject" : review?.action === "reset" ? "Reopen" : "Approve"}
            </button>
          </>
        }
      >
        {review && (
          <>
            <p className="text-13 text-secondary">
              {review.action === "approve" &&
                `Approve ${formatMinutes(review.entries.reduce((sum, e) => sum + e.minutes, 0))} across ${review.entries.length} ${review.entries.length === 1 ? "entry" : "entries"}${review.who ? ` from ${review.who}` : ""}? Approved entries can't be edited or deleted by their author.`}
              {review.action === "reject" &&
                "The author sees your note and can edit the entry, which sends it back for review."}
              {review.action === "reset" && "The entry goes back to pending and its author can edit it again."}
            </p>
            {review.action === "reject" && (
              <TextArea
                value={note}
                onChange={(e) => setNote(e.target.value)}
                rows={3}
                placeholder="Why is this being rejected?"
                aria-label="Rejection note"
              />
            )}
          </>
        )}
      </Modal>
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
