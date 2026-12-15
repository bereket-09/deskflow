/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { useParams } from "next/navigation";
import { ReleaseTagOutline } from "@makeplane/propel/icons";
import { Breadcrumbs } from "@plane/blocks/breadcrumb";
import { Header } from "@plane/blocks/layout";
import { ReleasesPage } from "@/components/releases/releases-page";
import { CommonProjectBreadcrumbs } from "@/components/breadcrumbs/common";
import { useProjectCrumbProps } from "@/components/breadcrumbs/use-project-crumb-props";
import { BreadcrumbLink } from "@/components/common/breadcrumb-link";
import { AppHeader } from "@/components/core/app-header";
import { ContentWrapper } from "@/components/core/content-wrapper";
import { PageHead } from "@/components/core/page-title";
import { useProject } from "@/hooks/store/use-project";

const ProjectReleasesHeader = observer(function ProjectReleasesHeader() {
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
                label="Releases"
                href={`/${slug}/projects/${pid}/releases/`}
                icon={<ReleaseTagOutline className="h-4 w-4 text-tertiary" />}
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

function ProjectReleasesPage() {
  const { workspaceSlug, projectId } = useParams();
  const { getProjectById } = useProject();
  const pid = projectId?.toString() ?? "";
  const project = getProjectById(pid);
  const pageTitle = project?.name ? `${project.name} - Releases` : "Releases";

  return (
    <>
      <PageHead title={pageTitle} />
      <AppHeader header={<ProjectReleasesHeader />} />
      <ContentWrapper className="p-0">
        <ReleasesPage workspaceSlug={workspaceSlug?.toString() ?? ""} projectId={pid} />
      </ContentWrapper>
    </>
  );
}

export default observer(ProjectReleasesPage);
