/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useSearchParams } from "react-router";
import { cn } from "@plane/utils";

export type TWorkItemsView = "sprints" | "sections";

const PARAM = "view";

/** Fork: which body the Work Items page shows; kept in the URL (`?view=sections`) so it can be shared. */
export function useWorkItemsView() {
  const [searchParams, setSearchParams] = useSearchParams();
  const view: TWorkItemsView = searchParams.get(PARAM) === "sections" ? "sections" : "sprints";
  const setView = (next: TWorkItemsView) =>
    setSearchParams(
      (prev) => {
        const params = new URLSearchParams(prev);
        if (next === "sections") params.set(PARAM, "sections");
        else params.delete(PARAM);
        return params;
      },
      { replace: true }
    );
  return { view, setView };
}

const OPTIONS: { value: TWorkItemsView; label: string; hint: string }[] = [
  { value: "sprints", label: "Sprints", hint: "Work items grouped by sprint, with filters and layouts" },
  { value: "sections", label: "Sections", hint: "Your own named boxes, independent of status; drag to sort" },
];

/** Fork: Sprints / Sections switch in the Work Items header. */
export function WorkItemsViewSwitch({ className }: { className?: string }) {
  const { view, setView } = useWorkItemsView();
  return (
    <div
      role="radiogroup"
      aria-label="Group work items by"
      className={cn("flex items-center rounded-md border border-subtle p-0.5", className)}
    >
      {OPTIONS.map((option) => (
        <button
          key={option.value}
          type="button"
          role="radio"
          aria-checked={view === option.value}
          title={option.hint}
          onClick={() => setView(option.value)}
          className={cn(
            "rounded-sm px-2 py-0.5 text-caption-md-medium text-tertiary hover:text-primary",
            view === option.value && "bg-layer-1 text-primary"
          )}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
