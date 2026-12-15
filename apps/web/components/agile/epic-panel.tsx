/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useRef, useState } from "react";
import useSWR from "swr";
import { dropTargetForElements } from "@atlaskit/pragmatic-drag-and-drop/element/adapter";
import { setToast } from "@plane/blocks/toast";
import { cn } from "@plane/utils";
import { IssueService } from "@/services/issue/issue.service";
import type { TEpic } from "@/services/workitems.service";
import { workItemsService } from "@/services/workitems.service";
import { DRAG_TYPE, errorText } from "./utils";

const issueService = new IssueService();

/** "" = all work items, "none" = items without an epic, otherwise an epic id. */
export type TEpicFilter = "" | "none" | string;

export const EPIC_SWR_KEY = "agile-epics";

function EpicRow({ epic, active, onClick }: { epic: TEpic; active: boolean; onClick: () => void }) {
  const ref = useRef<HTMLButtonElement>(null);
  const [over, setOver] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    return dropTargetForElements({
      element: el,
      canDrop: ({ source }) => source.data.type === DRAG_TYPE,
      getData: () => ({ kind: "epic", epicId: epic.id }),
      onDragEnter: () => setOver(true),
      onDragLeave: () => setOver(false),
      onDrop: () => setOver(false),
    });
  }, [epic.id]);
  const { total, done } = epic.rollup.children;
  const pct = epic.rollup.progress;
  return (
    <button
      ref={ref}
      type="button"
      onClick={onClick}
      className={cn(
        "flex w-full flex-col gap-1 rounded-md px-2 py-1.5 text-left hover:bg-layer-1",
        active && "bg-layer-1",
        over && "ring-2 ring-accent-strong"
      )}
    >
      <span className="flex items-center gap-1.5">
        <span className="size-2.5 shrink-0 rounded-sm" style={{ backgroundColor: epic.color }} />
        <span className="truncate text-body-sm-medium text-primary">{epic.name}</span>
      </span>
      <span className="flex items-center gap-2 pl-4">
        <span className="h-1 flex-1 overflow-hidden rounded-full bg-layer-2">
          <span className="block h-full rounded-full bg-success-primary" style={{ width: `${Math.min(pct, 100)}%` }} />
        </span>
        <span className="text-caption-sm-regular text-tertiary tabular-nums">
          {done}/{total}
        </span>
      </span>
    </button>
  );
}

type Props = {
  workspaceSlug: string;
  projectId: string;
  filter: TEpicFilter;
  onFilter: (f: TEpicFilter) => void;
  canEdit: boolean;
};

/** Jira's left "Epics" panel: epics with progress, click to filter, create, drop an item to set its epic. */
export function EpicPanel({ workspaceSlug, projectId, filter, onFilter, canEdit }: Props) {
  const { data, mutate } = useSWR(
    [EPIC_SWR_KEY, workspaceSlug, projectId],
    () => workItemsService.epics(workspaceSlug, projectId),
    { revalidateOnFocus: false }
  );
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const epics = data?.epics ?? [];

  const create = async () => {
    const title = name.trim();
    if (!title || busy) return;
    setBusy(true);
    try {
      const cfg = await workItemsService.config(workspaceSlug, projectId);
      const type = cfg.types.find((t) => t.is_epic);
      if (!type) throw new Error("This project has no Epic work type.");
      await issueService.createIssue(workspaceSlug, projectId, {
        name: title,
        project_id: projectId,
        type_id: type.id,
      });
      setName("");
      setAdding(false);
      await mutate();
    } catch (err) {
      setToast({
        type: "error",
        title: "Couldn't create the epic",
        message: errorText(err, "Please try again."),
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <aside className="hidden w-60 shrink-0 flex-col gap-1 overflow-y-auto border-r border-subtle p-3 lg:flex">
      <div className="flex items-center justify-between px-1 pb-1">
        <span className="text-body-sm-medium text-secondary">Epics</span>
        {canEdit && (
          <button
            type="button"
            className="text-body-sm-regular text-accent-primary hover:underline"
            onClick={() => setAdding(true)}
          >
            Create epic
          </button>
        )}
      </div>
      {adding && (
        <input
          // oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (inline editor)
          autoFocus
          value={name}
          disabled={busy}
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") void create();
            if (e.key === "Escape") setAdding(false);
          }}
          onBlur={() => !name.trim() && setAdding(false)}
          placeholder="Epic name, Enter to create"
          className="h-7 rounded-md border border-accent-strong bg-surface-1 px-2 text-body-sm-regular text-primary outline-none"
        />
      )}
      {(["", "none"] as const).map((key) => (
        <button
          key={key}
          type="button"
          onClick={() => onFilter(key)}
          className={cn(
            "rounded-md px-2 py-1.5 text-left text-body-sm-regular text-secondary hover:bg-layer-1",
            filter === key && "bg-layer-1 text-primary"
          )}
        >
          {key === "" ? "All work items" : "Work items without epic"}
        </button>
      ))}
      {epics.map((epic) => (
        <EpicRow
          key={epic.id}
          epic={epic}
          active={filter === epic.id}
          onClick={() => onFilter(filter === epic.id ? "" : epic.id)}
        />
      ))}
      {epics.length === 0 && <p className="px-2 text-caption-sm-regular text-tertiary">No epics yet.</p>}
      {canEdit && epics.length > 0 && (
        <p className="px-2 pt-2 text-caption-sm-regular text-tertiary">Drag a work item onto an epic to add it.</p>
      )}
    </aside>
  );
}
