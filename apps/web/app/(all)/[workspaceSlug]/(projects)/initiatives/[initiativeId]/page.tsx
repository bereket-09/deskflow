/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { useParams } from "react-router";
import { PageHead } from "@/components/core/page-title";
import { InitiativeDetailPage } from "@/components/initiatives/initiative-detail";
import { useWorkspace } from "@/hooks/store/use-workspace";

function WorkspaceInitiativeDetailRoute() {
  const { currentWorkspace } = useWorkspace();
  const { workspaceSlug, initiativeId } = useParams();
  const pageTitle = currentWorkspace?.name ? `${currentWorkspace.name} - Initiative` : undefined;
  return (
    <>
      <PageHead title={pageTitle} />
      <InitiativeDetailPage
        workspaceSlug={workspaceSlug?.toString() ?? ""}
        initiativeId={initiativeId?.toString() ?? ""}
      />
    </>
  );
}

export default observer(WorkspaceInitiativeDetailRoute);
