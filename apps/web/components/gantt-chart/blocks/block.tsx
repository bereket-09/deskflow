/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { RefObject } from "react";
import { useEffect, useRef, useState } from "react";
import { observer } from "mobx-react";
import { CloseOutline } from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
// components
import type { IBlockUpdateData, IBlockUpdateDependencyData } from "@plane/types";
import { cn } from "@plane/utils";
import RenderIfVisible from "@/components/core/render-if-visible-HOC";
// helpers
// hooks
import { useTimeLineChartStore } from "@/hooks/use-timeline-chart";
// constants
import { BLOCK_HEIGHT } from "../constants";
// components
import { ChartDraggable } from "../helpers";
import { useGanttPlanning } from "../planning/planning-context";
import { useGanttResizable } from "../helpers/blockResizables/use-gantt-resizable";

type Props = {
  blockId: string;
  showAllBlocks: boolean;
  blockToRender: (data: any) => React.ReactNode;
  enableBlockLeftResize: boolean;
  enableBlockRightResize: boolean;
  enableBlockMove: boolean;
  enableDependency: boolean;
  ganttContainerRef: RefObject<HTMLDivElement | null>;
  updateBlockDates?: (updates: IBlockUpdateDependencyData[]) => Promise<void>;
  /** When given, the bar offers "Remove dates" (a hover ×, or Delete / Backspace while pointing at it). */
  blockUpdateHandler?: (block: any, payload: IBlockUpdateData) => void;
};

export const GanttChartBlock = observer(function GanttChartBlock(props: Props) {
  const {
    blockId,
    showAllBlocks,
    blockToRender,
    enableBlockLeftResize,
    enableBlockRightResize,
    enableBlockMove,
    ganttContainerRef,
    enableDependency,
    updateBlockDates,
    blockUpdateHandler,
  } = props;
  // store hooks
  const { updateActiveBlockId, getBlockById, getIsCurrentDependencyDragging, currentView } = useTimeLineChartStore();
  // refs
  const resizableRef = useRef<HTMLDivElement>(null);

  const block = getBlockById(blockId);

  const isCurrentDependencyDragging = getIsCurrentDependencyDragging(blockId);

  const { isMoving, handleBlockDrag } = useGanttResizable(block, resizableRef, ganttContainerRef, updateBlockDates);

  const planning = useGanttPlanning();
  const [hovered, setHovered] = useState(false);
  const canLink = enableDependency && !!planning?.canEdit;
  const isCritical = !!planning?.showCritical && planning.critical.has(blockId);
  const isMilestone = !!planning?.milestones.has(blockId);
  const isLinkTarget = !!planning?.linking && hovered && planning.linking.from !== blockId;
  const canClear = !!blockUpdateHandler && (enableBlockLeftResize || enableBlockRightResize || enableBlockMove);

  // fork: a click on an empty row gives an item dates; this takes them away again
  const clearDates = () => {
    if (!block?.data || !blockUpdateHandler) return;
    const before = { start_date: block.start_date, target_date: block.target_date };
    // null clears the dates on the server; the shared type only describes setting them
    blockUpdateHandler(block.data, {
      start_date: null,
      target_date: null,
      meta: block.meta,
    } as unknown as IBlockUpdateData);
    setToast({
      type: "success",
      title: "Dates removed",
      message: "The item is back to having no dates.",
      actionItems: [
        {
          label: "Undo",
          onClick: () => {
            if (block.data) blockUpdateHandler(block.data, { ...before, meta: block.meta } as IBlockUpdateData);
          },
        },
      ],
    });
  };

  useEffect(() => {
    if (!hovered || !canClear) return;
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target?.closest("input, textarea, [contenteditable='true']")) return;
      if (e.key === "Delete" || e.key === "Backspace") {
        e.preventDefault();
        clearDates();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const isBlockVisibleOnChart = block?.start_date || block?.target_date;
  const isBlockComplete = block?.start_date && block?.target_date;

  // hide the block if it doesn't have start and target dates and showAllBlocks is false
  if (!block || (!showAllBlocks && !isBlockVisibleOnChart)) return null;

  if (!block.data) return null;

  return (
    <div
      className={cn("relative z-[5]", {
        "transition-all": !!isMoving && currentView === "week",
        "pointer-events-none": !isBlockVisibleOnChart,
      })}
      id={`gantt-block-${block.id}`}
      ref={resizableRef}
      style={{
        height: `${BLOCK_HEIGHT}px`,
        marginLeft: `${block.position?.marginLeft}px`,
        width: `${block.position?.width}px`,
      }}
    >
      {isBlockVisibleOnChart && (
        <RenderIfVisible
          root={ganttContainerRef}
          horizontalOffset={100}
          verticalOffset={200}
          classNames="flex h-full w-full items-center"
          placeholderChildren={<div className="h-8 w-full rounded-sm bg-layer-1" />}
          shouldRecordHeights={false}
          forceRender={isCurrentDependencyDragging}
        >
          <div
            className={cn("group/block relative h-full w-full", {
              "ring-accent-primary rounded-sm ring-2": isCritical,
              "rounded-sm ring-2 ring-accent-strong": isLinkTarget,
            })}
            onMouseEnter={() => {
              updateActiveBlockId(blockId);
              setHovered(true);
            }}
            onMouseLeave={() => {
              updateActiveBlockId(null);
              setHovered(false);
            }}
          >
            <ChartDraggable
              block={block}
              blockToRender={blockToRender}
              handleBlockDrag={handleBlockDrag}
              enableBlockLeftResize={enableBlockLeftResize}
              enableBlockRightResize={enableBlockRightResize}
              enableBlockMove={enableBlockMove && !!isBlockComplete}
              enableDependency={enableDependency}
              isMoving={isMoving}
              ganttContainerRef={ganttContainerRef}
            />
            {(canClear || canLink) && !isMoving && (
              <>
                {/* invisible bridges keep the hover alive while the pointer travels out to the controls */}
                <span aria-hidden className="absolute top-0 -right-10 h-full w-10" />
                <span aria-hidden className="absolute top-0 -left-10 h-full w-10" />
              </>
            )}
            {canLink && !isMoving && (
              <>
                <button
                  type="button"
                  aria-label="Drag to another bar: this item must finish first"
                  title="Drag onto another bar: that item waits for this one"
                  onMouseDown={(e) => planning?.startLink(blockId, "right", e)}
                  className={cn(
                    "absolute top-1/2 -right-3.5 z-10 size-3 -translate-y-1/2 cursor-crosshair rounded-full border border-strong bg-surface-1 hover:bg-accent-primary",
                    planning?.linking ? "block" : "hidden group-hover/block:block"
                  )}
                />
                <button
                  type="button"
                  aria-label="Drag to another bar: this item waits for that one"
                  title="Drag onto another bar: this item waits for that one"
                  onMouseDown={(e) => planning?.startLink(blockId, "left", e)}
                  className={cn(
                    "absolute top-1/2 -left-3.5 z-10 size-3 -translate-y-1/2 cursor-crosshair rounded-full border border-strong bg-surface-1 hover:bg-accent-primary",
                    planning?.linking ? "block" : "hidden group-hover/block:block"
                  )}
                />
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    void planning?.toggleMilestone(blockId, !isMilestone);
                  }}
                  onMouseDown={(e) => e.stopPropagation()}
                  aria-pressed={isMilestone}
                  aria-label={isMilestone ? "Remove milestone" : "Mark as milestone"}
                  title={isMilestone ? "Remove milestone" : "Mark as milestone"}
                  className="shadow-sm absolute top-1/2 -left-10 z-10 hidden size-6 -translate-y-1/2 place-items-center rounded-sm border border-subtle bg-surface-1 text-tertiary group-hover/block:grid hover:text-primary"
                >
                  <span className={cn("size-2.5 rotate-45 border border-current", isMilestone && "bg-current")} />
                </button>
              </>
            )}
            {canClear && !isMoving && (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  clearDates();
                }}
                onMouseDown={(e) => e.stopPropagation()}
                className="shadow-sm absolute top-1/2 -right-10 z-10 hidden size-6 -translate-y-1/2 place-items-center rounded-sm border border-subtle bg-surface-1 text-tertiary group-hover/block:grid hover:text-danger-primary"
                aria-label="Remove dates"
                title="Remove dates (Delete)"
              >
                <CloseOutline className="size-3.5" />
              </button>
            )}
          </div>
        </RenderIfVisible>
      )}
    </div>
  );
});
