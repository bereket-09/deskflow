/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useMemo, useState } from "react";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { cn } from "@plane/utils";
import { SettingsHeading } from "@/components/settings/heading";
import { ApprovalFields, EMPTY_APPROVAL } from "./approval-fields";
import { Checkbox, EmptyState, Field, SelectInput, TextInput, errorText } from "@/components/support/ui";
import type { TWorkflow, TWorkflowField, TWorkflowState, TWorkflowTransition } from "@/services/workflows.service";
import { workflowsService } from "@/services/workflows.service";

type Props = {
  workspaceSlug: string;
  projectId: string;
  isAdmin: boolean;
};

type TDraftTransition = TWorkflowTransition & { key: string };
type TDraft = Omit<TWorkflow, "id" | "project" | "transitions"> & {
  transitions: TDraftTransition[];
};

const GROUPS: { key: string; label: string }[] = [
  { key: "backlog", label: "Backlog" },
  { key: "unstarted", label: "To do" },
  { key: "started", label: "In progress" },
  { key: "completed", label: "Done" },
  { key: "cancelled", label: "Cancelled" },
];

const FIELD_OPTIONS: { key: TWorkflowField; label: string }[] = [
  { key: "assignee", label: "Assignee" },
  { key: "estimate", label: "Estimate" },
  { key: "resolution", label: "Resolution" },
  { key: "comment", label: "At least one comment" },
];

const ROLE_OPTIONS = [
  { key: 20, label: "Admins" },
  { key: 15, label: "Members" },
];

let keyCounter = 0;
const newKey = () => `t${Date.now()}-${keyCounter++}`;

const toDraft = (wf: TWorkflow): TDraft => ({
  is_enabled: wf.is_enabled,
  allow_any_to_done: wf.allow_any_to_done,
  allow_from_any_to_cancelled: wf.allow_from_any_to_cancelled,
  set_resolution_on_done: wf.set_resolution_on_done,
  transitions: wf.transitions.map((t) => ({ ...t, key: t.id ?? newKey() })),
});

const toPayload = (draft: TDraft) => ({
  ...draft,
  transitions: draft.transitions.map(({ key: _key, id: _id, ...t }) => t),
});

const emptyTransition = (from: string | null, to: string, name: string): TDraftTransition => ({
  key: newKey(),
  from_state_id: from,
  to_state_id: to,
  name,
  conditions: { roles: [], only_assignee: false },
  validators: { require_fields: [], require_checklist_complete: false },
  post_functions: {
    assign_to_me: false,
    clear_assignee: false,
    set_resolution: null,
  },
  approval: { ...EMPTY_APPROVAL },
});

export function WorkflowEditor({ workspaceSlug, projectId, isAdmin }: Props) {
  const {
    data: workflow,
    error,
    mutate,
  } = useSWR(["workflow", workspaceSlug, projectId], () => workflowsService.getWorkflow(workspaceSlug, projectId));
  const { data: states } = useSWR(["workflow-states", workspaceSlug, projectId], () =>
    workflowsService.getProjectStates(workspaceSlug, projectId)
  );

  const [draft, setDraft] = useState<TDraft | null>(null);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [view, setView] = useState<"matrix" | "list">("matrix");
  const [selectedState, setSelectedState] = useState<string | null>(null);
  const [editingKey, setEditingKey] = useState<string | null>(null);

  useEffect(() => {
    if (workflow && !dirty) setDraft(toDraft(workflow));
  }, [workflow, dirty]);

  const sortedStates = useMemo(
    () =>
      // oxlint-disable-next-line unicorn/no-array-sort -- sorts a local copy (tsconfig lib predates ES2023 Array#toSorted)
      [...(states ?? [])].sort((a, b) => {
        const ga = GROUPS.findIndex((g) => g.key === a.group);
        const gb = GROUPS.findIndex((g) => g.key === b.group);
        return ga - gb || a.sequence - b.sequence;
      }),
    [states]
  );
  const stateById = useMemo(() => new Map(sortedStates.map((s) => [s.id, s])), [sortedStates]);

  if (error) {
    return <EmptyState title="Could not load the workflow" body={errorText(error)} />;
  }
  if (!draft || !states) {
    return <div className="h-64 animate-pulse rounded-lg bg-layer-1" aria-busy="true" />;
  }

  const update = (fn: (d: TDraft) => TDraft) => {
    if (!isAdmin) return;
    setDraft((d) => (d ? fn(d) : d));
    setDirty(true);
  };

  const findTransition = (from: string | null, to: string) =>
    draft.transitions.find((t) => t.from_state_id === from && t.to_state_id === to);

  const toggleCell = (from: string | null, to: string) =>
    update((d) => {
      const exists = d.transitions.some((t) => t.from_state_id === from && t.to_state_id === to);
      if (exists) {
        return {
          ...d,
          transitions: d.transitions.filter((t) => !(t.from_state_id === from && t.to_state_id === to)),
        };
      }
      return {
        ...d,
        transitions: [...d.transitions, emptyTransition(from, to, stateById.get(to)?.name ?? "")],
      };
    });

  const patchTransition = (key: string, patch: Partial<TDraftTransition>) =>
    update((d) => ({
      ...d,
      transitions: d.transitions.map((t) => (t.key === key ? { ...t, ...patch } : t)),
    }));

  const removeTransition = (key: string) => {
    update((d) => ({
      ...d,
      transitions: d.transitions.filter((t) => t.key !== key),
    }));
    setEditingKey(null);
  };

  const save = async () => {
    setSaving(true);
    try {
      const saved = await workflowsService.saveWorkflow(workspaceSlug, projectId, toPayload(draft));
      await mutate(saved, { revalidate: false });
      setDraft(toDraft(saved));
      setDirty(false);
      setToast({
        type: "success",
        title: "Workflow saved",
        message: "Changes apply to every new state change.",
      });
    } catch (err) {
      setToast({
        type: "error",
        title: "Could not save the workflow",
        message: errorText(err),
      });
    } finally {
      setSaving(false);
    }
  };

  const generate = async () => {
    if (
      draft.transitions.length > 0 &&
      !window.confirm("Replace the current transitions with the Jira-style default? This saves immediately.")
    ) {
      return;
    }
    setGenerating(true);
    try {
      const generated = await workflowsService.generateDefault(workspaceSlug, projectId);
      // keep the enabled switch the admin has chosen; the server only enables when asked
      await mutate(generated, { revalidate: false });
      setDraft(toDraft(generated));
      setDirty(false);
      setToast({
        type: "success",
        title: "Default workflow generated",
        message: "Review it, then switch it on.",
      });
    } catch (err) {
      setToast({
        type: "error",
        title: "Could not generate the workflow",
        message: errorText(err),
      });
    } finally {
      setGenerating(false);
    }
  };

  const editing = draft.transitions.find((t) => t.key === editingKey) ?? null;
  const stateName = (id: string | null) => (id ? (stateById.get(id)?.name ?? "Unknown") : "Any state");
  const outgoing = (id: string) => draft.transitions.filter((t) => t.from_state_id === id || t.from_state_id === null);

  return (
    <div className="flex flex-col gap-6">
      <SettingsHeading
        title="Workflow"
        description="Control which state changes are allowed, who can make them, and what must be true first."
        control={
          isAdmin && (
            <div className="flex items-center gap-2">
              <Button
                variant="secondary"
                size="md"
                stretch="auto"
                label={generating ? "Generating..." : "Generate Jira-style default"}
                disabled={generating || saving}
                onClick={generate}
              />
              <Button
                variant="primary"
                size="md"
                stretch="auto"
                label={saving ? "Saving..." : "Save workflow"}
                disabled={!dirty || saving}
                onClick={save}
              />
            </div>
          )
        }
      />

      <section className="flex flex-col gap-3 rounded-lg border border-subtle bg-surface-1 p-4">
        <Checkbox
          checked={draft.is_enabled}
          onChange={(v) => update((d) => ({ ...d, is_enabled: v }))}
          label="Enforce this workflow"
          hint={
            draft.is_enabled
              ? "Only the transitions below are allowed. Everything else is refused, on the board and everywhere else."
              : "Off: work items can move between any states, as in a plain project."
          }
        />
        <div className="grid gap-3 border-t border-subtle pt-3 md:grid-cols-3">
          <Checkbox
            checked={draft.allow_any_to_done}
            onChange={(v) => update((d) => ({ ...d, allow_any_to_done: v }))}
            label="Allow any state to Done"
            hint="Applies when no transition from that state to Done is defined."
          />
          <Checkbox
            checked={draft.allow_from_any_to_cancelled}
            onChange={(v) => update((d) => ({ ...d, allow_from_any_to_cancelled: v }))}
            label="Allow any state to Cancelled"
          />
          <Checkbox
            checked={draft.set_resolution_on_done}
            onChange={(v) => update((d) => ({ ...d, set_resolution_on_done: v }))}
            label="Set resolution to Done"
            hint="When an item enters a completed state with no resolution."
          />
        </div>
      </section>

      {/* States as nodes, in columns by group */}
      <section className="flex flex-col gap-2">
        <h4 className="text-13 font-semibold text-primary">States</h4>
        <div className="grid gap-2 md:grid-cols-5">
          {GROUPS.map((g) => (
            <div key={g.key} className="flex flex-col gap-1.5 rounded-lg border border-subtle bg-layer-1 p-2">
              <span className="px-1 text-11 font-medium tracking-wide text-tertiary uppercase">{g.label}</span>
              {sortedStates
                .filter((s) => s.group === g.key)
                .map((s) => (
                  <StateNode
                    key={s.id}
                    state={s}
                    active={selectedState === s.id}
                    outCount={outgoing(s.id).length}
                    inCount={draft.transitions.filter((t) => t.to_state_id === s.id).length}
                    onClick={() => setSelectedState((cur) => (cur === s.id ? null : s.id))}
                  />
                ))}
            </div>
          ))}
        </div>
        {selectedState && (
          <p className="text-12 text-tertiary">
            From <strong className="text-secondary">{stateName(selectedState)}</strong> you can go to:{" "}
            {outgoing(selectedState)
              .map((t) => stateName(t.to_state_id))
              .join(", ") || "nowhere"}
            .
          </p>
        )}
      </section>

      <section className="flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <h4 className="text-13 font-semibold text-primary">Transitions</h4>
          <div className="flex rounded-md border border-subtle p-0.5" role="tablist">
            {(["matrix", "list"] as const).map((v) => (
              <button
                key={v}
                role="tab"
                aria-selected={view === v}
                type="button"
                onClick={() => setView(v)}
                className={cn(
                  "rounded px-3 py-1 text-12 font-medium",
                  view === v ? "bg-layer-1 text-primary" : "text-tertiary hover:text-secondary"
                )}
              >
                {v === "matrix" ? "Matrix" : `Named transitions (${draft.transitions.length})`}
              </button>
            ))}
          </div>
        </div>

        {view === "matrix" ? (
          <Matrix
            states={sortedStates}
            isAdmin={isAdmin}
            highlight={selectedState}
            has={(from, to) => !!findTransition(from, to)}
            onToggle={toggleCell}
            onEdit={(from, to) => setEditingKey(findTransition(from, to)?.key ?? null)}
          />
        ) : (
          <TransitionList
            transitions={draft.transitions}
            stateName={stateName}
            onEdit={setEditingKey}
            onAdd={() => {
              const first = sortedStates[0];
              const second = sortedStates[1] ?? first;
              if (!first || !second) return;
              const t = emptyTransition(first.id, second.id, "New transition");
              update((d) => ({ ...d, transitions: [...d.transitions, t] }));
              setEditingKey(t.key);
            }}
            isAdmin={isAdmin}
          />
        )}
        {!isAdmin && <p className="text-12 text-tertiary">Only project admins can change the workflow.</p>}
      </section>

      {editing && (
        <TransitionDrawer
          workspaceSlug={workspaceSlug}
          projectId={projectId}
          transition={editing}
          states={sortedStates}
          isAdmin={isAdmin}
          onChange={(patch) => patchTransition(editing.key, patch)}
          onRemove={() => removeTransition(editing.key)}
          onClose={() => setEditingKey(null)}
        />
      )}
    </div>
  );
}

function StateNode({
  state,
  active,
  outCount,
  inCount,
  onClick,
}: {
  state: TWorkflowState;
  active: boolean;
  outCount: number;
  inCount: number;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "flex flex-col gap-0.5 rounded-md border bg-surface-1 px-2.5 py-1.5 text-left",
        active ? "border-accent-strong" : "border-subtle hover:border-strong"
      )}
    >
      <span className="flex items-center gap-1.5 text-13 font-medium text-primary">
        <span className="size-2 shrink-0 rounded-full" style={{ backgroundColor: state.color }} />
        <span className="truncate">{state.name}</span>
      </span>
      <span className="text-11 text-tertiary">
        {inCount} in / {outCount} out
      </span>
    </button>
  );
}

function Matrix({
  states,
  isAdmin,
  highlight,
  has,
  onToggle,
  onEdit,
}: {
  states: TWorkflowState[];
  isAdmin: boolean;
  highlight: string | null;
  has: (from: string | null, to: string) => boolean;
  onToggle: (from: string | null, to: string) => void;
  onEdit: (from: string | null, to: string) => void;
}) {
  const rows: { id: string | null; label: string; color?: string }[] = [
    { id: null, label: "Any state" },
    ...states.map((s) => ({ id: s.id, label: s.name, color: s.color })),
  ];
  return (
    <div className="overflow-x-auto rounded-lg border border-subtle bg-surface-1">
      <table className="w-full border-collapse text-12">
        <thead>
          <tr>
            <th className="sticky left-0 z-10 bg-layer-1 px-3 py-2 text-left font-medium text-tertiary">From \ To</th>
            {states.map((s) => (
              <th key={s.id} className="min-w-20 bg-layer-1 px-2 py-2 text-center font-medium text-secondary">
                <span className="line-clamp-2">{s.name}</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr
              key={row.id ?? "any"}
              className={cn("border-t border-subtle", highlight && row.id === highlight && "bg-layer-1")}
            >
              <th className="sticky left-0 z-10 bg-surface-1 px-3 py-1.5 text-left font-medium text-primary">
                <span className="flex items-center gap-1.5">
                  {row.color && <span className="size-2 rounded-full" style={{ backgroundColor: row.color }} />}
                  {row.label}
                </span>
              </th>
              {states.map((s) => {
                const same = s.id === row.id;
                const on = has(row.id, s.id);
                return (
                  <td key={s.id} className={cn("px-2 py-1.5 text-center", same && "bg-layer-1")}>
                    {!same && (
                      <span className="inline-flex items-center gap-1">
                        <input
                          type="checkbox"
                          className="size-4 accent-[var(--color-accent-primary,#3f76ff)]"
                          checked={on}
                          disabled={!isAdmin}
                          aria-label={`${row.label} to ${s.name}`}
                          onChange={() => onToggle(row.id, s.id)}
                        />
                        {on && (
                          <button
                            type="button"
                            className="text-11 text-tertiary hover:text-primary"
                            title="Edit rules"
                            aria-label={`Edit rules for ${row.label} to ${s.name}`}
                            onClick={() => onEdit(row.id, s.id)}
                          >
                            Rules
                          </button>
                        )}
                      </span>
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ruleSummary(t: TWorkflowTransition) {
  const parts: string[] = [];
  if (t.conditions.roles.length)
    parts.push(t.conditions.roles.includes(20) && t.conditions.roles.length === 1 ? "admins only" : "role limited");
  if (t.conditions.only_assignee) parts.push("assignee only");
  if (t.approval?.required) parts.push(t.approval.count > 1 ? `needs ${t.approval.count} approvals` : "needs approval");
  if (t.validators.require_fields.length) parts.push(`requires ${t.validators.require_fields.join(", ")}`);
  if (t.validators.require_checklist_complete) parts.push("checklist complete");
  if (t.post_functions.assign_to_me) parts.push("assigns to me");
  if (t.post_functions.clear_assignee) parts.push("clears assignee");
  if (t.post_functions.set_resolution) parts.push(`resolution ${t.post_functions.set_resolution}`);
  return parts.join(" · ");
}

function TransitionList({
  transitions,
  stateName,
  onEdit,
  onAdd,
  isAdmin,
}: {
  transitions: TDraftTransition[];
  stateName: (id: string | null) => string;
  onEdit: (key: string) => void;
  onAdd: () => void;
  isAdmin: boolean;
}) {
  if (transitions.length === 0) {
    return (
      <EmptyState
        title="No transitions yet"
        body="Add transitions in the matrix, or generate a Jira-style default to start from."
        action={
          isAdmin ? (
            <Button variant="secondary" size="md" stretch="auto" label="Add transition" onClick={onAdd} />
          ) : undefined
        }
      />
    );
  }
  return (
    <div className="flex flex-col gap-2">
      <ul className="divide-y divide-subtle rounded-lg border border-subtle bg-surface-1">
        {transitions.map((t) => (
          <li key={t.key}>
            <button
              type="button"
              onClick={() => onEdit(t.key)}
              className="flex w-full items-center justify-between gap-4 px-4 py-2.5 text-left hover:bg-layer-1"
            >
              <span className="flex flex-col">
                <span className="text-13 font-medium text-primary">{t.name || stateName(t.to_state_id)}</span>
                <span className="text-12 text-tertiary">
                  {stateName(t.from_state_id)} {"->"} {stateName(t.to_state_id)}
                </span>
              </span>
              <span className="max-w-[50%] truncate text-12 text-tertiary">{ruleSummary(t)}</span>
            </button>
          </li>
        ))}
      </ul>
      {isAdmin && (
        <div>
          <Button variant="secondary" size="md" stretch="auto" label="Add transition" onClick={onAdd} />
        </div>
      )}
    </div>
  );
}

const toggleIn = <T,>(list: T[], value: T) =>
  list.includes(value) ? list.filter((x) => x !== value) : [...list, value];

function TransitionDrawer({
  workspaceSlug,
  projectId,
  transition: t,
  states,
  isAdmin,
  onChange,
  onRemove,
  onClose,
}: {
  workspaceSlug: string;
  projectId: string;
  transition: TDraftTransition;
  states: TWorkflowState[];
  isAdmin: boolean;
  onChange: (patch: Partial<TDraftTransition>) => void;
  onRemove: () => void;
  onClose: () => void;
}) {
  return (
    <div
      className="fixed inset-0 z-30 flex justify-end bg-black/30"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
      role="presentation"
    >
      <aside
        role="dialog"
        aria-modal="true"
        aria-label="Transition rules"
        className="shadow-xl flex h-full w-full max-w-md flex-col border-l border-subtle bg-surface-1"
        onKeyDown={(e) => e.key === "Escape" && onClose()}
      >
        <header className="flex items-center justify-between border-b border-subtle px-5 py-3">
          <h2 className="text-15 font-semibold text-primary">Transition rules</h2>
          <Button variant="secondary" size="md" stretch="auto" label="Done" onClick={onClose} />
        </header>
        <div className="flex flex-1 flex-col gap-5 overflow-y-auto px-5 py-4">
          <Field label="Name" hint="Shown on buttons, e.g. Start progress.">
            <TextInput
              value={t.name}
              disabled={!isAdmin}
              maxLength={255}
              onChange={(e) => onChange({ name: e.target.value })}
            />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="From">
              <SelectInput
                value={t.from_state_id ?? ""}
                disabled={!isAdmin}
                onChange={(e) => onChange({ from_state_id: e.target.value || null })}
              >
                <option value="">Any state</option>
                {states.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </SelectInput>
            </Field>
            <Field label="To">
              <SelectInput
                value={t.to_state_id}
                disabled={!isAdmin}
                onChange={(e) => onChange({ to_state_id: e.target.value })}
              >
                {states.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </SelectInput>
            </Field>
          </div>
          {t.from_state_id === t.to_state_id && <p className="text-12 text-danger-primary">From and To must differ.</p>}

          <fieldset className="flex flex-col gap-2" disabled={!isAdmin}>
            <legend className="mb-1 text-13 font-semibold text-primary">Who can do it</legend>
            <p className="text-11 text-tertiary">Leave all unchecked to allow every project member.</p>
            {ROLE_OPTIONS.map((r) => (
              <Checkbox
                key={r.key}
                checked={t.conditions.roles.includes(r.key)}
                label={r.label}
                onChange={() =>
                  onChange({
                    conditions: {
                      ...t.conditions,
                      roles: toggleIn(t.conditions.roles, r.key),
                    },
                  })
                }
              />
            ))}
            <Checkbox
              checked={t.conditions.only_assignee}
              label="Only an assignee of the item"
              onChange={(v) => onChange({ conditions: { ...t.conditions, only_assignee: v } })}
            />
          </fieldset>

          <ApprovalFields
            workspaceSlug={workspaceSlug}
            projectId={projectId}
            value={t.approval}
            disabled={!isAdmin}
            onChange={(approval) => onChange({ approval })}
          />

          <fieldset className="flex flex-col gap-2" disabled={!isAdmin}>
            <legend className="mb-1 text-13 font-semibold text-primary">Required before moving</legend>
            {FIELD_OPTIONS.map((f) => (
              <Checkbox
                key={f.key}
                checked={t.validators.require_fields.includes(f.key)}
                label={f.label}
                onChange={() =>
                  onChange({
                    validators: {
                      ...t.validators,
                      require_fields: toggleIn(t.validators.require_fields, f.key),
                    },
                  })
                }
              />
            ))}
            <Checkbox
              checked={t.validators.require_checklist_complete}
              label="Mandatory checklist items complete"
              onChange={(v) =>
                onChange({
                  validators: {
                    ...t.validators,
                    require_checklist_complete: v,
                  },
                })
              }
            />
          </fieldset>

          <fieldset className="flex flex-col gap-2" disabled={!isAdmin}>
            <legend className="mb-1 text-13 font-semibold text-primary">After moving</legend>
            <Checkbox
              checked={t.post_functions.assign_to_me}
              label="Assign the item to the person moving it"
              onChange={(v) =>
                onChange({
                  post_functions: {
                    ...t.post_functions,
                    assign_to_me: v,
                    clear_assignee: v ? false : t.post_functions.clear_assignee,
                  },
                })
              }
            />
            <Checkbox
              checked={t.post_functions.clear_assignee}
              label="Clear the assignees"
              onChange={(v) =>
                onChange({
                  post_functions: {
                    ...t.post_functions,
                    clear_assignee: v,
                    assign_to_me: v ? false : t.post_functions.assign_to_me,
                  },
                })
              }
            />
            <Field label="Set resolution to" hint="Leave empty to keep the current resolution.">
              <TextInput
                value={t.post_functions.set_resolution ?? ""}
                maxLength={64}
                placeholder="e.g. Done"
                onChange={(e) =>
                  onChange({
                    post_functions: {
                      ...t.post_functions,
                      set_resolution: e.target.value || null,
                    },
                  })
                }
              />
            </Field>
          </fieldset>
        </div>
        {isAdmin && (
          <footer className="flex justify-between border-t border-subtle px-5 py-3">
            <Button variant="secondary" size="md" stretch="auto" label="Delete transition" onClick={onRemove} />
          </footer>
        )}
      </aside>
    </div>
  );
}
