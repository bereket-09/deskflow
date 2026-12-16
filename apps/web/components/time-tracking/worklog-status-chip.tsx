/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

// fork: timesheet approvals
import { cn } from "@plane/utils";
import type { TWorkLog } from "@/services/time-tracking.service";
import { WORKLOG_STATUS } from "@/services/time-tracking.service";

/** Pending / Approved / Rejected chip; a rejection shows its note on hover. */
export function WorklogStatusChip({ log }: { log: Pick<TWorkLog, "status" | "rejection_note"> }) {
  const status = WORKLOG_STATUS[log.status] ?? WORKLOG_STATUS.pending;
  return (
    <span
      title={log.status === "rejected" && log.rejection_note ? `Rejected: ${log.rejection_note}` : undefined}
      className={cn("rounded px-1.5 py-px text-10 font-medium whitespace-nowrap", status.className)}
    >
      {status.label}
    </span>
  );
}
