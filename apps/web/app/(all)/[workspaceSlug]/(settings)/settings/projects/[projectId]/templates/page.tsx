/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { useParams } from "next/navigation";
import { Breadcrumbs } from "@plane/blocks/breadcrumb";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { NotAuthorizedView } from "@/components/auth-screens/not-authorized-view";
import { BreadcrumbLink } from "@/components/common/breadcrumb-link";
import { PageHead } from "@/components/core/page-title";
import { SettingsContentWrapper } from "@/components/settings/content-wrapper";
import { SettingsPageHeader } from "@/components/settings/page-header";
import { ProjectTemplatesSection } from "@/components/templates/project-templates-section";
import { WorkItemTemplatesSection } from "@/components/templates/work-item-templates-section";
import { useProject } from "@/hooks/store/use-project";
import { useUserPermissions } from "@/hooks/store/user";

function TemplatesSettingsPage() {
  const { workspaceSlug, projectId } = useParams<{ workspaceSlug: string; projectId: string }>();
  const { currentProjectDetails } = useProject();
  const { workspaceUserInfo, allowPermissions } = useUserPermissions();
  const isMember = allowPermissions([EUserPermissions.ADMIN, EUserPermissions.MEMBER], EUserPermissionsLevel.PROJECT);
  const isAdmin = allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.PROJECT);
  const isWorkspaceAdmin = allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.WORKSPACE);

  if (workspaceUserInfo && !isMember) {
    return <NotAuthorizedView section="settings" isProjectView className="h-auto" />;
  }

  return (
    <SettingsContentWrapper
      header={
        <SettingsPageHeader
          leftItem={
            <Breadcrumbs>
              <Breadcrumbs.Item component={<BreadcrumbLink label="Templates" />} />
            </Breadcrumbs>
          }
        />
      }
    >
      <PageHead title={currentProjectDetails?.name ? `${currentProjectDetails.name} - Templates` : "Templates"} />
      <div className="flex flex-col gap-10">
        <WorkItemTemplatesSection workspaceSlug={workspaceSlug ?? ""} projectId={projectId ?? ""} canManage={isAdmin} />
        <ProjectTemplatesSection
          workspaceSlug={workspaceSlug ?? ""}
          projectId={projectId ?? ""}
          canManageWorkspace={isWorkspaceAdmin}
          canSaveProject={isAdmin}
        />
      </div>
    </SettingsContentWrapper>
  );
}

export default observer(TemplatesSettingsPage);
