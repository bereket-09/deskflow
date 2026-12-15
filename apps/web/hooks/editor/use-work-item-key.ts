/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback } from "react";
// hooks
import { useProject } from "@/hooks/store/use-project";

/**
 * Tells the editor whether a typed or pasted ticket key (CTM-34) belongs to one of the workspace's
 * projects, so only real keys become smart links (UTF-8 or COVID-19 stay text).
 */
export const useWorkItemKeyCheck = () => {
  const { getProjectByIdentifier } = useProject();
  return useCallback(
    (key: string) => {
      const identifier = key.slice(0, key.lastIndexOf("-"));
      return !!getProjectByIdentifier(identifier);
    },
    [getProjectByIdentifier]
  );
};
