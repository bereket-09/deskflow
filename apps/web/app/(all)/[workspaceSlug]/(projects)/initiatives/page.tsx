/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { useParams } from "react-router";
import { PageHead } from "@/components/core/page-title";
import { InitiativesPage } from "@/components/initiatives/initiatives-page";
import { useWorkspace } from "@/hooks/store/use-workspace";

function WorkspaceInitiativesPage() {
  const { currentWorkspace } = useWorkspace();
  const { workspaceSlug } = useParams();
  const pageTitle = currentWorkspace?.name ? `${currentWorkspace.name} - Initiatives` : undefined;
  return (
    <>
      <PageHead title={pageTitle} />
      <InitiativesPage workspaceSlug={workspaceSlug?.toString() ?? ""} />
    </>
  );
}

export default observer(WorkspaceInitiativesPage);
