/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useMemo, useState } from "react";
import { observer } from "mobx-react";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { Field, Modal, SelectInput, TextArea, TextInput, errorText } from "@/components/support/ui";
import { useLabel } from "@/hooks/store/use-label";
import { useMember } from "@/hooks/store/use-member";
import type { TTemplateChecklist, TWorkItemTemplate } from "@/services/templates.service";
import { templatesService } from "@/services/templates.service";
import type { TProjectConfig } from "@/services/workitems.service";

type Props = {
  workspaceSlug: string;
  projectId: string;
  template: TWorkItemTemplate | null;
  config: TProjectConfig | undefined;
  onClose: () => void;
  onSaved: () => void;
};

const PRIORITIES = ["none", "urgent", "high", "medium", "low"];

// Checklist text: one item per line, a leading "!" marks it mandatory. Blank lines start a new checklist.
const checklistsToText = (lists: TTemplateChecklist[]) =>
  lists
    .map((l) => [`# ${l.name}`, ...l.items.map((i) => (i.is_mandatory ? "!" : "") + i.text)].join("\n"))
    .join("\n\n");

function textToChecklists(text: string): TTemplateChecklist[] {
  const lists: TTemplateChecklist[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    if (line.startsWith("#") || lists.length === 0) {
      lists.push({ name: line.startsWith("#") ? line.replace(/^#+\s*/, "") || "Checklist" : "Checklist", items: [] });
      if (line.startsWith("#")) continue;
    }
    const mandatory = line.startsWith("!");
    lists[lists.length - 1].items.push({ text: mandatory ? line.slice(1).trim() : line, is_mandatory: mandatory });
  }
  return lists;
}

const toggle = (list: string[], id: string, set: (v: string[]) => void) =>
  set(list.includes(id) ? list.filter((i) => i !== id) : [...list, id]);

const chip = (active: boolean) =>
  `rounded-full border px-2 py-0.5 text-12 ${active ? "border-accent-strong bg-accent-subtle text-accent-primary" : "border-subtle text-secondary hover:bg-layer-transparent-hover"}`;

export const WorkItemTemplateModal = observer(function WorkItemTemplateModal({
  workspaceSlug,
  projectId,
  template,
  config,
  onClose,
  onSaved,
}: Props) {
  const d = template?.data;
  const { getProjectLabels } = useLabel();
  const {
    project: { getProjectMemberIds },
    getUserDetails,
  } = useMember();
  const labels = getProjectLabels(projectId) ?? [];
  const memberIds = getProjectMemberIds(projectId, false) ?? [];

  const [name, setName] = useState(template?.name ?? "");
  const [description, setDescription] = useState(template?.description ?? "");
  const [title, setTitle] = useState(d?.title ?? "");
  const [body, setBody] = useState((d?.description_html ?? "").replace(/<[^>]+>/g, " ").trim());
  const [priority, setPriority] = useState(d?.priority ?? "none");
  const [typeId, setTypeId] = useState(d?.type_id ?? "");
  const [labelIds, setLabelIds] = useState<string[]>(d?.label_ids ?? []);
  const [assigneeIds, setAssigneeIds] = useState<string[]>(d?.assignee_ids ?? []);
  const [fields, setFields] = useState<Record<string, string>>(
    Object.fromEntries(Object.entries(d?.fields ?? {}).map(([k, v]) => [k, String(v)]))
  );
  const [checklists, setChecklists] = useState(checklistsToText(d?.checklists ?? []));
  const [subitems, setSubitems] = useState((d?.subitems ?? []).map((s) => s.title).join("\n"));
  const [saving, setSaving] = useState(false);

  const customFields = useMemo(() => (config?.custom_fields ?? []).filter((f) => f.is_active), [config]);

  const save = async () => {
    setSaving(true);
    try {
      const html = body.trim()
        ? body
            .split("\n")
            .filter((l) => l.trim())
            .map((l) => `<p>${l.replace(/&/g, "&amp;").replace(/</g, "&lt;")}</p>`)
            .join("")
        : "";
      const fieldValues: Record<string, string | string[]> = {};
      for (const f of customFields) {
        const raw = fields[f.id];
        if (raw === undefined || raw === "") continue;
        fieldValues[f.id] = f.field_type === "multi_select" ? raw.split(",").filter(Boolean) : raw;
      }
      const payload = {
        name: name.trim(),
        description: description.trim(),
        data: {
          title,
          description_html: html,
          priority,
          type_id: typeId || null,
          label_ids: labelIds,
          assignee_ids: assigneeIds,
          fields: fieldValues,
          checklists: textToChecklists(checklists),
          subitems: subitems
            .split("\n")
            .map((s) => s.trim())
            .filter(Boolean)
            .map((t) => ({ title: t, priority: "none" })),
        },
      };
      if (template) await templatesService.updateWorkItemTemplate(workspaceSlug, projectId, template.id, payload);
      else await templatesService.createWorkItemTemplate(workspaceSlug, projectId, payload);
      onSaved();
    } catch (err) {
      setToast({ type: "error", title: "Template not saved", message: errorText(err) });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open
      wide
      title={template ? "Edit template" : "New work item template"}
      onClose={onClose}
      footer={
        <>
          <Button size="md" stretch="auto" variant="secondary" onClick={onClose} label="Cancel" />
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            onClick={save}
            disabled={saving || !name.trim()}
            label={saving ? "Saving" : "Save template"}
          />
        </>
      }
    >
      <Field label="Template name">
        {/* oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor) */}
        <TextInput value={name} onChange={(e) => setName(e.target.value)} placeholder="Bug report" autoFocus />
      </Field>
      <Field label="When to use it" hint="Shown under the name in the picker.">
        <TextInput value={description} onChange={(e) => setDescription(e.target.value)} />
      </Field>
      <Field label="Title" hint="Prefilled in the title field; the author completes it.">
        <TextInput value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Bug: " />
      </Field>
      <Field label="Description">
        <TextArea
          value={body}
          onChange={(e) => setBody(e.target.value)}
          placeholder={"Steps to reproduce\nExpected\nActual"}
        />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Type">
          <SelectInput value={typeId} onChange={(e) => setTypeId(e.target.value)}>
            <option value="">Default</option>
            {(config?.types ?? []).map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
              </option>
            ))}
          </SelectInput>
        </Field>
        <Field label="Priority">
          <SelectInput value={priority} onChange={(e) => setPriority(e.target.value)}>
            {PRIORITIES.map((p) => (
              <option key={p} value={p}>
                {p === "none" ? "No priority" : p[0].toUpperCase() + p.slice(1)}
              </option>
            ))}
          </SelectInput>
        </Field>
      </div>
      {labels.length > 0 && (
        <Field label="Labels">
          <div className="flex flex-wrap gap-1.5">
            {labels.map((l) => (
              <button
                type="button"
                key={l.id}
                className={chip(labelIds.includes(l.id))}
                onClick={() => toggle(labelIds, l.id, setLabelIds)}
              >
                {l.name}
              </button>
            ))}
          </div>
        </Field>
      )}
      <Field label="Assignees">
        <div className="flex flex-wrap gap-1.5">
          {memberIds.map((id) => (
            <button
              type="button"
              key={id}
              className={chip(assigneeIds.includes(id))}
              onClick={() => toggle(assigneeIds, id, setAssigneeIds)}
            >
              {getUserDetails(id)?.display_name ?? id}
            </button>
          ))}
        </div>
      </Field>
      {customFields.length > 0 && (
        <div className="grid grid-cols-2 gap-3">
          {customFields.map((f) => (
            <Field key={f.id} label={f.name}>
              {f.field_type === "select" ? (
                <SelectInput
                  value={fields[f.id] ?? ""}
                  onChange={(e) => setFields({ ...fields, [f.id]: e.target.value })}
                >
                  <option value="">None</option>
                  {f.options.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.label}
                    </option>
                  ))}
                </SelectInput>
              ) : f.field_type === "checkbox" ? (
                <SelectInput
                  value={fields[f.id] ?? ""}
                  onChange={(e) => setFields({ ...fields, [f.id]: e.target.value })}
                >
                  <option value="">Not set</option>
                  <option value="true">Yes</option>
                  <option value="false">No</option>
                </SelectInput>
              ) : (
                <TextInput
                  type={f.field_type === "number" ? "number" : f.field_type === "date" ? "date" : "text"}
                  value={fields[f.id] ?? ""}
                  onChange={(e) => setFields({ ...fields, [f.id]: e.target.value })}
                  placeholder={f.field_type === "multi_select" ? "option ids, comma separated" : undefined}
                />
              )}
            </Field>
          ))}
        </div>
      )}
      <Field
        label="Checklist"
        hint="One item per line. Start a line with ! to make it mandatory. A line starting with # names a new checklist."
      >
        <TextArea
          value={checklists}
          onChange={(e) => setChecklists(e.target.value)}
          placeholder={"# Definition of done\n!Tests added\nDocs updated"}
        />
      </Field>
      <Field label="Sub-items" hint="One per line. Created under the new item.">
        <TextArea
          value={subitems}
          onChange={(e) => setSubitems(e.target.value)}
          placeholder={"Investigate\nFix\nRelease note"}
        />
      </Field>
    </Modal>
  );
});
