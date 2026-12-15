/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { memo, useEffect, useRef, useState } from "react";
import { observer } from "mobx-react";
import { combine } from "@atlaskit/pragmatic-drag-and-drop/combine";
import { draggable, dropTargetForElements } from "@atlaskit/pragmatic-drag-and-drop/element/adapter";
import { Avatar } from "@makeplane/propel/components/avatar";
import { PriorityIcon } from "@plane/blocks/icons";
import { cn, getFileURL } from "@plane/utils";
import { RowChecklistBadge } from "@/components/checklists/row-checklist-badge";
import { WorkTypeIconById } from "@/components/work-types/work-type-icon-by-id";
import { useMember } from "@/hooks/store/use-member";
import type { TBoardItem, TCardField, TEstimation } from "@/services/board.service";
import { CARD_DRAG, isDone, itemEstimate, keyOf } from "./utils";

export const Assignee = observer(function Assignee({ ids }: { ids: string[] }) {
  const { getUserDetails } = useMember();
  if (ids.length === 0)
    return (
      <span
        className="size-5 shrink-0 rounded-full border border-dashed border-subtle-1"
        title="Unassigned"
        aria-label="Unassigned"
      />
    );
  const first = getUserDetails(ids[0]);
  return (
    <span
      className="flex shrink-0 items-center"
      title={ids.map((id) => getUserDetails(id)?.display_name ?? "").join(", ")}
    >
      <Avatar
        alt={first?.display_name ?? undefined}
        fallback={first?.display_name?.[0]?.toUpperCase()}
        src={getFileURL(first?.avatar_url ?? "")}
        size="xs"
      />
      {ids.length > 1 && <span className="ml-1 text-caption-sm-regular text-tertiary">+{ids.length - 1}</span>}
    </span>
  );
});

/** One dot per day in the column, capped at five. They turn amber after three days and red after a week. */
function AgeDots({ days }: { days: number }) {
  const shown = Math.min(Math.max(days, 0), 5);
  const tone = days >= 7 ? "bg-[#ef4444]" : days >= 3 ? "bg-[#f59e0b]" : "bg-[#9ca3af]";
  const label = days <= 0 ? "Moved here today" : `${days} day${days === 1 ? "" : "s"} in this column`;
  return (
    <span className="flex shrink-0 items-center gap-0.5" title={label} aria-label={label}>
      {Array.from({ length: shown }, (_, i) => (
        <span key={i} className={cn("size-1.5 rounded-full", tone)} />
      ))}
    </span>
  );
}

type Props = {
  item: TBoardItem;
  columnId: string;
  fields: Set<TCardField>;
  estimation: TEstimation;
  selected: boolean;
  canEdit: boolean;
  onOpen: (id: string) => void;
};

export const BoardCard = memo(function BoardCard(props: Props) {
  const { item, columnId, fields, estimation, selected, canEdit, onOpen } = props;
  const ref = useRef<HTMLDivElement>(null);
  const [dragging, setDragging] = useState(false);
  const [edge, setEdge] = useState<"before" | "after" | null>(null);
  const done = isDone(item);
  const estimate = itemEstimate(item, estimation);

  useEffect(() => {
    const element = ref.current;
    if (!element || !canEdit) return;
    return combine(
      draggable({
        element,
        getInitialData: () => ({ type: CARD_DRAG, itemId: item.id }),
        onDragStart: () => setDragging(true),
        onDrop: () => setDragging(false),
      }),
      dropTargetForElements({
        element,
        canDrop: ({ source }) => source.data.type === CARD_DRAG && source.data.itemId !== item.id,
        getData: () => ({ kind: "card", itemId: item.id, columnId }),
        onDrag: ({ location, self }) => {
          if (location.current.dropTargets[0]?.element !== self.element) return setEdge(null);
          const rect = element.getBoundingClientRect();
          setEdge(location.current.input.clientY < rect.top + rect.height / 2 ? "before" : "after");
        },
        onDragLeave: () => setEdge(null),
        onDrop: () => setEdge(null),
      })
    );
  }, [canEdit, columnId, item.id]);

  return (
    <div
      ref={ref}
      // oxlint-disable-next-line jsx_a11y/prefer-tag-over-role -- draggable card container that holds nested interactive controls; a <button> cannot contain them
      role="button"
      tabIndex={0}
      data-card-id={item.id}
      data-kb-row
      aria-label={`${keyOf(item)} ${item.name}`}
      aria-pressed={selected}
      onClick={() => onOpen(item.id)}
      onKeyDown={(e) => {
        if (e.key === "Enter" && e.target === e.currentTarget) onOpen(item.id);
      }}
      className={cn(
        "shadow-sm relative flex cursor-pointer flex-col gap-2 rounded-md border border-subtle bg-surface-1 p-2.5 text-left transition-colors outline-none [contain-intrinsic-size:auto_96px] [content-visibility:auto] hover:bg-layer-1 focus-visible:border-accent-strong",
        selected && "border-accent-strong ring-1 ring-accent-strong",
        dragging && "opacity-40"
      )}
    >
      {edge && (
        <span
          className={cn(
            "pointer-events-none absolute right-0 left-0 z-10 h-0.5 rounded bg-accent-primary",
            edge === "before" ? "-top-1.5" : "-bottom-1.5"
          )}
        />
      )}
      <p className={cn("line-clamp-2 text-body-sm-medium break-words", done ? "text-tertiary" : "text-primary")}>
        {item.name}
      </p>
      {fields.has("epic") && item.epic && (
        <span
          className="max-w-full self-start truncate rounded-sm px-1.5 py-0.5 text-caption-sm-medium"
          style={{
            backgroundColor: `${item.epic.color}26`,
            color: item.epic.color,
          }}
          title={`${item.epic.key ? `${item.epic.key} ` : ""}${item.epic.name}`}
        >
          {item.epic.name}
        </span>
      )}
      <div className="flex items-center gap-2">
        {fields.has("type") && (
          <span className="flex size-4 shrink-0 items-center justify-center" data-type-id={item.type_id ?? ""}>
            <WorkTypeIconById typeId={item.type_id} />
          </span>
        )}
        {fields.has("key") && (
          <span className={cn("shrink-0 text-caption-md-medium text-tertiary", done && "line-through")}>
            {keyOf(item)}
          </span>
        )}
        <span className="flex-1" />
        {fields.has("age") && !done && <AgeDots days={item.days_in_column} />}
        <RowChecklistBadge issueId={item.id} />
        {fields.has("priority") && (
          <span className="shrink-0">
            <PriorityIcon priority={item.priority as never} />
          </span>
        )}
        {fields.has("estimate") && estimate && (
          <span
            className="min-w-5 shrink-0 rounded-full bg-layer-1 px-1.5 text-center text-caption-sm-medium text-secondary"
            title="Estimate"
          >
            {estimate}
          </span>
        )}
        {fields.has("assignee") && <Assignee ids={item.assignee_ids} />}
      </div>
    </div>
  );
});
