/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useRef, useState } from "react";
import { observer } from "mobx-react";
import { dropTargetForElements } from "@atlaskit/pragmatic-drag-and-drop/element/adapter";
import { Avatar } from "@makeplane/propel/components/avatar";
import { ChevronDownOutline, ChevronRightOutline } from "@makeplane/propel/icons";
import { cn, getFileURL } from "@plane/utils";
import { WorkTypeIconById } from "@/components/work-types/work-type-icon-by-id";
import { useMember } from "@/hooks/store/use-member";
import type { TBoardColumn, TBoardItem, TCardField, TEstimation } from "@/services/board.service";
import { BoardCard } from "./board-card";
import type { TLane, TWip } from "./utils";
import { CARD_DRAG, cellItems, estimateOf, formatEstimate, wipStatus } from "./utils";

const WIP_TINT: Record<TWip, string> = {
  over: "bg-[rgba(239,68,68,0.09)]",
  under: "bg-[rgba(245,158,11,0.10)]",
  ok: "bg-layer-1",
};

type ColumnHeaderProps = {
  column: TBoardColumn;
  /** Rows in the column after filters. */
  shown: TBoardItem[];
  /** Rows in the column before filters; WIP limits count these. */
  total: number;
  filtering: boolean;
  estimation: TEstimation;
  stateNames: string;
};

function ColumnHeader(props: ColumnHeaderProps) {
  const { column, shown, total, filtering, estimation, stateNames } = props;
  const wip = wipStatus(total, column);
  const limit =
    column.min !== null && column.max !== null
      ? `${column.min}-${column.max}`
      : column.max !== null
        ? `max ${column.max}`
        : column.min !== null
          ? `min ${column.min}`
          : null;
  return (
    <div className={cn("flex items-center gap-2 border-b border-subtle px-3 py-2", WIP_TINT[wip])} title={stateNames}>
      <span className="min-w-0 flex-1 truncate text-caption-md-medium tracking-wide text-secondary uppercase">
        {column.name}
      </span>
      <span className="shrink-0 text-caption-md-medium text-tertiary">
        {filtering ? `${shown.length} of ${total}` : total}
      </span>
      {limit && (
        <span
          className={cn(
            "shrink-0 rounded-sm px-1 text-caption-sm-medium",
            wip === "over" && "bg-[rgba(239,68,68,0.18)] text-[#dc2626]",
            wip === "under" && "bg-[rgba(245,158,11,0.2)] text-[#b45309]",
            wip === "ok" && "bg-surface-1 text-tertiary"
          )}
          title={
            wip === "over"
              ? `Over the limit of ${column.max}`
              : wip === "under"
                ? `Under the minimum of ${column.min}`
                : "Work in progress limit"
          }
        >
          {limit}
        </span>
      )}
      {estimation !== "count" && (
        <span className="shrink-0 rounded-full bg-surface-1 px-1.5 text-caption-sm-medium text-secondary">
          {formatEstimate(estimateOf(shown, estimation), estimation)}
        </span>
      )}
    </div>
  );
}

const LaneTitle = observer(function LaneTitle({ lane }: { lane: TLane }) {
  const { getUserDetails } = useMember();
  if (lane.kind === "assignee" && lane.userId) {
    const user = getUserDetails(lane.userId);
    return (
      <>
        <Avatar
          alt={user?.display_name ?? undefined}
          fallback={user?.display_name?.[0]?.toUpperCase()}
          src={getFileURL(user?.avatar_url ?? "")}
          size="xs"
        />
        <span className="truncate text-body-sm-medium text-primary">{user?.display_name ?? "Member"}</span>
      </>
    );
  }
  return (
    <>
      {lane.kind === "epic" && lane.color && (
        <span className="size-2.5 shrink-0 rounded-sm" style={{ backgroundColor: lane.color }} />
      )}
      {lane.kind === "parent" && lane.typeId && (
        <span className="flex size-4 shrink-0 items-center justify-center">
          <WorkTypeIconById typeId={lane.typeId} />
        </span>
      )}
      {lane.key && <span className="shrink-0 text-caption-md-medium text-tertiary">{lane.key}</span>}
      <span className="truncate text-body-sm-medium text-primary">{lane.label}</span>
    </>
  );
});

type CellProps = {
  column: TBoardColumn;
  laneId: string;
  items: TBoardItem[];
  wip: TWip;
  dimmed: boolean;
  fields: Set<TCardField>;
  estimation: TEstimation;
  selectedId: string | null;
  canEdit: boolean;
  onOpen: (id: string) => void;
  canDrop: (itemId: string, columnId: string) => boolean;
};

function Cell(props: CellProps) {
  const { column, laneId, items, wip, dimmed, fields, estimation, selectedId, canEdit, onOpen, canDrop } = props;
  const ref = useRef<HTMLDivElement>(null);
  const [over, setOver] = useState(false);
  const dropRef = useRef(canDrop);
  dropRef.current = canDrop;

  useEffect(() => {
    const element = ref.current;
    if (!element || !canEdit) return;
    return dropTargetForElements({
      element,
      canDrop: ({ source }) =>
        source.data.type === CARD_DRAG && dropRef.current(source.data.itemId as string, column.id),
      getData: () => ({ kind: "cell", columnId: column.id, laneId }),
      onDragEnter: () => setOver(true),
      onDragLeave: () => setOver(false),
      onDrop: () => setOver(false),
    });
  }, [canEdit, column.id, laneId]);

  return (
    <div
      ref={ref}
      data-column-id={column.id}
      className={cn(
        "flex min-h-24 flex-col gap-2 border-r border-subtle p-2 transition-[opacity,box-shadow]",
        WIP_TINT[wip],
        dimmed && "opacity-40",
        over && "shadow-[inset_0_0_0_2px_var(--color-accent-primary,#3f76ff)]"
      )}
    >
      {items.map((item) => (
        <BoardCard
          key={item.id}
          item={item}
          columnId={column.id}
          fields={fields}
          estimation={estimation}
          selected={selectedId === item.id}
          canEdit={canEdit}
          onOpen={onOpen}
        />
      ))}
    </div>
  );
}

type GridProps = {
  columns: TBoardColumn[];
  lanes: TLane[];
  /** Rows per column before filters; WIP limits count these. */
  totals: Map<string, number>;
  colOf: Map<string, string>;
  fields: Set<TCardField>;
  estimation: TEstimation;
  selectedId: string | null;
  canEdit: boolean;
  collapsed: Set<string>;
  filtering: boolean;
  stateNames: Map<string, string>;
  /** True for columns the card being dragged may not go to. */
  isDimmed: (columnId: string) => boolean;
  onToggleLane: (id: string) => void;
  onOpen: (id: string) => void;
  canDrop: (itemId: string, columnId: string) => boolean;
};

export const BoardGrid = observer(function BoardGrid(props: GridProps) {
  const { columns, lanes, totals, colOf, collapsed, filtering, stateNames } = props;
  const template = {
    gridTemplateColumns: `repeat(${columns.length}, minmax(0, 1fr))`,
  };
  const perColumn = new Map(columns.map((c) => [c.id, [] as TBoardItem[]]));
  for (const lane of lanes)
    for (const item of lane.items) {
      const id = item.state.id ? colOf.get(item.state.id) : undefined;
      if (id) perColumn.get(id)?.push(item);
    }
  return (
    // Columns share the width but never shrink below Jira's ~270px; long titles wrap instead of widening them
    <div className="w-full" style={{ minWidth: columns.length * 272 }}>
      <div className="sticky top-0 z-20 grid bg-surface-1" style={template}>
        {columns.map((column) => (
          <ColumnHeader
            key={column.id}
            column={column}
            shown={perColumn.get(column.id) ?? []}
            total={totals.get(column.id) ?? 0}
            filtering={filtering}
            estimation={props.estimation}
            stateNames={column.state_ids.map((id) => stateNames.get(id) ?? "").join(", ")}
          />
        ))}
      </div>
      {lanes.map((lane) => {
        const isCollapsed = collapsed.has(lane.id);
        return (
          <section key={lane.id} aria-label={lane.label || "Work items"}>
            {lane.kind !== "none" && (
              <button
                type="button"
                aria-expanded={!isCollapsed}
                onClick={() => props.onToggleLane(lane.id)}
                className="sticky left-0 z-10 flex w-full items-center gap-2 border-b border-subtle bg-surface-1 px-3 py-1.5 text-left hover:bg-layer-1"
              >
                {isCollapsed ? (
                  <ChevronRightOutline className="size-4 shrink-0 text-tertiary" />
                ) : (
                  <ChevronDownOutline className="size-4 shrink-0 text-tertiary" />
                )}
                <LaneTitle lane={lane} />
                <span className="shrink-0 text-caption-md-regular text-tertiary">
                  {lane.items.length} work item
                  {lane.items.length === 1 ? "" : "s"}
                </span>
              </button>
            )}
            {!isCollapsed && (
              <div className="grid" style={template}>
                {columns.map((column) => (
                  <Cell
                    key={column.id}
                    column={column}
                    laneId={lane.id}
                    items={cellItems(lane, column.id, colOf)}
                    wip={wipStatus(totals.get(column.id) ?? 0, column)}
                    dimmed={props.isDimmed(column.id)}
                    fields={props.fields}
                    estimation={props.estimation}
                    selectedId={props.selectedId}
                    canEdit={props.canEdit}
                    onOpen={props.onOpen}
                    canDrop={props.canDrop}
                  />
                ))}
              </div>
            )}
          </section>
        );
      })}
    </div>
  );
});
