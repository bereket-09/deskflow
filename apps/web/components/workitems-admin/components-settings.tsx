/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useMemo, useState } from "react";
import { observer } from "mobx-react";
import { Avatar } from "@makeplane/propel/components/avatar";
import { Button } from "@makeplane/propel/components/button";
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { AddOutline, BoxesOutline, DeleteOutline, EditOutline, SearchOutline } from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import { getFileURL } from "@plane/utils";
import { MemberSelect } from "@/components/dropdowns/member/member-select";
import { SettingsHeading } from "@/components/settings/heading";
import { EmptyState, Field, Modal, TextArea, TextInput, errorText } from "@/components/support/ui";
import { useMember } from "@/hooks/store/use-member";
import type { TComponent } from "@/services/workitems-admin.service";
import { workitemsAdminService } from "@/services/workitems-admin.service";
import { ConfirmDeleteModal, WorkitemsTableSkeleton, runOptimisticConfigMutation, useWorkitemsConfig } from "./shared";

type Props = {
  workspaceSlug: string;
  projectId: string;
  isAdmin: boolean;
};

function sortComponents(list: TComponent[]): TComponent[] {
  // oxlint-disable-next-line unicorn/no-array-sort -- tsconfig lib predates ES2023 Array#toSorted
  return [...list].sort((a, b) => a.name.localeCompare(b.name));
}

const MemberCell = observer(function MemberCell({ userId }: { userId: string | null }) {
  const { getUserDetails } = useMember();
  if (!userId) return <span className="text-12 text-tertiary">—</span>;
  const user = getUserDetails(userId);
  const name =
    user?.display_name || [user?.first_name, user?.last_name].filter(Boolean).join(" ") || user?.email || "Member";
  const initials = name.slice(0, 1).toUpperCase();

  return (
    <div className="flex items-center gap-2">
      <Avatar
        size="xs"
        src={user?.avatar_url ? getFileURL(user.avatar_url) : undefined}
        alt={name}
        fallback={initials}
      />
      <span className="max-w-[140px] truncate text-12 text-primary">{name}</span>
    </div>
  );
});

export const ComponentsSettings = observer(function ComponentsSettings({ workspaceSlug, projectId, isAdmin }: Props) {
  const { data: config, error, isLoading, mutate } = useWorkitemsConfig(workspaceSlug, projectId);
  const {
    project: { getProjectMemberIds, fetchProjectMembers },
  } = useMember();
  const [query, setQuery] = useState("");
  const [editorTarget, setEditorTarget] = useState<{ mode: "create" } | { mode: "edit"; component: TComponent } | null>(
    null
  );
  const [deleteTarget, setDeleteTarget] = useState<TComponent | null>(null);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    if (workspaceSlug && projectId && !getProjectMemberIds(projectId, false)) {
      void fetchProjectMembers(workspaceSlug, projectId);
    }
  }, [workspaceSlug, projectId, getProjectMemberIds, fetchProjectMembers]);

  const components = useMemo(() => config?.components ?? [], [config?.components]);
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return components;
    return components.filter((c) => c.name.toLowerCase().includes(q) || c.description.toLowerCase().includes(q));
  }, [components, query]);

  const handleDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await runOptimisticConfigMutation(
        mutate,
        config,
        (cfg) => ({
          ...cfg,
          components: cfg.components.filter((c) => c.id !== deleteTarget.id),
        }),
        () => workitemsAdminService.deleteComponent(workspaceSlug, projectId, deleteTarget.id),
        (cfg) => ({
          ...cfg,
          components: cfg.components.filter((c) => c.id !== deleteTarget.id),
        })
      );
      setToast({ type: "success", title: "Component deleted", message: `${deleteTarget.name} was removed.` });
      setDeleteTarget(null);
    } catch (err) {
      setToast({ type: "error", title: "Could not delete component", message: errorText(err) });
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="flex flex-col gap-6">
      <SettingsHeading
        title="Components"
        description="Group work items into functional areas or subsystems with dedicated component leads."
        control={
          isAdmin ? (
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              icon={<Icon icon={AddOutline} />}
              label="Create component"
              onClick={() => setEditorTarget({ mode: "create" })}
            />
          ) : undefined
        }
      />

      {components.length > 0 && (
        <div className="flex items-center justify-between gap-3">
          <p className="text-12 text-tertiary">
            {components.length} component{components.length === 1 ? "" : "s"}
          </p>
          <div className="relative w-full sm:w-56">
            <SearchOutline className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-tertiary" />
            <TextInput
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter components..."
              className="pl-8"
            />
          </div>
        </div>
      )}

      {isLoading && !config ? (
        <WorkitemsTableSkeleton rows={4} />
      ) : error && !config ? (
        <EmptyState title="Could not load components" body={errorText(error)} />
      ) : components.length === 0 ? (
        <EmptyState
          title="No components yet"
          body="Components break your project into clear areas of ownership like API, Billing, or Mobile."
          action={
            isAdmin ? (
              <Button
                variant="primary"
                size="md"
                stretch="auto"
                icon={<Icon icon={AddOutline} />}
                label="Create component"
                onClick={() => setEditorTarget({ mode: "create" })}
              />
            ) : undefined
          }
        />
      ) : filtered.length === 0 ? (
        <EmptyState title="No matching components" body="Try clearing your search filter." />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-subtle bg-surface-1">
          <table className="w-full border-collapse text-left text-13">
            <thead>
              <tr className="border-b border-subtle bg-layer-2 text-11 font-semibold tracking-wide text-tertiary uppercase">
                <th className="px-4 py-2.5">Component</th>
                <th className="px-3 py-2.5">Description</th>
                <th className="px-3 py-2.5">Lead</th>
                <th className="px-3 py-2.5">Default assignee</th>
                <th className="px-3 py-2.5 text-right">Work items</th>
                {isAdmin && <th className="w-20 px-3 py-2.5 text-right">Actions</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-subtle">
              {filtered.map((component) => (
                <tr key={component.id} className="group transition-colors hover:bg-layer-2/50">
                  <td className="px-4 py-3 font-medium text-primary">
                    <div className="flex items-center gap-2">
                      <BoxesOutline className="size-4 shrink-0 text-accent-primary" />
                      <span className="truncate">{component.name}</span>
                    </div>
                  </td>
                  <td className="max-w-[220px] px-3 py-3 text-12 text-tertiary">
                    {component.description ? (
                      <span className="block truncate" title={component.description}>
                        {component.description}
                      </span>
                    ) : (
                      <span>—</span>
                    )}
                  </td>
                  <td className="px-3 py-3 whitespace-nowrap">
                    <MemberCell userId={component.lead_id} />
                  </td>
                  <td className="px-3 py-3 whitespace-nowrap">
                    <MemberCell userId={component.default_assignee_id} />
                  </td>
                  <td className="px-3 py-3 text-right text-12 text-secondary tabular-nums">{component.issue_count}</td>
                  {isAdmin && (
                    <td className="px-3 py-3 text-right">
                      <div className="inline-flex items-center justify-end gap-1">
                        <IconButton
                          variant="ghost"
                          size="sm"
                          aria-label={`Edit ${component.name}`}
                          icon={<Icon icon={EditOutline} />}
                          onClick={() => setEditorTarget({ mode: "edit", component })}
                        />
                        <IconButton
                          variant="ghost"
                          size="sm"
                          aria-label={`Delete ${component.name}`}
                          icon={<Icon icon={DeleteOutline} />}
                          onClick={() => setDeleteTarget(component)}
                        />
                      </div>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {editorTarget && (
        <ComponentEditorModal
          key={editorTarget.mode === "edit" ? editorTarget.component.id : "create"}
          open
          projectId={projectId}
          mode={editorTarget.mode}
          initial={editorTarget.mode === "edit" ? editorTarget.component : undefined}
          onClose={() => setEditorTarget(null)}
          onSave={async (payload) => {
            if (editorTarget.mode === "create") {
              const tempId = `temp-${Date.now()}`;
              const optimistic: TComponent = {
                id: tempId,
                name: payload.name,
                description: payload.description,
                lead_id: payload.lead_id,
                default_assignee_id: payload.default_assignee_id,
                issue_count: 0,
              };
              await runOptimisticConfigMutation(
                mutate,
                config,
                (cfg) => ({
                  ...cfg,
                  components: sortComponents([...cfg.components, optimistic]),
                }),
                () => workitemsAdminService.createComponent(workspaceSlug, projectId, payload),
                (cfg, created) => ({
                  ...cfg,
                  components: sortComponents(cfg.components.map((c) => (c.id === tempId ? created : c))),
                })
              );
              setToast({ type: "success", title: "Component created", message: payload.name });
            } else {
              const id = editorTarget.component.id;
              const existingCount = editorTarget.component.issue_count;
              await runOptimisticConfigMutation(
                mutate,
                config,
                (cfg) => ({
                  ...cfg,
                  components: cfg.components.map((c) =>
                    c.id === id
                      ? {
                          ...c,
                          name: payload.name,
                          description: payload.description,
                          lead_id: payload.lead_id,
                          default_assignee_id: payload.default_assignee_id,
                        }
                      : c
                  ),
                }),
                () => workitemsAdminService.updateComponent(workspaceSlug, projectId, id, payload),
                (cfg, updated) => ({
                  ...cfg,
                  components: cfg.components.map((c) => (c.id === id ? { ...updated, issue_count: existingCount } : c)),
                })
              );
              setToast({ type: "success", title: "Component updated", message: payload.name });
            }
            setEditorTarget(null);
          }}
        />
      )}

      <ConfirmDeleteModal
        open={Boolean(deleteTarget)}
        title="Delete component"
        loading={deleting}
        description={
          deleteTarget ? (
            <p>
              Delete <strong className="font-semibold text-primary">{deleteTarget.name}</strong>?{" "}
              {deleteTarget.issue_count > 0
                ? `It will be removed from ${deleteTarget.issue_count} work item(s).`
                : "This action cannot be undone."}
            </p>
          ) : null
        }
        onClose={() => setDeleteTarget(null)}
        onConfirm={() => void handleDelete()}
      />
    </div>
  );
});

function ComponentEditorModal({
  open,
  projectId,
  mode,
  initial,
  onClose,
  onSave,
}: {
  open: boolean;
  projectId: string;
  mode: "create" | "edit";
  initial?: TComponent;
  onClose: () => void;
  onSave: (payload: {
    name: string;
    description: string;
    lead_id: string | null;
    default_assignee_id: string | null;
  }) => Promise<void>;
}) {
  const [name, setName] = useState(initial?.name ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [leadId, setLeadId] = useState<string | null>(initial?.lead_id ?? null);
  const [defaultAssigneeId, setDefaultAssigneeId] = useState<string | null>(initial?.default_assignee_id ?? null);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      setFormError("Component name is required.");
      return;
    }
    setFormError(null);
    setSaving(true);
    try {
      await onSave({
        name: trimmed,
        description: description.trim(),
        lead_id: leadId,
        default_assignee_id: defaultAssigneeId,
      });
    } catch (err) {
      const msg = errorText(err);
      setFormError(msg);
      setToast({ type: "error", title: "Could not save component", message: msg });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      title={mode === "create" ? "Create component" : `Edit ${initial?.name ?? "component"}`}
      onClose={saving ? () => undefined : onClose}
      footer={
        <>
          <Button variant="secondary" size="md" stretch="auto" label="Cancel" disabled={saving} onClick={onClose} />
          <Button
            type="submit"
            form="component-editor-form"
            variant="primary"
            size="md"
            stretch="auto"
            label={mode === "create" ? "Create component" : "Save changes"}
            loading={saving}
          />
        </>
      }
    >
      <form id="component-editor-form" onSubmit={(e) => void handleSubmit(e)} className="flex flex-col gap-3.5">
        <Field label="Name">
          <TextInput
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Authentication, Billing API"
            maxLength={255}
          />
        </Field>
        <Field label="Description">
          <TextArea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="What does this component cover?"
            rows={3}
          />
        </Field>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Component lead">
            <MemberSelect
              projectId={projectId}
              value={leadId}
              onChange={(id: string) => setLeadId(id || null)}
              variant="select-md"
              placeholder="Select lead"
              clearable
              clearLabel="Unassigned"
              className="w-full"
            />
          </Field>
          <Field label="Default assignee">
            <MemberSelect
              projectId={projectId}
              value={defaultAssigneeId}
              onChange={(id: string) => setDefaultAssigneeId(id || null)}
              variant="select-md"
              placeholder="Select default assignee"
              clearable
              clearLabel="Unassigned"
              className="w-full"
            />
          </Field>
        </div>
        {formError && <p className="text-12 text-danger-primary">{formError}</p>}
      </form>
    </Modal>
  );
}
