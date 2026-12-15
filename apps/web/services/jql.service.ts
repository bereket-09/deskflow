/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TJqlState = {
  id: string;
  name: string;
  group: string;
  color: string;
};

export type TJqlSprint = {
  id: string;
  name: string;
  status: string;
};

export type TJqlVersion = {
  id: string;
  name: string;
};

export type TJqlPriority = "urgent" | "high" | "medium" | "low" | "none";

export type TJqlSearchIssue = {
  id: string;
  key: string;
  project_id: string;
  name: string;
  type_id: string | null;
  state: TJqlState | null;
  priority: TJqlPriority;
  assignee_ids: string[];
  reporter_id: string | null;
  created_at: string;
  updated_at: string;
  target_date: string | null;
  sprint: TJqlSprint | null;
  fix_versions: TJqlVersion[];
};

export type TJqlSearchResponse = {
  total: number;
  start_at: number;
  max_results: number;
  issues: TJqlSearchIssue[];
};

export type TJqlError = {
  detail: string;
  position?: number;
};

export type TJqlField = {
  name: string;
  label: string;
  type: string;
  operators: string[];
  aliases: string[];
  sortable: boolean;
};

export type TJqlFunction = {
  name: string;
  description: string;
  types: string[];
};

export type TJqlFieldsResponse = {
  fields: TJqlField[];
  functions: TJqlFunction[];
  keywords: string[];
};

export type TJqlAutocompleteItem = {
  value: string;
  label: string;
  meta?: string;
};

export type TSavedFilterShare = "private" | "project" | "workspace";

export type TSavedFilter = {
  id: string;
  workspace_id: string;
  project_id: string | null;
  owner: {
    id: string;
    display_name: string;
    email: string | null;
  };
  is_owner: boolean;
  name: string;
  jql: string;
  description: string;
  shared: TSavedFilterShare;
  columns: string[];
  is_favourite: boolean;
  created_at: string;
  updated_at: string;
};

export type TSaveFilterPayload = {
  name: string;
  jql: string;
  description?: string;
  shared?: TSavedFilterShare;
  project_id?: string | null;
  columns?: string[];
  is_favourite?: boolean;
};

const unwrap = <T>(p: Promise<{ data: T }>): Promise<T> =>
  p
    .then((res) => res.data)
    .catch((err) => {
      throw err?.response?.data ?? err;
    });

export class JqlService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private base(slug: string) {
    return `/api/jql/workspaces/${slug}`;
  }

  search(
    slug: string,
    payload: {
      jql: string;
      start_at?: number;
      max_results?: number;
      fields?: string[];
    }
  ) {
    return unwrap<TJqlSearchResponse>(this.post(`${this.base(slug)}/search/`, payload));
  }

  autocomplete(slug: string, field: string, q: string, project?: string) {
    return unwrap<{ results: TJqlAutocompleteItem[] }>(
      this.get(`${this.base(slug)}/autocomplete/`, {
        params: { field, q, ...(project ? { project } : {}) },
      })
    );
  }

  fields(slug: string) {
    return unwrap<TJqlFieldsResponse>(this.get(`${this.base(slug)}/fields/`));
  }

  listFilters(slug: string, projectId?: string) {
    return unwrap<{ results: TSavedFilter[] }>(
      this.get(`${this.base(slug)}/filters/`, {
        params: projectId ? { project: projectId } : undefined,
      })
    );
  }

  createFilter(slug: string, data: TSaveFilterPayload) {
    return unwrap<TSavedFilter>(this.post(`${this.base(slug)}/filters/`, data));
  }

  updateFilter(slug: string, filterId: string, data: Partial<TSaveFilterPayload>) {
    return unwrap<TSavedFilter>(this.patch(`${this.base(slug)}/filters/${filterId}/`, data));
  }

  deleteFilter(slug: string, filterId: string) {
    return unwrap<void>(this.delete(`${this.base(slug)}/filters/${filterId}/`));
  }

  toggleFavourite(slug: string, filterId: string, isFavourite?: boolean) {
    return unwrap<{ id: string; is_favourite: boolean }>(
      this.post(
        `${this.base(slug)}/filters/${filterId}/favourite/`,
        isFavourite === undefined ? {} : { is_favourite: isFavourite }
      )
    );
  }

  exportCsvUrl(slug: string, jql: string) {
    const query = new URLSearchParams({ jql });
    return `${API_BASE_URL}${this.base(slug)}/search/export/?${query.toString()}`;
  }
}

export const jqlService = new JqlService();
