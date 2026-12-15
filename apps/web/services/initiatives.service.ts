/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TInitiativeStatus = "planned" | "active" | "done" | "cancelled";
export type TProjectHealth = "on_track" | "at_risk" | "off_track";

export interface TProgress {
  total: number;
  done: number;
  progress: number;
  by_group: Record<"backlog" | "unstarted" | "started" | "completed" | "cancelled", number>;
}

export interface TPerson {
  id: string;
  display_name: string;
  avatar_url: string | null;
}

export interface TInitiative {
  id: string;
  name: string;
  description: string;
  status: TInitiativeStatus;
  lead: string | null;
  lead_detail: TPerson | null;
  start_date: string | null;
  target_date: string | null;
  created_at: string;
  epic_count: number;
  project_count: number;
  progress: TProgress;
}

export interface TInitiativeEpic {
  id: string;
  key: string;
  name: string;
  project_id: string;
  project_name: string;
  state: { name: string; group: string; color: string } | null;
  progress: TProgress;
}

export interface TInitiativeProject {
  id: string;
  name: string;
  identifier: string;
  progress: TProgress;
}

export interface TInitiativeDetail extends TInitiative {
  epics: TInitiativeEpic[];
  projects: TInitiativeProject[];
}

export type TInitiativeInput = Partial<
  Pick<TInitiative, "name" | "description" | "status" | "lead" | "start_date" | "target_date">
>;

export interface TEpicOption {
  id: string;
  key: string;
  name: string;
  project_id: string;
}

export interface TProjectUpdate {
  id: string;
  project: string;
  health: TProjectHealth;
  text: string;
  author: TPerson | null;
  created_at: string;
}

export type TProjectHealthMap = Record<string, { health: TProjectHealth; created_at: string }>;

const unwrap = <T>(p: Promise<{ data: T }>): Promise<T> =>
  p
    .then((res) => res.data)
    .catch((err) => {
      throw err?.response?.data ?? err;
    });

/** Fork: workspace initiatives and project status updates (plane.initiatives). */
export class InitiativesService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private base(slug: string) {
    return `/api/initiatives/workspaces/${slug}`;
  }

  list(slug: string) {
    return unwrap<TInitiative[]>(this.get(`${this.base(slug)}/`));
  }

  create(slug: string, data: TInitiativeInput) {
    return unwrap<TInitiativeDetail>(this.post(`${this.base(slug)}/`, data));
  }

  detail(slug: string, id: string) {
    return unwrap<TInitiativeDetail>(this.get(`${this.base(slug)}/${id}/`));
  }

  update(slug: string, id: string, data: TInitiativeInput) {
    return unwrap<TInitiativeDetail>(this.patch(`${this.base(slug)}/${id}/`, data));
  }

  remove(slug: string, id: string) {
    return unwrap<unknown>(this.delete(`${this.base(slug)}/${id}/`));
  }

  addEpic(slug: string, id: string, issueId: string) {
    return unwrap<TInitiativeDetail>(this.post(`${this.base(slug)}/${id}/epics/`, { issue_id: issueId }));
  }

  removeEpic(slug: string, id: string, issueId: string) {
    return unwrap<unknown>(this.delete(`${this.base(slug)}/${id}/epics/${issueId}/`));
  }

  addProject(slug: string, id: string, projectId: string) {
    return unwrap<TInitiativeDetail>(this.post(`${this.base(slug)}/${id}/projects/`, { project_id: projectId }));
  }

  removeProject(slug: string, id: string, projectId: string) {
    return unwrap<unknown>(this.delete(`${this.base(slug)}/${id}/projects/${projectId}/`));
  }

  epicOptions(slug: string, q = "") {
    return unwrap<TEpicOption[]>(this.get(`${this.base(slug)}/epic-options/`, { params: { q } }));
  }

  projectUpdates(slug: string, projectId: string) {
    return unwrap<TProjectUpdate[]>(this.get(`${this.base(slug)}/projects/${projectId}/updates/`));
  }

  postProjectUpdate(slug: string, projectId: string, data: { health: TProjectHealth; text: string }) {
    return unwrap<TProjectUpdate>(this.post(`${this.base(slug)}/projects/${projectId}/updates/`, data));
  }

  deleteProjectUpdate(slug: string, projectId: string, updateId: string) {
    return unwrap<unknown>(this.delete(`${this.base(slug)}/projects/${projectId}/updates/${updateId}/`));
  }

  projectHealth(slug: string) {
    return unwrap<TProjectHealthMap>(this.get(`${this.base(slug)}/project-health/`));
  }
}

export const initiativesService = new InitiativesService();
