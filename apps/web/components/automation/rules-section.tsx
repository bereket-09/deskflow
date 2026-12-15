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
import { EmptyState, errorText, timeAgo } from "@/components/support/ui";
import type { TAutomationRule, TAutomationRun } from "@/services/automation.service";
import { automationService } from "@/services/automation.service";
import { ACTIONS, RuleModal, TRIGGERS } from "./rule-modal";

type Props = { workspaceSlug: string; projectId: string; canManage: boolean };

const RUN_STYLE: Record<TAutomationRun["status"], string> = {
  success: "text-success-primary",
  failed: "text-danger-primary",
  skipped: "text-tertiary",
};

export function AutomationRulesSection({ workspaceSlug, projectId, canManage }: Props) {
  const { data: rules, mutate } = useSWR(["automation-rules", workspaceSlug, projectId], () =>
    automationService.listRules(workspaceSlug, projectId)
  );
  const [editing, setEditing] = useState<TAutomationRule | "new" | null>(null);
  const [logRule, setLogRule] = useState<string | undefined>(undefined);
  const [showLog, setShowLog] = useState(false);
  const { data: runs, mutate: reloadRuns } = useSWR(
    showLog ? ["automation-runs", workspaceSlug, projectId, logRule ?? ""] : null,
    () => automationService.listRuns(workspaceSlug, projectId, { rule: logRule, limit: 100 }),
    { refreshInterval: 15_000 }
  );

  const fail = (title: string, err: unknown) => setToast({ type: "error", title, message: errorText(err) });

  const toggle = async (r: TAutomationRule) => {
    try {
      await automationService.updateRule(workspaceSlug, projectId, r.id, { is_enabled: !r.is_enabled });
      await mutate();
    } catch (err) {
      fail("Could not update the rule", err);
    }
  };
  const remove = async (r: TAutomationRule) => {
    if (!window.confirm(`Delete the rule "${r.name}"? Its run history is deleted too.`)) return;
    try {
      await automationService.deleteRule(workspaceSlug, projectId, r.id);
      await mutate();
    } catch (err) {
      fail("Could not delete", err);
    }
  };

  const describe = (r: TAutomationRule) =>
    `${TRIGGERS.find((t) => t.value === r.trigger)?.label ?? r.trigger} → ${r.actions
      .map((a) => ACTIONS.find((x) => x.value === a.type)?.label ?? a.type)
      .join(", ")}`;

  return (
    <section className="mt-10">
      <SettingsHeading
        title="Automation rules"
        description="When something happens and the item matches a JQL condition, do things automatically. Rules cannot trigger themselves in a loop."
        control={
          canManage ? (
            <div className="flex gap-2">
              <Button
                size="md"
                stretch="auto"
                variant="secondary"
                onClick={() => {
                  setLogRule(undefined);
                  setShowLog((v) => !v);
                }}
                label={showLog ? "Hide audit log" : "Audit log"}
              />
              <Button variant="primary" size="md" stretch="auto" onClick={() => setEditing("new")} label="New rule" />
            </div>
          ) : undefined
        }
      />
      <div className="mt-4">
        {!rules || rules.length === 0 ? (
          <EmptyState
            title="No rules yet"
            body="For example: when an item is created with priority Urgent, add the label escalated and tell the assignee."
          />
        ) : (
          <ul className="divide-y divide-subtle">
            {rules.map((r) => (
              <li key={r.id} className="flex items-center gap-3 py-2.5">
                <Switch size="md" checked={r.is_enabled} disabled={!canManage} onCheckedChange={() => void toggle(r)} />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-13 font-medium text-primary">{r.name}</p>
                  <p className="truncate text-12 text-tertiary">
                    {describe(r)}
                    {r.jql ? ` · if ${r.jql}` : ""}
                  </p>
                </div>
                <button
                  type="button"
                  className="text-12 text-tertiary hover:text-primary"
                  onClick={() => {
                    setLogRule(r.id);
                    setShowLog(true);
                  }}
                >
                  {r.run_count} runs{r.last_run_at ? ` · ${timeAgo(r.last_run_at)}` : ""}
                </button>
                {canManage && (
                  <>
                    <Button stretch="auto" variant="ghost" size="sm" onClick={() => setEditing(r)} label="Edit" />
                    <Button stretch="auto" variant="ghost" size="sm" onClick={() => remove(r)} label="Delete" />
                  </>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
      {showLog && (
        <div className="mt-6">
          <div className="mb-2 flex items-center justify-between">
            <h3 className="text-14 font-semibold text-primary">
              Audit log{logRule ? ` · ${rules?.find((r) => r.id === logRule)?.name ?? ""}` : ""}
            </h3>
            <div className="flex gap-2">
              {logRule && (
                <Button
                  stretch="auto"
                  variant="ghost"
                  size="sm"
                  onClick={() => setLogRule(undefined)}
                  label="All rules"
                />
              )}
              <Button stretch="auto" variant="ghost" size="sm" onClick={() => void reloadRuns()} label="Refresh" />
            </div>
          </div>
          {!runs || runs.results.length === 0 ? (
            <p className="text-13 text-tertiary">Nothing has run yet.</p>
          ) : (
            <table className="w-full text-left text-13">
              <thead className="text-12 text-tertiary">
                <tr>
                  <th className="py-1 font-medium">When</th>
                  <th className="font-medium">Rule</th>
                  <th className="font-medium">Item</th>
                  <th className="font-medium">Result</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-subtle">
                {runs.results.map((run) => (
                  <tr key={run.id} className="align-top">
                    <td className="py-1.5 pr-3 whitespace-nowrap text-tertiary">{timeAgo(run.created_at)}</td>
                    <td className="pr-3 text-primary">{run.rule_name}</td>
                    <td className="pr-3 text-secondary">{run.issue_key ?? "-"}</td>
                    <td>
                      <span className={RUN_STYLE[run.status]}>{run.status}</span>
                      <span className="ml-2 text-tertiary">
                        {run.results.length
                          ? run.results.map((x) => `${x.action}: ${x.detail}`).join("; ")
                          : run.message}
                        {run.depth > 0 ? ` (triggered by another rule)` : ""}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
      {editing && (
        <RuleModal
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
