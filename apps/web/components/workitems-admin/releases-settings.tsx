/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useMemo, useState } from "react";
import { Badge } from "@makeplane/propel/components/badge";
import type { BadgeVariant } from "@makeplane/propel/components/badge";
import { Button } from "@makeplane/propel/components/button";
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from "@makeplane/propel/components/menu";
import {
  AddOutline,
  ArchiveOutline,
  CheckDoneOutline,
  DeleteOutline,
  EditOutline,
  MoreHorizontalOutline,
  ReleaseTagOutline,
  SearchOutline,
  UndoOutline,
  WarningCircleOutline,
} from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import { cn } from "@plane/utils";
import { SettingsHeading } from "@/components/settings/heading";
import { EmptyState, Field, Modal, SelectInput, TextArea, TextInput, errorText } from "@/components/support/ui";
import type { TRelease, TReleaseStatus } from "@/services/workitems-admin.service";
import { workitemsAdminService } from "@/services/workitems-admin.service";
import {
  ConfirmDeleteModal,
  WorkitemsTableSkeleton,
  formatShortDate,
  runOptimisticConfigMutation,
  todayISODate,
  useWorkitemsConfig,
} from "./shared";

type Props = {
  workspaceSlug: string;
  projectId: string;
  isAdmin: boolean;
};

const STATUS_META: Record<TReleaseStatus, { label: string; variant: BadgeVariant }> = {
  unreleased: { label: "Unreleased", variant: "info" },
  released: { label: "Released", variant: "success" },
  archived: { label: "Archived", variant: "grey" },
};

const STATUS_FILTERS: { key: "all" | TReleaseStatus; label: string }[] = [
  { key: "all", label: "All" },
  { key: "unreleased", label: "Unreleased" },
  { key: "released", label: "Released" },
  { key: "archived", label: "Archived" },
];

export function ReleasesSettings({ workspaceSlug, projectId, isAdmin }: Props) {
  const { data: config, error, isLoading, mutate } = useWorkitemsConfig(workspaceSlug, projectId);
  const [statusFilter, setStatusFilter] = useState<"all" | TReleaseStatus>("all");
  const [query, setQuery] = useState("");
  const [editorTarget, setEditorTarget] = useState<{ mode: "create" } | { mode: "edit"; release: TRelease } | null>(
    null
  );
  const [releaseTarget, setReleaseTarget] = useState<TRelease | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<TRelease | null>(null);
  const [deleting, setDeleting] = useState(false);

  const versions = useMemo(() => config?.versions ?? [], [config?.versions]);
  const today = todayISODate();

  const countsByStatus = useMemo(() => {
    const counts = { all: versions.length, unreleased: 0, released: 0, archived: 0 };
    for (const v of versions) counts[v.status] += 1;
    return counts;
  }, [versions]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return versions.filter((v) => {
      if (statusFilter !== "all" && v.status !== statusFilter) return false;
      if (q && !v.name.toLowerCase().includes(q) && !v.description.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [versions, statusFilter, query]);

  const changeStatus = async (release: TRelease, status: TReleaseStatus) => {
    const actionLabel =
      status === "archived" ? "archived" : status === "unreleased" ? "marked as unreleased" : "released";
    try {
      await runOptimisticConfigMutation(
        mutate,
        config,
        (cfg) => ({
          ...cfg,
          versions: cfg.versions.map((v) =>
            v.id === release.id
              ? {
                  ...v,
                  status,
                  released_at: status === "unreleased" ? null : v.released_at,
                }
              : v
          ),
        }),
        () => workitemsAdminService.updateVersion(workspaceSlug, projectId, release.id, { status }),
        (cfg, updated) => ({
          ...cfg,
          versions: cfg.versions.map((v) => (v.id === release.id ? updated : v)),
        })
      );
      setToast({ type: "success", title: "Release updated", message: `${release.name} ${actionLabel}.` });
    } catch (err) {
      setToast({ type: "error", title: "Could not update release", message: errorText(err) });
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
          versions: cfg.versions.filter((v) => v.id !== deleteTarget.id),
        }),
        () => workitemsAdminService.deleteVersion(workspaceSlug, projectId, deleteTarget.id),
        (cfg) => ({
          ...cfg,
          versions: cfg.versions.filter((v) => v.id !== deleteTarget.id),
        })
      );
      setToast({ type: "success", title: "Release deleted", message: `${deleteTarget.name} was removed.` });
      setDeleteTarget(null);
    } catch (err) {
      setToast({ type: "error", title: "Could not delete release", message: errorText(err) });
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="flex flex-col gap-6">
      <SettingsHeading
        title="Releases"
        description="Plan, track progress, and ship project versions (fix and affects versions)."
        control={
          isAdmin ? (
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              icon={<Icon icon={AddOutline} />}
              label="Create release"
              onClick={() => setEditorTarget({ mode: "create" })}
            />
          ) : undefined
        }
      />

      {versions.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1 rounded-lg border border-subtle bg-layer-2 p-1">
            {STATUS_FILTERS.map((tab) => {
              const active = statusFilter === tab.key;
              return (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => setStatusFilter(tab.key)}
                  className={cn(
                    "flex items-center gap-1.5 rounded-md px-2.5 py-1 text-12 font-medium transition-colors",
                    active ? "shadow-xs bg-surface-1 text-primary" : "text-tertiary hover:text-primary"
                  )}
                >
                  <span>{tab.label}</span>
                  <span className="rounded bg-layer-2 px-1.5 py-0.25 text-11 text-tertiary">
                    {countsByStatus[tab.key]}
                  </span>
                </button>
              );
            })}
          </div>

          <div className="relative w-full sm:w-56">
            <SearchOutline className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-tertiary" />
            <TextInput
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter releases..."
              className="pl-8"
            />
          </div>
        </div>
      )}

      {isLoading && !config ? (
        <WorkitemsTableSkeleton rows={4} />
      ) : error && !config ? (
        <EmptyState title="Could not load releases" body={errorText(error)} />
      ) : versions.length === 0 ? (
        <EmptyState
          title="No releases yet"
          body="Create releases to group work items into shippable versions, track completion progress, and carry over open work."
          action={
            isAdmin ? (
              <Button
                variant="primary"
                size="md"
                stretch="auto"
                icon={<Icon icon={AddOutline} />}
                label="Create release"
                onClick={() => setEditorTarget({ mode: "create" })}
              />
            ) : undefined
          }
        />
      ) : filtered.length === 0 ? (
        <EmptyState title="No matching releases" body="Try clearing your status filter or search query." />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-subtle bg-surface-1">
          <table className="w-full border-collapse text-left text-13">
            <thead>
              <tr className="border-b border-subtle bg-layer-2 text-11 font-semibold tracking-wide text-tertiary uppercase">
                <th className="px-4 py-2.5">Version</th>
                <th className="px-3 py-2.5">Status</th>
                <th className="px-3 py-2.5">Progress</th>
                <th className="px-3 py-2.5">Start date</th>
                <th className="px-3 py-2.5">Release date</th>
                <th className="px-3 py-2.5">Description</th>
                {isAdmin && <th className="w-12 px-3 py-2.5 text-right">Actions</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-subtle">
              {filtered.map((version) => {
                const statusInfo = STATUS_META[version.status];
                const total = version.issue_count;
                const done = version.done_count;
                const pct = total > 0 ? Math.min(100, Math.round((done / total) * 100)) : 0;
                const isOverdue =
                  version.status === "unreleased" && Boolean(version.release_date && version.release_date < today);

                return (
                  <tr key={version.id} className="group transition-colors hover:bg-layer-2/50">
                    <td className="px-4 py-3 font-medium text-primary">
                      <div className="flex items-center gap-2">
                        <ReleaseTagOutline
                          className={cn(
                            "size-4 shrink-0",
                            version.status === "released"
                              ? "text-success-primary"
                              : version.status === "archived"
                                ? "text-tertiary"
                                : "text-accent-primary"
                          )}
                        />
                        <span className="truncate">{version.name}</span>
                      </div>
                    </td>
                    <td className="px-3 py-3 whitespace-nowrap">
                      <Badge size="sm" variant={statusInfo.variant} label={statusInfo.label} />
                    </td>
                    <td className="px-3 py-3 whitespace-nowrap">
                      <div
                        className="flex items-center gap-2"
                        title={total > 0 ? `${done} done of ${total} (${total - done} open)` : "No work items"}
                      >
                        <div className="h-1.5 w-20 overflow-hidden rounded-full bg-layer-2">
                          <div
                            className={cn(
                              "h-full rounded-full transition-all",
                              version.status === "released" || pct === 100 ? "bg-success-primary" : "bg-accent-primary"
                            )}
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                        <span className="text-12 text-secondary tabular-nums">
                          {done}/{total}
                        </span>
                      </div>
                    </td>
                    <td className="px-3 py-3 text-12 whitespace-nowrap text-secondary">
                      {formatShortDate(version.start_date)}
                    </td>
                    <td className="px-3 py-3 text-12 whitespace-nowrap">
                      {isOverdue ? (
                        <span
                          className="inline-flex items-center gap-1 font-medium text-danger-primary"
                          title="Release date has passed"
                        >
                          <WarningCircleOutline className="size-3.5 shrink-0" />
                          <span>{formatShortDate(version.release_date)}</span>
                        </span>
                      ) : (
                        <span className="text-secondary">{formatShortDate(version.release_date)}</span>
                      )}
                    </td>
                    <td className="max-w-[200px] px-3 py-3 text-12 text-tertiary">
                      {version.description ? (
                        <span className="block truncate" title={version.description}>
                          {version.description}
                        </span>
                      ) : (
                        <span>—</span>
                      )}
                    </td>
                    {isAdmin && (
                      <td className="px-3 py-3 text-right">
                        <Menu>
                          <MenuTrigger
                            render={
                              <IconButton
                                variant="ghost"
                                size="sm"
                                aria-label={`Actions for ${version.name}`}
                                showTooltip={false}
                                icon={<Icon icon={MoreHorizontalOutline} />}
                              />
                            }
                          />
                          <MenuContent align="end">
                            <MenuItem
                              label="Edit"
                              icon={<Icon icon={EditOutline} />}
                              onClick={() => setEditorTarget({ mode: "edit", release: version })}
                            />
                            {version.status === "unreleased" && (
                              <MenuItem
                                label="Release"
                                icon={<Icon icon={CheckDoneOutline} />}
                                onClick={() => setReleaseTarget(version)}
                              />
                            )}
                            {version.status === "released" && (
                              <MenuItem
                                label="Unrelease"
                                icon={<Icon icon={UndoOutline} />}
                                onClick={() => void changeStatus(version, "unreleased")}
                              />
                            )}
                            {version.status === "archived" ? (
                              <MenuItem
                                label="Unarchive"
                                icon={<Icon icon={UndoOutline} />}
                                onClick={() => void changeStatus(version, "unreleased")}
                              />
                            ) : (
                              <MenuItem
                                label="Archive"
                                icon={<Icon icon={ArchiveOutline} />}
                                onClick={() => void changeStatus(version, "archived")}
                              />
                            )}
                            <MenuSeparator />
                            <MenuItem
                              variant="danger"
                              label="Delete"
                              icon={<Icon icon={DeleteOutline} />}
                              onClick={() => setDeleteTarget(version)}
                            />
                          </MenuContent>
                        </Menu>
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {editorTarget && (
        <ReleaseEditorModal
          key={editorTarget.mode === "edit" ? editorTarget.release.id : "create"}
          open
          mode={editorTarget.mode}
          initial={editorTarget.mode === "edit" ? editorTarget.release : undefined}
          onClose={() => setEditorTarget(null)}
          onSave={async (payload) => {
            if (editorTarget.mode === "create") {
              const tempId = `temp-${Date.now()}`;
              const optimistic: TRelease = {
                id: tempId,
                name: payload.name,
                description: payload.description ?? "",
                start_date: payload.start_date ?? null,
                release_date: payload.release_date ?? null,
                released_at: null,
                status: "unreleased",
                sort_order: 65535,
                release_notes: "",
                issue_count: 0,
                done_count: 0,
              };
              await runOptimisticConfigMutation(
                mutate,
                config,
                (cfg) => ({ ...cfg, versions: [...cfg.versions, optimistic] }),
                () => workitemsAdminService.createVersion(workspaceSlug, projectId, payload),
                (cfg, created) => ({
                  ...cfg,
                  versions: cfg.versions.map((v) => (v.id === tempId ? created : v)),
                })
              );
              setToast({ type: "success", title: "Release created", message: payload.name });
            } else {
              const id = editorTarget.release.id;
              await runOptimisticConfigMutation(
                mutate,
                config,
                (cfg) => ({
                  ...cfg,
                  versions: cfg.versions.map((v) =>
                    v.id === id
                      ? {
                          ...v,
                          name: payload.name,
                          description: payload.description ?? "",
                          start_date: payload.start_date ?? null,
                          release_date: payload.release_date ?? null,
                        }
                      : v
                  ),
                }),
                () => workitemsAdminService.updateVersion(workspaceSlug, projectId, id, payload),
                (cfg, updated) => ({
                  ...cfg,
                  versions: cfg.versions.map((v) => (v.id === id ? updated : v)),
                })
              );
              setToast({ type: "success", title: "Release updated", message: payload.name });
            }
            setEditorTarget(null);
          }}
        />
      )}

      {releaseTarget && (
        <ReleaseVersionModal
          key={releaseTarget.id}
          open
          release={releaseTarget}
          otherUnreleased={versions.filter((v) => v.status === "unreleased" && v.id !== releaseTarget.id)}
          onClose={() => setReleaseTarget(null)}
          onConfirm={async ({ releaseDate, moveOpenTo }) => {
            const openCount = Math.max(0, releaseTarget.issue_count - releaseTarget.done_count);
            await runOptimisticConfigMutation(
              mutate,
              config,
              (cfg) => ({
                ...cfg,
                versions: cfg.versions.map((v) => {
                  if (v.id === releaseTarget.id) {
                    return {
                      ...v,
                      status: "released",
                      release_date: releaseDate || v.release_date || today,
                      released_at: new Date().toISOString(),
                      issue_count: moveOpenTo ? v.done_count : v.issue_count,
                    };
                  }
                  if (moveOpenTo && v.id === moveOpenTo) {
                    return { ...v, issue_count: v.issue_count + openCount };
                  }
                  return v;
                }),
              }),
              () =>
                workitemsAdminService.updateVersion(workspaceSlug, projectId, releaseTarget.id, {
                  status: "released",
                  release_date: releaseDate || null,
                  ...(moveOpenTo ? { move_open_to: moveOpenTo } : {}),
                }),
              (cfg, updated) => ({
                ...cfg,
                versions: cfg.versions.map((v) => (v.id === releaseTarget.id ? updated : v)),
              })
            );
            setToast({
              type: "success",
              title: "Release shipped",
              message: moveOpenTo
                ? `${releaseTarget.name} released and open items moved.`
                : `${releaseTarget.name} marked as released.`,
            });
            setReleaseTarget(null);
          }}
        />
      )}

      <ConfirmDeleteModal
        open={Boolean(deleteTarget)}
        title="Delete release"
        loading={deleting}
        description={
          deleteTarget ? (
            <p>
              Delete <strong className="font-semibold text-primary">{deleteTarget.name}</strong>?{" "}
              {deleteTarget.issue_count > 0
                ? `It will be unlinked from ${deleteTarget.issue_count} work item(s), though those items themselves will not be deleted.`
                : "This action cannot be undone."}
            </p>
          ) : null
        }
        onClose={() => setDeleteTarget(null)}
        onConfirm={() => void handleDelete()}
      />
    </div>
  );
}

function ReleaseEditorModal({
  open,
  mode,
  initial,
  onClose,
  onSave,
}: {
  open: boolean;
  mode: "create" | "edit";
  initial?: TRelease;
  onClose: () => void;
  onSave: (payload: {
    name: string;
    description: string;
    start_date: string | null;
    release_date: string | null;
  }) => Promise<void>;
}) {
  const [name, setName] = useState(initial?.name ?? "");
  const [startDate, setStartDate] = useState(initial?.start_date ?? "");
  const [releaseDate, setReleaseDate] = useState(initial?.release_date ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      setFormError("Release name is required.");
      return;
    }
    if (startDate && releaseDate && startDate > releaseDate) {
      setFormError("Release date cannot be before start date.");
      return;
    }
    setFormError(null);
    setSaving(true);
    try {
      await onSave({
        name: trimmed,
        description: description.trim(),
        start_date: startDate || null,
        release_date: releaseDate || null,
      });
    } catch (err) {
      const msg = errorText(err);
      setFormError(msg);
      setToast({ type: "error", title: "Could not save release", message: msg });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      title={mode === "create" ? "Create release" : `Edit ${initial?.name ?? "release"}`}
      onClose={saving ? () => undefined : onClose}
      footer={
        <>
          <Button variant="secondary" size="md" stretch="auto" label="Cancel" disabled={saving} onClick={onClose} />
          <Button
            type="submit"
            form="release-editor-form"
            variant="primary"
            size="md"
            stretch="auto"
            label={mode === "create" ? "Create release" : "Save changes"}
            loading={saving}
          />
        </>
      }
    >
      <form id="release-editor-form" onSubmit={(e) => void handleSubmit(e)} className="flex flex-col gap-3.5">
        <Field label="Name">
          <TextInput value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. v2.4.0" maxLength={255} />
        </Field>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Start date">
            <TextInput type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
          </Field>
          <Field label="Release date">
            <TextInput type="date" value={releaseDate} onChange={(e) => setReleaseDate(e.target.value)} />
          </Field>
        </div>
        <Field label="Description">
          <TextArea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="What is included in this release?"
            rows={3}
          />
        </Field>
        {formError && <p className="text-12 text-danger-primary">{formError}</p>}
      </form>
    </Modal>
  );
}

function ReleaseVersionModal({
  open,
  release,
  otherUnreleased,
  onClose,
  onConfirm,
}: {
  open: boolean;
  release: TRelease;
  otherUnreleased: TRelease[];
  onClose: () => void;
  onConfirm: (args: { releaseDate: string; moveOpenTo: string }) => Promise<void>;
}) {
  const openCount = Math.max(0, release.issue_count - release.done_count);
  const [releaseDate, setReleaseDate] = useState(release.release_date || todayISODate());
  const [moveOpenTo, setMoveOpenTo] = useState("");
  const [saving, setSaving] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await onConfirm({ releaseDate, moveOpenTo });
    } catch (err) {
      setToast({ type: "error", title: "Could not release version", message: errorText(err) });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      title={`Release ${release.name}`}
      onClose={saving ? () => undefined : onClose}
      footer={
        <>
          <Button variant="secondary" size="md" stretch="auto" label="Cancel" disabled={saving} onClick={onClose} />
          <Button
            type="submit"
            form="release-version-form"
            variant="primary"
            size="md"
            stretch="auto"
            label="Release"
            loading={saving}
          />
        </>
      }
    >
      <form id="release-version-form" onSubmit={(e) => void handleSubmit(e)} className="flex flex-col gap-3.5">
        <p className="text-13 text-secondary">
          {release.done_count} of {release.issue_count} work item(s) completed.
        </p>

        {openCount > 0 && (
          <div className="rounded-md border border-subtle bg-warning-subtle px-3 py-2.5 text-12 text-warning-primary">
            There {openCount === 1 ? "is" : "are"} <strong>{openCount}</strong> unresolved work item
            {openCount === 1 ? "" : "s"} in this release.
          </div>
        )}

        <Field label="Release date">
          <TextInput type="date" value={releaseDate} onChange={(e) => setReleaseDate(e.target.value)} />
        </Field>

        {openCount > 0 && (
          <Field
            label="Move open items to"
            hint={
              otherUnreleased.length === 0
                ? "No other unreleased versions exist to move open items into."
                : "Unresolved items (not completed or cancelled) will be moved from this release to the chosen release."
            }
          >
            <SelectInput
              value={moveOpenTo}
              onChange={(e) => setMoveOpenTo(e.target.value)}
              disabled={otherUnreleased.length === 0}
            >
              <option value="">Keep open items in {release.name}</option>
              {otherUnreleased.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name}
                  {v.release_date ? ` (${formatShortDate(v.release_date)})` : ""}
                </option>
              ))}
            </SelectInput>
          </Field>
        )}
      </form>
    </Modal>
  );
}
