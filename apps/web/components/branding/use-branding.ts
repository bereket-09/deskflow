/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useParams } from "next/navigation";
import useSWR from "swr";
import { brandingService, DEFAULT_BRANDING } from "@/services/branding.service";
import type { TBranding } from "@/services/branding.service";

export const brandingKey = (slug: string) => `WORKSPACE_BRANDING_${slug}`;

/** The current workspace's branding. Falls back to the Deskflow defaults while loading or on error. */
export const useBranding = () => {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString();
  const { data, mutate, isLoading } = useSWR<TBranding>(
    slug ? brandingKey(slug) : null,
    slug ? () => brandingService.fetch(slug) : null,
    { revalidateOnFocus: false, shouldRetryOnError: false }
  );
  return { branding: data ?? DEFAULT_BRANDING, isLoading, mutate, slug };
};
