/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { TBacklogItem, TBacklogSummary, TSprint } from "@/services/agile.service";

export const BACKLOG_ID = "backlog";
export const PAGE_SIZE = 200;
export const DRAG_TYPE = "agile-row";

export type TBoard = {
  summary: TBacklogSummary;
  /** Rows per section, in rank order. Section id is a sprint id or "backlog". */
  items: Record<string, TBacklogItem[]>;
  /** Server side row counts per section (the row list is capped). */
  totals: Record<string, number>;
};

export type TDropEdge = "before" | "after";

/** Move rows to a section and position, the same way the server ranks them. */
export function applyMove(
  board: TBoard,
  ids: string[],
  to: string,
  anchorId?: string,
  edge: TDropEdge = "before"
): TBoard {
  const byId = new Map<string, TBacklogItem>();
  Object.values(board.items).forEach((rows) => rows.forEach((row) => byId.set(row.id, row)));
  const moving = ids.map((id) => byId.get(id)).filter((row): row is TBacklogItem => !!row);
  if (moving.length === 0) return board;
  const movingIds = new Set(moving.map((row) => row.id));
  const items: Record<string, TBacklogItem[]> = {};
  const totals = { ...board.totals };
  for (const [section, rows] of Object.entries(board.items)) {
    const kept = rows.filter((row) => !movingIds.has(row.id));
    if (kept.length !== rows.length)
      totals[section] = Math.max((totals[section] ?? rows.length) - (rows.length - kept.length), 0);
    items[section] = kept;
  }
  const target = items[to] ?? [];
  let index = target.length;
  if (anchorId) {
    const at = target.findIndex((row) => row.id === anchorId);
    if (at >= 0) index = edge === "before" ? at : at + 1;
  }
  items[to] = [...target.slice(0, index), ...moving, ...target.slice(index)];
  totals[to] = (totals[to] ?? target.length) + moving.length;
  return { ...board, items, totals };
}

export function pointsOf(rows: TBacklogItem[] | undefined): number {
  if (!rows) return 0;
  let total = 0;
  for (const row of rows) {
    const value = parseFloat(row.estimate_point ?? "");
    if (!Number.isNaN(value)) total += value;
  }
  return total;
}

export function groupCounts(rows: TBacklogItem[]) {
  let todo = 0;
  let progress = 0;
  let done = 0;
  for (const row of rows) {
    const group = row.state.group;
    if (group === "completed" || group === "cancelled") done += 1;
    else if (group === "started") progress += 1;
    else todo += 1;
  }
  return { todo, progress, done };
}

export function formatPoints(value: number): string {
  return Number.isInteger(value) ? String(value) : value.toFixed(1);
}

const pad = (n: number) => String(n).padStart(2, "0");

/** ISO string to the value format of a datetime-local input. */
export function toLocalInput(iso: string | null | undefined): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function fromLocalInput(value: string): string | null {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date.toISOString();
}

export function addDays(value: string, days: number): string {
  const date = new Date(value);
  date.setDate(date.getDate() + days);
  return toLocalInput(date.toISOString());
}

const fmt = (iso: string | null) =>
  iso
    ? new Date(iso).toLocaleDateString(undefined, {
        day: "numeric",
        month: "short",
      })
    : null;

export function sprintDateRange(sprint: TSprint): string {
  const from = fmt(sprint.start_date);
  const to = fmt(sprint.end_date);
  if (from && to) return `${from} – ${to}`;
  return from ?? to ?? "";
}

export function errorText(error: unknown, fallback: string): string {
  if (error && typeof error === "object") {
    const record = error as Record<string, unknown>;
    for (const value of Object.values(record)) {
      if (typeof value === "string") return value;
      if (Array.isArray(value) && typeof value[0] === "string") return value[0];
    }
  }
  return fallback;
}

/** "5 hours", "4 hours, 30 minutes", "1 week, 1 day": the long form Jira shows under a backlog row. */
export function formatLongMinutes(minutes: number): string {
  if (!minutes || minutes <= 0) return "None";
  const units: [string, number][] = [
    ["week", 2400],
    ["day", 480],
    ["hour", 60],
    ["minute", 1],
  ];
  let rest = Math.round(minutes);
  const parts: string[] = [];
  for (const [unit, size] of units) {
    if (rest >= size) {
      const n = Math.floor(rest / size);
      parts.push(`${n} ${unit}${n === 1 ? "" : "s"}`);
      rest %= size;
    }
  }
  return parts.join(", ");
}

/** Time progress: logged / (logged + remaining) as a whole percent, null when the item has no estimate. */
export function timeProgress(time: TBacklogItem["time"]): number | null {
  if (time.original_minutes === null && time.remaining_minutes === null) return null;
  const remaining = time.remaining_minutes ?? 0;
  const total = time.spent_minutes + remaining;
  if (total <= 0) return null;
  return Math.round((100 * time.spent_minutes) / total);
}

/** Original estimate totals by status category for rows that aren't summarised by the server (the Backlog). */
export function timeByCategory(rows: TBacklogItem[]) {
  const totals = { todo: 0, in_progress: 0, done: 0 };
  for (const row of rows) {
    const group = row.state.group;
    const key = group === "completed" || group === "cancelled" ? "done" : group === "started" ? "in_progress" : "todo";
    totals[key] += row.time.original_minutes ?? 0;
  }
  return totals;
}
