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
import { AddOutline, TickOutline } from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import { SettingsHeading } from "@/components/settings/heading";
import { EmptyState, Field, Modal, TextInput, errorText } from "@/components/support/ui";
import type { TWorkType } from "@/services/workitems-admin.service";
import { workitemsAdminService } from "@/services/workitems-admin.service";
import { WorkTypeIconBadge, WorkitemsTableSkeleton, runOptimisticConfigMutation, useWorkitemsConfig } from "./shared";

type Props = {
  workspaceSlug: string;
  projectId: string;
  isAdmin: boolean;
};

const SUGGESTED_WORK_TYPES: {
  name: string;
  icon: string;
  color: string;
  description: string;
}[] = [
  {
    name: "Change request",
    icon: "change",
    color: "#FF991F",
    description: "A requested change to agreed scope or behaviour.",
  },
  {
    name: "New Feature",
    icon: "feature",
    color: "#36B37E",
    description: "A new capability.",
  },
  {
    name: "Research/Analysis",
    icon: "research",
    color: "#8777D9",
    description: "Investigation before committing to a solution.",
  },
  {
    name: "Summary",
    icon: "summary",
    color: "#6B778C",
    description: "A roll-up of related work.",
  },
  {
    name: "Improvement",
    icon: "improvement",
    color: "#36B37E",
    description: "An improvement to something that exists.",
  },
  {
    name: "Incident",
    icon: "incident",
    color: "#DE350B",
    description: "Service disruption.",
  },
  {
    name: "Service request",
    icon: "service",
    color: "#00B8D9",
    description: "A request from a customer.",
  },
];

function levelMeta(level: number): { label: string; variant: BadgeVariant } {
  if (level >= 1) return { label: "Epic", variant: "purple" };
  if (level <= -1) return { label: "Sub-task", variant: "neutral" };
  return { label: "Standard", variant: "info" };
}

function sortWorkTypes(types: TWorkType[]): TWorkType[] {
  // oxlint-disable-next-line unicorn/no-array-sort -- tsconfig lib predates ES2023 Array#toSorted
  return [...types].sort((a, b) => {
    if (b.level !== a.level) return b.level - a.level;
    return a.name.localeCompare(b.name);
  });
}

export function WorkTypesSettings({ workspaceSlug, projectId, isAdmin }: Props) {
  const { data: config, error, isLoading, mutate } = useWorkitemsConfig(workspaceSlug, projectId);
  const [modalOpen, setModalOpen] = useState(false);
  const [addingName, setAddingName] = useState<string | null>(null);

  const types = useMemo(() => sortWorkTypes(config?.types ?? []), [config?.types]);
  const enabledNames = useMemo(() => new Set(types.map((t) => t.name.toLowerCase())), [types]);
  const remainingSuggestions = useMemo(
    () => SUGGESTED_WORK_TYPES.filter((s) => !enabledNames.has(s.name.toLowerCase())),
    [enabledNames]
  );

  const handleAddType = async (rawName: string) => {
    const trimmed = rawName.trim();
    if (!trimmed) return;
    if (enabledNames.has(trimmed.toLowerCase())) {
      setToast({ type: "info", title: "Already enabled", message: `${trimmed} is already enabled on this project.` });
      return;
    }

    const suggestion = SUGGESTED_WORK_TYPES.find((s) => s.name.toLowerCase() === trimmed.toLowerCase());
    const tempId = `temp-${Date.now()}`;
    const optimistic: TWorkType = {
      id: tempId,
      name: suggestion?.name ?? trimmed,
      description: suggestion?.description ?? "",
      icon: suggestion?.icon ?? "task",
      color: suggestion?.color ?? "#4BADE8",
      level: 0,
      is_epic: false,
      is_default: false,
    };

    setAddingName(trimmed);
    try {
      await runOptimisticConfigMutation(
        mutate,
        config,
        (cfg) => ({
          ...cfg,
          types: sortWorkTypes([...cfg.types, optimistic]),
        }),
        () => workitemsAdminService.addType(workspaceSlug, projectId, { name: trimmed }),
        (cfg, created) => ({
          ...cfg,
          types: sortWorkTypes([...cfg.types.filter((t) => t.id !== tempId && t.id !== created.id), created]),
        })
      );
      setToast({ type: "success", title: "Work type added", message: trimmed });
      setModalOpen(false);
    } catch (err) {
      setToast({ type: "error", title: "Could not add work type", message: errorText(err) });
      throw err;
    } finally {
      setAddingName(null);
    }
  };

  return (
    <div className="flex flex-col gap-6">
      <SettingsHeading
        title="Work types"
        description="Configure the work item types available in this project. Hierarchy follows Epic → Standard → Sub-task."
        control={
          isAdmin ? (
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              icon={<Icon icon={AddOutline} />}
              label="Add work type"
              onClick={() => setModalOpen(true)}
            />
          ) : undefined
        }
      />

      {isLoading && !config ? (
        <WorkitemsTableSkeleton rows={5} />
      ) : error && !config ? (
        <EmptyState title="Could not load work types" body={errorText(error)} />
      ) : types.length === 0 ? (
        <EmptyState
          title="No work types enabled"
          body="Enable standard work types or add a custom work type to classify issues in this project."
        />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-subtle bg-surface-1">
          <table className="w-full border-collapse text-left text-13">
            <thead>
              <tr className="border-b border-subtle bg-layer-2 text-11 font-semibold tracking-wide text-tertiary uppercase">
                <th className="px-4 py-2.5">Work type</th>
                <th className="px-3 py-2.5">Color</th>
                <th className="px-3 py-2.5">Level</th>
                <th className="px-3 py-2.5">Description</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-subtle">
              {types.map((wt) => {
                const level = levelMeta(wt.level);
                return (
                  <tr key={wt.id} className="transition-colors hover:bg-layer-2/40">
                    <td className="px-4 py-3 font-medium text-primary">
                      <div className="flex items-center gap-2.5">
                        <WorkTypeIconBadge workType={wt} />
                        <span>{wt.name}</span>
                        {wt.is_default && <Badge size="xs" variant="grey" label="Default" />}
                      </div>
                    </td>
                    <td className="px-3 py-3 whitespace-nowrap">
                      <div className="inline-flex items-center gap-2 text-12 text-secondary">
                        <span
                          className="size-3 rounded-full border border-subtle"
                          style={{ backgroundColor: wt.color || "#4BADE8" }}
                        />
                        <span className="font-mono text-11 text-tertiary">{wt.color || "#4BADE8"}</span>
                      </div>
                    </td>
                    <td className="px-3 py-3 whitespace-nowrap">
                      <Badge size="sm" variant={level.variant} label={level.label} />
                    </td>
                    <td className="px-3 py-3 text-12 text-tertiary">
                      {wt.description ? wt.description : <span>—</span>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {isAdmin && remainingSuggestions.length > 0 && (
        <div className="flex flex-col gap-2.5 rounded-lg border border-subtle bg-surface-1 p-4">
          <div className="flex flex-col gap-0.5">
            <h4 className="text-13 font-semibold text-primary">Suggested work types</h4>
            <p className="text-12 text-tertiary">Quickly enable additional work types on this project.</p>
          </div>
          <div className="flex flex-wrap gap-2">
            {remainingSuggestions.map((s) => (
              <button
                key={s.name}
                type="button"
                disabled={addingName !== null}
                onClick={() => void handleAddType(s.name).catch(() => undefined)}
                className="inline-flex items-center gap-2 rounded-md border border-subtle bg-layer-2/60 px-2.5 py-1.5 text-12 font-medium text-primary transition-colors hover:border-accent-strong hover:bg-layer-2 disabled:opacity-50"
              >
                <WorkTypeIconBadge workType={{ icon: s.icon, color: s.color, name: s.name }} size="sm" />
                <span>{s.name}</span>
                <AddOutline className="size-3.5 text-tertiary" />
              </button>
            ))}
          </div>
        </div>
      )}

      {modalOpen && (
        <AddWorkTypeModal
          open
          enabledNames={enabledNames}
          addingName={addingName}
          onClose={() => setModalOpen(false)}
          onAdd={handleAddType}
        />
      )}
    </div>
  );
}

function AddWorkTypeModal({
  open,
  enabledNames,
  addingName,
  onClose,
  onAdd,
}: {
  open: boolean;
  enabledNames: Set<string>;
  addingName: string | null;
  onClose: () => void;
  onAdd: (name: string) => Promise<void>;
}) {
  const [customName, setCustomName] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const busy = addingName !== null;

  const submitCustom = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = customName.trim();
    if (!trimmed) {
      setFormError("Enter a work type name or pick a suggestion above.");
      return;
    }
    if (enabledNames.has(trimmed.toLowerCase())) {
      setFormError(`${trimmed} is already enabled on this project.`);
      return;
    }
    setFormError(null);
    try {
      await onAdd(trimmed);
    } catch (err) {
      setFormError(errorText(err));
    }
  };

  return (
    <Modal
      open={open}
      title="Add work type"
      onClose={busy ? () => undefined : onClose}
      footer={
        <>
          <Button variant="secondary" size="md" stretch="auto" label="Cancel" disabled={busy} onClick={onClose} />
          <Button
            type="submit"
            form="add-work-type-form"
            variant="primary"
            size="md"
            stretch="auto"
            label="Add custom type"
            loading={busy && addingName === customName.trim()}
            disabled={busy || !customName.trim()}
          />
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <div className="flex flex-col gap-2">
          <span className="text-12 font-medium text-secondary">Suggestions</span>
          <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
            {SUGGESTED_WORK_TYPES.map((s) => {
              const alreadyAdded = enabledNames.has(s.name.toLowerCase());
              return (
                <button
                  key={s.name}
                  type="button"
                  disabled={alreadyAdded || busy}
                  onClick={() => void onAdd(s.name).catch(() => undefined)}
                  className="flex items-center justify-between gap-2 rounded-md border border-subtle bg-surface-1 px-2.5 py-2 text-left text-12 transition-colors hover:border-accent-strong hover:bg-layer-2/60 disabled:cursor-default disabled:opacity-60"
                >
                  <span className="flex min-w-0 items-center gap-2">
                    <WorkTypeIconBadge workType={{ icon: s.icon, color: s.color, name: s.name }} size="sm" />
                    <span className="truncate font-medium text-primary">{s.name}</span>
                  </span>
                  {alreadyAdded ? (
                    <TickOutline className="size-3.5 shrink-0 text-success-primary" />
                  ) : (
                    <AddOutline className="size-3.5 shrink-0 text-tertiary" />
                  )}
                </button>
              );
            })}
          </div>
        </div>

        <form
          id="add-work-type-form"
          onSubmit={(e) => void submitCustom(e)}
          className="flex flex-col gap-2 border-t border-subtle pt-3"
        >
          <Field label="Or enter a custom name" hint="New custom work types are created at Standard level.">
            <TextInput
              value={customName}
              onChange={(e) => {
                setCustomName(e.target.value);
                if (formError) setFormError(null);
              }}
              placeholder="e.g. Spike, Deployment, Documentation"
              maxLength={255}
            />
          </Field>
          {formError && <p className="text-12 text-danger-primary">{formError}</p>}
        </form>
      </div>
    </Modal>
  );
}
