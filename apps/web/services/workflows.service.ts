/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TWorkflowField = "assignee" | "estimate" | "resolution" | "comment";

export interface TApprovalConfig {
  required: boolean;
  user_ids: string[];
  role_ids: string[];
  admins: boolean;
  count: number;
}

export interface TWorkflowTransition {
  id?: string;
  /** null means "from any state" */
  from_state_id: string | null;
  to_state_id: string;
  name: string;
  conditions: { roles: number[]; only_assignee: boolean };
  validators: {
    require_fields: TWorkflowField[];
    require_checklist_complete: boolean;
  };
  post_functions: {
    assign_to_me: boolean;
    clear_assignee: boolean;
    set_resolution: string | null;
  };
  /** Present on saved transitions; an empty object when no approval is needed. */
  approval?: TApprovalConfig;
}

export interface TWorkflow {
  id: string | null;
  project: string;
  is_enabled: boolean;
  allow_any_to_done: boolean;
  allow_from_any_to_cancelled: boolean;
  set_resolution_on_done: boolean;
  transitions: TWorkflowTransition[];
}

export type TWorkflowSavePayload = Omit<TWorkflow, "id" | "project">;

export interface TTransitionMap {
  enabled: boolean;
  transitions: Record<string, string[]>;
  /** {from state id: [to state ids]} for the moves that need approval. */
  needs_approval?: Record<string, string[]>;
}

export interface TIssueTransition {
  to_state_id: string;
  name: string;
  allowed: boolean;
  reason: string;
  needs_approval?: boolean;
}

export interface TApprovalRequest {
  id: string;
  issue: string;
  status: "pending" | "approved" | "rejected" | "cancelled";
  from_state_id: string | null;
  to_state_id: string;
  to_state_name: string;
  requested_by: string | null;
  requested_by_name: string;
  required_count: number;
  approved_count: number;
  approver_ids: string[];
  reason: string;
  created_at: string;
  decisions: { user: string; name: string; approved: boolean; reason: string }[];
  can_decide: boolean;
}

export interface TWorkflowState {
  id: string;
  name: string;
  color: string;
  group: string;
  sequence: number;
}

const unwrap = <T>(p: Promise<{ data: T }>): Promise<T> =>
  p
    .then((res) => res.data)
    .catch((err) => {
      throw err?.response?.data ?? err;
    });

export class WorkflowsService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private base(slug: string, projectId: string) {
    return `/api/workflows/workspaces/${slug}/projects/${projectId}`;
  }

  getWorkflow(slug: string, projectId: string) {
    return unwrap<TWorkflow>(this.get(`${this.base(slug, projectId)}/`));
  }

  saveWorkflow(slug: string, projectId: string, data: TWorkflowSavePayload) {
    return unwrap<TWorkflow>(this.put(`${this.base(slug, projectId)}/`, data));
  }

  generateDefault(slug: string, projectId: string) {
    return unwrap<TWorkflow>(this.post(`${this.base(slug, projectId)}/generate-default/`, {}));
  }

  getTransitionMap(slug: string, projectId: string) {
    return unwrap<TTransitionMap>(this.get(`${this.base(slug, projectId)}/transitions/`));
  }

  getIssueTransitions(slug: string, projectId: string, issueId: string) {
    return unwrap<TIssueTransition[]>(this.get(`${this.base(slug, projectId)}/issues/${issueId}/transitions/`));
  }

  getIssueApproval(slug: string, projectId: string, issueId: string) {
    return unwrap<TApprovalRequest | null>(this.get(`${this.base(slug, projectId)}/issues/${issueId}/approval/`));
  }

  decideApproval(slug: string, projectId: string, issueId: string, approve: boolean, reason?: string) {
    return unwrap<TApprovalRequest>(
      this.post(`${this.base(slug, projectId)}/issues/${issueId}/approval/decide/`, { approve, reason })
    );
  }

  cancelApproval(slug: string, projectId: string, issueId: string) {
    return unwrap<void>(this.delete(`${this.base(slug, projectId)}/issues/${issueId}/approval/decide/`));
  }

  getProjectStates(slug: string, projectId: string) {
    return unwrap<TWorkflowState[]>(this.get(`/api/workspaces/${slug}/projects/${projectId}/states/`));
  }
}

export const workflowsService = new WorkflowsService();
