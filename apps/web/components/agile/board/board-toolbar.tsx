/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useMemo } from "react";
import { observer } from "mobx-react";
import { Avatar } from "@makeplane/propel/components/avatar";
import { Button } from "@makeplane/propel/components/button";
import { SearchOutline, SettingsOutline } from "@makeplane/propel/icons";
import { cn, getFileURL } from "@plane/utils";
import { useMember } from "@/hooks/store/use-member";
import type { TSprint } from "@/services/agile.service";
import type { TBoardItem, TSwimlane } from "@/services/board.service";
import { SavedFiltersMenu } from "@/components/work-item-filters/jira-filter-bar";
import { sprintDateRange } from "../utils";
import type { TFilters } from "./utils";
import { ALL_ACTIVE, UNASSIGNED, daysLeft, emptyFilters, isFiltering } from "./utils";

const selectClass =
  "h-7 rounded-md border border-subtle-1 bg-surface-1 px-2 text-caption-md-regular text-secondary outline-none focus:border-accent-strong";

const LANES: { value: TSwimlane; label: string }[] = [
  { value: "none", label: "None" },
  { value: "assignee", label: "Assignee" },
  { value: "epic", label: "Epic" },
  { value: "parent", label: "Parent" },
];

type HeaderProps = {
  sprints: TSprint[];
  shown: TSprint[];
  selected: string;
  now: number;
  canEdit: boolean;
  canAdmin: boolean;
  onSelect: (value: string) => void;
  onComplete: (sprint: TSprint) => void;
  onSettings: () => void;
};

export function BoardHeading(props: HeaderProps) {
  const { sprints, shown, selected, now, canEdit, canAdmin } = props;
  const many = shown.length > 1;
  return (
    <div className="flex flex-col gap-2 px-4 pt-3">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <h1 className="sr-only">Active sprints board</h1>
        {shown.map((sprint) => {
          const left = daysLeft(sprint, now);
          return (
            <div key={sprint.id} className="flex min-w-0 items-center gap-2">
              <span className="truncate text-h6-semibold text-primary">{sprint.name}</span>
              <span className="shrink-0 text-caption-md-regular text-tertiary">{sprintDateRange(sprint)}</span>
              {left && (
                <span
                  className={cn(
                    "shrink-0 rounded-full px-2 py-0.5 text-caption-sm-medium",
                    left.late ? "bg-[rgba(239,68,68,0.12)] text-[#dc2626]" : "bg-layer-1 text-secondary"
                  )}
                >
                  {left.text}
                </span>
              )}
              {canEdit && many && (
                <Button
                  variant="secondary"
                  size="sm"
                  stretch="auto"
                  label="Complete"
                  onClick={() => props.onComplete(sprint)}
                />
              )}
            </div>
          );
        })}
        <div className="ml-auto flex items-center gap-2">
          {sprints.length > 1 && (
            <>
              <label className="sr-only" htmlFor="board-sprint">
                Sprint
              </label>
              <select
                id="board-sprint"
                className={selectClass}
                value={selected}
                onChange={(e) => props.onSelect(e.target.value)}
              >
                <option value={ALL_ACTIVE}>All active sprints</option>
                {sprints.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </>
          )}
          {canAdmin && (
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              icon={<SettingsOutline className="size-3.5" />}
              label="Board settings"
              onClick={props.onSettings}
            />
          )}
          {canEdit && !many && shown[0] && (
            <Button
              variant="primary"
              size="sm"
              stretch="auto"
              label="Complete sprint"
              onClick={() => props.onComplete(shown[0])}
            />
          )}
        </div>
      </div>
      {shown.length === 1 && shown[0].goal && (
        <p className="max-w-3xl text-body-sm-regular text-secondary">
          <span className="text-caption-md-medium text-tertiary">Goal </span>
          {shown[0].goal}
        </p>
      )}
      {many && (
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-body-sm-regular text-secondary">
          {shown
            .filter((s) => s.goal)
            .map((s) => (
              <li key={s.id}>
                <span className="text-caption-md-medium text-tertiary">{s.name} goal </span>
                {s.goal}
              </li>
            ))}
        </ul>
      )}
    </div>
  );
}

const PersonToggle = observer(function PersonToggle(props: {
  id: string;
  active: boolean;
  onToggle: (id: string) => void;
}) {
  const { getUserDetails } = useMember();
  const user = props.id === UNASSIGNED ? null : getUserDetails(props.id);
  const label = props.id === UNASSIGNED ? "Unassigned" : (user?.display_name ?? "Member");
  return (
    <button
      type="button"
      title={label}
      aria-label={`Filter by ${label}`}
      aria-pressed={props.active}
      onClick={() => props.onToggle(props.id)}
      className={cn(
        "border-surface-1 -ml-1 flex size-7 items-center justify-center rounded-full border-2 transition-transform first:ml-0 hover:z-10 hover:-translate-y-0.5",
        props.active && "ring-accent-primary z-10 ring-2"
      )}
    >
      {props.id === UNASSIGNED ? (
        <span className="flex size-6 items-center justify-center rounded-full border border-dashed border-subtle-1 bg-layer-1 text-caption-sm-medium text-tertiary">
          ?
        </span>
      ) : (
        <Avatar alt={label} fallback={label[0]?.toUpperCase()} src={getFileURL(user?.avatar_url ?? "")} size="sm" />
      )}
    </button>
  );
});

const PersonOption = observer(function PersonOption({ id }: { id: string }) {
  const { getUserDetails } = useMember();
  return <option value={id}>{getUserDetails(id)?.display_name ?? "Member"}</option>;
});

const VISIBLE_PEOPLE = 4;

type FilterProps = {
  items: TBoardItem[];
  filters: TFilters;
  meId: string | undefined;
  swimlane: TSwimlane;
  searchRef: React.RefObject<HTMLInputElement | null>;
  typeName: (id: string) => string;
  versions: { id: string; name: string }[];
  components: { id: string; name: string }[];
  labels: { id: string; name: string }[];
  workspaceSlug: string;
  projectId: string;
  onFilters: (next: TFilters) => void;
  onSwimlane: (value: TSwimlane) => void;
};

export function BoardFilters(props: FilterProps) {
  const { items, filters, meId, swimlane, searchRef, typeName } = props;

  const people = useMemo(() => {
    const counts = new Map<string, number>();
    for (const item of items) for (const id of item.assignee_ids) counts.set(id, (counts.get(id) ?? 0) + 1);
    // oxlint-disable-next-line unicorn/no-array-sort -- sorts a local copy (tsconfig lib predates ES2023 Array#toSorted)
    return [...counts.keys()].sort(
      (a, b) => Number(b === meId) - Number(a === meId) || (counts.get(b) ?? 0) - (counts.get(a) ?? 0)
    );
  }, [items, meId]);
  const types = useMemo(() => [...new Set(items.map((i) => i.type_id).filter(Boolean) as string[])], [items]);
  const epics = useMemo(() => {
    const map = new Map<string, string>();
    for (const item of items) if (item.epic) map.set(item.epic.id, item.epic.name);
    // oxlint-disable-next-line unicorn/no-array-sort -- sorts a local copy (tsconfig lib predates ES2023 Array#toSorted)
    return [...map.entries()].sort((a, b) => a[1].localeCompare(b[1]));
  }, [items]);

  const set = (patch: Partial<TFilters>) => props.onFilters({ ...filters, ...patch });
  const toggle = (id: string) => {
    const next = new Set(filters.assignees);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    set({ assignees: next });
  };
  const head = people.slice(0, VISIBLE_PEOPLE);
  const rest = people.slice(VISIBLE_PEOPLE);
  const chip = (on: boolean) =>
    cn(
      "h-7 rounded-md border px-2.5 text-caption-md-medium transition-colors",
      on
        ? "border-accent-strong bg-accent-subtle text-accent-primary"
        : "border-subtle-1 bg-surface-1 text-secondary hover:bg-layer-1"
    );

  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-subtle px-4 py-2">
      <div className="relative">
        <SearchOutline className="pointer-events-none absolute top-1/2 left-2 size-3.5 -translate-y-1/2 text-tertiary" />
        <input
          ref={searchRef}
          type="search"
          value={filters.search}
          onChange={(e) => set({ search: e.target.value })}
          placeholder="Search key or title"
          aria-label="Search the board"
          className="h-7 w-48 rounded-md border border-subtle-1 bg-surface-1 pr-2 pl-7 text-caption-md-regular text-primary outline-none placeholder:text-placeholder focus:border-accent-strong"
        />
      </div>
      <div className="flex items-center pl-1" role="group" aria-label="Assignees">
        <PersonToggle id={UNASSIGNED} active={filters.assignees.has(UNASSIGNED)} onToggle={toggle} />
        {head.map((id) => (
          <PersonToggle key={id} id={id} active={filters.assignees.has(id)} onToggle={toggle} />
        ))}
        {rest.length > 0 && (
          <select
            aria-label={`${rest.length} more assignees`}
            className={cn(selectClass, "ml-1 w-14")}
            value=""
            onChange={(e) => e.target.value && toggle(e.target.value)}
          >
            <option value="">+{rest.length}</option>
            {rest.map((id) => (
              <PersonOption key={id} id={id} />
            ))}
          </select>
        )}
      </div>
      <button
        type="button"
        aria-pressed={filters.mine}
        className={chip(filters.mine)}
        onClick={() => set({ mine: !filters.mine })}
      >
        Only my items
      </button>
      <button
        type="button"
        aria-pressed={filters.recent}
        className={chip(filters.recent)}
        onClick={() => set({ recent: !filters.recent })}
      >
        Recently updated
      </button>
      <select
        aria-label="Work type"
        className={selectClass}
        value={filters.type}
        onChange={(e) => set({ type: e.target.value })}
      >
        <option value="">All types</option>
        {types.map((id) => (
          <option key={id} value={id}>
            {typeName(id)}
          </option>
        ))}
      </select>
      <select
        aria-label="Epic"
        className={cn(selectClass, "max-w-44")}
        value={filters.epic}
        onChange={(e) => set({ epic: e.target.value })}
      >
        <option value="">All epics</option>
        {epics.map(([id, name]) => (
          <option key={id} value={id}>
            {name}
          </option>
        ))}
      </select>
      {props.versions.length > 0 && (
        <select
          aria-label="Version"
          className={cn(selectClass, "max-w-40")}
          value={filters.version}
          onChange={(e) => set({ version: e.target.value })}
        >
          <option value="">All versions</option>
          {props.versions.map((v) => (
            <option key={v.id} value={v.id}>
              {v.name}
            </option>
          ))}
        </select>
      )}
      {props.components.length > 0 && (
        <select
          aria-label="Component"
          className={cn(selectClass, "max-w-40")}
          value={filters.component}
          onChange={(e) => set({ component: e.target.value })}
        >
          <option value="">All components</option>
          {props.components.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      )}
      {props.labels.length > 0 && (
        <select
          aria-label="Label"
          className={cn(selectClass, "max-w-40")}
          value={filters.label}
          onChange={(e) => set({ label: e.target.value })}
        >
          <option value="">All labels</option>
          {props.labels.map((l) => (
            <option key={l.id} value={l.id}>
              {l.name}
            </option>
          ))}
        </select>
      )}
      <SavedFiltersMenu
        workspaceSlug={props.workspaceSlug}
        projectId={props.projectId}
        activeId={filters.saved}
        onPick={(id) => props.onFilters({ ...filters, saved: id })}
      />
      {isFiltering(filters) && (
        <button
          type="button"
          className="text-caption-md-medium text-accent-primary hover:underline"
          onClick={() => props.onFilters(emptyFilters())}
        >
          Clear filters
        </button>
      )}
      <div className="ml-auto flex items-center gap-1.5">
        <label className="text-caption-md-regular text-tertiary" htmlFor="board-lanes">
          Group by
        </label>
        <select
          id="board-lanes"
          className={selectClass}
          value={swimlane}
          onChange={(e) => props.onSwimlane(e.target.value as TSwimlane)}
        >
          {LANES.map((l) => (
            <option key={l.value} value={l.value}>
              {l.label}
            </option>
          ))}
        </select>
      </div>
    </div>
  );
}
