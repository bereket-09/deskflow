/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { Button } from "@makeplane/propel/components/button";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { NotAuthorizedView } from "@/components/auth-screens/not-authorized-view";
import { PageHead } from "@/components/core/page-title";
import { BuiltinFieldRules } from "@/components/roles/builtin-field-rules";
import { RoleEditor } from "@/components/roles/role-editor";
import { SettingsContentWrapper } from "@/components/settings/content-wrapper";
import { SettingsHeading } from "@/components/settings/heading";
// hooks
import { useUserPermissions } from "@/hooks/store/user";
import { useWorkspace } from "@/hooks/store/use-workspace";
// services
import { rolesService } from "@/services/roles.service";
// local
import type { Route } from "./+types/page";

const NEW = "new";

function RolesPage({ params }: Route.ComponentProps) {
  const { workspaceSlug } = params;
  const { workspaceUserInfo, allowPermissions } = useUserPermissions();
  const { currentWorkspace } = useWorkspace();
  const isAdmin = allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.WORKSPACE);
  const [selected, setSelected] = useState<string | null>(null);

  const { data: catalog, mutate } = useSWR(isAdmin ? ["ROLES", workspaceSlug] : null, () =>
    rolesService.catalog(workspaceSlug)
  );

  if (workspaceUserInfo && !isAdmin) return <NotAuthorizedView section="settings" className="h-auto" />;

  const selectedRole = catalog?.roles.find((r) => r.id === selected) ?? null;

  return (
    <SettingsContentWrapper hugging>
      <PageHead title={currentWorkspace?.name ? `${currentWorkspace.name} - Roles` : undefined} />
      <SettingsHeading
        title="Roles"
        description="Decide what people can do on a board beyond Admin, Member and Guest. Give a role to someone from a project's members settings."
        control={
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            label="Create role"
            onClick={() => setSelected(NEW)}
            disabled={selected === NEW}
          />
        }
      />
      {catalog && (
        <div className="mt-4 flex flex-col">
          <div className="grid grid-cols-[220px_1fr_90px_90px] gap-3 border-b border-subtle pb-2 text-body-xs-medium text-tertiary">
            <span>Role</span>
            <span>Description</span>
            <span>Works like</span>
            <span className="text-right">People</span>
          </div>
          {catalog.builtin.map((b) => {
            // Admins are never restricted; Member and Guest take workspace-wide field rules
            const editable = b.base_role === 15 || b.base_role === 5;
            const ruleCount = Object.keys(catalog.builtin_field_rules?.[String(b.base_role)] ?? {}).length;
            const key = `builtin-${b.base_role}`;
            return (
              <div key={b.base_role} className="border-b border-subtle">
                <button
                  type="button"
                  disabled={!editable}
                  data-testid={editable ? `builtin-${b.base_role === 5 ? "guest" : "member"}-row` : undefined}
                  onClick={() => setSelected(selected === key ? null : key)}
                  className="grid w-full grid-cols-[220px_1fr_90px_90px] gap-3 py-2 text-left text-body-xs-regular text-tertiary enabled:hover:bg-layer-1"
                >
                  <span>{b.name}</span>
                  <span>
                    Built in. {b.permissions.length} of {catalog.permissions.length} permissions.
                    {ruleCount > 0 ? ` ${ruleCount} restricted ${ruleCount === 1 ? "field" : "fields"}.` : ""}
                  </span>
                  <span />
                  <span />
                </button>
                {selected === key && (
                  <BuiltinFieldRules
                    workspaceSlug={workspaceSlug}
                    catalog={catalog}
                    baseRole={b.base_role}
                    onSaved={async () => {
                      await mutate();
                      setSelected(null);
                    }}
                    onCancel={() => setSelected(null)}
                  />
                )}
              </div>
            );
          })}
          {catalog.roles.map((r) => (
            <div key={r.id} className="border-b border-subtle">
              <button
                type="button"
                onClick={() => setSelected(selected === r.id ? null : r.id)}
                className="grid w-full grid-cols-[220px_1fr_90px_90px] gap-3 py-2 text-left text-body-xs-regular hover:bg-layer-1"
              >
                <span className="truncate text-primary">{r.name}</span>
                <span className="truncate text-secondary">
                  {r.description || `${r.permissions.length} permissions`}
                </span>
                <span className="text-secondary">{r.base_role === 15 ? "Member" : "Guest"}</span>
                <span className="text-right text-secondary tabular-nums">{r.member_count}</span>
              </button>
              {selected === r.id && (
                <RoleEditor
                  workspaceSlug={workspaceSlug}
                  catalog={catalog}
                  role={selectedRole}
                  onSaved={async () => {
                    await mutate();
                    setSelected(null);
                  }}
                  onDeleted={async () => {
                    await mutate();
                    setSelected(null);
                  }}
                  onCancel={() => setSelected(null)}
                />
              )}
            </div>
          ))}
          {selected === NEW && (
            <div className="border-b border-subtle">
              <RoleEditor
                workspaceSlug={workspaceSlug}
                catalog={catalog}
                // oxlint-disable-next-line jsx_a11y/aria-role -- `role` is the RoleEditor prop (a custom role object), not an ARIA role
                role={null}
                onSaved={async () => {
                  await mutate();
                  setSelected(null);
                }}
                onDeleted={() => setSelected(null)}
                onCancel={() => setSelected(null)}
              />
            </div>
          )}
          {catalog.roles.length === 0 && selected !== NEW && (
            <p className="py-6 text-body-xs-regular text-tertiary">
              No custom roles yet. Create one to limit or widen what a person can do on a board.
            </p>
          )}
        </div>
      )}
    </SettingsContentWrapper>
  );
}

export default observer(RolesPage);
