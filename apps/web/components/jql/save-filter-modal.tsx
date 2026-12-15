/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import { CloseOutline } from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import type { TSavedFilter, TSavedFilterShare } from "@/services/jql.service";
import { jqlService } from "@/services/jql.service";

type SaveFilterModalProps = {
  open: boolean;
  workspaceSlug: string;
  jql: string;
  projects: { id: string; identifier: string; name: string }[];
  editingFilter?: TSavedFilter | null;
  onClose: () => void;
  onSaved: (filter: TSavedFilter) => void;
};

export function SaveFilterModal({
  open,
  workspaceSlug,
  jql,
  projects,
  editingFilter,
  onClose,
  onSaved,
}: SaveFilterModalProps) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [shared, setShared] = useState<TSavedFilterShare>("private");
  const [projectId, setProjectId] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    if (editingFilter) {
      setName(editingFilter.name);
      setDescription(editingFilter.description);
      setShared(editingFilter.shared);
      setProjectId(editingFilter.project_id ?? projects[0]?.id ?? "");
    } else {
      setName("");
      setDescription("");
      setShared("private");
      setProjectId(projects[0]?.id ?? "");
    }
    setError(null);
  }, [open, editingFilter, projects]);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      setError("Please enter a filter name.");
      return;
    }
    if (shared === "project" && !projectId) {
      setError("Please choose a project to share with.");
      return;
    }

    setSaving(true);
    setError(null);
    try {
      const payload = {
        name: trimmed,
        jql,
        description: description.trim(),
        shared,
        project_id: shared === "project" ? projectId : null,
      };
      const saved = editingFilter
        ? await jqlService.updateFilter(workspaceSlug, editingFilter.id, payload)
        : await jqlService.createFilter(workspaceSlug, payload);
      setToast({
        type: "success",
        title: editingFilter ? "Filter updated" : "Filter saved",
        message: saved.name,
      });
      onSaved(saved);
      onClose();
    } catch (err: unknown) {
      const msg =
        err && typeof err === "object" && "detail" in err
          ? String((err as { detail: unknown }).detail)
          : "Could not save filter.";
      setError(msg);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-label={editingFilter ? "Edit filter" : "Save filter"}
    >
      <div className="shadow-xl w-full max-w-md rounded-lg border border-subtle bg-surface-1">
        <div className="flex items-center justify-between border-b border-subtle px-4 py-3">
          <h3 className="text-14 font-semibold text-primary">{editingFilter ? "Edit filter" : "Save filter"}</h3>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-tertiary hover:bg-layer-1 hover:text-primary"
            aria-label="Close"
          >
            <CloseOutline className="size-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="flex flex-col gap-3 p-4">
          <label className="flex flex-col gap-1">
            <span className="text-12 font-medium text-secondary">Filter name</span>
            <input
              type="text"
              // oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor)
              autoFocus
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Sprint bugs unassigned"
              className="h-8 rounded-md border border-subtle bg-surface-1 px-2.5 text-13 text-primary outline-none placeholder:text-placeholder focus:border-accent-strong"
            />
          </label>

          <label className="flex flex-col gap-1">
            <span className="text-12 font-medium text-secondary">Description</span>
            <textarea
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Optional description"
              className="rounded-md border border-subtle bg-surface-1 px-2.5 py-1.5 text-13 text-primary outline-none placeholder:text-placeholder focus:border-accent-strong"
            />
          </label>

          <label className="flex flex-col gap-1">
            <span className="text-12 font-medium text-secondary">Visibility</span>
            <select
              value={shared}
              onChange={(e) => setShared(e.target.value as TSavedFilterShare)}
              className="h-8 rounded-md border border-subtle bg-surface-1 px-2.5 text-13 text-primary outline-none focus:border-accent-strong"
            >
              <option value="private">Private (only me)</option>
              <option value="project">Project members</option>
              <option value="workspace">Workspace members</option>
            </select>
          </label>

          {shared === "project" && (
            <label className="flex flex-col gap-1">
              <span className="text-12 font-medium text-secondary">Project</span>
              <select
                value={projectId}
                onChange={(e) => setProjectId(e.target.value)}
                className="h-8 rounded-md border border-subtle bg-surface-1 px-2.5 text-13 text-primary outline-none focus:border-accent-strong"
              >
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.identifier} · {p.name}
                  </option>
                ))}
              </select>
            </label>
          )}

          <div className="flex flex-col gap-1">
            <span className="text-12 font-medium text-secondary">JQL</span>
            <code className="font-mono max-h-20 overflow-y-auto rounded border border-subtle bg-layer-1 px-2.5 py-1.5 text-11 text-secondary">
              {jql || "(all work items)"}
            </code>
          </div>

          {error && <p className="text-12 text-danger-primary">{error}</p>}

          <div className="mt-1 flex justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              className="h-8 rounded-md border border-subtle px-3 text-12 font-medium text-secondary hover:bg-layer-1"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="h-8 rounded-md bg-accent-primary px-3 text-12 font-medium text-on-color hover:opacity-90 disabled:opacity-60"
            >
              {saving ? "Saving…" : editingFilter ? "Update" : "Save"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
