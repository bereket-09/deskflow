/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";

export type TRolePermission = { key: string; label: string; description: string; enforced: boolean };

export type TCustomRole = {
  id: string;
  name: string;
  description: string;
  base_role: 15 | 5;
  permissions: string[];
  field_rules: Record<string, TFieldMode>;
  member_count: number;
};

export type TFieldMode = "readonly" | "hidden";

export type TRoleField = { key: string; label: string };

export type TBuiltinRole = { base_role: number; name: string; permissions: string[] };

export type TRoleCatalog = {
  permissions: TRolePermission[];
  fields: TRoleField[];
  builtin: TBuiltinRole[];
  roles: TCustomRole[];
  /** Field rules of the built-in roles, by base role ("15" Member, "5" Guest). */
  builtin_field_rules?: Record<string, Record<string, TFieldMode>>;
};

export type TRoleMember = {
  user_id: string;
  display_name: string;
  email: string;
  project_id: string;
  project_name: string;
  project_identifier: string;
};

export type TRoleInput = Partial<
  Pick<TCustomRole, "name" | "description" | "base_role" | "permissions" | "field_rules">
>;

export type TMyPermissions = {
  role: { id: string | null; name: string; builtin: boolean };
  permissions: string[];
  fields?: Record<string, TFieldMode>;
};

export type TItemRestriction = {
  restricted: boolean;
  /** Assignees and the reporter keep seeing the item (default). */
  allow_involved?: boolean;
  can_edit: boolean;
  users: { id: string; display_name: string }[];
  roles: { id: string; name: string }[];
};

const unwrap = <T>(p: Promise<{ data: T }>): Promise<T> =>
  p
    .then((res) => res.data)
    .catch((err) => {
      throw err?.response?.data ?? err;
    });

export class RolesService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  catalog(slug: string): Promise<TRoleCatalog> {
    return unwrap(this.get(`/api/roles/workspaces/${slug}/`));
  }

  create(slug: string, data: TRoleInput): Promise<TCustomRole> {
    return unwrap(this.post(`/api/roles/workspaces/${slug}/`, data));
  }

  detail(slug: string, id: string): Promise<TCustomRole & { members: TRoleMember[] }> {
    return unwrap(this.get(`/api/roles/workspaces/${slug}/${id}/`));
  }

  update(slug: string, id: string, data: TRoleInput): Promise<TCustomRole> {
    return unwrap(this.patch(`/api/roles/workspaces/${slug}/${id}/`, data));
  }

  remove(slug: string, id: string): Promise<void> {
    return unwrap(this.delete(`/api/roles/workspaces/${slug}/${id}/`));
  }

  projectAssignments(slug: string, projectId: string): Promise<Record<string, { id: string; name: string }>> {
    return unwrap(this.get(`/api/roles/workspaces/${slug}/projects/${projectId}/assignments/`));
  }

  assign(slug: string, projectId: string, userId: string, roleId: string | null): Promise<{ role_id: string | null }> {
    return unwrap(
      this.put(`/api/roles/workspaces/${slug}/projects/${projectId}/members/${userId}/`, { role_id: roleId })
    );
  }

  itemRestriction(slug: string, projectId: string, issueId: string): Promise<TItemRestriction> {
    return unwrap(this.get(`/api/roles/workspaces/${slug}/projects/${projectId}/issues/${issueId}/restriction/`));
  }

  restrictItem(
    slug: string,
    projectId: string,
    issueId: string,
    data: { users: string[]; roles: string[]; allow_involved?: boolean }
  ): Promise<TItemRestriction> {
    return unwrap(this.put(`/api/roles/workspaces/${slug}/projects/${projectId}/issues/${issueId}/restriction/`, data));
  }

  liftItemRestriction(slug: string, projectId: string, issueId: string): Promise<TItemRestriction> {
    return unwrap(this.delete(`/api/roles/workspaces/${slug}/projects/${projectId}/issues/${issueId}/restriction/`));
  }

  setBuiltinFieldRules(
    slug: string,
    baseRole: number,
    fieldRules: Record<string, TFieldMode>
  ): Promise<Record<string, Record<string, TFieldMode>>> {
    return unwrap(
      this.put(`/api/roles/workspaces/${slug}/builtin-field-rules/`, { base_role: baseRole, field_rules: fieldRules })
    );
  }

  myPermissions(slug: string, projectId: string): Promise<TMyPermissions> {
    return unwrap(this.get(`/api/roles/workspaces/${slug}/projects/${projectId}/my-permissions/`));
  }
}

export const rolesService = new RolesService();
