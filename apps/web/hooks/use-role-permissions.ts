/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useParams } from "next/navigation";
import useSWR from "swr";
import type { IIssueDisplayProperties } from "@plane/types";
// services
import { rolesService } from "@/services/roles.service";

/**
 * What the signed-in person may do in a project under a custom role.
 * People on the built-in Admin/Member/Guest roles are never restricted here (the server and the usual role
 * checks decide), so `can` only returns false for someone whose custom role lacks the permission.
 */
export const useRolePermissions = (workspaceSlug?: string, projectId?: string) => {
  const { data } = useSWR(
    workspaceSlug && projectId ? ["MY_ROLE_PERMISSIONS", workspaceSlug, projectId] : null,
    () => rolesService.myPermissions(workspaceSlug as string, projectId as string),
    { revalidateOnFocus: false }
  );
  const custom = !!data && !data.role.builtin;
  const can = (permission: string) => !custom || data.permissions.includes(permission);
  /** True only when a custom role explicitly grants it (to widen what a Member can do). */
  const has = (permission: string) => custom && data.permissions.includes(permission);
  /**
   * Restricted fields for this person: "readonly" (shown, not editable), "hidden" (not shown) or undefined. The
   * server works these out: a custom role's own rules, else the workspace rules for the built-in Member or Guest
   * role (Roles page); admins get none.
   */
  const fieldMode = (field: string): "readonly" | "hidden" | undefined => data?.fields?.[field];
  return { can, has, fieldMode, roleName: data?.role.name, isCustom: custom };
};

// Which display properties, group-by values and sort keys show a restricted field, per field rule key.
const DISPLAY_KEYS_BY_FIELD: Record<string, string[]> = {
  priority: ["priority"],
  story_points: ["estimate"],
  dates: ["start_date", "due_date"],
  assignees: ["assignee"],
  labels: ["labels"],
};
const GROUP_KEYS_BY_FIELD: Record<string, string[]> = {
  priority: ["priority"],
  dates: ["target_date", "start_date"],
  assignees: ["assignees"],
  labels: ["labels"],
};
const ORDER_KEYS_BY_FIELD: Record<string, string[]> = {
  priority: ["priority"],
  story_points: ["estimate_point__key"],
  dates: ["start_date", "target_date"],
  assignees: ["assignees__first_name"],
  labels: ["labels__name"],
};

/**
 * Columns and properties a field rule hides from the signed-in person in a project: the one passed in (a row's own
 * project, so workspace-wide lists mask per row), else the one in the route.
 * `maskProperties` returns the display properties with every hidden field switched off, so list, board,
 * spreadsheet and gantt layouts stop showing it; the Display menu uses the key lists to stop offering it.
 */
export const useHiddenFieldColumns = (rowProjectId?: string | null) => {
  const { workspaceSlug, projectId } = useParams();
  const { fieldMode } = useRolePermissions(workspaceSlug?.toString(), rowProjectId || projectId?.toString());
  const hiddenFields = Object.keys(DISPLAY_KEYS_BY_FIELD).filter((field) => fieldMode(field) === "hidden");
  const collect = (map: Record<string, string[]>) => hiddenFields.flatMap((field) => map[field] ?? []);
  const propertyKeys = collect(DISPLAY_KEYS_BY_FIELD);
  const groupKeys = collect(GROUP_KEYS_BY_FIELD);
  const orderKeys = collect(ORDER_KEYS_BY_FIELD);
  const maskProperties = (properties: IIssueDisplayProperties): IIssueDisplayProperties => {
    if (propertyKeys.length === 0) return properties;
    const masked = { ...properties } as Record<string, boolean>;
    propertyKeys.forEach((key) => {
      if (key in masked) masked[key] = false;
    });
    return masked as unknown as IIssueDisplayProperties;
  };
  return { hasHidden: hiddenFields.length > 0, propertyKeys, groupKeys, orderKeys, maskProperties };
};
