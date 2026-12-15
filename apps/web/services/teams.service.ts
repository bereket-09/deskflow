/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import useSWR from "swr";
import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TTeamProject = { id: string; identifier: string; name: string };

export type TTeam = {
  id: string;
  name: string;
  description: string;
  sort_order: number;
  projects: TTeamProject[];
  jql: string;
};

export type TTeamsResponse = {
  teams: TTeam[];
  ungrouped_projects: TTeamProject[];
  can_manage: boolean;
};

const unwrap = <T>(p: Promise<{ data: T }>): Promise<T> =>
  p
    .then((res) => res.data)
    .catch((err) => {
      throw err?.response?.data ?? err;
    });

export class TeamsService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private base(slug: string) {
    return `/api/teams/workspaces/${slug}/teams/`;
  }

  list(slug: string) {
    return unwrap<TTeamsResponse>(this.get(this.base(slug)));
  }

  retrieve(slug: string, teamId: string) {
    return unwrap<TTeam>(this.get(`${this.base(slug)}${teamId}/`));
  }

  create(slug: string, data: { name: string; description?: string; project_ids: string[] }) {
    return unwrap<TTeam>(this.post(this.base(slug), data));
  }

  update(slug: string, teamId: string, data: { name?: string; description?: string; project_ids?: string[] }) {
    return unwrap<TTeam>(this.patch(`${this.base(slug)}${teamId}/`, data));
  }

  remove(slug: string, teamId: string) {
    return unwrap<void>(this.delete(`${this.base(slug)}${teamId}/`));
  }
}

export const teamsService = new TeamsService();

export const teamsKey = (slug: string) => `TEAMS_${slug}`;

/** Teams of a workspace as the caller sees them (only through boards they belong to). */
export function useTeams(slug?: string) {
  return useSWR(slug ? teamsKey(slug) : null, () => teamsService.list(slug as string), {
    revalidateOnFocus: false,
    shouldRetryOnError: false,
  });
}
