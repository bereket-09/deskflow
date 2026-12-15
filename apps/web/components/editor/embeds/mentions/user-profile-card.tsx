/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { Link } from "react-router";
import useSWR from "swr";
// plane imports
import { Avatar } from "@makeplane/propel/components/avatar";
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@makeplane/propel/components/menu";
import { MoreHorizontalOutline } from "@makeplane/propel/icons";
import { getFileURL, renderFormattedDate } from "@plane/utils";
// components
import { WorkTypeIconById } from "@/components/work-types/work-type-icon-by-id";
// hooks
import { useMember } from "@/hooks/store/use-member";
// services
import { workItemsService } from "@/services/workitems.service";

type Props = {
  userId: string;
  workspaceSlug: string;
};

/** Jira's profile card: large avatar, name, View profile, a "..." menu and the person's recent work. */
export const UserProfileCard = observer(function UserProfileCard({ userId, workspaceSlug }: Props) {
  const { getUserDetails } = useMember();
  const user = getUserDetails(userId);
  const { data: recent, isLoading } = useSWR(
    ["user-recent-work", workspaceSlug, userId],
    () => workItemsService.recentWork(workspaceSlug, userId),
    { revalidateOnFocus: false, dedupingInterval: 30_000 }
  );
  if (!user) return null;

  const name = `${user.first_name} ${user.last_name}`.trim() || user.display_name;
  const profileLink = `/${workspaceSlug}/profile/${userId}`;

  return (
    <div className="w-[320px]">
      <div className="flex flex-col items-center gap-2 px-2 pt-3 pb-4">
        <div className="self-end">
          <Menu modal={false}>
            <MenuTrigger
              render={
                <IconButton
                  variant="ghost"
                  size="sm"
                  aria-label="More actions"
                  icon={<Icon icon={MoreHorizontalOutline} />}
                />
              }
            />
            <MenuContent side="bottom" align="end">
              <MenuItem
                label="Copy profile link"
                onClick={() => void navigator.clipboard?.writeText(`${window.location.origin}${profileLink}`)}
              />
              <MenuItem label="View assigned work" render={<Link to={`${profileLink}/assigned`} />} />
            </MenuContent>
          </Menu>
        </div>
        <Avatar alt={name} src={getFileURL(user.avatar_url ?? "")} size="3xl" />
        <div className="max-w-full truncate text-16 font-semibold text-primary">{name}</div>
        <Link
          to={profileLink}
          className="rounded-sm border border-strong px-3 py-1 text-body-sm-medium text-primary hover:bg-layer-1-hover"
        >
          View profile
        </Link>
      </div>
      <div className="border-t border-subtle px-3 py-2.5">
        <div className="mb-1.5 text-caption-md-medium text-tertiary">Recent work</div>
        {isLoading ? (
          <div className="py-2 text-caption-md-regular text-placeholder">Loading...</div>
        ) : recent?.results.length ? (
          <ul className="flex flex-col">
            {recent.results.map((item) => (
              <li key={item.id}>
                <Link
                  to={`/${workspaceSlug}/browse/${item.key}/`}
                  className="flex items-start gap-2 rounded-sm px-1 py-1.5 hover:bg-layer-1-hover"
                >
                  <span className="mt-0.5 flex shrink-0">
                    <WorkTypeIconById typeId={item.type_id} size={16} />
                  </span>
                  <span className="min-w-0">
                    <span className="block truncate text-body-sm-regular text-primary">{item.name}</span>
                    <span className="block text-caption-sm-regular text-tertiary">
                      {item.key} · Updated on {renderFormattedDate(item.updated_at, "d MMM yyyy")}
                    </span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <div className="py-2 text-caption-md-regular text-placeholder">No recent work</div>
        )}
        {!!recent?.results.length && (
          <Link
            to={`${profileLink}/assigned`}
            className="mt-1 inline-block px-1 text-caption-md-medium text-accent-primary hover:underline"
          >
            View all
          </Link>
        )}
      </div>
    </div>
  );
});
