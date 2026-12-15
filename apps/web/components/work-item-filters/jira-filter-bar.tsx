/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useRef, useState } from "react";
import { observer } from "mobx-react";
import { useNavigate } from "react-router";
import useSWR from "swr";
import { ChevronDownOutline } from "@makeplane/propel/icons";
import type { IWorkItemFilterInstance } from "@plane/shared-state";
import { COLLECTION_OPERATOR, LOGICAL_OPERATOR } from "@plane/types";
import type { TWorkItemFilterProperty } from "@plane/types";
import { cn } from "@plane/utils";
import { useLabel } from "@/hooks/store/use-label";
import { useMember } from "@/hooks/store/use-member";
import { useUser } from "@/hooks/store/user/user-user";
import { useEpics, useProjectConfig } from "@/components/work-types/use-work-types";
import { jqlService } from "@/services/jql.service";
import { WorkTypeIcon } from "@/components/work-types/work-type-icon";

type Option = {
  id: string;
  label: string;
  icon?: React.ReactNode;
  hint?: string;
};

type Props = {
  filter: IWorkItemFilterInstance;
  projectId: string;
  workspaceSlug: string;
};

/** Jira's one-click filter buttons: Type, Epic, Version, Component, Label. Each writes an `in` condition. */
export const JiraFilterBar = observer(function JiraFilterBar({ filter, projectId, workspaceSlug }: Props) {
  const { data: config } = useProjectConfig(workspaceSlug, projectId);
  const { getProjectLabels } = useLabel();
  const { data: epicData } = useEpics(workspaceSlug, projectId);

  const typeOptions: Option[] = (config?.types ?? []).map((t) => ({
    id: t.id,
    label: t.name,
    icon: <WorkTypeIcon icon={t.icon} color={t.color} name={t.name} size={14} />,
  }));
  const epicOptions: Option[] = (epicData?.epics ?? []).map((e) => ({
    id: e.id,
    label: e.name,
    hint: e.key,
    icon: <span className="size-2.5 shrink-0 rounded-sm" style={{ backgroundColor: e.color }} />,
  }));
  const versionOptions: Option[] = (config?.versions ?? [])
    .filter((v) => v.status !== "archived")
    .map((v) => ({
      id: v.id,
      label: v.name,
      hint: v.status === "released" ? "Released" : undefined,
    }));
  const componentOptions: Option[] = (config?.components ?? []).map((c) => ({
    id: c.id,
    label: c.name,
  }));
  const labelOptions: Option[] = (getProjectLabels(projectId) ?? []).map((l) => ({
    id: l.id,
    label: l.name,
    icon: <span className="size-2 shrink-0 rounded-full" style={{ backgroundColor: l.color }} />,
  }));

  // select and multi-select custom fields, one entry per choice ("<field id>:<option id>")
  const fieldOptions: Option[] = (config?.custom_fields ?? [])
    .filter((f) => f.is_active && (f.field_type === "select" || f.field_type === "multi_select"))
    .flatMap((f) => f.options.map((o) => ({ id: `${f.id}:${o.id}`, label: `${f.name}: ${o.label}` })));
  // user custom fields: "is me" first, then each person ("<field id>:<user id>")
  const { data: currentUser } = useUser();
  const {
    getUserDetails,
    project: { getProjectMemberIds },
  } = useMember();
  const memberIds = (getProjectMemberIds(projectId, false) ?? []).filter((id) => getUserDetails(id));
  const userFields = (config?.custom_fields ?? []).filter((f) => f.is_active && f.field_type === "user");
  // oxlint-disable-next-line oxc/no-map-spread -- builds new option objects per field; nothing existing is spread-modified
  const userFieldOptions: Option[] = userFields.flatMap((f) => [
    ...(currentUser?.id ? [{ id: `${f.id}:${currentUser.id}`, label: `${f.name}: me` }] : []),
    ...memberIds
      .filter((id) => id !== currentUser?.id)
      .map((id) => ({ id: `${f.id}:${id}`, label: `${f.name}: ${getUserDetails(id)?.display_name ?? ""}` })),
  ]);
  const dateFields = (config?.custom_fields ?? []).filter((f) => f.is_active && f.field_type === "date");

  const buttons: {
    property: TWorkItemFilterProperty;
    label: string;
    options: Option[];
  }[] = [
    { property: "type_id", label: "Type", options: typeOptions },
    { property: "epic_id", label: "Epic", options: epicOptions },
    { property: "release_id", label: "Version", options: versionOptions },
    { property: "component_id", label: "Component", options: componentOptions },
    { property: "label_id", label: "Label", options: labelOptions },
    { property: "field_value", label: "Field", options: [...fieldOptions, ...userFieldOptions] },
    { property: "affects_customers", label: "Affects customers", options: CUSTOMER_OPTIONS },
  ];

  return (
    <>
      {buttons
        .filter((b) => b.options.length > 0)
        .map((b) => (
          <FilterButton key={b.property} filter={filter} {...b} />
        ))}
      {dateFields.length > 0 && <DateFieldFilter filter={filter} fields={dateFields} />}
      <SavedFiltersMenu workspaceSlug={workspaceSlug} projectId={projectId} filter={filter} />
    </>
  );
});

/**
 * Jira's "Custom filters": the saved JQL filters. With a list `filter` the pick narrows the list in place
 * (clear restores it); without one (board, backlog) it opens the issue navigator.
 */
export const SavedFiltersMenu = observer(function SavedFiltersMenu({
  workspaceSlug,
  projectId,
  filter,
  activeId: pickedId,
  onPick,
}: {
  workspaceSlug: string;
  projectId: string;
  filter?: IWorkItemFilterInstance;
  /** Board and backlog keep the pick in their own state: the saved filter narrows them in place. */
  activeId?: string;
  onPick?: (id: string) => void;
}) {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const { data } = useSWR(
    ["saved-filters", workspaceSlug, projectId],
    () => jqlService.listFilters(workspaceSlug, projectId),
    { revalidateOnFocus: false }
  );
  const filters = data?.results ?? [];
  const condition = filter?.findFirstConditionByPropertyAndOperator("saved_filter_id", COLLECTION_OPERATOR.IN);
  const rawActive = condition?.value;
  const activeId = onPick
    ? (pickedId ?? "")
    : Array.isArray(rawActive)
      ? String(rawActive[0] ?? "")
      : rawActive
        ? String(rawActive)
        : "";
  const active = filters.find((f) => f.id === activeId);
  const apply = (id: string) => {
    if (onPick) {
      onPick(id);
      setOpen(false);
      return;
    }
    if (!filter) return void navigate(`/${workspaceSlug}/search?filter=${id}`);
    if (condition && !id) filter.removeCondition(condition.id);
    else if (condition) filter.updateConditionValue(condition.id, [id]);
    else if (id)
      filter.addCondition(
        LOGICAL_OPERATOR.AND,
        { property: "saved_filter_id", operator: COLLECTION_OPERATOR.IN, value: [id] },
        false
      );
    setOpen(false);
  };

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className={cn(
          "flex h-7 items-center gap-1 rounded-md border px-2 text-12 font-medium",
          active
            ? "border-accent-strong bg-accent-subtle text-accent-primary"
            : "border-subtle text-secondary hover:bg-layer-1 hover:text-primary"
        )}
      >
        {active ? `Custom filter: ${active.name}` : "Custom filters"}
        <ChevronDownOutline className="size-3" />
      </button>
      {open && (
        <div className="shadow-lg absolute top-full left-0 z-30 mt-1 w-64 overflow-hidden rounded-lg border border-subtle bg-surface-1">
          <ul className="max-h-72 overflow-y-auto py-1" aria-label="Saved filters">
            {filters.map((f) => (
              <li key={f.id}>
                <button
                  type="button"
                  title={f.jql}
                  aria-pressed={f.id === activeId}
                  onClick={() => apply(f.id === activeId ? "" : f.id)}
                  className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-13 hover:bg-layer-1"
                >
                  {(filter || onPick) && (
                    <input type="checkbox" readOnly tabIndex={-1} checked={f.id === activeId} className="size-3.5" />
                  )}
                  <span className="min-w-0 flex-1 truncate text-primary">{f.name}</span>
                  {f.is_favourite && <span className="text-11 text-tertiary">Starred</span>}
                </button>
              </li>
            ))}
            {filters.length === 0 && <li className="px-3 py-2 text-12 text-tertiary">No saved filters yet</li>}
          </ul>
          <div className="border-t border-subtle p-1.5">
            {active && (
              <button
                type="button"
                className="w-full rounded px-2 py-1 text-left text-12 text-tertiary hover:bg-layer-1 hover:text-primary"
                onClick={() => apply("")}
              >
                Clear custom filter
              </button>
            )}
            <button
              type="button"
              className="w-full rounded px-2 py-1 text-left text-12 text-tertiary hover:bg-layer-1 hover:text-primary"
              onClick={() => void navigate(`/${workspaceSlug}/search`)}
            >
              Manage filters
            </button>
          </div>
        </div>
      )}
    </div>
  );
});

type DateField = { id: string; name: string };
const DATE_MODES = [
  { id: "after", label: "On or after" },
  { id: "before", label: "On or before" },
  { id: "between", label: "Between" },
] as const;

const isDate = (v: string) => /^[^:]+:(before|after|between):/.test(v);

/** Date custom fields: on or after / on or before / between. Writes `<field>:<mode>:<date>` into field_value. */
const DateFieldFilter = observer(function DateFieldFilter({
  filter,
  fields,
}: {
  filter: IWorkItemFilterInstance;
  fields: DateField[];
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const [fieldId, setFieldId] = useState(fields[0]?.id ?? "");
  const [mode, setMode] = useState<(typeof DATE_MODES)[number]["id"]>("after");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const condition = filter.findFirstConditionByPropertyAndOperator("field_value", COLLECTION_OPERATOR.IN);
  const rawValues = condition?.value;
  const values: string[] = Array.isArray(rawValues) ? rawValues.map(String) : rawValues ? [String(rawValues)] : [];
  const applied = values.filter(isDate);
  const describe = (v: string) => {
    const [id, kind, rest] = [v.split(":")[0], v.split(":")[1], v.split(":").slice(2).join(":")];
    const name = fields.find((f) => f.id === id)?.name ?? "Date";
    return kind === "between"
      ? `${name}: ${rest.replace("..", " – ")}`
      : `${name} ${kind === "before" ? "≤" : "≥"} ${rest}`;
  };

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const write = (next: string[]) => {
    if (condition && next.length === 0) filter.removeCondition(condition.id);
    else if (condition) filter.updateConditionValue(condition.id, next);
    else if (next.length > 0)
      filter.addCondition(
        LOGICAL_OPERATOR.AND,
        { property: "field_value", operator: COLLECTION_OPERATOR.IN, value: next },
        false
      );
  };
  const valid = fieldId && (mode === "between" ? from && to && from <= to : mode === "before" ? to : from);
  const apply = () => {
    if (!valid) return;
    const entry =
      mode === "between" ? `${fieldId}:between:${from}..${to}` : `${fieldId}:${mode}:${mode === "before" ? to : from}`;
    write([...values.filter((v) => !v.startsWith(`${fieldId}:`) || !isDate(v)), entry]);
    setOpen(false);
  };
  const inputClass =
    "h-7 flex-1 rounded-md border border-subtle bg-surface-1 px-2 text-12 text-primary outline-none focus:border-accent-strong";

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className={cn(
          "flex h-7 items-center gap-1 rounded-md border px-2 text-12 font-medium",
          applied.length > 0
            ? "border-accent-strong bg-accent-subtle text-accent-primary"
            : "border-subtle text-secondary hover:bg-layer-1 hover:text-primary"
        )}
      >
        {applied.length === 0 ? "Dates" : applied.length === 1 ? describe(applied[0]) : `Dates (${applied.length})`}
        <ChevronDownOutline className="size-3" />
      </button>
      {open && (
        <div className="shadow-lg absolute top-full left-0 z-30 mt-1 w-72 rounded-lg border border-subtle bg-surface-1 p-3">
          <div className="flex flex-col gap-2">
            {fields.length > 1 && (
              <select
                aria-label="Date field"
                value={fieldId}
                onChange={(e) => setFieldId(e.target.value)}
                className={inputClass}
              >
                {fields.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.name}
                  </option>
                ))}
              </select>
            )}
            {fields.length === 1 && <div className="text-12 text-secondary">{fields[0].name}</div>}
            <select
              aria-label="Condition"
              value={mode}
              onChange={(e) => setMode(e.target.value as typeof mode)}
              className={inputClass}
            >
              {DATE_MODES.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                </option>
              ))}
            </select>
            <div className="flex items-center gap-2">
              {mode !== "before" && (
                <input
                  type="date"
                  aria-label={mode === "between" ? "From" : "Date"}
                  value={from}
                  onChange={(e) => setFrom(e.target.value)}
                  className={inputClass}
                />
              )}
              {mode !== "after" && (
                <input
                  type="date"
                  aria-label={mode === "between" ? "To" : "Date"}
                  value={to}
                  onChange={(e) => setTo(e.target.value)}
                  className={inputClass}
                />
              )}
            </div>
            <div className="flex items-center justify-between">
              <button
                type="button"
                className="text-12 text-tertiary hover:text-primary disabled:opacity-40"
                disabled={applied.length === 0}
                onClick={() => {
                  write(values.filter((v) => !isDate(v)));
                  setOpen(false);
                }}
              >
                Clear dates
              </button>
              <button
                type="button"
                disabled={!valid}
                onClick={apply}
                className="h-7 rounded-md bg-accent-primary px-3 text-12 font-medium text-on-color disabled:opacity-40"
              >
                Apply
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
});

// "Affects customers": any, or at least N (one pick; the server reads the smallest value)
const CUSTOMER_OPTIONS: Option[] = [
  { id: "1", label: "Any customer" },
  { id: "2", label: "2 or more" },
  { id: "3", label: "3 or more" },
  { id: "5", label: "5 or more" },
];

const FilterButton = observer(function FilterButton(props: {
  filter: IWorkItemFilterInstance;
  property: TWorkItemFilterProperty;
  label: string;
  options: Option[];
}) {
  const { filter, property, label, options } = props;
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const ref = useRef<HTMLDivElement>(null);
  const condition = filter.findFirstConditionByPropertyAndOperator(property, COLLECTION_OPERATOR.IN);
  const raw = condition?.value;
  const all = Array.isArray(raw) ? raw.map(String) : raw ? [String(raw)] : [];
  // date entries of field_value belong to the Dates button: keep them out of this list but never drop them
  const keep = property === "field_value" ? all.filter((v) => /^[^:]+:(before|after|between):/.test(v)) : [];
  const selected = new Set<string>(all.filter((v) => !keep.includes(v)));

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const set = (next: Set<string>) => {
    const values = [...Array.from(next), ...keep];
    if (condition && values.length === 0) filter.removeCondition(condition.id);
    else if (condition) filter.updateConditionValue(condition.id, values);
    else if (values.length > 0)
      filter.addCondition(LOGICAL_OPERATOR.AND, { property, operator: COLLECTION_OPERATOR.IN, value: values }, false);
  };
  const toggle = (id: string) => {
    const next = new Set<string>(property === "affects_customers" ? [] : selected);
    if (selected.has(id)) next.delete(id);
    else next.add(id);
    set(next);
  };

  const q = query.trim().toLowerCase();
  const rows = options.filter((o) => !q || o.label.toLowerCase().includes(q));
  const first = options.find((o) => selected.has(o.id));

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className={cn(
          "flex h-7 items-center gap-1 rounded-md border px-2 text-12 font-medium",
          selected.size > 0
            ? "border-accent-strong bg-accent-subtle text-accent-primary"
            : "border-subtle text-secondary hover:bg-layer-1 hover:text-primary"
        )}
      >
        {selected.size === 0
          ? label
          : selected.size === 1 && first
            ? `${label}: ${first.label}`
            : `${label} (${selected.size})`}
        <ChevronDownOutline className="size-3" />
      </button>
      {open && (
        <div className="shadow-lg absolute top-full left-0 z-30 mt-1 w-64 overflow-hidden rounded-lg border border-subtle bg-surface-1">
          {options.length > 6 && (
            <div className="border-b border-subtle p-2">
              <input
                // oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor)
                autoFocus
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder={`Search ${label.toLowerCase()}`}
                aria-label={`Search ${label.toLowerCase()}`}
                className="w-full rounded-md border border-subtle bg-surface-1 px-2 py-1 text-13 outline-none focus:border-accent-strong"
              />
            </div>
          )}
          <ul className="max-h-72 overflow-y-auto py-1" aria-label={label}>
            {rows.map((o) => (
              <li key={o.id}>
                <button
                  type="button"
                  aria-pressed={selected.has(o.id)}
                  onClick={() => toggle(o.id)}
                  className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-13 hover:bg-layer-1"
                >
                  <input type="checkbox" readOnly tabIndex={-1} checked={selected.has(o.id)} className="size-3.5" />
                  {o.icon}
                  <span className="min-w-0 flex-1 truncate text-primary">{o.label}</span>
                  {o.hint && <span className="text-11 text-tertiary">{o.hint}</span>}
                </button>
              </li>
            ))}
            {rows.length === 0 && <li className="px-3 py-2 text-12 text-tertiary">No matches</li>}
          </ul>
          {selected.size > 0 && (
            <div className="border-t border-subtle p-1.5">
              <button
                type="button"
                className="w-full rounded px-2 py-1 text-left text-12 text-tertiary hover:bg-layer-1 hover:text-primary"
                onClick={() => set(new Set())}
              >
                Clear {label.toLowerCase()}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
});
