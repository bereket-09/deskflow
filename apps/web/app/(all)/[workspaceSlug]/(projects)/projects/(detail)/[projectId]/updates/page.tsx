/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { useParams } from "next/navigation";
import { UpdatesOutline } from "@makeplane/propel/icons";
import { Breadcrumbs } from "@plane/blocks/breadcrumb";
import { Header } from "@plane/blocks/layout";
import { ProjectUpdatesPage } from "@/components/initiatives/project-updates";
import { CommonProjectBreadcrumbs } from "@/components/breadcrumbs/common";
import { useProjectCrumbProps } from "@/components/breadcrumbs/use-project-crumb-props";
import { BreadcrumbLink } from "@/components/common/breadcrumb-link";
import { AppHeader } from "@/components/core/app-header";
import { ContentWrapper } from "@/components/core/content-wrapper";
import { PageHead } from "@/components/core/page-title";
import { useProject } from "@/hooks/store/use-project";

const ProjectUpdatesHeader = observer(function ProjectUpdatesHeader() {
  const { workspaceSlug, projectId } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const pid = projectId?.toString() ?? "";
  const projectCrumb = useProjectCrumbProps(slug, pid);
  const { loader } = useProject();

  return (
    <Header>
      <Header.LeftItem>
        <Breadcrumbs isLoading={loader === "init-loader"}>
          <CommonProjectBreadcrumbs workspaceSlug={slug} projectId={pid} {...projectCrumb} />
          <Breadcrumbs.Item
            component={
              <BreadcrumbLink
                label="Updates"
                href={`/${slug}/projects/${pid}/updates/`}
                icon={<UpdatesOutline className="h-4 w-4 text-tertiary" />}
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

function ProjectProjectUpdatesPage() {
  const { workspaceSlug, projectId } = useParams();
  const { getProjectById } = useProject();
  const pid = projectId?.toString() ?? "";
  const project = getProjectById(pid);
  const pageTitle = project?.name ? `${project.name} - Updates` : "Updates";

  return (
    <>
      <PageHead title={pageTitle} />
      <AppHeader header={<ProjectUpdatesHeader />} />
      <ContentWrapper className="p-0">
        <ProjectUpdatesPage workspaceSlug={workspaceSlug?.toString() ?? ""} projectId={pid} />
      </ContentWrapper>
    </>
  );
}

export default observer(ProjectProjectUpdatesPage);
