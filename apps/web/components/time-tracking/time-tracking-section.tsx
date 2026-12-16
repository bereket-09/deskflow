/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
import { Avatar } from "@makeplane/propel/components/avatar";
import { setToast } from "@plane/blocks/toast";
import { cn, getFileURL } from "@plane/utils";
import { errorText } from "@/components/support/ui";
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { useUser } from "@/hooks/store/user/user-user";
import type { TTimeSummary, TWorkLog } from "@/services/time-tracking.service";
import { formatMinutes, isValidDuration, timeTrackingService } from "@/services/time-tracking.service";
import { WorklogStatusChip } from "./worklog-status-chip";
import { LogTimeModal } from "./log-time-modal";

type Props = {
  workspaceSlug: string;
  projectId: string;
  issueId: string;
  disabled?: boolean;
  /** Work log tab: list every entry instead of the latest few */
  showAllLogs?: boolean;
};

const PREVIEW = 3;

/** Jira-style time tracking block: logged vs remaining bar, estimates, "Log time" and the work log. */
export const TimeTrackingSection = observer(function TimeTrackingSection(props: Props) {
  const { workspaceSlug, projectId, issueId, disabled, showAllLogs = false } = props;
  const { data: currentUser } = useUser();
  // the root's fetchActivities is bound; destructuring the activity store's own method loses `this`
  const { fetchActivities } = useIssueDetail();
  const key = ["worklogs", workspaceSlug, projectId, issueId];
  const { data, mutate, error } = useSWR(key, () => timeTrackingService.workLogs(workspaceSlug, projectId, issueId), {
    revalidateOnFocus: false,
  });
  const [logOpen, setLogOpen] = useState(false);
  const [editing, setEditing] = useState<TWorkLog | undefined>();
  const [estimating, setEstimating] = useState(false);
  const [showAllToggle, setShowAll] = useState(false);
  const showAll = showAllLogs || showAllToggle;

  // Guests and people outside the project get a 404: hide the block for them.
  if (error) return null;

  const summary = data?.summary;
  const logs = data?.results ?? [];
  const refresh = (next?: TTimeSummary) => {
    if (next && data) void mutate({ ...data, summary: next }, { revalidate: true });
    else void mutate();
    // work log and estimate changes are written to History too
    void fetchActivities(workspaceSlug, projectId, issueId, "mutate").catch(() => undefined);
  };

  const remove = async (log: TWorkLog) => {
    // Optimistic: drop it from the list at once, put it back if the server says no
    const previous = data;
    if (data) void mutate({ ...data, results: data.results.filter((l) => l.id !== log.id) }, { revalidate: false });
    try {
      const result = await timeTrackingService.deleteLog(workspaceSlug, projectId, issueId, log.id);
      refresh(result.summary);
    } catch (err) {
      if (previous) void mutate(previous, { revalidate: false });
      setToast({
        type: "error",
        title: "Could not delete",
        message: errorText(err),
      });
    }
  };

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <span className="text-caption-md-medium text-tertiary">Time tracking</span>
        {!disabled && (
          <button
            type="button"
            onClick={() => {
              setEditing(undefined);
              setLogOpen(true);
            }}
            className="rounded-md border border-subtle px-2 py-0.5 text-12 font-medium text-secondary hover:bg-layer-1 hover:text-primary"
          >
            Log time
          </button>
        )}
      </div>

      <TimeBar summary={summary} />

      <div className="grid grid-cols-3 gap-2 text-12">
        <Stat label="Logged" value={summary ? formatMinutes(summary.spent_minutes) : "…"} />
        <Stat label="Remaining" value={summary ? formatMinutes(summary.remaining_minutes) : "…"} />
        <button
          type="button"
          disabled={disabled}
          onClick={() => setEstimating((v) => !v)}
          className="rounded-md text-left hover:bg-layer-1 disabled:hover:bg-transparent"
          title="Edit estimate"
        >
          <Stat label="Estimate" value={summary ? formatMinutes(summary.original_minutes) : "…"} />
        </button>
      </div>
      {summary && summary.spent_minutes > 0 && summary.billable_minutes !== summary.spent_minutes && (
        <p className="text-11 text-tertiary">{formatMinutes(summary.billable_minutes)} billable</p>
      )}

      {estimating && summary && (
        <EstimateForm
          summary={summary}
          onCancel={() => setEstimating(false)}
          onSave={async (original, remaining) => {
            try {
              const next = await timeTrackingService.setEstimates(workspaceSlug, projectId, issueId, {
                original,
                ...(remaining !== undefined ? { remaining } : {}),
              });
              refresh(next);
              setEstimating(false);
            } catch (err) {
              setToast({
                type: "error",
                title: "Could not save estimate",
                message: errorText(err),
              });
            }
          }}
        />
      )}

      {logs.length > 0 && (
        <ul className="flex flex-col divide-y divide-subtle rounded-md border border-subtle">
          {(showAll ? logs : logs.slice(0, PREVIEW)).map((log) => (
            <li key={log.id} className="group flex gap-2 px-2.5 py-2">
              <Avatar
                size="xs"
                src={getFileURL(log.user.avatar_url ?? "")}
                alt={log.user.display_name}
                fallback={(log.user.display_name || "?").slice(0, 1).toUpperCase()}
              />
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-1.5 text-12">
                  <span className="truncate font-medium text-primary">{log.user.display_name}</span>
                  <span className="font-semibold text-primary">{log.duration}</span>
                  {!log.billable && <span className="rounded bg-layer-2 px-1 text-10 text-tertiary">non-billable</span>}
                  {/* fork: approval status */}
                  <WorklogStatusChip log={log} />
                  <span className="ml-auto shrink-0 text-11 text-tertiary">
                    {new Date(log.started_at).toLocaleDateString(undefined, {
                      day: "numeric",
                      month: "short",
                    })}
                  </span>
                </div>
                {log.description && <p className="mt-0.5 line-clamp-2 text-12 text-secondary">{log.description}</p>}
                {log.status === "rejected" && log.rejection_note && (
                  <p className="mt-0.5 text-11 text-danger-primary">Rejected: {log.rejection_note}</p>
                )}
                {/* fork: approved entries are locked until an approver reopens them */}
                {!disabled && currentUser?.id === log.user.id && log.status !== "approved" && (
                  <div className="mt-1 hidden gap-3 text-11 group-focus-within:flex group-hover:flex">
                    <button
                      type="button"
                      className="text-tertiary hover:text-primary"
                      onClick={() => {
                        setEditing(log);
                        setLogOpen(true);
                      }}
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      className="text-tertiary hover:text-danger-primary"
                      onClick={() => void remove(log)}
                    >
                      Delete
                    </button>
                  </div>
                )}
              </div>
            </li>
          ))}
          {logs.length > PREVIEW && !showAllLogs && (
            <li>
              <button
                type="button"
                className="w-full px-2.5 py-1.5 text-left text-12 text-accent-primary hover:bg-layer-1"
                onClick={() => setShowAll((v) => !v)}
              >
                {showAll ? "Show fewer" : `Show all ${logs.length} entries`}
              </button>
            </li>
          )}
        </ul>
      )}

      <LogTimeModal
        open={logOpen}
        onClose={() => setLogOpen(false)}
        workspaceSlug={workspaceSlug}
        projectId={projectId}
        issueId={issueId}
        summary={summary}
        entry={editing}
        onSaved={() => refresh()}
      />
    </div>
  );
});

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="px-0.5">
      <p className="text-11 text-tertiary">{label}</p>
      <p className="text-13 font-medium text-primary">{value}</p>
    </div>
  );
}

/** Logged time against the estimate. Over the estimate turns the overflow red, as in Jira. */
function TimeBar({ summary }: { summary?: TTimeSummary }) {
  const spent = summary?.spent_minutes ?? 0;
  const remaining = summary?.remaining_minutes ?? 0;
  const original = summary?.original_minutes ?? 0;
  const total = Math.max(spent + remaining, original, 1);
  const over = original > 0 && spent > original;
  return (
    <div
      className="flex h-2 w-full overflow-hidden rounded-full bg-layer-2"
      role="img"
      aria-label={`${formatMinutes(spent)} logged, ${formatMinutes(remaining)} remaining`}
    >
      <div
        className={cn("h-full", over ? "bg-danger-primary" : "bg-accent-primary")}
        style={{ width: `${Math.min((spent / total) * 100, 100)}%` }}
      />
    </div>
  );
}

function EstimateForm({
  summary,
  onCancel,
  onSave,
}: {
  summary: TTimeSummary;
  onCancel: () => void;
  onSave: (original: string, remaining?: string) => Promise<void>;
}) {
  const [original, setOriginal] = useState(summary.original_minutes ? formatMinutes(summary.original_minutes) : "");
  const [remaining, setRemaining] = useState("");
  const originalOk = original.trim() === "" || isValidDuration(original);
  const remainingOk = remaining.trim() === "" || remaining.trim() === "0" || isValidDuration(remaining);
  return (
    <form
      className="flex flex-col gap-2 rounded-md border border-subtle p-2.5"
      onSubmit={(e) => {
        e.preventDefault();
        if (originalOk && remainingOk) void onSave(original, remaining.trim() ? remaining : undefined);
      }}
    >
      <label className="flex items-center gap-2 text-12 text-secondary">
        <span className="w-20">Estimate</span>
        <input
          // oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor)
          autoFocus
          value={original}
          onChange={(e) => setOriginal(e.target.value)}
          placeholder="3d"
          className={cn(
            "h-7 flex-1 rounded border bg-surface-1 px-2 text-13 outline-none",
            originalOk ? "border-subtle focus:border-accent-strong" : "border-danger-strong"
          )}
        />
      </label>
      <label className="flex items-center gap-2 text-12 text-secondary">
        <span className="w-20">Remaining</span>
        <input
          value={remaining}
          onChange={(e) => setRemaining(e.target.value)}
          placeholder={summary.remaining_minutes !== null ? formatMinutes(summary.remaining_minutes) : "auto"}
          className={cn(
            "h-7 flex-1 rounded border bg-surface-1 px-2 text-13 outline-none",
            remainingOk ? "border-subtle focus:border-accent-strong" : "border-danger-strong"
          )}
        />
      </label>
      <div className="flex justify-end gap-2 text-12">
        <button type="button" onClick={onCancel} className="text-tertiary hover:text-primary">
          Cancel
        </button>
        <button
          type="submit"
          disabled={!originalOk || !remainingOk}
          className="rounded bg-accent-primary px-2 py-0.5 font-medium text-on-color disabled:opacity-50"
        >
          Save
        </button>
      </div>
    </form>
  );
}
