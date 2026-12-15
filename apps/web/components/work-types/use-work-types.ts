/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import useSWR from "swr";
import type { TWorkType } from "@/services/workitems.service";
import { workItemsService } from "@/services/workitems.service";

// One id -> type map per SWR result, shared by every row, instead of one new Map per rendered row.
const typeMaps = new WeakMap<TWorkType[], Map<string, TWorkType>>();
const EMPTY_TYPES = new Map<string, TWorkType>();

/** Work types of the whole workspace, keyed by id. One shared request for every icon on the page. */
export function useWorkTypes(workspaceSlug: string | undefined) {
  const { data } = useSWR(
    workspaceSlug ? ["work-types", workspaceSlug] : null,
    () => workItemsService.workspaceTypes(workspaceSlug as string),
    { revalidateOnFocus: false, dedupingInterval: 60_000 }
  );
  if (!data) return EMPTY_TYPES;
  let map = typeMaps.get(data);
  if (!map) {
    map = new Map(data.map((t) => [t.id, t]));
    typeMaps.set(data, map);
  }
  return map;
}

/** The project's Jira configuration: types, releases, components and custom fields. */
export function useProjectConfig(workspaceSlug: string | undefined, projectId: string | undefined | null) {
  return useSWR(
    workspaceSlug && projectId ? ["project-config", workspaceSlug, projectId] : null,
    () => workItemsService.config(workspaceSlug as string, projectId as string),
    { revalidateOnFocus: false, dedupingInterval: 30_000 }
  );
}

/** Open epics of the project with progress roll-ups (shared cache for picker, filter bar and epic panel). */
export function useEpics(workspaceSlug: string | undefined, projectId: string | undefined | null, includeDone = false) {
  return useSWR(
    workspaceSlug && projectId ? ["epics", workspaceSlug, projectId, includeDone] : null,
    () => workItemsService.epics(workspaceSlug as string, projectId as string, includeDone),
    { revalidateOnFocus: false, dedupingInterval: 15_000 }
  );
}

/** {item id: epic id} for the project (children and sub-tasks of epics). */
export function useEpicLinks(workspaceSlug: string | undefined, projectId: string | undefined | null) {
  return useSWR(
    workspaceSlug && projectId ? ["epic-links", workspaceSlug, projectId] : null,
    () => workItemsService.epicLinks(workspaceSlug as string, projectId as string),
    { revalidateOnFocus: false, dedupingInterval: 15_000 }
  );
}
