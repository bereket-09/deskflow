/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

// fork: nested pages - create a page under another page and open it
import { useCallback, useState } from "react";
import { useParams } from "next/navigation";
import { setToast } from "@plane/blocks/toast";
// hooks
import type { EPageStoreType } from "@/hooks/store";
import { usePageStore } from "@/hooks/store";
import { useAppRouter } from "@/hooks/use-app-router";
// store types
import type { TPageInstance } from "@/store/pages/base-page";

export const useAddSubPage = (page: TPageInstance, storeType: EPageStoreType) => {
  const router = useAppRouter();
  const { workspaceSlug, projectId } = useParams();
  const { createPage } = usePageStore(storeType);
  const [isCreating, setIsCreating] = useState(false);

  const addSubPage = useCallback(async () => {
    if (!page.id || isCreating) return;
    setIsCreating(true);
    try {
      const subPage = await createPage({ name: "", parent: page.id, access: page.access });
      if (subPage?.id) router.push(`/${workspaceSlug}/projects/${projectId}/pages/${subPage.id}`);
    } catch (_error) {
      setToast({
        type: "error",
        title: "Error!",
        message: "Could not create the sub-page. Please try again.",
      });
    } finally {
      setIsCreating(false);
    }
  }, [createPage, isCreating, page, projectId, router, workspaceSlug]);

  return { addSubPage, isCreating };
};
