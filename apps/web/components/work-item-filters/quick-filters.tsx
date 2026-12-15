/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
import { Avatar } from "@makeplane/propel/components/avatar";
import { MembersOutline, SearchOutline } from "@makeplane/propel/icons";
import { COLLECTION_OPERATOR, LOGICAL_OPERATOR } from "@plane/types";
import type { IWorkItemFilterInstance } from "@plane/shared-state";
import { cn, getFileURL } from "@plane/utils";
// hooks
import { useMember } from "@/hooks/store/use-member";
import { useUser } from "@/hooks/store/user/user-user";
import { supportService } from "@/services/support.service";
import { JiraFilterBar } from "./jira-filter-bar";

/** Faces shown inline, Unassigned included (Jira shows a handful and puts the rest behind "+N"). */
const INLINE_FACES = 5;
const NONE = "None";

type Props = {
  filter: IWorkItemFilterInstance;
  projectId: string;
  workspaceSlug: string;
};

/**
 * Jira-style quick filter above a project's work items. Order: Unassigned, me, then the people with the
 * most open items. One click filters by that person, more clicks add people (OR), clicking again removes.
 * "+N" opens a searchable list of everyone with access to the project.
 * Writes the same `assignee_id in [...]` condition as the Filters menu, so both stay in sync.
 */
export const WorkItemQuickFilters = observer(function WorkItemQuickFilters({
  filter,
  projectId,
  workspaceSlug,
}: Props) {
  const [open, setOpen] = useState(false);
  const { data: currentUser } = useUser();
  const {
    getUserDetails,
    project: { getProjectMemberIds },
  } = useMember();
  const { data: counts } = useSWR(
    ["assignee-counts", workspaceSlug, projectId],
    () => supportService.assigneeCounts(workspaceSlug, projectId),
    // live updates revalidate this key when a work item changes; no refetch on every tab focus
    { revalidateOnFocus: false, dedupingInterval: 15_000 }
  );

  const condition = filter.findFirstConditionByPropertyAndOperator("assignee_id", COLLECTION_OPERATOR.IN);
  const selected = useMemo(() => {
    const value = condition?.value;
    return new Set<string>(Array.isArray(value) ? value.map(String) : value ? [String(value)] : []);
  }, [condition?.value]);

  // Only people with access to this project. Me first, then by open items, then total, then name.
  const people = useMemo(() => {
    const ids = (getProjectMemberIds(projectId, false) ?? []).filter((id) => getUserDetails(id));
    const score = (id: string) => counts?.[id] ?? { open: 0, total: 0 };
    // oxlint-disable-next-line unicorn/no-array-sort -- sorts a local copy (tsconfig lib predates ES2023 Array#toSorted)
    return ids.sort(
      (a, b) =>
        Number(b === currentUser?.id) - Number(a === currentUser?.id) ||
        score(b).open - score(a).open ||
        score(b).total - score(a).total ||
        (getUserDetails(a)?.display_name ?? "").localeCompare(getUserDetails(b)?.display_name ?? "")
    );
  }, [getProjectMemberIds, projectId, getUserDetails, currentUser?.id, counts]);

  const setAssignees = (next: Set<string>) => {
    const values = Array.from(next);
    if (condition && values.length === 0) filter.removeCondition(condition.id);
    else if (condition) filter.updateConditionValue(condition.id, values);
    else if (values.length > 0)
      filter.addCondition(
        LOGICAL_OPERATOR.AND,
        {
          property: "assignee_id",
          operator: COLLECTION_OPERATOR.IN,
          value: values,
        },
        false
      );
  };

  const toggle = (id: string) => {
    const next = new Set(selected);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setAssignees(next);
  };

  const inline = [NONE, ...people.slice(0, INLINE_FACES - 1)];
  const rest = people.length - (INLINE_FACES - 1);
  // People picked from the dropdown who are not among the inline faces
  const selectedElsewhere = Array.from(selected).filter((id) => !inline.includes(id)).length;

  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-subtle bg-surface-1 px-page-x py-1.5">
      {people.length > 0 && (
        <div className="relative flex items-center" role="group" aria-label="Filter by assignee">
          {inline.map((id) => (
            <Face
              key={id}
              id={id}
              name={id === NONE ? "Unassigned" : (getUserDetails(id)?.display_name ?? "")}
              avatarUrl={id === NONE ? undefined : getUserDetails(id)?.avatar_url}
              active={selected.has(id)}
              onClick={() => toggle(id)}
              className="-ml-1 first:ml-0"
            />
          ))}
          {rest > 0 && (
            <button
              type="button"
              onClick={() => setOpen((v) => !v)}
              aria-expanded={open}
              aria-label={`Show all ${people.length} people`}
              className={cn(
                "relative -ml-1 flex h-6 min-w-6 items-center justify-center rounded-full px-1 text-11 font-medium ring-2 hover:z-20",
                selectedElsewhere > 0
                  ? "z-10 bg-accent-primary text-on-color ring-accent-strong"
                  : "ring-surface-1 bg-layer-2 text-secondary hover:text-primary"
              )}
            >
              +{selectedElsewhere > 0 ? selectedElsewhere : rest}
            </button>
          )}
          {open && (
            <PeopleMenu
              people={people}
              counts={counts}
              selected={selected}
              onToggle={toggle}
              onClose={() => setOpen(false)}
              getName={(id) => getUserDetails(id)?.display_name ?? ""}
              getAvatar={(id) => getUserDetails(id)?.avatar_url}
              currentUserId={currentUser?.id}
            />
          )}
        </div>
      )}
      {selected.size > 0 && (
        <button
          type="button"
          className="text-12 text-tertiary hover:text-primary"
          onClick={() => setAssignees(new Set())}
        >
          Clear
        </button>
      )}
      <span className="bg-subtle mx-1 h-5 w-px" aria-hidden />
      <SearchBox filter={filter} />
      <JiraFilterBar filter={filter} projectId={projectId} workspaceSlug={workspaceSlug} />
    </div>
  );
});

/** Quick search: title words or the key. Writes `search in [text]`, applied after a short pause. */
const SearchBox = observer(function SearchBox({ filter }: { filter: IWorkItemFilterInstance }) {
  const condition = filter.findFirstConditionByPropertyAndOperator("search", COLLECTION_OPERATOR.IN);
  const rawValue = condition?.value;
  const applied = Array.isArray(rawValue) ? String(rawValue[0] ?? "") : rawValue ? String(rawValue) : "";
  const [text, setText] = useState(applied);

  // follow "Clear all" and other outside changes
  useEffect(() => setText(applied), [applied]);

  useEffect(() => {
    const next = text.trim();
    if (next === applied) return;
    const t = setTimeout(() => {
      if (condition && !next) filter.removeCondition(condition.id);
      else if (condition) filter.updateConditionValue(condition.id, [next]);
      else
        filter.addCondition(
          LOGICAL_OPERATOR.AND,
          { property: "search", operator: COLLECTION_OPERATOR.IN, value: [next] },
          false
        );
    }, 350);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text]);

  return (
    <div className="relative">
      <SearchOutline className="pointer-events-none absolute top-1/2 left-2 size-3.5 -translate-y-1/2 text-tertiary" />
      <input
        type="search"
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="Search key or title"
        aria-label="Search work items"
        className="h-7 w-44 rounded-md border border-subtle bg-surface-1 pr-2 pl-7 text-12 text-primary outline-none placeholder:text-placeholder focus:border-accent-strong"
      />
    </div>
  );
});

function Face(props: {
  id: string;
  name: string;
  avatarUrl?: string | null;
  active: boolean;
  onClick: () => void;
  className?: string;
}) {
  const { id, name, avatarUrl, active, onClick, className } = props;
  return (
    <button
      type="button"
      aria-pressed={active}
      aria-label={`${active ? "Remove" : "Show"} ${id === NONE ? "unassigned items" : `items assigned to ${name}`}`}
      title={name}
      onClick={onClick}
      className={cn(
        "relative rounded-full ring-2 transition-transform hover:z-20 hover:-translate-y-0.5",
        active ? "z-10 ring-accent-strong" : "ring-surface-1",
        className
      )}
    >
      {id === NONE ? (
        <span className="flex size-6 items-center justify-center rounded-full border border-dashed border-strong bg-layer-1 text-tertiary">
          <MembersOutline className="size-3.5" />
        </span>
      ) : (
        <Avatar
          size="sm"
          src={getFileURL(avatarUrl ?? "")}
          alt={name}
          fallback={(name || "?").slice(0, 1).toUpperCase()}
        />
      )}
    </button>
  );
}

function PeopleMenu(props: {
  people: string[];
  counts?: Record<string, { open: number; total: number }>;
  selected: Set<string>;
  onToggle: (id: string) => void;
  onClose: () => void;
  getName: (id: string) => string;
  getAvatar: (id: string) => string | null | undefined;
  currentUserId?: string;
}) {
  const { people, counts, selected, onToggle, onClose, getName, getAvatar, currentUserId } = props;
  const [query, setQuery] = useState("");
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) onClose();
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    // Deferred so the click that opened the menu does not close it
    const t = setTimeout(() => document.addEventListener("mousedown", onDown));
    document.addEventListener("keydown", onKey);
    return () => {
      clearTimeout(t);
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [onClose]);

  const q = query.trim().toLowerCase();
  const rows = [NONE, ...people].filter(
    (id) => !q || (id === NONE ? "unassigned" : getName(id).toLowerCase()).includes(q)
  );

  return (
    <div
      ref={ref}
      className="shadow-lg absolute top-full left-0 z-30 mt-2 w-72 overflow-hidden rounded-lg border border-subtle bg-surface-1"
    >
      <div className="border-b border-subtle p-2">
        <input
          // oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (modal/inline editor)
          autoFocus
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search people"
          aria-label="Search people"
          className="w-full rounded-md border border-subtle bg-surface-1 px-2 py-1 text-13 outline-none focus:border-accent-strong"
        />
      </div>
      <ul className="max-h-80 overflow-y-auto py-1" aria-label="People">
        {rows.map((id) => {
          const name = id === NONE ? "Unassigned" : getName(id);
          const count = id === NONE ? undefined : counts?.[id];
          return (
            <li key={id}>
              <button
                type="button"
                aria-pressed={selected.has(id)}
                onClick={() => onToggle(id)}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-13 hover:bg-layer-1"
              >
                <input type="checkbox" readOnly checked={selected.has(id)} tabIndex={-1} className="size-3.5" />
                {id === NONE ? (
                  <span className="flex size-5 items-center justify-center rounded-full border border-dashed border-strong text-tertiary">
                    <MembersOutline className="size-3" />
                  </span>
                ) : (
                  <Avatar
                    size="xs"
                    src={getFileURL(getAvatar(id) ?? "")}
                    alt={name}
                    fallback={name.slice(0, 1).toUpperCase()}
                  />
                )}
                <span className="min-w-0 flex-1 truncate text-primary">
                  {name}
                  {id === currentUserId && <span className="text-tertiary"> (you)</span>}
                </span>
                {count && count.open > 0 && <span className="text-11 text-tertiary">{count.open} open</span>}
              </button>
            </li>
          );
        })}
        {rows.length === 0 && <li className="px-3 py-2 text-12 text-tertiary">No one matches</li>}
      </ul>
    </div>
  );
}
