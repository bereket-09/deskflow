/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { useParams } from "next/navigation";
import { ReleaseTagOutline } from "@makeplane/propel/icons";
import { Breadcrumbs } from "@plane/blocks/breadcrumb";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { NotAuthorizedView } from "@/components/auth-screens/not-authorized-view";
import { BreadcrumbLink } from "@/components/common/breadcrumb-link";
import { PageHead } from "@/components/core/page-title";
import { SettingsContentWrapper } from "@/components/settings/content-wrapper";
import { SettingsPageHeader } from "@/components/settings/page-header";
import { ReleasesSettings } from "@/components/workitems-admin";
import { useProject } from "@/hooks/store/use-project";
import { useRolePermissions } from "@/hooks/use-role-permissions";
import { useUserPermissions } from "@/hooks/store/user";

function ReleasesSettingsPage() {
  const { workspaceSlug, projectId } = useParams<{ workspaceSlug: string; projectId: string }>();
  const { currentProjectDetails } = useProject();
  const { workspaceUserInfo, allowPermissions } = useUserPermissions();

  const pageTitle = currentProjectDetails?.name ? `${currentProjectDetails.name} - Releases` : "Releases";
  const canPerformProjectMemberActions = allowPermissions(
    [EUserPermissions.ADMIN, EUserPermissions.MEMBER],
    EUserPermissionsLevel.PROJECT
  );
  const roleAccess = useRolePermissions(workspaceSlug?.toString(), projectId?.toString());
  const isAdmin =
    allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.PROJECT) || roleAccess.has("manage_versions");

  if (workspaceUserInfo && !canPerformProjectMemberActions) {
    return <NotAuthorizedView section="settings" isProjectView className="h-auto" />;
  }

  return (
    <SettingsContentWrapper
      header={
        <SettingsPageHeader
          leftItem={
            <div className="flex items-center gap-2">
              <Breadcrumbs>
                <Breadcrumbs.Item
                  component={
                    <BreadcrumbLink label="Releases" icon={<ReleaseTagOutline className="size-4 text-tertiary" />} />
                  }
                />
              </Breadcrumbs>
            </div>
          }
        />
      }
    >
      <PageHead title={pageTitle} />
      <ReleasesSettings
        workspaceSlug={workspaceSlug?.toString() ?? ""}
        projectId={projectId?.toString() ?? ""}
        isAdmin={isAdmin}
      />
    </SettingsContentWrapper>
  );
}

export default observer(ReleasesSettingsPage);
