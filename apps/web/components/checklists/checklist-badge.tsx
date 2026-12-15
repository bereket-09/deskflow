/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import useSWR from "swr";
import { CheckSquareOutline } from "@makeplane/propel/icons";
import { cn } from "@plane/utils";
import { checklistsService } from "@/services/checklists.service";

export type ChecklistBadgeProps = {
  workspaceSlug: string;
  projectId: string;
  issueId: string;
  className?: string;
};

export const checklistProgressKey = (workspaceSlug: string, projectId: string) =>
  workspaceSlug && projectId ? (["checklist-progress", workspaceSlug, projectId] as const) : null;

export function useChecklistBulkProgress(workspaceSlug: string, projectId: string) {
  return useSWR(
    checklistProgressKey(workspaceSlug, projectId),
    () => checklistsService.bulkProgress(workspaceSlug, projectId),
    {
      revalidateOnFocus: false,
      dedupingInterval: 10000,
    }
  );
}

/** Compact "☑ 3/5" chip reading from a shared per-project bulk-progress SWR cache. */
export function ChecklistBadge({ workspaceSlug, projectId, issueId, className }: ChecklistBadgeProps) {
  const { data, error } = useChecklistBulkProgress(workspaceSlug, projectId);
  if (error) return null;

  const progress = data?.[issueId];
  if (!progress || progress.total === 0) return null;

  const isComplete = progress.done === progress.total;

  return (
    <span
      title={`Checklist: ${progress.done}/${progress.total} completed`}
      className={cn(
        "inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-11 font-medium tabular-nums",
        isComplete
          ? "border-success-strong/30 bg-success-subtle text-success-primary"
          : "border-subtle bg-layer-2 text-secondary",
        className
      )}
    >
      <CheckSquareOutline className="size-3 shrink-0" />
      <span>
        {progress.done}/{progress.total}
      </span>
    </span>
  );
}
