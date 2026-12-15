/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { templatesService } from "@/services/templates.service";

let pendingTemplateId: string | null = null;

/** The template picked in the create modal; applied to the new item once it exists. */
export const setPendingTemplate = (id: string | null) => {
  pendingTemplateId = id;
};

/** Add the template's custom fields, checklists and sub-items to a freshly created work item. */
export async function applyPendingTemplate(workspaceSlug: string, projectId: string, issueId: string) {
  const id = pendingTemplateId;
  pendingTemplateId = null;
  if (!id) return;
  try {
    await templatesService.applyToIssue(workspaceSlug, projectId, issueId, id, false);
  } catch {
    // The item itself was created; the extras are best effort.
  }
}
