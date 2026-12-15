/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { useParams } from "next/navigation";
import { Link } from "react-router";
// components
import { StatusLozenge } from "@/components/common/status-lozenge";
import { WorkTypeIconById } from "@/components/work-types/work-type-icon-by-id";
// local imports
import { useWorkItemLink } from "./use-work-item-links";

type Props = {
  /** The ticket key, e.g. CTM-34. */
  workItemKey: string;
};

/**
 * A ticket key in a description or comment, as Jira's smart link: type icon, key, live title and
 * status lozenge. Falls back to the plain key while loading, and when the item is gone or hidden.
 */
export const EditorWorkItemSmartLink = observer(function EditorWorkItemSmartLink({ workItemKey }: Props) {
  const { workspaceSlug } = useParams();
  const { data: item, isLoading } = useWorkItemLink(workspaceSlug?.toString(), workItemKey);

  if (!item) {
    return <span className={isLoading ? "text-tertiary" : undefined}>{workItemKey}</span>;
  }

  return (
    <Link
      to={`/${workspaceSlug}/browse/${item.key}/`}
      title={`${item.key} ${item.name}`}
      className="not-prose inline-flex max-w-full items-center gap-1 rounded-sm px-0.5 align-bottom text-body-sm-regular text-primary no-underline hover:bg-layer-1-hover"
    >
      <span className="flex shrink-0 items-center">
        <WorkTypeIconById typeId={item.type_id} size={16} />
      </span>
      <span className="shrink-0 text-accent-primary hover:underline">{item.key}</span>
      <span className="min-w-0 truncate">{item.name}</span>
      {item.state && <StatusLozenge name={item.state.name} group={item.state.group} size="sm" />}
    </Link>
  );
});
