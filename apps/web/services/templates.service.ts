/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TTemplateChecklist = { name: string; items: { text: string; is_mandatory: boolean }[] };
export type TTemplateSubitem = { title: string; priority: string };

export type TWorkItemTemplateData = {
  title: string;
  description_html: string;
  priority: string;
  type_id: string | null;
  label_ids: string[];
  assignee_ids: string[];
  fields: Record<string, string | number | boolean | string[]>;
  checklists: TTemplateChecklist[];
  subitems: TTemplateSubitem[];
};

export type TWorkItemTemplate = {
  id: string;
  name: string;
  description: string;
  project: string | null;
  data: TWorkItemTemplateData;
  updated_at: string;
};

export type TProjectTemplate = {
  id: string;
  name: string;
  description: string;
  updated_at: string;
  summary: Record<string, number>;
};

const unwrap = <T>(p: Promise<{ data: T }>): Promise<T> =>
  p
    .then((res) => res.data)
    .catch((err) => {
      throw err?.response?.data ?? err;
    });

export class TemplatesService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private p(slug: string, projectId: string) {
    return `/api/templates/workspaces/${slug}/projects/${projectId}`;
  }

  listWorkItemTemplates(slug: string, projectId: string) {
    return unwrap<TWorkItemTemplate[]>(this.get(`${this.p(slug, projectId)}/work-item-templates/`));
  }

  createWorkItemTemplate(
    slug: string,
    projectId: string,
    body: { name: string; description?: string; data: Partial<TWorkItemTemplateData> }
  ) {
    return unwrap<TWorkItemTemplate>(this.post(`${this.p(slug, projectId)}/work-item-templates/`, body));
  }

  updateWorkItemTemplate(
    slug: string,
    projectId: string,
    id: string,
    body: { name?: string; description?: string; data?: Partial<TWorkItemTemplateData> }
  ) {
    return unwrap<TWorkItemTemplate>(this.patch(`${this.p(slug, projectId)}/work-item-templates/${id}/`, body));
  }

  deleteWorkItemTemplate(slug: string, projectId: string, id: string) {
    return unwrap<void>(this.delete(`${this.p(slug, projectId)}/work-item-templates/${id}/`));
  }

  applyToIssue(slug: string, projectId: string, issueId: string, templateId: string, core: boolean) {
    return unwrap<{ id: string }>(
      this.post(`${this.p(slug, projectId)}/issues/${issueId}/apply-template/`, { template_id: templateId, core })
    );
  }

  saveProjectAsTemplate(slug: string, projectId: string, body: { name: string; description?: string }) {
    return unwrap<TProjectTemplate>(this.post(`${this.p(slug, projectId)}/save-as-template/`, body));
  }

  listProjectTemplates(slug: string) {
    return unwrap<TProjectTemplate[]>(this.get(`/api/templates/workspaces/${slug}/project-templates/`));
  }

  updateProjectTemplate(slug: string, id: string, body: { name?: string; description?: string }) {
    return unwrap<TProjectTemplate>(this.patch(`/api/templates/workspaces/${slug}/project-templates/${id}/`, body));
  }

  deleteProjectTemplate(slug: string, id: string) {
    return unwrap<void>(this.delete(`/api/templates/workspaces/${slug}/project-templates/${id}/`));
  }

  createProjectFromTemplate(
    slug: string,
    id: string,
    body: { name: string; identifier: string; description?: string }
  ) {
    return unwrap<{ id: string; identifier: string }>(
      this.post(`/api/templates/workspaces/${slug}/project-templates/${id}/create-project/`, body)
    );
  }
}

export const templatesService = new TemplatesService();
