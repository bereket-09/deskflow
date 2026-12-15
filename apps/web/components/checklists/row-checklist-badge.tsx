/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useParams } from "next/navigation";
import { ChecklistBadge } from "./checklist-badge";

/** Checklist chip for list rows and board cards; reads slug and project from the route. */
export function RowChecklistBadge({ issueId }: { issueId: string }) {
  const { workspaceSlug, projectId } = useParams();
  if (!workspaceSlug || !projectId) return null;
  return <ChecklistBadge workspaceSlug={workspaceSlug.toString()} projectId={projectId.toString()} issueId={issueId} />;
}
