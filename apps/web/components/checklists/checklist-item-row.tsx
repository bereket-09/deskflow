/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useRef, useState } from "react";
import { combine } from "@atlaskit/pragmatic-drag-and-drop/combine";
import { draggable, dropTargetForElements } from "@atlaskit/pragmatic-drag-and-drop/element/adapter";
import { attachClosestEdge, extractClosestEdge } from "@atlaskit/pragmatic-drag-and-drop-hitbox/closest-edge";
import { observer } from "mobx-react";
import { Avatar } from "@makeplane/propel/components/avatar";
import {
  CalendarOutline,
  DeleteOutline,
  GripOutline,
  StarFilled,
  StarOutline,
  TickOutline,
  UserOutline,
} from "@makeplane/propel/icons";
import { DropIndicator } from "@plane/blocks/common";
import { cn, getFileURL } from "@plane/utils";
import { useMember } from "@/hooks/store/use-member";
import type { TChecklistItem, TChecklistItemStatus, TChecklistItemUpdatePayload } from "@/services/checklists.service";

type Props = {
  item: TChecklistItem;
  disabled?: boolean;
  memberIds: string[];
  onToggle: (item: TChecklistItem) => void;
  onUpdate: (itemId: string, patch: TChecklistItemUpdatePayload) => void;
  onDelete: (item: TChecklistItem) => void;
  onReorder: (sourceId: string, targetId: string, edge: "top" | "bottom") => void;
};

type ActivePopover = "assignee" | "due" | "status" | null;

const STATUS_META: Record<TChecklistItemStatus, { label: string; chipClass: string }> = {
  open: { label: "Open", chipClass: "bg-layer-2 text-secondary border-subtle" },
  in_progress: { label: "In progress", chipClass: "bg-accent-subtle text-accent-primary border-subtle" },
  done: { label: "Done", chipClass: "bg-success-subtle text-success-primary border-subtle" },
  skipped: { label: "Skipped", chipClass: "bg-layer-2 text-tertiary border-subtle" },
  blocked: { label: "Blocked", chipClass: "bg-danger-subtle text-danger-primary border-danger-strong/40" },
};

const ALL_STATUSES: TChecklistItemStatus[] = ["open", "in_progress", "done", "skipped", "blocked"];

function formatShortDate(isoDate: string): string {
  const parts = isoDate.split("-");
  if (parts.length !== 3) return isoDate;
  const date = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
  if (Number.isNaN(date.getTime())) return isoDate;
  return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function isPastDue(isoDate: string): boolean {
  const today = new Date();
  const yyyy = today.getFullYear();
  const mm = String(today.getMonth() + 1).padStart(2, "0");
  const dd = String(today.getDate()).padStart(2, "0");
  return isoDate < `${yyyy}-${mm}-${dd}`;
}

export const ChecklistItemRow = observer(function ChecklistItemRow({
  item,
  disabled = false,
  memberIds,
  onToggle,
  onUpdate,
  onDelete,
  onReorder,
}: Props) {
  const { getUserDetails } = useMember();
  const rowRef = useRef<HTMLDivElement | null>(null);
  const handleRef = useRef<HTMLButtonElement | null>(null);
  const popoverRef = useRef<HTMLDivElement | null>(null);
  const editInputRef = useRef<HTMLInputElement | null>(null);
  const memberSearchRef = useRef<HTMLInputElement | null>(null);

  const [isDragging, setIsDragging] = useState(false);
  const [closestEdge, setClosestEdge] = useState<"top" | "bottom" | null>(null);

  const [editing, setEditing] = useState(false);
  const [draftText, setDraftText] = useState(item.text);
  const [popover, setPopover] = useState<ActivePopover>(null);
  const [memberQuery, setMemberQuery] = useState("");

  useEffect(() => {
    if (!editing) setDraftText(item.text);
    else requestAnimationFrame(() => editInputRef.current?.focus());
  }, [item.text, editing]);

  useEffect(() => {
    if (!popover) {
      setMemberQuery("");
      return;
    }
    if (popover === "assignee") {
      requestAnimationFrame(() => memberSearchRef.current?.focus());
    }
    const onPointerDown = (e: MouseEvent) => {
      if (popoverRef.current && !popoverRef.current.contains(e.target as Node)) {
        setPopover(null);
      }
    };
    document.addEventListener("mousedown", onPointerDown);
    return () => document.removeEventListener("mousedown", onPointerDown);
  }, [popover]);

  useEffect(() => {
    const element = rowRef.current;
    if (!element) return;

    const data = { type: "checklist-item", id: item.id, checklistId: item.checklist };

    return combine(
      draggable({
        element,
        dragHandle: handleRef.current ?? undefined,
        canDrag: () => !disabled && !editing,
        getInitialData: () => data,
        onDragStart: () => setIsDragging(true),
        onDrop: () => setIsDragging(false),
      }),
      dropTargetForElements({
        element,
        canDrop: ({ source }) =>
          !disabled &&
          source.data?.type === "checklist-item" &&
          source.data?.checklistId === item.checklist &&
          source.data?.id !== item.id,
        getData: ({ input, element: target }) =>
          attachClosestEdge(data, {
            input,
            element: target,
            allowedEdges: ["top", "bottom"],
          }),
        onDragEnter: ({ self }) => {
          const edge = extractClosestEdge(self.data);
          setClosestEdge(edge === "top" || edge === "bottom" ? edge : null);
        },
        onDrag: ({ self }) => {
          const edge = extractClosestEdge(self.data);
          setClosestEdge(edge === "top" || edge === "bottom" ? edge : null);
        },
        onDragLeave: () => setClosestEdge(null),
        onDrop: ({ self, source }) => {
          setClosestEdge(null);
          const sourceId = source.data?.id as string | undefined;
          const edge = extractClosestEdge(self.data);
          if (sourceId && (edge === "top" || edge === "bottom")) {
            onReorder(sourceId, item.id, edge);
          }
        },
      })
    );
  }, [item.id, item.checklist, disabled, editing, onReorder]);

  const commitTextEdit = () => {
    const trimmed = draftText.trim();
    setEditing(false);
    if (!trimmed) {
      setDraftText(item.text);
      return;
    }
    if (trimmed !== item.text) {
      onUpdate(item.id, { text: trimmed });
    }
  };

  const assignedUser = item.assignee_id ? (getUserDetails(item.assignee_id) ?? item.assignee) : item.assignee;
  const assigneeName =
    assignedUser?.display_name ||
    [assignedUser?.first_name, assignedUser?.last_name].filter(Boolean).join(" ") ||
    "Assignee";

  const overdue = Boolean(item.due_date && !item.is_checked && isPastDue(item.due_date));
  const showStatusChip = item.status !== "open" && item.status !== "done";

  const filteredMembers = memberIds
    .map((id) => getUserDetails(id))
    .filter((u): u is NonNullable<typeof u> => Boolean(u))
    .filter((u) => {
      const q = memberQuery.trim().toLowerCase();
      if (!q) return true;
      const label = (u.display_name || `${u.first_name ?? ""} ${u.last_name ?? ""}` || u.email || "").toLowerCase();
      return label.includes(q);
    });

  return (
    <div ref={rowRef} className={cn("group relative", isDragging && "opacity-40")}>
      <DropIndicator isVisible={closestEdge === "top"} classNames="absolute inset-x-0 -top-0.5 z-10" />

      <div
        className={cn(
          "flex min-h-8 items-start gap-1.5 rounded-md px-1.5 py-1 transition-colors",
          "hover:bg-layer-1/80",
          popover && "bg-layer-1/80"
        )}
      >
        {/* Drag handle */}
        {!disabled ? (
          <button
            ref={handleRef}
            type="button"
            tabIndex={-1}
            aria-label="Drag to reorder"
            className="mt-1 flex size-4 shrink-0 cursor-grab items-center justify-center rounded text-tertiary opacity-0 transition-opacity group-hover:opacity-100 focus:opacity-100 active:cursor-grabbing"
          >
            <GripOutline className="size-3.5" />
          </button>
        ) : (
          <span className="w-1 shrink-0" />
        )}

        {/* Checkbox */}
        <label className="relative mt-0.5 flex size-4 shrink-0 cursor-pointer items-center justify-center">
          <input
            type="checkbox"
            checked={item.is_checked}
            disabled={disabled}
            onChange={() => onToggle(item)}
            aria-label={`Mark "${item.text}" as ${item.is_checked ? "incomplete" : "complete"}`}
            className="peer sr-only"
          />
          <span
            className={cn(
              "flex size-4 items-center justify-center rounded border transition-colors peer-focus-visible:ring-2 peer-focus-visible:ring-accent-strong",
              item.is_checked
                ? "border-success-strong bg-success-primary text-on-color"
                : "border-strong bg-surface-1 hover:border-accent-strong",
              disabled && "cursor-default opacity-70"
            )}
          >
            {item.is_checked && <TickOutline className="size-3 stroke-[2.5]" />}
          </span>
        </label>

        {/* Text + inline metadata */}
        <div className="min-w-0 flex-1">
          {editing ? (
            <input
              ref={editInputRef}
              value={draftText}
              maxLength={1000}
              onChange={(e) => setDraftText(e.target.value)}
              onBlur={commitTextEdit}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  commitTextEdit();
                } else if (e.key === "Escape") {
                  e.preventDefault();
                  setDraftText(item.text);
                  setEditing(false);
                }
              }}
              aria-label="Edit checklist item"
              className="w-full rounded border border-accent-strong bg-surface-1 px-1.5 py-0.5 text-13 text-primary outline-none"
            />
          ) : (
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                disabled={disabled}
                onClick={() => {
                  if (!disabled) {
                    setDraftText(item.text);
                    setEditing(true);
                  }
                }}
                className={cn(
                  "min-w-0 text-left text-13 leading-snug break-words",
                  item.is_checked ? "text-tertiary line-through" : "text-primary",
                  !disabled && "cursor-text hover:text-primary"
                )}
              >
                <span>{item.text}</span>
                {item.is_mandatory && (
                  <span className="ml-1 font-semibold text-danger-primary no-underline" title="Mandatory item">
                    *
                  </span>
                )}
              </button>

              {showStatusChip && (
                <button
                  type="button"
                  disabled={disabled}
                  onClick={() => setPopover((p) => (p === "status" ? null : "status"))}
                  className={cn(
                    "py-0.2 inline-flex items-center rounded border px-1.5 text-10 font-medium",
                    STATUS_META[item.status].chipClass
                  )}
                >
                  {STATUS_META[item.status].label}
                </button>
              )}

              {item.due_date && (
                <span
                  className={cn(
                    "py-0.2 inline-flex items-center gap-1 rounded px-1.5 text-11 tabular-nums",
                    overdue ? "bg-danger-subtle text-danger-primary" : "bg-layer-2 text-tertiary"
                  )}
                  title={`Due ${item.due_date}`}
                >
                  <CalendarOutline className="size-3" />
                  {formatShortDate(item.due_date)}
                </span>
              )}

              {assignedUser && (
                <span className="inline-flex items-center" title={assigneeName}>
                  <Avatar
                    size="xs"
                    src={assignedUser.avatar_url ? getFileURL(assignedUser.avatar_url) : undefined}
                    alt={assigneeName}
                    fallback={assigneeName.slice(0, 1).toUpperCase()}
                  />
                </span>
              )}
            </div>
          )}
        </div>

        {/* Hover actions */}
        {!disabled && !editing && (
          <div
            ref={popoverRef}
            className={cn(
              "relative flex shrink-0 items-center gap-0.5 transition-opacity",
              popover ? "opacity-100" : "opacity-0 group-focus-within:opacity-100 group-hover:opacity-100"
            )}
          >
            {/* Status button */}
            <button
              type="button"
              onClick={() => setPopover((p) => (p === "status" ? null : "status"))}
              title="Set status"
              aria-label="Set item status"
              className={cn(
                "rounded px-1.5 py-0.5 text-11 text-tertiary hover:bg-layer-2 hover:text-primary",
                popover === "status" && "bg-layer-2 text-primary"
              )}
            >
              {STATUS_META[item.status].label}
            </button>

            {/* Mandatory toggle */}
            <button
              type="button"
              onClick={() => onUpdate(item.id, { is_mandatory: !item.is_mandatory })}
              title={item.is_mandatory ? "Remove mandatory" : "Mark mandatory"}
              aria-label={item.is_mandatory ? "Remove mandatory" : "Mark mandatory"}
              className={cn(
                "flex size-6 items-center justify-center rounded hover:bg-layer-2",
                item.is_mandatory ? "text-danger-primary" : "text-tertiary hover:text-primary"
              )}
            >
              {item.is_mandatory ? <StarFilled className="size-3.5" /> : <StarOutline className="size-3.5" />}
            </button>

            {/* Assignee picker button */}
            <button
              type="button"
              onClick={() => setPopover((p) => (p === "assignee" ? null : "assignee"))}
              title="Assign member"
              aria-label="Assign member"
              className={cn(
                "flex size-6 items-center justify-center rounded text-tertiary hover:bg-layer-2 hover:text-primary",
                popover === "assignee" && "bg-layer-2 text-primary"
              )}
            >
              <UserOutline className="size-3.5" />
            </button>

            {/* Due date picker button */}
            <button
              type="button"
              onClick={() => setPopover((p) => (p === "due" ? null : "due"))}
              title="Set due date"
              aria-label="Set due date"
              className={cn(
                "flex size-6 items-center justify-center rounded text-tertiary hover:bg-layer-2 hover:text-primary",
                popover === "due" && "bg-layer-2 text-primary"
              )}
            >
              <CalendarOutline className="size-3.5" />
            </button>

            {/* Delete button */}
            <button
              type="button"
              onClick={() => onDelete(item)}
              title="Delete item"
              aria-label="Delete item"
              className="flex size-6 items-center justify-center rounded text-tertiary hover:bg-danger-subtle hover:text-danger-primary"
            >
              <DeleteOutline className="size-3.5" />
            </button>

            {/* Assignee popover */}
            {popover === "assignee" && (
              <div className="shadow-lg absolute top-full right-0 z-30 mt-1 w-56 overflow-hidden rounded-lg border border-subtle bg-surface-1">
                {memberIds.length > 5 && (
                  <div className="border-b border-subtle p-1.5">
                    <input
                      ref={memberSearchRef}
                      value={memberQuery}
                      onChange={(e) => setMemberQuery(e.target.value)}
                      placeholder="Search members..."
                      className="w-full rounded border border-subtle bg-surface-1 px-2 py-1 text-12 text-primary outline-none focus:border-accent-strong"
                    />
                  </div>
                )}
                <ul className="max-h-52 overflow-y-auto py-1 text-12">
                  <li>
                    <button
                      type="button"
                      onClick={() => {
                        onUpdate(item.id, { assignee_id: null });
                        setPopover(null);
                      }}
                      className="flex w-full items-center gap-2 px-2.5 py-1.5 text-left text-tertiary hover:bg-layer-1 hover:text-primary"
                    >
                      <span>Unassigned</span>
                      {!item.assignee_id && <span className="ml-auto text-accent-primary">✓</span>}
                    </button>
                  </li>
                  {filteredMembers.map((u) => {
                    const name =
                      u.display_name || [u.first_name, u.last_name].filter(Boolean).join(" ") || u.email || "Member";
                    const selected = item.assignee_id === u.id;
                    return (
                      <li key={u.id}>
                        <button
                          type="button"
                          onClick={() => {
                            onUpdate(item.id, { assignee_id: u.id });
                            setPopover(null);
                          }}
                          className="flex w-full items-center gap-2 px-2.5 py-1.5 text-left text-primary hover:bg-layer-1"
                        >
                          <Avatar
                            size="xs"
                            src={u.avatar_url ? getFileURL(u.avatar_url) : undefined}
                            alt={name}
                            fallback={name.slice(0, 1).toUpperCase()}
                          />
                          <span className="min-w-0 flex-1 truncate">{name}</span>
                          {selected && <span className="text-accent-primary">✓</span>}
                        </button>
                      </li>
                    );
                  })}
                  {filteredMembers.length === 0 && (
                    <li className="px-2.5 py-1.5 text-tertiary">No project members found</li>
                  )}
                </ul>
              </div>
            )}

            {/* Due date popover */}
            {popover === "due" && (
              <div className="shadow-lg absolute top-full right-0 z-30 mt-1 flex flex-col gap-2 rounded-lg border border-subtle bg-surface-1 p-2.5">
                <input
                  type="date"
                  value={item.due_date ?? ""}
                  onChange={(e) => {
                    onUpdate(item.id, { due_date: e.target.value || null });
                    setPopover(null);
                  }}
                  className="rounded border border-subtle bg-surface-1 px-2 py-1 text-12 text-primary outline-none focus:border-accent-strong"
                />
                {item.due_date && (
                  <button
                    type="button"
                    onClick={() => {
                      onUpdate(item.id, { due_date: null });
                      setPopover(null);
                    }}
                    className="text-left text-11 text-danger-primary hover:underline"
                  >
                    Clear due date
                  </button>
                )}
              </div>
            )}

            {/* Status popover */}
            {popover === "status" && (
              <div className="shadow-lg absolute top-full right-0 z-30 mt-1 w-36 overflow-hidden rounded-lg border border-subtle bg-surface-1 py-1">
                {ALL_STATUSES.map((st) => (
                  <button
                    key={st}
                    type="button"
                    onClick={() => {
                      onUpdate(item.id, { status: st });
                      setPopover(null);
                    }}
                    className="flex w-full items-center justify-between px-2.5 py-1.5 text-left text-12 text-primary hover:bg-layer-1"
                  >
                    <span>{STATUS_META[st].label}</span>
                    {item.status === st && <span className="text-accent-primary">✓</span>}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      <DropIndicator isVisible={closestEdge === "bottom"} classNames="absolute inset-x-0 -bottom-0.5 z-10" />
    </div>
  );
});
