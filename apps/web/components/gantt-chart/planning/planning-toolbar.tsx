/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import { Button } from "@makeplane/propel/components/button";
import { Popover, PopoverContent, PopoverTrigger } from "@makeplane/propel/components/popover";
import { CloseOutline } from "@makeplane/propel/icons";
import { cn } from "@plane/utils";
import { useGanttPlanning } from "./planning-context";

/** Critical path toggle and baseline picker for the Gantt header. Renders nothing on timelines without planning. */
export const PlanningToolbar = observer(function PlanningToolbar() {
  const planning = useGanttPlanning();
  const [name, setName] = useState("");
  if (!planning) return null;
  const s = planning.baseline?.summary;
  return (
    <div className="flex items-center gap-2">
      <button
        type="button"
        aria-pressed={planning.showCritical}
        onClick={() => planning.setShowCritical(!planning.showCritical)}
        className={cn(
          "h-7 rounded-md border border-subtle px-2.5 text-12 text-secondary hover:bg-layer-1",
          planning.showCritical && "bg-accent-primary/10 font-medium text-accent-primary"
        )}
        title="Highlight the chain of dependent items that sets the end date"
      >
        Critical path
      </button>
      <Popover>
        <PopoverTrigger
          render={
            <button
              type="button"
              className={cn(
                "h-7 rounded-md border border-subtle px-2.5 text-12 text-secondary hover:bg-layer-1",
                planning.baseline && "bg-layer-2 font-medium text-primary"
              )}
            >
              {planning.baseline ? `Baseline: ${planning.baseline.name}` : "Baseline"}
              {s && s.late > 0 ? <span className="ml-1.5 text-warning-primary">{s.late} late</span> : null}
            </button>
          }
        />
        <PopoverContent side="bottom" align="end" sideOffset={6}>
          <div className="shadow-sm w-72 rounded-md border border-subtle bg-surface-1 p-2 text-13">
            <button
              type="button"
              onClick={() => planning.setBaselineId(null)}
              className={cn(
                "w-full rounded px-2 py-1.5 text-left hover:bg-layer-1",
                !planning.baseline && "font-medium"
              )}
            >
              No baseline
            </button>
            {planning.baselines.map((b) => (
              <div key={b.id} className="group flex items-center rounded hover:bg-layer-1">
                <button
                  type="button"
                  onClick={() => planning.setBaselineId(b.id)}
                  className={cn(
                    "min-w-0 flex-1 truncate px-2 py-1.5 text-left",
                    planning.baselineId === b.id && "font-medium"
                  )}
                >
                  {b.name}
                  <span className="ml-2 text-11 text-tertiary">
                    {new Date(b.created_at).toLocaleDateString()} · {b.item_count} items
                  </span>
                </button>
                {planning.canEdit && (
                  <button
                    type="button"
                    aria-label={`Delete baseline ${b.name}`}
                    onClick={() => {
                      if (window.confirm(`Delete baseline "${b.name}"?`)) void planning.deleteBaseline(b.id);
                    }}
                    className="mr-1 hidden size-6 place-items-center rounded text-tertiary group-hover:grid hover:text-danger-primary"
                  >
                    <CloseOutline className="size-3.5" />
                  </button>
                )}
              </div>
            ))}
            {planning.canEdit && (
              <form
                className="mt-2 flex items-center gap-2 border-t border-subtle pt-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  const n = name.trim();
                  if (!n) return;
                  void planning.createBaseline(n).then(() => setName(""));
                }}
              >
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder={planning.cycleId ? "Name for this cycle's plan" : "Name for the current plan"}
                  aria-label="Baseline name"
                  className="min-w-0 flex-1 rounded-md border border-subtle bg-transparent px-2 py-1"
                />
                <Button type="submit" variant="secondary" size="md" stretch="auto" label="Save" />
              </form>
            )}
          </div>
        </PopoverContent>
      </Popover>
    </div>
  );
});
