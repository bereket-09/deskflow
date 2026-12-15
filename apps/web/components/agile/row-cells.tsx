/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { observer } from "mobx-react";
import { Avatar } from "@makeplane/propel/components/avatar";
import { AvatarGroup } from "@makeplane/propel/components/avatar-group";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@makeplane/propel/components/menu";
import { Popover, PopoverContent, PopoverTrigger } from "@makeplane/propel/components/popover";
import { ChevronDownOutline } from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import { cn, getFileURL } from "@plane/utils";
import { useEpics } from "@/components/work-types/use-work-types";
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { useMember } from "@/hooks/store/use-member";
import { useProjectState } from "@/hooks/store/use-project-state";
import { IssueService } from "@/services/issue/issue.service";
import type { TBacklogItem } from "@/services/agile.service";
import { formatMinutes, isValidDuration, timeTrackingService } from "@/services/time-tracking.service";
import { errorText } from "./utils";

const issueService = new IssueService();

/** One shared set of column widths so every row and header lines up. */
export const COLUMN = {
  epic: "w-36",
  status: "w-36",
  effort: "w-16",
  priority: "w-6",
  assignee: "w-10",
  actions: "w-7",
} as const;

export type TCellContext = {
  workspaceSlug: string;
  projectId: string;
  canEdit: boolean;
  /** Re-read the board after a change. */
  refresh: () => void | Promise<unknown>;
};

const GROUP_CHIP: Record<string, string> = {
  completed: "bg-success-subtle text-success-primary",
  cancelled: "bg-success-subtle text-success-primary",
  started: "bg-[#4c9aff29] text-[#2b6fd9]",
};
const NEUTRAL_CHIP = "bg-layer-2 text-secondary";

/** Chip colour for a status category: to do grey, in progress blue, done green. */
export function categoryChip(group: string | null | undefined): string {
  return (group && GROUP_CHIP[group]) || NEUTRAL_CHIP;
}

const stop = (event: React.SyntheticEvent) => event.stopPropagation();

// ---------------------------------------------------------------------------------------------- status

export const StatusCell = observer(function StatusCell({ item, ctx }: { item: TBacklogItem; ctx: TCellContext }) {
  const { getProjectStates, fetchProjectStates } = useProjectState();
  const [open, setOpen] = useState(false);
  const states = getProjectStates(ctx.projectId);
  useEffect(() => {
    if (open && !states) void fetchProjectStates(ctx.workspaceSlug, ctx.projectId);
  }, [open, states, fetchProjectStates, ctx.workspaceSlug, ctx.projectId]);

  const label = item.state.name ?? "No status";
  const pill = (
    <span
      className={cn(
        "inline-flex h-6 max-w-full items-center gap-1 rounded-sm px-1.5 text-caption-sm-medium uppercase",
        categoryChip(item.state.group)
      )}
    >
      <span className="truncate">{label}</span>
      {ctx.canEdit && <ChevronDownOutline className="size-3 shrink-0" />}
    </span>
  );
  if (!ctx.canEdit) return <div className={cn("shrink-0", COLUMN.status)}>{pill}</div>;

  const change = async (stateId: string) => {
    if (stateId === item.state.id) return;
    try {
      await issueService.patchIssue(ctx.workspaceSlug, ctx.projectId, item.id, {
        state_id: stateId,
      });
      await ctx.refresh();
    } catch (err) {
      setToast({
        type: "error",
        title: "Couldn't change the status",
        message: errorText(err, "Please try again."),
      });
    }
  };
  return (
    // oxlint-disable-next-line jsx_a11y/no-static-element-interactions -- wrapper only stops click/key events from reaching the row; the controls inside are the interactive elements
    <div className={cn("shrink-0", COLUMN.status)} onClick={stop} onKeyDown={stop}>
      <Menu open={open} onOpenChange={setOpen}>
        <MenuTrigger
          render={
            <button
              type="button"
              aria-label={`Status: ${label}. Change status`}
              className="flex max-w-full rounded-sm focus-visible:ring-2 focus-visible:ring-accent-strong focus-visible:outline-none"
            />
          }
        >
          {pill}
        </MenuTrigger>
        <MenuContent align="start">
          {(states ?? []).map((state) => (
            <MenuItem
              key={state.id}
              label={state.name}
              selected={state.id === item.state.id}
              onClick={() => void change(state.id)}
            />
          ))}
          {!states && <div className="px-3 py-2 text-caption-md-regular text-tertiary">Loading…</div>}
        </MenuContent>
      </Menu>
    </div>
  );
});

// ---------------------------------------------------------------------------------------------- epic

function EpicSquare({ color }: { color: string }) {
  return <span className="size-2.5 shrink-0 rounded-[3px]" style={{ backgroundColor: color }} aria-hidden />;
}

function EpicChipBody({ epic }: { epic: NonNullable<TBacklogItem["epic"]> }) {
  return (
    <span
      className="inline-flex h-6 max-w-full items-center gap-1.5 rounded-sm bg-layer-2 px-1.5 text-caption-sm-medium text-secondary"
      title={`${epic.key} ${epic.name}`}
    >
      <EpicSquare color={epic.color} />
      <span className="truncate uppercase">{epic.name}</span>
    </span>
  );
}

const EpicMenuBody = observer(function EpicMenuBody({
  item,
  ctx,
  close,
}: {
  item: TBacklogItem;
  ctx: TCellContext;
  close: () => void;
}) {
  const { data, isLoading } = useEpics(ctx.workspaceSlug, ctx.projectId);
  const { setPeekIssue } = useIssueDetail();
  const [query, setQuery] = useState("");
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    input.current?.focus();
  }, []);
  const epics = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (data?.epics ?? []).filter((e) => !q || `${e.key} ${e.name}`.toLowerCase().includes(q));
  }, [data, query]);

  const setParent = async (parentId: string | null) => {
    close();
    try {
      await issueService.patchIssue(ctx.workspaceSlug, ctx.projectId, item.id, {
        parent_id: parentId,
      });
      await ctx.refresh();
    } catch (err) {
      setToast({
        type: "error",
        title: "Couldn't change the epic",
        message: errorText(err, "Please try again."),
      });
    }
  };
  const action =
    "flex w-full items-center rounded-sm px-2 py-1.5 text-left text-body-sm-regular text-primary hover:bg-layer-1 focus-visible:bg-layer-1 focus-visible:outline-none";

  return (
    <div className="flex w-64 flex-col gap-1" role="dialog" aria-label="Choose an epic">
      <input
        ref={input}
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Search epics"
        aria-label="Search epics"
        className="h-8 w-full rounded-sm border border-subtle-1 bg-surface-1 px-2 text-body-sm-regular text-primary outline-none focus:border-strong"
      />
      <div className="px-2 pt-1 text-caption-sm-medium text-tertiary uppercase">Recent</div>
      <ul className="max-h-56 overflow-y-auto" aria-label="Epics">
        {isLoading && <li className="px-2 py-1.5 text-caption-md-regular text-tertiary">Loading…</li>}
        {!isLoading && epics.length === 0 && (
          <li className="px-2 py-1.5 text-caption-md-regular text-tertiary">No open epics</li>
        )}
        {epics.map((epic) => (
          <li key={epic.id}>
            <button
              type="button"
              className={cn(action, "gap-2", epic.id === item.epic?.id && "bg-layer-1")}
              aria-current={epic.id === item.epic?.id}
              onClick={() => void setParent(epic.id)}
            >
              <EpicSquare color={epic.color} />
              <span className="shrink-0 text-caption-md-medium text-tertiary">{epic.key}</span>
              <span className="truncate">{epic.name}</span>
            </button>
          </li>
        ))}
      </ul>
      <div className="mt-1 flex flex-col border-t border-subtle pt-1">
        {item.epic && (
          <button
            type="button"
            className={action}
            onClick={() => {
              close();
              setPeekIssue({
                workspaceSlug: ctx.workspaceSlug,
                projectId: ctx.projectId,
                issueId: item.epic!.id,
              });
            }}
          >
            View parent
          </button>
        )}
        <Link className={action} href={`/${ctx.workspaceSlug}/projects/${ctx.projectId}/epics`} onClick={close}>
          View all
        </Link>
        {item.epic && (
          <button type="button" className={action} onClick={() => void setParent(null)}>
            Remove parent
          </button>
        )}
      </div>
    </div>
  );
});

export function EpicCell({ item, ctx }: { item: TBacklogItem; ctx: TCellContext }) {
  const [open, setOpen] = useState(false);
  const { epic } = item;
  // Sub-tasks sit under a story: they show the epic of their parent, which can't be changed here.
  const isSubtask = !!item.parent_id && item.parent_id !== epic?.id;
  if (isSubtask || !ctx.canEdit) {
    return <div className={cn("shrink-0", COLUMN.epic)}>{epic && <EpicChipBody epic={epic} />}</div>;
  }
  return (
    // oxlint-disable-next-line jsx_a11y/no-static-element-interactions -- wrapper only stops click/key events from reaching the row; the controls inside are the interactive elements
    <div className={cn("shrink-0", COLUMN.epic)} onClick={stop} onKeyDown={stop}>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger
          render={
            <button
              type="button"
              aria-label={epic ? `Epic: ${epic.name}. Change epic` : "Add epic"}
              className={cn(
                "flex max-w-full rounded-sm focus-visible:ring-2 focus-visible:ring-accent-strong focus-visible:outline-none",
                !epic && !open && "opacity-0 group-hover/row:opacity-100 focus-visible:opacity-100"
              )}
            />
          }
        >
          {epic ? (
            <EpicChipBody epic={epic} />
          ) : (
            <span className="inline-flex h-6 items-center gap-1 rounded-sm border border-dashed border-subtle-1 px-1.5 text-caption-sm-medium text-tertiary hover:bg-layer-2">
              + Epic
            </span>
          )}
        </PopoverTrigger>
        <PopoverContent variant="rich" side="bottom" align="start">
          <EpicMenuBody item={item} ctx={ctx} close={() => setOpen(false)} />
        </PopoverContent>
      </Popover>
    </div>
  );
}

// ---------------------------------------------------------------------------------------------- effort

export function EffortCell({ item, ctx }: { item: TBacklogItem; ctx: TCellContext }) {
  const original = item.time.original_minutes;
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  const [saving, setSaving] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const cancelled = useRef(false);

  useEffect(() => {
    if (editing) {
      cancelled.current = false;
      input.current?.focus();
      input.current?.select();
    }
  }, [editing]);

  const chip =
    "inline-flex h-6 min-w-9 items-center justify-center rounded-sm bg-layer-2 px-1.5 text-caption-sm-medium text-secondary tabular-nums";

  const save = async () => {
    if (cancelled.current || saving) return;
    const value = text.trim();
    if (value === (original === null ? "" : formatMinutes(original))) return setEditing(false);
    if (value && !isValidDuration(value)) {
      setToast({
        type: "error",
        title: "Use a format like 1w 2d 3h 30m",
        message: "1d is 8 hours, 1w is 5 days.",
      });
      return;
    }
    setSaving(true);
    try {
      await timeTrackingService.setEstimates(ctx.workspaceSlug, ctx.projectId, item.id, { original: value });
      setEditing(false);
      await ctx.refresh();
    } catch (err) {
      setToast({
        type: "error",
        title: "Couldn't save the estimate",
        message: errorText(err, "Please try again."),
      });
    } finally {
      setSaving(false);
    }
  };

  if (editing) {
    return (
      // oxlint-disable-next-line jsx_a11y/click-events-have-key-events, jsx_a11y/no-static-element-interactions -- wrapper only stops clicks from reaching the row; the input inside is the interactive element
      <div className={cn("shrink-0", COLUMN.effort)} onClick={stop}>
        <input
          ref={input}
          value={text}
          disabled={saving}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            e.stopPropagation();
            if (e.key === "Enter") {
              e.preventDefault();
              void save();
            } else if (e.key === "Escape") {
              e.preventDefault();
              cancelled.current = true;
              setEditing(false);
            }
          }}
          onBlur={() => void save()}
          placeholder="2d 4h"
          aria-label={`Original estimate for ${item.project_identifier}-${item.sequence_id}. Enter saves, Escape cancels`}
          className="h-6 w-full rounded-sm border border-strong bg-surface-1 px-1.5 text-caption-sm-medium text-primary tabular-nums outline-none"
        />
      </div>
    );
  }
  const label = original === null ? "Set estimate" : formatMinutes(original);
  return (
    // oxlint-disable-next-line jsx_a11y/no-static-element-interactions -- wrapper only stops click/key events from reaching the row; the controls inside are the interactive elements
    <div className={cn("shrink-0", COLUMN.effort)} onClick={stop} onKeyDown={stop}>
      {ctx.canEdit ? (
        <button
          type="button"
          title="Original estimate"
          aria-label={original === null ? "Set original estimate" : `Original estimate ${label}. Edit`}
          onClick={() => {
            setText(original === null ? "" : formatMinutes(original));
            setEditing(true);
          }}
          className={cn(
            chip,
            "hover:bg-layer-2-hover focus-visible:ring-2 focus-visible:ring-accent-strong focus-visible:outline-none",
            original === null && "text-transparent hover:text-tertiary focus-visible:text-tertiary"
          )}
        >
          {original === null ? "–" : label}
        </button>
      ) : (
        original !== null && (
          <span className={chip} title="Original estimate">
            {label}
          </span>
        )
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------------------------- people

export const AssigneeStack = observer(function AssigneeStack({
  ids,
  max = 3,
  placeholder = true,
}: {
  ids: string[];
  max?: number;
  placeholder?: boolean;
}) {
  const { getUserDetails } = useMember();
  if (ids.length === 0)
    return !placeholder ? null : (
      <span className="size-5 rounded-full border border-dashed border-subtle-1" role="img" aria-label="Unassigned" />
    );
  const names = ids.map((id) => getUserDetails(id)?.display_name ?? "").filter(Boolean);
  return (
    <AvatarGroup size="xs" max={max} total={ids.length} label={names.join(", ")}>
      {ids.slice(0, max).map((id) => {
        const user = getUserDetails(id);
        return (
          <Avatar
            key={id}
            alt={user?.display_name ?? undefined}
            fallback={user?.display_name?.[0]?.toUpperCase()}
            src={getFileURL(user?.avatar_url ?? "")}
            size="xs"
          />
        );
      })}
    </AvatarGroup>
  );
});
