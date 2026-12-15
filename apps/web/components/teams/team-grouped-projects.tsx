/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import type { ReactNode } from "react";
import { observer } from "mobx-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ChevronDownOutline, ChevronRightOutline } from "@makeplane/propel/icons";
import { useTeams } from "@/services/teams.service";

type Props = {
  projectIds: string[];
  renderItem: (projectId: string, isLastChild: boolean) => ReactNode;
};

const STORAGE_KEY = "collapsedProjectTeams";

const readCollapsed = (): string[] => {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "[]") as string[];
  } catch {
    return [];
  }
};

/** Projects of the sidebar under collapsible team headings. Without teams it is the plain list. */
export const TeamGroupedProjects = observer(function TeamGroupedProjects({ projectIds, renderItem }: Props) {
  const { workspaceSlug } = useParams();
  const { data } = useTeams(workspaceSlug?.toString());
  const [collapsed, setCollapsed] = useState<string[]>(readCollapsed);

  const teams = (data?.teams ?? []).filter((team) => team.projects.some((p) => projectIds.includes(p.id)));
  const teamsLink = (
    <Link
      href={`/${workspaceSlug}/teams/`}
      className="px-2 pt-1.5 pb-0.5 text-caption-sm-regular text-tertiary hover:text-primary"
    >
      {data?.can_manage ? "Manage teams" : "Teams"}
    </Link>
  );
  if (teams.length === 0) {
    return (
      <>
        {projectIds.map((id, index) => renderItem(id, index === projectIds.length - 1))}
        {data?.can_manage && teamsLink}
      </>
    );
  }

  const toggle = (teamId: string) => {
    const next = collapsed.includes(teamId) ? collapsed.filter((id) => id !== teamId) : [...collapsed, teamId];
    setCollapsed(next);
    localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
  };

  const grouped = new Set(teams.flatMap((team) => team.projects.map((p) => p.id)));
  const loose = projectIds.filter((id) => !grouped.has(id));

  return (
    <>
      {teams.map((team) => {
        const ids = projectIds.filter((id) => team.projects.some((p) => p.id === id));
        const isOpen = !collapsed.includes(team.id);
        return (
          <div key={team.id} data-team-group={team.name} className="flex flex-col gap-px">
            <div className="group/team flex items-center gap-1 px-1 pt-2 pb-0.5 text-tertiary">
              <button
                type="button"
                onClick={() => toggle(team.id)}
                aria-expanded={isOpen}
                aria-label={`${isOpen ? "Collapse" : "Expand"} ${team.name}`}
                className="flex size-4 shrink-0 items-center justify-center rounded-sm hover:bg-layer-1-hover"
              >
                {isOpen ? <ChevronDownOutline className="size-3" /> : <ChevronRightOutline className="size-3" />}
              </button>
              <Link
                href={`/${workspaceSlug}/teams/${team.id}/`}
                className="truncate text-caption-sm-medium tracking-wide uppercase hover:text-primary"
              >
                {team.name}
              </Link>
              <span className="text-caption-sm-regular">{ids.length}</span>
            </div>
            {isOpen && ids.map((id, index) => renderItem(id, index === ids.length - 1))}
          </div>
        );
      })}
      {loose.length > 0 && (
        <div data-team-group="other" className="flex flex-col gap-px">
          <div className="px-1 pt-2 pb-0.5 text-caption-sm-medium tracking-wide text-tertiary uppercase">Other</div>
          {loose.map((id, index) => renderItem(id, index === loose.length - 1))}
        </div>
      )}
      {teamsLink}
    </>
  );
});
