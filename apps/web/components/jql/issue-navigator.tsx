/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { observer } from "mobx-react";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import useSWR from "swr";
import { Avatar } from "@makeplane/propel/components/avatar";
import {
  ChevronDownOutline,
  ChevronLeftOutline,
  ChevronRightOutline,
  ChevronUpOutline,
  DownloadOutline,
  FilterOutline,
  PlusSquareOutline,
} from "@makeplane/propel/icons";
import { PriorityIcon } from "@plane/blocks/icons";
import { setToast } from "@plane/blocks/toast";
import { cn, getFileURL } from "@plane/utils";
import { useWorkTypes } from "@/components/work-types/use-work-types";
import { WorkTypeIconById } from "@/components/work-types/work-type-icon-by-id";
import { useMember } from "@/hooks/store/use-member";
import { useProject } from "@/hooks/store/use-project";
import { useAppRouter } from "@/hooks/use-app-router";
import type { TJqlError, TJqlSearchIssue, TJqlSearchResponse, TSavedFilter } from "@/services/jql.service";
import { jqlService } from "@/services/jql.service";
import { FilterSidebar } from "./filter-sidebar";
import { JqlEditor } from "./jql-editor";
import type { BasicFiltersState, PresetFilter } from "./jql-utils";
import {
  buildJqlFromBasic,
  DEFAULT_JQL,
  EMPTY_BASIC,
  normalizeJqlFilterPart,
  parseOrderBy,
  PRESET_FILTERS,
  rewriteOrderBy,
  tryParseBasicFromJql,
} from "./jql-utils";
import { SaveFilterModal } from "./save-filter-modal";

const PAGE_SIZE = 50;

const PRIORITY_LABEL: Record<string, string> = {
  urgent: "P1 Critical",
  high: "P2 High",
  medium: "P3 Medium",
  low: "P4 Low",
  none: "None",
};

function formatRelativeTime(iso: string): string {
  const diffSec = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
  if (diffSec < 60) return "just now";
  const mins = Math.floor(diffSec / 60);
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  if (days < 30) return `${days}d ago`;
  return new Date(iso).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

export const IssueNavigator = observer(function IssueNavigator() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const searchParams = useSearchParams();
  const router = useAppRouter();

  const {
    getUserDetails,
    workspace: { getWorkspaceMemberIds, fetchWorkspaceMembers },
  } = useMember();
  const { joinedProjectIds, getProjectById } = useProject();
  const workTypes = useWorkTypes(slug);

  const initialJql = searchParams.get("jql") ?? DEFAULT_JQL;
  const initialFilterId = searchParams.get("filter") ?? PRESET_FILTERS[0].id;

  const [mode, setMode] = useState<"jql" | "basic">("jql");
  const [draftJql, setDraftJql] = useState(initialJql);
  const [executedJql, setExecutedJql] = useState(initialJql);
  const [basic, setBasic] = useState<BasicFiltersState>(() => tryParseBasicFromJql(initialJql) ?? EMPTY_BASIC);
  const [startAt, setStartAt] = useState(0);
  const [activeId, setActiveId] = useState<string | null>(initialFilterId);
  const [sidebarOpen, setSidebarOpen] = useState(true);

  const [results, setResults] = useState<TJqlSearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [jqlError, setJqlError] = useState<TJqlError | null>(null);

  const [saveModalOpen, setSaveModalOpen] = useState(false);
  const [editingFilter, setEditingFilter] = useState<TSavedFilter | null>(null);

  // Ensure workspace members are loaded for assignee avatars & dropdown
  const memberIds = getWorkspaceMemberIds(slug);
  useEffect(() => {
    if (slug && memberIds.length === 0) {
      void fetchWorkspaceMembers(slug);
    }
  }, [slug, memberIds.length, fetchWorkspaceMembers]);

  const projects = useMemo(
    () =>
      joinedProjectIds
        .map((id) => getProjectById(id))
        .filter((p): p is NonNullable<typeof p> => Boolean(p))
        .map((p) => ({ id: p.id, identifier: p.identifier, name: p.name })),
    [joinedProjectIds, getProjectById]
  );

  const { data: fieldsData } = useSWR(slug ? ["jql-fields", slug] : null, () => jqlService.fields(slug), {
    revalidateOnFocus: false,
  });

  const { data: statusSuggestions } = useSWR(
    slug && mode === "basic" ? ["jql-basic-status", slug] : null,
    () => jqlService.autocomplete(slug, "status", ""),
    { revalidateOnFocus: false }
  );

  const { data: filtersData, mutate: mutateFilters } = useSWR(
    slug ? ["jql-filters", slug] : null,
    () => jqlService.listFilters(slug),
    { revalidateOnFocus: false }
  );

  const savedFilters = filtersData?.results ?? [];
  const activeSavedFilter = savedFilters.find((f) => f.id === activeId) ?? null;

  const runSearch = useCallback(
    async (queryText: string, offset: number = 0) => {
      if (!slug) return;
      setLoading(true);
      setJqlError(null);
      try {
        const res = await jqlService.search(slug, {
          jql: queryText,
          start_at: offset,
          max_results: PAGE_SIZE,
        });
        setResults(res);
        setExecutedJql(queryText);
        setStartAt(offset);
      } catch (err: unknown) {
        if (err && typeof err === "object" && "detail" in err) {
          const e = err as TJqlError;
          setJqlError({ detail: String(e.detail), position: e.position });
        } else {
          setJqlError({ detail: "Failed to run JQL search." });
        }
      } finally {
        setLoading(false);
      }
    },
    [slug]
  );

  // Initial load + URL query param sync
  useEffect(() => {
    void runSearch(initialJql, 0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [slug]);

  const syncUrl = useCallback((jql: string, filterId: string | null) => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams();
    if (jql) params.set("jql", jql);
    if (filterId && !filterId.startsWith("preset-")) params.set("filter", filterId);
    const nextUrl = `${window.location.pathname}?${params.toString()}`;
    window.history.replaceState(null, "", nextUrl);
  }, []);

  const executeQuery = useCallback(
    (nextJql: string, nextFilterId: string | null = activeId, offset: number = 0) => {
      setDraftJql(nextJql);
      setActiveId(nextFilterId);
      const parsedBasic = tryParseBasicFromJql(nextJql);
      if (parsedBasic) setBasic(parsedBasic);
      syncUrl(nextJql, nextFilterId);
      void runSearch(nextJql, offset);
    },
    [activeId, runSearch, syncUrl]
  );

  const handleModeSwitch = (targetMode: "basic" | "jql") => {
    if (targetMode === mode) return;
    if (targetMode === "basic") {
      const parsed = tryParseBasicFromJql(draftJql);
      setBasic(parsed ?? EMPTY_BASIC);
    }
    setMode(targetMode);
  };

  const handleBasicChange = (patch: Partial<BasicFiltersState>) => {
    const nextBasic = { ...basic, ...patch };
    setBasic(nextBasic);
    const sort = parseOrderBy(draftJql);
    const nextJql = buildJqlFromBasic(nextBasic, sort);
    executeQuery(nextJql, null, 0);
  };

  const handleSort = (field: string) => {
    const current = parseOrderBy(executedJql);
    const sameField = current && current.field.toLowerCase() === field.toLowerCase();
    const nextDir: "ASC" | "DESC" =
      sameField && current.direction === "ASC"
        ? "DESC"
        : sameField && current.direction === "DESC"
          ? "ASC"
          : field === "updated" || field === "created" || field === "priority"
            ? "DESC"
            : "ASC";
    const nextJql = rewriteOrderBy(draftJql, field, nextDir);
    executeQuery(nextJql, activeId, 0);
  };

  const handleSelectPreset = (preset: PresetFilter) => {
    executeQuery(preset.jql, preset.id, 0);
  };

  const handleSelectSavedFilter = (filter: TSavedFilter) => {
    executeQuery(filter.jql, filter.id, 0);
  };

  const handleToggleStar = async (filter: TSavedFilter) => {
    if (!filtersData) return;
    // oxlint-disable-next-line oxc/no-map-spread -- copies only the toggled filter; the rest are returned as-is
    const optimistic = filtersData.results.map((f) =>
      f.id === filter.id ? { ...f, is_favourite: !f.is_favourite } : f
    );
    void mutateFilters({ results: optimistic }, { revalidate: false });
    try {
      await jqlService.toggleFavourite(slug, filter.id, !filter.is_favourite);
    } catch {
      void mutateFilters();
      setToast({ type: "error", title: "Could not update favourite" });
    }
  };

  const handleDeleteFilter = async (filter: TSavedFilter) => {
    try {
      await jqlService.deleteFilter(slug, filter.id);
      setToast({
        type: "success",
        title: "Filter deleted",
        message: filter.name,
      });
      if (activeId === filter.id) setActiveId(null);
      void mutateFilters();
    } catch {
      setToast({ type: "error", title: "Could not delete filter" });
    }
  };

  const handleQuickSaveExisting = async () => {
    if (!activeSavedFilter || !activeSavedFilter.is_owner) return;
    try {
      const updated = await jqlService.updateFilter(slug, activeSavedFilter.id, {
        jql: draftJql,
      });
      setToast({
        type: "success",
        title: "Filter updated",
        message: updated.name,
      });
      void mutateFilters();
    } catch (err: unknown) {
      const msg =
        err && typeof err === "object" && "detail" in err
          ? String((err as { detail: unknown }).detail)
          : "Could not update filter.";
      setToast({ type: "error", title: "Update failed", message: msg });
    }
  };

  const currentSort = parseOrderBy(executedJql);
  const total = results?.total ?? 0;
  const issues = results?.issues ?? [];
  const startLabel = total === 0 ? 0 : startAt + 1;
  const endLabel = Math.min(startAt + issues.length, total);
  const hasPrev = startAt > 0;
  const hasNext = startAt + PAGE_SIZE < total;

  const basicTypes = useMemo(() => {
    const names = Array.from(workTypes.values()).map((t) => t.name);
    // oxlint-disable-next-line unicorn/no-array-sort -- sorts a local Array.from copy (tsconfig lib predates ES2023 Array#toSorted)
    return Array.from(new Set(names)).sort();
  }, [workTypes]);

  const members = useMemo(
    () => memberIds.map((id) => getUserDetails(id)).filter((u): u is NonNullable<typeof u> => Boolean(u)),
    [memberIds, getUserDetails]
  );

  // a preset only names the page while the query still is the preset's (sorting does not count); once the user
  // writes their own JQL the page is a plain search again
  const activePreset = PRESET_FILTERS.find(
    (p) => p.id === activeId && normalizeJqlFilterPart(p.jql) === normalizeJqlFilterPart(executedJql)
  );
  const heading = activeSavedFilter?.name ?? activePreset?.name ?? "Issue Search";
  const filterModified = activeSavedFilter && activeSavedFilter.jql !== draftJql;

  return (
    <div className="flex h-full min-h-0 overflow-hidden bg-surface-1">
      {sidebarOpen && (
        <FilterSidebar
          savedFilters={savedFilters}
          activeId={activeId}
          onSelectPreset={handleSelectPreset}
          onSelectFilter={handleSelectSavedFilter}
          onToggleStar={handleToggleStar}
          onEditFilter={(f) => {
            setEditingFilter(f);
            setSaveModalOpen(true);
          }}
          onDeleteFilter={handleDeleteFilter}
        />
      )}

      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* Top bar */}
        <div className="flex flex-col gap-3 border-b border-subtle px-page-x py-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setSidebarOpen((o) => !o)}
                className={cn(
                  "inline-flex h-7 items-center gap-1.5 rounded-md border border-subtle px-2.5 text-12 font-medium transition-colors",
                  sidebarOpen ? "bg-layer-1 text-primary" : "text-secondary hover:bg-layer-1"
                )}
                title="Toggle saved filters sidebar"
              >
                <FilterOutline className="size-3.5" />
                Filters
              </button>
              <h1 className="text-15 font-semibold text-primary">{heading}</h1>
              {filterModified && (
                <span className="rounded bg-warning-subtle px-1.5 py-0.5 text-10 font-medium text-warning-primary">
                  Modified
                </span>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {/* Basic / JQL mode toggle */}
              <div className="inline-flex rounded-md border border-subtle bg-layer-1 p-0.5 text-12">
                <button
                  type="button"
                  onClick={() => handleModeSwitch("basic")}
                  className={cn(
                    "rounded px-2.5 py-1 font-medium transition-colors",
                    mode === "basic" ? "shadow-xs bg-surface-1 text-primary" : "text-tertiary hover:text-primary"
                  )}
                >
                  Basic
                </button>
                <button
                  type="button"
                  onClick={() => handleModeSwitch("jql")}
                  className={cn(
                    "rounded px-2.5 py-1 font-medium transition-colors",
                    mode === "jql" ? "shadow-xs bg-surface-1 text-primary" : "text-tertiary hover:text-primary"
                  )}
                >
                  JQL
                </button>
              </div>

              {filterModified && activeSavedFilter?.is_owner && (
                <button
                  type="button"
                  onClick={handleQuickSaveExisting}
                  className="inline-flex h-7 items-center rounded-md border border-accent-strong bg-accent-subtle px-2.5 text-12 font-medium text-accent-primary hover:opacity-90"
                >
                  Save
                </button>
              )}

              <button
                type="button"
                onClick={() => {
                  setEditingFilter(null);
                  setSaveModalOpen(true);
                }}
                className="inline-flex h-7 items-center gap-1.5 rounded-md border border-subtle px-2.5 text-12 font-medium text-secondary hover:bg-layer-1 hover:text-primary"
              >
                <PlusSquareOutline className="size-3.5" />
                Save as
              </button>

              <a
                href={jqlService.exportCsvUrl(slug, executedJql)}
                className="inline-flex h-7 items-center gap-1.5 rounded-md border border-subtle px-2.5 text-12 font-medium text-secondary hover:bg-layer-1 hover:text-primary"
              >
                <DownloadOutline className="size-3.5" />
                Export CSV
              </a>
            </div>
          </div>

          {mode === "jql" ? (
            <JqlEditor
              workspaceSlug={slug}
              value={draftJql}
              onChange={(val) => {
                setDraftJql(val);
                if (jqlError) setJqlError(null);
              }}
              onSubmit={(q) => executeQuery(q ?? draftJql, activeId, 0)}
              fields={fieldsData?.fields ?? []}
              error={jqlError}
              isLoading={loading}
            />
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label="Project filter"
                value={basic.project}
                onChange={(e) => handleBasicChange({ project: e.target.value })}
                className="h-8 rounded-md border border-subtle bg-surface-1 px-2.5 text-12 text-primary outline-none focus:border-accent-strong"
              >
                <option value="">All projects</option>
                {projects.map((p) => (
                  <option key={p.id} value={p.identifier}>
                    {p.identifier} · {p.name}
                  </option>
                ))}
              </select>

              <select
                aria-label="Type filter"
                value={basic.type}
                onChange={(e) => handleBasicChange({ type: e.target.value })}
                className="h-8 rounded-md border border-subtle bg-surface-1 px-2.5 text-12 text-primary outline-none focus:border-accent-strong"
              >
                <option value="">All types</option>
                {basicTypes.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>

              <select
                aria-label="Status filter"
                value={basic.status}
                onChange={(e) => handleBasicChange({ status: e.target.value })}
                className="h-8 rounded-md border border-subtle bg-surface-1 px-2.5 text-12 text-primary outline-none focus:border-accent-strong"
              >
                <option value="">All statuses</option>
                {(statusSuggestions?.results ?? []).map((s) => (
                  <option key={s.value} value={s.value}>
                    {s.label}
                  </option>
                ))}
              </select>

              <select
                aria-label="Assignee filter"
                value={basic.assignee}
                onChange={(e) => handleBasicChange({ assignee: e.target.value })}
                className="h-8 rounded-md border border-subtle bg-surface-1 px-2.5 text-12 text-primary outline-none focus:border-accent-strong"
              >
                <option value="">Anyone</option>
                <option value="currentUser()">Current user</option>
                <option value="EMPTY">Unassigned</option>
                {members.map((m) => (
                  <option key={m.id} value={m.display_name || m.email || m.id}>
                    {m.display_name || m.email}
                  </option>
                ))}
              </select>

              <input
                type="search"
                aria-label="Text search"
                value={basic.text}
                onChange={(e) => handleBasicChange({ text: e.target.value })}
                placeholder="Contains text…"
                className="h-8 min-w-52 flex-1 rounded-md border border-subtle bg-surface-1 px-2.5 text-12 text-primary outline-none placeholder:text-placeholder focus:border-accent-strong"
              />

              {(basic.project || basic.type || basic.status || basic.assignee || basic.text) && (
                <button
                  type="button"
                  onClick={() => {
                    setBasic({ ...EMPTY_BASIC });
                    executeQuery("ORDER BY updated DESC", null, 0);
                  }}
                  className="h-8 rounded-md px-2.5 text-12 text-tertiary hover:bg-layer-1 hover:text-primary"
                >
                  Clear
                </button>
              )}
            </div>
          )}
        </div>

        {/* Results table */}
        <div className="flex-1 overflow-auto">
          <table className="w-full min-w-[780px] border-collapse text-left text-13">
            <thead className="sticky top-0 z-10 border-b border-subtle bg-layer-1 text-11 font-semibold tracking-wide text-tertiary uppercase">
              <tr>
                <th className="w-10 px-3 py-2.5">Type</th>
                <SortableTh label="Key" field="key" currentSort={currentSort} onSort={handleSort} className="w-28" />
                <SortableTh label="Summary" field="summary" currentSort={currentSort} onSort={handleSort} />
                <SortableTh
                  label="Status"
                  field="status"
                  currentSort={currentSort}
                  onSort={handleSort}
                  className="w-36"
                />
                <SortableTh
                  label="Assignee"
                  field="assignee"
                  currentSort={currentSort}
                  onSort={handleSort}
                  className="w-44"
                />
                <SortableTh
                  label="Priority"
                  field="priority"
                  currentSort={currentSort}
                  onSort={handleSort}
                  className="w-28"
                />
                <SortableTh
                  label="Updated"
                  field="updated"
                  currentSort={currentSort}
                  onSort={handleSort}
                  className="w-32 text-right"
                />
              </tr>
            </thead>
            <tbody className="divide-y divide-subtle">
              {loading && !results ? (
                <tr>
                  <td colSpan={7} className="px-4 py-12 text-center text-13 text-tertiary">
                    Searching work items…
                  </td>
                </tr>
              ) : issues.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-14 text-center">
                    <p className="text-14 font-medium text-primary">No work items match your query</p>
                    <p className="mt-1 text-12 text-tertiary">
                      Try adjusting your JQL filters or picking a preset on the left.
                    </p>
                  </td>
                </tr>
              ) : (
                issues.map((issue) => (
                  <IssueRow
                    key={issue.id}
                    issue={issue}
                    slug={slug}
                    getUserDetails={getUserDetails}
                    onOpen={() => router.push(`/${slug}/browse/${issue.key}/`)}
                  />
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination footer */}
        <div className="flex items-center justify-between border-t border-subtle px-page-x py-2 text-12 text-tertiary">
          <span>{total === 0 ? "0 results" : `Showing ${startLabel}–${endLabel} of ${total}`}</span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={!hasPrev || loading}
              onClick={() => void runSearch(executedJql, Math.max(0, startAt - PAGE_SIZE))}
              className="inline-flex h-7 items-center gap-1 rounded border border-subtle px-2 text-12 text-secondary hover:bg-layer-1 disabled:opacity-40"
            >
              <ChevronLeftOutline className="size-3.5" />
              Prev
            </button>
            <button
              type="button"
              disabled={!hasNext || loading}
              onClick={() => void runSearch(executedJql, startAt + PAGE_SIZE)}
              className="inline-flex h-7 items-center gap-1 rounded border border-subtle px-2 text-12 text-secondary hover:bg-layer-1 disabled:opacity-40"
            >
              Next
              <ChevronRightOutline className="size-3.5" />
            </button>
          </div>
        </div>
      </div>

      <SaveFilterModal
        open={saveModalOpen}
        workspaceSlug={slug}
        jql={draftJql}
        projects={projects}
        editingFilter={editingFilter}
        onClose={() => setSaveModalOpen(false)}
        onSaved={(saved) => {
          setActiveId(saved.id);
          void mutateFilters();
        }}
      />
    </div>
  );
});

function SortableTh({
  label,
  field,
  currentSort,
  onSort,
  className,
}: {
  label: string;
  field: string;
  currentSort: { field: string; direction: "ASC" | "DESC" } | null;
  onSort: (field: string) => void;
  className?: string;
}) {
  const active = currentSort && currentSort.field.toLowerCase() === field.toLowerCase();
  return (
    <th className={cn("px-3 py-2.5", className)}>
      <button
        type="button"
        onClick={() => onSort(field)}
        className="inline-flex items-center gap-1 font-semibold uppercase hover:text-primary"
      >
        <span>{label}</span>
        {active &&
          (currentSort.direction === "ASC" ? (
            <ChevronUpOutline className="size-3 text-accent-primary" />
          ) : (
            <ChevronDownOutline className="size-3 text-accent-primary" />
          ))}
      </button>
    </th>
  );
}

function IssueRow({
  issue,
  slug,
  getUserDetails,
  onOpen,
}: {
  issue: TJqlSearchIssue;
  slug: string;
  getUserDetails: ReturnType<typeof useMember>["getUserDetails"];
  onOpen: () => void;
}) {
  const assignees = issue.assignee_ids
    .map((id) => getUserDetails(id))
    .filter((u): u is NonNullable<typeof u> => Boolean(u));

  return (
    <tr onClick={onOpen} className="cursor-pointer transition-colors hover:bg-layer-1">
      <td className="px-3 py-2.5">
        <div className="flex items-center justify-center">
          <WorkTypeIconById typeId={issue.type_id} size={16} />
        </div>
      </td>
      <td className="font-mono px-3 py-2.5 text-12 font-medium whitespace-nowrap text-secondary">
        <Link
          href={`/${slug}/browse/${issue.key}/`}
          onClick={(e) => e.stopPropagation()}
          className="hover:text-accent-primary hover:underline"
        >
          {issue.key}
        </Link>
      </td>
      <td className="max-w-md px-3 py-2.5">
        <Link
          href={`/${slug}/browse/${issue.key}/`}
          onClick={(e) => e.stopPropagation()}
          className="block truncate font-medium text-primary hover:text-accent-primary"
          title={issue.name}
        >
          {issue.name}
        </Link>
      </td>
      <td className="px-3 py-2.5 whitespace-nowrap">
        {issue.state ? (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-subtle bg-layer-1 px-2 py-0.5 text-11 font-medium text-primary">
            <span
              className="size-2 shrink-0 rounded-full"
              style={{ backgroundColor: issue.state.color || "#60646C" }}
            />
            {issue.state.name}
          </span>
        ) : (
          <span className="text-12 text-tertiary">—</span>
        )}
      </td>
      <td className="px-3 py-2.5">
        {assignees.length > 0 ? (
          <div className="flex items-center gap-1.5">
            <Avatar
              size="xs"
              src={getFileURL(assignees[0].avatar_url ?? "")}
              alt={assignees[0].display_name}
              fallback={(assignees[0].display_name || "?").slice(0, 1).toUpperCase()}
            />
            <span className="truncate text-12 text-primary">
              {assignees[0].display_name || assignees[0].email}
              {assignees.length > 1 ? ` +${assignees.length - 1}` : ""}
            </span>
          </div>
        ) : (
          <span className="text-12 text-tertiary">Unassigned</span>
        )}
      </td>
      <td className="px-3 py-2.5 whitespace-nowrap">
        <span className="inline-flex items-center gap-1.5 text-12 text-secondary">
          <PriorityIcon priority={issue.priority} className="size-3.5" />
          <span>{PRIORITY_LABEL[issue.priority] ?? issue.priority}</span>
        </span>
      </td>
      <td
        className="px-3 py-2.5 text-right text-12 whitespace-nowrap text-tertiary tabular-nums"
        title={new Date(issue.updated_at).toLocaleString()}
      >
        {formatRelativeTime(issue.updated_at)}
      </td>
    </tr>
  );
}
