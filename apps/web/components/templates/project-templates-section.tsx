/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { useRouter } from "next/navigation";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { SettingsHeading } from "@/components/settings/heading";
import { EmptyState, Field, Modal, TextInput, errorText, timeAgo } from "@/components/support/ui";
import type { TProjectTemplate } from "@/services/templates.service";
import { templatesService } from "@/services/templates.service";

type Props = {
  workspaceSlug: string;
  /** Set on the project settings page: shows "Save this project as a template". */
  projectId?: string;
  canManageWorkspace: boolean;
  canSaveProject?: boolean;
};

const summaryText = (s: Record<string, number>) =>
  [
    `${s.states} statuses`,
    `${s.labels} labels`,
    `${s.work_types} work types`,
    `${s.custom_fields} fields`,
    `${s.views} views`,
    s.workflow_transitions ? `${s.workflow_transitions} workflow transitions` : "",
    s.board_columns ? `${s.board_columns} board columns` : "",
  ]
    .filter(Boolean)
    .join(" · ");

export function ProjectTemplatesSection({ workspaceSlug, projectId, canManageWorkspace, canSaveProject }: Props) {
  const router = useRouter();
  const { data, mutate } = useSWR(["project-templates", workspaceSlug], () =>
    templatesService.listProjectTemplates(workspaceSlug)
  );
  const [saving, setSaving] = useState(false);
  const [creating, setCreating] = useState<TProjectTemplate | null>(null);
  const [name, setName] = useState("");
  const [identifier, setIdentifier] = useState("");
  const [busy, setBusy] = useState(false);

  const fail = (title: string, err: unknown) => setToast({ type: "error", title, message: errorText(err) });

  const saveAs = async () => {
    if (!projectId) return;
    setBusy(true);
    try {
      await templatesService.saveProjectAsTemplate(workspaceSlug, projectId, { name: name.trim() });
      setSaving(false);
      setName("");
      await mutate();
      setToast({ type: "success", title: "Template saved", message: "Anyone can now start a project from it." });
    } catch (err) {
      fail("Template not saved", err);
    } finally {
      setBusy(false);
    }
  };

  const create = async () => {
    if (!creating) return;
    setBusy(true);
    try {
      const project = await templatesService.createProjectFromTemplate(workspaceSlug, creating.id, {
        name: name.trim(),
        identifier: identifier.trim(),
      });
      router.push(`/${workspaceSlug}/projects/${project.id}/issues`);
    } catch (err) {
      fail("Project not created", err);
      setBusy(false);
    }
  };

  const remove = async (t: TProjectTemplate) => {
    if (!window.confirm(`Delete the template "${t.name}"? Projects made from it stay.`)) return;
    try {
      await templatesService.deleteProjectTemplate(workspaceSlug, t.id);
      await mutate();
    } catch (err) {
      fail("Could not delete", err);
    }
  };

  return (
    <section>
      <SettingsHeading
        title="Project templates"
        description="Start a project with the statuses, labels, work types, fields, workflow, views and board columns of another."
        control={
          canSaveProject && projectId ? (
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              onClick={() => {
                setName("");
                setSaving(true);
              }}
              label="Save this project as template"
            />
          ) : undefined
        }
      />
      <div className="mt-4">
        {!data || data.length === 0 ? (
          <EmptyState title="No project templates" body="Open a project's settings and save it as a template." />
        ) : (
          <ul className="divide-y divide-subtle">
            {data.map((t) => (
              <li key={t.id} className="flex items-center gap-3 py-2.5">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-13 font-medium text-primary">{t.name}</p>
                  <p className="truncate text-12 text-tertiary">{summaryText(t.summary)}</p>
                </div>
                <span className="text-12 text-tertiary">{timeAgo(t.updated_at)}</span>
                <Button
                  stretch="auto"
                  variant="secondary"
                  size="sm"
                  onClick={() => {
                    setName("");
                    setIdentifier("");
                    setCreating(t);
                  }}
                  label="Create project"
                />
                {canManageWorkspace && (
                  <Button stretch="auto" variant="ghost" size="sm" onClick={() => remove(t)} label="Delete" />
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
      <Modal
        open={saving}
        title="Save project as template"
        onClose={() => setSaving(false)}
        footer={
          <>
            <Button size="md" stretch="auto" variant="secondary" onClick={() => setSaving(false)} label="Cancel" />
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              onClick={saveAs}
              disabled={busy || !name.trim()}
              label="Save"
            />
          </>
        }
      >
        <Field label="Template name">
          {/* oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor) */}
          <TextInput value={name} onChange={(e) => setName(e.target.value)} autoFocus />
        </Field>
        <p className="text-12 text-tertiary">Saves the setup only. Work items, members and comments are not copied.</p>
      </Modal>
      <Modal
        open={!!creating}
        title={`New project from "${creating?.name ?? ""}"`}
        onClose={() => setCreating(null)}
        footer={
          <>
            <Button size="md" stretch="auto" variant="secondary" onClick={() => setCreating(null)} label="Cancel" />
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              onClick={create}
              disabled={busy || !name.trim() || !identifier.trim()}
              label="Create project"
            />
          </>
        }
      >
        <Field label="Project name">
          {/* oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor) */}
          <TextInput value={name} onChange={(e) => setName(e.target.value)} autoFocus />
        </Field>
        <Field label="Key" hint="Prefix of work item keys, such as APP-12. Letters and numbers, up to 12.">
          <TextInput value={identifier} maxLength={12} onChange={(e) => setIdentifier(e.target.value.toUpperCase())} />
        </Field>
      </Modal>
    </section>
  );
}
