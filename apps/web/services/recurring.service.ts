/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TRecurringFrequency = "daily" | "weekly" | "monthly" | "interval";

export type TRecurringDate = { at: string; date: string };

export type TRecurringRule = {
  id: string;
  name: string;
  is_enabled: boolean;
  title: string;
  description_html: string;
  type_id: string | null;
  priority: string;
  state_id: string | null;
  estimate_point_id: string | null;
  assignee_ids: string[];
  label_ids: string[];
  add_to_active_sprint: boolean;
  frequency: TRecurringFrequency;
  weekdays: number[];
  month_day: number;
  interval_days: number;
  run_time: string;
  start_date: string;
  end_date: string | null;
  timezone: string;
  schedule_text: string;
  last_run_at: string | null;
  next_run_at: string | null;
  next_dates?: TRecurringDate[];
};

export type TRecurringPayload = Partial<
  Omit<TRecurringRule, "id" | "schedule_text" | "last_run_at" | "next_run_at" | "next_dates">
>;

const unwrap = <T>(p: Promise<{ data: T }>): Promise<T> =>
  p
    .then((res) => res.data)
    .catch((err) => {
      throw err?.response?.data ?? err;
    });

export class RecurringService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private p(slug: string, projectId: string) {
    return `/api/recurring/workspaces/${slug}/projects/${projectId}`;
  }

  list(slug: string, projectId: string) {
    return unwrap<TRecurringRule[]>(this.get(`${this.p(slug, projectId)}/rules/`));
  }

  create(slug: string, projectId: string, body: TRecurringPayload) {
    return unwrap<TRecurringRule>(this.post(`${this.p(slug, projectId)}/rules/`, body));
  }

  update(slug: string, projectId: string, id: string, body: TRecurringPayload) {
    return unwrap<TRecurringRule>(this.patch(`${this.p(slug, projectId)}/rules/${id}/`, body));
  }

  remove(slug: string, projectId: string, id: string) {
    return unwrap<void>(this.delete(`${this.p(slug, projectId)}/rules/${id}/`));
  }

  runNow(slug: string, projectId: string, id: string) {
    return unwrap<{ issue_id: string; key: string }>(this.post(`${this.p(slug, projectId)}/rules/${id}/run/`, {}));
  }

  preview(slug: string, projectId: string, body: TRecurringPayload) {
    return unwrap<{ schedule_text: string; next_dates: TRecurringDate[] }>(
      this.post(`${this.p(slug, projectId)}/rules/preview/`, body)
    );
  }
}

export const recurringService = new RecurringService();
