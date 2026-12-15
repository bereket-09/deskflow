/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { PageHead } from "@/components/core/page-title";
import { SectionsRoot } from "@/components/agile/sections-root";
import type { Route } from "./+types/page";

function ProjectSectionsPage({ params }: Route.ComponentProps) {
  return (
    <>
      <PageHead title="Custom sections" />
      <div className="h-full w-full overflow-y-auto">
        <SectionsRoot workspaceSlug={params.workspaceSlug} projectId={params.projectId} />
      </div>
    </>
  );
}

export default observer(ProjectSectionsPage);
