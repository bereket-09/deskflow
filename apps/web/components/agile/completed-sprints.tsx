/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import useSWR from "swr";
import { ChevronDownOutline, ChevronRightOutline } from "@makeplane/propel/icons";
import { agileService } from "@/services/agile.service";
import type { TCompletedSprints } from "@/services/agile.service";
import { sprintDateRange } from "./utils";

type Props = { workspaceSlug: string; projectId: string; count: number };

/** "Completed sprints": closed sprints never show on the board, but stay browsable here. */
export function CompletedSprints({ workspaceSlug, projectId, count }: Props) {
  const [open, setOpen] = useState(false);
  const [page, setPage] = useState(1);
  const { data, isLoading } = useSWR<TCompletedSprints[]>(
    open ? ["agile-completed", workspaceSlug, projectId, page] : null,
    async () => {
      const pages: TCompletedSprints[] = [];
      for (let p = 1; p <= page; p++)
        // oxlint-disable-next-line no-await-in-loop -- pages are fetched in order; each page is a separate request
        pages.push(await agileService.completed(workspaceSlug, projectId, p));
      return pages;
    },
    { revalidateOnFocus: false, keepPreviousData: true }
  );
  const rows = data?.flatMap((d) => d.results) ?? [];
  const hasNext = data?.[data.length - 1]?.has_next ?? false;

  if (count === 0) return null;
  return (
    <section className="rounded-lg border border-subtle bg-surface-1">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex w-full items-center gap-2 px-3 py-2.5 text-left hover:bg-layer-1"
      >
        {open ? (
          <ChevronDownOutline className="size-4 text-tertiary" />
        ) : (
          <ChevronRightOutline className="size-4 text-tertiary" />
        )}
        <span className="text-body-md-medium text-primary">Completed sprints</span>
        <span className="text-caption-md-regular text-tertiary">({count})</span>
      </button>
      {open && (
        <div className="border-t border-subtle">
          {rows.map((sprint) => (
            <a
              key={sprint.id}
              href={`/${workspaceSlug}/projects/${projectId}/cycles/${sprint.id}`}
              className="flex items-center gap-3 border-b border-subtle px-4 py-2 text-body-sm-regular hover:bg-layer-1"
            >
              <span className="min-w-0 flex-1 truncate text-primary">{sprint.name}</span>
              <span className="text-caption-md-regular text-tertiary">{sprintDateRange(sprint)}</span>
              <span className="text-caption-md-regular text-secondary">
                {sprint.done_count}/{sprint.issue_count} done
              </span>
              {/* oxlint-disable-next-line jsx_a11y/click-events-have-key-events -- a nested anchor is invalid inside the row link, so this stays a span that behaves as a link */}
              <span
                // oxlint-disable-next-line jsx_a11y/prefer-tag-over-role -- cannot be an <a>: it is nested inside the row's <a>
                role="link"
                tabIndex={0}
                className="text-caption-md-regular text-accent-primary hover:underline"
                onClick={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  window.location.href = `/${workspaceSlug}/projects/${projectId}/agile-reports?sprint=${sprint.id}&report=sprint-report`;
                }}
              >
                Sprint report
              </span>
              {sprint.carried_over_count > 0 && (
                <span className="text-caption-md-regular text-tertiary">{sprint.carried_over_count} moved on</span>
              )}
            </a>
          ))}
          {isLoading && <div className="px-4 py-3 text-body-sm-regular text-tertiary">Loading...</div>}
          {hasNext && (
            <button
              type="button"
              className="w-full py-2 text-body-sm-regular text-accent-primary hover:bg-layer-1"
              onClick={() => setPage((p) => p + 1)}
            >
              Show more
            </button>
          )}
        </div>
      )}
    </section>
  );
}
