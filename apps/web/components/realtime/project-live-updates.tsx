/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useProjectLiveUpdates } from "@/hooks/use-project-live-updates";

type Props = {
  workspaceSlug: string;
  projectId: string;
};

/** Mount once per project: changes made by other people show up without a refresh. Renders nothing. */
export function ProjectLiveUpdates({ workspaceSlug, projectId }: Props) {
  useProjectLiveUpdates(workspaceSlug, projectId);
  return null;
}
