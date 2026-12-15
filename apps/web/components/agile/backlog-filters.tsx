/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { SearchOutline } from "@makeplane/propel/icons";
import { cn } from "@plane/utils";
import { useLabel } from "@/hooks/store/use-label";
import { SavedFiltersMenu } from "@/components/work-item-filters/jira-filter-bar";
import { useWorkitemsConfig } from "@/components/workitems-admin/shared";
import type { TBulkIssueFields } from "@/services/workitems-admin.service";
import type { TBacklogItem } from "@/services/agile.service";

export type TBacklogFilters = {
  search: string;
  type: string;
  version: string;
  component: string;
  label: string;
  saved: string;
};

export const emptyBacklogFilters = (): TBacklogFilters => ({
  search: "",
  type: "",
  version: "",
  component: "",
  label: "",
  saved: "",
});

export const isBacklogFiltering = (f: TBacklogFilters) =>
  !!(f.search.trim() || f.type || f.version || f.component || f.label || f.saved);

/** Search / type / version / component, applied to the items a backlog section shows. */
export function filterBacklogItems<T extends TBacklogItem>(
  rows: T[],
  f: TBacklogFilters,
  links?: TBulkIssueFields
): T[] {
  if (!isBacklogFiltering(f)) return rows;
  const q = f.search.trim().toLowerCase();
  return rows.filter((r) => {
    if (f.type && r.type_id !== f.type) return false;
    if (f.version && !links?.versions[r.id]?.fix.includes(f.version)) return false;
    if (f.component && !links?.components[r.id]?.includes(f.component)) return false;
    if (f.label && !links?.labels?.[r.id]?.includes(f.label)) return false;
    if (f.saved && !links?.saved_filter_items?.includes(r.id)) return false;
    if (q && !r.name.toLowerCase().includes(q) && !`${r.project_identifier}-${r.sequence_id}`.toLowerCase().includes(q))
      return false;
    return true;
  });
}

const selectClass =
  "h-7 max-w-40 rounded-md border border-subtle bg-surface-1 px-2 text-12 font-medium text-secondary outline-none hover:bg-layer-1 focus:border-accent-strong";

export function BacklogFilterBar(props: {
  workspaceSlug: string;
  projectId: string;
  filters: TBacklogFilters;
  onChange: (next: TBacklogFilters) => void;
}) {
  const { workspaceSlug, projectId, filters, onChange } = props;
  const { data: config } = useWorkitemsConfig(workspaceSlug, projectId);
  const set = (patch: Partial<TBacklogFilters>) => onChange({ ...filters, ...patch });
  const types = config?.types ?? [];
  const versions = (config?.versions ?? []).filter((v) => v.status !== "archived");
  const components = config?.components ?? [];
  const { getProjectLabels } = useLabel();
  const labels = getProjectLabels(projectId) ?? [];

  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="relative">
        <SearchOutline className="pointer-events-none absolute top-1/2 left-2 size-3.5 -translate-y-1/2 text-tertiary" />
        <input
          type="search"
          value={filters.search}
          onChange={(e) => set({ search: e.target.value })}
          placeholder="Search key or title"
          aria-label="Search the backlog"
          className="h-7 w-48 rounded-md border border-subtle bg-surface-1 pr-2 pl-7 text-12 text-primary outline-none placeholder:text-placeholder focus:border-accent-strong"
        />
      </div>
      {types.length > 0 && (
        <select
          aria-label="Type"
          className={selectClass}
          value={filters.type}
          onChange={(e) => set({ type: e.target.value })}
        >
          <option value="">All types</option>
          {types.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </select>
      )}
      {versions.length > 0 && (
        <select
          aria-label="Version"
          className={selectClass}
          value={filters.version}
          onChange={(e) => set({ version: e.target.value })}
        >
          <option value="">All versions</option>
          {versions.map((v) => (
            <option key={v.id} value={v.id}>
              {v.name}
            </option>
          ))}
        </select>
      )}
      {components.length > 0 && (
        <select
          aria-label="Component"
          className={selectClass}
          value={filters.component}
          onChange={(e) => set({ component: e.target.value })}
        >
          <option value="">All components</option>
          {components.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      )}
      {labels.length > 0 && (
        <select
          aria-label="Label"
          className={selectClass}
          value={filters.label}
          onChange={(e) => set({ label: e.target.value })}
        >
          <option value="">All labels</option>
          {labels.map((l) => (
            <option key={l.id} value={l.id}>
              {l.name}
            </option>
          ))}
        </select>
      )}
      <SavedFiltersMenu
        workspaceSlug={workspaceSlug}
        projectId={projectId}
        activeId={filters.saved}
        onPick={(id) => set({ saved: id })}
      />
      {isBacklogFiltering(filters) && (
        <button
          type="button"
          className={cn("text-12 font-medium text-accent-primary hover:underline")}
          onClick={() => onChange(emptyBacklogFilters())}
        >
          Clear filters
        </button>
      )}
    </div>
  );
}
