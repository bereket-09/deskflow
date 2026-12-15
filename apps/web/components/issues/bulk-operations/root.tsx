/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import { useParams } from "next/navigation";
import { CloseOutline, DeleteOutline } from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import type { TIssue, TIssuePriorities } from "@plane/types";
import { cn } from "@plane/utils";
import { CycleSelect } from "@/components/dropdowns/cycle/cycle-select";
import { MemberSelect } from "@/components/dropdowns/member/member-select";
import { PrioritySelect } from "@/components/dropdowns/priority/priority-select";
import { StateSelect } from "@/components/dropdowns/state/state-select";
import { useIssues } from "@/hooks/store/use-issues";
import { useMultipleSelectStore } from "@/hooks/store/use-multiple-select-store";
import { useIssueStoreType } from "@/hooks/use-issue-layout-store";
import type { TSelectionHelper } from "@/hooks/use-multiple-select";

type Props = {
  className?: string;
  selectionHelpers: TSelectionHelper;
};

/** Requests in flight at once when changing many items. */
const PARALLEL = 5;

const plural = (n: number) => `${n} work item${n === 1 ? "" : "s"}`;

/**
 * Fork: bulk edit for the selected work items (Plane sells this in its paid plans).
 * Each item is saved through the normal update, so workflow rules, history and notifications all apply.
 */
export const IssueBulkOperationsRoot = observer(function IssueBulkOperationsRoot(props: Props) {
  const { className, selectionHelpers } = props;
  const { workspaceSlug, projectId: routeProjectId } = useParams();
  const storeType = useIssueStoreType();
  const { issues, issueMap } = useIssues(storeType);
  const { isSelectionActive, selectedEntityIds } = useMultipleSelectStore();
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  if (!isSelectionActive || selectionHelpers.isSelectionDisabled) return null;

  const slug = workspaceSlug?.toString() ?? "";
  const selected = selectedEntityIds
    .map((id) => issueMap[id])
    .filter((issue): issue is TIssue => !!issue && !!issue.project_id);
  const projectIds = Array.from(new Set(selected.map((i) => i.project_id as string)));
  const projectId = routeProjectId?.toString() ?? (projectIds.length === 1 ? projectIds[0] : undefined);
  const singleProject = projectIds.length <= 1 && !!projectId;
  const count = selected.length;

  const run = async (label: string, work: (issue: TIssue) => Promise<unknown>) => {
    setBusy(true);
    let failed = 0;
    let firstError = "";
    for (let i = 0; i < selected.length; i += PARALLEL) {
      // oxlint-disable-next-line no-await-in-loop -- batches run one after another on purpose to cap concurrent requests at PARALLEL
      const results = await Promise.allSettled(selected.slice(i, i + PARALLEL).map(work));
      results.forEach((r) => {
        if (r.status !== "rejected") return;
        failed += 1;
        const reason = r.reason as { state_id?: string | string[]; error?: string; detail?: string } | undefined;
        const msg = reason?.state_id ?? reason?.error ?? reason?.detail;
        if (!firstError && msg) firstError = Array.isArray(msg) ? msg[0] : String(msg);
      });
    }
    setBusy(false);
    const done = selected.length - failed;
    if (failed === 0) setToast({ type: "success", title: `${label}: ${plural(done)}` });
    else
      setToast({
        type: failed === selected.length ? "error" : "warning",
        title: `${label}: ${done} of ${selected.length} changed`,
        message: firstError || "Some items could not be changed.",
      });
  };

  const update = (label: string, data: Partial<TIssue>) =>
    run(label, (issue) => Promise.resolve(issues.updateIssue?.(slug, issue.project_id as string, issue.id, data)));

  const moveToSprint = async (cycleId: string | null) => {
    if (!projectId) return;
    if (!cycleId) {
      await run("Moved to the backlog", (issue) =>
        issue.cycle_id ? issues.removeCycleFromIssue(slug, projectId, issue.id) : Promise.resolve()
      );
      return;
    }
    setBusy(true);
    try {
      await issues.addIssueToCycle(
        slug,
        projectId,
        cycleId,
        selected.map((i) => i.id)
      );
      setToast({ type: "success", title: `Moved ${plural(count)} to the sprint` });
    } catch {
      setToast({ type: "error", title: "Couldn't move to the sprint", message: "Please try again." });
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!projectId) return;
    setBusy(true);
    try {
      await issues.removeBulkIssues(
        slug,
        projectId,
        selected.map((i) => i.id)
      );
      setToast({ type: "success", title: `Deleted ${plural(count)}` });
      selectionHelpers.handleClearSelection();
    } catch {
      setToast({ type: "error", title: "Couldn't delete", message: "Please try again." });
    } finally {
      setBusy(false);
      setConfirmDelete(false);
    }
  };

  const first = selected[0];
  const shared = <K extends keyof TIssue>(key: K) =>
    first && selected.every((i) => i[key] === first[key]) ? first[key] : undefined;

  return (
    <div className={cn("pointer-events-none sticky bottom-4 left-0 z-[3] flex justify-center px-4", className)}>
      <div
        className={cn(
          "shadow-lg pointer-events-auto flex items-center gap-2 rounded-lg border border-subtle bg-surface-1 py-1.5 pr-1.5 pl-3",
          busy && "opacity-70"
        )}
        role="toolbar"
        aria-label="Bulk edit selected work items"
      >
        <span className="text-body-xs-medium whitespace-nowrap text-primary tabular-nums">{count} selected</span>
        <span className="bg-subtle h-5 w-px" />
        {singleProject ? (
          <>
            <StateSelect
              projectId={projectId}
              value={(shared("state_id") as string | undefined) ?? null}
              onChange={(stateId) => update("Status changed", { state_id: stateId })}
              variant="pill-md"
              placeholder="Status"
              disabled={busy}
            />
            <MemberSelect
              includeGuests
              projectId={projectId}
              value={null}
              onChange={(id) => update("Assigned", { assignee_ids: id ? [id] : [] })}
              variant="pill-md"
              placeholder="Assignee"
              clearable
              clearLabel="Unassigned"
              disabled={busy}
            />
            <PrioritySelect
              value={(shared("priority") as TIssuePriorities | undefined) ?? null}
              onChange={(priority) => update("Priority changed", { priority })}
              variant="pill-md"
              placeholder="Priority"
              disabled={busy}
            />
            <CycleSelect
              projectId={projectId}
              value={(shared("cycle_id") as string | undefined) ?? null}
              onChange={moveToSprint}
              variant="pill-md"
              placeholder="Sprint"
              clearable
              clearLabel="Backlog"
              disabled={busy}
            />
            <span className="bg-subtle h-5 w-px" />
            {confirmDelete ? (
              <button
                type="button"
                onClick={remove}
                disabled={busy}
                className="rounded-md bg-danger-primary px-2.5 py-1 text-body-xs-medium whitespace-nowrap text-on-color hover:opacity-90"
              >
                Delete {count}?
              </button>
            ) : (
              <button
                type="button"
                onClick={() => setConfirmDelete(true)}
                disabled={busy}
                className="grid size-7 place-items-center rounded-md text-tertiary hover:bg-layer-1 hover:text-danger-primary"
                aria-label="Delete selected"
                title="Delete selected"
              >
                <DeleteOutline className="size-4" />
              </button>
            )}
          </>
        ) : (
          <span className="text-body-xs-regular text-tertiary">Pick items from one project to edit them together</span>
        )}
        <button
          type="button"
          onClick={() => {
            setConfirmDelete(false);
            selectionHelpers.handleClearSelection();
          }}
          className="grid size-7 place-items-center rounded-md text-tertiary hover:bg-layer-1 hover:text-primary"
          aria-label="Clear selection"
          title="Clear selection (Esc)"
        >
          <CloseOutline className="size-4" />
        </button>
      </div>
    </div>
  );
});
