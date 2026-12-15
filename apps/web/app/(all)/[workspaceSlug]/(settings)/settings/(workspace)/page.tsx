/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
// plane imports
import { useTranslation } from "@plane/i18n";
// components
import { Link } from "react-router";
import { PageHead } from "@/components/core/page-title";
import { SettingsContentWrapper } from "@/components/settings/content-wrapper";
import { WorkspaceDetails } from "@/components/workspace/settings/workspace-details";
// hooks
import { useWorkspace } from "@/hooks/store/use-workspace";
// local imports
import { GeneralWorkspaceSettingsHeader } from "./header";

function GeneralWorkspaceSettingsPage() {
  // store hooks
  const { currentWorkspace } = useWorkspace();
  const { t } = useTranslation();
  // derived values
  const pageTitle = currentWorkspace?.name
    ? t("workspace_settings.page_label", { workspace: currentWorkspace.name })
    : undefined;

  return (
    <SettingsContentWrapper header={<GeneralWorkspaceSettingsHeader />}>
      <PageHead title={pageTitle} />
      <WorkspaceDetails />
      <Link
        to={`/${currentWorkspace?.slug ?? ""}/settings/branding`}
        className="mt-6 flex items-center justify-between rounded-xl border border-subtle p-4 hover:bg-layer-1"
      >
        <span className="flex flex-col gap-0.5">
          <span className="text-body-sm-medium text-primary">Branding</span>
          <span className="text-body-xs-regular text-tertiary">
            Name, logo, colours, fonts, layout and the sign-in page.
          </span>
        </span>
        <span className="text-body-sm-medium text-secondary">Open →</span>
      </Link>
    </SettingsContentWrapper>
  );
}

export default observer(GeneralWorkspaceSettingsPage);
