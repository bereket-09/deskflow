/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
import { autoScrollForElements } from "@atlaskit/pragmatic-drag-and-drop-auto-scroll/element";
import { monitorForElements } from "@atlaskit/pragmatic-drag-and-drop/element/adapter";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { setToast } from "@plane/blocks/toast";
import { EIssuesStoreType } from "@plane/types";
import { IssuePeekOverview } from "@/components/issues/peek-overview";
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { useProject } from "@/hooks/store/use-project";
import { useUserPermissions } from "@/hooks/store/user";
import { mutate as globalMutate } from "swr";
import { agileService } from "@/services/agile.service";
import { IssueService } from "@/services/issue/issue.service";
import { CompletedSprints } from "./completed-sprints";
import type { TEpicFilter } from "./epic-panel";
import type { TBacklogItem } from "@/services/agile.service";
import { workitemsAdminService } from "@/services/workitems-admin.service";
import type { TBacklogFilters } from "./backlog-filters";
import { BacklogFilterBar, emptyBacklogFilters, filterBacklogItems, isBacklogFiltering } from "./backlog-filters";
import { EPIC_SWR_KEY, EpicPanel } from "./epic-panel";
import { SprintSection } from "./sprint-section";
import { useBacklogBoard } from "./use-backlog-board";
import type { TDropEdge } from "./utils";
import { BACKLOG_ID, DRAG_TYPE, errorText } from "./utils";

const issueService = new IssueService();

type Props = { workspaceSlug: string; projectId: string };

export const BacklogRoot = observer(function BacklogRoot({ workspaceSlug, projectId }: Props) {
  const { board, error, isLoading, move, refresh } = useBacklogBoard(workspaceSlug, projectId);
  const { allowPermissions } = useUserPermissions();
  const { currentProjectDetails } = useProject();
  const { peekIssue, setPeekIssue } = useIssueDetail();
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const anchorRef = useRef<{ id: string; section: string } | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const [epicFilter, setEpicFilter] = useState<TEpicFilter>("");
  const [quick, setQuick] = useState<TBacklogFilters>(emptyBacklogFilters);
  // versions and components per item: only fetched once one of those filters is picked
  const { data: bulkFields } = useSWR(
    quick.version || quick.component || quick.label || quick.saved
      ? (["issue-fields-bulk", workspaceSlug, projectId, quick.saved] as const)
      : null,
    () => workitemsAdminService.getBulkFields(workspaceSlug, projectId, quick.saved || undefined),
    { revalidateOnFocus: false }
  );

  const canEdit = allowPermissions(
    [EUserPermissions.ADMIN, EUserPermissions.MEMBER],
    EUserPermissionsLevel.PROJECT,
    workspaceSlug,
    projectId
  );

  // keep latest values for the long lived drag monitor
  const boardRef = useRef(board);
  boardRef.current = board;
  const selectedRef = useRef(selected);
  selectedRef.current = selected;
  const moveRef = useRef(move);
  moveRef.current = move;
  const refreshRef = useRef(refresh);
  refreshRef.current = refresh;

  // rows may be edited in the peek overview: pull fresh data when it closes
  const hadPeek = useRef(false);
  useEffect(() => {
    if (peekIssue) hadPeek.current = true;
    else if (hadPeek.current) {
      hadPeek.current = false;
      void refresh();
    }
  }, [peekIssue, refresh]);

  // drop selections that no longer exist
  useEffect(() => {
    if (!board || selected.size === 0) return;
    const known = new Set(Object.values(board.items).flatMap((rows) => rows.map((r) => r.id)));
    const next = new Set([...selected].filter((id) => known.has(id)));
    if (next.size !== selected.size) setSelected(next);
  }, [board, selected]);

  const orderedIds = useCallback((ids: Set<string>) => {
    const current = boardRef.current;
    if (!current) return [];
    const result: string[] = [];
    for (const rows of Object.values(current.items)) for (const row of rows) if (ids.has(row.id)) result.push(row.id);
    return result;
  }, []);

  const getDragIds = useCallback(
    (id: string) => (selectedRef.current.has(id) ? orderedIds(selectedRef.current) : [id]),
    [orderedIds]
  );

  useEffect(() => {
    const element = scrollRef.current;
    const cleanups = [
      monitorForElements({
        canMonitor: ({ source }) => source.data.type === DRAG_TYPE,
        onDrop: ({ source, location }) => {
          const target = location.current.dropTargets[0];
          if (!target) return;
          const ids = source.data.ids as string[];
          if (target.data.kind === "epic") {
            // drop on the Epics panel: make the epic the parent of every dragged item
            const epicId = target.data.epicId as string;
            void Promise.all(
              ids.map((id) => issueService.patchIssue(workspaceSlug, projectId, id, { parent_id: epicId }))
            )
              .then(async () => {
                setToast({ type: "success", title: "Added to epic" });
                await Promise.all([refreshRef.current(), globalMutate([EPIC_SWR_KEY, workspaceSlug, projectId])]);
                return undefined;
              })
              .catch((err) =>
                setToast({
                  type: "error",
                  title: "Couldn't add to the epic",
                  message: errorText(err, "Please try again."),
                })
              );
            return;
          }
          const sectionId = target.data.sectionId as string;
          let anchorId: string | undefined;
          let edge: TDropEdge = "before";
          if (target.data.kind === "row") {
            anchorId = target.data.itemId as string;
            const rect = target.element.getBoundingClientRect();
            edge = location.current.input.clientY < rect.top + rect.height / 2 ? "before" : "after";
          }
          // dropping a single row where it already sits changes nothing
          const rows = boardRef.current?.items[sectionId] ?? [];
          if (ids.length === 1 && anchorId) {
            const at = rows.findIndex((r) => r.id === ids[0]);
            const anchorAt = rows.findIndex((r) => r.id === anchorId);
            if (at >= 0 && (anchorAt === at + (edge === "before" ? 1 : -1) || anchorAt === at)) return;
          }
          if (ids.length === 1 && !anchorId && rows[rows.length - 1]?.id === ids[0]) return;
          void moveRef.current(ids, sectionId, anchorId, edge);
        },
      }),
      element ? autoScrollForElements({ element }) : () => {},
    ];
    return () => cleanups.forEach((fn) => fn());
  }, [workspaceSlug, projectId]);

  const onRowClick = useCallback(
    (id: string, sectionId: string, event: React.MouseEvent) => {
      if (event.metaKey || event.ctrlKey) {
        setSelected((prev) => {
          const next = new Set(prev);
          if (next.has(id)) next.delete(id);
          else next.add(id);
          return next;
        });
        anchorRef.current = { id, section: sectionId };
        return;
      }
      if (event.shiftKey && anchorRef.current && anchorRef.current.section === sectionId) {
        const rows = boardRef.current?.items[sectionId] ?? [];
        const a = rows.findIndex((r) => r.id === anchorRef.current?.id);
        const b = rows.findIndex((r) => r.id === id);
        if (a >= 0 && b >= 0) {
          const [from, to] = a < b ? [a, b] : [b, a];
          setSelected(new Set(rows.slice(from, to + 1).map((r) => r.id)));
          return;
        }
      }
      setSelected((prev) => (prev.size ? new Set() : prev));
      anchorRef.current = { id, section: sectionId };
      setPeekIssue({ workspaceSlug, projectId, issueId: id });
    },
    [projectId, setPeekIssue, workspaceSlug]
  );

  const onSelectSection = useCallback((ids: string[], checked: boolean) => {
    setSelected((prev) => {
      const next = new Set(prev);
      ids.forEach((id) => (checked ? next.add(id) : next.delete(id)));
      return next;
    });
  }, []);

  const onRowToggle = useCallback((id: string, sectionId: string, range: boolean) => {
    if (range && anchorRef.current && anchorRef.current.section === sectionId) {
      const rows = boardRef.current?.items[sectionId] ?? [];
      const a = rows.findIndex((r) => r.id === anchorRef.current?.id);
      const b = rows.findIndex((r) => r.id === id);
      if (a >= 0 && b >= 0) {
        const [from, to] = a < b ? [a, b] : [b, a];
        setSelected((prev) => new Set([...prev, ...rows.slice(from, to + 1).map((r) => r.id)]));
        return;
      }
    }
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
    anchorRef.current = { id, section: sectionId };
  }, []);

  const createSprint = useCallback(async () => {
    try {
      await agileService.createSprint(workspaceSlug, projectId);
      await refresh();
    } catch (err) {
      setToast({
        type: "error",
        title: "Couldn't create the sprint",
        message: errorText(err, "Please try again."),
      });
    }
  }, [projectId, refresh, workspaceSlug]);

  const sprints = useMemo(() => board?.summary.sprints ?? [], [board?.summary.sprints]);
  const isFiltered = epicFilter !== "" || isBacklogFiltering(quick);
  const byEpic = useCallback(
    <T extends TBacklogItem>(rows: T[]) =>
      filterBacklogItems(
        epicFilter === "" ? rows : rows.filter((r) => (epicFilter === "none" ? !r.epic : r.epic?.id === epicFilter)),
        quick,
        bulkFields
      ),
    [epicFilter, quick, bulkFields]
  );
  const selectedCount = selected.size;
  const moveTargets = useMemo(() => sprints.map((s) => ({ id: s.id, name: s.name })), [sprints]);

  if (currentProjectDetails && currentProjectDetails.cycle_view === false) {
    return (
      <div className="flex h-full items-center justify-center text-body-sm-regular text-tertiary">
        Turn on Cycles in the project's features to plan sprints here.
      </div>
    );
  }
  if (error && !board) {
    return (
      <div className="flex h-full items-center justify-center text-body-sm-regular text-tertiary">
        The backlog is only available to project members.
      </div>
    );
  }
  if (!board || isLoading) {
    return (
      <div className="mx-auto w-full max-w-6xl space-y-3 p-4" aria-busy="true">
        {[0, 1, 2].map((i) => (
          <div key={i} className="h-40 animate-pulse rounded-lg bg-layer-1" />
        ))}
      </div>
    );
  }

  return (
    <div className="flex h-full w-full">
      <EpicPanel
        workspaceSlug={workspaceSlug}
        projectId={projectId}
        filter={epicFilter}
        onFilter={setEpicFilter}
        canEdit={canEdit}
      />
      <div ref={scrollRef} className="relative h-full min-w-0 flex-1 overflow-y-auto">
        {selectedCount > 0 && canEdit && (
          <div className="sticky top-0 z-20 mx-auto flex max-w-6xl items-center gap-2 border-b border-subtle bg-surface-1 px-4 py-2 text-body-sm-regular">
            <span className="font-medium text-primary">{selectedCount} selected</span>
            <label className="sr-only" htmlFor="agile-bulk-move">
              Move selected work items
            </label>
            <select
              id="agile-bulk-move"
              value=""
              className="rounded-md border border-subtle-1 bg-surface-1 px-2 py-1 text-body-sm-regular text-primary"
              onChange={(e) => {
                if (!e.target.value) return;
                void move(orderedIds(selected), e.target.value);
                setSelected(new Set());
              }}
            >
              <option value="">Move to...</option>
              {moveTargets.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
              <option value={BACKLOG_ID}>Backlog</option>
            </select>
            <button
              type="button"
              className="text-accent-primary hover:underline"
              onClick={() => setSelected(new Set())}
            >
              Clear
            </button>
          </div>
        )}
        <div className="mx-auto flex w-full max-w-6xl flex-col gap-4 p-4">
          <div className="flex items-center justify-between gap-3">
            <BacklogFilterBar workspaceSlug={workspaceSlug} projectId={projectId} filters={quick} onChange={setQuick} />
            <a
              href={`/${workspaceSlug}/projects/${projectId}/issues/?view=sections`}
              className="text-body-xs-medium text-accent-primary hover:underline"
            >
              Custom sections
            </a>
          </div>
          {sprints.map((sprint) => (
            <SprintSection
              key={sprint.id}
              workspaceSlug={workspaceSlug}
              projectId={projectId}
              sprint={sprint}
              otherSprints={sprints.filter((s) => s.id !== sprint.id)}
              items={byEpic(board.items[sprint.id] ?? [])}
              total={isFiltered ? byEpic(board.items[sprint.id] ?? []).length : (board.totals[sprint.id] ?? 0)}
              canEdit={canEdit}
              selected={selected}
              getDragIds={getDragIds}
              onRowClick={onRowClick}
              onRowToggle={onRowToggle}
              onSelectSection={onSelectSection}
              refresh={refresh}
            />
          ))}
          <SprintSection
            workspaceSlug={workspaceSlug}
            projectId={projectId}
            otherSprints={sprints}
            items={byEpic(board.items[BACKLOG_ID] ?? [])}
            total={isFiltered ? byEpic(board.items[BACKLOG_ID] ?? []).length : (board.totals[BACKLOG_ID] ?? 0)}
            canEdit={canEdit}
            selected={selected}
            getDragIds={getDragIds}
            onRowClick={onRowClick}
            onRowToggle={onRowToggle}
            onSelectSection={onSelectSection}
            onCreateSprint={createSprint}
            refresh={refresh}
          />
          <CompletedSprints workspaceSlug={workspaceSlug} projectId={projectId} count={board.summary.completed_count} />
        </div>
        <IssuePeekOverview storeType={EIssuesStoreType.PROJECT} />
      </div>
    </div>
  );
});
