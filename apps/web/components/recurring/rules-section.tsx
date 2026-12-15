/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { Switch } from "@makeplane/propel/components/switch";
import { setToast } from "@plane/blocks/toast";
import { SettingsHeading } from "@/components/settings/heading";
import { EmptyState, errorText } from "@/components/support/ui";
import type { TRecurringRule } from "@/services/recurring.service";
import { recurringService } from "@/services/recurring.service";
import { RecurringRuleModal } from "./rule-modal";

type Props = { workspaceSlug: string; projectId: string };

const nextText = (r: TRecurringRule) => {
  if (!r.is_enabled) return "Paused";
  if (!r.next_run_at) return "Finished";
  return `Next: ${new Date(r.next_run_at).toLocaleString(undefined, {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  })}`;
};

export function RecurringRulesSection({ workspaceSlug, projectId }: Props) {
  const { data: rules, mutate } = useSWR(["recurring-rules", workspaceSlug, projectId], () =>
    recurringService.list(workspaceSlug, projectId)
  );
  const [editing, setEditing] = useState<TRecurringRule | "new" | null>(null);
  const fail = (title: string, err: unknown) => setToast({ type: "error", title, message: errorText(err) });

  const toggle = async (r: TRecurringRule) => {
    try {
      await recurringService.update(workspaceSlug, projectId, r.id, { is_enabled: !r.is_enabled });
      await mutate();
    } catch (err) {
      fail("Could not update", err);
    }
  };
  const remove = async (r: TRecurringRule) => {
    if (!window.confirm(`Delete "${r.name}"? Items it already created are kept.`)) return;
    try {
      await recurringService.remove(workspaceSlug, projectId, r.id);
      await mutate();
    } catch (err) {
      fail("Could not delete", err);
    }
  };
  const runNow = async (r: TRecurringRule) => {
    try {
      const made = await recurringService.runNow(workspaceSlug, projectId, r.id);
      setToast({ type: "success", title: `Created ${made.key}`, message: r.title });
      await mutate();
    } catch (err) {
      fail("Could not create the work item", err);
    }
  };

  return (
    <section>
      <SettingsHeading
        title="Recurring work items"
        description="Create the same work item on a schedule, such as a weekly check or a monthly report. Each period creates one item."
        control={
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            onClick={() => setEditing("new")}
            label="New recurring item"
          />
        }
      />
      <div className="mt-4">
        {!rules || rules.length === 0 ? (
          <EmptyState
            title="Nothing recurring yet"
            body="For example: every Monday at 09:00, create 'Review last week's incidents' and assign it to the on-call engineer."
          />
        ) : (
          <ul className="divide-y divide-subtle">
            {rules.map((r) => (
              <li key={r.id} className="flex items-center gap-3 py-2.5">
                <Switch size="md" checked={r.is_enabled} onCheckedChange={() => void toggle(r)} />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-13 font-medium text-primary">{r.name}</p>
                  <p className="truncate text-12 text-tertiary">
                    {r.schedule_text} · creates "{r.title}"
                  </p>
                </div>
                <span className="w-36 shrink-0 text-right text-12 text-tertiary">{nextText(r)}</span>
                <Button stretch="auto" variant="ghost" size="sm" onClick={() => void runNow(r)} label="Run now" />
                <Button stretch="auto" variant="ghost" size="sm" onClick={() => setEditing(r)} label="Edit" />
                <Button stretch="auto" variant="ghost" size="sm" onClick={() => void remove(r)} label="Delete" />
              </li>
            ))}
          </ul>
        )}
      </div>
      {editing && (
        <RecurringRuleModal
          workspaceSlug={workspaceSlug}
          projectId={projectId}
          rule={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            void mutate();
          }}
        />
      )}
    </section>
  );
}
