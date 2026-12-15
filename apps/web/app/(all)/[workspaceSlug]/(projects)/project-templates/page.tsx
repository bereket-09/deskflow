/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { useParams } from "next/navigation";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { PageHead } from "@/components/core/page-title";
import { ProjectTemplatesSection } from "@/components/templates/project-templates-section";
import { useUserPermissions } from "@/hooks/store/user";

function ProjectTemplatesRoute() {
  const { workspaceSlug } = useParams<{ workspaceSlug: string }>();
  const { allowPermissions } = useUserPermissions();
  const isAdmin = allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.WORKSPACE);
  return (
    <>
      <PageHead title="Project templates" />
      <div className="mx-auto w-full max-w-3xl py-6">
        <ProjectTemplatesSection workspaceSlug={workspaceSlug ?? ""} canManageWorkspace={isAdmin} />
      </div>
    </>
  );
}

export default observer(ProjectTemplatesRoute);
