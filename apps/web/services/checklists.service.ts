/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TChecklistItemStatus = "open" | "in_progress" | "done" | "skipped" | "blocked";

export interface TChecklistUser {
  id: string;
  display_name: string;
  first_name: string;
  last_name: string;
  avatar_url: string | null;
}

export interface TChecklistProgress {
  done: number;
  total: number;
}

export interface TChecklistItem {
  id: string;
  checklist: string;
  issue: string;
  project: string;
  text: string;
  is_checked: boolean;
  checked_by: TChecklistUser | null;
  checked_at: string | null;
  is_mandatory: boolean;
  assignee: TChecklistUser | null;
  assignee_id: string | null;
  due_date: string | null;
  sort_order: number;
  status: TChecklistItemStatus;
  created_at: string;
  updated_at: string;
}

export interface TChecklist {
  id: string;
  issue: string;
  project: string;
  name: string;
  sort_order: number;
  items: TChecklistItem[];
  progress: TChecklistProgress;
  created_at: string;
  updated_at: string;
}

export interface TChecklistsResponse {
  results: TChecklist[];
  progress: TChecklistProgress;
  incomplete_mandatory: number;
}

export interface TChecklistTemplateItem {
  text: string;
  is_mandatory?: boolean;
  status?: TChecklistItemStatus;
}

export interface TChecklistTemplate {
  id: string;
  name: string;
  project: string | null;
  is_workspace: boolean;
  items: TChecklistTemplateItem[];
  created_at: string;
  updated_at: string;
}

export type TBulkChecklistProgress = Record<string, TChecklistProgress>;

export type TChecklistItemCreatePayload = {
  text: string;
  is_mandatory?: boolean;
  assignee_id?: string | null;
  due_date?: string | null;
  status?: TChecklistItemStatus;
};

export type TChecklistItemUpdatePayload = Partial<{
  text: string;
  is_checked: boolean;
  is_mandatory: boolean;
  assignee_id: string | null;
  due_date: string | null;
  sort_order: number;
  status: TChecklistItemStatus;
}>;

const unwrap = <T>(p: Promise<{ data: T }>): Promise<T> =>
  p
    .then((res) => res.data)
    .catch((err) => {
      throw err?.response?.data ?? err;
    });

export class ChecklistsService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private projectBase(slug: string, projectId: string) {
    return `/api/checklists/workspaces/${slug}/projects/${projectId}`;
  }

  list(slug: string, projectId: string, issueId: string) {
    return unwrap<TChecklistsResponse>(this.get(`${this.projectBase(slug, projectId)}/issues/${issueId}/checklists/`));
  }

  createChecklist(slug: string, projectId: string, issueId: string, data: { name?: string; sort_order?: number } = {}) {
    return unwrap<TChecklist>(this.post(`${this.projectBase(slug, projectId)}/issues/${issueId}/checklists/`, data));
  }

  updateChecklist(slug: string, projectId: string, checklistId: string, data: { name?: string; sort_order?: number }) {
    return unwrap<TChecklist>(this.patch(`${this.projectBase(slug, projectId)}/checklists/${checklistId}/`, data));
  }

  deleteChecklist(slug: string, projectId: string, checklistId: string) {
    return unwrap<{ progress: TChecklistProgress; incomplete_mandatory: number }>(
      this.delete(`${this.projectBase(slug, projectId)}/checklists/${checklistId}/`)
    );
  }

  addItems(slug: string, projectId: string, checklistId: string, data: TChecklistItemCreatePayload) {
    return unwrap<{ items: TChecklistItem[]; progress: TChecklistProgress; incomplete_mandatory: number }>(
      this.post(`${this.projectBase(slug, projectId)}/checklists/${checklistId}/items/`, data)
    );
  }

  updateItem(slug: string, projectId: string, itemId: string, data: TChecklistItemUpdatePayload) {
    return unwrap<{ item: TChecklistItem; progress: TChecklistProgress; incomplete_mandatory: number }>(
      this.patch(`${this.projectBase(slug, projectId)}/items/${itemId}/`, data)
    );
  }

  deleteItem(slug: string, projectId: string, itemId: string) {
    return unwrap<{ progress: TChecklistProgress; incomplete_mandatory: number }>(
      this.delete(`${this.projectBase(slug, projectId)}/items/${itemId}/`)
    );
  }

  reorderItems(slug: string, projectId: string, ids: string[]) {
    return unwrap<{ ids: string[]; ok: boolean }>(
      this.post(`${this.projectBase(slug, projectId)}/items/reorder/`, { ids })
    );
  }

  bulkProgress(slug: string, projectId: string, issueIds?: string[]) {
    const params = issueIds && issueIds.length > 0 ? { issue_ids: issueIds.join(",") } : undefined;
    return unwrap<TBulkChecklistProgress>(this.get(`${this.projectBase(slug, projectId)}/progress/`, { params }));
  }

  listTemplates(slug: string, projectId: string) {
    return unwrap<{ results: TChecklistTemplate[] }>(this.get(`${this.projectBase(slug, projectId)}/templates/`));
  }

  createTemplate(
    slug: string,
    projectId: string,
    data: { name: string; items?: (string | TChecklistTemplateItem)[]; is_workspace?: boolean; checklist_id?: string }
  ) {
    return unwrap<TChecklistTemplate>(this.post(`${this.projectBase(slug, projectId)}/templates/`, data));
  }

  deleteTemplate(slug: string, projectId: string, templateId: string) {
    return unwrap<{ deleted: boolean }>(this.delete(`${this.projectBase(slug, projectId)}/templates/${templateId}/`));
  }

  applyTemplate(
    slug: string,
    projectId: string,
    issueId: string,
    data: { template_id: string; checklist_id?: string; checklist_name?: string }
  ) {
    return unwrap<{ checklist: TChecklist; progress: TChecklistProgress; incomplete_mandatory: number }>(
      this.post(`${this.projectBase(slug, projectId)}/issues/${issueId}/apply-template/`, data)
    );
  }
}

export const checklistsService = new ChecklistsService();
