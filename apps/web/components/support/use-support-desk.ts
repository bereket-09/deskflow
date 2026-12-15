/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import useSWR from "swr";
import { supportService } from "@/services/support.service";

/** The support desk for a project, or undefined when the project is not a desk. Shares the desks cache. */
export function useSupportDesk(workspaceSlug: string | undefined, projectId: string | undefined) {
  const { data } = useSWR(
    workspaceSlug ? ["support-desks", workspaceSlug] : null,
    () => supportService.listDesks(workspaceSlug as string).catch(() => []),
    { revalidateOnFocus: false, dedupingInterval: 60_000 }
  );
  return data?.find((desk) => desk.project === projectId && desk.is_enabled);
}
