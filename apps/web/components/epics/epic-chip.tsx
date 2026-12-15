/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { cn } from "@plane/utils";

/** Jira's coloured epic lozenge. */
export function EpicChip({ name, color, className }: { name: string; color: string; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex max-w-48 items-center truncate rounded-sm px-1.5 py-0.5 text-11 font-medium uppercase",
        className
      )}
      style={{ backgroundColor: `${color}26`, color }}
      title={name}
    >
      <span className="truncate">{name}</span>
    </span>
  );
}

/** Done / in progress / to do as one segmented bar, as on Jira epics. */
export function ProgressBar({
  done,
  inProgress,
  total,
  className,
}: {
  done: number;
  inProgress: number;
  total: number;
  className?: string;
}) {
  const pct = (n: number) => (total ? `${(n / total) * 100}%` : "0%");
  return (
    <div
      className={cn("flex h-1.5 w-full overflow-hidden rounded-full bg-layer-3", className)}
      role="img"
      aria-label={`${done} of ${total} done, ${inProgress} in progress`}
    >
      <div className="h-full bg-success-primary" style={{ width: pct(done) }} />
      <div className="h-full bg-accent-primary" style={{ width: pct(inProgress) }} />
    </div>
  );
}
