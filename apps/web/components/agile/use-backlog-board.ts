/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback } from "react";
import useSWR from "swr";
import { setToast } from "@plane/blocks/toast";
import { agileService } from "@/services/agile.service";
import type { TDropEdge, TBoard } from "./utils";
import { BACKLOG_ID, applyMove, errorText } from "./utils";

async function fetchBoard(slug: string, projectId: string): Promise<TBoard> {
  const summary = await agileService.backlog(slug, projectId);
  const sections = [...summary.sprints.map((s) => s.id), BACKLOG_ID];
  const results = await Promise.all(sections.map((id) => agileService.items(slug, projectId, id)));
  const items: TBoard["items"] = {};
  const totals: TBoard["totals"] = {};
  sections.forEach((id, i) => {
    items[id] = results[i].items;
    totals[id] = results[i].count;
  });
  return { summary, items, totals };
}

export function useBacklogBoard(slug: string, projectId: string) {
  const { data, error, isLoading, mutate } = useSWR<TBoard>(
    slug && projectId ? ["agile-backlog", slug, projectId] : null,
    () => fetchBoard(slug, projectId),
    {
      revalidateOnFocus: false,
      keepPreviousData: true,
      dedupingInterval: 1500,
    }
  );

  const move = useCallback(
    async (ids: string[], to: string, anchorId?: string, edge: TDropEdge = "before") => {
      if (!data || ids.length === 0) return;
      const optimistic = applyMove(data, ids, to, anchorId, edge);
      try {
        await mutate(
          async () => {
            await agileService.move(slug, projectId, {
              issue_ids: ids,
              to,
              ...(anchorId ? (edge === "before" ? { before_id: anchorId } : { after_id: anchorId }) : {}),
            });
            return fetchBoard(slug, projectId);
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
          title: "Couldn't move work items",
          message: errorText(err, "Please try again."),
        });
      }
    },
    [data, mutate, projectId, slug]
  );

  const refresh = useCallback(() => mutate(), [mutate]);

  return { board: data, error, isLoading, move, refresh, mutate };
}
