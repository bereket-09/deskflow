/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { ReactNode } from "react";
import { format, parseISO } from "date-fns";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import type { IconGlyph } from "@makeplane/propel/components/icon";
import {
  AlertOctagonOutline,
  BookmarkOutline,
  BuildOutline,
  CheckDoneOutline,
  CubeOutline,
  EpicOutline,
  SearchOutline,
  SubWorkItemsOutline,
  TrendUpOutline,
  UserAltOutline,
  WarningTriangleOutline,
  WorkItemsOutline,
} from "@makeplane/propel/icons";
import { Modal } from "@/components/support/ui";
import type { TProjectWorkitemsConfig, TWorkType } from "@/services/workitems-admin.service";
import { workitemsAdminService, workitemsConfigKey } from "@/services/workitems-admin.service";

export function useWorkitemsConfig(workspaceSlug: string, projectId: string) {
  return useSWR(
    workitemsConfigKey(workspaceSlug, projectId),
    () => workitemsAdminService.getConfig(workspaceSlug, projectId),
    { revalidateOnFocus: false }
  );
}

export function todayISODate(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function formatShortDate(value: string | null | undefined): string {
  if (!value) return "—";
  try {
    return format(parseISO(value), "MMM d, yyyy");
  } catch {
    return value;
  }
}

const WORK_TYPE_ICONS: Record<string, IconGlyph> = {
  epic: EpicOutline,
  story: BookmarkOutline,
  task: CheckDoneOutline,
  bug: AlertOctagonOutline,
  subtask: SubWorkItemsOutline,
  change: BuildOutline,
  feature: CubeOutline,
  research: SearchOutline,
  summary: WorkItemsOutline,
  improvement: TrendUpOutline,
  incident: WarningTriangleOutline,
  service: UserAltOutline,
};

export function WorkTypeIconBadge({
  workType,
  size = "md",
}: {
  workType: Pick<TWorkType, "icon" | "color" | "name">;
  size?: "sm" | "md";
}) {
  const Glyph = WORK_TYPE_ICONS[workType.icon] ?? WorkItemsOutline;
  const color = workType.color || "#4BADE8";

  return (
    <span
      className={
        size === "sm"
          ? "inline-flex size-5 shrink-0 items-center justify-center rounded"
          : "inline-flex size-7 shrink-0 items-center justify-center rounded-md"
      }
      style={{ backgroundColor: `${color}1f`, color }}
      title={workType.name}
    >
      <Glyph className={size === "sm" ? "size-3.5" : "size-4"} />
    </span>
  );
}

export function ConfirmDeleteModal({
  open,
  title,
  description,
  confirmLabel = "Delete",
  loading,
  onClose,
  onConfirm,
}: {
  open: boolean;
  title: string;
  description: ReactNode;
  confirmLabel?: string;
  loading?: boolean;
  onClose: () => void;
  onConfirm: () => void;
}) {
  return (
    <Modal
      open={open}
      title={title}
      onClose={loading ? () => undefined : onClose}
      footer={
        <>
          <Button variant="secondary" size="md" stretch="auto" label="Cancel" disabled={loading} onClick={onClose} />
          <Button
            variant="danger"
            size="md"
            stretch="auto"
            label={confirmLabel}
            loading={loading}
            onClick={onConfirm}
          />
        </>
      }
    >
      <div className="text-13 text-secondary">{description}</div>
    </Modal>
  );
}

export function WorkitemsTableSkeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="divide-y divide-subtle overflow-hidden rounded-lg border border-subtle bg-surface-1">
      {Array.from({ length: rows }, (_, n) => `skeleton-row-${n}`).map((rowKey) => (
        <div key={rowKey} className="flex items-center justify-between gap-4 px-4 py-3.5">
          <div className="flex items-center gap-3">
            <div className="size-7 animate-pulse rounded-md bg-layer-2" />
            <div className="flex flex-col gap-1.5">
              <div className="h-3.5 w-36 animate-pulse rounded bg-layer-2" />
              <div className="h-2.5 w-52 animate-pulse rounded bg-layer-2" />
            </div>
          </div>
          <div className="h-3.5 w-20 animate-pulse rounded bg-layer-2" />
        </div>
      ))}
    </div>
  );
}

export async function runOptimisticConfigMutation<T>(
  mutate: (
    data?:
      | TProjectWorkitemsConfig
      | Promise<TProjectWorkitemsConfig | undefined>
      | ((
          current?: TProjectWorkitemsConfig
        ) => TProjectWorkitemsConfig | Promise<TProjectWorkitemsConfig | undefined> | undefined),
    opts?: {
      optimisticData?: TProjectWorkitemsConfig | ((current?: TProjectWorkitemsConfig) => TProjectWorkitemsConfig);
      rollbackOnError?: boolean;
      populateCache?: boolean;
      revalidate?: boolean;
    }
  ) => Promise<TProjectWorkitemsConfig | undefined>,
  current: TProjectWorkitemsConfig | undefined,
  optimisticUpdate: (cfg: TProjectWorkitemsConfig) => TProjectWorkitemsConfig,
  request: () => Promise<T>,
  applyServerResult?: (cfg: TProjectWorkitemsConfig, result: T) => TProjectWorkitemsConfig
): Promise<T> {
  let result!: T;
  await mutate(
    async (latest) => {
      result = await request();
      const base = latest ?? current;
      if (!base) return undefined;
      return applyServerResult ? applyServerResult(base, result) : optimisticUpdate(base);
    },
    {
      ...(current ? { optimisticData: () => optimisticUpdate(current) } : {}),
      rollbackOnError: true,
      populateCache: true,
      revalidate: true,
    }
  );
  return result;
}
