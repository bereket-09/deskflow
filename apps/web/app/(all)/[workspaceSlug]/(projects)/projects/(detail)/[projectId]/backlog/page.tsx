/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { PageHead } from "@/components/core/page-title";
import { BacklogRoot } from "@/components/agile/backlog-root";
import { useProject } from "@/hooks/store/use-project";
import type { Route } from "./+types/page";

function ProjectBacklogPage({ params }: Route.ComponentProps) {
  const { workspaceSlug, projectId } = params;
  const { getProjectById } = useProject();
  const project = getProjectById(projectId);
  return (
    <>
      <PageHead title={project?.name ? `${project.name} - Backlog` : "Backlog"} />
      <div className="h-full w-full">
        <BacklogRoot workspaceSlug={workspaceSlug} projectId={projectId} />
      </div>
    </>
  );
}

export default observer(ProjectBacklogPage);
