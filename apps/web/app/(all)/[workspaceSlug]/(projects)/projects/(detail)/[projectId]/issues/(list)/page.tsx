/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
// i18n
import { useTranslation } from "@plane/i18n";
// components
import { PageHead } from "@/components/core/page-title";
import { SectionsRoot } from "@/components/agile/sections-root";
import { useWorkItemsView } from "@/components/agile/work-items-view-switch";
import { ProjectLayoutRoot } from "@/components/issues/issue-layouts/roots/project-layout-root";
// hooks
import { useProject } from "@/hooks/store/use-project";
import type { Route } from "./+types/page";

function ProjectIssuesPage({ params }: Route.ComponentProps) {
  const { workspaceSlug, projectId } = params;
  const { view } = useWorkItemsView();
  // i18n
  const { t } = useTranslation();
  // store
  const { getProjectById } = useProject();

  // derived values
  const project = getProjectById(projectId);
  const pageTitle = project?.name ? `${project?.name} - ${t("issue.label", { count: 2 })}` : undefined; // Count is for pluralization

  return (
    <>
      <PageHead title={pageTitle} />
      {view === "sections" ? (
        <div className="h-full w-full overflow-y-auto">
          <SectionsRoot workspaceSlug={workspaceSlug} projectId={projectId} />
        </div>
      ) : (
        <div className="h-full w-full">
          <ProjectLayoutRoot />
        </div>
      )}
    </>
  );
}

export default observer(ProjectIssuesPage);
