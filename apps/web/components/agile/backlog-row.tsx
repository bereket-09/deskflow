/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { memo, useEffect, useRef, useState } from "react";
import { combine } from "@atlaskit/pragmatic-drag-and-drop/combine";
import { draggable, dropTargetForElements } from "@atlaskit/pragmatic-drag-and-drop/element/adapter";
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@makeplane/propel/components/menu";
import { MoreHorizontalOutline } from "@makeplane/propel/icons";
import { PriorityIcon } from "@plane/blocks/icons";
import { cn } from "@plane/utils";
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { RowChecklistBadge } from "@/components/checklists/row-checklist-badge";
import { WorkTypeIconById } from "@/components/work-types/work-type-icon-by-id";
import type { TBacklogItem } from "@/services/agile.service";
import type { TCellContext } from "./row-cells";
import { AssigneeStack, COLUMN, EffortCell, EpicCell, StatusCell } from "./row-cells";
import type { TDropEdge } from "./utils";
import { DRAG_TYPE, formatLongMinutes, timeProgress } from "./utils";

type Props = {
  item: TBacklogItem;
  sectionId: string;
  selected: boolean;
  canEdit: boolean;
  cell: TCellContext;
  getDragIds: (id: string) => string[];
  onClick: (id: string, sectionId: string, event: React.MouseEvent) => void;
  onToggle: (id: string, sectionId: string, range: boolean) => void;
};

export const BacklogRow = memo(function BacklogRow(props: Props) {
  const { item, sectionId, selected, canEdit, cell, getDragIds, onClick, onToggle } = props;
  const ref = useRef<HTMLDivElement>(null);
  const [dragging, setDragging] = useState(false);
  const [edge, setEdge] = useState<TDropEdge | null>(null);
  const dragIdsRef = useRef(getDragIds);
  dragIdsRef.current = getDragIds;

  useEffect(() => {
    const element = ref.current;
    if (!element || !canEdit) return;
    return combine(
      draggable({
        element,
        getInitialData: () => ({
          type: DRAG_TYPE,
          ids: dragIdsRef.current(item.id),
          itemId: item.id,
        }),
        onDragStart: () => setDragging(true),
        onDrop: () => setDragging(false),
      }),
      dropTargetForElements({
        element,
        canDrop: ({ source }) => source.data.type === DRAG_TYPE && !(source.data.ids as string[]).includes(item.id),
        getData: () => ({ kind: "row", sectionId, itemId: item.id }),
        onDrag: ({ location, self }) => {
          // only the innermost target shows the drop line
          if (location.current.dropTargets[0]?.element !== self.element) return setEdge(null);
          const rect = element.getBoundingClientRect();
          setEdge(location.current.input.clientY < rect.top + rect.height / 2 ? "before" : "after");
        },
        onDragLeave: () => setEdge(null),
        onDrop: () => setEdge(null),
      })
    );
  }, [canEdit, item.id, sectionId]);

  const progress = timeProgress(item.time);
  const key = `${item.project_identifier}-${item.sequence_id}`;
  const { setPeekIssue } = useIssueDetail();
  const isDone = item.state.group === "completed" || item.state.group === "cancelled";

  return (
    // oxlint-disable-next-line jsx_a11y/click-events-have-key-events -- keyboard selection/open is handled by the list's data-kb-row navigation
    <div
      ref={ref}
      role="row"
      aria-selected={selected}
      data-row-id={item.id}
      data-kb-row
      onClick={(event) => onClick(item.id, sectionId, event)}
      className={cn(
        "group/row relative flex h-12 cursor-pointer items-center gap-2 border-b border-subtle px-3 text-body-sm-regular transition-colors [contain-intrinsic-size:auto_48px] [content-visibility:auto] hover:bg-layer-1",
        selected && "bg-accent-subtle hover:bg-accent-subtle",
        dragging && "opacity-40"
      )}
    >
      {edge && (
        <span
          className={cn(
            "pointer-events-none absolute right-0 left-0 z-10 h-0.5 bg-accent-primary",
            edge === "before" ? "-top-px" : "-bottom-px"
          )}
        />
      )}
      <input
        type="checkbox"
        checked={selected}
        aria-label={`Select ${item.project_identifier}-${item.sequence_id}`}
        onClick={(event) => {
          event.stopPropagation();
          onToggle(item.id, sectionId, event.shiftKey);
        }}
        onChange={() => {}}
        className={cn(
          "size-3.5 shrink-0 cursor-pointer accent-[var(--color-accent-primary,#3f76ff)]",
          selected ? "opacity-100" : "opacity-0 group-hover/row:opacity-100 focus:opacity-100"
        )}
      />
      <span
        className="flex size-4 shrink-0 items-center justify-center text-tertiary"
        data-type-id={item.type_id ?? ""}
      >
        <WorkTypeIconById typeId={item.type_id} />
      </span>
      <span
        className={cn("w-20 shrink-0 truncate text-caption-md-medium text-tertiary", isDone && "line-through")}
        title={key}
      >
        {key}
      </span>
      <div className="flex min-w-0 flex-1 flex-col justify-center">
        <div className="flex min-w-0 items-center gap-2">
          <span
            className={cn("min-w-0 truncate text-primary", isDone && "text-tertiary line-through")}
            title={item.name}
          >
            {item.name}
          </span>
          <RowChecklistBadge issueId={item.id} />
        </div>
        <span
          className="truncate text-caption-sm-regular text-tertiary tabular-nums"
          title="Time progress • time logged"
        >
          {progress === null ? "None" : `${progress}%`} • {formatLongMinutes(item.time.spent_minutes)}
        </span>
      </div>
      <EpicCell item={item} ctx={cell} />
      <StatusCell item={item} ctx={cell} />
      <EffortCell item={item} ctx={cell} />
      <span className={cn("flex shrink-0 justify-center", COLUMN.priority)} title={`Priority: ${item.priority}`}>
        <PriorityIcon priority={item.priority as never} />
      </span>
      <span className={cn("flex shrink-0 justify-center", COLUMN.assignee)}>
        <AssigneeStack ids={item.assignee_ids} max={1} />
      </span>
      {/* oxlint-disable-next-line jsx_a11y/click-events-have-key-events, jsx_a11y/no-static-element-interactions -- click only stops propagation to the row; the menu inside stays keyboard reachable */}
      <div className={cn("shrink-0", COLUMN.actions)} onClick={(event) => event.stopPropagation()}>
        <Menu>
          <MenuTrigger
            render={
              <IconButton
                variant="ghost"
                size="sm"
                aria-label={`Actions for ${key}`}
                icon={<Icon icon={MoreHorizontalOutline} />}
              />
            }
          />
          <MenuContent align="end">
            <MenuItem
              label="Open work item"
              onClick={() =>
                setPeekIssue({
                  workspaceSlug: cell.workspaceSlug,
                  projectId: cell.projectId,
                  issueId: item.id,
                })
              }
            />
            <MenuItem label="Copy key" onClick={() => void navigator.clipboard?.writeText(key)} />
          </MenuContent>
        </Menu>
      </div>
    </div>
  );
});
