/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TWorkType = {
  id: string;
  name: string;
  description: string;
  icon: string;
  color: string;
  level: number;
  is_epic: boolean;
  is_default: boolean;
};

export type TRelease = {
  id: string;
  name: string;
  description: string;
  start_date: string | null;
  release_date: string | null;
  released_at: string | null;
  status: "unreleased" | "released" | "archived";
  sort_order: number;
  issue_count: number;
  done_count: number;
};

export type TComponent = {
  id: string;
  name: string;
  description: string;
  lead_id: string | null;
  default_assignee_id: string | null;
  issue_count: number;
};

export type TCustomFieldType =
  | "text"
  | "paragraph"
  | "number"
  | "select"
  | "multi_select"
  | "date"
  | "user"
  | "checkbox"
  | "url";

export type TCustomField = {
  id: string;
  name: string;
  field_type: TCustomFieldType;
  description: string;
  options: { id: string; label: string; color: string }[];
  sort_order: number;
  is_active: boolean;
  type_ids: string[];
  visible_to_customers: boolean;
};

export type TProjectConfig = {
  types: TWorkType[];
  versions: TRelease[];
  components: TComponent[];
  custom_fields: TCustomField[];
  resolutions: string[];
};

export type TCustomValue = string | number | boolean | string[] | null;

export type TIssueFields = {
  issue_id: string;
  type_id: string | null;
  fix_version_ids: string[];
  affects_version_ids: string[];
  component_ids: string[];
  resolution: string;
  resolved_at: string | null;
  environment: string;
  reporter_id: string | null;
  color: string;
  custom: Record<string, TCustomValue>;
};

export type TRollup = {
  children: { total: number; todo: number; in_progress: number; done: number };
  points: { total: number; done: number };
  time: { original_minutes: number; spent_minutes: number; remaining_minutes: number };
  progress: number;
};

export type TEpic = {
  id: string;
  key: string;
  sequence_id: number;
  name: string;
  color: string;
  state: { id: string; name: string; group: string; color: string } | null;
  start_date: string | null;
  target_date: string | null;
  rollup: TRollup;
};

export type TEpicChild = {
  id: string;
  key: string;
  name: string;
  type_id: string | null;
  state: TEpic["state"];
  start_date: string | null;
  target_date: string | null;
  assignee_ids: string[];
  rollup: TRollup | null;
};

export type TIssueFieldsPatch = Partial<Omit<TIssueFields, "issue_id" | "resolved_at">>;

/** A work item as shown in a smart link or a person's recent work. */
export type TWorkItemSummary = {
  id: string;
  key: string;
  name: string;
  project_id: string;
  type_id: string | null;
  state: { name: string; group: string; color: string } | null;
  updated_at: string;
};

export type TRecentWork = { results: TWorkItemSummary[]; total: number };

const base = (slug: string, projectId: string) => `/api/workitems/workspaces/${slug}/projects/${projectId}`;

export class WorkItemsService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  async workspaceTypes(slug: string): Promise<TWorkType[]> {
    return this.get(`/api/workitems/workspaces/${slug}/types/`).then((r) => r?.data);
  }

  /** Live title/type/status of ticket keys (CTM-34), only the ones the caller may open. */
  async smartLinks(slug: string, keys: string[]): Promise<Record<string, TWorkItemSummary>> {
    return this.get(`/api/workitems/workspaces/${slug}/smart-links/`, { params: { keys: keys.join(",") } }).then(
      (r) => r?.data
    );
  }

  /** The last work items a person was assigned or raised, limited to what the caller can open. */
  async recentWork(slug: string, userId: string): Promise<TRecentWork> {
    return this.get(`/api/workitems/workspaces/${slug}/users/${userId}/recent-work/`).then((r) => r?.data);
  }

  async config(slug: string, projectId: string): Promise<TProjectConfig> {
    return this.get(`${base(slug, projectId)}/config/`).then((r) => r?.data);
  }

  async issueFields(slug: string, projectId: string, issueId: string): Promise<TIssueFields> {
    return this.get(`${base(slug, projectId)}/issues/${issueId}/fields/`).then((r) => r?.data);
  }

  async updateIssueFields(
    slug: string,
    projectId: string,
    issueId: string,
    data: TIssueFieldsPatch
  ): Promise<TIssueFields> {
    return this.patch(`${base(slug, projectId)}/issues/${issueId}/fields/`, data)
      .then((r) => r?.data)
      .catch((e) => {
        throw e?.response?.data ?? e;
      });
  }

  async epics(slug: string, projectId: string, includeDone = false): Promise<{ epics: TEpic[] }> {
    return this.get(`${base(slug, projectId)}/epics/`, { params: includeDone ? { include_done: 1 } : {} }).then(
      (r) => r?.data
    );
  }

  async epicChildren(slug: string, projectId: string, epicId: string): Promise<{ children: TEpicChild[] }> {
    return this.get(`${base(slug, projectId)}/epics/${epicId}/children/`).then((r) => r?.data);
  }

  async epicLinks(slug: string, projectId: string): Promise<Record<string, string>> {
    return this.get(`${base(slug, projectId)}/epic-links/`).then((r) => r?.data);
  }

  async rollup(slug: string, projectId: string, issueId: string): Promise<TRollup> {
    return this.get(`${base(slug, projectId)}/issues/${issueId}/rollup/`).then((r) => r?.data);
  }

  async bulkFields(
    slug: string,
    projectId: string
  ): Promise<{
    versions: Record<string, { fix: string[]; affects: string[] }>;
    components: Record<string, string[]>;
  }> {
    return this.get(`${base(slug, projectId)}/issue-fields/`).then((r) => r?.data);
  }
}

export const workItemsService = new WorkItemsService();
