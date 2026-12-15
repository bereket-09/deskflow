/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { layout, route } from "@react-router/dev/routes";
import type { RouteConfigEntry } from "@react-router/dev/routes";

const P = "./(all)/[workspaceSlug]/(projects)";
const S = "./(all)/[workspaceSlug]/(settings)";
const PS = `${S}/settings/projects/[projectId]`;
const PROJECT = `${P}/projects/(detail)/[projectId]`;

/**
 * Fork additions. The layout chain mirrors core.ts so mergeRoutes nests these
 * pages inside the normal workspace shell (sidebar, auth, workspace loading).
 */
export const extendedRoutes: RouteConfigEntry[] = [
  // Public status page: signed-out, read-only, no workspace shell.
  route("status/:workspaceSlug", "./(all)/status/[workspaceSlug]/page.tsx"),
  // Client portal: any signed-in user with a support contact; no workspace shell needed.
  layout("./(all)/layout.tsx", [route("portal", "./(all)/portal/page.tsx")]),
  layout("./(all)/layout.tsx", [
    layout("./(all)/[workspaceSlug]/layout.tsx", [
      layout(`${S}/layout.tsx`, [
        layout(`${S}/settings/(workspace)/layout.tsx`, [
          route(":workspaceSlug/settings/audit-log", `${S}/settings/(workspace)/audit-log/page.tsx`),
          route(":workspaceSlug/settings/github-gitlab", `${S}/settings/(workspace)/github-gitlab/page.tsx`),
          route(":workspaceSlug/settings/roles", `${S}/settings/(workspace)/roles/page.tsx`),
          route(":workspaceSlug/settings/branding", `${S}/settings/(workspace)/branding/page.tsx`),
        ]),
        layout(`${S}/settings/projects/layout.tsx`, [
          layout(`${PS}/layout.tsx`, [
            route(":workspaceSlug/settings/projects/:projectId/work-types", `${PS}/work-types/page.tsx`),
            route(":workspaceSlug/settings/projects/:projectId/releases", `${PS}/releases/page.tsx`),
            route(":workspaceSlug/settings/projects/:projectId/components", `${PS}/components/page.tsx`),
            route(":workspaceSlug/settings/projects/:projectId/fields", `${PS}/fields/page.tsx`),
            route(":workspaceSlug/settings/projects/:projectId/workflow", `${PS}/workflow/page.tsx`),
            route(":workspaceSlug/settings/projects/:projectId/templates", `${PS}/templates/page.tsx`),
            route(":workspaceSlug/settings/projects/:projectId/recurring", `${PS}/recurring/page.tsx`),
          ]),
        ]),
      ]),
      layout(`${P}/layout.tsx`, [
        route(":workspaceSlug/initiatives", `${P}/initiatives/page.tsx`),
        route(":workspaceSlug/initiatives/:initiativeId", `${P}/initiatives/[initiativeId]/page.tsx`),
        layout(`${P}/support/layout.tsx`, [
          route(":workspaceSlug/support", `${P}/support/page.tsx`),
          route(":workspaceSlug/support/customers", `${P}/support/customers/page.tsx`),
          route(":workspaceSlug/support/customers/:customerId", `${P}/support/customers/[customerId]/page.tsx`),
          route(":workspaceSlug/support/settings", `${P}/support/settings/page.tsx`),
          route(":workspaceSlug/support/sla", `${P}/support/sla/page.tsx`),
          route(":workspaceSlug/support/dashboard", `${P}/support/dashboard/page.tsx`),
          route(":workspaceSlug/support/reports", `${P}/support/reports/page.tsx`),
          route(":workspaceSlug/support/handover", `${P}/support/handover/page.tsx`),
          route(":workspaceSlug/support/incidents", `${P}/support/incidents/page.tsx`),
          route(":workspaceSlug/support/status-page", `${P}/support/status-page/page.tsx`),
          route(":workspaceSlug/support/csat", `${P}/support/csat/page.tsx`),
          route(":workspaceSlug/support/team", `${P}/support/team/page.tsx`),
          route(":workspaceSlug/support/knowledge", `${P}/support/knowledge/page.tsx`),
        ]),
        layout(`${PROJECT}/layout.tsx`, [
          layout(`${PROJECT}/board/layout.tsx`, [
            route(":workspaceSlug/projects/:projectId/board", `${PROJECT}/board/page.tsx`),
          ]),
          layout(`${PROJECT}/backlog/layout.tsx`, [
            route(":workspaceSlug/projects/:projectId/backlog", `${PROJECT}/backlog/page.tsx`),
          ]),
          layout(`${PROJECT}/sections/layout.tsx`, [
            route(":workspaceSlug/projects/:projectId/sections", `${PROJECT}/sections/page.tsx`),
          ]),
          route(":workspaceSlug/projects/:projectId/agile-reports", `${PROJECT}/agile-reports/page.tsx`),
          route(":workspaceSlug/projects/:projectId/epics", `${PROJECT}/epics/page.tsx`),
          route(":workspaceSlug/projects/:projectId/updates", `${PROJECT}/updates/page.tsx`),
          route(":workspaceSlug/projects/:projectId/releases", `${PROJECT}/releases/page.tsx`),
        ]),
        layout(`${P}/teams/layout.tsx`, [
          route(":workspaceSlug/teams", `${P}/teams/page.tsx`),
          route(":workspaceSlug/teams/:teamId", `${P}/teams/[teamId]/page.tsx`),
        ]),
        layout(`${P}/workload/layout.tsx`, [route(":workspaceSlug/workload", `${P}/workload/page.tsx`)]),
        layout(`${P}/timeline/layout.tsx`, [route(":workspaceSlug/timeline", `${P}/timeline/page.tsx`)]),
        layout(`${P}/search/layout.tsx`, [route(":workspaceSlug/search", `${P}/search/page.tsx`)]),
        layout(`${P}/timesheet/layout.tsx`, [route(":workspaceSlug/timesheet", `${P}/timesheet/page.tsx`)]),
        layout(`${P}/custom-reports/layout.tsx`, [
          route(":workspaceSlug/custom-reports", `${P}/custom-reports/page.tsx`),
        ]),
        layout(`${P}/project-templates/layout.tsx`, [
          route(":workspaceSlug/project-templates", `${P}/project-templates/page.tsx`),
        ]),
      ]),
    ]),
  ]),
];
