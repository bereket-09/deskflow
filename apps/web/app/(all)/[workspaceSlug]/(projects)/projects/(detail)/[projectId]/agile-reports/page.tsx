/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { useParams } from "next/navigation";
import { CyclesOutline } from "@makeplane/propel/icons";
import { Breadcrumbs } from "@plane/blocks/breadcrumb";
import { Header } from "@plane/blocks/layout";
import { ReportsPage } from "@/components/agile-reports";
import { CommonProjectBreadcrumbs } from "@/components/breadcrumbs/common";
import { useProjectCrumbProps } from "@/components/breadcrumbs/use-project-crumb-props";
import { BreadcrumbLink } from "@/components/common/breadcrumb-link";
import { AppHeader } from "@/components/core/app-header";
import { ContentWrapper } from "@/components/core/content-wrapper";
import { PageHead } from "@/components/core/page-title";
import { useProject } from "@/hooks/store/use-project";

const ProjectAgileReportsHeader = observer(function ProjectAgileReportsHeader() {
  const { workspaceSlug, projectId } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const pid = projectId?.toString() ?? "";
  const projectCrumb = useProjectCrumbProps(slug, pid);
  const { currentProjectDetails, loader } = useProject();

  return (
    <Header>
      <Header.LeftItem>
        <Breadcrumbs isLoading={loader === "init-loader"}>
          <CommonProjectBreadcrumbs workspaceSlug={slug} projectId={pid} {...projectCrumb} />
          <Breadcrumbs.Item
            component={
              <BreadcrumbLink
                label="Reports"
                href={`/${slug}/projects/${currentProjectDetails?.id ?? pid}/agile-reports/`}
                icon={<CyclesOutline className="h-4 w-4 text-tertiary" />}
                isLast
              />
            }
            isLast
          />
        </Breadcrumbs>
      </Header.LeftItem>
    </Header>
  );
});

function ProjectAgileReportsPage() {
  const { workspaceSlug, projectId } = useParams();
  const { getProjectById } = useProject();
  const pid = projectId?.toString() ?? "";
  const project = getProjectById(pid);
  const pageTitle = project?.name ? `${project.name} - Reports` : "Reports";

  return (
    <>
      <PageHead title={pageTitle} />
      <AppHeader header={<ProjectAgileReportsHeader />} />
      <ContentWrapper>
        <ReportsPage workspaceSlug={workspaceSlug?.toString()} projectId={pid} />
      </ContentWrapper>
    </>
  );
}

export default observer(ProjectAgileReportsPage);
