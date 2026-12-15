/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { LockOutline } from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
// components
import { SidebarPropertyListItem } from "@/components/common/layout/sidebar/property-list-item";
import { MemberSelect } from "@/components/dropdowns/member/member-select";
// services
import { rolesService } from "@/services/roles.service";

type Props = { workspaceSlug: string; projectId: string; issueId: string };

const errorText = (err: unknown) => (err as { error?: string })?.error ?? "Please try again.";

/**
 * "Restricted to..." row in the work item sidebar. A restricted item is visible only to the people and custom
 * roles listed here, its creator, and admins. Hidden for people who cannot change it while nothing is restricted.
 */
export const ItemRestrictionRow = observer(function ItemRestrictionRow(props: Props) {
  const { workspaceSlug, projectId, issueId } = props;
  const key = ["ITEM_RESTRICTION", workspaceSlug, issueId];
  const { data, mutate } = useSWR(key, () => rolesService.itemRestriction(workspaceSlug, projectId, issueId), {
    revalidateOnFocus: false,
  });
  const { data: catalog } = useSWR(
    data?.can_edit ? ["ROLE_CATALOG", workspaceSlug] : null,
    () => rolesService.catalog(workspaceSlug),
    { revalidateOnFocus: false }
  );
  if (!data || (!data.restricted && !data.can_edit)) return null;

  const save = async (users: string[], roles: string[], allowInvolved: boolean = data.allow_involved ?? true) => {
    try {
      await mutate(
        rolesService.restrictItem(workspaceSlug, projectId, issueId, { users, roles, allow_involved: allowInvolved }),
        { revalidate: false }
      );
    } catch (err) {
      setToast({ type: "error", title: "Couldn't restrict the work item", message: errorText(err) });
    }
  };
  const lift = async () => {
    try {
      await mutate(rolesService.liftItemRestriction(workspaceSlug, projectId, issueId), { revalidate: false });
    } catch (err) {
      setToast({ type: "error", title: "Couldn't lift the restriction", message: errorText(err) });
    }
  };

  const userIds = data.users.map((u) => u.id);
  const roleIds = data.roles.map((r) => r.id);
  const toggleRole = (id: string) =>
    save(userIds, roleIds.includes(id) ? roleIds.filter((r) => r !== id) : [...roleIds, id]);

  if (!data.restricted)
    return (
      <SidebarPropertyListItem icon={LockOutline} label="Visibility">
        <span className="px-2 text-body-xs-regular text-secondary">
          Everyone on the board{" "}
          <button
            type="button"
            data-testid="restrict-item"
            className="text-accent-primary hover:underline"
            onClick={() => save([], [])}
          >
            Restrict…
          </button>
        </span>
      </SidebarPropertyListItem>
    );

  return (
    <SidebarPropertyListItem icon={LockOutline} label="Restricted to">
      <div className="flex w-full flex-col items-start gap-1" data-testid="item-restricted">
        {data.can_edit ? (
          <MemberSelect
            multiple
            value={userIds}
            onChange={(ids) => save(ids, roleIds)}
            projectId={projectId}
            placeholder="Admins and creator only"
            variant="select-ghost-md"
            multipleLabel={(count) => `${count} people`}
          />
        ) : (
          <span className="px-2 text-body-xs-regular text-secondary">
            {data.users.map((u) => u.display_name).join(", ") || "Admins and creator only"}
          </span>
        )}
        {(catalog?.roles ?? []).length > 0 && data.can_edit && (
          <div className="flex flex-wrap gap-x-3 gap-y-0.5 px-2">
            {(catalog?.roles ?? []).map((r) => (
              <label key={r.id} className="flex cursor-pointer items-center gap-1 text-body-xs-regular text-secondary">
                <input type="checkbox" checked={roleIds.includes(r.id)} onChange={() => toggleRole(r.id)} />
                {r.name}
              </label>
            ))}
          </div>
        )}
        {data.can_edit && (
          <label className="flex cursor-pointer items-center gap-1 px-2 text-body-xs-regular text-secondary">
            <input
              type="checkbox"
              data-testid="restriction-involved"
              checked={data.allow_involved ?? true}
              onChange={(e) => save(userIds, roleIds, e.target.checked)}
            />
            Assignees and reporter can see
          </label>
        )}
        {!data.can_edit && data.roles.length > 0 && (
          <span className="px-2 text-body-xs-regular text-secondary">
            Roles: {data.roles.map((r) => r.name).join(", ")}
          </span>
        )}
        {data.can_edit && (
          <button type="button" className="px-2 text-12 text-accent-primary hover:underline" onClick={lift}>
            Lift restriction
          </button>
        )}
      </div>
    </SidebarPropertyListItem>
  );
});
