/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TAuditRow = {
  id: string;
  created_at: string;
  actor: string | null;
  actor_email: string;
  action: string;
  target_type: string;
  target_id: string;
  target_label: string;
  metadata: Record<string, unknown>;
  ip_address: string;
  user_agent: string;
  status_code: number | null;
};

export type TAuditList = { total: number; page: number; page_size: number; results: TAuditRow[]; actions: string[] };
export type TAuditFilters = { action?: string; q?: string; from?: string; to?: string; page?: number };

export class AuditService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private base(slug: string) {
    return `/api/audit/workspaces/${slug}`;
  }

  list(slug: string, params: TAuditFilters): Promise<TAuditList> {
    return this.get(`${this.base(slug)}/logs/`, { params })
      .then((r) => r.data)
      .catch((e) => {
        throw e?.response?.data ?? e;
      });
  }

  exportUrl(slug: string, params: TAuditFilters) {
    const q = new URLSearchParams(Object.entries(params).filter(([k, v]) => v && k !== "page") as [string, string][]);
    return `${API_BASE_URL}${this.base(slug)}/logs/export/?${q.toString()}`;
  }

  getRetention(slug: string): Promise<{ retention_days: number }> {
    return this.get(`${this.base(slug)}/settings/`).then((r) => r.data);
  }

  setRetention(slug: string, retention_days: number): Promise<{ retention_days: number }> {
    return this.patch(`${this.base(slug)}/settings/`, { retention_days })
      .then((r) => r.data)
      .catch((e) => {
        throw e?.response?.data ?? e;
      });
  }

  exportUser(slug: string, userId: string) {
    return `${API_BASE_URL}${this.base(slug)}/gdpr/${userId}/export/`;
  }

  anonymise(slug: string, userId: string, confirm_email: string) {
    return this.post(`${this.base(slug)}/gdpr/${userId}/anonymise/`, { confirm_email })
      .then((r) => r.data)
      .catch((e) => {
        throw e?.response?.data ?? e;
      });
  }
}

export const auditService = new AuditService();
