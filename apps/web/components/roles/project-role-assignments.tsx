/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { setToast } from "@plane/blocks/toast";
// hooks
import { useMember } from "@/hooks/store/use-member";
// services
import { rolesService } from "@/services/roles.service";
import type { IProjectMemberDetails } from "@/store/member/project/base-project-member.store";

type Props = {
  workspaceSlug: string;
  projectId: string;
  memberDetails: (IProjectMemberDetails | null)[];
};

const ADMIN = 20;

/** Role picker for a board: one row per member with the custom role they hold (or their normal Plane role). */
export const ProjectRoleAssignments = observer(function ProjectRoleAssignments(props: Props) {
  const { workspaceSlug, projectId, memberDetails } = props;
  const memberStore = useMember();
  const { data: catalog } = useSWR(["ROLES", workspaceSlug], () => rolesService.catalog(workspaceSlug));
  const { data: assignments, mutate } = useSWR(["ROLE_ASSIGNMENTS", workspaceSlug, projectId], () =>
    rolesService.projectAssignments(workspaceSlug, projectId)
  );

  if (!catalog || catalog.roles.length === 0) return null;
  const rows = memberDetails.filter((m): m is IProjectMemberDetails => !!m?.member);

  const change = async (userId: string, roleId: string) => {
    try {
      await rolesService.assign(workspaceSlug, projectId, userId, roleId || null);
      await Promise.all([mutate(), memberStore.project.fetchProjectMembers(workspaceSlug, projectId)]);
    } catch (err) {
      setToast({
        type: "error",
        title: "Couldn't change the role",
        message: (err as { error?: string })?.error ?? "Please try again.",
      });
    }
  };

  return (
    <div className="mb-4 flex flex-col">
      <div className="pb-2 text-body-xs-medium text-tertiary">Roles on this board</div>
      {rows.map((m) => {
        const isAdmin = m.original_role === ADMIN;
        return (
          <div
            key={m.member.id}
            className="flex items-center gap-3 border-b border-subtle py-1.5 text-body-xs-regular last:border-0"
          >
            <span className="min-w-0 flex-1 truncate text-primary">{m.member.display_name}</span>
            {isAdmin ? (
              <span className="w-48 text-tertiary" title="Make them a Member first to give a custom role">
                Admin
              </span>
            ) : (
              <select
                aria-label={`Role for ${m.member.display_name}`}
                className="h-7 w-48 rounded-md border border-subtle bg-surface-1 px-2 text-body-xs-regular text-primary outline-none focus:border-accent-strong"
                value={assignments?.[m.member.id]?.id ?? ""}
                onChange={(e) => void change(m.member.id, e.target.value)}
              >
                <option value="">Default (Plane role)</option>
                {catalog.roles.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </select>
            )}
          </div>
        );
      })}
    </div>
  );
});
