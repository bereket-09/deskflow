/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TReportConfig = {
  kind: "chart" | "table";
  jql: string;
  group_by?: string;
  metric?: "count" | "sum_estimate" | "sum_time_hours";
  chart?: "bar" | "pie" | "line" | "table";
  columns?: string[];
  formulas?: { name: string; formula: string }[];
  sort?: string;
  desc?: boolean;
  limit?: number;
};

export type TSavedReport = {
  id: string;
  name: string;
  description: string;
  config: TReportConfig;
  visibility: "private" | "shared";
  project: string | null;
  owner: { id: string; display_name: string };
  is_owner: boolean;
  updated_at: string;
};

export type TChartResult = {
  kind: "chart";
  chart: "bar" | "pie" | "line" | "table";
  group_by: string;
  metric: string;
  total_items: number;
  groups: { key: string; label: string; value: number }[];
};

export type TTableResult = {
  kind: "table";
  columns: { id: string; label: string; type: "field" | "formula" }[];
  rows: {
    id: string;
    key: string;
    cells: Record<string, string | number | boolean | null>;
    errors: Record<string, string>;
  }[];
  total_items: number;
};

export type TReportResult = TChartResult | TTableResult;

export type TCatalogue = {
  columns: { id: string; label: string }[];
  custom_fields: { id: string; label: string; field_type: string; project: string }[];
  groups: { id: string; label: string }[];
  functions: string[];
};

export type TReportSchedule = {
  id: string;
  report: string;
  frequency: "daily" | "weekly";
  weekday: number;
  send_hour: number;
  recipients: string[];
  is_active: boolean;
  last_sent_at: string | null;
  last_error: string;
};

const unwrap = <T>(p: Promise<{ data: T }>): Promise<T> =>
  p
    .then((res) => res.data)
    .catch((err) => {
      throw err?.response?.data ?? err;
    });

export class CustomReportsService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private w(slug: string) {
    return `/api/custom-reports/workspaces/${slug}/reports`;
  }

  list(slug: string) {
    return unwrap<TSavedReport[]>(this.get(`${this.w(slug)}/`));
  }

  create(
    slug: string,
    body: { name: string; description?: string; config: TReportConfig; visibility?: string; project?: string | null }
  ) {
    return unwrap<TSavedReport>(this.post(`${this.w(slug)}/`, body));
  }

  update(
    slug: string,
    id: string,
    body: Partial<{ name: string; description: string; config: TReportConfig; visibility: string }>
  ) {
    return unwrap<TSavedReport>(this.patch(`${this.w(slug)}/${id}/`, body));
  }

  remove(slug: string, id: string) {
    return unwrap<void>(this.delete(`${this.w(slug)}/${id}/`));
  }

  run(slug: string, config: TReportConfig, project?: string | null) {
    return unwrap<TReportResult>(this.post(`${this.w(slug)}/run/`, { config, project: project ?? null }));
  }

  schedules(slug: string, reportId: string) {
    return unwrap<TReportSchedule[]>(this.get(`${this.w(slug)}/${reportId}/schedules/`));
  }

  createSchedule(slug: string, reportId: string, body: Partial<TReportSchedule>) {
    return unwrap<TReportSchedule>(this.post(`${this.w(slug)}/${reportId}/schedules/`, body));
  }

  updateSchedule(slug: string, id: string, body: Partial<TReportSchedule>) {
    return unwrap<TReportSchedule>(this.patch(`/api/custom-reports/workspaces/${slug}/report-schedules/${id}/`, body));
  }

  deleteSchedule(slug: string, id: string) {
    return unwrap<void>(this.delete(`/api/custom-reports/workspaces/${slug}/report-schedules/${id}/`));
  }

  sendScheduleNow(slug: string, id: string) {
    return unwrap<{ sent: number; error: string }>(
      this.post(`/api/custom-reports/workspaces/${slug}/report-schedules/${id}/send/`)
    );
  }

  catalogue(slug: string) {
    return unwrap<TCatalogue>(this.get(`${this.w(slug)}/catalogue/`));
  }

  checkFormula(slug: string, formula: string) {
    return unwrap<{ valid: boolean; error: string | null }>(this.post(`${this.w(slug)}/check-formula/`, { formula }));
  }
}

export const customReportsService = new CustomReportsService();
