/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
import { monitorForElements } from "@atlaskit/pragmatic-drag-and-drop/element/adapter";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { setToast } from "@plane/blocks/toast";
import { EIssuesStoreType } from "@plane/types";
import { IssuePeekOverview } from "@/components/issues/peek-overview";
import { useWorkTypes } from "@/components/work-types/use-work-types";
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { useLabel } from "@/hooks/store/use-label";
import { useProject } from "@/hooks/store/use-project";
import { useUser, useUserPermissions } from "@/hooks/store/user";
import { useWorkitemsConfig } from "@/components/workitems-admin/shared";
import { workitemsAdminService } from "@/services/workitems-admin.service";
import type { TSprint } from "@/services/agile.service";
import { agileService } from "@/services/agile.service";
import type { TCardField, TSwimlane } from "@/services/board.service";
import { CompleteSprintDialog } from "../sprint-dialogs";
import { BoardGrid } from "./board-grid";
import { BoardSettings } from "./board-settings";
import { BoardFilters, BoardHeading } from "./board-toolbar";
import type { TFilters } from "./utils";
import {
  ALL_ACTIVE,
  CARD_DRAG,
  applyFilters,
  buildLanes,
  cellItems,
  columnByState,
  emptyFilters,
  isFiltering,
  targetState,
} from "./utils";
import { useBoard } from "./use-board";

type Props = { workspaceSlug: string; projectId: string };

const centered = "flex h-full items-center justify-center px-6 text-center text-body-sm-regular text-tertiary";

export const BoardRoot = observer(function BoardRoot({ workspaceSlug, projectId }: Props) {
  const [sprint, setSprint] = useState(ALL_ACTIVE);
  const { board, error, isLoading, transitions, move, refresh } = useBoard(workspaceSlug, projectId, sprint);
  const { allowPermissions } = useUserPermissions();
  const { currentProjectDetails } = useProject();
  const { data: currentUser } = useUser();
  const { peekIssue, setPeekIssue } = useIssueDetail();
  const workTypes = useWorkTypes(workspaceSlug);

  const [filters, setFilters] = useState<TFilters>(emptyFilters);
  // versions and components per item, only fetched once a version/component filter is used
  const { data: projectConfig } = useWorkitemsConfig(workspaceSlug, projectId);
  const { getProjectLabels } = useLabel();
  const projectLabels = getProjectLabels(projectId) ?? [];
  const { data: bulkFields } = useSWR(
    filters.version || filters.component || filters.label || filters.saved
      ? (["issue-fields-bulk", workspaceSlug, projectId, filters.saved] as const)
      : null,
    () => workitemsAdminService.getBulkFields(workspaceSlug, projectId, filters.saved || undefined),
    { revalidateOnFocus: false }
  );
  const [lane, setLane] = useState<TSwimlane | null>(null);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [dragId, setDragId] = useState<string | null>(null);
  const [completing, setCompleting] = useState<TSprint | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const searchRef = useRef<HTMLInputElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  const canEdit = allowPermissions(
    [EUserPermissions.ADMIN, EUserPermissions.MEMBER],
    EUserPermissionsLevel.PROJECT,
    workspaceSlug,
    projectId
  );
  const canAdmin = allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.PROJECT, workspaceSlug, projectId);

  // the clock behind "days remaining" and "recently updated" follows every refetch
  useEffect(() => {
    setNow(Date.now());
  }, [board]);

  const columns = useMemo(() => board?.columns ?? [], [board?.columns]);
  const colOf = useMemo(() => columnByState(columns), [columns]);
  const columnIds = useMemo(() => new Set(columns.map((c) => c.id)), [columns]);
  const swimlane = lane ?? board?.swimlane ?? "none";
  const fields = useMemo(() => new Set<TCardField>(board?.card_fields ?? []), [board?.card_fields]);
  const stateNames = useMemo(() => new Map((board?.states ?? []).map((s) => [s.id, s.name])), [board?.states]);

  // rows that sit in a column, before filters: these drive WIP limits
  const onBoard = useMemo(
    () => (board?.items ?? []).filter((i) => i.state.id && columnIds.has(colOf.get(i.state.id) ?? "")),
    [board?.items, colOf, columnIds]
  );
  const totals = useMemo(() => {
    const map = new Map<string, number>();
    for (const item of onBoard) {
      const id = colOf.get(item.state.id ?? "");
      if (id) map.set(id, (map.get(id) ?? 0) + 1);
    }
    return map;
  }, [colOf, onBoard]);
  const filtered = useMemo(
    () => applyFilters(onBoard, filters, currentUser?.id, now, bulkFields),
    [filters, currentUser?.id, now, onBoard, bulkFields]
  );
  const lanes = useMemo(() => buildLanes(filtered, swimlane, columnIds, colOf), [colOf, columnIds, filtered, swimlane]);

  const latest = useRef({ board, lanes, transitions, move, colOf });
  latest.current = { board, lanes, transitions, move, colOf };

  const dragged = useMemo(
    () => (dragId ? (board?.items.find((i) => i.id === dragId) ?? null) : null),
    [board?.items, dragId]
  );
  const canDrop = useCallback((itemId: string, columnId: string) => {
    const { board: b, transitions: t } = latest.current;
    const item = b?.items.find((i) => i.id === itemId);
    const column = b?.columns.find((c) => c.id === columnId);
    return !!item && !!column && targetState(column, item, t) !== null;
  }, []);
  const isDimmed = useCallback((columnId: string) => !!dragged && !canDrop(dragged.id, columnId), [canDrop, dragged]);

  useEffect(
    () =>
      monitorForElements({
        canMonitor: ({ source }) => source.data.type === CARD_DRAG,
        onDragStart: ({ source }) => setDragId(source.data.itemId as string),
        onDrop: ({ source, location }) => {
          setDragId(null);
          const target = location.current.dropTargets[0];
          if (!target) return;
          const { board: b, lanes: l, transitions: t, move: run, colOf: map } = latest.current;
          const item = b?.items.find((i) => i.id === source.data.itemId);
          const column = b?.columns.find((c) => c.id === target.data.columnId);
          if (!b || !item || !column) return;
          const stateId = targetState(column, item, t);
          if (!stateId) {
            setToast({
              type: "error",
              title: "That move isn't allowed",
              message: `The workflow doesn't let ${item.state.name ?? "this status"} go to ${column.name}.`,
            });
            return;
          }
          let anchor:
            | {
                id: string;
                sprintId: string;
                sortOrder: number;
                edge: "before" | "after";
              }
            | undefined;
          if (target.data.kind === "card") {
            const other = b.items.find((i) => i.id === target.data.itemId);
            const rect = target.element.getBoundingClientRect();
            if (other)
              anchor = {
                id: other.id,
                sprintId: other.sprint_id,
                sortOrder: other.sort_order,
                edge: location.current.input.clientY < rect.top + rect.height / 2 ? "before" : "after",
              };
          } else {
            const owner = l.find((x) => x.id === target.data.laneId);
            const rows = owner ? cellItems(owner, column.id, map).filter((r) => r.id !== item.id) : [];
            const last = rows[rows.length - 1];
            if (last)
              anchor = {
                id: last.id,
                sprintId: last.sprint_id,
                sortOrder: last.sort_order,
                edge: "after",
              };
          }
          const sameState = item.state.id === stateId;
          if (sameState) {
            if (!anchor) return;
            // dropping next to where it already sits changes nothing
            const rows = cellItems({ id: "", kind: "none", label: "", items: b.items }, column.id, map);
            const at = rows.findIndex((r) => r.id === item.id);
            const near = rows.findIndex((r) => r.id === anchor?.id);
            if (at >= 0 && near >= 0 && near === at + (anchor.edge === "before" ? 1 : -1)) return;
          }
          void run({ item, stateId, anchor });
        },
      }),
    []
  );

  // pull fresh data when the peek overview closes: the item may have been edited there
  const hadPeek = useRef(false);
  useEffect(() => {
    if (peekIssue) hadPeek.current = true;
    else if (hadPeek.current) {
      hadPeek.current = false;
      void refresh();
    }
  }, [peekIssue, refresh]);

  const open = useCallback(
    (id: string) => {
      setSelectedId(id);
      setPeekIssue({ workspaceSlug, projectId, issueId: id });
    },
    [projectId, setPeekIssue, workspaceSlug]
  );

  // reading order for the keyboard: lane, then column, then rank
  const grid = useMemo(
    () =>
      lanes
        .filter((x) => !collapsed.has(x.id))
        .map((x) => columns.map((c) => cellItems(x, c.id, colOf).map((i) => i.id))),
    [collapsed, colOf, columns, lanes]
  );
  const order = useMemo(() => grid.flat(2), [grid]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const el = event.target as HTMLElement | null;
      if (
        event.metaKey ||
        event.ctrlKey ||
        event.altKey ||
        el?.closest("input, textarea, select, [contenteditable='true'], [role='dialog']")
      )
        return;
      if (peekIssue) return;
      if (event.key === "/") {
        event.preventDefault();
        searchRef.current?.focus();
        return;
      }
      const at = selectedId ? order.indexOf(selectedId) : -1;
      let next: string | undefined;
      if (event.key === "j" || event.key === "ArrowDown") {
        if (event.key === "ArrowDown") {
          for (const rowsByColumn of grid)
            for (const rows of rowsByColumn) {
              const i = rows.indexOf(selectedId ?? "");
              if (i >= 0) next = rows[i + 1] ?? rows[i];
            }
        } else next = order[Math.min(at + 1, order.length - 1)];
      } else if (event.key === "k" || event.key === "ArrowUp") {
        if (event.key === "ArrowUp") {
          for (const rowsByColumn of grid)
            for (const rows of rowsByColumn) {
              const i = rows.indexOf(selectedId ?? "");
              if (i >= 0) next = rows[Math.max(i - 1, 0)];
            }
        } else next = order[Math.max(at - 1, 0)];
      } else if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
        const step = event.key === "ArrowRight" ? 1 : -1;
        for (const rowsByColumn of grid) {
          const col = rowsByColumn.findIndex((rows) => rows.includes(selectedId ?? ""));
          if (col < 0) continue;
          const index = rowsByColumn[col].indexOf(selectedId ?? "");
          for (let c = col + step; c >= 0 && c < rowsByColumn.length; c += step) {
            const rows = rowsByColumn[c];
            if (rows.length) {
              next = rows[Math.min(index, rows.length - 1)];
              break;
            }
          }
        }
      } else if (event.key === "Enter" && selectedId) {
        event.preventDefault();
        open(selectedId);
        return;
      } else return;
      event.preventDefault();
      if (!next && order.length) next = order[0];
      if (next) setSelectedId(next);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [grid, open, order, peekIssue, selectedId]);

  useEffect(() => {
    if (!selectedId) return;
    scrollRef.current
      ?.querySelector(`[data-card-id="${selectedId}"]`)
      ?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [selectedId]);

  // other sprints for the "move open work items" choice, loaded when the dialog opens
  const { data: summary } = useSWR(
    completing ? ["agile-backlog-summary", workspaceSlug, projectId] : null,
    () => agileService.backlog(workspaceSlug, projectId),
    { revalidateOnFocus: false }
  );

  const complete = useCallback(
    async (target: string) => {
      if (!completing) return;
      // errors go back to the dialog, which shows the toast and stays open
      const res = await agileService.completeSprint(workspaceSlug, projectId, completing.id, target);
      setToast({
        type: "success",
        title: `${completing.name} completed`,
        message:
          res.moved_count > 0
            ? `${res.moved_count} open work item${res.moved_count === 1 ? "" : "s"} moved.`
            : undefined,
      });
      if (sprint === completing.id) setSprint(ALL_ACTIVE);
      await refresh();
    },
    [completing, projectId, refresh, sprint, workspaceSlug]
  );

  if (currentProjectDetails && currentProjectDetails.cycle_view === false) {
    return <div className={centered}>Turn on Cycles in the project's features to use the board.</div>;
  }
  if (error && !board) return <div className={centered}>The board is only available to project members.</div>;
  if (!board || isLoading) {
    return (
      <div className="flex h-full gap-3 p-4" aria-busy="true">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="h-3/4 flex-1 animate-pulse rounded-lg bg-layer-1" />
        ))}
      </div>
    );
  }

  const shown = board.sprints.filter((s) => board.selected.includes(s.id));
  const typeName = (id: string) => workTypes.get(id)?.name ?? "Work type";

  return (
    <div className="flex h-full w-full flex-col">
      {shown.length === 0 ? (
        <div className={centered}>
          <div>
            <p className="text-body-md-medium text-primary">No active sprint</p>
            <p className="mt-1">
              Start a sprint from the{" "}
              <a
                className="text-accent-primary hover:underline"
                href={`/${workspaceSlug}/projects/${projectId}/backlog`}
              >
                backlog
              </a>{" "}
              and its work items will show up here.
            </p>
          </div>
        </div>
      ) : (
        <>
          <BoardHeading
            sprints={board.sprints}
            shown={shown}
            selected={sprint}
            now={now}
            canEdit={canEdit}
            canAdmin={canAdmin}
            onSelect={setSprint}
            onComplete={setCompleting}
            onSettings={() => setSettingsOpen(true)}
          />
          <BoardFilters
            items={onBoard}
            filters={filters}
            meId={currentUser?.id}
            swimlane={swimlane}
            searchRef={searchRef}
            typeName={typeName}
            versions={(projectConfig?.versions ?? []).filter((v) => v.status !== "archived")}
            components={projectConfig?.components ?? []}
            labels={projectLabels}
            workspaceSlug={workspaceSlug}
            projectId={projectId}
            onFilters={setFilters}
            onSwimlane={(value) => {
              setLane(value);
              setCollapsed(new Set());
            }}
          />
          <div ref={scrollRef} className="relative min-h-0 flex-1 overflow-auto">
            {columns.length === 0 ? (
              <div className={centered}>This board has no columns yet. Add some in the board settings.</div>
            ) : (
              <BoardGrid
                columns={columns}
                lanes={lanes}
                totals={totals}
                colOf={colOf}
                fields={fields}
                estimation={board.estimation}
                selectedId={selectedId}
                canEdit={canEdit}
                collapsed={collapsed}
                filtering={isFiltering(filters)}
                stateNames={stateNames}
                isDimmed={isDimmed}
                canDrop={canDrop}
                onOpen={open}
                onToggleLane={(id) =>
                  setCollapsed((prev) => {
                    const next = new Set(prev);
                    if (next.has(id)) next.delete(id);
                    else next.add(id);
                    return next;
                  })
                }
              />
            )}
          </div>
        </>
      )}

      {completing && (
        <CompleteSprintDialog
          sprint={completing}
          items={board.items.filter((i) => i.sprint_id === completing.id)}
          otherSprints={(summary?.sprints ?? []).filter((s) => s.id !== completing.id)}
          isOpen
          onClose={() => setCompleting(null)}
          onSubmit={complete}
        />
      )}
      {canAdmin && (
        <BoardSettings
          workspaceSlug={workspaceSlug}
          projectId={projectId}
          isOpen={settingsOpen}
          onClose={() => setSettingsOpen(false)}
          onSaved={() => {
            setLane(null);
            void refresh();
          }}
          initial={{
            columns: board.columns,
            swimlane: board.swimlane,
            estimation: board.estimation,
            card_fields: board.card_fields,
          }}
          states={board.states}
        />
      )}
      <IssuePeekOverview storeType={EIssuesStoreType.PROJECT} />
    </div>
  );
});
