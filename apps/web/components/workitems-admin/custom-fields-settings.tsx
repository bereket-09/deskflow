/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useMemo, useState } from "react";
import { Badge } from "@makeplane/propel/components/badge";
import { Button } from "@makeplane/propel/components/button";
import type { IconGlyph } from "@makeplane/propel/components/icon";
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { Switch } from "@makeplane/propel/components/switch";
import {
  AddOutline,
  AlignLeftOutline,
  CalendarOutline,
  CheckSquareOutline,
  ChevronDownOutline,
  ChevronUpOutline,
  DeleteOutline,
  EditOutline,
  HashOutline,
  LinkOutline,
  ListOutline,
  TextOutline,
  ToggleListOutline,
  UserOutline,
} from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import { LABEL_COLOR_OPTIONS } from "@plane/constants";
import { cn } from "@plane/utils";
import { SettingsHeading } from "@/components/settings/heading";
import { EmptyState, Field, Modal, SelectInput, TextInput, errorText } from "@/components/support/ui";
import type { TCustomField, TCustomFieldOption, TCustomFieldType, TWorkType } from "@/services/workitems-admin.service";
import { workitemsAdminService } from "@/services/workitems-admin.service";
import {
  ConfirmDeleteModal,
  WorkTypeIconBadge,
  WorkitemsTableSkeleton,
  runOptimisticConfigMutation,
  useWorkitemsConfig,
} from "./shared";

type Props = {
  workspaceSlug: string;
  projectId: string;
  isAdmin: boolean;
};

const FIELD_TYPE_META: Record<TCustomFieldType, { label: string; icon: IconGlyph }> = {
  text: { label: "Short text", icon: TextOutline },
  paragraph: { label: "Paragraph", icon: AlignLeftOutline },
  number: { label: "Number", icon: HashOutline },
  select: { label: "Single select", icon: ListOutline },
  multi_select: { label: "Multi-select", icon: ToggleListOutline },
  date: { label: "Date", icon: CalendarOutline },
  user: { label: "User", icon: UserOutline },
  checkbox: { label: "Checkbox", icon: CheckSquareOutline },
  url: { label: "URL", icon: LinkOutline },
};

const FIELD_TYPE_ORDER: TCustomFieldType[] = [
  "text",
  "paragraph",
  "number",
  "select",
  "multi_select",
  "date",
  "user",
  "checkbox",
  "url",
];

function isSelectType(fieldType: TCustomFieldType) {
  return fieldType === "select" || fieldType === "multi_select";
}

function makeOptionId() {
  return Math.random().toString(16).slice(2, 14);
}

export function CustomFieldsSettings({ workspaceSlug, projectId, isAdmin }: Props) {
  const { data: config, error, isLoading, mutate } = useWorkitemsConfig(workspaceSlug, projectId);
  const [editorTarget, setEditorTarget] = useState<{ mode: "create" } | { mode: "edit"; field: TCustomField } | null>(
    null
  );
  const [deleteTarget, setDeleteTarget] = useState<TCustomField | null>(null);
  const [deleting, setDeleting] = useState(false);

  const fields = config?.custom_fields ?? [];
  const workTypes = useMemo(() => config?.types ?? [], [config?.types]);
  const typeMap = useMemo(() => new Map(workTypes.map((t) => [t.id, t])), [workTypes]);

  const toggleActive = async (field: TCustomField, nextActive: boolean) => {
    try {
      await runOptimisticConfigMutation(
        mutate,
        config,
        (cfg) => ({
          ...cfg,
          custom_fields: cfg.custom_fields.map((f) => (f.id === field.id ? { ...f, is_active: nextActive } : f)),
        }),
        () => workitemsAdminService.updateField(workspaceSlug, projectId, field.id, { is_active: nextActive }),
        (cfg, updated) => ({
          ...cfg,
          custom_fields: cfg.custom_fields.map((f) => (f.id === field.id ? updated : f)),
        })
      );
      setToast({
        type: "success",
        title: nextActive ? "Field enabled" : "Field disabled",
        message: field.name,
      });
    } catch (err) {
      setToast({ type: "error", title: "Could not update field", message: errorText(err) });
    }
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await runOptimisticConfigMutation(
        mutate,
        config,
        (cfg) => ({
          ...cfg,
          custom_fields: cfg.custom_fields.filter((f) => f.id !== deleteTarget.id),
        }),
        () => workitemsAdminService.deleteField(workspaceSlug, projectId, deleteTarget.id),
        (cfg) => ({
          ...cfg,
          custom_fields: cfg.custom_fields.filter((f) => f.id !== deleteTarget.id),
        })
      );
      setToast({ type: "success", title: "Custom field deleted", message: `${deleteTarget.name} was removed.` });
      setDeleteTarget(null);
    } catch (err) {
      setToast({ type: "error", title: "Could not delete custom field", message: errorText(err) });
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="flex flex-col gap-6">
      <SettingsHeading
        title="Custom fields"
        description="Define project-specific fields for work items and control which work types display them."
        control={
          isAdmin ? (
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              icon={<Icon icon={AddOutline} />}
              label="Create field"
              onClick={() => setEditorTarget({ mode: "create" })}
            />
          ) : undefined
        }
      />

      {isLoading && !config ? (
        <WorkitemsTableSkeleton rows={4} />
      ) : error && !config ? (
        <EmptyState title="Could not load custom fields" body={errorText(error)} />
      ) : fields.length === 0 ? (
        <EmptyState
          title="No custom fields yet"
          body="Add text, number, date, select, person, or URL fields tailored to your team's workflow."
          action={
            isAdmin ? (
              <Button
                variant="primary"
                size="md"
                stretch="auto"
                icon={<Icon icon={AddOutline} />}
                label="Create field"
                onClick={() => setEditorTarget({ mode: "create" })}
              />
            ) : undefined
          }
        />
      ) : (
        <div className="divide-y divide-subtle overflow-hidden rounded-lg border border-subtle bg-surface-1">
          {fields.map((field) => {
            const meta = FIELD_TYPE_META[field.field_type] ?? { label: field.field_type, icon: TextOutline };
            const FieldIcon = meta.icon;
            const scopedTypes = field.type_ids.map((id) => typeMap.get(id)).filter((t): t is TWorkType => Boolean(t));

            return (
              <div
                key={field.id}
                className={cn(
                  "flex flex-col justify-between gap-3 px-4 py-3.5 transition-colors hover:bg-layer-2/40 sm:flex-row sm:items-center",
                  !field.is_active && "opacity-70"
                )}
              >
                <div className="flex min-w-0 flex-1 items-start gap-3">
                  <span className="mt-0.5 inline-flex size-8 shrink-0 items-center justify-center rounded-md border border-subtle bg-layer-2 text-secondary">
                    <FieldIcon className="size-4" />
                  </span>
                  <div className="flex min-w-0 flex-1 flex-col gap-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-13 font-semibold text-primary">{field.name}</span>
                      <Badge size="xs" variant="neutral" label={meta.label} />
                      {!field.is_active && <Badge size="xs" variant="grey" label="Inactive" />}
                      {field.visible_to_customers && <Badge size="xs" variant="info" label="Customer visible" />}
                    </div>

                    {field.description && <p className="text-12 text-tertiary">{field.description}</p>}

                    <div className="flex flex-wrap items-center gap-1.5 text-11 text-tertiary">
                      <span>Applies to:</span>
                      {scopedTypes.length === 0 ? (
                        <span className="font-medium text-secondary">All work types</span>
                      ) : (
                        scopedTypes.map((wt) => (
                          <span
                            key={wt.id}
                            className="inline-flex items-center gap-1 rounded border border-subtle bg-layer-2 px-1.5 py-0.5 text-11 text-secondary"
                          >
                            <WorkTypeIconBadge workType={wt} size="sm" />
                            <span>{wt.name}</span>
                          </span>
                        ))
                      )}
                      {isSelectType(field.field_type) && field.options.length > 0 && (
                        <>
                          <span className="text-subtle mx-1">·</span>
                          <span>
                            {field.options.length} option{field.options.length === 1 ? "" : "s"}
                          </span>
                        </>
                      )}
                    </div>
                  </div>
                </div>

                {isAdmin && (
                  <div className="flex shrink-0 items-center gap-2 self-end sm:self-center">
                    <label className="flex cursor-pointer items-center gap-1.5 pr-1 text-12 text-secondary">
                      <Switch
                        size="sm"
                        checked={field.is_active}
                        onCheckedChange={(checked) => void toggleActive(field, checked)}
                        aria-label={`Toggle ${field.name} active`}
                      />
                      <span>{field.is_active ? "Active" : "Inactive"}</span>
                    </label>
                    <IconButton
                      variant="ghost"
                      size="sm"
                      aria-label={`Edit ${field.name}`}
                      icon={<Icon icon={EditOutline} />}
                      onClick={() => setEditorTarget({ mode: "edit", field })}
                    />
                    <IconButton
                      variant="ghost"
                      size="sm"
                      aria-label={`Delete ${field.name}`}
                      icon={<Icon icon={DeleteOutline} />}
                      onClick={() => setDeleteTarget(field)}
                    />
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {editorTarget && (
        <CustomFieldEditorModal
          key={editorTarget.mode === "edit" ? editorTarget.field.id : "create"}
          open
          mode={editorTarget.mode}
          initial={editorTarget.mode === "edit" ? editorTarget.field : undefined}
          workTypes={workTypes}
          onClose={() => setEditorTarget(null)}
          onSave={async (payload) => {
            if (editorTarget.mode === "create") {
              const tempId = `temp-${Date.now()}`;
              const optimistic: TCustomField = {
                id: tempId,
                name: payload.name,
                field_type: payload.field_type,
                description: payload.description,
                options: payload.options,
                sort_order: 65535,
                is_active: payload.is_active,
                type_ids: payload.type_ids,
                visible_to_customers: payload.visible_to_customers,
              };
              await runOptimisticConfigMutation(
                mutate,
                config,
                (cfg) => ({ ...cfg, custom_fields: [...cfg.custom_fields, optimistic] }),
                () => workitemsAdminService.createField(workspaceSlug, projectId, payload),
                (cfg, created) => ({
                  ...cfg,
                  custom_fields: cfg.custom_fields.map((f) => (f.id === tempId ? created : f)),
                })
              );
              setToast({ type: "success", title: "Custom field created", message: payload.name });
            } else {
              const id = editorTarget.field.id;
              await runOptimisticConfigMutation(
                mutate,
                config,
                (cfg) => ({
                  ...cfg,
                  custom_fields: cfg.custom_fields.map((f) =>
                    f.id === id
                      ? {
                          ...f,
                          name: payload.name,
                          description: payload.description,
                          options: payload.options,
                          type_ids: payload.type_ids,
                          is_active: payload.is_active,
                          visible_to_customers: payload.visible_to_customers,
                        }
                      : f
                  ),
                }),
                () =>
                  workitemsAdminService.updateField(workspaceSlug, projectId, id, {
                    name: payload.name,
                    description: payload.description,
                    options: payload.options,
                    type_ids: payload.type_ids,
                    is_active: payload.is_active,
                    visible_to_customers: payload.visible_to_customers,
                  }),
                (cfg, updated) => ({
                  ...cfg,
                  custom_fields: cfg.custom_fields.map((f) => (f.id === id ? updated : f)),
                })
              );
              setToast({ type: "success", title: "Custom field updated", message: payload.name });
            }
            setEditorTarget(null);
          }}
        />
      )}

      <ConfirmDeleteModal
        open={Boolean(deleteTarget)}
        title="Delete custom field"
        loading={deleting}
        description={
          deleteTarget ? (
            <div className="flex flex-col gap-2">
              <p>
                Are you sure you want to delete{" "}
                <strong className="font-semibold text-primary">{deleteTarget.name}</strong>?
              </p>
              <p className="rounded-md border border-danger-strong/40 bg-danger-subtle px-3 py-2 text-12 text-danger-primary">
                Warning: all values saved for this custom field across every work item in this project will be
                permanently deleted.
              </p>
            </div>
          ) : null
        }
        onClose={() => setDeleteTarget(null)}
        onConfirm={() => void handleDelete()}
      />
    </div>
  );
}

function CustomFieldEditorModal({
  open,
  mode,
  initial,
  workTypes,
  onClose,
  onSave,
}: {
  open: boolean;
  mode: "create" | "edit";
  initial?: TCustomField;
  workTypes: TWorkType[];
  onClose: () => void;
  onSave: (payload: {
    name: string;
    field_type: TCustomFieldType;
    description: string;
    options: TCustomFieldOption[];
    type_ids: string[];
    is_active: boolean;
    visible_to_customers: boolean;
  }) => Promise<void>;
}) {
  const [name, setName] = useState(initial?.name ?? "");
  const [fieldType, setFieldType] = useState<TCustomFieldType>(initial?.field_type ?? "text");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [options, setOptions] = useState<TCustomFieldOption[]>(initial?.options ?? []);
  const [newOptionLabel, setNewOptionLabel] = useState("");
  const [newOptionColor, setNewOptionColor] = useState(LABEL_COLOR_OPTIONS[0]);
  const [typeIds, setTypeIds] = useState<string[]>(initial?.type_ids ?? []);
  const [isActive, setIsActive] = useState<boolean>(initial?.is_active ?? true);
  const [visibleToCustomers, setVisibleToCustomers] = useState<boolean>(initial?.visible_to_customers ?? false);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const addOption = () => {
    const label = newOptionLabel.trim();
    if (!label) return;
    setOptions((prev) => [...prev, { id: makeOptionId(), label, color: newOptionColor }]);
    setNewOptionLabel("");
    const nextColorIndex = (options.length + 1) % LABEL_COLOR_OPTIONS.length;
    setNewOptionColor(LABEL_COLOR_OPTIONS[nextColorIndex]);
  };

  const moveOption = (index: number, delta: -1 | 1) => {
    const target = index + delta;
    if (target < 0 || target >= options.length) return;
    setOptions((prev) => {
      const copy = [...prev];
      const [item] = copy.splice(index, 1);
      copy.splice(target, 0, item);
      return copy;
    });
  };

  const updateOption = (index: number, patch: Partial<TCustomFieldOption>) => {
    setOptions((prev) => prev.map((opt, idx) => (idx === index ? { ...opt, ...patch } : opt)));
  };

  const removeOption = (index: number) => {
    setOptions((prev) => prev.filter((_, idx) => idx !== index));
  };

  const toggleWorkType = (typeId: string) => {
    setTypeIds((prev) => (prev.includes(typeId) ? prev.filter((id) => id !== typeId) : [...prev, typeId]));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      setFormError("Field name is required.");
      return;
    }
    const cleanedOptions = isSelectType(fieldType)
      ? options.map((o) => ({ ...o, label: o.label.trim() })).filter((o) => o.label.length > 0)
      : [];
    if (isSelectType(fieldType) && cleanedOptions.length === 0) {
      setFormError("Add at least one option for a select field.");
      return;
    }

    setFormError(null);
    setSaving(true);
    try {
      await onSave({
        name: trimmed,
        field_type: fieldType,
        description: description.trim(),
        options: cleanedOptions,
        type_ids: typeIds,
        is_active: isActive,
        visible_to_customers: visibleToCustomers,
      });
    } catch (err) {
      const msg = errorText(err);
      setFormError(msg);
      setToast({ type: "error", title: "Could not save custom field", message: msg });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      wide
      title={mode === "create" ? "Create custom field" : `Edit ${initial?.name ?? "custom field"}`}
      onClose={saving ? () => undefined : onClose}
      footer={
        <>
          <Button variant="secondary" size="md" stretch="auto" label="Cancel" disabled={saving} onClick={onClose} />
          <Button
            type="submit"
            form="custom-field-editor-form"
            variant="primary"
            size="md"
            stretch="auto"
            label={mode === "create" ? "Create field" : "Save changes"}
            loading={saving}
          />
        </>
      }
    >
      <form id="custom-field-editor-form" onSubmit={(e) => void handleSubmit(e)} className="flex flex-col gap-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Name">
            <TextInput
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Environment, Severity, Target date"
              maxLength={255}
            />
          </Field>

          <Field label="Field type" hint={mode === "edit" ? "Field type cannot be changed after creation." : undefined}>
            <SelectInput
              value={fieldType}
              disabled={mode === "edit"}
              onChange={(e) => setFieldType(e.target.value as TCustomFieldType)}
            >
              {FIELD_TYPE_ORDER.map((t) => (
                <option key={t} value={t}>
                  {FIELD_TYPE_META[t].label}
                </option>
              ))}
            </SelectInput>
          </Field>
        </div>

        <Field label="Description">
          <TextInput
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Optional helper text shown to team members"
            maxLength={500}
          />
        </Field>

        {isSelectType(fieldType) && (
          <div className="flex flex-col gap-2 rounded-lg border border-subtle bg-layer-2/50 p-3">
            <div className="flex items-center justify-between">
              <span className="text-12 font-medium text-secondary">Options</span>
              <span className="text-11 text-tertiary">
                {options.length} option{options.length === 1 ? "" : "s"}
              </span>
            </div>

            {options.length > 0 && (
              <div className="flex flex-col gap-1.5">
                {options.map((opt, index) => (
                  <div
                    key={opt.id}
                    className="flex items-center gap-2 rounded-md border border-subtle bg-surface-1 p-1.5"
                  >
                    <label className="relative flex size-6 shrink-0 cursor-pointer items-center justify-center">
                      <span
                        className="size-4 rounded-full border border-subtle"
                        style={{ backgroundColor: opt.color || "#ABB8C3" }}
                      />
                      <input
                        type="color"
                        aria-label={`Color for ${opt.label || "option"}`}
                        value={opt.color || "#ABB8C3"}
                        onChange={(e) => updateOption(index, { color: e.target.value })}
                        className="absolute inset-0 cursor-pointer opacity-0"
                      />
                    </label>
                    <TextInput
                      value={opt.label}
                      onChange={(e) => updateOption(index, { label: e.target.value })}
                      placeholder="Option label"
                      maxLength={100}
                      className="h-7 flex-1 border-transparent bg-transparent px-1.5 focus:border-accent-strong focus:bg-surface-1"
                    />
                    <div className="flex items-center gap-0.5">
                      <IconButton
                        variant="ghost"
                        size="xs"
                        aria-label="Move up"
                        disabled={index === 0}
                        icon={<Icon icon={ChevronUpOutline} />}
                        onClick={() => moveOption(index, -1)}
                      />
                      <IconButton
                        variant="ghost"
                        size="xs"
                        aria-label="Move down"
                        disabled={index === options.length - 1}
                        icon={<Icon icon={ChevronDownOutline} />}
                        onClick={() => moveOption(index, 1)}
                      />
                      <IconButton
                        variant="ghost"
                        size="xs"
                        aria-label={`Remove ${opt.label || "option"}`}
                        icon={<Icon icon={DeleteOutline} />}
                        onClick={() => removeOption(index)}
                      />
                    </div>
                  </div>
                ))}
              </div>
            )}

            <div className="mt-1 flex items-center gap-2">
              <div className="flex items-center gap-1">
                {LABEL_COLOR_OPTIONS.slice(0, 6).map((c) => (
                  <button
                    key={c}
                    type="button"
                    aria-label={`Pick color ${c}`}
                    onClick={() => setNewOptionColor(c)}
                    className={cn(
                      "size-4 rounded-full border transition-transform",
                      newOptionColor === c ? "border-primary ring-primary scale-125 ring-1" : "border-subtle"
                    )}
                    style={{ backgroundColor: c }}
                  />
                ))}
              </div>
              <TextInput
                value={newOptionLabel}
                onChange={(e) => setNewOptionLabel(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    addOption();
                  }
                }}
                placeholder="New option label..."
                maxLength={100}
                className="flex-1"
              />
              <Button
                variant="secondary"
                size="sm"
                stretch="auto"
                label="Add"
                disabled={!newOptionLabel.trim()}
                onClick={addOption}
              />
            </div>
          </div>
        )}

        <div className="flex flex-col gap-2">
          <div className="flex items-center justify-between">
            <span className="text-12 font-medium text-secondary">Applies to work types</span>
            {typeIds.length > 0 && (
              <button
                type="button"
                onClick={() => setTypeIds([])}
                className="text-11 font-medium text-accent-primary hover:underline"
              >
                Reset to all types
              </button>
            )}
          </div>
          <div className="grid grid-cols-1 gap-1.5 rounded-lg border border-subtle bg-layer-2/40 p-2.5 sm:grid-cols-2">
            {workTypes.map((wt) => {
              const checked = typeIds.includes(wt.id);
              return (
                <label
                  key={wt.id}
                  className={cn(
                    "flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-12 transition-colors",
                    checked ? "shadow-2xs bg-surface-1 text-primary" : "text-secondary hover:bg-surface-1/60"
                  )}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => toggleWorkType(wt.id)}
                    className="size-3.5 accent-[var(--color-accent-primary,#3f76ff)]"
                  />
                  <WorkTypeIconBadge workType={wt} size="sm" />
                  <span className="truncate">{wt.name}</span>
                </label>
              );
            })}
          </div>
          <span className="text-11 text-tertiary">
            {typeIds.length === 0
              ? "No specific work types selected — this field applies to all work types."
              : `Shown only on the ${typeIds.length} selected work type(s).`}
          </span>
        </div>

        <div className="flex flex-col gap-2.5 rounded-lg border border-subtle bg-surface-1 p-3">
          <div className="flex items-center justify-between gap-3">
            <label htmlFor="custom-field-active-switch" className="flex cursor-pointer flex-col">
              <span className="text-13 font-medium text-primary">Active</span>
              <span className="text-11 text-tertiary">Inactive fields are hidden from work item forms.</span>
            </label>
            <Switch id="custom-field-active-switch" size="md" checked={isActive} onCheckedChange={setIsActive} />
          </div>

          <div className="border-t border-subtle pt-2.5">
            <div className="flex items-center justify-between gap-3">
              <label htmlFor="custom-field-customer-switch" className="flex cursor-pointer flex-col">
                <span className="text-13 font-medium text-primary">Visible to customers</span>
                <span className="text-11 text-tertiary">Expose this field on the support portal.</span>
              </label>
              <Switch
                id="custom-field-customer-switch"
                size="md"
                checked={visibleToCustomers}
                onCheckedChange={setVisibleToCustomers}
              />
            </div>
          </div>
        </div>

        {formError && <p className="text-12 text-danger-primary">{formError}</p>}
      </form>
    </Modal>
  );
}
