/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { TSprint } from "@/services/agile.service";
import type { TBoardColumn, TBoardItem, TEstimation, TSwimlane, TTransitions } from "@/services/board.service";
import { formatMinutes } from "@/services/time-tracking.service";
import { formatPoints } from "../utils";

export const CARD_DRAG = "board-card";
export const DAY = 86_400_000;
// live updates refresh the board on every change; this poll is only a safety net
export const REFRESH_MS = 120_000;
export const ALL_ACTIVE = "all-active";
export const UNASSIGNED = "none";

export type TFilters = {
  assignees: Set<string>;
  type: string;
  epic: string;
  version: string;
  component: string;
  label: string;
  /** Saved JQL filter id: narrows the board to the items it matches. */
  saved: string;
  mine: boolean;
  recent: boolean;
  search: string;
};

export const emptyFilters = (): TFilters => ({
  assignees: new Set(),
  type: "",
  epic: "",
  version: "",
  component: "",
  label: "",
  saved: "",
  mine: false,
  recent: false,
  search: "",
});

export const isFiltering = (f: TFilters) =>
  f.assignees.size > 0 ||
  !!f.type ||
  !!f.epic ||
  !!f.version ||
  !!f.component ||
  !!f.label ||
  !!f.saved ||
  f.mine ||
  f.recent ||
  !!f.search.trim();

export const keyOf = (item: TBoardItem) => `${item.project_identifier}-${item.sequence_id}`;

export const isDone = (item: TBoardItem) => item.state.group === "completed" || item.state.group === "cancelled";

export function applyFilters(
  items: TBoardItem[],
  filters: TFilters,
  meId: string | undefined,
  now: number,
  links?: {
    versions: Record<string, { fix: string[] }>;
    components: Record<string, string[]>;
    labels?: Record<string, string[]>;
    saved_filter_items?: string[];
  }
): TBoardItem[] {
  if (!isFiltering(filters)) return items;
  const query = filters.search.trim().toLowerCase();
  return items.filter((item) => {
    if (filters.assignees.size > 0) {
      const hit =
        item.assignee_ids.length === 0
          ? filters.assignees.has(UNASSIGNED)
          : item.assignee_ids.some((id) => filters.assignees.has(id));
      if (!hit) return false;
    }
    if (filters.mine && (!meId || !item.assignee_ids.includes(meId))) return false;
    if (filters.type && item.type_id !== filters.type) return false;
    if (filters.epic && item.epic?.id !== filters.epic) return false;
    if (filters.version && !links?.versions[item.id]?.fix.includes(filters.version)) return false;
    if (filters.component && !links?.components[item.id]?.includes(filters.component)) return false;
    if (filters.label && !links?.labels?.[item.id]?.includes(filters.label)) return false;
    if (filters.saved && !links?.saved_filter_items?.includes(item.id)) return false;
    if (filters.recent && now - new Date(item.updated_at).getTime() > DAY) return false;
    if (query) {
      const key = keyOf(item).toLowerCase();
      if (!key.includes(query) && !item.name.toLowerCase().includes(query)) return false;
    }
    return true;
  });
}

/** Map every board state id to the column that shows it. */
export function columnByState(columns: TBoardColumn[]): Map<string, string> {
  const map = new Map<string, string>();
  for (const col of columns) for (const id of col.state_ids) map.set(id, col.id);
  return map;
}

export function allowedTransition(
  transitions: TTransitions | null | undefined,
  from: string | null,
  to: string
): boolean {
  if (!transitions?.enabled || !from || from === to) return true;
  return (transitions.transitions[from] ?? []).includes(to);
}

/** The state a card gets when dropped on a column: its own if the column has it, else the first allowed one. */
export function targetState(
  column: TBoardColumn,
  item: TBoardItem,
  transitions: TTransitions | null | undefined
): string | null {
  if (item.state.id && column.state_ids.includes(item.state.id)) return item.state.id;
  return column.state_ids.find((id) => allowedTransition(transitions, item.state.id, id)) ?? null;
}

export function estimateOf(rows: TBoardItem[], estimation: TEstimation): number {
  if (estimation === "count") return rows.length;
  let total = 0;
  for (const row of rows) {
    const value = estimation === "time" ? row.time_minutes : parseFloat(row.estimate_point ?? "");
    if (typeof value === "number" && !Number.isNaN(value)) total += value;
  }
  return total;
}

export function formatEstimate(value: number, estimation: TEstimation): string {
  if (estimation === "time") return formatMinutes(value);
  if (estimation === "count") return `${value}`;
  return `${formatPoints(value)} pt`;
}

export function itemEstimate(item: TBoardItem, estimation: TEstimation): string | null {
  if (estimation === "time") return item.time_minutes ? formatMinutes(item.time_minutes) : null;
  if (estimation === "count") return null;
  return item.estimate_point ?? null;
}

export type TWip = "over" | "under" | "ok";

export function wipStatus(count: number, column: TBoardColumn): TWip {
  if (column.max !== null && count > column.max) return "over";
  if (column.min !== null && count < column.min) return "under";
  return "ok";
}

export type TLane = {
  id: string;
  kind: TSwimlane;
  label: string;
  /** Key of the parent or epic work item, shown before the label. */
  key?: string | null;
  color?: string | null;
  typeId?: string | null;
  userId?: string | null;
  items: TBoardItem[];
};

export const OTHER_LANE = "__other";

/** Group rows into swimlanes. The catch-all lane (unassigned, no epic, no parent) always goes last. */
export function buildLanes(
  items: TBoardItem[],
  swimlane: TSwimlane,
  columnIds: Set<string>,
  colOf: Map<string, string>
): TLane[] {
  const visible = items.filter((i) => i.state.id && columnIds.has(colOf.get(i.state.id) ?? ""));
  if (swimlane === "none") return [{ id: "all", kind: "none", label: "", items: visible }];
  const lanes = new Map<string, TLane>();
  const other: TLane = {
    id: OTHER_LANE,
    kind: swimlane,
    label: swimlane === "assignee" ? "Unassigned" : swimlane === "epic" ? "No epic" : "Other work items",
    items: [],
  };
  const parentIds = new Set(visible.map((i) => i.parent_id).filter(Boolean) as string[]);
  const put = (id: string, make: () => Omit<TLane, "items" | "id" | "kind">, item: TBoardItem) => {
    let lane = lanes.get(id);
    if (!lane) {
      lane = { id, kind: swimlane, items: [], ...make() };
      lanes.set(id, lane);
    }
    lane.items.push(item);
  };
  for (const item of visible) {
    if (swimlane === "assignee") {
      const id = item.assignee_ids[0];
      if (!id) other.items.push(item);
      else put(id, () => ({ label: "", userId: id }), item);
    } else if (swimlane === "epic") {
      if (!item.epic) other.items.push(item);
      else
        put(
          item.epic.id,
          () => ({
            label: item.epic?.name ?? "",
            key: item.epic?.key,
            color: item.epic?.color,
          }),
          item
        );
    } else if (item.parent) {
      put(
        item.parent.id,
        () => ({
          label: item.parent?.name ?? "",
          key: item.parent?.key,
          typeId: item.parent?.type_id,
        }),
        item
      );
    } else if (parentIds.has(item.id)) {
      // a story that has sub-tasks on the board heads its own lane
      put(item.id, () => ({ label: item.name, key: keyOf(item), typeId: item.type_id }), item);
    } else other.items.push(item);
  }
  const result = [...lanes.values()];
  if (swimlane === "assignee") result.sort((a, b) => b.items.length - a.items.length);
  else result.sort((a, b) => (a.key ?? "").localeCompare(b.key ?? "", undefined, { numeric: true }));
  if (other.items.length > 0) result.push(other);
  return result;
}

/** Cards of a lane that sit in a column, in rank order. */
export function cellItems(lane: TLane, columnId: string, colOf: Map<string, string>): TBoardItem[] {
  return (
    lane.items
      .filter((i) => i.state.id && colOf.get(i.state.id) === columnId)
      // oxlint-disable-next-line unicorn/no-array-sort -- sorts a local copy (tsconfig lib predates ES2023 Array#toSorted)
      .sort((a, b) => a.sort_order - b.sort_order || a.sequence_id - b.sequence_id)
  );
}

export function daysLeft(sprint: TSprint, now: number): { text: string; late: boolean } | null {
  if (!sprint.end_date) return null;
  const end = new Date(sprint.end_date).getTime();
  const days = Math.ceil((end - now) / DAY);
  if (days > 1) return { text: `${days} days remaining`, late: false };
  if (days === 1) return { text: "1 day remaining", late: false };
  if (end >= now) return { text: "Ends today", late: false };
  const over = Math.max(Math.floor((now - end) / DAY), 1);
  return { text: `${over} day${over === 1 ? "" : "s"} overdue`, late: true };
}
