/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useRef, useState } from "react";
import useSWR from "swr";
import { CloseOutline, DeleteOutline, TemplatesOutline } from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import type { TChecklistTemplate } from "@/services/checklists.service";
import { checklistsService } from "@/services/checklists.service";

export function errorText(err: unknown): string {
  if (typeof err === "string" && err) return err;
  if (err && typeof err === "object") {
    const record = err as Record<string, unknown>;
    if (typeof record.detail === "string") return record.detail;
    const first = Object.values(record)[0];
    if (Array.isArray(first) && first.length > 0) return String(first[0]);
    if (typeof first === "string" && first) return first;
  }
  return "Something went wrong";
}

export function useChecklistTemplates(workspaceSlug: string, projectId: string, enabled = true) {
  return useSWR(
    enabled && workspaceSlug && projectId ? ["checklist-templates", workspaceSlug, projectId] : null,
    () => checklistsService.listTemplates(workspaceSlug, projectId),
    { revalidateOnFocus: false }
  );
}

export function ApplyTemplateModal({
  open,
  onClose,
  workspaceSlug,
  projectId,
  onApply,
}: {
  open: boolean;
  onClose: () => void;
  workspaceSlug: string;
  projectId: string;
  onApply: (template: TChecklistTemplate) => Promise<void>;
}) {
  const { data, isLoading, mutate } = useChecklistTemplates(workspaceSlug, projectId, open);
  const [applyingId, setApplyingId] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const templates = data?.results ?? [];

  const handleDelete = async (e: React.MouseEvent, template: TChecklistTemplate) => {
    e.stopPropagation();
    const previous = data;
    if (data) {
      void mutate({ results: data.results.filter((t) => t.id !== template.id) }, { revalidate: false });
    }
    try {
      await checklistsService.deleteTemplate(workspaceSlug, projectId, template.id);
      setToast({ type: "success", title: "Template deleted", message: template.name });
    } catch (err) {
      if (previous) void mutate(previous, { revalidate: false });
      setToast({ type: "error", title: "Could not delete template", message: errorText(err) });
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <button type="button" aria-label="Close modal" onClick={onClose} className="fixed inset-0 bg-black/40" />
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Apply checklist template"
        className="shadow-xl relative z-10 w-full max-w-md overflow-hidden rounded-lg border border-subtle bg-surface-1"
      >
        <div className="flex items-center justify-between border-b border-subtle px-4 py-3">
          <div className="flex items-center gap-2">
            <TemplatesOutline className="size-4 text-accent-primary" />
            <h3 className="text-14 font-semibold text-primary">Apply checklist template</h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="rounded p-1 text-tertiary hover:bg-layer-2 hover:text-primary"
          >
            <CloseOutline className="size-4" />
          </button>
        </div>

        <div className="max-h-80 overflow-y-auto p-2">
          {isLoading ? (
            <p className="px-3 py-6 text-center text-12 text-tertiary">Loading templates...</p>
          ) : templates.length === 0 ? (
            <p className="px-3 py-6 text-center text-12 text-tertiary">
              No templates yet. Save any checklist as a template from its menu.
            </p>
          ) : (
            <ul className="flex flex-col gap-1">
              {templates.map((template) => (
                <li key={template.id} className="group flex items-center gap-1 rounded-md hover:bg-layer-1">
                  <button
                    type="button"
                    disabled={applyingId !== null}
                    onClick={async () => {
                      setApplyingId(template.id);
                      try {
                        await onApply(template);
                        onClose();
                      } finally {
                        setApplyingId(null);
                      }
                    }}
                    className="flex min-w-0 flex-1 items-center justify-between gap-2 px-3 py-2 text-left"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <span className="truncate text-13 font-medium text-primary">{template.name}</span>
                        {template.is_workspace && (
                          <span className="py-0.2 rounded bg-layer-2 px-1.5 text-10 text-tertiary">Workspace</span>
                        )}
                      </div>
                      <p className="mt-0.5 truncate text-11 text-tertiary">
                        {template.items.length} item{template.items.length === 1 ? "" : "s"}
                      </p>
                    </div>
                    {applyingId === template.id && (
                      <span className="shrink-0 text-11 text-accent-primary">Applying...</span>
                    )}
                  </button>
                  <button
                    type="button"
                    onClick={(e) => void handleDelete(e, template)}
                    title="Delete template"
                    aria-label={`Delete ${template.name}`}
                    className="mr-2 rounded p-1.5 text-tertiary opacity-0 transition-opacity group-hover:opacity-100 hover:bg-danger-subtle hover:text-danger-primary"
                  >
                    <DeleteOutline className="size-3.5" />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}

export function SaveTemplateModal({
  open,
  onClose,
  defaultName,
  itemCount,
  onSave,
}: {
  open: boolean;
  onClose: () => void;
  defaultName: string;
  itemCount: number;
  onSave: (name: string, isWorkspace: boolean) => Promise<void>;
}) {
  const [name, setName] = useState(defaultName);
  const [isWorkspace, setIsWorkspace] = useState(false);
  const [saving, setSaving] = useState(false);
  const nameInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (open) {
      setName(defaultName);
      setIsWorkspace(false);
      requestAnimationFrame(() => nameInputRef.current?.focus());
    }
  }, [open, defaultName]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !saving) onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, saving, onClose]);

  if (!open) return null;

  const trimmed = name.trim();

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <button
        type="button"
        aria-label="Close modal"
        disabled={saving}
        onClick={onClose}
        className="fixed inset-0 bg-black/40"
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Save as checklist template"
        className="shadow-xl relative z-10 w-full max-w-sm overflow-hidden rounded-lg border border-subtle bg-surface-1"
      >
        <div className="flex items-center justify-between border-b border-subtle px-4 py-3">
          <h3 className="text-14 font-semibold text-primary">Save as template</h3>
          <button
            type="button"
            disabled={saving}
            onClick={onClose}
            aria-label="Close"
            className="rounded p-1 text-tertiary hover:bg-layer-2 hover:text-primary"
          >
            <CloseOutline className="size-4" />
          </button>
        </div>

        <form
          className="flex flex-col gap-3 p-4"
          onSubmit={async (e) => {
            e.preventDefault();
            if (!trimmed || saving) return;
            setSaving(true);
            try {
              await onSave(trimmed, isWorkspace);
              onClose();
            } finally {
              setSaving(false);
            }
          }}
        >
          <label className="flex flex-col gap-1">
            <span className="text-12 font-medium text-secondary">Template name</span>
            <input
              ref={nameInputRef}
              value={name}
              maxLength={255}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Release checklist"
              className="h-8 rounded-md border border-subtle bg-surface-1 px-2.5 text-13 text-primary outline-none focus:border-accent-strong"
            />
          </label>

          <label className="flex items-center gap-2 text-12 text-secondary">
            <input
              type="checkbox"
              checked={isWorkspace}
              onChange={(e) => setIsWorkspace(e.target.checked)}
              className="size-3.5 rounded border-subtle"
            />
            <span>Available across all projects in workspace</span>
          </label>

          <p className="text-11 text-tertiary">
            Saves {itemCount} item{itemCount === 1 ? "" : "s"} (with mandatory flags).
          </p>

          <div className="flex justify-end gap-2 pt-1">
            <button
              type="button"
              disabled={saving}
              onClick={onClose}
              className="rounded-md border border-subtle px-3 py-1.5 text-12 font-medium text-secondary hover:bg-layer-1"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={!trimmed || saving || itemCount === 0}
              className="rounded-md bg-accent-primary px-3 py-1.5 text-12 font-medium text-on-color disabled:opacity-50"
            >
              {saving ? "Saving..." : "Save template"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
