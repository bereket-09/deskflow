/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { Avatar } from "@makeplane/propel/components/avatar";
import { cn, getFileURL } from "@plane/utils";
import { StatusLozenge } from "@/components/common/status-lozenge";
import type { TInitiativeStatus, TPerson, TProgress, TProjectHealth } from "@/services/initiatives.service";

export const STATUS_LABEL: Record<TInitiativeStatus, string> = {
  planned: "Planned",
  active: "Active",
  done: "Done",
  cancelled: "Cancelled",
};

// Initiative status -> the status-category colours used everywhere else (grey / blue / green).
const STATUS_GROUP: Record<TInitiativeStatus, string> = {
  planned: "unstarted",
  active: "started",
  done: "completed",
  cancelled: "cancelled",
};

export function InitiativeStatus({ status }: { status: TInitiativeStatus }) {
  return <StatusLozenge name={STATUS_LABEL[status]} group={STATUS_GROUP[status]} />;
}

export const HEALTH_LABEL: Record<TProjectHealth, string> = {
  on_track: "On track",
  at_risk: "At risk",
  off_track: "Off track",
};

const HEALTH_DOT: Record<TProjectHealth, string> = {
  on_track: "bg-[#36B37E]",
  at_risk: "bg-[#FF991F]",
  off_track: "bg-[#DE350B]",
};

/** Small quiet chip: coloured dot plus label. */
export function HealthChip({ health, className }: { health: TProjectHealth; className?: string }) {
  return (
    <span className={cn("inline-flex shrink-0 items-center gap-1.5 text-12 text-secondary", className)}>
      <span className={cn("size-2 rounded-full", HEALTH_DOT[health])} />
      {HEALTH_LABEL[health]}
    </span>
  );
}

export function PersonAvatar({ person }: { person: TPerson | null }) {
  if (!person) return <span className="text-12 text-tertiary">—</span>;
  return (
    <span className="flex min-w-0 items-center gap-1.5" title={person.display_name}>
      <Avatar
        size="sm"
        alt={person.display_name}
        fallback={person.display_name?.[0]?.toUpperCase()}
        src={getFileURL(person.avatar_url ?? "")}
      />
      <span className="truncate text-12 text-secondary">{person.display_name}</span>
    </span>
  );
}

/** Grey = not started, blue = in progress, green = done. */
export function ProgressBar({ progress, className }: { progress: TProgress; className?: string }) {
  const { total, by_group: g } = progress;
  const pct = (n: number) => (total ? `${(n / total) * 100}%` : "0%");
  return (
    <div className={cn("flex items-center gap-2", className)} title={`${progress.done} of ${total} done`}>
      <div className="flex h-1.5 min-w-0 flex-1 overflow-hidden rounded-full bg-[#DFE1E6]">
        <div className="bg-[#36B37E]" style={{ width: pct(g.completed + g.cancelled) }} />
        <div className="bg-[#4C9AFF]" style={{ width: pct(g.started) }} />
      </div>
      <span className="w-9 shrink-0 text-right text-12 text-tertiary tabular-nums">{progress.progress}%</span>
    </div>
  );
}

export const fmtDate = (d: string | null) =>
  d ? new Date(d).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }) : "—";
