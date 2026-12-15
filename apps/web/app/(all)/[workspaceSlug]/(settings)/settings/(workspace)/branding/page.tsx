/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { NotAuthorizedView } from "@/components/auth-screens/not-authorized-view";
import { BrandingStudio } from "@/components/branding/branding-studio";
import { PageHead } from "@/components/core/page-title";
import { SettingsContentWrapper } from "@/components/settings/content-wrapper";
import { SettingsHeading } from "@/components/settings/heading";
import { useWorkspace } from "@/hooks/store/use-workspace";
import { useUserPermissions } from "@/hooks/store/user";
import type { Route } from "./+types/page";

function BrandingPage({ params }: Route.ComponentProps) {
  const { workspaceSlug } = params;
  const { workspaceUserInfo, allowPermissions } = useUserPermissions();
  const { currentWorkspace } = useWorkspace();
  const isAdmin = allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.WORKSPACE);

  if (workspaceUserInfo && !isAdmin) return <NotAuthorizedView section="settings" className="h-auto" />;

  return (
    <SettingsContentWrapper hugging>
      <PageHead title={currentWorkspace?.name ? `${currentWorkspace.name} - Branding` : undefined} />
      <SettingsHeading
        title="Branding"
        description="Make the app yours: name, logo, colours, fonts, corners, spacing, sidebar and the sign-in page. Keep up to five looks and switch between them in one click."
      />
      <div className="mt-6">
        <BrandingStudio slug={workspaceSlug} />
      </div>
    </SettingsContentWrapper>
  );
}

export default observer(BrandingPage);
