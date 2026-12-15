/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TInviteKind = "customer" | "staff";

export type TBoardInviteResult = {
  email: string;
  status: "invited" | "added" | "already";
  boards: string[];
  invite_link?: string;
};

export type TPendingBoardInvite = {
  email: string;
  kind: TInviteKind;
  boards: { id: string; identifier: string; name: string }[];
  invited_at: string;
  invite_id: string | null;
};

const unwrap = <T>(p: Promise<{ data: T }>): Promise<T> =>
  p
    .then((res) => res.data)
    .catch((err) => {
      throw err?.response?.data ?? err;
    });

export class AccessService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  /** Invite people by e-mail to one or more boards in one step. */
  inviteToBoards(
    slug: string,
    payload: { emails: string[]; kind: TInviteKind; project_ids: string[] }
  ): Promise<{ results: TBoardInviteResult[] }> {
    return unwrap(this.post(`/api/access/workspaces/${slug}/board-invites/`, payload));
  }

  pending(slug: string, projectId?: string): Promise<{ results: TPendingBoardInvite[] }> {
    return unwrap(
      this.get(`/api/access/workspaces/${slug}/board-invites/`, projectId ? { params: { project_id: projectId } } : {})
    );
  }

  withdraw(slug: string, email: string, projectId?: string): Promise<void> {
    return unwrap(
      this.delete(`/api/access/workspaces/${slug}/board-invites/`, undefined, {
        params: { email, ...(projectId ? { project_id: projectId } : {}) },
      })
    );
  }
}

export const accessService = new AccessService();
