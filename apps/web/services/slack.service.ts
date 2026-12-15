/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TSlackEvent =
  | "created"
  | "assigned"
  | "state_changed"
  | "commented"
  | "priority_urgent"
  | "due_soon"
  | "overdue";

export type TSlackPriority = "urgent" | "high" | "medium" | "low" | "none";

export const SLACK_EVENTS: {
  value: TSlackEvent;
  label: string;
  hint: string;
}[] = [
  { value: "created", label: "New item", hint: "A work item is created" },
  {
    value: "assigned",
    label: "Assigned",
    hint: "Someone is assigned to an item",
  },
  {
    value: "state_changed",
    label: "Status change",
    hint: "An item moves to another status",
  },
  { value: "commented", label: "Comment", hint: "Someone comments on an item" },
  {
    value: "priority_urgent",
    label: "Urgent priority",
    hint: "An item is created or set to Urgent",
  },
  {
    value: "due_soon",
    label: "Due soon",
    hint: "An open item is close to its due date",
  },
  {
    value: "overdue",
    label: "Overdue",
    hint: "An open item is past its due date",
  },
];

export const SLACK_PRIORITIES: { value: TSlackPriority; label: string }[] = [
  { value: "urgent", label: "Urgent" },
  { value: "high", label: "High" },
  { value: "medium", label: "Medium" },
  { value: "low", label: "Low" },
  { value: "none", label: "None" },
];

export interface TSlackHook {
  id: string;
  project: string;
  name: string;
  /** Always masked by the API */
  webhook_url: string;
  events: TSlackEvent[];
  priorities: TSlackPriority[];
  labels: string[];
  is_active: boolean;
  last_status: "" | "ok" | "error";
  last_error: string;
  last_sent_at: string | null;
  created_at: string;
}

export type TSlackHookPayload = {
  name?: string;
  webhook_url?: string;
  events?: TSlackEvent[];
  priorities?: TSlackPriority[];
  labels?: string[];
  is_active?: boolean;
};

export interface TReminderSettings {
  days_before: number;
  remind_at: string;
  also_email: boolean;
}

const unwrap = <T>(p: Promise<{ data: T }>): Promise<T> =>
  p
    .then((res) => res.data)
    .catch((err) => {
      throw err?.response?.data ?? err;
    });

export class SlackService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private hooksBase(slug: string, projectId: string) {
    return `/api/slack/workspaces/${slug}/projects/${projectId}/hooks`;
  }

  listHooks(slug: string, projectId: string) {
    return unwrap<TSlackHook[]>(this.get(`${this.hooksBase(slug, projectId)}/`));
  }

  createHook(slug: string, projectId: string, data: TSlackHookPayload) {
    return unwrap<TSlackHook>(this.post(`${this.hooksBase(slug, projectId)}/`, data));
  }

  updateHook(slug: string, projectId: string, hookId: string, data: TSlackHookPayload) {
    return unwrap<TSlackHook>(this.patch(`${this.hooksBase(slug, projectId)}/${hookId}/`, data));
  }

  deleteHook(slug: string, projectId: string, hookId: string) {
    return unwrap<void>(this.delete(`${this.hooksBase(slug, projectId)}/${hookId}/`));
  }

  testHook(slug: string, projectId: string, hookId: string) {
    return unwrap<{ ok: boolean; detail: string }>(this.post(`${this.hooksBase(slug, projectId)}/${hookId}/test/`));
  }

  reminderSettings(slug: string) {
    return unwrap<TReminderSettings>(this.get(`/api/slack/workspaces/${slug}/reminder-settings/`));
  }

  updateReminderSettings(slug: string, data: Partial<TReminderSettings>) {
    return unwrap<TReminderSettings>(this.patch(`/api/slack/workspaces/${slug}/reminder-settings/`, data));
  }
}

export const slackService = new SlackService();
