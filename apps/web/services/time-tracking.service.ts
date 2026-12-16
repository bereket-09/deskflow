/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export interface TTimeUser {
  id: string;
  display_name: string;
  first_name: string;
  last_name: string;
  avatar_url: string | null;
}

export interface TTimeSummary {
  original_minutes: number | null;
  remaining_minutes: number | null;
  spent_minutes: number;
  billable_minutes: number;
  log_count: number;
}

// fork: timesheet approvals
export type TWorkLogStatus = "pending" | "approved" | "rejected";
export type TWorkLogReviewAction = "approve" | "reject" | "reset";

export interface TWorkLog {
  id: string;
  issue: string;
  project: string;
  user: TTimeUser;
  started_at: string;
  minutes: number;
  duration: string;
  description: string;
  billable: boolean;
  status: TWorkLogStatus;
  approved_by: string | null;
  approved_at: string | null;
  rejection_note: string;
  created_at: string;
  updated_at: string;
}

export interface TTimesheetEntry extends TWorkLog {
  issue_key: string;
  issue_name: string;
  project_name: string;
}

export type TTimesheetGroupBy = "user" | "project" | "issue" | "customer" | "day";

export interface TTimesheet {
  from: string;
  to: string;
  total_minutes: number;
  billable_minutes: number;
  group_by: TTimesheetGroupBy;
  groups: { key: string | null; label: string; minutes: number; billable_minutes: number }[];
  entries: TTimesheetEntry[];
  truncated: boolean;
  /** fork: projects where the viewer may approve other people's time */
  approver_projects: string[];
}

export type TLogTimePayload = {
  time_spent: string;
  started_at?: string;
  description?: string;
  billable?: boolean;
  remaining?: string;
};

const unwrap = <T>(p: Promise<{ data: T }>): Promise<T> =>
  p
    .then((res) => res.data)
    .catch((err) => {
      throw err?.response?.data ?? err;
    });

export class TimeTrackingService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private issueBase(slug: string, projectId: string, issueId: string) {
    return `/api/time/workspaces/${slug}/projects/${projectId}/issues/${issueId}`;
  }

  workLogs(slug: string, projectId: string, issueId: string) {
    return unwrap<{ results: TWorkLog[]; summary: TTimeSummary }>(
      this.get(`${this.issueBase(slug, projectId, issueId)}/worklogs/`)
    );
  }

  logTime(slug: string, projectId: string, issueId: string, data: TLogTimePayload) {
    return unwrap<{ log: TWorkLog; summary: TTimeSummary }>(
      this.post(`${this.issueBase(slug, projectId, issueId)}/worklogs/`, data)
    );
  }

  updateLog(slug: string, projectId: string, issueId: string, logId: string, data: Partial<TLogTimePayload>) {
    return unwrap<{ log: TWorkLog; summary: TTimeSummary }>(
      this.patch(`${this.issueBase(slug, projectId, issueId)}/worklogs/${logId}/`, data)
    );
  }

  deleteLog(slug: string, projectId: string, issueId: string, logId: string) {
    return unwrap<{ summary: TTimeSummary }>(
      this.delete(`${this.issueBase(slug, projectId, issueId)}/worklogs/${logId}/`)
    );
  }

  setEstimates(slug: string, projectId: string, issueId: string, data: { original?: string; remaining?: string }) {
    return unwrap<TTimeSummary>(this.patch(`${this.issueBase(slug, projectId, issueId)}/time/`, data));
  }

  timesheet(slug: string, params: Record<string, string | string[] | undefined>) {
    return unwrap<TTimesheet>(this.get(`/api/time/workspaces/${slug}/timesheet/`, { params }));
  }

  // fork: approve, reject (note required) or reopen entries
  reviewLogs(slug: string, data: { action: TWorkLogReviewAction; ids: string[]; note?: string }) {
    return unwrap<{ updated: number; ids: string[] }>(
      this.post(`/api/time/workspaces/${slug}/timesheet/review/`, data)
    );
  }

  timesheetCsvUrl(slug: string, params: Record<string, string>) {
    const query = new URLSearchParams({ ...params, export: "csv" });
    return `${API_BASE_URL}/api/time/workspaces/${slug}/timesheet/?${query.toString()}`;
  }
}

export const timeTrackingService = new TimeTrackingService();

/** Minutes as Jira writes them: 1w 2d 3h 30m (1d = 8h, 1w = 5d). */
export function formatMinutes(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined) return "—";
  if (minutes === 0) return "0m";
  const units: [string, number][] = [
    ["w", 2400],
    ["d", 480],
    ["h", 60],
    ["m", 1],
  ];
  let rest = Math.round(minutes);
  const parts: string[] = [];
  for (const [unit, size] of units) {
    if (rest >= size) {
      parts.push(`${Math.floor(rest / size)}${unit}`);
      rest %= size;
    }
  }
  return parts.join(" ");
}

/** Quick client-side check matching the server's parser, for instant feedback while typing. */
export function isValidDuration(text: string): boolean {
  const value = text.trim().toLowerCase();
  if (!value) return false;
  if (/^\d+$/.test(value)) return Number(value) > 0;
  return /^(\s*\d+(?:[.,]\d+)?\s*[wdhm]\s*)+$/.test(value);
}

// fork: label and colours for an entry's approval status
export const WORKLOG_STATUS: Record<TWorkLogStatus, { label: string; className: string }> = {
  pending: { label: "Pending", className: "bg-layer-2 text-tertiary" },
  approved: { label: "Approved", className: "bg-success-subtle text-success-primary" },
  rejected: { label: "Rejected", className: "bg-danger-subtle text-danger-primary" },
};
