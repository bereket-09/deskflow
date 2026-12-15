/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export interface TWorkType {
  id: string;
  name: string;
  description: string;
  icon: string;
  color: string;
  level: number;
  is_epic: boolean;
  is_default: boolean;
}

export type TReleaseStatus = "unreleased" | "released" | "archived";

export interface TRelease {
  id: string;
  name: string;
  description: string;
  start_date: string | null;
  release_date: string | null;
  released_at: string | null;
  status: TReleaseStatus;
  sort_order: number;
  release_notes: string;
  issue_count: number;
  done_count: number;
}

export interface TReleaseNotes {
  audience: "internal" | "customer";
  count: number;
  markdown: string;
  sections: { key: string; title: string; items: { title: string; type: string; key?: string }[] }[];
}

export interface TComponent {
  id: string;
  name: string;
  description: string;
  lead_id: string | null;
  default_assignee_id: string | null;
  issue_count: number;
}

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

export interface TCustomFieldOption {
  id: string;
  label: string;
  color: string;
}

export interface TCustomField {
  id: string;
  name: string;
  field_type: TCustomFieldType;
  description: string;
  options: TCustomFieldOption[];
  sort_order: number;
  is_active: boolean;
  type_ids: string[];
  visible_to_customers: boolean;
}

export type TBulkIssueFields = {
  versions: Record<string, { fix: string[]; affects: string[] }>;
  components: Record<string, string[]>;
  labels?: Record<string, string[]>;
  /** Only with `saved_filter`: ids of the items that saved JQL filter matches. */
  saved_filter_items?: string[];
};

export interface TProjectWorkitemsConfig {
  types: TWorkType[];
  versions: TRelease[];
  components: TComponent[];
  custom_fields: TCustomField[];
  resolutions: string[];
}

export type TReleasePayload = {
  name: string;
  description?: string;
  start_date?: string | null;
  release_date?: string | null;
  status?: TReleaseStatus;
  sort_order?: number;
  release_notes?: string;
  move_open_to?: string | null;
};

export type TComponentPayload = {
  name: string;
  description?: string;
  lead_id?: string | null;
  default_assignee_id?: string | null;
};

export type TCustomFieldPayload = {
  name: string;
  field_type?: TCustomFieldType;
  description?: string;
  options?: TCustomFieldOption[];
  type_ids?: string[];
  is_active?: boolean;
  visible_to_customers?: boolean;
  sort_order?: number;
};

const unwrap = <T>(p: Promise<{ data: T }>): Promise<T> =>
  p
    .then((res) => res.data)
    .catch((err) => {
      throw err?.response?.data ?? err;
    });

export const workitemsConfigKey = (slug: string, projectId: string) =>
  slug && projectId ? (["workitems-config", slug, projectId] as const) : null;

export class WorkitemsAdminService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private base(slug: string, projectId: string) {
    return `/api/workitems/workspaces/${slug}/projects/${projectId}`;
  }

  getConfig(slug: string, projectId: string) {
    return unwrap<TProjectWorkitemsConfig>(this.get(`${this.base(slug, projectId)}/config/`));
  }

  /** Fix/affects versions and components for every item of the project, keyed by item id. */
  getBulkFields(slug: string, projectId: string, savedFilter?: string) {
    return unwrap<TBulkIssueFields>(
      this.get(
        `${this.base(slug, projectId)}/issue-fields/`,
        savedFilter ? { params: { saved_filter: savedFilter } } : {}
      )
    );
  }

  addType(slug: string, projectId: string, data: { name: string }) {
    return unwrap<TWorkType>(this.post(`${this.base(slug, projectId)}/types/`, data));
  }

  listVersions(slug: string, projectId: string) {
    return unwrap<TRelease[]>(this.get(`${this.base(slug, projectId)}/versions/`));
  }

  createVersion(slug: string, projectId: string, data: TReleasePayload) {
    return unwrap<TRelease>(this.post(`${this.base(slug, projectId)}/versions/`, data));
  }

  updateVersion(slug: string, projectId: string, versionId: string, data: Partial<TReleasePayload>) {
    return unwrap<TRelease>(this.patch(`${this.base(slug, projectId)}/versions/${versionId}/`, data));
  }

  getReleaseNotes(slug: string, projectId: string, versionId: string, audience: "internal" | "customer") {
    return unwrap<TReleaseNotes>(
      this.get(`${this.base(slug, projectId)}/versions/${versionId}/notes/`, { params: { audience } })
    );
  }

  deleteVersion(slug: string, projectId: string, versionId: string) {
    return unwrap<void>(this.delete(`${this.base(slug, projectId)}/versions/${versionId}/`));
  }

  listComponents(slug: string, projectId: string) {
    return unwrap<TComponent[]>(this.get(`${this.base(slug, projectId)}/components/`));
  }

  createComponent(slug: string, projectId: string, data: TComponentPayload) {
    return unwrap<TComponent>(this.post(`${this.base(slug, projectId)}/components/`, data));
  }

  updateComponent(slug: string, projectId: string, componentId: string, data: Partial<TComponentPayload>) {
    return unwrap<TComponent>(this.patch(`${this.base(slug, projectId)}/components/${componentId}/`, data));
  }

  deleteComponent(slug: string, projectId: string, componentId: string) {
    return unwrap<void>(this.delete(`${this.base(slug, projectId)}/components/${componentId}/`));
  }

  listFields(slug: string, projectId: string) {
    return unwrap<TCustomField[]>(this.get(`${this.base(slug, projectId)}/fields/`));
  }

  createField(slug: string, projectId: string, data: TCustomFieldPayload & { field_type: TCustomFieldType }) {
    return unwrap<TCustomField>(this.post(`${this.base(slug, projectId)}/fields/`, data));
  }

  updateField(slug: string, projectId: string, fieldId: string, data: Partial<TCustomFieldPayload>) {
    return unwrap<TCustomField>(this.patch(`${this.base(slug, projectId)}/fields/${fieldId}/`, data));
  }

  deleteField(slug: string, projectId: string, fieldId: string) {
    return unwrap<void>(this.delete(`${this.base(slug, projectId)}/fields/${fieldId}/`));
  }
}

export const workitemsAdminService = new WorkitemsAdminService();
