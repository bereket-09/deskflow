/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useParams } from "next/navigation";
import { WorkItemsOutline } from "@makeplane/propel/icons";
import { useWorkTypes } from "./use-work-types";
import { WorkTypeIcon } from "./work-type-icon";

/** The type icon for a type id, from the shared workspace type cache. Falls back to a neutral icon. */
export function WorkTypeIconById({ typeId, size = 16 }: { typeId?: string | null; size?: number }) {
  const { workspaceSlug } = useParams();
  const types = useWorkTypes(workspaceSlug?.toString());
  const type = typeId ? types.get(typeId) : undefined;
  if (!type) return <WorkItemsOutline className="size-3.5 text-tertiary" />;
  return <WorkTypeIcon icon={type.icon} color={type.color} name={type.name} size={size} />;
}
