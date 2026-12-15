/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import useSWR from "swr";
import { setToast } from "@plane/blocks/toast";
import type { TBaseline, TBaselineDetail, TBaselineItem, TMove, TRelation } from "./planning.service";
import { planningService } from "./planning.service";

export type TDateUpdate = { id: string; start_date?: string | null; target_date?: string | null };

type Options = {
  workspaceSlug: string;
  projectId: string;
  cycleId?: string;
  canEdit: boolean;
  /** Persist dates and refresh the host's own store (the Gantt store, or the epics list). */
  applyDates: (updates: TDateUpdate[]) => Promise<void>;
};

export type TPlanningController = {
  workspaceSlug: string;
  projectId: string;
  cycleId?: string;
  canEdit: boolean;
  relations: TRelation[];
  milestones: Set<string>;
  critical: Set<string>;
  showCritical: boolean;
  setShowCritical: (value: boolean) => void;
  baselines: TBaseline[];
  baselineId: string | null;
  setBaselineId: (id: string | null) => void;
  baseline: TBaselineDetail | undefined;
  baselineItems: Map<string, TBaselineItem>;
  /** Call after any date change the user made, with the dates before it: pushes successors and offers undo. */
  afterDatesChange: (changedIds: string[], previous: TDateUpdate[]) => Promise<void>;
  link: (predecessor: string, successor: string) => Promise<void>;
  unlink: (relation: TRelation) => Promise<void>;
  setLag: (relation: TRelation, lagDays: number) => Promise<void>;
  toggleMilestone: (issueId: string, on: boolean) => Promise<void>;
  createBaseline: (name: string) => Promise<void>;
  deleteBaseline: (id: string) => Promise<void>;
  refresh: () => Promise<unknown>;
};

export type TLinking = { from: string; side: "left" | "right"; x: number; y: number };
export type TGanttPlanning = TPlanningController & {
  /** Set while the user drags from a bar's edge to make a dependency. */
  linking: TLinking | null;
  startLink: (blockId: string, side: "left" | "right", event: React.MouseEvent) => void;
};

export const GanttPlanningContext = createContext<TGanttPlanning | null>(null);
/** Null on timelines without planning (modules, workspace views), so callers just skip their extras. */
export const useGanttPlanning = () => useContext(GanttPlanningContext);

const apiMessage = (e: unknown, fallback: string) => {
  const data = (e as { response?: { data?: Record<string, unknown> } })?.response?.data;
  const detail = data?.detail ?? data?.error ?? (data && Object.values(data)[0]);
  return typeof detail === "string" ? detail : Array.isArray(detail) ? String(detail[0]) : fallback;
};

const plural = (n: number) => `${n} item${n === 1 ? "" : "s"}`;

const toDates = (moves: TMove[], back: boolean): TDateUpdate[] =>
  moves.map((m) => ({
    id: m.id,
    start_date: (back ? m.previous_start_date : m.start_date) ?? undefined,
    target_date: (back ? m.previous_target_date : m.target_date) ?? undefined,
  }));

export function usePlanningController(options: Options): TPlanningController {
  const { workspaceSlug, projectId, cycleId, canEdit, applyDates } = options;
  const enabled = !!workspaceSlug && !!projectId;
  const overlayKey = enabled ? ["planning-overlay", workspaceSlug, projectId] : null;
  const { data: overlay, mutate: mutateOverlay } = useSWR(overlayKey, () =>
    planningService.overlay(workspaceSlug, projectId)
  );
  const baselinesKey = enabled ? ["planning-baselines", workspaceSlug, projectId, cycleId ?? "project"] : null;
  const { data: baselinesData, mutate: mutateBaselines } = useSWR(baselinesKey, () =>
    planningService.baselines(workspaceSlug, projectId, cycleId)
  );

  const storeKey = `planning:${projectId}:${cycleId ?? "project"}`;
  const [showCritical, setShowCriticalState] = useState(false);
  const [baselineId, setBaselineIdState] = useState<string | null>(null);
  useEffect(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(storeKey) ?? "{}");
      setShowCriticalState(!!saved.critical);
      setBaselineIdState(saved.baseline ?? null);
    } catch {
      /* private mode: the toggles just do not persist */
    }
  }, [storeKey]);
  const persist = useCallback(
    (patch: { critical?: boolean; baseline?: string | null }) => {
      try {
        const saved = JSON.parse(localStorage.getItem(storeKey) ?? "{}");
        localStorage.setItem(storeKey, JSON.stringify({ ...saved, ...patch }));
      } catch {
        /* ignore */
      }
    },
    [storeKey]
  );
  const setShowCritical = (value: boolean) => {
    setShowCriticalState(value);
    persist({ critical: value });
  };
  const setBaselineId = (id: string | null) => {
    setBaselineIdState(id);
    persist({ baseline: id });
  };

  const baselines = baselinesData?.results ?? [];
  const activeBaselineId = baselineId && baselines.some((b) => b.id === baselineId) ? baselineId : null;
  const { data: baseline, mutate: mutateBaseline } = useSWR(
    activeBaselineId ? ["planning-baseline", workspaceSlug, projectId, activeBaselineId] : null,
    () => planningService.baseline(workspaceSlug, projectId, activeBaselineId!)
  );
  const baselineItems = useMemo(() => new Map((baseline?.items ?? []).map((i) => [i.issue, i])), [baseline]);

  const refresh = useCallback(
    () => Promise.all([mutateOverlay(), activeBaselineId ? mutateBaseline() : undefined]),
    [mutateOverlay, mutateBaseline, activeBaselineId]
  );

  /** Apply pushed dates and say so, with a one-click way back that also restores the item the user changed. */
  const runMoves = async (moves: TMove[], previous: TDateUpdate[], title?: string) => {
    if (moves.length === 0) return;
    await applyDates(toDates(moves, false));
    await refresh();
    setToast({
      type: "success",
      title: title ?? `Moved ${plural(moves.length)}`,
      message: "Items that depend on the change were rescheduled to follow it.",
      actionItems: [
        {
          label: "Undo",
          onClick: () => {
            void (async () => {
              try {
                await applyDates([...toDates(moves, true), ...previous]);
                await refresh();
              } catch {
                setToast({ type: "error", title: "Undo failed", message: "Please set the dates again." });
              }
            })();
          },
        },
      ],
    });
  };

  const afterDatesChange = async (changedIds: string[], previous: TDateUpdate[]) => {
    try {
      const { moves } = await planningService.cascade(workspaceSlug, projectId, changedIds);
      await runMoves(moves, previous);
      if (moves.length === 0) await refresh();
    } catch {
      /* the dates themselves were saved; only the follow-on rescheduling failed */
      setToast({ type: "error", title: "Dependent items not moved", message: "Their dates were left as they are." });
    }
  };

  const link = async (predecessor: string, successor: string) => {
    try {
      const { moves } = await planningService.link(workspaceSlug, projectId, predecessor, successor);
      await mutateOverlay();
      if (moves.length > 0) await runMoves(moves, [], `Dependency added, moved ${plural(moves.length)}`);
      else setToast({ type: "success", title: "Dependency added" });
    } catch (e) {
      setToast({ type: "error", title: "Dependency not added", message: apiMessage(e, "Please try again.") });
    }
  };

  const unlink = async (relation: TRelation) => {
    try {
      await planningService.unlink(workspaceSlug, projectId, relation.id);
      await mutateOverlay();
      setToast({
        type: "success",
        title: "Dependency removed",
        actionItems: [
          {
            label: "Undo",
            onClick: () => {
              void planningService
                .link(workspaceSlug, projectId, relation.predecessor, relation.successor, relation.lag_days)
                .then(() => mutateOverlay());
            },
          },
        ],
      });
    } catch (e) {
      setToast({ type: "error", title: "Could not remove the dependency", message: apiMessage(e, "Try again.") });
    }
  };

  const setLag = async (relation: TRelation, lagDays: number) => {
    try {
      const { moves } = await planningService.setLag(workspaceSlug, projectId, relation.id, lagDays);
      await mutateOverlay();
      await runMoves(moves, []);
    } catch (e) {
      setToast({ type: "error", title: "Lag not saved", message: apiMessage(e, "Try again.") });
    }
  };

  const toggleMilestone = async (issueId: string, on: boolean) => {
    try {
      await planningService.setMilestone(workspaceSlug, projectId, issueId, on);
      await mutateOverlay();
    } catch (e) {
      setToast({ type: "error", title: "Milestone not changed", message: apiMessage(e, "Try again.") });
    }
  };

  const createBaseline = async (name: string) => {
    try {
      const created = await planningService.createBaseline(workspaceSlug, projectId, name, cycleId);
      await mutateBaselines();
      setBaselineId(created.id);
      setToast({ type: "success", title: "Baseline saved", message: `${created.item_count} dated items captured.` });
    } catch (e) {
      setToast({ type: "error", title: "Baseline not saved", message: apiMessage(e, "Try again.") });
    }
  };

  const deleteBaseline = async (id: string) => {
    try {
      await planningService.deleteBaseline(workspaceSlug, projectId, id);
      if (id === baselineId) setBaselineId(null);
      await mutateBaselines();
    } catch (e) {
      setToast({ type: "error", title: "Baseline not deleted", message: apiMessage(e, "Try again.") });
    }
  };

  return {
    workspaceSlug,
    projectId,
    cycleId,
    canEdit,
    relations: overlay?.relations ?? [],
    milestones: useMemo(() => new Set(overlay?.milestones ?? []), [overlay]),
    critical: useMemo(() => new Set(overlay?.critical ?? []), [overlay]),
    showCritical,
    setShowCritical,
    baselines,
    baselineId: activeBaselineId,
    setBaselineId,
    baseline,
    baselineItems,
    afterDatesChange,
    link,
    unlink,
    setLag,
    toggleMilestone,
    createBaseline,
    deleteBaseline,
    refresh,
  };
}
