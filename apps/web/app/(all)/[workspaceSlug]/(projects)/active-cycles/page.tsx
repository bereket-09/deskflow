/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { useParams } from "react-router";
// components
import { PageHead } from "@/components/core/page-title";
// hooks
import { useWorkspace } from "@/hooks/store/use-workspace";
// local imports
import { ActiveSprintsPage } from "@/components/active-cycles/active-sprints-page";

function WorkspaceActiveCyclesPage() {
  const { currentWorkspace } = useWorkspace();
  const { workspaceSlug } = useParams();
  // derived values
  const pageTitle = currentWorkspace?.name ? `${currentWorkspace?.name} - Active sprints` : undefined;

  return (
    <>
      <PageHead title={pageTitle} />
      <ActiveSprintsPage workspaceSlug={workspaceSlug?.toString() ?? ""} />
    </>
  );
}

export default observer(WorkspaceActiveCyclesPage);
