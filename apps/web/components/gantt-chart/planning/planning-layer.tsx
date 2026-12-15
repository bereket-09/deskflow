/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useRef, useState } from "react";
import { observer } from "mobx-react";
import type { IGanttBlock } from "@plane/types";
import { cn } from "@plane/utils";
import { useTimeLineChartStore } from "@/hooks/use-timeline-chart";
import { BLOCK_HEIGHT } from "../constants";
import { getItemPositionWidth } from "../views";
import { arrowPath, isConflict } from "./planning-geometry";
import { DependencyCard } from "./dependency-card";
import { useGanttPlanning } from "./planning-context";
import type { TRelation } from "./planning.service";

type Props = { blockIds: string[]; showAllBlocks: boolean; width: number };

const BAR_TOP = 6;
const BAR_HEIGHT = 32;

/** Sits behind the bars: shaded weekends (month and quarter views) and the line for today. */
export const GanttBackdrop = observer(function GanttBackdrop({ width }: { width: number }) {
  const { currentViewData, currentView } = useTimeLineChartStore();
  if (!currentViewData) return null;
  const { startDate, dayWidth } = currentViewData.data;
  const first = new Date(startDate);
  first.setHours(0, 0, 0, 0);
  const saturdayOffset = (6 - first.getDay() + 7) % 7;
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const todayDays = Math.round((today.getTime() - first.getTime()) / 86_400_000);
  return (
    <div aria-hidden className="pointer-events-none absolute top-0 bottom-0 left-0 z-0" style={{ width }}>
      {currentView !== "week" && (
        <div
          className="absolute inset-0 text-primary"
          style={{
            backgroundImage: `linear-gradient(to right, color-mix(in srgb, currentColor 5%, transparent) ${2 * dayWidth}px, transparent ${2 * dayWidth}px)`,
            backgroundSize: `${7 * dayWidth}px 100%`,
            backgroundPosition: `${(saturdayOffset - 7) * dayWidth}px 0`,
            backgroundRepeat: "repeat-x",
          }}
        />
      )}
      {todayDays >= 0 && (
        <div
          className="absolute inset-y-0 w-px bg-accent-primary"
          style={{ left: todayDays * dayWidth + dayWidth / 2 }}
          title="Today"
        />
      )}
    </div>
  );
});

/** Baseline ghost bars (thin, under each bar) with the days a finish has slipped. */
export const BaselineGhosts = observer(function BaselineGhosts({ blockIds, showAllBlocks, width }: Props) {
  const planning = useGanttPlanning();
  const { currentViewData, getBlockById } = useTimeLineChartStore();
  if (!planning?.baseline || !currentViewData) return null;
  return (
    <div aria-hidden className="pointer-events-none absolute top-0 left-0 z-[4]" style={{ width }}>
      {blockIds.map((id, index) => {
        const block = getBlockById(id);
        const item = planning.baselineItems.get(id);
        if (!block || !item || (!showAllBlocks && !(block.start_date && block.target_date))) return null;
        const pos = getItemPositionWidth(currentViewData, {
          start_date: item.baseline_start_date ?? item.baseline_target_date ?? undefined,
          target_date: item.baseline_target_date ?? item.baseline_start_date ?? undefined,
        } as IGanttBlock);
        if (!pos) return null;
        const slip = item.finish_slip_days;
        const end = Math.max(
          pos.marginLeft + pos.width,
          (block.position?.marginLeft ?? 0) + (block.position?.width ?? 0)
        );
        return (
          <div key={id}>
            <div
              className={cn("absolute h-1 rounded-full", slip && slip > 0 ? "bg-warning-primary/60" : "bg-tertiary/50")}
              style={{ left: pos.marginLeft, width: pos.width, top: index * BLOCK_HEIGHT + BAR_TOP + BAR_HEIGHT + 1 }}
              title={`Baseline: ${item.baseline_start_date ?? "?"} to ${item.baseline_target_date ?? "?"}`}
            />
            {!!slip && (
              <span
                className={cn(
                  "absolute text-11 leading-none font-medium whitespace-nowrap",
                  slip > 0 ? "text-warning-primary" : "text-success-primary"
                )}
                style={{ left: end + 8, top: index * BLOCK_HEIGHT + BLOCK_HEIGHT / 2 - 6 }}
              >
                {slip > 0 ? `+${slip}d late` : `${-slip}d early`}
              </span>
            )}
          </div>
        );
      })}
    </div>
  );
});

/** Finish-to-start arrows between bars, the rubber band while linking, and the arrow popover. */
export const DependencyArrows = observer(function DependencyArrows({ blockIds, showAllBlocks, width }: Props) {
  const planning = useGanttPlanning();
  const { getBlockById } = useTimeLineChartStore();
  const layerRef = useRef<HTMLDivElement>(null);
  const [selected, setSelected] = useState<{ relation: TRelation; x: number; y: number } | null>(null);

  if (!planning) return null;
  const rows = new Map<string, number>();
  blockIds.forEach((id, index) => {
    const b = getBlockById(id);
    if (b && (showAllBlocks || (b.start_date && b.target_date))) rows.set(id, index);
  });
  const edge = (id: string, side: "left" | "right") => {
    const b = getBlockById(id);
    const row = rows.get(id);
    if (!b?.position || row === undefined || !b.start_date || !b.target_date) return null;
    return {
      x: b.position.marginLeft + (side === "right" ? b.position.width : 0),
      y: row * BLOCK_HEIGHT + BLOCK_HEIGHT / 2,
    };
  };

  const layerRect = layerRef.current?.getBoundingClientRect();
  const linkFrom = planning.linking ? edge(planning.linking.from, planning.linking.side) : null;
  const height = blockIds.length * BLOCK_HEIGHT;

  return (
    <div ref={layerRef} className="pointer-events-none absolute top-0 left-0 z-[7]" style={{ width, height }}>
      <svg width={width} height={height} className="absolute inset-0 overflow-visible">
        <defs>
          {[
            ["normal", "text-tertiary"],
            ["critical", "text-accent-primary"],
            ["conflict", "text-warning-primary"],
          ].map(([name, cls]) => (
            <marker
              key={name}
              id={`gantt-arrow-${name}`}
              markerWidth="8"
              markerHeight="8"
              refX="7"
              refY="4"
              orient="auto"
              className={cls}
            >
              <path d="M0,0 L8,4 L0,8 z" fill="currentColor" />
            </marker>
          ))}
        </defs>
        {planning.relations.map((rel) => {
          const from = edge(rel.predecessor, "right");
          const to = edge(rel.successor, "left");
          if (!from || !to) return null;
          const pred = getBlockById(rel.predecessor);
          const succ = getBlockById(rel.successor);
          const conflict = isConflict(pred?.target_date, succ?.start_date, rel.lag_days);
          const critical =
            planning.showCritical && planning.critical.has(rel.predecessor) && planning.critical.has(rel.successor);
          const kind = conflict ? "conflict" : critical ? "critical" : "normal";
          const d = arrowPath(from.x, from.y, to.x, to.y, BLOCK_HEIGHT);
          return (
            <g
              key={rel.id}
              className={
                kind === "conflict"
                  ? "text-warning-primary"
                  : kind === "critical"
                    ? "text-accent-primary"
                    : "text-tertiary"
              }
            >
              <path
                d={d}
                fill="none"
                stroke="currentColor"
                strokeWidth={critical ? 2 : 1.25}
                strokeDasharray={conflict ? "4 3" : undefined}
                markerEnd={`url(#gantt-arrow-${kind})`}
              />
              <path
                d={d}
                fill="none"
                stroke="transparent"
                strokeWidth={12}
                className="pointer-events-stroke cursor-pointer"
                style={{ pointerEvents: "stroke" }}
                onClick={(e) => {
                  e.stopPropagation();
                  const rect = layerRef.current?.getBoundingClientRect();
                  setSelected({ relation: rel, x: e.clientX - (rect?.left ?? 0), y: e.clientY - (rect?.top ?? 0) });
                }}
              >
                <title>
                  {conflict
                    ? "Starts before its predecessor finishes. Click to edit or remove."
                    : "Click to edit or remove"}
                </title>
              </path>
            </g>
          );
        })}
        {linkFrom && layerRect && planning.linking && (
          <path
            d={`M${linkFrom.x},${linkFrom.y} L${planning.linking.x - layerRect.left},${planning.linking.y - layerRect.top}`}
            stroke="currentColor"
            className="text-accent-primary"
            strokeWidth={2}
            strokeDasharray="5 4"
            fill="none"
          />
        )}
      </svg>
      {selected && (
        <DependencyCard relation={selected.relation} x={selected.x} y={selected.y} onClose={() => setSelected(null)} />
      )}
    </div>
  );
});
