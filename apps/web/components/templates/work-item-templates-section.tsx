/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { EmptyState, errorText, timeAgo } from "@/components/support/ui";
import { SettingsHeading } from "@/components/settings/heading";
import { useProjectConfig } from "@/components/work-types/use-work-types";
import type { TWorkItemTemplate } from "@/services/templates.service";
import { templatesService } from "@/services/templates.service";
import { WorkItemTemplateModal } from "./work-item-template-modal";

type Props = { workspaceSlug: string; projectId: string; canManage: boolean };

export function WorkItemTemplatesSection({ workspaceSlug, projectId, canManage }: Props) {
  const key = ["work-item-templates", workspaceSlug, projectId];
  const { data, mutate, isLoading } = useSWR(key, () =>
    templatesService.listWorkItemTemplates(workspaceSlug, projectId)
  );
  const { data: config } = useProjectConfig(workspaceSlug, projectId);
  const [editing, setEditing] = useState<TWorkItemTemplate | "new" | null>(null);

  const remove = async (t: TWorkItemTemplate) => {
    if (!window.confirm(`Delete the template "${t.name}"?`)) return;
    try {
      await templatesService.deleteWorkItemTemplate(workspaceSlug, projectId, t.id);
      await mutate();
    } catch (err) {
      setToast({ type: "error", title: "Could not delete", message: errorText(err) });
    }
  };

  return (
    <section>
      <SettingsHeading
        title="Work item templates"
        description="Prefilled title, description, type, labels, assignees, fields, checklist and sub-items. People pick one when they create a work item."
        control={
          canManage ? (
            <Button variant="primary" size="md" stretch="auto" onClick={() => setEditing("new")} label="New template" />
          ) : undefined
        }
      />
      <div className="mt-4">
        {isLoading ? (
          <p className="text-13 text-tertiary">Loading</p>
        ) : !data || data.length === 0 ? (
          <EmptyState
            title="No templates yet"
            body="Create one for the work your team repeats, such as bug reports or onboarding tasks."
          />
        ) : (
          <ul className="divide-y divide-subtle">
            {data.map((t) => (
              <li key={t.id} className="flex items-center gap-3 py-2.5">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-13 font-medium text-primary">{t.name}</p>
                  <p className="truncate text-12 text-tertiary">
                    {[
                      t.description,
                      t.data.subitems.length ? `${t.data.subitems.length} sub-items` : "",
                      t.data.checklists.length ? `${t.data.checklists.length} checklist` : "",
                    ]
                      .filter(Boolean)
                      .join(" · ") || "No details"}
                  </p>
                </div>
                <span className="text-12 text-tertiary">{timeAgo(t.updated_at)}</span>
                {canManage && t.project && (
                  <>
                    <Button stretch="auto" variant="ghost" size="sm" onClick={() => setEditing(t)} label="Edit" />
                    <Button stretch="auto" variant="ghost" size="sm" onClick={() => remove(t)} label="Delete" />
                  </>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
      {editing && (
        <WorkItemTemplateModal
          workspaceSlug={workspaceSlug}
          projectId={projectId}
          template={editing === "new" ? null : editing}
          config={config}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            void mutate();
          }}
        />
      )}
    </section>
  );
}
