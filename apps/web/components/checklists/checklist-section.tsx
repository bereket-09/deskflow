/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { observer } from "mobx-react";
import useSWR, { useSWRConfig } from "swr";
import {
  AddOutline,
  CheckSquareOutline,
  DeleteOutline,
  HideOutline,
  MoreHorizontalOutline,
  ShowOutline,
  TemplatesOutline,
} from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import { cn } from "@plane/utils";
import { useMember } from "@/hooks/store/use-member";
import type {
  TBulkChecklistProgress,
  TChecklist,
  TChecklistItem,
  TChecklistItemUpdatePayload,
  TChecklistsResponse,
  TChecklistTemplate,
} from "@/services/checklists.service";
import { checklistsService } from "@/services/checklists.service";
import { checklistProgressKey } from "./checklist-badge";
import { ChecklistItemRow } from "./checklist-item-row";
import { ApplyTemplateModal, SaveTemplateModal, errorText } from "./checklist-template-modals";

export type ChecklistSectionProps = {
  workspaceSlug: string;
  projectId: string;
  issueId: string;
  disabled?: boolean;
};

function recomputeSummary(results: TChecklist[]): Omit<TChecklistsResponse, "results"> {
  let done = 0;
  let total = 0;
  let incompleteMandatory = 0;
  for (const cl of results) {
    for (const item of cl.items) {
      total += 1;
      if (item.is_checked) done += 1;
      else if (item.is_mandatory) incompleteMandatory += 1;
    }
  }
  return { progress: { done, total }, incomplete_mandatory: incompleteMandatory };
}

function withRecalculatedProgress(results: TChecklist[]): TChecklistsResponse {
  const updatedLists = results.map((cl) => ({
    ...cl,
    progress: {
      done: cl.items.filter((i) => i.is_checked).length,
      total: cl.items.length,
    },
  }));
  return {
    results: updatedLists,
    ...recomputeSummary(updatedLists),
  };
}

function reorderList<T extends { id: string }>(
  items: T[],
  sourceId: string,
  targetId: string,
  edge: "top" | "bottom"
): T[] {
  const fromIndex = items.findIndex((i) => i.id === sourceId);
  const targetIndex = items.findIndex((i) => i.id === targetId);
  if (fromIndex === -1 || targetIndex === -1 || fromIndex === targetIndex) return items;

  const next = [...items];
  const [moved] = next.splice(fromIndex, 1);
  const adjustedTarget = next.findIndex((i) => i.id === targetId);
  const insertAt = edge === "top" ? adjustedTarget : adjustedTarget + 1;
  next.splice(insertAt, 0, moved);
  return next;
}

/** Jira-style Checklist block for work item details: named checklists, inline editing, DnD, templates. */
export const ChecklistSection = observer(function ChecklistSection({
  workspaceSlug,
  projectId,
  issueId,
  disabled = false,
}: ChecklistSectionProps) {
  const key =
    workspaceSlug && projectId && issueId ? (["checklists", workspaceSlug, projectId, issueId] as const) : null;
  const { data, error, mutate } = useSWR(key, () => checklistsService.list(workspaceSlug, projectId, issueId), {
    revalidateOnFocus: false,
  });
  const { mutate: globalMutate } = useSWRConfig();

  const {
    getUserDetails,
    project: { getProjectMemberIds, fetchProjectMembers },
  } = useMember();

  useEffect(() => {
    if (workspaceSlug && projectId && !getProjectMemberIds(projectId, false)) {
      void fetchProjectMembers(workspaceSlug, projectId);
    }
  }, [workspaceSlug, projectId, getProjectMemberIds, fetchProjectMembers]);

  const memberIds = useMemo(() => getProjectMemberIds(projectId, false) ?? [], [getProjectMemberIds, projectId]);

  const [hideChecked, setHideChecked] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [applyOpen, setApplyOpen] = useState(false);
  const [saveTarget, setSaveTarget] = useState<TChecklist | null>(null);
  const [addingList, setAddingList] = useState(false);
  const [newListName, setNewListName] = useState("");
  const menuRef = useRef<HTMLDivElement | null>(null);
  const newListInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (addingList) requestAnimationFrame(() => newListInputRef.current?.focus());
  }, [addingList]);

  useEffect(() => {
    if (!menuOpen) return;
    const onDown = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) setMenuOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [menuOpen]);

  const syncBulkBadge = useCallback(
    (progress: { done: number; total: number }) => {
      const pKey = checklistProgressKey(workspaceSlug, projectId);
      if (!pKey) return;
      void globalMutate(
        pKey,
        (prev: TBulkChecklistProgress | undefined) => {
          if (!prev) return prev;
          const next = { ...prev };
          if (progress.total === 0) delete next[issueId];
          else next[issueId] = progress;
          return next;
        },
        { revalidate: false }
      );
    },
    [globalMutate, workspaceSlug, projectId, issueId]
  );

  // Guests / non-members get 404: hide cleanly
  if (error) return null;

  const checklists = data?.results ?? [];
  const totalProgress = data?.progress ?? { done: 0, total: 0 };
  const incompleteMandatory = data?.incomplete_mandatory ?? 0;
  const pct = totalProgress.total > 0 ? Math.round((totalProgress.done / totalProgress.total) * 100) : 0;
  const isComplete = totalProgress.total > 0 && totalProgress.done === totalProgress.total;

  const runOptimistic = async (
    optimisticResults: (prev: TChecklistsResponse) => TChecklist[],
    action: () => Promise<unknown>,
    reconcile?: (prev: TChecklistsResponse, result: unknown) => TChecklistsResponse
  ) => {
    const previous = data;
    if (previous) {
      const nextState = withRecalculatedProgress(optimisticResults(previous));
      void mutate(nextState, { revalidate: false });
      syncBulkBadge(nextState.progress);
    }
    try {
      const result = await action();
      if (previous && reconcile) {
        const nextState = reconcile(previous, result);
        void mutate(nextState, { revalidate: false });
        syncBulkBadge(nextState.progress);
      } else {
        const refreshed = await mutate();
        if (refreshed) syncBulkBadge(refreshed.progress);
      }
    } catch (err) {
      if (previous) {
        void mutate(previous, { revalidate: false });
        syncBulkBadge(previous.progress);
      }
      setToast({ type: "error", title: "Checklist update failed", message: errorText(err) });
    }
  };

  const handleToggleItem = (item: TChecklistItem) => {
    const nextChecked = !item.is_checked;
    const nextStatus = nextChecked
      ? item.status === "skipped"
        ? "skipped"
        : "done"
      : item.status === "done"
        ? "open"
        : item.status;
    void runOptimistic(
      (prev) =>
        prev.results.map((cl) =>
          cl.id !== item.checklist
            ? cl
            : {
                ...cl,
                items: cl.items.map((i) =>
                  i.id === item.id ? { ...i, is_checked: nextChecked, status: nextStatus } : i
                ),
              }
        ),
      () => checklistsService.updateItem(workspaceSlug, projectId, item.id, { is_checked: nextChecked })
    );
  };

  const handleUpdateItem = (itemId: string, patch: TChecklistItemUpdatePayload) => {
    void runOptimistic(
      (prev) =>
        prev.results.map((cl) => ({
          ...cl,
          items: cl.items.map((i) => {
            if (i.id !== itemId) return i;
            const nextAssignee =
              "assignee_id" in patch
                ? patch.assignee_id
                  ? (() => {
                      const u = getUserDetails(patch.assignee_id);
                      return u
                        ? {
                            id: u.id,
                            display_name: u.display_name,
                            first_name: u.first_name,
                            last_name: u.last_name,
                            avatar_url: u.avatar_url ?? null,
                          }
                        : i.assignee;
                    })()
                  : null
                : i.assignee;
            let nextChecked = i.is_checked;
            if ("status" in patch && patch.status) {
              if (patch.status === "done") nextChecked = true;
              else if (patch.status === "open" || patch.status === "in_progress" || patch.status === "blocked")
                nextChecked = false;
            }
            return {
              ...i,
              ...patch,
              is_checked: "is_checked" in patch ? Boolean(patch.is_checked) : nextChecked,
              assignee: nextAssignee,
            };
          }),
        })),
      () => checklistsService.updateItem(workspaceSlug, projectId, itemId, patch)
    );
  };

  const handleDeleteItem = (item: TChecklistItem) => {
    void runOptimistic(
      (prev) =>
        prev.results.map((cl) =>
          cl.id !== item.checklist ? cl : { ...cl, items: cl.items.filter((i) => i.id !== item.id) }
        ),
      () => checklistsService.deleteItem(workspaceSlug, projectId, item.id)
    );
  };

  const handleReorderItems = (checklistId: string, sourceId: string, targetId: string, edge: "top" | "bottom") => {
    const cl = checklists.find((c) => c.id === checklistId);
    if (!cl) return;
    const reordered = reorderList(cl.items, sourceId, targetId, edge);
    const ids = reordered.map((i) => i.id);
    void runOptimistic(
      (prev) => prev.results.map((c) => (c.id !== checklistId ? c : { ...c, items: reordered })),
      () => checklistsService.reorderItems(workspaceSlug, projectId, ids)
    );
  };

  const handleAddItems = async (checklistId: string | null, rawText: string) => {
    const lines = rawText
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean);
    if (lines.length === 0) return;

    // Auto-create the default checklist if the issue has none yet.
    if (!checklistId) {
      try {
        const createdList = await checklistsService.createChecklist(workspaceSlug, projectId, issueId, {
          name: "Checklist",
        });
        await checklistsService.addItems(workspaceSlug, projectId, createdList.id, { text: lines.join("\n") });
        const refreshed = await mutate();
        if (refreshed) syncBulkBadge(refreshed.progress);
      } catch (err) {
        setToast({ type: "error", title: "Could not add checklist item", message: errorText(err) });
      }
      return;
    }

    const now = new Date().toISOString();
    const optimisticItems: TChecklistItem[] = lines.map((line, idx) => ({
      id: `temp-${Date.now()}-${idx}`,
      checklist: checklistId,
      issue: issueId,
      project: projectId,
      text: line,
      is_checked: false,
      checked_by: null,
      checked_at: null,
      is_mandatory: false,
      assignee: null,
      assignee_id: null,
      due_date: null,
      sort_order: 999999 + idx,
      status: "open",
      created_at: now,
      updated_at: now,
    }));

    await runOptimistic(
      (prev) =>
        prev.results.map((cl) => (cl.id !== checklistId ? cl : { ...cl, items: [...cl.items, ...optimisticItems] })),
      () => checklistsService.addItems(workspaceSlug, projectId, checklistId, { text: lines.join("\n") })
    );
  };

  const handleCreateChecklist = async (name: string) => {
    const trimmed = name.trim();
    if (!trimmed) return;
    setAddingList(false);
    setNewListName("");
    try {
      await checklistsService.createChecklist(workspaceSlug, projectId, issueId, { name: trimmed });
      await mutate();
    } catch (err) {
      setToast({ type: "error", title: "Could not create checklist", message: errorText(err) });
    }
  };

  const handleRenameChecklist = (checklistId: string, name: string) => {
    const trimmed = name.trim();
    if (!trimmed) return;
    void runOptimistic(
      (prev) => prev.results.map((cl) => (cl.id === checklistId ? { ...cl, name: trimmed } : cl)),
      () => checklistsService.updateChecklist(workspaceSlug, projectId, checklistId, { name: trimmed })
    );
  };

  const handleDeleteChecklist = (checklist: TChecklist) => {
    void runOptimistic(
      (prev) => prev.results.filter((cl) => cl.id !== checklist.id),
      () => checklistsService.deleteChecklist(workspaceSlug, projectId, checklist.id)
    );
  };

  const handleApplyTemplate = async (template: TChecklistTemplate) => {
    try {
      const res = await checklistsService.applyTemplate(workspaceSlug, projectId, issueId, {
        template_id: template.id,
      });
      const refreshed = await mutate();
      syncBulkBadge(refreshed?.progress ?? res.progress);
      setToast({ type: "success", title: "Template applied", message: template.name });
    } catch (err) {
      setToast({ type: "error", title: "Could not apply template", message: errorText(err) });
    }
  };

  const handleSaveTemplate = async (checklist: TChecklist, templateName: string, isWorkspace: boolean) => {
    try {
      await checklistsService.createTemplate(workspaceSlug, projectId, {
        name: templateName,
        is_workspace: isWorkspace,
        items: checklist.items.map((i) => ({ text: i.text, is_mandatory: i.is_mandatory })),
      });
      void globalMutate(["checklist-templates", workspaceSlug, projectId]);
      setToast({ type: "success", title: "Template saved", message: templateName });
    } catch (err) {
      setToast({ type: "error", title: "Could not save template", message: errorText(err) });
    }
  };

  const defaultSaveCandidate = checklists.find((c) => c.items.length > 0) ?? null;

  return (
    <div className="flex flex-col gap-2.5">
      {/* Header row */}
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <CheckSquareOutline className="size-4 text-tertiary" />
          <span className="text-caption-md-medium text-primary">Checklist</span>
          {totalProgress.total > 0 && (
            <span
              className={cn(
                "py-0.2 rounded px-1.5 text-11 font-medium tabular-nums",
                isComplete ? "bg-success-subtle text-success-primary" : "bg-layer-2 text-secondary"
              )}
            >
              {totalProgress.done}/{totalProgress.total}
            </span>
          )}
          {incompleteMandatory > 0 && (
            <span
              className="py-0.2 rounded bg-danger-subtle px-1.5 text-11 font-medium text-danger-primary tabular-nums"
              title="Incomplete mandatory checklist items"
            >
              {incompleteMandatory} required
            </span>
          )}
        </div>

        <div className="flex items-center gap-1">
          {totalProgress.done > 0 && (
            <button
              type="button"
              onClick={() => setHideChecked((v) => !v)}
              title={hideChecked ? "Show checked items" : "Hide checked items"}
              className={cn(
                "inline-flex items-center gap-1 rounded-md px-2 py-1 text-11 font-medium transition-colors",
                hideChecked
                  ? "bg-accent-subtle text-accent-primary"
                  : "text-tertiary hover:bg-layer-1 hover:text-primary"
              )}
            >
              {hideChecked ? <ShowOutline className="size-3.5" /> : <HideOutline className="size-3.5" />}
              <span>{hideChecked ? "Show checked" : "Hide checked"}</span>
            </button>
          )}

          {!disabled && (
            <div ref={menuRef} className="relative">
              <button
                type="button"
                onClick={() => setMenuOpen((v) => !v)}
                aria-label="Checklist actions"
                className="flex size-6 items-center justify-center rounded-md text-tertiary hover:bg-layer-1 hover:text-primary"
              >
                <MoreHorizontalOutline className="size-4" />
              </button>

              {menuOpen && (
                <div className="shadow-lg absolute top-full right-0 z-30 mt-1 w-48 overflow-hidden rounded-lg border border-subtle bg-surface-1 py-1">
                  <button
                    type="button"
                    onClick={() => {
                      setMenuOpen(false);
                      setAddingList(true);
                    }}
                    className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-12 text-primary hover:bg-layer-1"
                  >
                    <AddOutline className="size-3.5 text-tertiary" />
                    <span>Add checklist</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setMenuOpen(false);
                      setApplyOpen(true);
                    }}
                    className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-12 text-primary hover:bg-layer-1"
                  >
                    <TemplatesOutline className="size-3.5 text-tertiary" />
                    <span>Apply template</span>
                  </button>
                  {defaultSaveCandidate && (
                    <button
                      type="button"
                      onClick={() => {
                        setMenuOpen(false);
                        setSaveTarget(defaultSaveCandidate);
                      }}
                      className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-12 text-primary hover:bg-layer-1"
                    >
                      <TemplatesOutline className="size-3.5 text-tertiary" />
                      <span>Save as template</span>
                    </button>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Thin progress bar */}
      {totalProgress.total > 0 && (
        <div
          className="h-1.5 w-full overflow-hidden rounded-full bg-layer-2"
          role="progressbar"
          aria-valuenow={pct}
          aria-valuemin={0}
          aria-valuemax={100}
        >
          <div
            className={cn(
              "h-full transition-all duration-200",
              isComplete ? "bg-success-primary" : "bg-accent-primary"
            )}
            style={{ width: `${pct}%` }}
          />
        </div>
      )}

      {/* New named checklist quick form */}
      {addingList && !disabled && (
        <form
          className="flex items-center gap-2 rounded-md border border-subtle bg-surface-1 p-2"
          onSubmit={(e) => {
            e.preventDefault();
            void handleCreateChecklist(newListName);
          }}
        >
          <input
            ref={newListInputRef}
            value={newListName}
            maxLength={255}
            onChange={(e) => setNewListName(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                setAddingList(false);
                setNewListName("");
              }
            }}
            placeholder="Checklist name (e.g. Definition of Done)"
            className="h-7 flex-1 rounded border border-subtle bg-surface-1 px-2 text-12 text-primary outline-none focus:border-accent-strong"
          />
          <button
            type="submit"
            disabled={!newListName.trim()}
            className="rounded bg-accent-primary px-2.5 py-1 text-12 font-medium text-on-color disabled:opacity-50"
          >
            Add
          </button>
          <button
            type="button"
            onClick={() => {
              setAddingList(false);
              setNewListName("");
            }}
            className="px-1.5 py-1 text-12 text-tertiary hover:text-primary"
          >
            Cancel
          </button>
        </form>
      )}

      {/* Empty state: quick add item directly */}
      {checklists.length === 0 && !disabled && (
        <div className="rounded-lg border border-subtle bg-surface-1 p-2">
          <AddItemInput
            placeholder="Add an item (paste multiple lines to add in bulk)..."
            onAdd={(text) => handleAddItems(null, text)}
          />
          <div className="mt-1.5 flex items-center gap-3 px-1">
            <button
              type="button"
              onClick={() => setApplyOpen(true)}
              className="inline-flex items-center gap-1 text-11 text-tertiary hover:text-accent-primary"
            >
              <TemplatesOutline className="size-3" />
              <span>Apply template</span>
            </button>
          </div>
        </div>
      )}

      {/* Named checklists */}
      {checklists.map((checklist) => (
        <SingleChecklistCard
          key={checklist.id}
          checklist={checklist}
          showHeader={checklists.length > 1 || checklist.name !== "Checklist"}
          hideChecked={hideChecked}
          disabled={disabled}
          memberIds={memberIds}
          onRename={(name) => handleRenameChecklist(checklist.id, name)}
          onDeleteList={() => handleDeleteChecklist(checklist)}
          onSaveAsTemplate={() => setSaveTarget(checklist)}
          onAddItems={(text) => handleAddItems(checklist.id, text)}
          onToggleItem={handleToggleItem}
          onUpdateItem={handleUpdateItem}
          onDeleteItem={handleDeleteItem}
          onReorderItems={(sourceId, targetId, edge) => handleReorderItems(checklist.id, sourceId, targetId, edge)}
        />
      ))}

      <ApplyTemplateModal
        open={applyOpen}
        onClose={() => setApplyOpen(false)}
        workspaceSlug={workspaceSlug}
        projectId={projectId}
        onApply={handleApplyTemplate}
      />

      <SaveTemplateModal
        open={Boolean(saveTarget)}
        onClose={() => setSaveTarget(null)}
        defaultName={saveTarget?.name ?? "Checklist"}
        itemCount={saveTarget?.items.length ?? 0}
        onSave={async (name, isWorkspace) => {
          if (saveTarget) await handleSaveTemplate(saveTarget, name, isWorkspace);
        }}
      />
    </div>
  );
});

function SingleChecklistCard({
  checklist,
  showHeader,
  hideChecked,
  disabled,
  memberIds,
  onRename,
  onDeleteList,
  onSaveAsTemplate,
  onAddItems,
  onToggleItem,
  onUpdateItem,
  onDeleteItem,
  onReorderItems,
}: {
  checklist: TChecklist;
  showHeader: boolean;
  hideChecked: boolean;
  disabled: boolean;
  memberIds: string[];
  onRename: (name: string) => void;
  onDeleteList: () => void;
  onSaveAsTemplate: () => void;
  onAddItems: (text: string) => Promise<void>;
  onToggleItem: (item: TChecklistItem) => void;
  onUpdateItem: (itemId: string, patch: TChecklistItemUpdatePayload) => void;
  onDeleteItem: (item: TChecklistItem) => void;
  onReorderItems: (sourceId: string, targetId: string, edge: "top" | "bottom") => void;
}) {
  const [editingTitle, setEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState(checklist.name);
  const titleInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!editingTitle) setTitleDraft(checklist.name);
    else requestAnimationFrame(() => titleInputRef.current?.focus());
  }, [checklist.name, editingTitle]);

  const visibleItems = hideChecked ? checklist.items.filter((i) => !i.is_checked) : checklist.items;
  const hiddenCount = checklist.items.length - visibleItems.length;

  const commitTitle = () => {
    setEditingTitle(false);
    const trimmed = titleDraft.trim();
    if (!trimmed) {
      setTitleDraft(checklist.name);
      return;
    }
    if (trimmed !== checklist.name) onRename(trimmed);
  };

  return (
    <div className="flex flex-col gap-1 rounded-lg border border-subtle bg-surface-1 p-2">
      {showHeader && (
        <div className="group/hdr flex items-center justify-between gap-2 px-1.5 py-1">
          {editingTitle ? (
            <input
              ref={titleInputRef}
              value={titleDraft}
              maxLength={255}
              onChange={(e) => setTitleDraft(e.target.value)}
              onBlur={commitTitle}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  commitTitle();
                } else if (e.key === "Escape") {
                  e.preventDefault();
                  setTitleDraft(checklist.name);
                  setEditingTitle(false);
                }
              }}
              className="h-6 flex-1 rounded border border-accent-strong bg-surface-1 px-1.5 text-12 font-semibold text-primary outline-none"
            />
          ) : (
            <button
              type="button"
              disabled={disabled}
              onClick={() => !disabled && setEditingTitle(true)}
              className="flex min-w-0 items-center gap-1.5 text-left"
            >
              <span className="truncate text-12 font-semibold text-primary">{checklist.name}</span>
              <span className="text-11 text-tertiary tabular-nums">
                {checklist.progress.done}/{checklist.progress.total}
              </span>
            </button>
          )}

          {!disabled && !editingTitle && (
            <div className="flex items-center gap-1 opacity-0 transition-opacity group-hover/hdr:opacity-100 focus-within:opacity-100">
              {checklist.items.length > 0 && (
                <button
                  type="button"
                  onClick={onSaveAsTemplate}
                  title="Save checklist as template"
                  className="rounded px-1.5 py-0.5 text-11 text-tertiary hover:bg-layer-2 hover:text-primary"
                >
                  Save template
                </button>
              )}
              <button
                type="button"
                onClick={onDeleteList}
                title="Delete checklist"
                aria-label={`Delete ${checklist.name}`}
                className="flex size-5 items-center justify-center rounded text-tertiary hover:bg-danger-subtle hover:text-danger-primary"
              >
                <DeleteOutline className="size-3.5" />
              </button>
            </div>
          )}
        </div>
      )}

      {visibleItems.length > 0 ? (
        <div className="flex flex-col gap-0.5">
          {visibleItems.map((item) => (
            <ChecklistItemRow
              key={item.id}
              item={item}
              disabled={disabled}
              memberIds={memberIds}
              onToggle={onToggleItem}
              onUpdate={onUpdateItem}
              onDelete={onDeleteItem}
              onReorder={onReorderItems}
            />
          ))}
        </div>
      ) : (
        hiddenCount > 0 && (
          <p className="px-2 py-1.5 text-12 text-tertiary">
            All {hiddenCount} checked item{hiddenCount === 1 ? " is" : "s are"} hidden.
          </p>
        )
      )}

      {!disabled && (
        <div className="mt-0.5 border-t border-subtle/60 pt-1.5">
          <AddItemInput placeholder="Add an item..." onAdd={onAddItems} />
        </div>
      )}
    </div>
  );
}

function AddItemInput({ placeholder, onAdd }: { placeholder: string; onAdd: (text: string) => Promise<void> }) {
  const [value, setValue] = useState("");
  const inputRef = useRef<HTMLInputElement | null>(null);

  const submit = async (textToAdd: string) => {
    if (!textToAdd.trim()) return;
    setValue("");
    inputRef.current?.focus();
    await onAdd(textToAdd);
    inputRef.current?.focus();
  };

  return (
    <form
      className="flex items-center gap-1.5 px-1.5"
      onSubmit={(e) => {
        e.preventDefault();
        void submit(value);
      }}
    >
      <AddOutline className="size-3.5 shrink-0 text-tertiary" />
      <input
        ref={inputRef}
        value={value}
        maxLength={1000}
        onChange={(e) => setValue(e.target.value)}
        onPaste={(e) => {
          const pasted = e.clipboardData.getData("text/plain");
          if (pasted && (pasted.includes("\n") || pasted.includes("\r"))) {
            e.preventDefault();
            const combined = value.trim() ? `${value.trim()}\n${pasted}` : pasted;
            void submit(combined);
          }
        }}
        placeholder={placeholder}
        aria-label="Add checklist item"
        className="h-7 min-w-0 flex-1 bg-transparent text-13 text-primary outline-none placeholder:text-placeholder"
      />
      {value.trim() && (
        <button
          type="submit"
          className="shrink-0 rounded bg-accent-primary px-2 py-0.5 text-11 font-medium text-on-color"
        >
          Add
        </button>
      )}
    </form>
  );
}
