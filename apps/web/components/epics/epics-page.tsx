/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { observer } from "mobx-react";
import useSWR, { useSWRConfig } from "swr";
import { Avatar } from "@makeplane/propel/components/avatar";
import {
  ChevronDownOutline,
  ChevronRightOutline,
  CloseOutline,
  AddOutline,
  SearchOutline,
} from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { EIssuesStoreType } from "@plane/types";
import { cn, getFileURL } from "@plane/utils";
import { DependencyCard } from "@/components/gantt-chart/planning/dependency-card";
import { useGanttPlanning, usePlanningController } from "@/components/gantt-chart/planning/planning-context";
import { arrowPath, isConflict } from "@/components/gantt-chart/planning/planning-geometry";
import { GanttPlanningProvider } from "@/components/gantt-chart/planning/planning-provider";
import { PlanningToolbar } from "@/components/gantt-chart/planning/planning-toolbar";
import type { TRelation } from "@/components/gantt-chart/planning/planning.service";
import { IssuePeekOverview } from "@/components/issues/peek-overview";
import { useEpics, useProjectConfig } from "@/components/work-types/use-work-types";
import { WorkTypeIconById } from "@/components/work-types/work-type-icon-by-id";
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { useMember } from "@/hooks/store/use-member";
import { useUserPermissions } from "@/hooks/store/user";
import { IssueService } from "@/services/issue";
import { workItemsService } from "@/services/workitems.service";
import type { TEpic, TEpicChild, TRollup } from "@/services/workitems.service";
import { ProgressBar } from "./epic-chip";

const issueService = new IssueService();
const DAY = 86_400_000;
const ROW = 40;
const LEFT = 440;
const ZOOMS = { weeks: 28, months: 8, quarters: 3 } as const;
type TZoom = keyof typeof ZOOMS;

const toDay = (iso: string) => Math.floor(Date.parse(`${iso}T00:00:00Z`) / DAY);
const toIso = (day: number) => new Date(day * DAY).toISOString().slice(0, 10);
/** Today's local calendar day, on the same UTC-midnight scale as the dates above. */
const todayDay = () => {
  const d = new Date();
  return Math.floor(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / DAY);
};

type TRow = {
  id: string;
  key: string;
  name: string;
  color: string;
  start_date: string | null;
  target_date: string | null;
  state: TEpic["state"];
  rollup: TRollup | null;
  type_id?: string | null;
  assignee_ids?: string[];
};

type Props = { workspaceSlug: string; projectId: string };

/** Jira's epic list and timeline in one view: progress roll-ups on the left, draggable date bars on the right. */
export const EpicsPage = observer(function EpicsPage({ workspaceSlug, projectId }: Props) {
  const [includeDone, setIncludeDone] = useState(false);
  const [query, setQuery] = useState("");
  const [zoom, setZoom] = useState<TZoom>("months");
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const { data, mutate, isLoading } = useEpics(workspaceSlug, projectId, includeDone);
  const { data: config } = useProjectConfig(workspaceSlug, projectId);
  const { setPeekIssue, peekIssue } = useIssueDetail();
  const scroller = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const { mutate: mutateAll } = useSWRConfig();
  const { allowPermissions } = useUserPermissions();
  const canEdit = allowPermissions([EUserPermissions.ADMIN, EUserPermissions.MEMBER], EUserPermissionsLevel.PROJECT);
  const epics = useMemo(() => data?.epics ?? [], [data?.epics]);
  const q = query.trim().toLowerCase();
  const shown = epics.filter((e) => !q || e.name.toLowerCase().includes(q) || e.key.toLowerCase().includes(q));
  const pxPerDay = ZOOMS[zoom];

  // Range: every dated epic plus today, padded
  const [from, to] = useMemo(() => {
    const days = [todayDay()];
    for (const e of epics) {
      if (e.start_date) days.push(toDay(e.start_date));
      if (e.target_date) days.push(toDay(e.target_date));
    }
    return [Math.min(...days) - 30, Math.max(...days) + 90];
  }, [epics]);
  const width = (to - from) * pxPerDay;

  // Refresh roll-ups when the peek closes, as edits there change them
  const hadPeek = useRef(false);
  useEffect(() => {
    if (peekIssue) hadPeek.current = true;
    else if (hadPeek.current) {
      hadPeek.current = false;
      void mutate();
    }
  }, [peekIssue, mutate]);

  // Start scrolled to a little before today
  const scrolled = useRef(false);
  useEffect(() => {
    if (scrolled.current || !scroller.current || epics.length === 0) return;
    scrolled.current = true;
    scroller.current.scrollLeft = Math.max(0, (todayDay() - from - 21) * pxPerDay);
  }, [epics.length, from, pxPerDay]);

  const open = (id: string) => setPeekIssue({ workspaceSlug, projectId, issueId: id });
  const toggle = (id: string) =>
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const refreshAll = async () => {
    await Promise.all([mutate(), mutateAll((key) => Array.isArray(key) && key[0] === "epic-children")]);
  };

  // fork: dependencies, critical path and baselines, shared with the work item timeline
  const planning = usePlanningController({
    workspaceSlug,
    projectId,
    canEdit,
    applyDates: async (updates) => {
      await Promise.all(
        updates.map((u) =>
          issueService.patchIssue(workspaceSlug, projectId, u.id, {
            ...(u.start_date ? { start_date: u.start_date } : {}),
            ...(u.target_date ? { target_date: u.target_date } : {}),
          })
        )
      );
      await refreshAll();
    },
  });

  const saveDates = async (
    id: string,
    start: string | null,
    target: string | null,
    refresh: () => unknown,
    previous?: { start: string | null; target: string | null }
  ) => {
    try {
      await issueService.patchIssue(workspaceSlug, projectId, id, { start_date: start, target_date: target });
      await refresh();
      // successors of a moved item follow it (with an undo), as on the Gantt
      if (start && target)
        void planning.afterDatesChange(
          [id],
          [{ id, start_date: previous?.start ?? undefined, target_date: previous?.target ?? undefined }]
        );
    } catch {
      setToast({ type: "error", title: "Dates not saved", message: "The change was undone." });
      await refresh();
    }
  };

  const epicType = config?.types.find((t) => t.is_epic);

  return (
    <GanttPlanningProvider controller={planning}>
      <div className="flex h-full flex-col overflow-hidden">
        <div className="flex flex-wrap items-center gap-2 border-b border-subtle px-4 py-2">
          <label className="flex h-7 items-center gap-1.5 rounded-md border border-subtle px-2">
            <SearchOutline className="size-3.5 text-tertiary" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search epics"
              aria-label="Search epics"
              className="w-44 bg-transparent text-13 outline-none"
            />
          </label>
          <label className="flex items-center gap-1.5 text-12 text-secondary">
            <input type="checkbox" checked={includeDone} onChange={(e) => setIncludeDone(e.target.checked)} />
            Show done epics
          </label>
          <div className="ml-auto">
            <PlanningToolbar />
          </div>
          <div className="flex overflow-hidden rounded-md border border-subtle" role="group" aria-label="Zoom">
            {(Object.keys(ZOOMS) as TZoom[]).map((z) => (
              <button
                key={z}
                type="button"
                aria-pressed={zoom === z}
                onClick={() => {
                  setZoom(z);
                  scrolled.current = false;
                }}
                className="px-2.5 py-1 text-12 text-secondary capitalize hover:bg-layer-1 aria-pressed:bg-layer-2 aria-pressed:font-medium aria-pressed:text-primary"
              >
                {z}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={() => {
              if (!scroller.current) return;
              scroller.current.scrollLeft = Math.max(0, (todayDay() - from - 21) * pxPerDay);
            }}
            className="rounded-md border border-subtle px-2.5 py-1 text-12 text-secondary hover:bg-layer-1"
          >
            Today
          </button>
        </div>

        <div ref={scroller} className="relative flex-1 overflow-auto">
          <div ref={content} style={{ width: LEFT + width }} className="relative min-h-full">
            <TimelineHeader from={from} to={to} pxPerDay={pxPerDay} zoom={zoom} />
            <Weekends from={from} pxPerDay={pxPerDay} width={width} />
            <TodayLine from={from} pxPerDay={pxPerDay} />
            <EpicArrows contentRef={content} />

            {isLoading && epics.length === 0 && (
              <div className="sticky left-0 px-4 py-6 text-13 text-tertiary" style={{ width: LEFT }}>
                Loading epics…
              </div>
            )}

            {shown.map((epic) => (
              <div key={epic.id}>
                <Row
                  row={epic}
                  level={0}
                  from={from}
                  pxPerDay={pxPerDay}
                  width={width}
                  expanded={expanded.has(epic.id)}
                  onToggle={epic.rollup.children.total > 0 ? () => toggle(epic.id) : undefined}
                  onOpen={() => open(epic.id)}
                  onDates={(s, t) =>
                    saveDates(epic.id, s, t, mutate, { start: epic.start_date, target: epic.target_date })
                  }
                />
                {expanded.has(epic.id) && (
                  <EpicChildren
                    workspaceSlug={workspaceSlug}
                    projectId={projectId}
                    epic={epic}
                    from={from}
                    pxPerDay={pxPerDay}
                    width={width}
                    onOpen={open}
                    onDates={saveDates}
                  />
                )}
              </div>
            ))}

            {!isLoading && shown.length === 0 && (
              <div className="sticky left-0 px-4 py-6 text-13 text-tertiary" style={{ width: LEFT }}>
                {q ? "No epics match your search." : "No epics yet. Create one below to group stories and tasks."}
              </div>
            )}

            {epicType && (
              <CreateEpic
                onCreate={async (name) => {
                  const issue = await issueService.createIssue(workspaceSlug, projectId, { name });
                  await workItemsService.updateIssueFields(workspaceSlug, projectId, issue.id, {
                    type_id: epicType.id,
                  });
                  await mutate();
                }}
              />
            )}
          </div>
        </div>
        <IssuePeekOverview storeType={EIssuesStoreType.PROJECT} />
      </div>
    </GanttPlanningProvider>
  );
});

function EpicChildren(props: {
  workspaceSlug: string;
  projectId: string;
  epic: TEpic;
  from: number;
  pxPerDay: number;
  width: number;
  onOpen: (id: string) => void;
  onDates: (
    id: string,
    start: string | null,
    target: string | null,
    refresh: () => unknown,
    previous?: { start: string | null; target: string | null }
  ) => Promise<void>;
}) {
  const { workspaceSlug, projectId, epic, from, pxPerDay, width, onOpen, onDates } = props;
  const { data, mutate } = useSWR(["epic-children", workspaceSlug, projectId, epic.id], () =>
    workItemsService.epicChildren(workspaceSlug, projectId, epic.id)
  );
  if (!data)
    return (
      <div className="sticky left-0 py-2 pl-12 text-12 text-tertiary" style={{ width: LEFT }}>
        Loading…
      </div>
    );
  return (
    <>
      {data.children.map((child: TEpicChild) => (
        <Row
          key={child.id}
          row={{ ...child, color: child.state?.color || epic.color }}
          level={1}
          from={from}
          pxPerDay={pxPerDay}
          width={width}
          onOpen={() => onOpen(child.id)}
          onDates={(s, t) => onDates(child.id, s, t, mutate, { start: child.start_date, target: child.target_date })}
        />
      ))}
    </>
  );
}

const Row = observer(function Row(props: {
  row: TRow;
  level: number;
  from: number;
  pxPerDay: number;
  width: number;
  expanded?: boolean;
  onToggle?: () => void;
  onOpen: () => void;
  onDates: (start: string | null, target: string | null) => void;
}) {
  const { row, level, from, pxPerDay, width, expanded, onToggle, onOpen, onDates } = props;
  const { getUserDetails } = useMember();
  const up = row.rollup;
  const people = (row.assignee_ids ?? []).map((id) => getUserDetails(id)).filter(Boolean);
  const done = row.state?.group === "completed";

  return (
    <div className="group flex border-b border-subtle hover:bg-layer-1" style={{ height: ROW }}>
      <div
        className="sticky left-0 z-10 flex shrink-0 items-center gap-2 border-r border-subtle bg-surface-1 pr-3 group-hover:bg-layer-1"
        style={{ width: LEFT, paddingLeft: 8 + level * 24 }}
      >
        {onToggle ? (
          <button
            type="button"
            onClick={onToggle}
            aria-expanded={expanded}
            aria-label={expanded ? `Collapse ${row.key}` : `Expand ${row.key}`}
            className="grid size-5 place-items-center rounded text-tertiary hover:bg-layer-2"
          >
            {expanded ? <ChevronDownOutline className="size-3.5" /> : <ChevronRightOutline className="size-3.5" />}
          </button>
        ) : (
          <span className="size-5" />
        )}
        {level === 0 ? (
          <span className="size-3 shrink-0 rounded-sm" style={{ backgroundColor: row.color }} />
        ) : (
          <WorkTypeIconById typeId={row.type_id} size={14} />
        )}
        <span className={cn("shrink-0 text-12 text-tertiary", done && "line-through")}>{row.key}</span>
        <button
          type="button"
          onClick={onOpen}
          className="min-w-0 flex-1 truncate text-left text-13 text-primary hover:underline"
          title={row.name}
        >
          {row.name}
        </button>
        {people.length > 0 && (
          <span className="flex -space-x-1">
            {people.slice(0, 2).map((u) => (
              <Avatar
                key={u!.id}
                size="sm"
                alt={u!.display_name}
                fallback={u!.display_name?.[0]?.toUpperCase()}
                src={getFileURL(u!.avatar_url ?? "")}
              />
            ))}
          </span>
        )}
        {up && up.children.total > 0 ? (
          <span
            className="flex w-24 shrink-0 items-center gap-1.5"
            title={`${up.children.done}/${up.children.total} done`}
          >
            <ProgressBar done={up.children.done} inProgress={up.children.in_progress} total={up.children.total} />
            <span className="w-8 text-right text-11 text-tertiary tabular-nums">{up.progress}%</span>
          </span>
        ) : (
          row.state && (
            <span
              className="w-24 shrink-0 truncate rounded-sm px-1.5 py-0.5 text-center text-11 font-medium uppercase"
              style={{ backgroundColor: `${row.state.color}22`, color: row.state.color }}
            >
              {row.state.name}
            </span>
          )
        )}
      </div>
      <div className="relative shrink-0" style={{ width }}>
        <Bar row={row} from={from} pxPerDay={pxPerDay} onDates={onDates} faded={level > 0} />
      </div>
    </div>
  );
});

/** A date bar: drag the middle to move, the edges to resize. Undated rows offer "Add dates" on hover. */
function Bar(props: {
  row: TRow;
  from: number;
  pxPerDay: number;
  faded?: boolean;
  onDates: (start: string | null, target: string | null) => void;
}) {
  const { row, from, pxPerDay, faded, onDates } = props;
  const planning = useGanttPlanning();
  const [drag, setDrag] = useState<{ mode: "move" | "start" | "end"; x: number; delta: number } | null>(null);
  const start = row.start_date ? toDay(row.start_date) : row.target_date ? toDay(row.target_date) - 13 : null;
  const end = row.target_date ? toDay(row.target_date) : start !== null ? start + 13 : null;

  if (start === null || end === null) {
    const t = todayDay();
    return (
      <button
        type="button"
        onClick={() => {
          onDates(toIso(t), toIso(t + 13));
          setToast({
            type: "success",
            title: "Dates added",
            message: `${toIso(t)} to ${toIso(t + 13)}.`,
            actionItems: [{ label: "Undo", onClick: () => onDates(null, null) }],
          });
        }}
        className="absolute top-2 hidden h-6 rounded border border-dashed border-strong px-2 text-11 text-tertiary group-hover:block"
        style={{ left: (t - from) * pxPerDay }}
      >
        Add dates
      </button>
    );
  }

  const delta = drag?.delta ?? 0;
  const s = drag && drag.mode !== "end" ? start + delta : start;
  const e = drag && drag.mode !== "start" ? end + delta : end;
  const left = (Math.min(s, e) - from) * pxPerDay;
  const width = Math.max((Math.abs(e - s) + 1) * pxPerDay, 6);

  const begin = (mode: "move" | "start" | "end") => (ev: React.PointerEvent) => {
    ev.preventDefault();
    ev.stopPropagation();
    (ev.currentTarget as HTMLElement).setPointerCapture(ev.pointerId);
    setDrag({ mode, x: ev.clientX, delta: 0 });
  };
  const move = (ev: React.PointerEvent) => {
    if (!drag) return;
    setDrag({ ...drag, delta: Math.round((ev.clientX - drag.x) / pxPerDay) });
  };
  const end_ = () => {
    if (!drag) return;
    const changed = drag.delta !== 0;
    setDrag(null);
    if (changed) onDates(toIso(Math.min(s, e)), toIso(Math.max(s, e)));
  };

  const isMilestone = !!planning?.milestones.has(row.id);
  const isCritical = !!planning?.showCritical && planning.critical.has(row.id);
  const baseline = planning?.baselineItems.get(row.id);
  const ghostStart = baseline?.baseline_start_date ?? baseline?.baseline_target_date;
  const ghostEnd = baseline?.baseline_target_date ?? baseline?.baseline_start_date;
  const slip = baseline?.finish_slip_days;
  const canLink = !!planning?.canEdit;
  const dot = (side: "left" | "right") =>
    canLink && !drag ? (
      <button
        type="button"
        aria-label={
          side === "right" ? "Drag to another bar: it waits for this" : "Drag to another bar: this waits for it"
        }
        onPointerDown={(ev) => ev.stopPropagation()}
        onMouseDown={(ev) => planning?.startLink(row.id, side, ev)}
        className={cn(
          "absolute top-1/2 z-10 size-3 -translate-y-1/2 cursor-crosshair rounded-full border border-strong bg-surface-1 hover:bg-accent-primary",
          side === "right" ? "-right-3.5" : "-left-3.5",
          planning?.linking ? "block" : "hidden group-hover:block"
        )}
      />
    ) : null;

  return (
    <>
      {ghostStart && ghostEnd && (
        <>
          <span
            aria-hidden
            title={`Baseline: ${ghostStart} to ${ghostEnd}`}
            className={cn(
              "pointer-events-none absolute h-1 rounded-full",
              slip && slip > 0 ? "bg-warning-primary/60" : "bg-tertiary/50"
            )}
            style={{
              top: 33,
              left: (Math.min(toDay(ghostStart), toDay(ghostEnd)) - from) * pxPerDay,
              width: (Math.abs(toDay(ghostEnd) - toDay(ghostStart)) + 1) * pxPerDay,
            }}
          />
          {!!slip && (
            <span
              className={cn(
                "pointer-events-none absolute top-3 text-11 font-medium whitespace-nowrap",
                slip > 0 ? "text-warning-primary" : "text-success-primary"
              )}
              style={{ left: Math.max(left + width, (toDay(ghostEnd) - from + 1) * pxPerDay) + 36 }}
            >
              {slip > 0 ? `+${slip}d late` : `${-slip}d early`}
            </span>
          )}
        </>
      )}
      <div
        data-bar-id={row.id}
        data-bar-start={toIso(Math.min(s, e))}
        data-bar-target={toIso(Math.max(s, e))}
        className={cn(
          "absolute top-2 flex h-6 cursor-grab items-center rounded text-11 font-medium text-white select-none",
          !planning?.milestones.has(row.id) && "shadow-sm",
          drag && "cursor-grabbing ring-2 ring-accent-strong",
          isCritical && "ring-accent-primary ring-2",
          planning?.linking && planning.linking.from !== row.id && "hover:ring-2 hover:ring-accent-strong",
          faded && "opacity-80"
        )}
        style={{ left, width, backgroundColor: isMilestone ? "transparent" : row.color }}
        title={`${toIso(Math.min(s, e))} → ${toIso(Math.max(s, e))}`}
        onPointerDown={begin("move")}
        onPointerMove={move}
        onPointerUp={end_}
        onPointerCancel={() => setDrag(null)}
      >
        <span
          className="absolute inset-y-0 left-0 w-2 cursor-ew-resize rounded-l hover:bg-black/20"
          onPointerDown={begin("start")}
        />
        {isMilestone ? (
          <>
            <span
              className="border-surface-1 absolute top-1/2 right-0 size-4 translate-x-1/2 -translate-y-1/2 rotate-45 rounded-[3px] border-2"
              style={{ backgroundColor: row.color }}
            />
            <span className="absolute left-[calc(100%+14px)] text-12 whitespace-nowrap text-primary">{row.name}</span>
          </>
        ) : (
          <span className="truncate px-2.5">{width > 80 ? row.name : ""}</span>
        )}
        {dot("left")}
        {dot("right")}
        {canLink && !drag && (
          <button
            type="button"
            onPointerDown={(ev) => ev.stopPropagation()}
            onClick={(ev) => {
              ev.stopPropagation();
              void planning?.toggleMilestone(row.id, !isMilestone);
            }}
            aria-pressed={isMilestone}
            aria-label={isMilestone ? "Remove milestone" : "Mark as milestone"}
            title={isMilestone ? "Remove milestone" : "Mark as milestone"}
            className="shadow-sm absolute top-1/2 -left-10 hidden size-6 -translate-y-1/2 place-items-center rounded-sm border border-subtle bg-surface-1 text-tertiary group-hover:grid hover:text-primary"
          >
            <span className={cn("size-2.5 rotate-45 border border-current", isMilestone && "bg-current")} />
          </button>
        )}
        <span
          className="absolute inset-y-0 right-0 w-2 cursor-ew-resize rounded-r hover:bg-black/20"
          onPointerDown={begin("end")}
        />
        {!drag && (
          <button
            type="button"
            onPointerDown={(ev) => ev.stopPropagation()}
            onClick={(ev) => {
              ev.stopPropagation();
              const [ps, pt] = [toIso(Math.min(s, e)), toIso(Math.max(s, e))];
              onDates(null, null);
              setToast({
                type: "success",
                title: "Dates removed",
                actionItems: [{ label: "Undo", onClick: () => onDates(ps, pt) }],
              });
            }}
            className="absolute top-1/2 -right-10 hidden size-6 -translate-y-1/2 place-items-center rounded-sm border border-subtle bg-surface-1 text-tertiary group-hover:grid hover:text-danger-primary"
            aria-label="Remove dates"
            title="Remove dates"
          >
            <CloseOutline className="size-3.5" />
          </button>
        )}
      </div>
    </>
  );
}

function TimelineHeader({ from, to, pxPerDay, zoom }: { from: number; to: number; pxPerDay: number; zoom: TZoom }) {
  const months: { label: string; left: number; width: number }[] = [];
  const d = new Date(from * DAY);
  d.setUTCDate(1);
  while (d.getTime() / DAY < to) {
    const startDay = Math.max(from, Math.floor(d.getTime() / DAY));
    const next = new Date(d);
    next.setUTCMonth(d.getUTCMonth() + 1);
    const endDay = Math.min(to, Math.floor(next.getTime() / DAY));
    const label =
      zoom === "quarters"
        ? d.getUTCMonth() % 3 === 0
          ? `Q${d.getUTCMonth() / 3 + 1} ${d.getUTCFullYear()}`
          : ""
        : d.toLocaleString(undefined, { month: "short", year: "numeric", timeZone: "UTC" });
    months.push({ label, left: (startDay - from) * pxPerDay, width: (endDay - startDay) * pxPerDay });
    d.setUTCMonth(d.getUTCMonth() + 1);
  }
  return (
    <div className="sticky top-0 z-20 flex border-b border-subtle bg-surface-1" style={{ height: 32 }}>
      <div
        className="sticky left-0 z-10 flex shrink-0 items-center border-r border-subtle bg-surface-1 px-4 text-12 font-medium text-tertiary"
        style={{ width: LEFT }}
      >
        Epic
      </div>
      <div className="relative">
        {months.map((m) => (
          <div
            key={m.left}
            className="absolute top-0 flex h-8 items-center border-l border-subtle px-2 text-11 whitespace-nowrap text-tertiary"
            style={{ left: m.left, width: m.width }}
          >
            {m.label}
          </div>
        ))}
      </div>
    </div>
  );
}

function TodayLine({ from, pxPerDay }: { from: number; pxPerDay: number }) {
  return (
    <div
      aria-hidden
      className="pointer-events-none absolute top-0 bottom-0 z-[5] w-px bg-accent-primary"
      style={{ left: LEFT + (todayDay() - from) * pxPerDay + pxPerDay / 2 }}
    />
  );
}

function CreateEpic({ onCreate }: { onCreate: (name: string) => Promise<void> }) {
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  if (!editing)
    return (
      <button
        type="button"
        onClick={() => setEditing(true)}
        className="sticky left-0 flex items-center gap-1.5 px-4 py-2.5 text-13 text-secondary hover:text-primary"
        style={{ width: LEFT }}
      >
        <AddOutline className="size-3.5" /> Create epic
      </button>
    );
  const submit = async () => {
    const trimmed = name.trim();
    if (!trimmed) return setEditing(false);
    setBusy(true);
    try {
      await onCreate(trimmed);
      setName("");
    } catch {
      setToast({ type: "error", title: "Epic not created" });
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="sticky left-0 px-4 py-2" style={{ width: LEFT }}>
      <input
        // oxlint-disable-next-line jsx_a11y/no-autofocus -- intentional: focus the field the user just opened (inline create row)
        autoFocus
        disabled={busy}
        value={name}
        onChange={(e) => setName(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") void submit();
          if (e.key === "Escape") setEditing(false);
        }}
        onBlur={() => !name.trim() && setEditing(false)}
        placeholder="What needs to be done? Enter to create"
        aria-label="New epic name"
        className="w-full rounded-md border border-accent-strong bg-surface-1 px-2 py-1.5 text-13 outline-none"
      />
    </div>
  );
}

/** Weekends shaded across the timeline, under the rows. */
function Weekends({ from, pxPerDay, width }: { from: number; pxPerDay: number; width: number }) {
  // day 0 (1970-01-01) was a Thursday, so (day + 4) % 7 is the weekday with Sunday as 0
  const toSaturday = (6 - ((from + 4) % 7) + 7) % 7;
  return (
    <div
      aria-hidden
      className="pointer-events-none absolute top-8 bottom-0 text-primary"
      style={{
        left: LEFT,
        width,
        backgroundImage: `linear-gradient(to right, color-mix(in srgb, currentColor 5%, transparent) ${2 * pxPerDay}px, transparent ${2 * pxPerDay}px)`,
        backgroundSize: `${7 * pxPerDay}px 100%`,
        backgroundPosition: `${(toSaturday - 7) * pxPerDay}px 0`,
        backgroundRepeat: "repeat-x",
      }}
    />
  );
}

type TBarGeo = { left: number; right: number; y: number; start: string; target: string };

/** Finish-to-start arrows between the bars on screen. Bar positions are read back from the DOM so drags are followed live. */
function EpicArrows({ contentRef }: { contentRef: React.RefObject<HTMLDivElement | null> }) {
  const planning = useGanttPlanning();
  const layer = useRef<HTMLDivElement>(null);
  const [geo, setGeo] = useState<Record<string, TBarGeo>>({});
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [selected, setSelected] = useState<{ relation: TRelation; x: number; y: number } | null>(null);

  useLayoutEffect(() => {
    const root = contentRef.current;
    if (!root) return;
    let frame = 0;
    const measure = () => {
      frame = 0;
      const base = root.getBoundingClientRect();
      const next: Record<string, TBarGeo> = {};
      root.querySelectorAll<HTMLElement>("[data-bar-id]").forEach((el) => {
        const r = el.getBoundingClientRect();
        next[el.dataset.barId!] = {
          left: r.left - base.left,
          right: r.right - base.left,
          y: r.top - base.top + r.height / 2,
          start: el.dataset.barStart ?? "",
          target: el.dataset.barTarget ?? "",
        };
      });
      setGeo((prev) => (JSON.stringify(prev) === JSON.stringify(next) ? prev : next));
      setSize((prev) => (prev.w === base.width && prev.h === base.height ? prev : { w: base.width, h: base.height }));
    };
    const schedule = () => {
      if (!frame) frame = requestAnimationFrame(measure);
    };
    const mutationObserver = new MutationObserver(schedule);
    mutationObserver.observe(root, {
      subtree: true,
      childList: true,
      attributes: true,
      attributeFilter: ["style", "data-bar-start"],
    });
    measure();
    return () => {
      mutationObserver.disconnect();
      if (frame) cancelAnimationFrame(frame);
    };
  }, [contentRef]);

  if (!planning) return null;
  const rect = layer.current?.getBoundingClientRect();
  const from = planning.linking ? geo[planning.linking.from] : undefined;
  return (
    <div
      ref={layer}
      className="pointer-events-none absolute top-0 left-0 z-[6]"
      style={{ width: size.w, height: size.h }}
    >
      <svg width={size.w} height={size.h} className="absolute inset-0 overflow-visible">
        <defs>
          {[
            ["normal", "text-tertiary"],
            ["critical", "text-accent-primary"],
            ["conflict", "text-warning-primary"],
          ].map(([name, cls]) => (
            <marker
              key={name}
              id={`epic-arrow-${name}`}
              markerWidth="8"
              markerHeight="8"
              refX="7"
              refY="4"
              orient="auto"
              className={cls}
            >
              <path d="M0,0 L8,4 L0,8 z" fill="currentColor" />
            </marker>
          ))}
        </defs>
        {planning.relations.map((rel) => {
          const a = geo[rel.predecessor];
          const b = geo[rel.successor];
          if (!a || !b) return null;
          const conflict = isConflict(a.target, b.start, rel.lag_days);
          const critical =
            planning.showCritical && planning.critical.has(rel.predecessor) && planning.critical.has(rel.successor);
          const kind = conflict ? "conflict" : critical ? "critical" : "normal";
          const d = arrowPath(a.right, a.y, b.left, b.y, ROW);
          return (
            <g
              key={rel.id}
              className={conflict ? "text-warning-primary" : critical ? "text-accent-primary" : "text-tertiary"}
            >
              <path
                d={d}
                fill="none"
                stroke="currentColor"
                strokeWidth={critical ? 2 : 1.25}
                strokeDasharray={conflict ? "4 3" : undefined}
                markerEnd={`url(#epic-arrow-${kind})`}
              />
              <path
                d={d}
                fill="none"
                stroke="transparent"
                strokeWidth={12}
                style={{ pointerEvents: "stroke", cursor: "pointer" }}
                onClick={(e) => {
                  e.stopPropagation();
                  setSelected({ relation: rel, x: e.clientX - (rect?.left ?? 0), y: e.clientY - (rect?.top ?? 0) });
                }}
              >
                <title>Click to edit or remove</title>
              </path>
            </g>
          );
        })}
        {from && rect && planning.linking && (
          <path
            d={`M${planning.linking.side === "right" ? from.right : from.left},${from.y} L${planning.linking.x - rect.left},${planning.linking.y - rect.top}`}
            stroke="currentColor"
            className="text-accent-primary"
            strokeWidth={2}
            strokeDasharray="5 4"
            fill="none"
          />
        )}
      </svg>
      {selected && (
        <DependencyCard relation={selected.relation} x={selected.x} y={selected.y} onClose={() => setSelected(null)} />
      )}
    </div>
  );
}
