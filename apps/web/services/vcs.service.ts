/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TVcsProvider = "github" | "gitlab";

export type TVcsConnection = {
  id: string;
  provider: TVcsProvider;
  name: string;
  base_url: string;
  move_on_merge: boolean;
  is_active: boolean;
  webhook_path: string;
  webhook_url: string;
  last_delivery_at: string | null;
  last_status: string;
  last_event: string;
  last_error: string;
  created_at: string;
  /** Only present in the create and rotate responses: shown once. */
  secret?: string;
};

export type TVcsLink = {
  id: string;
  kind: "branch" | "commit" | "pull_request";
  provider: TVcsProvider;
  repo: string;
  ref: string;
  title: string;
  author: string;
  state: string;
  url: string;
  occurred_at: string | null;
};

export type TVcsIssueLinks = {
  branches: TVcsLink[];
  commits: TVcsLink[];
  pull_requests: TVcsLink[];
  counts: { branches: number; commits: number; pull_requests: number };
};

const fail = (e: { response?: { data?: unknown } }) => {
  throw e?.response?.data ?? e;
};

export class VcsService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private base(slug: string) {
    return `/api/vcs/workspaces/${slug}`;
  }

  list(slug: string): Promise<TVcsConnection[]> {
    return this.get(`${this.base(slug)}/connections/`)
      .then((r) => r.data)
      .catch(fail);
  }

  create(
    slug: string,
    data: { provider: TVcsProvider; name: string; base_url?: string; move_on_merge?: boolean }
  ): Promise<TVcsConnection> {
    return this.post(`${this.base(slug)}/connections/`, data)
      .then((r) => r.data)
      .catch(fail);
  }

  update(
    slug: string,
    id: string,
    data: Partial<Pick<TVcsConnection, "name" | "base_url" | "move_on_merge" | "is_active">>
  ) {
    return this.patch(`${this.base(slug)}/connections/${id}/`, data)
      .then((r) => r.data as TVcsConnection)
      .catch(fail);
  }

  rotateSecret(slug: string, id: string): Promise<TVcsConnection> {
    return this.post(`${this.base(slug)}/connections/${id}/rotate-secret/`, {})
      .then((r) => r.data)
      .catch(fail);
  }

  remove(slug: string, id: string): Promise<void> {
    return this.delete(`${this.base(slug)}/connections/${id}/`)
      .then(() => undefined)
      .catch(fail);
  }

  issueLinks(slug: string, issueId: string): Promise<TVcsIssueLinks> {
    return this.get(`${this.base(slug)}/issues/${issueId}/links/`)
      .then((r) => r.data)
      .catch(fail);
  }
}

export const vcsService = new VcsService();
