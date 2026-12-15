/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TReportMetric = "points" | "count" | "time";
export type TSprintStatus = "planned" | "active" | "closed";

export interface TSprintOption {
  id: string;
  name: string;
  status: TSprintStatus;
  goal: string;
  start_date: string | null;
  end_date: string | null;
  started_at: string | null;
  completed_at: string | null;
}

export interface TBurndownPoint {
  date: string;
  ideal: number;
  non_working?: boolean;
  remaining: number | null;
  completed_today: number;
  added_today: number;
  removed_today: number;
}

export interface TScopeChange {
  date: string;
  timestamp: string;
  type: "added" | "removed";
  issue_id: string;
  issue_key: string;
  issue_name: string;
  value: number;
}

export interface TBurndownReport {
  sprint: TSprintOption;
  metric: TReportMetric;
  unit: "points" | "count" | "minutes";
  has_dates: boolean;
  initial_value: number;
  completed_value: number;
  remaining_value: number;
  series: TBurndownPoint[];
  scope_changes: TScopeChange[];
}

export interface TVelocitySprint extends TSprintOption {
  committed_points: number;
  completed_points: number;
  committed_count: number;
  completed_count: number;
}

export interface TVelocityReport {
  limit: number;
  average_completed_points: number;
  average_completed_count: number;
  sprints: TVelocitySprint[];
}

export interface TSprintReportItem {
  id: string;
  key: string;
  sequence_id: number;
  title: string;
  points: number;
  priority: string;
  state: {
    id: string | null;
    name: string | null;
    group: string | null;
    color: string | null;
  };
  original_minutes: number | null;
  spent_minutes: number;
  added_after_start: boolean;
  completed_at: string | null;
  removed_at?: string;
  added_at?: string;
  outcome?: "completed" | "not_completed" | "removed";
}

export interface TSprintReport {
  sprint: TSprintOption;
  summary: {
    committed_count: number;
    committed_points: number;
    completed_count: number;
    completed_points: number;
    not_completed_count: number;
    not_completed_points: number;
    removed_count: number;
    removed_points: number;
    added_count: number;
    added_points: number;
    completion_rate: number;
  };
  completed: TSprintReportItem[];
  not_completed: TSprintReportItem[];
  removed: TSprintReportItem[];
  added_after_start: TSprintReportItem[];
}

export interface TCreatedVsResolvedPoint {
  date: string;
  created: number;
  resolved: number;
  cumulative_created: number;
  cumulative_resolved: number;
}

export interface TCreatedVsResolvedReport {
  days: number;
  start_date: string;
  end_date: string;
  total_created: number;
  total_resolved: number;
  series: TCreatedVsResolvedPoint[];
}

export type TStateGroupKey = "backlog" | "unstarted" | "started" | "completed" | "cancelled";

export interface TCumulativeFlowPoint {
  date: string;
  backlog: number;
  unstarted: number;
  started: number;
  completed: number;
  cancelled: number;
}

export interface TControlChartPoint {
  issue_id: string;
  issue_key: string;
  issue_name: string;
  resolved_at: string;
  days: number;
}

export interface TControlChartReport {
  days: number;
  count: number;
  average_days: number;
  median_days: number;
  p85_days: number;
  points: TControlChartPoint[];
}

export interface TCumulativeFlowReport {
  days: number;
  start_date: string;
  end_date: string;
  groups: TStateGroupKey[];
  series: TCumulativeFlowPoint[];
}

export interface TTimeInStatusState {
  id: string;
  name: string;
  group: TStateGroupKey;
  color: string;
  items: number;
  total_seconds: number;
  average_seconds: number;
  median_seconds: number;
}

export interface TTimeInStatusItem {
  issue_id: string;
  issue_key: string;
  issue_name: string;
  type_id: string | null;
  current_state: string | null;
  statuses: Record<string, number>;
}

export interface TTimeInStatusReport {
  count: number;
  statuses: TTimeInStatusState[];
  types: { id: string; name: string }[];
  items: TTimeInStatusItem[];
}

const unwrap = <T>(p: Promise<{ data: T }>): Promise<T> =>
  p
    .then((res) => res.data)
    .catch((err) => {
      throw err?.response?.data ?? err;
    });

export class ReportsService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private base(slug: string, projectId: string) {
    return `/api/reports/workspaces/${slug}/projects/${projectId}`;
  }

  timeInStatus(slug: string, projectId: string, params: { sprint?: string; type?: string; issue?: string } = {}) {
    return unwrap<TTimeInStatusReport>(
      this.get(`${this.base(slug, projectId)}/time-in-status/`, {
        params: {
          ...(params.sprint ? { sprint: params.sprint } : {}),
          ...(params.type ? { type: params.type } : {}),
          ...(params.issue ? { issue: params.issue } : {}),
        },
      })
    );
  }

  sprints(slug: string, projectId: string) {
    return unwrap<{ sprints: TSprintOption[] }>(this.get(`${this.base(slug, projectId)}/sprints/`));
  }

  burndown(slug: string, projectId: string, sprintId: string, metric: TReportMetric = "points", skipWeekends = false) {
    return unwrap<TBurndownReport>(
      this.get(`${this.base(slug, projectId)}/burndown/`, {
        params: { sprint: sprintId, metric, skip_weekends: skipWeekends ? 1 : 0 },
      })
    );
  }

  velocity(slug: string, projectId: string, limit: number = 7) {
    return unwrap<TVelocityReport>(
      this.get(`${this.base(slug, projectId)}/velocity/`, {
        params: { limit },
      })
    );
  }

  sprintReport(slug: string, projectId: string, sprintId: string) {
    return unwrap<TSprintReport>(
      this.get(`${this.base(slug, projectId)}/sprint-report/`, {
        params: { sprint: sprintId },
      })
    );
  }

  createdVsResolved(slug: string, projectId: string, days: number = 30) {
    return unwrap<TCreatedVsResolvedReport>(
      this.get(`${this.base(slug, projectId)}/created-vs-resolved/`, {
        params: { days },
      })
    );
  }

  cumulativeFlow(slug: string, projectId: string, days: number = 30) {
    return unwrap<TCumulativeFlowReport>(
      this.get(`${this.base(slug, projectId)}/cumulative-flow/`, {
        params: { days },
      })
    );
  }

  controlChart(slug: string, projectId: string, days: number = 60) {
    return unwrap<TControlChartReport>(
      this.get(`${this.base(slug, projectId)}/control-chart/`, {
        params: { days },
      })
    );
  }
}

export const reportsService = new ReportsService();
