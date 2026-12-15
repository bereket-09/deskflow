/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { DeleteOutline, EditOutline, StarFilled, StarOutline } from "@makeplane/propel/icons";
import { cn } from "@plane/utils";
import type { TSavedFilter } from "@/services/jql.service";
import type { PresetFilter } from "./jql-utils";
import { PRESET_FILTERS } from "./jql-utils";

type FilterSidebarProps = {
  savedFilters: TSavedFilter[];
  activeId: string | null;
  onSelectPreset: (preset: PresetFilter) => void;
  onSelectFilter: (filter: TSavedFilter) => void;
  onToggleStar: (filter: TSavedFilter) => void;
  onEditFilter: (filter: TSavedFilter) => void;
  onDeleteFilter: (filter: TSavedFilter) => void;
};

export function FilterSidebar({
  savedFilters,
  activeId,
  onSelectPreset,
  onSelectFilter,
  onToggleStar,
  onEditFilter,
  onDeleteFilter,
}: FilterSidebarProps) {
  const starred = savedFilters.filter((f) => f.is_favourite);
  const mine = savedFilters.filter((f) => f.is_owner);
  const shared = savedFilters.filter((f) => !f.is_owner);

  return (
    <aside className="flex w-60 shrink-0 flex-col gap-4 overflow-y-auto border-r border-subtle bg-surface-1 p-3">
      <Section title="Presets">
        {PRESET_FILTERS.map((preset) => (
          <button
            key={preset.id}
            type="button"
            onClick={() => onSelectPreset(preset)}
            title={preset.description}
            className={cn(
              "flex w-full items-center rounded-md px-2.5 py-1.5 text-left text-12 transition-colors",
              activeId === preset.id
                ? "bg-accent-subtle font-medium text-accent-primary"
                : "text-secondary hover:bg-layer-1 hover:text-primary"
            )}
          >
            <span className="truncate">{preset.name}</span>
          </button>
        ))}
      </Section>

      {starred.length > 0 && (
        <Section title="Starred">
          {starred.map((f) => (
            <FilterRow
              key={`star-${f.id}`}
              filter={f}
              active={activeId === f.id}
              onSelect={() => onSelectFilter(f)}
              onToggleStar={() => onToggleStar(f)}
              onEdit={() => onEditFilter(f)}
              onDelete={() => onDeleteFilter(f)}
            />
          ))}
        </Section>
      )}

      <Section title="My filters" emptyText="No saved filters yet">
        {mine.map((f) => (
          <FilterRow
            key={f.id}
            filter={f}
            active={activeId === f.id}
            onSelect={() => onSelectFilter(f)}
            onToggleStar={() => onToggleStar(f)}
            onEdit={() => onEditFilter(f)}
            onDelete={() => onDeleteFilter(f)}
          />
        ))}
      </Section>

      {shared.length > 0 && (
        <Section title="Shared with me">
          {shared.map((f) => (
            <FilterRow
              key={f.id}
              filter={f}
              active={activeId === f.id}
              onSelect={() => onSelectFilter(f)}
              onToggleStar={() => onToggleStar(f)}
              onEdit={() => onEditFilter(f)}
              onDelete={() => onDeleteFilter(f)}
            />
          ))}
        </Section>
      )}
    </aside>
  );
}

function Section({ title, emptyText, children }: { title: string; emptyText?: string; children: React.ReactNode }) {
  const hasChildren = Array.isArray(children) ? children.length > 0 : Boolean(children);
  return (
    <div className="flex flex-col gap-1">
      <div className="px-2 text-11 font-semibold tracking-wide text-tertiary uppercase">{title}</div>
      {hasChildren ? (
        <div className="flex flex-col gap-0.5">{children}</div>
      ) : (
        emptyText && <p className="px-2 py-1 text-11 text-tertiary">{emptyText}</p>
      )}
    </div>
  );
}

function FilterRow({
  filter,
  active,
  onSelect,
  onToggleStar,
  onEdit,
  onDelete,
}: {
  filter: TSavedFilter;
  active: boolean;
  onSelect: () => void;
  onToggleStar: () => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  return (
    <div
      className={cn(
        "group flex items-center gap-1 rounded-md px-2 py-1.5 text-12 transition-colors",
        active ? "bg-accent-subtle text-accent-primary" : "text-secondary hover:bg-layer-1 hover:text-primary"
      )}
    >
      <button
        type="button"
        onClick={onSelect}
        title={filter.description || filter.jql}
        className={cn("min-w-0 flex-1 truncate text-left", active && "font-medium")}
      >
        {filter.name}
      </button>
      {filter.is_owner && (
        <div className="hidden items-center gap-0.5 group-hover:flex">
          <button
            type="button"
            onClick={onEdit}
            title="Edit filter"
            aria-label={`Edit ${filter.name}`}
            className="rounded p-0.5 text-tertiary hover:bg-layer-2 hover:text-primary"
          >
            <EditOutline className="size-3" />
          </button>
          <button
            type="button"
            onClick={onDelete}
            title="Delete filter"
            aria-label={`Delete ${filter.name}`}
            className="rounded p-0.5 text-tertiary hover:bg-layer-2 hover:text-danger-primary"
          >
            <DeleteOutline className="size-3" />
          </button>
        </div>
      )}
      <button
        type="button"
        onClick={onToggleStar}
        title={filter.is_favourite ? "Unstar filter" : "Star filter"}
        aria-label={filter.is_favourite ? `Unstar ${filter.name}` : `Star ${filter.name}`}
        className={cn(
          "shrink-0 rounded p-0.5 transition-opacity",
          filter.is_favourite
            ? "text-amber-500 opacity-100"
            : "hover:text-amber-500 text-tertiary opacity-0 group-hover:opacity-100"
        )}
      >
        {filter.is_favourite ? <StarFilled className="size-3.5" /> : <StarOutline className="size-3.5" />}
      </button>
    </div>
  );
}
