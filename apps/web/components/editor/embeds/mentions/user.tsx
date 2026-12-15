/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { useParams } from "next/navigation";
// plane imports
import { Avatar } from "@makeplane/propel/components/avatar";
import { Popover, PopoverContent, PopoverTrigger } from "@makeplane/propel/components/popover";
import { cn, getFileURL } from "@plane/utils";
// hooks
import { useMember } from "@/hooks/store/use-member";
import { useUser } from "@/hooks/store/user";
// local imports
import { UserProfileCard } from "./user-profile-card";

type Props = {
  id: string;
};

/** An @mention: the person's avatar (initials when there is no picture) and name; click opens their card. */
export const EditorUserMention = observer(function EditorUserMention(props: Props) {
  const { id } = props;
  const { workspaceSlug } = useParams();
  // store hooks
  const { data: currentUser } = useUser();
  const { getUserDetails } = useMember();
  // derived values
  const userDetails = getUserDetails(id);

  if (!userDetails) {
    return (
      <span className="not-prose inline rounded-sm bg-layer-1 px-1 py-0.5 text-tertiary no-underline">
        @suspended user
      </span>
    );
  }

  const name = userDetails.display_name || `${userDetails.first_name} ${userDetails.last_name}`.trim();

  return (
    <Popover>
      <PopoverTrigger
        nativeButton={false}
        render={
          <span
            // oxlint-disable-next-line jsx_a11y/prefer-tag-over-role -- inline mention chip inside editor content; a native button would break inline layout
            role="button"
            tabIndex={0}
            className={cn(
              "not-prose inline-flex cursor-pointer items-center gap-1 rounded-full py-px pr-2 pl-px align-bottom text-body-sm-medium no-underline",
              id === currentUser?.id
                ? "bg-label-yellow-bg text-label-yellow-text"
                : "bg-accent-subtle text-accent-primary hover:bg-accent-subtle-active"
            )}
          >
            <Avatar
              alt={name}
              fallback={name?.[0]?.toUpperCase()}
              src={getFileURL(userDetails.avatar_url ?? "")}
              size="2xs"
            />
            <span>{name}</span>
          </span>
        }
      />
      <PopoverContent variant="rich" side="bottom" align="start" sideOffset={6}>
        <UserProfileCard userId={id} workspaceSlug={workspaceSlug?.toString() ?? ""} />
      </PopoverContent>
    </Popover>
  );
});
