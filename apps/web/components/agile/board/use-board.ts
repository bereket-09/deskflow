/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useMemo } from "react";
import useSWR from "swr";
import { setToast } from "@plane/blocks/toast";
import { IssueService } from "@/services/issue";
import { agileService } from "@/services/agile.service";
import type { TBoardData, TBoardItem } from "@/services/board.service";
import { boardService } from "@/services/board.service";
import { errorText } from "../utils";
import { REFRESH_MS } from "./utils";

const issueService = new IssueService();

export type TCardMove = {
  item: TBoardItem;
  /** State the card ends up in. */
  stateId: string;
  /** Card the dropped one lands next to, for ranking. */
  anchor?: {
    id: string;
    sprintId: string;
    sortOrder: number;
    edge: "before" | "after";
  };
  /** Rank position when dropped on an empty area: first or last of the column. */
  sortOrder?: number;
};

export function useBoard(slug: string, projectId: string, sprint: string) {
  const key = slug && projectId ? ["agile-board", slug, projectId, sprint] : null;
  const { data, error, isLoading, mutate } = useSWR<TBoardData>(
    key,
    () => boardService.board(slug, projectId, sprint),
    {
      refreshInterval: REFRESH_MS,
      revalidateOnFocus: true,
      revalidateIfStale: true,
      keepPreviousData: true,
      dedupingInterval: 2000,
    }
  );

  const { data: transitions } = useSWR(
    slug && projectId ? ["board-transitions", slug, projectId] : null,
    () => boardService.transitions(slug, projectId),
    {
      revalidateOnFocus: false,
      dedupingInterval: 60_000,
      shouldRetryOnError: false,
    }
  );

  const states = useMemo(() => new Map((data?.states ?? []).map((s) => [s.id, s])), [data?.states]);

  const move = useCallback(
    async ({ item, stateId, anchor, sortOrder }: TCardMove) => {
      if (!data) return;
      const target = states.get(stateId);
      if (!target) return;
      const changed = item.state.id !== stateId;
      const rank = anchor ? (anchor.edge === "before" ? anchor.sortOrder - 1 : anchor.sortOrder + 1) : sortOrder;
      const optimistic: TBoardData = {
        ...data,
        items: data.items.map((row) =>
          row.id !== item.id
            ? row
            : {
                ...row,
                state: {
                  id: target.id,
                  name: target.name,
                  group: target.group,
                  color: target.color,
                },
                sort_order: rank ?? row.sort_order,
                ...(changed
                  ? {
                      state_changed_at: new Date().toISOString(),
                      days_in_column: 0,
                    }
                  : {}),
              }
        ),
      };
      try {
        await mutate(
          async () => {
            if (changed) {
              const response = await issueService.patchIssue(slug, projectId, item.id, {
                state_id: stateId,
              });
              // workflow approval: the card stays in its column until the approvers agree
              if (response?.approval_required)
                setToast({
                  type: "info",
                  title: "Waiting for approval",
                  message: `The approvers were asked to move this to ${target.name}.`,
                });
            }
            if (anchor && anchor.sprintId === item.sprint_id)
              await agileService.move(slug, projectId, {
                issue_ids: [item.id],
                to: item.sprint_id,
                ...(anchor.edge === "before" ? { before_id: anchor.id } : { after_id: anchor.id }),
              });
            return boardService.board(slug, projectId, sprint);
          },
          {
            optimisticData: optimistic,
            rollbackOnError: true,
            populateCache: true,
            revalidate: false,
          }
        );
      } catch (err) {
        setToast({
          type: "error",
          title: "Couldn't move the work item",
          message: errorText(err, "The change was undone. Please try again."),
        });
      }
    },
    [data, mutate, projectId, slug, sprint, states]
  );

  const refresh = useCallback(() => mutate(), [mutate]);
  return {
    board: data,
    error,
    isLoading,
    transitions: transitions ?? null,
    move,
    refresh,
    mutate,
  };
}
