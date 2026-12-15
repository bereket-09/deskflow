/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TAutomationTrigger =
  | "item_created"
  | "field_changed"
  | "status_transitioned"
  | "comment_added"
  | "scheduled";

export type TAutomationAction = { type: string; [key: string]: unknown };

export type TAutomationRule = {
  id: string;
  name: string;
  description: string;
  is_enabled: boolean;
  trigger: TAutomationTrigger;
  trigger_config: Record<string, unknown>;
  jql: string;
  actions: TAutomationAction[];
  run_count: number;
  last_run_at: string | null;
  created_at: string;
};

export type TAutomationRulePayload = Partial<
  Pick<TAutomationRule, "name" | "description" | "is_enabled" | "trigger" | "trigger_config" | "jql" | "actions">
>;

export type TAutomationRun = {
  id: string;
  rule: string;
  rule_name: string;
  issue: string | null;
  issue_key: string | null;
  issue_name: string | null;
  status: "success" | "failed" | "skipped";
  message: string;
  results: { action: string; ok: boolean; detail: string }[];
  depth: number;
  created_at: string;
};

const unwrap = <T>(p: Promise<{ data: T }>): Promise<T> =>
  p
    .then((res) => res.data)
    .catch((err) => {
      throw err?.response?.data ?? err;
    });

export class AutomationService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private p(slug: string, projectId: string) {
    return `/api/automation/workspaces/${slug}/projects/${projectId}`;
  }

  listRules(slug: string, projectId: string) {
    return unwrap<TAutomationRule[]>(this.get(`${this.p(slug, projectId)}/rules/`));
  }

  createRule(slug: string, projectId: string, body: TAutomationRulePayload) {
    return unwrap<TAutomationRule>(this.post(`${this.p(slug, projectId)}/rules/`, body));
  }

  updateRule(slug: string, projectId: string, id: string, body: TAutomationRulePayload) {
    return unwrap<TAutomationRule>(this.patch(`${this.p(slug, projectId)}/rules/${id}/`, body));
  }

  deleteRule(slug: string, projectId: string, id: string) {
    return unwrap<void>(this.delete(`${this.p(slug, projectId)}/rules/${id}/`));
  }

  runRule(slug: string, projectId: string, id: string, issueId: string) {
    return unwrap<TAutomationRun>(this.post(`${this.p(slug, projectId)}/rules/${id}/run/`, { issue_id: issueId }));
  }

  listRuns(slug: string, projectId: string, params: { rule?: string; status?: string; limit?: number } = {}) {
    return unwrap<{ total: number; results: TAutomationRun[] }>(
      this.get(`${this.p(slug, projectId)}/runs/`, { params })
    );
  }
}

export const automationService = new AutomationService();
