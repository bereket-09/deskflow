/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import useSWR from "swr";
import { setToast } from "@plane/blocks/toast";
import { EIssuesStoreType } from "@plane/types";
import { useCycle } from "@/hooks/store/use-cycle";
import { useIssues } from "@/hooks/store/use-issues";
import { agileService } from "@/services/agile.service";
import type { TBacklogItem, TSprint, TSprintInput } from "@/services/agile.service";
import { CompleteSprintDialog, SprintFormDialog } from "./sprint-dialogs";
import { errorText } from "./utils";
import { useRolePermissions } from "@/hooks/use-role-permissions";

const fmt = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });

/** The sprint list shared by the Work Items list headers (one request per project). */
export function useSprintSummary(workspaceSlug: string, projectId: string) {
  return useSWR(
    workspaceSlug && projectId ? ["backlog-summary", workspaceSlug, projectId] : null,
    () => agileService.backlog(workspaceSlug, projectId),
    { dedupingInterval: 30_000, revalidateOnFocus: false }
  );
}

type Props = { workspaceSlug: string; projectId: string; cycleId: string; count: number };

const stop = (e: React.SyntheticEvent) => e.stopPropagation();

/** Jira's sprint header details: dates, item count, progress and the Start / Complete sprint button. */
export function SprintGroupMeta({ workspaceSlug, projectId, cycleId, count }: Props) {
  const { data: summary, mutate } = useSprintSummary(workspaceSlug, projectId);
  const { fetchAllCycles } = useCycle();
  const canSprints = useRolePermissions(workspaceSlug, projectId).can("manage_sprints");
  const {
    issues: { fetchIssuesWithExistingPagination },
  } = useIssues(EIssuesStoreType.PROJECT);
  const [dialog, setDialog] = useState<"start" | "edit" | "complete" | null>(null);
  const [items, setItems] = useState<TBacklogItem[]>([]);
  const sprint = summary?.sprints.find((s) => s.id === cycleId);
  if (!sprint) return <Count count={count} />;

  const others = (summary?.sprints ?? []).filter((s: TSprint) => s.id !== sprint.id);
  const refresh = async () => {
    await Promise.all([
      mutate(),
      fetchAllCycles(workspaceSlug, projectId),
      fetchIssuesWithExistingPagination(workspaceSlug, projectId, "mutation"),
    ]);
  };
  const openComplete = async () => {
    try {
      setItems((await agileService.items(workspaceSlug, projectId, sprint.id)).items);
      setDialog("complete");
    } catch (err) {
      setToast({ type: "error", title: "Couldn't load the sprint", message: errorText(err, "Please try again.") });
    }
  };
  const save = (mode: "start" | "edit") => async (data: TSprintInput) => {
    if (mode === "start") await agileService.startSprint(workspaceSlug, projectId, sprint.id, data);
    else await agileService.updateSprint(workspaceSlug, projectId, sprint.id, data);
    await refresh();
  };

  return (
    <div className="flex min-w-0 flex-1 items-center gap-3" onClick={stop} onKeyDown={stop} role="presentation">
      {sprint.start_date && sprint.end_date ? (
        <button
          type="button"
          onClick={() => setDialog("edit")}
          className="shrink-0 rounded px-1 text-body-xs-regular text-secondary hover:bg-layer-1"
          title="Edit sprint"
        >
          {fmt(sprint.start_date)} – {fmt(sprint.end_date)}
        </button>
      ) : (
        <button
          type="button"
          onClick={() => setDialog("edit")}
          className="shrink-0 rounded px-1 text-body-xs-regular text-tertiary hover:bg-layer-1 hover:text-primary"
        >
          Add dates
        </button>
      )}
      <Count count={count} />
      <span className="flex-1" />
      {sprint.issue_count > 0 && (
        <span className="shrink-0 text-body-xs-regular text-tertiary tabular-nums" title="Done / total">
          {sprint.done_count}/{sprint.issue_count} done
        </span>
      )}
      {sprint.status !== "planned" && (
        <a
          href={`/${workspaceSlug}/projects/${projectId}/agile-reports?sprint=${sprint.id}&report=burndown`}
          className="shrink-0 text-body-xs-medium text-accent-primary hover:underline"
        >
          Reports
        </a>
      )}
      {canSprints && sprint.status === "active" && (
        <button
          type="button"
          onClick={openComplete}
          className="shrink-0 rounded-md border border-subtle px-2.5 py-1 text-body-xs-medium text-primary hover:bg-layer-1"
        >
          Complete sprint
        </button>
      )}
      {canSprints && sprint.status === "planned" && (
        <button
          type="button"
          onClick={() => setDialog("start")}
          className="shrink-0 rounded-md border border-subtle px-2.5 py-1 text-body-xs-medium text-primary hover:bg-layer-1"
        >
          Start sprint
        </button>
      )}

      <SprintFormDialog
        mode={dialog === "edit" ? "edit" : "start"}
        sprint={sprint}
        isOpen={dialog === "start" || dialog === "edit"}
        itemCount={count}
        onClose={() => setDialog(null)}
        onSubmit={save(dialog === "edit" ? "edit" : "start")}
      />
      <CompleteSprintDialog
        sprint={sprint}
        items={items}
        otherSprints={others}
        isOpen={dialog === "complete"}
        onClose={() => setDialog(null)}
        onSubmit={async (target) => {
          await agileService.completeSprint(workspaceSlug, projectId, sprint.id, target);
          await refresh();
        }}
      />
    </div>
  );
}

function Count({ count }: { count: number }) {
  return (
    <span className="shrink-0 text-body-xs-regular text-tertiary">
      ({count} work item{count === 1 ? "" : "s"})
    </span>
  );
}
