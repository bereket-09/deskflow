/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TRelation = { id: string; predecessor: string; successor: string; lag_days: number };
export type TMove = {
  id: string;
  start_date: string | null;
  target_date: string | null;
  previous_start_date: string | null;
  previous_target_date: string | null;
};
export type TOverlay = { relations: TRelation[]; milestones: string[]; critical: string[] };
export type TBaseline = {
  id: string;
  name: string;
  cycle: string | null;
  created_at: string;
  item_count: number;
};
export type TBaselineItem = {
  issue: string;
  baseline_start_date: string | null;
  baseline_target_date: string | null;
  start_date: string | null;
  target_date: string | null;
  start_slip_days: number | null;
  finish_slip_days: number | null;
};
export type TBaselineDetail = TBaseline & {
  items: TBaselineItem[];
  summary: { late: number; early: number; on_track: number; worst_slip_days: number };
};
export type TWorkload = {
  from: string;
  to: string;
  weeks: number;
  week_starts: string[];
  people: { user: string; minutes: number[] }[];
  unplanned_minutes: number;
};
export type TTimelineItem = {
  id: string;
  key: string;
  name: string;
  project: string;
  start_date: string;
  target_date: string;
  state_group: string;
  color: string;
};
export type TWorkspaceTimeline = {
  projects: { id: string; name: string; identifier: string }[];
  results: TTimelineItem[];
};

const root = (slug: string, projectId: string) => `/api/planning/workspaces/${slug}/projects/${projectId}`;

export class PlanningService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  overlay(slug: string, projectId: string): Promise<TOverlay> {
    return this.get(`${root(slug, projectId)}/overlay/`).then((r) => r?.data);
  }

  cascade(slug: string, projectId: string, ids: string[]): Promise<{ moves: TMove[] }> {
    return this.post(`${root(slug, projectId)}/cascade/`, { ids }).then((r) => r?.data);
  }

  link(
    slug: string,
    projectId: string,
    predecessor: string,
    successor: string,
    lagDays = 0
  ): Promise<{ relation: TRelation; moves: TMove[] }> {
    return this.post(`${root(slug, projectId)}/dependencies/`, {
      predecessor,
      successor,
      lag_days: lagDays,
    }).then((r) => r?.data);
  }

  setLag(slug: string, projectId: string, relationId: string, lagDays: number): Promise<{ moves: TMove[] }> {
    return this.patch(`${root(slug, projectId)}/dependencies/${relationId}/`, { lag_days: lagDays }).then(
      (r) => r?.data
    );
  }

  unlink(slug: string, projectId: string, relationId: string): Promise<void> {
    return this.delete(`${root(slug, projectId)}/dependencies/${relationId}/`).then(() => undefined);
  }

  setMilestone(slug: string, projectId: string, issueId: string, on: boolean): Promise<void> {
    const url = `${root(slug, projectId)}/issues/${issueId}/milestone/`;
    return (on ? this.put(url, {}) : this.delete(url)).then(() => undefined);
  }

  baselines(slug: string, projectId: string, cycleId?: string): Promise<{ results: TBaseline[] }> {
    return this.get(`${root(slug, projectId)}/baselines/`, {
      params: cycleId ? { cycle_id: cycleId } : { scope: "project" },
    }).then((r) => r?.data);
  }

  createBaseline(slug: string, projectId: string, name: string, cycleId?: string): Promise<TBaseline> {
    return this.post(`${root(slug, projectId)}/baselines/`, { name, cycle_id: cycleId }).then((r) => r?.data);
  }

  baseline(slug: string, projectId: string, baselineId: string): Promise<TBaselineDetail> {
    return this.get(`${root(slug, projectId)}/baselines/${baselineId}/`).then((r) => r?.data);
  }

  deleteBaseline(slug: string, projectId: string, baselineId: string): Promise<void> {
    return this.delete(`${root(slug, projectId)}/baselines/${baselineId}/`).then(() => undefined);
  }

  workload(slug: string, params: { from?: string; weeks?: number; project_id?: string }): Promise<TWorkload> {
    return this.get(`/api/planning/workspaces/${slug}/workload/`, { params }).then((r) => r?.data);
  }

  workspaceTimeline(slug: string): Promise<TWorkspaceTimeline> {
    return this.get(`/api/planning/workspaces/${slug}/timeline/`).then((r) => r?.data);
  }
}

export const planningService = new PlanningService();
