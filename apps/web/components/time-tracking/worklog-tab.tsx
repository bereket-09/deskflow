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
import { calculateTimeAgo, cn, getFileURL, renderFormattedDate } from "@plane/utils";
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
};

/** Jira's Work log tab: totals on top, then every entry newest first with quick inline edits. */
export const WorklogTab = observer(function WorklogTab(props: Props) {
  const { workspaceSlug, projectId, issueId, disabled } = props;
  const { data: currentUser } = useUser();
  // the root's fetchActivities is bound; destructuring the activity store's own method loses `this`
  const { fetchActivities } = useIssueDetail();
  // same key as the sidebar time tracking block, so both stay in step
  const { data, mutate, error, isLoading } = useSWR(
    ["worklogs", workspaceSlug, projectId, issueId],
    () => timeTrackingService.workLogs(workspaceSlug, projectId, issueId),
    { revalidateOnFocus: false }
  );
  const [logOpen, setLogOpen] = useState(false);
  const [editing, setEditing] = useState<TWorkLog | undefined>();

  if (error) return <p className="py-6 text-13 text-tertiary">Work log is only visible to project members.</p>;

  const summary = data?.summary;
  // oxlint-disable-next-line unicorn/no-array-sort -- sorts a local copy (tsconfig lib predates ES2023 Array#toSorted)
  const logs = [...(data?.results ?? [])].sort(
    (a, b) => b.created_at.localeCompare(a.created_at) || b.started_at.localeCompare(a.started_at)
  );

  // work log changes also land in History, so pull the new activity rows
  const refresh = async () => {
    await mutate();
    void fetchActivities(workspaceSlug, projectId, issueId, "mutate");
  };

  const fail = (title: string, err: unknown) => setToast({ type: "error", title, message: errorText(err) });

  const saveTime = async (log: TWorkLog, text: string) => {
    try {
      await timeTrackingService.updateLog(workspaceSlug, projectId, issueId, log.id, { time_spent: text });
      await refresh();
    } catch (err) {
      fail("Could not save time spent", err);
      throw err;
    }
  };

  const saveRemaining = async (text: string) => {
    try {
      await timeTrackingService.setEstimates(workspaceSlug, projectId, issueId, { remaining: text });
      await refresh();
    } catch (err) {
      fail("Could not save remaining", err);
      throw err;
    }
  };

  const remove = async (log: TWorkLog) => {
    try {
      await timeTrackingService.deleteLog(workspaceSlug, projectId, issueId, log.id);
      await refresh();
    } catch (err) {
      fail("Could not delete", err);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-baseline gap-x-6 gap-y-1 text-13 text-tertiary">
        <span>
          Total logged{" "}
          <span className="font-medium text-primary">{summary ? formatMinutes(summary.spent_minutes) : "…"}</span>
        </span>
        <span>
          Remaining{" "}
          {summary && !disabled ? (
            <InlineDuration
              value={summary.remaining_minutes}
              emptyLabel="Set"
              allowEmpty
              onSave={saveRemaining}
              label="Remaining estimate"
            />
          ) : (
            <span className="font-medium text-primary">{summary ? formatMinutes(summary.remaining_minutes) : "…"}</span>
          )}
        </span>
        {summary?.original_minutes != null && (
          <span>
            Original estimate{" "}
            <span className="font-medium text-primary">{formatMinutes(summary.original_minutes)}</span>
          </span>
        )}
        {!disabled && (
          <button
            type="button"
            className="ml-auto text-accent-primary hover:underline"
            onClick={() => {
              setEditing(undefined);
              setLogOpen(true);
            }}
          >
            Log work
          </button>
        )}
      </div>

      {logs.length === 0 ? (
        <p className="py-4 text-13 text-tertiary">{isLoading ? "Loading…" : "No work has been logged yet."}</p>
      ) : (
        <ul className="flex flex-col gap-4">
          {logs.map((log) => {
            // fork: approved entries are locked until an approver reopens them
            const own = currentUser?.id === log.user.id && log.status !== "approved";
            return (
              <li key={log.id} className="group flex gap-2.5">
                <Avatar
                  size="sm"
                  src={getFileURL(log.user.avatar_url ?? "")}
                  alt={log.user.display_name}
                  fallback={(log.user.display_name || "?").slice(0, 1).toUpperCase()}
                />
                <div className="min-w-0 flex-1 text-13">
                  <p className="text-tertiary">
                    <span className="font-medium text-primary">{log.user.display_name}</span> logged{" "}
                    {own && !disabled ? (
                      <InlineDuration value={log.minutes} onSave={(text) => saveTime(log, text)} label="Time spent" />
                    ) : (
                      <span className="font-medium text-primary">{log.duration}</span>
                    )}
                    <span> · worked on {renderFormattedDate(log.started_at)}</span>
                    <span title={new Date(log.created_at).toLocaleString()}> · {calculateTimeAgo(log.created_at)}</span>
                    {!log.billable && <span> · non-billable</span>} <WorklogStatusChip log={log} />
                    {own && !disabled && (
                      <span className="ml-2 hidden gap-2 text-12 group-focus-within:inline-flex group-hover:inline-flex">
                        <button
                          type="button"
                          className="hover:text-primary"
                          onClick={() => {
                            setEditing(log);
                            setLogOpen(true);
                          }}
                        >
                          Edit
                        </button>
                        <button type="button" className="hover:text-danger-primary" onClick={() => void remove(log)}>
                          Delete
                        </button>
                      </span>
                    )}
                  </p>
                  {log.description && <p className="mt-0.5 whitespace-pre-wrap text-secondary">{log.description}</p>}
                  {log.status === "rejected" && log.rejection_note && (
                    <p className="mt-0.5 text-danger-primary">Rejected: {log.rejection_note}</p>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}

      <LogTimeModal
        open={logOpen}
        onClose={() => setLogOpen(false)}
        workspaceSlug={workspaceSlug}
        projectId={projectId}
        issueId={issueId}
        summary={summary as TTimeSummary | undefined}
        entry={editing}
        onSaved={() => void refresh()}
      />
    </div>
  );
});

/** A duration that turns into a text box on click: type "2h 30m", Enter saves, Escape cancels. */
function InlineDuration(props: {
  value: number | null;
  onSave: (text: string) => Promise<void>;
  label: string;
  allowEmpty?: boolean;
  emptyLabel?: string;
}) {
  const { value, onSave, label, allowEmpty = false, emptyLabel = "—" } = props;
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  const [saving, setSaving] = useState(false);
  const valid = text.trim() === "" ? allowEmpty : text.trim() === "0" ? allowEmpty : isValidDuration(text);

  const start = () => {
    setText(value ? formatMinutes(value) : "");
    setEditing(true);
  };
  const commit = async () => {
    if (!valid || saving) return;
    const same = text.trim() === (value ? formatMinutes(value) : "");
    if (same) return setEditing(false);
    setSaving(true);
    try {
      await onSave(text.trim() === "0" ? "" : text.trim());
      setEditing(false);
    } catch {
      // the caller shows the error; keep the box open so the value can be fixed
    } finally {
      setSaving(false);
    }
  };

  if (editing)
    return (
      <input
        ref={(el) => {
          el?.focus();
          el?.select();
        }}
        value={text}
        disabled={saving}
        aria-label={label}
        aria-invalid={!valid}
        placeholder="2h 30m"
        onChange={(e) => setText(e.target.value)}
        onBlur={() => setEditing(false)}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            void commit();
          } else if (e.key === "Escape") setEditing(false);
        }}
        className={cn(
          "h-6 w-24 rounded border bg-surface-1 px-1.5 text-13 text-primary outline-none",
          valid ? "border-subtle focus:border-accent-strong" : "border-danger-strong"
        )}
      />
    );
  return (
    <button
      type="button"
      onClick={start}
      title={`Edit ${label.toLowerCase()}`}
      className="rounded font-medium text-primary underline decoration-transparent decoration-dotted underline-offset-2 hover:decoration-current"
    >
      {value === null || value === undefined ? emptyLabel : formatMinutes(value)}
    </button>
  );
}
