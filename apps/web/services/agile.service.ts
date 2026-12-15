/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TSprintStatus = "planned" | "active" | "closed";

export interface TSprint {
  id: string;
  name: string;
  status: TSprintStatus;
  goal: string;
  start_date: string | null;
  end_date: string | null;
  sort_order: number;
  issue_count: number;
  done_count: number;
  estimate_total: number;
  time_estimate_minutes: number;
  /** Original estimate minutes by status category, for the header chips. */
  time_by_category: { todo: number; in_progress: number; done: number };
  assignee_ids: string[];
  started_at: string | null;
  completed_at: string | null;
  carried_over_to: string | null;
  carried_over_count: number;
}

export interface TBacklogSummary {
  sprints: TSprint[];
  backlog_count: number;
  completed_count: number;
}

export interface TBacklogItem {
  id: string;
  sequence_id: number;
  project_identifier: string;
  name: string;
  state: {
    id: string | null;
    name: string | null;
    group: string | null;
    color: string | null;
  };
  priority: string;
  assignee_ids: string[];
  type_id: string | null;
  estimate_point: string | null;
  sort_order: number;
  parent_id: string | null;
  epic: { id: string; key: string; name: string; color: string } | null;
  time: {
    original_minutes: number | null;
    remaining_minutes: number | null;
    spent_minutes: number;
  };
}

export interface TCompletedSprints {
  results: TSprint[];
  count: number;
  page: number;
  page_size: number;
  has_next: boolean;
}

export interface TSprintInput {
  name?: string;
  goal?: string;
  start_date?: string | null;
  end_date?: string | null;
}

export interface TMovePayload {
  issue_ids: string[];
  to: string;
  before_id?: string;
  after_id?: string;
}

const unwrap = <T>(p: Promise<{ data: T }>): Promise<T> =>
  p
    .then((res) => res.data)
    .catch((err) => {
      throw err?.response?.data ?? err;
    });

export interface TListSection {
  id: string;
  name: string;
  sort_order: number;
  items: TBacklogItem[];
}
export interface TSectionsPayload {
  sections: TListSection[];
  unsectioned: TBacklogItem[];
  unsectioned_count: number;
}

export type TActiveSprint = {
  id: string;
  name: string;
  start_date: string | null;
  end_date: string | null;
  project: { id: string; name: string; identifier: string };
  total: number;
  done: number;
  in_progress: number;
};

export class AgileService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private base(slug: string, projectId: string) {
    return `/api/agile/workspaces/${slug}/projects/${projectId}`;
  }

  activeSprints(slug: string) {
    return unwrap<TActiveSprint[]>(this.get(`/api/agile/workspaces/${slug}/active-sprints/`));
  }

  backlog(slug: string, projectId: string) {
    return unwrap<TBacklogSummary>(this.get(`${this.base(slug, projectId)}/backlog/`));
  }

  items(slug: string, projectId: string, sprint: string) {
    return unwrap<{ items: TBacklogItem[]; count: number }>(
      this.get(`${this.base(slug, projectId)}/backlog/items/`, {
        params: { sprint },
      })
    );
  }

  move(slug: string, projectId: string, data: TMovePayload) {
    return unwrap<{ moved: string[] }>(this.post(`${this.base(slug, projectId)}/backlog/move/`, data));
  }

  sections(slug: string, projectId: string) {
    return unwrap<TSectionsPayload>(this.get(`${this.base(slug, projectId)}/sections/`));
  }

  createSection(slug: string, projectId: string, name: string) {
    return unwrap<TListSection>(this.post(`${this.base(slug, projectId)}/sections/`, { name }));
  }

  updateSection(
    slug: string,
    projectId: string,
    id: string,
    data: { name?: string; before_id?: string; after_id?: string }
  ) {
    return unwrap<unknown>(this.patch(`${this.base(slug, projectId)}/sections/${id}/`, data));
  }

  deleteSection(slug: string, projectId: string, id: string) {
    return unwrap<unknown>(this.delete(`${this.base(slug, projectId)}/sections/${id}/`));
  }

  moveToSection(slug: string, projectId: string, data: TMovePayload) {
    return unwrap<{ moved: string[] }>(this.post(`${this.base(slug, projectId)}/sections/move/`, data));
  }

  createSprint(slug: string, projectId: string, data: TSprintInput = {}) {
    return unwrap<TSprint>(this.post(`${this.base(slug, projectId)}/sprints/`, data));
  }

  updateSprint(slug: string, projectId: string, sprintId: string, data: TSprintInput) {
    return unwrap<TSprint>(this.patch(`${this.base(slug, projectId)}/sprints/${sprintId}/`, data));
  }

  deleteSprint(slug: string, projectId: string, sprintId: string) {
    return unwrap<void>(this.delete(`${this.base(slug, projectId)}/sprints/${sprintId}/`));
  }

  startSprint(slug: string, projectId: string, sprintId: string, data: TSprintInput) {
    return unwrap<TSprint>(this.post(`${this.base(slug, projectId)}/sprints/${sprintId}/start/`, data));
  }

  completeSprint(slug: string, projectId: string, sprintId: string, moveOpenTo: string) {
    return unwrap<{
      sprint: TSprint;
      moved_count: number;
      target: TSprint | null;
    }>(
      this.post(`${this.base(slug, projectId)}/sprints/${sprintId}/complete/`, {
        move_open_to: moveOpenTo,
      })
    );
  }

  completed(slug: string, projectId: string, page = 1) {
    return unwrap<TCompletedSprints>(
      this.get(`${this.base(slug, projectId)}/sprints/completed/`, {
        params: { page, page_size: 20 },
      })
    );
  }
}

export const agileService = new AgileService();
